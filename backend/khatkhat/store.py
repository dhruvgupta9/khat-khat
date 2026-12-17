"""Where doors, contacts and sessions live. Memory for local runs, DynamoDB on AWS."""
import copy
import json
import threading

from .core import TERMINAL

DAY = 86_400
SESSION_DAYS = 7  # bathing times are private: sessions delete themselves


class Conflict(Exception):
    """Someone else saved first."""


class MemoryStore:
    def __init__(self):
        self.items, self.lock = {}, threading.RLock()

    def get(self, pk, sk="META"):
        with self.lock:
            return copy.deepcopy(self.items.get((pk, sk)))

    def put(self, pk, sk, item, ttl=None):
        with self.lock:
            self.items[(pk, sk)] = copy.deepcopy(item)

    def delete(self, pk, sk):
        with self.lock:
            self.items.pop((pk, sk), None)

    def query(self, pk, prefix):
        with self.lock:
            return [copy.deepcopy(v) for (p, s), v in self.items.items()
                    if p == pk and s.startswith(prefix)]

    def save_session(self, s, expected):
        """Save only if the stored version is `expected` (None: must not exist yet)."""
        with self.lock:
            current = self.items.get((f"S#{s['id']}", "META"))
            if (current["version"] if current else None) != expected:
                raise Conflict
            self.items[(f"S#{s['id']}", "META")] = copy.deepcopy(s)

    def open_sessions(self):
        with self.lock:
            return [v["id"] for (p, _), v in self.items.items()
                    if p.startswith("S#") and (v["state"] not in TERMINAL or v["outbox"])]


    def overdue(self, before):
        with self.lock:
            return [v["id"] for (p, _), v in self.items.items()
                    if p.startswith("S#") and v["state"] not in TERMINAL and v["deadline"] < before]


class DynamoStore:
    def __init__(self, table):
        self.table = table

    def get(self, pk, sk="META"):
        item = self.table.get_item(Key={"pk": pk, "sk": sk}, ConsistentRead=True).get("Item")
        return json.loads(item["body"]) if item else None

    def put(self, pk, sk, item, ttl=None):
        row = {"pk": pk, "sk": sk, "body": json.dumps(item)}
        if ttl:
            row["ttl"] = int(ttl)
        self.table.put_item(Item=row)

    def delete(self, pk, sk):
        self.table.delete_item(Key={"pk": pk, "sk": sk})

    def query(self, pk, prefix):
        from boto3.dynamodb.conditions import Key
        rows = self.table.query(KeyConditionExpression=Key("pk").eq(pk) & Key("sk").begins_with(prefix),
                                ConsistentRead=True)["Items"]
        return [json.loads(r["body"]) for r in rows]

    def save_session(self, s, expected):
        row = {"pk": f"S#{s['id']}", "sk": "META", "body": json.dumps(s), "version": s["version"],
               "state": s["state"], "ttl": s["createdAt"] // 1000 + SESSION_DAYS * DAY}
        if s["state"] not in TERMINAL:
            row |= {"open": "yes", "due": s["deadline"]}  # puts it in the index that overdue() reads
        if expected is None:
            condition = {"ConditionExpression": "attribute_not_exists(pk)"}
        else:
            condition = {"ConditionExpression": "version = :v", "ExpressionAttributeValues": {":v": expected}}
        try:
            self.table.put_item(Item=row, **condition)
        except self.table.meta.client.exceptions.ConditionalCheckFailedException:
            raise Conflict

    def overdue(self, before):
        from boto3.dynamodb.conditions import Key
        rows = self.table.query(IndexName="open", Limit=50,
                                KeyConditionExpression=Key("open").eq("yes") & Key("due").lt(before))["Items"]
        return [r["pk"].removeprefix("S#") for r in rows]


def update_session(store, session_id, change):
    """Load, change, save. If someone saved in between, start again from their version."""
    for _ in range(12):
        s = store.get(f"S#{session_id}")
        if s is None:
            return None
        before = json.dumps(s, sort_keys=True)
        change(s)
        if json.dumps(s, sort_keys=True) == before:
            return s
        expected = s["version"]
        s["version"] += 1
        try:
            store.save_session(s, expected)
            return s
        except Conflict:
            continue
    raise Conflict
