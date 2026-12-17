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

## What this does not show

- "Late" is measured up to the moment the server triggers the alert. It does not include the time Telegram takes to reach a phone.
- The contact was a fake Telegram chat, so no messages were delivered in this test. We checked real delivery by hand, including with the bather's phone in airplane mode.
- It is one run from one place. It is not proof that an alert can never be missed.
