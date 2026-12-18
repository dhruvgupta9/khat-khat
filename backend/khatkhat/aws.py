"""Lambda entry points."""
import base64
import hmac
import json
import os
from datetime import datetime, timezone
from functools import cache

import boto3

from .notify import TelegramNotifier
from .service import Service
from .store import DynamoStore


@cache
def step_functions():
    return boto3.client("stepfunctions")


def start_timer(session_id, first):
    # The first timer is named after the session, so arming twice starts only one.
    sfn = step_functions()
    name = {"name": session_id} if first else {}
    try:
        sfn.start_execution(stateMachineArn=os.environ["STATE_MACHINE_ARN"],
                            input=json.dumps({"sessionId": session_id}), **name)
    except sfn.exceptions.ExecutionAlreadyExists:
        pass


@cache
def service():
    e = os.environ
    return Service(DynamoStore(boto3.resource("dynamodb").Table(e["TABLE"])),
                   TelegramNotifier(e["TELEGRAM_TOKEN"]), e["LINK_SECRET"], e["WEB_URL"],
                   start_timer, bot_name=e["TELEGRAM_BOT"])


def reply(status, body):
    return {"statusCode": status, "body": json.dumps(body, ensure_ascii=False),
            "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"}}


def api(event, context):
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw)
    try:
        body = json.loads(raw)
    except ValueError:
        return reply(400, {"error": "bad_request", "message": "Invalid JSON."})
    headers, path = {k.lower(): v for k, v in event["headers"].items()}, event["rawPath"]
    if path == "/telegram":
        given = headers.get("x-telegram-bot-api-secret-token", "")
        if not hmac.compare_digest(given.encode(), os.environ["WEBHOOK_SECRET"].encode()):
            return reply(403, {"error": "forbidden", "message": "Not allowed."})
        service().telegram_update(body)
        return reply(200, {"ok": True})
    key = headers.get("authorization", "").removeprefix("Bearer ").strip()
    return reply(*service().handle(event["requestContext"]["http"]["method"], path, key, body))


def watchdog(event, context):
    """The backup: runs every minute, in case a state machine stopped or never ran."""
    return {"steppedIn": service().watchdog()}


def timer(event, context):
    """One step of the state machine: act if something is due, then say when to wake next."""
    session, wake = service().run_timer(event["sessionId"])
    if wake is None:
        return {"done": True}
    at = datetime.fromtimestamp(wake / 1000, timezone.utc).isoformat(timespec="milliseconds")
    return {"done": False, "state": session["state"], "wakeAt": at.replace("+00:00", "Z")}
