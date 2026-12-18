"""Runs Khat-Khat on this computer with AWS's own local tools: python run_local.py

The code and template are the ones we deploy. SAM CLI runs the Lambda functions and the API,
DynamoDB Local holds the data, and Step Functions Local runs one timer per bath.
Needs Docker, SAM CLI, cloudflared, Node, and .env with the Telegram bot details.

While it runs, anyone with the printed web address can open the app. Ctrl+C stops everything.
With --pc-only nothing is shared: there is no web address and no Telegram, so use /demo.
"""
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import boto3
import yaml

import deploy

NAME, REGION, ACCOUNT = "khatkhat", "ap-southeast-2", "123456789012"
WEB, API, LAMBDA, STEPS, DB = 5200, 5201, 5202, 5203, 5204  # ports
FILES = deploy.ROOT / ".local"
FAKE = {"AWS_ACCESS_KEY_ID": "local", "AWS_SECRET_ACCESS_KEY": "local", "AWS_DEFAULT_REGION": REGION,
        "AWS_REGION": REGION, "SAM_CLI_TELEMETRY": "0"}  # so nothing here can reach a real AWS account
LAMBDA_IMAGE = "public.ecr.aws/lambda/python:3.13-x86_64"


def client(service, port):
    return boto3.client(service, endpoint_url=f"http://127.0.0.1:{port}", region_name=REGION,
                        aws_access_key_id="local", aws_secret_access_key="local")


def docker(*args, check=True):
    done = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8")
    if check and done.returncode:
        sys.exit(f"Docker could not do `{args[0]}`: {done.stderr.strip()}")
    return done.stdout.split()


def clean():
    """Removes our containers, also those left by a run that was cut off. The data volume stays."""
    ours = docker("ps", "-aq", "--filter", f"network={NAME}", check=False)
    if ours:
        docker("rm", "-f", *ours, check=False)


def stop(process):
    if os.name == "nt":  # sam.exe only starts the real program, so stop that one too
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
    else:
        process.terminate()


def wait_for(what, ready, seconds=120):
    end = time.time() + seconds
    while True:
        try:
            return ready()
        except Exception as error:
            if time.time() > end:
                sys.exit(f"{what} did not start ({type(error).__name__}). See the logs in {FILES}.")
            time.sleep(0.5)


def call_api(method, path, body=b"", headers=None):
    link = http.client.HTTPConnection("127.0.0.1", API, timeout=30)
    try:
        link.request(method, path, body, headers or {})
        reply = link.getresponse()
        return reply.status, reply.read()
    finally:
        link.close()


