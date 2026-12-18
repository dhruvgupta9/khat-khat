# Does the alarm really go off?

We ran 100 timers on the live AWS backend with [`simulate.py`](../simulate.py) on 17 Dec 2026, in `ap-southeast-2`. They started about a quarter of a second apart, so most were running at once.

- **60 phones vanished** right after starting.
- **20 people answered** the knock.
- **20 people answered at the last moment**, within half a second of the alert.
- **Every start was sent twice**, as a phone on a bad connection would.

## The first run found a real problem

No alarm was lost, but some were late, and some taps got a "busy" reply.

Our AWS account can run 10 Lambda functions at once. Each alert opened a new connection to Telegram, which held a function for about 1.3 seconds, and sends that could never succeed were tried five times. That used up all 10.

What we changed:

1. Connections to Telegram stay open between alerts.
2. If someone can't be reached, for example because they blocked the bot, we stop retrying and alert the next contact at once.
3. The app asks again by itself when the server is busy.
4. Timers that have to retry no longer all retry at the same moment.

## Before and after

| | First run | After the fix |
|---|---|---|
| Timers that knocked | 100 of 100 | 100 of 100 |
| Vanished phones whose family alert was triggered | 60 of 60 | 60 of 60 |
| Latest knock | 13.4 s late | 0.49 s late |
| Latest alert | 29.3 s late | 1.09 s late |
| Lambda calls turned away at the limit | 858 | 1 |

After the fix:

- A typical knock was 0.22 s late and a typical alert 0.12 s late.
- No double start created a second timer.
- Nobody who answered in time had their family alerted.
- All 20 last-moment answers were accepted. For 13 of them no alert went out. For the other 7 the alert was triggered first, then called off.

## What if the timer itself breaks?

We started 10 timers of 60 seconds, then stopped all 10 in Step Functions. Nothing was left to wake them.

| | Result |
|---|---|
| Knocked anyway | 10 of 10, 35 to 44 s late |
| Family alert triggered | 10 of 10, at most 1.8 s late |

A watchdog runs every minute and looks for baths whose deadline passed more than 20 seconds ago. It does what the timer should have done, then starts a new timer. So the first step can be over a minute late, and the steps after it are on time again.

On our first try it rescued nobody. DynamoDB was still building the index it reads, and the deployment had already said "Ready". Now the deployment waits until the watchdog works.

## The same code on one computer

`run_local.py` runs the same functions in SAM CLI, with DynamoDB Local and Step Functions Local. We killed 5 timers there too. The watchdog caught all 5, with the knock 51 s late and the family alert at most 0.15 s late.

## What this does not show

- "Late" is measured up to the moment the server triggers the alert. It does not include the time Telegram takes to reach a phone.
- The contact was a fake Telegram chat, so no messages were delivered in this test. We checked real delivery by hand, including with the bather's phone in airplane mode.
- It is one run from one place. It is not proof that an alert can never be missed.
