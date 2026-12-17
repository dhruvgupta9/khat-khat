import json
import random
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from khatkhat.core import Timings
from khatkhat.notify import Unreachable
from khatkhat.service import Service
from khatkhat.store import MemoryStore

KEY = "k" * 40
T = Timings()


class FakeNotifier:
    auto_link = True

    def __init__(self):
        self.sent, self.broken, self.blocked = [], set(), set()

    def send(self, chat, text, url=None, button=None):
        if chat in self.broken:
            raise OSError("down")
        if chat in self.blocked:
            raise Unreachable(403)
        self.sent.append((chat, text, url))


class World:
    """A door with three contacts and a clock we control."""

    def __init__(self, store=None, contacts=("Ravi", "Meena", "Iqbal"), start_timer=None):
        self.now, self.notifier, self.started = 1_000_000_000, FakeNotifier(), []
        self.service = Service(store or MemoryStore(), self.notifier, "secret", "https://web", clock=lambda: self.now,
                               start_timer=start_timer or (lambda sid, first: self.started.append((sid, first))))
        door = self.call("POST", "/doors", None, {"name": "Bathroom", "lang": "en"}, 201)
        self.door, self.admin = door["door"], door["adminKey"]
        self.people = [self.call("POST", f"/doors/{self.door}/contacts", self.admin, {"name": n}, 201)["id"]
                       for n in contacts]

    def call(self, method, path, key=None, body=None, expect=200):
        status, reply = self.service.handle(method, path, key or "", body or {})
        assert status == expect, reply
        return reply

    def arm(self, expect=201, **changes):
        body = {"requestId": "r1", "batherKey": KEY, "bather": "Asha", "checkAfterSeconds": 60, **changes}
        reply = self.call("POST", f"/doors/{self.door}/sessions", None, body, expect)
        self.sid = reply.get("id")
        return reply

    def bather(self, action, expect=200):
        return self.call("POST", f"/sessions/{self.sid}/{action}", KEY, None, expect)

    def family(self, who, action, expect=200):
        token = self.service.family_token(self.sid, self.people[who])
        return self.call("POST", f"/sessions/{self.sid}/{action}", token, None, expect)

    def get(self):
        return self.call("GET", f"/sessions/{self.sid}", KEY)

    def wake(self):
        """Jump to the next wake-up, as Step Functions would."""
        _, at = self.service.run_timer(self.sid)
        if at is not None:
            self.now = max(self.now, at)
            self.service.run_timer(self.sid)
        return self.get()["state"]

    def alerted(self):
        return [self.people.index(c.split(":")[1]) for c, text, _ in self.notifier.sent if "not answering" in text]


def test_silence_alerts_each_contact_in_turn():
    w = World()
    w.arm()
    assert w.wake() == "KNOCKING" and w.alerted() == []
    assert w.wake() == "ALERTING" and w.alerted() == [0]
    w.wake()
    w.wake()
    assert w.alerted() == [0, 1, 2]
    w.wake()
    assert w.alerted() == [0, 1, 2, 0, 1, 2]  # nobody claimed: start again with everyone


def test_answering_the_knock_restarts_the_timer_quietly():
    w = World()
    w.arm()
    w.wake()
    s = w.bather("ok")
    assert s["state"] == "ARMED" and s["deadline"] == w.now + 60_000 and w.notifier.sent == []


def test_claim_then_safe_ends_it():
    w = World()
    w.arm()
    w.wake(), w.wake()
    assert w.family(0, "claim")["claimedBy"]["name"] == "Ravi"
    assert w.family(1, "claim", 409)["error"] == "already_claimed"
    assert w.family(0, "safe")["state"] == "SAFE"
    assert w.service.run_timer(w.sid)[1] is None


def test_claimer_who_goes_quiet_makes_everyone_get_alerted():
    w = World()
    w.arm()
    w.wake(), w.wake()
    w.family(0, "claim")
    w.now += 60_000
    before = w.get()["deadline"]
    assert w.family(0, "claim")["deadline"] == before  # tapping again must not extend it
    w.notifier.sent.clear()
    assert w.wake() == "ALERTING" and sorted(w.alerted()) == [0, 1, 2]


def test_release_alerts_the_next_contact_at_once():
    w = World()
    w.arm()
    w.wake(), w.wake()
    w.family(0, "claim")
    w.family(0, "release")
    assert w.alerted() == [0, 1]
    assert w.started[-1] == (w.sid, False)


