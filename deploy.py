"""Deploys Khat-Khat to AWS: python deploy.py

Needs: AWS CLI signed in (aws login), Node, and .env with the Telegram bot details.
Safe to run again after any change. Secrets stay in .env, which git ignores.
"""
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent
ENV = ROOT / ".env"
REGION, STACK, APP, BRANCH = "ap-southeast-2", "khatkhat", "khat-khat", "main"
AWS = shutil.which("aws") or next(  # a terminal opened before the install does not know the path yet
    (str(p) for base in ("ProgramFiles", "LOCALAPPDATA") for p in [
        Path(os.environ.get(base, ""), "Amazon/AWSCLIV2/aws.exe"),
        Path(os.environ.get(base, ""), "Programs/Amazon/AWSCLIV2/aws.exe")] if p.exists()), "aws")


def aws(*args, quiet=False):
    done = subprocess.run([AWS, *args, "--region", REGION, "--output", "json"],
                          capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        if quiet:
            return None
        sys.exit(f"\nAWS refused `{args[0]} {args[1]}`:\n{done.stderr.strip()}")
    return json.loads(done.stdout) if done.stdout.strip().startswith(("{", "[")) else {}


def settings():
    if not ENV.exists():
        sys.exit("Copy .env.example to .env and fill in the Telegram bot details first.")
    values = dict(re.findall(r"^([A-Z_]+)=[ \t]*(.*?)[ \t]*$", ENV.read_text(encoding="utf-8-sig"), re.M))
    for name in ("TELEGRAM_BOT", "TELEGRAM_TOKEN"):
        if not values.get(name):
            sys.exit(f"{name} is empty in .env")
    values["TELEGRAM_BOT"] = values["TELEGRAM_BOT"].removeprefix("@")
    for name in ("LINK_SECRET", "WEBHOOK_SECRET"):  # made once, then kept
        if not values.get(name):
            values[name] = secrets.token_hex(32)
            text = ENV.read_text(encoding="utf-8-sig").rstrip("\n")
            ENV.write_text(f"{text}\n{name}={values[name]}\n", encoding="utf-8")
    return values


def telegram(token, method, **body):
    request = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}",
                                     json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=15) as reply:
            return json.load(reply)["result"]
    except OSError as error:  # never print the address: it contains the token
        sys.exit(f"Telegram refused {method} ({type(error).__name__}). Check TELEGRAM_TOKEN in .env.")


def hosting():
    """The Amplify app that serves the web pages."""
    apps = aws("amplify", "list-apps")["apps"]
    app = next((a for a in apps if a["name"] == APP), None)
    if not app:
        # Every page address is handled by the single web page, except real files.
        pages = r"</^[^.]+$|\.(?!(css|js|svg|png|ico|woff2|mp3|json|txt|map)$)([^.]+$)/>"
        rules = [{"source": pages, "target": "/index.html", "status": "200"}]
        app = aws("amplify", "create-app", "--name", APP, "--platform", "WEB",
                  "--custom-rules", json.dumps(rules))["app"]
    if not aws("amplify", "get-branch", "--app-id", app["appId"], "--branch-name", BRANCH, quiet=True):
        aws("amplify", "create-branch", "--app-id", app["appId"], "--branch-name", BRANCH)
    return app["appId"], f"https://{BRANCH}.{app['defaultDomain']}"


