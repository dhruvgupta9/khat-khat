Second round on the Khat-Khat web app in `web/`. The first round was good. Claude reviewed it and made small changes, so read the current code before you edit. `docs/API.md` is still the contract.

## Rules

- Only edit files inside `web/`. Do not commit, push, or add dependencies.
- Keep the existing style and structure. Make the smallest change that solves each item.
- All text goes in `strings.ts` in both languages. Hindi must not assume the user's gender.

## Already changed by Claude: keep this behaviour

- If polling returns `not_found`, the bather sees "NOT PROTECTED" and can start again, never a running timer.
- "Start again" appears when the server clearly refused the start, and in `UNRESOLVED`.

## Fix these, in this order

**1. The knock can be silent after a reload.** Browsers block sound until the user touches the page. If the bather's page reloads during a session, `AudioContext` stays suspended and speech is blocked too, so `KNOCKING` makes no sound and nothing says so.
- Resume audio on the first touch or key press anywhere on the page.
- While a session is open and audio is not running, show a clear "Sound is off. Tap to turn it on" button near the top of the bather's screen. It disappears once audio runs.
- If `AudioContext` does not exist at all, say sound is not available on this phone instead of showing a button that cannot work.

**2. Let people hear the knock before they bathe.** On the start screen add a small secondary button, "Test the sound", which plays one full knock with the voice. Put "Turn your volume up and keep this page open" beside it. Show the same sentence on the green running screen: a locked phone or a page in the background cannot knock.

**3. Start is below the fold.** At 360x740 the Start button is cut off with `?demo=1`, and it must also be visible without scrolling at 360x640 without `demo`. Tighten the spacing and combine rows. Keep body text at 18 px or more and Start at 96 px tall. If everything cannot fit, make Start stick to the bottom without covering other content. Do not remove the line that says this does not detect gas.

**4. The family page should help before anyone claims.** In `ALERTING`, show a "Call 112" link below "I'm going". Keep "I'm going" the clear main action.

## Tests to add

- After a reload in `KNOCKING` with suspended audio, the sound button shows, and a tap resumes audio and removes it.
- No `AudioContext`: the page still works and says sound is unavailable.
- "Test the sound" does not start a session or send any request.

## Done when

- `npm run lint`, `npm test` and `npm run build` pass.
- You ran the real app with `python backend/local.py` and `npm run dev`, checked 360x640 and 360x740 in both languages, and reloaded the page during a knock.

Finish with a short report: what changed in each file, what you actually ran and the result, and anything you could not check, such as real phone audio.
