"""The Lambda handlers against a simulated AWS (moto)."""
import json
import sys
from datetime import datetime
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

sys.path.insert(0, str(Path(__file__).parents[1]))
from khatkhat.store import Conflict

KEY = "k" * 40


@pytest.fixture
def aws(monkeypatch):
    env = {"AWS_ACCESS_KEY_ID": "x", "AWS_SECRET_ACCESS_KEY": "x", "AWS_DEFAULT_REGION": "ap-south-1",
           "TABLE": "t", "WEB_URL": "https://web", "TELEGRAM_BOT": "bot", "TELEGRAM_TOKEN": "none",
           "LINK_SECRET": "s" * 32, "WEBHOOK_SECRET": "w" * 32}
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    with mock_aws():
        boto3.client("dynamodb").create_table(
            TableName="t", BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": k, "AttributeType": t}
                                  for k, t in (("pk", "S"), ("sk", "S"), ("open", "S"), ("due", "N"))],
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
            GlobalSecondaryIndexes=[{"IndexName": "open", "Projection": {"ProjectionType": "KEYS_ONLY"}, "KeySchema": [
                {"AttributeName": "open", "KeyType": "HASH"}, {"AttributeName": "due", "KeyType": "RANGE"}]}])
        machine = boto3.client("stepfunctions").create_state_machine(
            name="timer", roleArn="arn:aws:iam::123456789012:role/r",
            definition=json.dumps({"StartAt": "A", "States": {"A": {"Type": "Succeed"}}}))
        monkeypatch.setenv("STATE_MACHINE_ARN", machine["stateMachineArn"])
        from khatkhat import aws as module
        module.service.cache_clear()
        sent = []
        monkeypatch.setattr(module.TelegramNotifier, "send", lambda self, *a: sent.append(a))
        module.sent = sent
        yield module
        module.service.cache_clear()


def call(aws, method, path, key="", body=None, expect=200, headers=None):
    event = {"rawPath": path, "body": json.dumps(body) if body is not None else None,
             "headers": {"authorization": f"Bearer {key}", **(headers or {})},
             "requestContext": {"http": {"method": method}}}
    reply = aws.api(event, None)
    assert reply["statusCode"] == expect, reply["body"]
    return json.loads(reply["body"])


def test_whole_story_on_aws(aws):
    door = call(aws, "POST", "/doors", body={"name": "स्नानघर", "lang": "hi"}, expect=201)
    path, admin = f"/doors/{door['door']}", door["adminKey"]
    contact = call(aws, "POST", path + "/contacts", admin, {"name": "रवि"}, 201)
    start = {"message": {"chat": {"id": 99}, "text": "/start " + contact["inviteUrl"].split("start=")[1]}}
    call(aws, "POST", "/telegram", body=start, expect=403)
    call(aws, "POST", "/telegram", body=start, headers={"x-telegram-bot-api-secret-token": "w" * 32})
    assert call(aws, "GET", path)["contacts"][0]["linked"]
    assert call(aws, "POST", path + "/test", admin)["results"][0]["delivered"]

    arm = {"requestId": "r", "batherKey": KEY, "bather": "आशा", "checkAfterSeconds": 20}
    session = call(aws, "POST", path + "/sessions", body=arm, expect=201)
    assert call(aws, "POST", path + "/sessions", body=arm, expect=201)["id"] == session["id"]
    runs = boto3.client("stepfunctions").list_executions(stateMachineArn=__import__("os").environ["STATE_MACHINE_ARN"])
    assert len(runs["executions"]) == 1

    service, sid = aws.service(), session["id"]
    real = service.clock
    step = aws.timer({"sessionId": sid}, None)
    wake = datetime.fromisoformat(step["wakeAt"]).timestamp() * 1000
    assert step["state"] == "ARMED" and round(wake) == session["deadline"]
    for expected in ("KNOCKING", "ALERTING"):
        at = call(aws, "GET", f"/sessions/{sid}", KEY)["deadline"]
        service.clock = lambda: at
        assert aws.timer({"sessionId": sid}, None)["state"] == expected
    service.clock = real
    chat, text, url, _ = aws.sent[-1]
    assert chat == 99 and "आशा" in text
    token = url.split("#")[1]
    call(aws, "POST", f"/sessions/{sid}/claim", token)
    assert call(aws, "POST", f"/sessions/{sid}/safe", token)["state"] == "SAFE"
    assert aws.timer({"sessionId": sid}, None) == {"done": True}


def test_watchdog_finds_overdue_baths_until_they_end(aws):
    store = aws.service().store
    s = {"id": "a", "version": 0, "state": "ARMED", "createdAt": 0, "deadline": 5}
    store.save_session(s, None)
    assert store.overdue(5) == [] and store.overdue(6) == ["a"]
    store.save_session({**s, "version": 1, "state": "SAFE"}, 0)
    assert store.overdue(6) == []

    body = {"requestId": "r", "batherKey": KEY, "lang": "en"}
    sid = call(aws, "POST", "/demo", body=body, expect=201)["session"]["id"]
    assert aws.watchdog({}, None) == {"steppedIn": 0}
    aws.service().clock = lambda: call_time
    call_time = store.get(f"S#{sid}")["deadline"] + 30_000
    assert aws.watchdog({}, None) == {"steppedIn": 1}
    assert store.get(f"S#{sid}")["state"] == "KNOCKING"
    runs = boto3.client("stepfunctions").list_executions(stateMachineArn=__import__("os").environ["STATE_MACHINE_ARN"])
    assert len(runs["executions"]) == 2  # the first timer, and the replacement


def test_old_version_cannot_overwrite_a_newer_one(aws):
    store = aws.service().store
    s = {"id": "a", "version": 0, "state": "ARMED", "createdAt": 0, "deadline": 5}
    store.save_session(s, None)
    with pytest.raises(Conflict):
        store.save_session(s, None)
    store.save_session({**s, "version": 1}, 0)
    with pytest.raises(Conflict):
        store.save_session({**s, "version": 1}, 0)


def test_missing_session_ends_the_timer(aws):
    assert aws.timer({"sessionId": "gone"}, None) == {"done": True}
