# API contract

The web app and the backend both follow this file. Change it first, then the code.

Base URL: `VITE_API_URL` (local: `http://localhost:8787`). JSON in and out. All times are epoch **milliseconds** on the server clock. Every session response has `serverNow`, so the browser can correct its own clock.

Auth: `Authorization: Bearer <key>`. Errors: `{"error": "<code>", "message": "<plain text>"}`.

A watchdog runs every minute. It acts on any session whose deadline passed more than 20 seconds ago, and gives it a new timer.

## Web routes

| Route | Who | Key comes from |
|---|---|---|
| `/` | Household owner: create a door, add family | `adminKey`, saved in localStorage |
| `/d/:door` | Bather, from the QR sticker | none needed to arm |
| `/demo` | Anyone who wants to see it work | none |
| `/f/:sessionId#<token>` | Family, from the Telegram message | URL fragment |

## Doors

### `POST /doors` `{name, lang}`
`lang` is `hi` or `en`. → `201 {door, name, lang, adminKey}`. `adminKey` is shown only once.

### `GET /doors/:door`
→ `{door, name, lang, contacts: [{id, name, linked}]}`. Contacts are in alert order. `404 not_found`.

### `POST /doors/:door/contacts` `{name}` (admin key)
→ `201 {id, name, linked, inviteUrl}`. The contact opens `inviteUrl` in Telegram and presses Start, then `linked` becomes true. Locally `inviteUrl` is `null` and `linked` is true at once. At most 5 contacts: `409 too_many_contacts`.

### `DELETE /doors/:door/contacts/:id` (admin key)
→ `{ok: true}`

### `POST /doors/:door/test` (admin key)
Sends a test message to every linked contact. → `{results: [{id, name, delivered}]}`

## Sessions

### `POST /doors/:door/sessions`
```json
{"requestId": "<random>", "batherKey": "<random, 32+ chars>", "bather": "Asha", "checkAfterSeconds": 600}
```
The **browser** makes both random values with `crypto.randomUUID()` (join two for the key) and saves them **before** sending. If the reply is lost, send the same body again: it returns the same session, never a second one.

→ `201 Session`. Only this reply means the timer is running. Anything else means **NOT PROTECTED**.
Errors: `409 no_contacts` (nobody linked), `400 bad_request` (`checkAfterSeconds` must be 20 to 1800), `503 not_armed` (retry with the same body).

### `POST /demo` `{requestId, batherKey, lang}`
→ `201 {session, familyToken}`. A real timer with pretend people, so one visitor can hold both phones at `/demo`. It knocks after 15 seconds, alerts 15 seconds later, messages nobody, and stops by itself after about two minutes.

The demo page opens the bather and family pages with `?try=…`. In those, nothing can call 112.

### `GET /sessions/:id`
Bather key or family token. → `Session`. Poll every 2 seconds.

### Bather actions: `POST /sessions/:id/ok | out | help`
- `ok`: "I'm fine". Timer restarts. Works even after family was alerted.
- `out`: "I'm out". Ends the session.
- `help`: alerts family now.

### Family actions: `POST /sessions/:id/claim | release | safe`
- `claim`: "I'm going". `409 already_claimed` if someone else has it.
- `release`: "I can't go". Only the person who claimed. Alerts the next contact.
- `safe`: "They are safe". Ends the session.

All actions return `Session`. An action that no longer makes sense returns `409 wrong_state`; fetch the session again and show its real state.

### Session
```json
{
  "id": "…", "place": "Upstairs bathroom", "bather": "Asha", "lang": "hi",
  "state": "ARMED", "deadline": 1797500000000, "serverNow": 1797499990000,
  "checkAfterSeconds": 600,
  "role": "bather",
  "me": null,
  "claimedBy": null,
  "contacts": [{"id": "c1", "name": "Ravi", "alerted": false}],
  "events": [{"at": 1797499400000, "type": "ARMED", "by": "Asha"}]
}
```
`role` is `bather` or `family`. For family, `me` is their `{id, name}`. `claimedBy` is `{id, name}` or null.

| State | Meaning | `deadline` is when |
|---|---|---|
| `ARMED` | Timer running | the knock happens |
| `KNOCKING` | Asking the bather to answer | family gets alerted |
| `ALERTING` | Family being alerted | the next contact is alerted |
| `CLAIMED` | Someone is on the way | the claim expires and everyone is alerted |
| `SAFE` | Over | unused |
| `UNRESOLVED` | Nobody confirmed after many rounds | unused |

Event types: `ARMED, KNOCK, OK, HELP, ALERT, CLAIM, RELEASE, CLAIM_EXPIRED, SAFE, OUT, DELIVERY_FAILED, UNRESOLVED`.