class Site(SimpleHTTPRequestHandler):
    """The web app, with the API under /api so that one address serves both."""
    protocol_version = "HTTP/1.1"

    def __init__(self, *args):
        super().__init__(*args, directory=str(FILES / "web"))

    def do_GET(self):
        if self.path.startswith("/api/"):
            return self.forward()
        if "." not in self.path.split("?")[0]:
            self.path = "/index.html"  # every page address is handled by the single web page
        super().do_GET()

    def forward(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if not self.path.startswith("/api/"):
            return self.send_error(404)
        sent = {name: self.headers[name] for name in ("Authorization", "Content-Type") if self.headers[name]}
        try:
            status, data = call_api(self.command, self.path.removeprefix("/api"), body, sent)
        except OSError:
            status, data = 503, b'{"error": "busy", "message": "Please try again."}'
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_POST = do_DELETE = forward

    def log_message(self, *args):
        pass


def forever(job, every=0):
    def loop():
        while True:
            try:
                job()
            except Exception as error:  # the type only: the text could hold the bot token
                print(f"  {job.__name__}: {type(error).__name__}, trying again", flush=True)
                time.sleep(3)
            time.sleep(every)
    threading.Thread(target=loop, daemon=True).start()


def start_tunnel():
    """A temporary https address, so that phones and Telegram links can reach this computer."""
    log, empty = FILES / "tunnel.log", FILES / "tunnel.yml"
    empty.write_text("")  # otherwise it would read the settings of someone's other tunnel
    for _ in range(10):  # it gives up at the first network problem, so start it again
        with log.open("w") as out:
            process = subprocess.Popen(["cloudflared", "tunnel", "--config", str(empty), "--protocol", "http2",
                                        "--no-autoupdate", "--url", f"http://127.0.0.1:{WEB}"], stdout=out, stderr=out)
        end = time.time() + 60
        while process.poll() is None and time.time() < end:
            found = re.search(r"https://[a-z0-9]+-[a-z0-9-]+\.trycloudflare\.com", log.read_text())
            if found:
                return process, found[0]
            time.sleep(0.5)
        stop(process)
        print("  Could not reach Cloudflare, trying again...", flush=True)
        time.sleep(5)
    sys.exit("Could not reach Cloudflare. Check the internet connection, or use --pc-only.")


def telegram(token, method, **body):
    """Like the one in deploy.py, but a short network problem does not end the run."""
    for tries_left in reversed(range(10)):
        try:
            return deploy.telegram(token, method, **body)
        except SystemExit:
            if not tries_left:
                raise
            print("  Could not reach Telegram, trying again...", flush=True)
            time.sleep(3)


def announce_tunnel(web_url):
    """Prints the address once phones can use it, usually after a minute but sometimes after many.
    Asking for it too early makes the network remember that it does not exist, so this first asks
    Cloudflare whether it is known."""
    question = urllib.request.Request(
        f"https://cloudflare-dns.com/dns-query?name={web_url.removeprefix('https://')}&type=A",
        headers={"Accept": "application/dns-json"})
    start, known = time.time(), False
    reminder = start + 60
    while True:
        try:
            if not known:
                with urllib.request.urlopen(question, timeout=10) as reply:
                    known = "Answer" in json.load(reply)
            if known:
                urllib.request.urlopen(web_url, timeout=10).close()
                print(f"\nReady for phones too. Open this on the computer and on phones:\n  {web_url}\n  {web_url}/demo\n",
                      flush=True)
                return
        except (OSError, ValueError, http.client.HTTPException):
            pass
        if time.time() > reminder:
            print(f"  Phone address: still waiting for Cloudflare ({round((time.time() - start) / 60)} min)", flush=True)
            reminder += 60
        time.sleep(3)


def start_containers():
    if NAME not in docker("network", "ls", "--format", "{{.Name}}"):
        docker("network", "create", NAME)
    common = ["run", "-d", "--rm", "--network", NAME]
    docker(*common, "--name", f"{NAME}-db", "-p", f"127.0.0.1:{DB}:8000", "-u", "root", "-v", f"{NAME}-db:/data",
           "amazon/dynamodb-local", "-jar", "DynamoDBLocal.jar", "-sharedDb", "-dbPath", "/data")
    docker(*common, "--name", f"{NAME}-steps", "-p", f"127.0.0.1:{STEPS}:8083",
           "-e", f"LAMBDA_ENDPOINT=http://host.docker.internal:{LAMBDA}", "-e", f"AWS_DEFAULT_REGION={REGION}",
           "-e", f"AWS_ACCOUNT_ID={ACCOUNT}", "-e", "AWS_ACCESS_KEY_ID=local", "-e", "AWS_SECRET_ACCESS_KEY=local",
           "amazon/aws-stepfunctions-local")


def create_table():
    """From the same template that we deploy."""
    class Template(yaml.SafeLoader):
        """Reads the file without caring what !Ref and !GetAtt mean. The table has none."""
    Template.add_multi_constructor("!", lambda loader, tag, node: tag)
    resources = yaml.load((deploy.ROOT / "backend/template.yaml").read_text("utf-8"), Template)["Resources"]
    db, table = client("dynamodb", DB), resources["Table"]["Properties"]
    table.pop("TimeToLiveSpecification")
    tables = wait_for("DynamoDB Local", lambda: db.list_tables()["TableNames"])
    if NAME not in tables:
        db.create_table(TableName=NAME, **table)


def create_timer():
    steps = client("stepfunctions", STEPS)
    definition = (deploy.ROOT / "backend/timer.asl.json").read_text("utf-8").replace(
        "${TimerFunctionArn}", f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:TimerFunction")
    wait_for("Step Functions Local", steps.list_state_machines)
    return steps.create_state_machine(name=NAME, definition=definition,
                                      roleArn=f"arn:aws:iam::{ACCOUNT}:role/local")["stateMachineArn"]


def start_sam(folder, values, web_url, timer):
    source = deploy.lambda_source(folder)
    template = source / "template.yaml"
    text = template.read_text("utf-8")
    for old, new in (("Architectures: [arm64]", "Architectures: [x86_64]"),
                     ("        TABLE: !Ref Table\n", "        TABLE: !Ref Table\n"
                      "        AWS_ENDPOINT_URL_DYNAMODB: local\n        AWS_ENDPOINT_URL_SFN: local\n")):
        assert text.count(old) == 1, f"template.yaml no longer has {old!r}"
        text = text.replace(old, new)
    template.write_text(text, "utf-8")
    # A file, so the secrets never appear in a command line.
    settings = folder / "env.json"
    settings.write_text(json.dumps({"Parameters": {
        "TABLE": NAME, "STATE_MACHINE_ARN": timer, "WEB_URL": web_url,
        "AWS_ENDPOINT_URL_DYNAMODB": f"http://{NAME}-db:8000", "AWS_ENDPOINT_URL_SFN": f"http://{NAME}-steps:8083",
        **{k: values[k] for k in ("TELEGRAM_BOT", "TELEGRAM_TOKEN", "LINK_SECRET", "WEBHOOK_SECRET")}}}))

    def sam(command, port):
        with (FILES / f"{command}.log").open("w") as out:
            return subprocess.Popen(
                [shutil.which("sam"), "local", command, "--template", str(template), "--port", str(port),
                 "--env-vars", str(settings), "--docker-network", NAME, "--warm-containers", "EAGER",
                 # Not "localhost": Windows tries IPv6 first, which makes every request a second slower.
                 "--skip-pull-image", "--container-host", "127.0.0.1"], stdout=out, stderr=out, env={**os.environ, **FAKE}, cwd=source)
    return sam("start-api", API), sam("start-lambda", LAMBDA)


def build_web():
    npm = shutil.which("npm")
    if not (deploy.ROOT / "web/node_modules").exists():
        subprocess.run([npm, "ci"], cwd=deploy.ROOT / "web", check=True)
    subprocess.run([npm, "run", "build", "--", "--outDir", str(FILES / "web"), "--emptyOutDir"],
                   cwd=deploy.ROOT / "web", check=True, stdout=subprocess.DEVNULL,
                   env={**os.environ, "VITE_API_URL": "/api"})


def telegram_inbox(values):
    """On AWS, Telegram calls our API. It cannot call this computer, so we ask it for news instead."""
    token, seen = values["TELEGRAM_TOKEN"], 0

    def telegram():
        nonlocal seen
        try:
            updates = deploy.telegram(token, "getUpdates", offset=seen, timeout=10, allowed_updates=["message"])
        except SystemExit:
            raise ConnectionError from None
        for update in updates:
            call_api("POST", "/telegram", json.dumps(update).encode(), {
                "Content-Type": "application/json", "X-Telegram-Bot-Api-Secret-Token": values["WEBHOOK_SECRET"]})
            seen = update["update_id"] + 1
    return telegram


def show_timers(timer):
    """Prints what Step Functions is doing, one line per step."""
    steps, shown = client("stepfunctions", STEPS), {}

    def timers():
        for run in steps.list_executions(stateMachineArn=timer)["executions"]:
            arn, name = run["executionArn"], run["name"][:6]
            if shown.get(arn) == "over":
                continue
            events = steps.get_execution_history(executionArn=arn, maxResults=1000)["events"]
            for event in events[shown.get(arn, 0):]:
                step = event.get("stateEnteredEventDetails", {}).get("name")
                if step == "Sleep":
                    until = json.loads(event["stateEnteredEventDetails"]["input"])["step"]
                    step = f"{until['state']}, sleeping until {until['wakeAt'][11:19]} UTC"
                if step and step != "Finished?":
                    print(f"  Step Functions  {name}  {step}", flush=True)
            shown[arn] = len(events)
            if run["status"] != "RUNNING":
                print(f"  Step Functions  {name}  {run['status']}", flush=True)
                shown[arn] = "over"
    return timers


def watchdog():
    """On AWS, EventBridge does this every minute."""
    reply = client("lambda", LAMBDA).invoke(FunctionName="WatchdogFunction", Payload=b"{}")
    stepped_in = json.loads(reply["Payload"].read())["steppedIn"]
    if stepped_in:
        print(f"  Watchdog  raised the alarm for {stepped_in} broken timer(s)", flush=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    values, processes, webhook = deploy.settings(), [], ""
    phones = "--pc-only" not in sys.argv
    token = values["TELEGRAM_TOKEN"]
    for tool in ("docker", "sam", "cloudflared", "npm"):
        if not shutil.which(tool):
            sys.exit(f"{tool} is not installed.")
    if subprocess.run(["docker", "info"], capture_output=True).returncode:
        print("Starting Docker...", flush=True)
        subprocess.run(["docker", "desktop", "start"], capture_output=True)
        wait_for("Docker", lambda: subprocess.run(["docker", "info"], capture_output=True, check=True), 180)
    FILES.mkdir(exist_ok=True)
    clean()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        try:
            print("1/4 Web app...", flush=True)
            build_web()
            threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", WEB), Site).serve_forever, daemon=True).start()
            web_url = f"http://localhost:{WEB}"
            if phones:
                tunnel, web_url = start_tunnel()
                processes.append(tunnel)
            print("2/4 DynamoDB Local and Step Functions Local...", flush=True)
            start_containers()
            create_table()
            timer = create_timer()
            print("3/4 Lambda functions, in SAM CLI...", flush=True)
            if not docker("images", "-q", LAMBDA_IMAGE):
                docker("pull", "-q", LAMBDA_IMAGE)
            processes += start_sam(Path(temp), values, web_url, timer)
            wait_for("The API", lambda: json.loads(call_api("GET", "/doors/none")[1])["error"], 240)
            wait_for("Lambda", watchdog, 240)
            print("4/4 Telegram...", flush=True)
            if phones:
                webhook = telegram(token, "getWebhookInfo")["url"]
                telegram(token, "deleteWebhook")
                forever(telegram_inbox(values))
            forever(show_timers(timer), 0.5)
            forever(watchdog, 60)
            local = f"http://localhost:{WEB}"
            print(f"\nReady on this computer:\n  {local}\n  {local}/demo\n"
                  "Leave this window open. Ctrl+C stops everything.\n", flush=True)
            if phones:
                print("The address for phones is being set up. It will appear here when it works.", flush=True)
                threading.Thread(target=announce_tunnel, args=(web_url,), daemon=True).start()
            while all(p.poll() is None for p in processes):
                time.sleep(1)
            print("Something stopped by itself. See the logs in .local.")
        except KeyboardInterrupt:
            print("\nStopping...", flush=True)
        finally:
            for process in processes:
                stop(process)
            clean()
            if webhook:  # give Telegram back to the AWS version
                telegram(token, "setWebhook", url=webhook, secret_token=values["WEBHOOK_SECRET"],
                         allowed_updates=["message"])


if __name__ == "__main__":
    main()
