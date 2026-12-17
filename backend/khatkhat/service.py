"""Everything the API and the timer do, independent of AWS."""
import hashlib
import hmac
import re
import secrets
import time
from concurrent.futures import ThreadPoolExecutor

from . import core
from .core import Refused
from .notify import Unreachable, render
from .store import Conflict, update_session

MAX_CONTACTS = 5
MAX_TRIES = 5
RETRY_MS = 3_000
GRACE_MS = 20_000  # how late a timer may be before the watchdog steps in

# The demo tells the whole story in half a minute, and nobody is messaged.
DEMO = core.Timings(knock=15_000, claim=120_000, repeat=30_000, max_rounds=2)
DEMO_CHECK = 15_000
DEMO_NAMES = {"en": ("Upstairs bathroom", "Asha", "Ravi"), "hi": ("ऊपर का बाथरूम", "आशा", "रवि")}


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def same(a, b):
    return hmac.compare_digest(a.encode(), b.encode())


def text_field(body, name, limit=60):
    value = body.get(name)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise Refused("bad_request", f"{name} must be 1 to {limit} characters.", 400)
    return value.strip()


class Service:
    def __init__(self, store, notifier, secret, web_url, start_timer,
                 bot_name=None, timings=core.Timings(), clock=lambda: int(time.time() * 1000)):
        self.store, self.notifier, self.secret = store, notifier, secret
        self.web_url, self.start_timer, self.bot_name = web_url.rstrip("/"), start_timer, bot_name
        self.timings, self.clock = timings, clock

    # --- Doors ---

    def create_door(self, body):
        lang = body.get("lang")
        if lang not in ("hi", "en"):
            raise Refused("bad_request", "lang must be hi or en.", 400)
        door, admin = secrets.token_hex(8), secrets.token_urlsafe(24)
        item = {"door": door, "name": text_field(body, "name"), "lang": lang, "adminHash": digest(admin)}
        self.store.put(f"D#{door}", "META", item)
        return {"door": door, "name": item["name"], "lang": lang, "adminKey": admin}

    def _door(self, door):
        item = self.store.get(f"D#{door}")
        if not item:
            raise Refused("not_found", "This door does not exist.", 404)
        return item

    def _admin_door(self, door, key):
        item = self._door(door)
        if not same(digest(key), item["adminHash"]):
            raise Refused("forbidden", "Only the person who set up this door can do that.", 403)
        return item

    def _contacts(self, door):
        return sorted(self.store.query(f"D#{door}", "C#"), key=lambda c: c["addedAt"])

    def get_door(self, door):
        d = self._door(door)
        return {"door": door, "name": d["name"], "lang": d["lang"],
                "contacts": [{"id": c["id"], "name": c["name"], "linked": bool(c["chatId"])}
                             for c in self._contacts(door)]}

    def add_contact(self, door, key, body):
        self._admin_door(door, key)
        if len(self._contacts(door)) >= MAX_CONTACTS:
            raise Refused("too_many_contacts", f"You can add up to {MAX_CONTACTS} people.")
        cid = secrets.token_hex(4)
        contact = {"id": cid, "name": text_field(body, "name"), "addedAt": time.time_ns(),
                   "chatId": f"console:{cid}" if self.notifier.auto_link else None}
        self.store.put(f"D#{door}", f"C#{cid}", contact)
        url = None
        if not self.notifier.auto_link:
            invite = secrets.token_urlsafe(18)
            self.store.put(f"I#{invite}", "META", {"door": door, "contact": cid},
                           ttl=self.clock() / 1000 + 7 * 86_400)
            url = f"https://t.me/{self.bot_name}?start={invite}"
        return {"id": cid, "name": contact["name"], "linked": bool(contact["chatId"]), "inviteUrl": url}

    def remove_contact(self, door, key, cid):
        self._admin_door(door, key)
        self.store.delete(f"D#{door}", f"C#{cid}")
        return {"ok": True}

    def test_alert(self, door, key):
        d = self._admin_door(door, key)
        text = render("test", d["lang"], place=d["name"])
        return {"results": [{"id": c["id"], "name": c["name"], "delivered": bool(self._try_send(c["chatId"], text))}
                            for c in self._contacts(door) if c["chatId"]]}

    def telegram_update(self, update):
        """Someone opened an invite link and pressed Start."""
        message = update.get("message") or {}
        chat, words = message.get("chat", {}).get("id"), (message.get("text") or "").split()
        if not chat or len(words) != 2 or words[0] != "/start" or not re.fullmatch(r"[\w-]{10,64}", words[1]):
            return
        invite = self.store.get(f"I#{words[1]}")
        contact = invite and self.store.get(f"D#{invite['door']}", f"C#{invite['contact']}")
        if not contact or contact["chatId"] not in (None, chat):
            return  # unknown, removed, or already used by someone else
        contact["chatId"] = chat
        self.store.put(f"D#{invite['door']}", f"C#{contact['id']}", contact)
        d = self._door(invite["door"])
        self._try_send(chat, render("test", d["lang"], place=d["name"]))

    # --- Sessions ---

    def arm(self, door, body):
        d = self._door(door)
        seconds = body.get("checkAfterSeconds")
        if type(seconds) is not int or not 20 <= seconds <= 1800:
            raise Refused("bad_request", "checkAfterSeconds must be 20 to 1800.", 400)

        def contacts():
            linked = [c for c in self._contacts(door) if c["chatId"]]
            if not linked:
                raise Refused("no_contacts", "Nobody is set up to receive alerts yet.")
            return linked

        return self._view(self._start(door, body, contacts, place=d["name"], lang=d["lang"],
                                      bather=text_field(body, "bather"), check_after=seconds * 1000), None)

    def demo(self, body):
        """A real timer with pretend people. The visitor is given both sides of it."""
        lang = body.get("lang")
        if lang not in DEMO_NAMES:
            raise Refused("bad_request", "lang must be hi or en.", 400)
        place, bather, contact = DEMO_NAMES[lang]
        s = self._start("demo", body, lambda: [{"id": "demo", "name": contact, "chatId": None}],
                        place=place, lang=lang, bather=bather, check_after=DEMO_CHECK)
        return {"session": self._view(s, None), "familyToken": self.family_token(s["id"], "demo")}

    def _start(self, door, body, contacts, **details):
        request_id, key = text_field(body, "requestId", 100), text_field(body, "batherKey", 200)
        if len(key) < 32:
            raise Refused("bad_request", "batherKey is too short.", 400)
        # The id comes from the request, so a retry finds the same session instead of
        # starting a second timer that nobody would be there to answer.
        sid = digest(f"{door}|{request_id}|{digest(key)}")[:32]
        s = self.store.get(f"S#{sid}")
        if s is None:
            s = core.new_session(id=sid, door=door, key_hash=digest(key), contacts=contacts(),
                                 now=self.clock(), **details)
            try:
                self.store.save_session(s, None)
            except Conflict:
                s = self.store.get(f"S#{sid}")
        try:
            self.start_timer(sid, first=True)
        except Exception as error:
            print(f"timer did not start: {error!r}")
            raise Refused("not_armed", "The timer could not start. You are not protected.", 503)
        return s

    def _timings(self, s):
        return DEMO if s["door"] == "demo" else self.timings

    def family_token(self, sid, cid):
        return hmac.new(self.secret.encode(), f"{sid}|{cid}".encode(), hashlib.sha256).hexdigest()[:40]

    def _who(self, sid, key):
        """Returns (session, contact id). The contact id is None for the bather."""
        s = self.store.get(f"S#{sid}")
        if s:
            if same(digest(key), s["keyHash"]):
                return s, None
            for c in s["contacts"]:
                if same(key, self.family_token(sid, c["id"])):
                    return s, c["id"]
        raise Refused("not_found", "This link is not valid.", 404)

    def get_session(self, sid, key):
        return self._view(*self._who(sid, key))

    def act(self, sid, key, action):
        _, contact = self._who(sid, key)
        now = self.clock()
        if contact:
            allowed = {"claim": lambda s: core.claim(s, now, contact, self._timings(s)),
                       "release": lambda s: core.release(s, now, contact),
                       "safe": lambda s: core.safe(s, now, contact)}
        else:
            allowed = {"ok": lambda s: core.ok(s, now),
                       "out": lambda s: core.out(s, now),
                       "help": lambda s: core.help_now(s, now)}
        if action not in allowed:
            raise Refused("forbidden", "You can't do that from this link.", 403)
        update_session(self.store, sid, allowed[action])
        if action in ("help", "release"):
            # Due now, but the running timer sleeps until the old deadline. Act here, and
            # start a second timer for what follows. Extra timers do no harm.
            s, _ = self.run_timer(sid)
            self._extra_timer(sid)
        else:
            s = self.deliver(sid)
        return self._view(s, contact)

    def _extra_timer(self, sid):
        try:
            self.start_timer(sid, first=False)
        except Exception as error:
            print(f"extra timer did not start: {error!r}")

    def watchdog(self):
        """Runs every minute. Does the job of any timer that should have acted and did not."""
        late = self.store.overdue(self.clock() - GRACE_MS)
        for sid in late:
            print(f"watchdog stepped in for {sid}")
            try:
                self.run_timer(sid)
            except Exception as error:  # the others still need help
                print(f"watchdog failed for {sid}: {error!r}")
            self._extra_timer(sid)
        return len(late)

    def run_timer(self, sid):
        """One step of the timer. Returns (session, when to wake next or None when finished)."""
        now = self.clock()
        if update_session(self.store, sid, lambda s: core.tick(s, now, self._timings(s))) is None:
            return None, None
        s = self.deliver(sid)
        over = s["state"] in core.TERMINAL
        if s["outbox"]:
            retry = self.clock() + RETRY_MS
            return s, retry if over else min(retry, s["deadline"])
        return s, None if over else s["deadline"]

    def deliver(self, sid):
        """Send what is waiting. At least once: a crash here can repeat a message, never lose one."""
        s = self.store.get(f"S#{sid}")
        if not s["outbox"]:
            return s
        chats = {c["id"]: c["chatId"] for c in s["contacts"]}

        def send(m):
            if s["door"] == "demo":
                return True
            text = render(m["kind"], s["lang"], bather=s["bather"], place=s["place"], by=m["by"])
            url = f"{self.web_url}/f/{sid}#{self.family_token(sid, m['to'])}"
            return self._try_send(chats[m["to"]], text, url, render("button", s["lang"]))

        with ThreadPoolExecutor(MAX_CONTACTS) as pool:
            sent = dict(zip([m["id"] for m in s["outbox"]], pool.map(send, s["outbox"])))
        now = self.clock()

        def settle(fresh):
            keep = []
            for m in fresh["outbox"]:
                if sent.get(m["id"]):
                    continue
                if m["id"] in sent:
                    m["tries"] += 1
                    if sent[m["id"]] is None or m["tries"] >= MAX_TRIES:
                        core.delivery_failed(fresh, now, m)
                        continue
                keep.append(m)
            fresh["outbox"] = keep

        return update_session(self.store, sid, settle)

    def _try_send(self, chat, text, url=None, button=None):
        """True if sent, False if worth trying again, None if it can never arrive."""
        try:
            self.notifier.send(chat, text, url, button)
            return True
        except Exception as error:
            print(f"delivery failed: {type(error).__name__}")  # the full error could hold the bot token
            return None if isinstance(error, Unreachable) else False

    def _view(self, s, contact):
        names = {c["id"]: c["name"] for c in s["contacts"]}

        def person(cid):
            return {"id": cid, "name": names[cid]} if cid else None

        return {
            "id": s["id"], "place": s["place"], "bather": s["bather"], "lang": s["lang"],
            "state": s["state"], "deadline": s["deadline"], "serverNow": self.clock(),
            "checkAfterSeconds": s["checkAfter"] // 1000,
            "role": "family" if contact else "bather", "me": person(contact),
            "claimedBy": person(s["claimedBy"]),
            "contacts": [{"id": c["id"], "name": c["name"], "alerted": c["alerted"]} for c in s["contacts"]],
            "events": s["events"],
        }

    # --- Routing ---

    def handle(self, method, path, key, body):
        """Returns (status, response)."""
        try:
            if not isinstance(body, dict):
                raise Refused("bad_request", "The body must be a JSON object.", 400)
            match [method, *path.strip("/").split("/")]:
                case ["POST", "doors"]:
                    return 201, self.create_door(body)
                case ["GET", "doors", door]:
                    return 200, self.get_door(door)
                case ["POST", "doors", door, "contacts"]:
                    return 201, self.add_contact(door, key, body)
                case ["DELETE", "doors", door, "contacts", cid]:
                    return 200, self.remove_contact(door, key, cid)
                case ["POST", "doors", door, "test"]:
                    return 200, self.test_alert(door, key)
                case ["POST", "doors", door, "sessions"]:
                    return 201, self.arm(door, body)
                case ["POST", "demo"]:
                    return 201, self.demo(body)
                case ["GET", "sessions", sid]:
                    return 200, self.get_session(sid, key)
                case ["POST", "sessions", sid, action]:
                    return 200, self.act(sid, key, action)
            raise Refused("not_found", "No such endpoint.", 404)
        except Refused as e:
            return e.status, {"error": e.code, "message": e.message}
        except Conflict:
            return 503, {"error": "busy", "message": "Please try again."}
