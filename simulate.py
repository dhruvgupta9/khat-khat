"""Runs 100 timers against the live AWS backend and reports what happened: python simulate.py

60 phones vanish right after starting, 20 people answer the knock, and 20 answer at the
exact moment their family is due to be alerted. Every start is sent twice, as a phone with
a bad connection would. Nobody real is messaged: the one contact is a fake Telegram chat.
"""
import json
import random
import statistics
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import deploy

KINDS = ["vanish"] * 60 + ["answer"] * 20 + ["last moment"] * 20
GAP = 0.25  # seconds between starts
API = ""


def call(method, path, key="", body=None, **headers):
    request = urllib.request.Request(API + path, json.dumps(body or {}).encode() if method == "POST" else None, {
        "Authorization": f"Bearer {key}", "Content-Type": "application/json", **headers}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            return reply.status, json.load(reply)
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def insist(method, path, key):
    """Like the web app, asks again when the server is busy. Returns (status, reply, busy replies)."""
    for busy in range(20):
        status, reply = call(method, path, key)
        if status < 429:
            break
        time.sleep(0.7)
    return status, reply, busy


def sleep_until(moment):
    time.sleep(max(0, moment - time.time()))


def one_bath(job):
    number, kind, begin, door = job
    sleep_until(begin + number * GAP)
    key = uuid.uuid4().hex * 2
    body = {"requestId": uuid.uuid4().hex, "batherKey": key, "bather": f"Test {number}", "checkAfterSeconds": 20}
    with ThreadPoolExecutor(2) as twice:
        replies = list(twice.map(lambda _: call("POST", f"/doors/{door}/sessions", body=body), range(2)))
    started = [session for status, session in replies if status == 201]
    result = {"kind": kind, "refused": 2 - len(started), "ids": sorted({s["id"] for s in started}), "events": []}
    if not started:
        return result
    path, start = f"/sessions/{started[0]['id']}", time.time()

    if kind != "vanish":
        sleep_until(start + 24)
        sent = time.time()
        _, now, _ = insist("GET", path, key)
        if kind == "answer":
            time.sleep(random.uniform(0, 30))
        else:
            # Server time is read halfway through the round trip, and the answer needs half a trip too.
            sleep_until(sent + (now["deadline"] - now["serverNow"]) / 1000 + random.uniform(-0.2, 0.4))
        result["answered"], _, result["busy"] = insist("POST", path + "/ok", key)
        time.sleep(5)
    else:
        sleep_until(start + 85)  # after the alert, before it is repeated
    result["events"] = insist("GET", path, key)[1].get("events", [])
    result["closed"] = insist("POST", path + "/out", key)[1].get("state") == "SAFE"
    return result


def main():
    global API
    values = deploy.settings()
    outputs = deploy.aws("cloudformation", "describe-stacks", "--stack-name", deploy.STACK)["Stacks"][0]["Outputs"]
    API = next(o["OutputValue"] for o in outputs if o["OutputKey"] == "ApiUrl")
    _, door = call("POST", "/doors", body={"name": "Simulation", "lang": "en"})
    _, contact = call("POST", f"/doors/{door['door']}/contacts", door["adminKey"], {"name": "Nobody"})
    call("POST", "/telegram", body={"message": {"chat": {"id": 1}, "text": "/start " + contact["inviteUrl"].split("=")[1]}},
         **{"X-Telegram-Bot-Api-Secret-Token": values["WEBHOOK_SECRET"]})

    begin, kinds = time.time() + 1, random.sample(KINDS, len(KINDS))
    with ThreadPoolExecutor(len(kinds)) as pool:
        results = list(pool.map(one_bath, [(i, kind, begin, door["door"]) for i, kind in enumerate(kinds)]))
    Path("simulation.json").write_text(json.dumps(results, indent=1))

    def count(result, name):
        return sum(e["type"] == name for e in result["events"])

    def late(name):
        times = [e["lateMs"] for r in results for e in r["events"] if e["type"] == name]
        return (f"{len(times)}, typical {statistics.median(times) / 1000:.2f} s late, "
                f"worst {max(times) / 1000:.2f} s") if times else "none"

    vanish, answer, last = ([r for r in results if r["kind"] == k] for k in ("vanish", "answer", "last moment"))
    print(f"Timers started:                      {sum(bool(r['ids']) for r in results)} of {len(results)}")
    print(f"Start requests refused:              {sum(r['refused'] for r in results)} of {2 * len(results)}")
    print(f"Starts that made two timers:         {sum(len(r['ids']) > 1 for r in results)}")
    print(f"Knocks:                              {late('KNOCK')}")
    print(f"Alerts:                              {late('ALERT')}")
    print(f"Vanished phones, family alerted:     {sum(count(r, 'ALERT') > 0 for r in vanish)} of {len(vanish)}")
    print(f"Alerted more than once:              {sum(count(r, 'ALERT') > 1 for r in results)}")
    print(f"Answered in time, alerted anyway:    {sum(count(r, 'ALERT') > 0 for r in answer)} of {len(answer)}")
    print(f"Last-moment answers, accepted:       {sum(r.get('answered') == 200 for r in last)} of {len(last)}")
    print(f"  of those, before any alert:        {sum(count(r, 'ALERT') == 0 for r in last)}")
    print(f"Answers that met a busy server:      {sum(r.get('busy', 0) > 0 for r in results)} of {len(answer + last)}")
    print(f"Closed at the end:                   {sum(r.get('closed', False) for r in results)} of {len(results)}")


if __name__ == "__main__":
    main()