def lambda_source(folder):
    """A copy of only what Lambda needs."""
    source = folder / "backend"
    shutil.copytree(ROOT / "backend" / "khatkhat", source / "khatkhat",
                    ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("template.yaml", "timer.asl.json"):
        shutil.copy(ROOT / "backend" / name, source)
    return source


def backend(values, web_url, folder):
    account = aws("sts", "get-caller-identity")["Account"]
    bucket = f"khatkhat-deploy-{account}"
    if aws("s3api", "head-bucket", "--bucket", bucket, quiet=True) is None:
        aws("s3api", "create-bucket", "--bucket", bucket,
            "--create-bucket-configuration", f"LocationConstraint={REGION}")
    source = lambda_source(folder)
    packaged = folder / "packaged.yaml"
    aws("cloudformation", "package", "--template-file", str(source / "template.yaml"),
        "--s3-bucket", bucket, "--output-template-file", str(packaged))
    # A file, so the secrets never appear in a command line.
    parameters = folder / "parameters.json"
    parameters.write_text(json.dumps([f"{k}={v}" for k, v in {
        "WebUrl": web_url, "TelegramBot": values["TELEGRAM_BOT"], "TelegramToken": values["TELEGRAM_TOKEN"],
        "LinkSecret": values["LINK_SECRET"], "WebhookSecret": values["WEBHOOK_SECRET"]}.items()]))
    aws("cloudformation", "deploy", "--template-file", str(packaged), "--stack-name", STACK,
        "--capabilities", "CAPABILITY_IAM", "CAPABILITY_AUTO_EXPAND", "--no-fail-on-empty-changeset",
        "--parameter-overrides", parameters.as_uri().replace("file:///", "file://"))
    outputs = aws("cloudformation", "describe-stacks", "--stack-name", STACK)["Stacks"][0]["Outputs"]
    return next(o["OutputValue"] for o in outputs if o["OutputKey"] == "ApiUrl")


def website(app_id, api_url, folder):
    npm = shutil.which("npm")
    if not (ROOT / "web" / "node_modules").exists():
        subprocess.run([npm, "ci"], cwd=ROOT / "web", check=True)
    subprocess.run([npm, "run", "build"], cwd=ROOT / "web", check=True, stdout=subprocess.DEVNULL,
                   env={**os.environ, "VITE_API_URL": api_url})
    dist, archive = ROOT / "web" / "dist", folder / "web.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for file in dist.rglob("*"):
            if file.is_file():
                z.write(file, file.relative_to(dist).as_posix())
    job = aws("amplify", "create-deployment", "--app-id", app_id, "--branch-name", BRANCH)
    urllib.request.urlopen(urllib.request.Request(job["zipUploadUrl"], archive.read_bytes(), method="PUT",
                                                  headers={"Content-Type": "application/zip"}), timeout=120).close()
    aws("amplify", "start-deployment", "--app-id", app_id, "--branch-name", BRANCH, "--job-id", job["jobId"])
    for _ in range(60):
        status = aws("amplify", "get-job", "--app-id", app_id, "--branch-name", BRANCH,
                     "--job-id", job["jobId"])["job"]["summary"]["status"]
        if status in ("SUCCEED", "FAILED", "CANCELLED"):
            break
        time.sleep(3)
    if status != "SUCCEED":
        sys.exit(f"The web app did not publish: {status}")


def check_browser_access(web_url, api_url):
    """Browsers ask permission with OPTIONS first. Scripts do not, so only this would notice it failing."""
    request = urllib.request.Request(f"{api_url}/doors", method="OPTIONS", headers={
        "Origin": web_url, "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,content-type"})
    try:
        urllib.request.urlopen(request, timeout=15).close()
    except OSError as error:
        sys.exit(f"Browsers cannot use the API: {error}")


def check_watchdog(folder):
    """It reads an index that DynamoDB builds in the background, which takes minutes the first time."""
    name = aws("cloudformation", "describe-stack-resource", "--stack-name", STACK, "--logical-resource-id",
               "WatchdogFunction")["StackResourceDetail"]["PhysicalResourceId"]
    for _ in range(60):
        if "FunctionError" not in aws("lambda", "invoke", "--function-name", name, str(folder / "reply.json")):
            return
        time.sleep(10)
    sys.exit("The watchdog is failing, so a broken timer would go unnoticed. See its log in CloudWatch.")


def main():
    values = settings()
    bot = telegram(values["TELEGRAM_TOKEN"], "getMe")["username"]
    if bot.lower() != values["TELEGRAM_BOT"].lower():
        sys.exit(f"The token belongs to @{bot}, but .env says @{values['TELEGRAM_BOT']}.")
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        print("1/4 Web hosting...", flush=True)
        app_id, web_url = hosting()
        print("2/4 Backend (a few minutes the first time)...", flush=True)
        api_url = backend(values, web_url, folder)
        print("3/4 Web app...", flush=True)
        website(app_id, api_url, folder)
        print("4/4 Telegram and last checks...", flush=True)
        telegram(values["TELEGRAM_TOKEN"], "setWebhook", url=f"{api_url}/telegram",
                 secret_token=values["WEBHOOK_SECRET"], allowed_updates=["message"])
        check_browser_access(web_url, api_url)
        check_watchdog(folder)
    print(f"\nReady.\n  App: {web_url}\n  API: {api_url}")


if __name__ == "__main__":
    main()
