"""The alarm rules. Pure functions: no clock, no network, no AWS.

Each function changes the session dict it is given, or raises Refused. Callers
save the result with a conditional write, so two things happening at the same
moment can never both win.

Messages are not sent here. They go into session["outbox"] as part of the same
write, so a crash after the write cannot lose an alert.
"""
from dataclasses import dataclass

TERMINAL = ("SAFE", "UNRESOLVED")
MAX_EVENTS = 200


class Refused(Exception):
    def __init__(self, code, message, status=409):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


@dataclass(frozen=True)
class Timings:
    """Milliseconds."""
    knock: int = 45_000         # time to answer the knock
    next_contact: int = 30_000  # time for someone to claim before the next contact is alerted
    claim: int = 180_000        # time to confirm safe after "I'm going"
    repeat: int = 60_000        # gap between rounds once everyone has been alerted
    max_rounds: int = 30


def new_session(*, id, door, place, lang, bather, key_hash, check_after, contacts, now):
    s = {
        "id": id, "door": door, "place": place, "lang": lang, "bather": bather,
        "keyHash": key_hash, "checkAfter": check_after, "state": "ARMED",
        "deadline": now + check_after, "createdAt": now, "claimedBy": None,
        "contacts": [{"id": c["id"], "name": c["name"], "chatId": c["chatId"], "alerted": False}
                     for c in contacts],
        "round": 0, "outbox": [], "seq": 0, "events": [], "version": 0,
    }
    _event(s, now, "ARMED", bather)
    return s


def tick(s, now, t):
    """Move on if the deadline has passed. Safe to call at any time, any number of times."""
    if s["state"] in TERMINAL or now < s["deadline"]:
        return
    late = now - s["deadline"]
    if s["state"] == "ARMED":
        s["state"], s["deadline"] = "KNOCKING", now + t.knock
        _event(s, now, "KNOCK", late=late)
    elif s["state"] == "CLAIMED":
        _event(s, now, "CLAIM_EXPIRED", _name(s, s["claimedBy"]), late=late)
        s["claimedBy"] = None
        _alert(s, now, t, s["contacts"], late)  # someone went and went quiet: tell everyone
    else:  # KNOCKING, ALERTING
        waiting = [c for c in s["contacts"] if not c["alerted"]]
        _alert(s, now, t, waiting[:1] or s["contacts"], late)


def _alert(s, now, t, who, late):
    if all(c["alerted"] for c in s["contacts"]):
        s["round"] += 1
        if s["round"] > t.max_rounds:
            s["state"] = "UNRESOLVED"
            _send(s, s["contacts"], "unresolved")
            _event(s, now, "UNRESOLVED")
            return
    for c in who:
        c["alerted"] = True
    _send(s, who, "alert")
    everyone = all(c["alerted"] for c in s["contacts"])
    s["state"] = "ALERTING"
    s["deadline"] = now + (t.repeat if everyone else t.next_contact)
    _event(s, now, "ALERT", ", ".join(c["name"] for c in who), late=late)


# --- What the bather can do -------------------------------------------------

def ok(s, now):
    _must_be_open(s)
    _stand_down(s, _alerted(s), "answered")
    for c in s["contacts"]:
        c["alerted"] = False
    s.update(state="ARMED", deadline=now + s["checkAfter"], claimedBy=None, round=0)
    _event(s, now, "OK", s["bather"])


def out(s, now):
    if s["state"] == "SAFE":
        return  # a repeated tap
    _must_be_open(s)
    _stand_down(s, _alerted(s), "out")
    s["state"] = "SAFE"
    _event(s, now, "OUT", s["bather"])


def help_now(s, now):
    if s["state"] in ("ALERTING", "CLAIMED"):
        return
    _must_be_open(s)
    s["state"], s["deadline"] = "ALERTING", now  # due at once, so the next tick alerts
    _event(s, now, "HELP", s["bather"])


# --- What family can do -----------------------------------------------------

def claim(s, now, contact, t):
    if s["state"] == "CLAIMED":
        if s["claimedBy"] == contact:
            return  # a repeated tap must not extend the lease
        raise Refused("already_claimed", f"{_name(s, s['claimedBy'])} is already going.")
    _must_be(s, "ALERTING")
    s.update(state="CLAIMED", claimedBy=contact, deadline=now + t.claim)
    _send(s, [c for c in _alerted(s) if c["id"] != contact], "claimed", by=_name(s, contact))
    _event(s, now, "CLAIM", _name(s, contact))


def release(s, now, contact):
    _must_be(s, "CLAIMED")
    if s["claimedBy"] != contact:
        raise Refused("wrong_state", "Only the person who is going can release it.")
    s.update(state="ALERTING", claimedBy=None, deadline=now)
    _event(s, now, "RELEASE", _name(s, contact))


def safe(s, now, contact):
    if s["state"] == "SAFE":
        return
    _must_be(s, "ALERTING", "CLAIMED", "UNRESOLVED")
    _stand_down(s, [c for c in _alerted(s) if c["id"] != contact], "safe", by=_name(s, contact))
    s["state"] = "SAFE"
    _event(s, now, "SAFE", _name(s, contact))


# --- Helpers ----------------------------------------------------------------

def _must_be(s, *states):
    if s["state"] not in states:
        raise Refused("wrong_state", "This has already changed. Check the current status.")


def _must_be_open(s):
    if s["state"] in TERMINAL:
        raise Refused("wrong_state", "This session is already over.")


def _alerted(s):
    return [c for c in s["contacts"] if c["alerted"]]


def _name(s, contact_id):
    return next((c["name"] for c in s["contacts"] if c["id"] == contact_id), "")


def _send(s, who, kind, by=None):
    for c in who:
        s["seq"] += 1
        s["outbox"].append({"id": s["seq"], "to": c["id"], "kind": kind, "by": by, "tries": 0})


def _stand_down(s, who, kind, by=None):
    """The alarm is over: drop anything unsent, so no late alert follows the all-clear."""
    s["outbox"] = []
    _send(s, who, kind, by)


def _event(s, now, type, by=None, late=None):
    e = {"at": now, "type": type}
    if by:
        e["by"] = by
    if late is not None:
        e["lateMs"] = late
    s["events"] = (s["events"] + [e])[-MAX_EVENTS:]


def delivery_failed(s, now, message):
    if s["state"] == "ALERTING" and not all(c["alerted"] for c in s["contacts"]):
        s["deadline"] = min(s["deadline"], now)  # don't wait for someone we could not reach
    _event(s, now, "DELIVERY_FAILED", _name(s, message["to"]))
