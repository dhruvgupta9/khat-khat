# Khat-Khat

**The knock on the bathroom door, for winter baths with a gas geyser.**

Scan the sticker on the door before you bathe. If you stop answering, your family is told to open the door, even if your phone is dead.

**See it work in a minute:** https://main.d3gfsuuvlgqspq.amplifyapp.com/demo. You hold both phones, and can switch one off. No sign-up, no Telegram.

**Watch the video** (2:20): https://youtu.be/_xjL_nEOCa8

| Start a timer | It knocks, in Hindi or English | No answer: family is alerted | What to do |
|---|---|---|---|
| ![Start screen with check time and contacts](docs/images/1-start.jpg) | ![Hindi knock screen with one large I'm fine button](docs/images/2-knock.jpg) | ![Red alert: Asha isn't answering](docs/images/3-alert.jpg) | ![Rescue steps for the family](docs/images/4-rescue.jpg) |

*खट-खट (khat-khat) is the sound of a knock in Hindi.*

## The problem

A gas geyser in a closed bathroom can fill it with carbon monoxide. You can't see or smell it, and people can collapse before they call for help.

- Doctors described 24 people who became confused or unconscious during winter baths. [In every case the family had to break the door open](https://pmc.ncbi.nlm.nih.gov/articles/PMC2811986/). All 24 recovered.
- Another hospital described a 25-year-old [found after an hour](https://pmc.ncbi.nlm.nih.gov/articles/PMC2823102/). He was left with lasting brain damage.

An app can't remove the gas. It can shorten the time before someone notices.

## How it works

1. **Scan** the QR sticker on the bathroom door. The person bathing needs no app.
2. **Start** a timer. The screen turns green only after the server confirms it.
3. **Knock.** When time is up, the phone knocks and asks if you're okay. Tap "I'm fine" and the timer restarts.
4. **Alert.** No answer for 45 seconds: the first contact gets a Telegram message. Nobody responds: the next contact does.
5. **Claim.** Someone taps "I'm going", so the others know. If they don't confirm the person is safe within 3 minutes, everyone is alerted again.
6. **Rescue steps.** Open the door, get them to fresh air, turn off the gas, call 112, don't stay inside.

### Silence is the alarm

The timer runs on AWS, not on the phone. A phone that is dead, locked or offline can't answer, and that is exactly what sets off the alert.

## Built on AWS

```mermaid
flowchart LR
    QR[QR sticker] --> Web[Web app<br/>Amplify]
    Web --> Api[API Gateway] --> L1[API<br/>Lambda]
    L1 <--> DB[(DynamoDB)]
    L1 -- starts one per bath --> SF[Timer<br/>Step Functions]
    SF -- wakes at each deadline --> L2[Alarm<br/>Lambda]
    L2 <--> DB
    EB[Every minute<br/>EventBridge] --> W[Watchdog<br/>Lambda] -- finds missed alarms --> DB
    W -- starts a new timer --> SF
    L2 --> TG[Telegram] --> Family
```

| Service | What it does here |
|---|---|
| **Step Functions** | One timer per bath. It sleeps until the next deadline, then wakes the alarm. |
| **Lambda** | The API, the alarm rules, and the watchdog. |
| **EventBridge** | Wakes the watchdog every minute. |
| **DynamoDB** | Doors, contacts and the state of each bath. Finished baths are deleted after a week. |
| **API Gateway** | Connects the web app and Telegram to Lambda. |
| **Amplify Hosting** | Serves the web app. |
| **Polly** | The recorded Hindi and English voices. |
| **CloudFormation and SAM** | Describe the whole backend, so one command deploys it. |

### Choices that matter

| Choice | Why |
|---|---|
| Timers on the server | They keep running when the phone dies. |
| A watchdog for the timers | If a timer itself breaks, the watchdog raises the alarm and starts a new one. |
| Conditional writes | "I'm fine" and the alarm can arrive at the same moment. Only one can win. |
| Alerts saved together with the state change | A crash can repeat a message but can't lose one. |
| Starting twice gives one timer | A phone on a bad connection can safely try again. |
| "I'm going" expires | The person who said it may never arrive. |
| Plain rules, no AI in the alarm | A safety decision has to be predictable and testable. |

The rules are in one file with no AWS code in it: [`core.py`](backend/khatkhat/core.py).

## Does it work?

We ran 100 timers on live AWS, including 60 phones that vanished and 20 people who answered at the last moment.

| | First run | After a fix |
|---|---|---|
| Vanished phones whose family alert was triggered | 60 of 60 | 60 of 60 |
| Latest alert | 29.3 s late | **1.09 s late** |

The first run hit our account's limit of 10 Lambdas at once. [What went wrong, what we changed, and what this test does not prove](docs/RESULTS.md).

Then we broke it on purpose. We killed 10 timers inside AWS, and the watchdog raised the alarm for all 10.

## What it does not do

- **It does not detect gas.** It only checks that you answer. It does not replace a carbon monoxide alarm, an open window, or moving the geyser outside.
- It can't say how long a bath is safe. You choose the check time.
- The phone has to be online to start a timer. If the server doesn't confirm, the screen says **NOT PROTECTED**.
- Alerts need Telegram and an internet connection on the family's side. Phone calls would be the next step.

## Try it with your own phone

The [demo](https://main.d3gfsuuvlgqspq.amplifyapp.com/demo) needs nothing. To get a real alert on Telegram:

1. Open the [app](https://main.d3gfsuuvlgqspq.amplifyapp.com) and create a door.
2. Add yourself as a contact, open the invite link in Telegram and tap **Start**.
3. Click **Open timer** and add `?demo=1` to the end of the address. This adds a 20-second check.
4. Start it, then don't answer. Turn on airplane mode if you like. The alert arrives after about 65 seconds.

Please don't test with a geyser running, and don't tap **Call 112**: it is the real emergency number.

## Run it yourself

**On your computer, with AWS's own local tools.** No AWS account needed. [SAM CLI](https://github.com/aws/aws-sam-cli) runs the same Lambda code and template that we deploy, next to DynamoDB Local and Step Functions Local. You also need Docker, Python 3.13, Node 22.13 or newer, and cloudflared.

```bash
pip install -r backend/requirements-dev.txt
python run_local.py --pc-only   # open http://localhost:5200/demo
python run_local.py             # also phones and Telegram, needs .env (see below)
```

Without `--pc-only` it prints a temporary public web address, so phones can open the app. Two things stand in for AWS there: the script wakes the watchdog instead of EventBridge, and serves the web app instead of Amplify.

**Quick version for working on the web app.** No Docker, and alerts are printed in the terminal.

```bash
python backend/local.py

# in a second terminal
npm --prefix web ci
npm --prefix web run dev
```

**Tests**

```bash
python -m pytest backend
npm --prefix web test
```

**On your own AWS account.** Sign in with `aws login`, create a bot with Telegram's BotFather, and copy `.env.example` to `.env` with its details. Set `REGION` at the top of `deploy.py` if yours is not Sydney.

```bash
python deploy.py     # deploys everything, and is safe to run again
python simulate.py   # the 100-timer test
```

## What's in here

| Path | |
|---|---|
| `backend/khatkhat/` | Alarm rules, API, storage, messages |
| `backend/template.yaml` | The AWS resources |
| `deploy.py`, `run_local.py` | Run it on AWS, or on your computer |
| `web/` | The web app, in React and TypeScript |
| `docs/API.md` | How the two talk to each other |
| `docs/RESULTS.md` | The 100-timer test |
| `PLAN.md` | The plan we started from |

## Credits

Built by [Dhruv Gupta](https://github.com/dhruvgupta9) for Winter Hacks 2026 by WeMakeDevs and AWS.

The font is [Mukta](https://github.com/EkType/Mukta), under its [own licence](web/public/fonts/LICENSE).
