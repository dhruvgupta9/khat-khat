Build the web app for Khat-Khat in the `web/` folder of this repo. Read `PLAN.md` and `docs/API.md` first. `docs/API.md` is the contract: follow it exactly and do not change it. If something in it is unclear or blocks you, say so at the end instead of inventing an endpoint.

## What it is

Gas geysers in closed bathrooms can release carbon monoxide, and people collapse before they can call for help. A QR sticker on the bathroom door opens this app. The bather starts a timer. When it ends, the phone knocks: "Khat khat. Theek ho?" If nobody answers, the server alerts family on Telegram until someone confirms the person is safe. The timer runs on the server, never in the browser.

## Rules for working in this repo

- Only create or edit files inside `web/`. Another agent is working on `backend/` at the same time.
- Do not commit, push, or switch branches.
- Vite, React, TypeScript in strict mode, React Router, plain CSS with variables. Add only a QR code library beyond that. No UI kit, no Tailwind, no state library, no analytics.
- API base URL comes from `VITE_API_URL`, default `http://localhost:8787`. Add `web/.env.example`.
- The local backend starts with `python backend/local.py` from the repo root. It links contacts instantly and prints each family link in its console. If that file does not exist yet, build against the contract and test with mocked `fetch`.

## Screens

**1. `/` Set up a door (owner)**
- Name the door, choose Hindi or English, create it. Save `adminKey` in localStorage.
- Add up to 5 contacts in alert order. For each, show the Telegram invite link with a copy button, and whether they are linked. Refresh that status every 3 seconds while anyone is unlinked.
- "Send a test alert" button that shows the result for each person.
- A printable sticker: large QR to `/d/:door` on the current origin, the door name, "Scan before you bathe" in both languages, and the line "Keep the window open. Don't lock the door." Print CSS must print only the sticker.

**2. `/d/:door` The bather's screen**
- Before starting: bather name (remembered), check time of 5, 8, 10 or 15 minutes (default 8), and two reminders to tick: window open, door not locked. Ticks are reminders and must not block Start. With `?demo=1`, also offer 20 and 30 seconds.
- Show who will be alerted. If nobody is linked, disable Start and say why.
- Waiting for the server: say "Starting…". Never show green here.
- Started, only after a `201`: a calm green full-screen state with the countdown, a large "I'm out" button, and a smaller "Get help now" button that needs a press and hold of about one second.
- Failed: a red full-screen "NOT PROTECTED" with the reason and a Retry button that sends the same saved body.
- `KNOCKING`: the whole screen changes, the phone vibrates, and the knock repeats loudly until answered. One giant "I'm fine" button fills most of the screen. It must work with wet hands.
- `ALERTING` or `CLAIMED`: say family has been alerted and who is coming. "I'm fine" and "I'm out" stay available.
- `SAFE`: done, with a button to start again.
- Reopening the page during a session must resume it from localStorage.

**3. `/f/:sessionId#token` The family screen**
- `ALERTING`: "Asha isn't answering" with the place and how long ago the knock was. One giant "I'm going" button.
- `CLAIMED` by me: the rescue card, with a countdown to when everyone gets alerted again. A giant "They are safe" button, and a small "I can't go".
- `CLAIMED` by someone else: who is going, with the rescue card still visible and "They are safe" available.
- `ARMED` or `KNOCKING`: they answered, or no alarm yet. `SAFE`: over, and who confirmed it. `UNRESOLVED`: nobody confirmed; call 112 and go now.
- Rescue card, in this order: (1) Open the door, break it if you must. (2) Get them out to fresh air. (3) Turn off the gas. (4) Call 112, with a `tel:112` button. Plus a warning: don't stay inside, the gas can make you collapse too.

## Behaviour that matters most

- Poll the session every 2 seconds, and immediately on `visibilitychange` and `online`. Compute countdowns from `deadline` and `serverNow`, never from the phone's clock alone.
- If polling fails for more than 6 seconds, show a visible "Connection lost. Your timer is still running on our server" banner, and keep the last known state. If the local countdown reaches zero while offline, still knock locally.
- If an action fails, say so and keep the button active. Never show success before the server replies. On `409 wrong_state`, refetch and show the real state.
- Use the Start tap to unlock audio (`AudioContext`) and request a screen wake lock. Re-request the wake lock when the page becomes visible. Both can be unavailable, so handle that without an error.
- Knock sound: synthesize two woody knocks with Web Audio, then play `/audio/knock-hi.mp3` or `/audio/knock-en.mp3`. Those files will be added later. If one is missing, use `speechSynthesis` with the same words.

## Words

- All text in Hindi and English from one typed strings file, with a language toggle. Hindi should be simple spoken Hindi in Devanagari. Short sentences that a panicking person can follow.
- Never say or imply that the app detects gas or that a check time is safe. Show on the start screen: "This does not detect gas. It only checks that you answer."

## Look

- Phone first, at 360 px wide. Minimum body text 18 px, main buttons at least 96 px tall.
- It should look like a real household object, not a startup landing page: a warm plain background, one strong typeface that has Devanagari (self-host Mukta or Baloo 2), big type. Use green only for "timer running" and red only for danger. No gradients, glass effects, emoji, or card grids.
- WCAG AA contrast, visible focus, works by keyboard, `aria-live` for state changes, respects reduced motion.

## Done when

- `npm run build` and `npm run lint` pass with no errors.
- Vitest tests cover: no green state before a `201`; Retry sends an identical body; the countdown is right when the phone clock is 5 minutes wrong; resume after reload; `409 wrong_state` refetches.
- You ran the whole flow against `backend/local.py` if it exists: start with 20 seconds, ignore the knock, open the family link, claim, confirm safe.

Finish with a short report: what you built, what you actually ran and the result, and anything unfinished or unclear.
