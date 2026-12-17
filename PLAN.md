# Khat-Khat: the knock on the bathroom door

**One line:** Scan a sticker on the bathroom door before a gas-geyser bath. If you stop answering, your family is told to open the door.

Status: building since Thu 17 Dec 2026. Target: submit Sat 19 Dec. The form closes Sun 20 Dec, midnight IST.

## The problem

Flueless gas geysers in closed bathrooms can fill the room with carbon monoxide (CO). You can't see or smell it, and it makes people collapse before they can call for help. Cases cluster in winter.

- A neurology letter describes 24 patients over about two years. In **every** case the family had to break the bathroom door open. **All 24 recovered.** [Garg & Jain, 2009](https://pmc.ncbi.nlm.nih.gov/articles/PMC2811986/)
- A Ludhiana hospital reports a 25-year-old found only after an hour, who was left with lasting brain damage. [Sharma et al., 2009](https://pmc.ncbi.nlm.nih.gov/articles/PMC2823102/)

Our reading of these cases: what we can change with software is **how long it takes for someone to notice**.

**The user:** someone in a home, PG or homestay with a gas geyser inside the bathroom, and the people on the other side of the door.

## What it does

1. **Scan.** A QR sticker on the door opens a web page. No app install for the bather.
2. **Arm.** Window open? Latch off? Pick a check time and tap Start. The screen turns green only after the server confirms.
3. **Knock.** When time is up the phone says, loudly, in Hindi or English: "Khat khat. Theek ho?" One big button: "I'm fine".
4. **Escalate.** No answer: family gets an alert. Nobody claims it: it goes to the next contacts, such as a neighbour.
5. **Claim.** Someone taps "I'm going". If they don't confirm the person is safe in time, the claim expires and the alarm restarts.
6. **Rescue card.** Open the door, get them to fresh air, turn off the gas, call 112, don't stay inside.

### The idea that makes it work

**Silence is the alarm.** The timer lives on AWS, not on the phone. If the phone dies, locks or loses signal after arming, the alarm still fires.

## What it must never claim

- It does **not** detect CO and does **not** replace a CO alarm, ventilation, or moving the geyser outside.
- We found no source for a "safe" bathing time. The check time is a reminder the household chooses, and the app says so.
- If arming fails, it says "NOT PROTECTED" in red. It never fails quietly.

## Architecture

```
Door QR -> Web app (Amplify)
              |
         API Gateway -> Lambda -> DynamoDB (session state, contacts, event log)
                          |
                    Step Functions (one execution per bath)
                      wait -> knock -> wait for answer -> alert -> wait for claim -> next contact
                          |
                    Lambda notifier -> Telegram bot (family)
Polly: Hindi and English voice clips, generated once, served with the web app
CloudWatch: logs and Lambda limits
```

| Choice | Why (interview answer) |
|---|---|
| Step Functions, not a phone timer or cron | Survives the phone dying; every bath has a visible, auditable timeline |
| DynamoDB conditional writes | "I'm fine" and the alarm can arrive together; exactly one state change wins |
| Claim is a lease with an expiry | A person who says "I'm going" may never arrive |
| Notifications carry an ID | Retries can't create a second incident |
| Plain rules, not an LLM, for alarms | Safety decisions must be predictable and testable |
| Telegram for family alerts | Free and quick to set up; phone calls would be the production step |

Session states: `ARMED -> KNOCKING -> ALERTING -> CLAIMED -> SAFE`. "I'm fine" returns to `ARMED` with a new check time, "I'm out" ends at `SAFE`, and an expired claim returns to `ALERTING`.

Stack: Python Lambdas, AWS SAM, React + Vite, region `ap-southeast-2` (Sydney, the region AWS gave the project).

## Scope

**Must work:** arm, knock, answer, escalate, claim, claim expiry, rescue card, phone-dead case.

**Only if the core is finished by Friday evening:** a photo check using Bedrock that points out hazards (geyser inside, no vent). It lists what to fix and never says "safe".

**Not building:** CO sensing, hardware, native apps, SMS, logins beyond a household link, dashboards.

## Schedule

Aim: submit on **Saturday 19 Dec**. Sunday is spare time, not work time.

| When | Work | Done when |
|---|---|---|
| **Thu 17 evening** | Backend (Claude), screens (Codex), AWS and Telegram setup (you) | An unanswered test on AWS sends a Telegram alert |
| **Fri 18 daytime** | Review the screens, deploy them, fix problems | Full flow works on two real phones |
| **Fri 18 evening** | Hindi voice, 100 simulated sessions on AWS, 3 people try it | Someone new can use it without help |
| **Sat 19 morning** | Film and edit the video, finish the writeup | Links open in a signed-out browser |
| **Sat 19 afternoon** | Submit | Confirmation received |

**If we fall behind:** drop the photo check first, then polish. Never drop the phone-dead case or the video.

## Who does what

- **Claude:** backend, AWS, tests, and reviewing everything Codex writes.
- **Codex:** the web app in `web/`, from `docs/CODEX_FRONTEND_PROMPT.md`.
- **You:** accounts and keys, real phones, testers, filming.

## Proof to collect

Run 100 simulated sessions with short timers, including phones that vanish and answers that arrive at the deadline. Report missed alarms, duplicate incidents, and typical and worst alarm delay. Publish the real numbers, good or bad.

**Safety:** never test or film with a gas geyser running. Use a dry bathroom and short demo timers.

## Video (about 2:40)

| Time | Shot |
|---|---|
| 0:00-0:20 | Closed bathroom door. "In 24 cases, the family broke down the door every time." |
| 0:20-0:50 | Scan, arm, knock, "I'm fine" |
| 0:50-1:35 | Phone goes into airplane mode. Nobody answers. Family phone alerts, claim, rescue card |
| 1:35-2:10 | The same session in the Step Functions console; architecture |
| 2:10-2:30 | 100 timers on AWS: latest alert 29 s late, then 1.09 s after the fix |
| 2:30-2:40 | What it doesn't do, and the close |

## Submission checklist

- [ ] Every member registered, checked in, and student status verified
- [ ] Graduation year correct on registration and Builder Center
- [ ] Public repo with regular commits from 17-20 Dec
- [ ] YouTube video under 3 minutes, public or unlisted, showing AWS
- [ ] Writeup: problem, build, where AWS fits, limits, sources
- [ ] AI tools listed, including Claude Code