def test_help_alerts_at_once():
    w = World()
    w.arm()
    assert w.bather("help")["state"] == "ALERTING" and w.alerted() == [0]


def test_bather_can_stop_a_false_alarm_and_family_is_told():
    w = World()
    w.arm()
    w.wake(), w.wake()
    assert w.bather("out")["state"] == "SAFE"
    assert "out and safe" in w.notifier.sent[-1][1]


def test_arming_twice_gives_one_session():
    w = World()
    first = w.arm()
    w.now += 5_000
    second = w.arm()
    assert first["id"] == second["id"] and first["deadline"] == second["deadline"]
    assert len(w.service.store.open_sessions()) == 1


def test_not_armed_if_the_timer_cannot_start():
    def fail(sid, first):
        raise OSError("no Step Functions")
    assert World(start_timer=fail).arm(503)["error"] == "not_armed"


def test_not_armed_without_contacts_or_with_bad_times():
    assert World(contacts=()).arm(409)["error"] == "no_contacts"
    for bad in (5, 4000, "60", True, None):
        assert World().arm(400, checkAfterSeconds=bad)["error"] == "bad_request"


def test_failed_delivery_is_retried_and_does_not_block_the_next_contact():
    w = World()
    w.arm()
    w.notifier.broken.add(f"console:{w.people[0]}")
    w.wake(), w.wake()
    assert w.alerted() == []
    for _ in range(20):
        w.wake()
        if 1 in w.alerted():
            break
    assert 1 in w.alerted()
    assert any(e["type"] == "DELIVERY_FAILED" for e in w.get()["events"])


def test_someone_who_blocked_the_bot_is_skipped_at_once():
    w = World()
    w.arm()
    w.notifier.blocked.add(f"console:{w.people[0]}")
    w.wake(), w.wake()
    assert w.get()["deadline"] == w.now  # not 30 seconds from now
    w.service.run_timer(w.sid)
    assert w.alerted() == [1]
    assert [e["type"] for e in w.get()["events"]].count("DELIVERY_FAILED") == 1


def test_watchdog_raises_the_alarm_when_every_timer_is_dead():
    w = World()
    w.arm()
    w.started.clear()
    assert w.service.watchdog() == 0
    for state in ("KNOCKING", "ALERTING"):  # nothing calls run_timer here: the timer is gone
        w.now = w.get()["deadline"] + 19_000
        assert w.service.watchdog() == 0  # it may only be a little late
        w.now += 2_000
        assert w.service.watchdog() == 1
        assert w.get()["state"] == state
    assert w.alerted() == [0]
    assert w.started == [(w.sid, False)] * 2
    w.bather("out")
    w.now += 10**9
    assert w.service.watchdog() == 0


def test_watchdog_helps_the_others_when_one_bath_fails():
    w = World()
    w.arm()
    w.arm(requestId="r2")
    run, w.now = w.service.run_timer, w.now + 10**6

    def fails_for_this_one(sid):
        if sid == w.sid:
            raise OSError("broken")
        return run(sid)
    w.service.run_timer = fails_for_this_one
    assert w.service.watchdog() == 2
    assert len(w.service.store.overdue(w.now)) == 1


def test_demo_tells_the_whole_story_without_messaging_anyone():
    w = World()
    body = {"requestId": "r1", "batherKey": KEY, "lang": "hi"}
    demo = w.call("POST", "/demo", None, body, 201)
    assert w.call("POST", "/demo", None, body, 201) == demo
    w.sid = demo["session"]["id"]
    assert demo["session"]["bather"] == "आशा"
    assert (w.wake(), w.now - 1_000_000_000) == ("KNOCKING", 15_000)
    assert (w.wake(), w.now - 1_000_000_000) == ("ALERTING", 30_000)
    path = f"/sessions/{w.sid}/"
    assert w.call("POST", path + "claim", demo["familyToken"])["claimedBy"]["name"] == "रवि"
    assert w.call("POST", path + "safe", demo["familyToken"])["state"] == "SAFE"
    assert w.notifier.sent == []
    w.call("POST", "/demo", None, {**body, "lang": "fr"}, 400)


