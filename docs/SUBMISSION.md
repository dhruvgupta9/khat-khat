# Submission text

Copy from here into the form. Replace anything in [brackets].

## Name

Khat-Khat

## One line

Scan a sticker before a gas-geyser bath. If you stop answering, your family is told to open the door, even if your phone is dead.

## Links

- App: https://main.d3gfsuuvlgqspq.amplifyapp.com
- Code: https://github.com/dhruvgupta9/khat-khat
- Video: [YouTube link]

## Writeup

**The problem**

In winter, many homes run a gas geyser inside a closed bathroom. It can fill the room with carbon monoxide, which you can't see or smell. People can collapse before they call for help. In one set of 24 winter cases, doctors reported that the family had to break the bathroom door open every time. All 24 recovered. I wanted to shorten the time before someone notices.

**What it does**

You scan a QR sticker on the bathroom door and start a timer. When it ends, your phone knocks and asks, in Hindi or English, if you're okay. If you don't answer, your family gets an alert on Telegram. One person taps "I'm going" and sees what to do: open the door, get them to fresh air, turn off the gas, call 112. If that person doesn't confirm you're safe, everyone is alerted again.

Silence is the alarm. A dead phone can't answer, and that is what sets off the alert.

**Where AWS fits**

The timer can't live on a phone that may die, so it lives on AWS. Each bath gets its own Step Functions timer, which sleeps until the next deadline and then wakes a Lambda function. DynamoDB makes sure that if "I'm fine" and the alarm arrive together, only one wins. API Gateway and Amplify serve the app, and Amazon Polly made the voices.

**What I learned from testing it**

I ran 100 timers at once on live AWS, 60 of them with phones that vanished. All 60 triggered an alert, but the latest came 29 seconds late: each one held a Lambda while connecting to Telegram, and my account can run 10 at a time. I reused the connections and stopped retrying messages that could never arrive. In the next run the latest alert was 1.09 seconds late.

**What it doesn't do**

It doesn't detect gas, and it doesn't replace a carbon monoxide alarm or an open window. It only checks that you answer. If a timer can't start, the screen says "NOT PROTECTED".

**AI tools used**

Claude Code for the plan, backend, deployment, tests and review. Codex for most of the web app. I set up the AWS and Telegram accounts and tested it on real phones.

**Sources**

- Garg & Jain, 2009: https://pmc.ncbi.nlm.nih.gov/articles/PMC2811986/
- Sharma et al., 2009: https://pmc.ncbi.nlm.nih.gov/articles/PMC2823102/

## AWS services

Step Functions, Lambda, DynamoDB, API Gateway, Amplify Hosting, Polly, CloudFormation (SAM)

## Before you submit

- [ ] Checked in at https://www.wemakedevs.org/aws/winter
- [ ] Builder Center profile says verified, with graduation year 2028
- [ ] Repo is public, and opens in a private browser window
- [ ] Video is under 3 minutes, public or unlisted, and shows AWS
- [ ] Nothing in the video shows `.env`, the bot token or an AWS account number