def test_a_forgotten_demo_stops_by_itself():
    w = World()
    w.sid = w.call("POST", "/demo", None, {"requestId": "r1", "batherKey": KEY, "lang": "en"}, 201)["session"]["id"]
    for _ in range(10):
        state = w.wake()
    assert state == "UNRESOLVED" and w.now - 1_000_000_000 < 180_000


def test_no_late_alert_after_the_all_clear():
    w = World()
    w.arm()
    w.notifier.broken.add(f"console:{w.people[0]}")
    w.wake(), w.wake()
    w.bather("ok")
    w.notifier.broken.clear()
    w.service.run_timer(w.sid)
    assert w.alerted() == []


def test_crash_after_saving_does_not_lose_the_alert():
    w = World()
    w.arm()
    w.wake()
    w.now = w.get()["deadline"]
    real, w.service.deliver = w.service.deliver, lambda sid: (_ for _ in ()).throw(RuntimeError("crash"))
    with pytest.raises(RuntimeError):
        w.service.run_timer(w.sid)
    w.service.deliver = real
    w.service.run_timer(w.sid)
    assert w.alerted() == [0]


def test_keys_are_checked_and_secrets_stay_private():
    w = World()
    w.arm()
    w.call("GET", f"/sessions/{w.sid}", "wrong", None, 404)
    w.call("GET", f"/sessions/{w.sid}", "", None, 404)
    w.family(0, "ok", 403)
    w.bather("claim", 403)
    w.call("POST", f"/doors/{w.door}/contacts", "wrong", {"name": "X"}, 403)
    visible = json.dumps([w.get(), w.call("GET", f"/doors/{w.door}")])
    assert "chatId" not in visible and "console:" not in visible and "Hash" not in visible


def test_gives_up_loudly():
    w = World(contacts=("Ravi",))
    w.arm()
    states = [w.wake() for _ in range(T.max_rounds + 4)]
    assert states[-1] == "UNRESOLVED" and "112" in w.notifier.sent[-1][1]
    assert w.family(0, "safe")["state"] == "SAFE"


def test_telegram_invite_links_one_person_once():
    w = World()
    w.notifier.auto_link, w.service.bot_name = False, "bot"
    c = w.call("POST", f"/doors/{w.door}/contacts", w.admin, {"name": "Zoya"}, 201)
    assert not c["linked"]
    start = "/start " + c["inviteUrl"].split("start=")[1]
    linked = lambda: w.service.store.get(f"D#{w.door}", f"C#{c['id']}")["chatId"]
    for update in ({}, {"message": {"chat": {"id": 5}, "text": "/start"}}, {"edited_message": {}}):
        w.service.telegram_update(update)
    assert linked() is None
    w.service.telegram_update({"message": {"chat": {"id": 7}, "text": start}})
    w.service.telegram_update({"message": {"chat": {"id": 8}, "text": start}})
    assert linked() == 7


def test_answer_and_alarm_at_the_same_moment_end_in_one_state():
    for _ in range(100):
        w = World()
        w.arm()
        w.wake()
        w.now = w.get()["deadline"]
        jobs = [threading.Thread(target=lambda: w.service.run_timer(w.sid)) for _ in range(3)]
        jobs.append(threading.Thread(target=lambda: w.bather("ok")))
        random.shuffle(jobs)
        [j.start() for j in jobs]
        [j.join() for j in jobs]
        assert w.get()["state"] == "ARMED"  # the answer always stands, before or after the alarm
        assert sum(e["type"] == "ALERT" for e in w.get()["events"]) <= 1


def test_random_behaviour_never_leaves_silence_unnoticed():
    """Whatever people tap, an open session always has a future wake-up, and silence reaches family."""
    for seed in range(300):
        rng, w = random.Random(seed), World()
        w.arm()
        for _ in range(rng.randrange(25)):
            w.now += rng.randrange(70_000)
            if rng.random() < 0.5:
                w.service.run_timer(w.sid)
            elif rng.random() < 0.5:
                w.service.handle("POST", f"/sessions/{w.sid}/{rng.choice(['ok', 'help'])}", KEY, {})
            else:
                token = w.service.family_token(w.sid, rng.choice(w.people))
                w.service.handle("POST", f"/sessions/{w.sid}/{rng.choice(['claim', 'release'])}", token, {})
        w.notifier.sent.clear()
        silent_from = w.now
        while not w.alerted():
            assert w.wake() != "SAFE"
        assert w.now - silent_from <= 60_000 + T.knock + T.claim
