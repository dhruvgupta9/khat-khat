import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { sessionApi, ApiError, doorPath, read, reason, save, type Failure, type Session, type StartBody } from './api'
import { useDoor } from './useDoor'
import { clock, useSession, type Sample } from './useSession'
import { ErrorNote, Icon, Page, useWords, Waiting } from './ui'
import { playKnock, useAudio, useKnock, useVoice, useWakeLock, type Sound } from './knock'

interface RecordOfStart {
  body: StartBody
  confirmed?: { session: Session; savedAt: number }
}

const nameKey = 'kk:name'
// The server certainly did not start a timer, so it is safe to discard the request.
const refused: Failure[] = ['no_contacts', 'bad_request', 'not_found', 'secure']

// The pretend phones on the demo page: nothing in them may call anyone.
const pretend = () => new URLSearchParams(location.search).has('try')

function Call({ className }: { className?: string }) {
  const { t } = useWords()
  return pretend() ? <span className={className}>{t.call} ({t.demoOff})</span>
    : <a className={className} href="tel:112">{t.call}</a>
}

export function Bather({ door }: { door: string }) {
  const storageKey = 'kk:timer:' + door
  const [saved, setSaved] = useState(() => read<RecordOfStart | null>(storageKey, null))
  const [failure, setFailure] = useState<Failure>('interrupted')
  const [starting, setStarting] = useState(false)
  const { t, useDefault: setLanguage } = useWords()
  const sound = useAudio()
  const { acquire, release } = useWakeLock()
  const confirmed = saved?.confirmed

  const remember = useCallback(({ session }: Sample) => {
    if (session.state === 'SAFE') release()
    try {
      const stored = read<RecordOfStart | null>(storageKey, null)
      if (stored?.confirmed?.session.id !== session.id) return
      save(storageKey, session.state === 'SAFE' ? null : {
        body: stored.body, confirmed: { session, savedAt: Date.now() },
      })
    } catch { /* Keep the live controls usable if storage becomes unavailable. */ }
  }, [storageKey, release])

  useEffect(() => {
    if (confirmed && confirmed.session.state !== 'SAFE') {
      setLanguage(confirmed.session.lang)
      void acquire()
    }
  }, [confirmed, acquire, setLanguage])

  async function start(bather: string, checkAfterSeconds: number) {
    if (starting) return
    sound.enable()
    void acquire()
    setStarting(true)
    try {
      if (!crypto.randomUUID) throw new ApiError('secure')
      const body = saved?.body ?? {
        requestId: crypto.randomUUID(), batherKey: crypto.randomUUID() + crypto.randomUUID(),
        bather, checkAfterSeconds,
      }
      setSaved({ body })
      save(storageKey, { body })
      save(nameKey, bather)
      const session = await sessionApi(doorPath(door) + '/sessions', { method: 'POST', created: true, body })
      const record = { body, confirmed: { session, savedAt: Date.now() } }
      // The smaller pending record already contains everything needed to retry.
      // Keep live controls available if there's no room for the full snapshot.
      try { save(storageKey, session.state === 'SAFE' ? null : record) }
      catch { /* Retry can recover this session on reload. */ }
      if (session.state === 'SAFE') release()
      setSaved(record)
    } catch (e) {
      release()
      setFailure(reason(e))
    } finally {
      setStarting(false)
    }
  }

  function forget() {
    save(storageKey, null)
    setSaved(null)
    setFailure('interrupted')
  }

  if (starting) return <Page layout="column center"><h1 role="status">{t.starting}</h1></Page>
  if (saved && confirmed) return <LiveBather initial={confirmed} token={saved.body.batherKey}
    remember={remember} again={forget} sound={sound} />
  if (saved || failure === 'secure') return <Page tone="danger" layout="column center">
    <Icon name="alert" /><h1 role="alert">{t.failed}</h1>
    <ErrorNote error={failure} />
    <button className="primary" onClick={() => start(saved?.body.bather ?? '', saved?.body.checkAfterSeconds ?? 480)}>
      {t.retry}
    </button>
    {refused.includes(failure) && <button onClick={forget}>{t.again}</button>}
  </Page>
  return <Before door={door} start={start} sound={sound} />
}

function Before({ door: id, start, sound }: {
  door: string; start: (name: string, seconds: number) => void; sound: Sound
}) {
  const { door, error, refresh } = useDoor(id)
  const { t, lang } = useWords()
  const [name, setName] = useState(() => read(nameKey, ''))
  const [seconds, setSeconds] = useState(480)
  useVoice(lang, sound)
  const stopPreview = useRef<() => void>(undefined)
  useEffect(() => () => stopPreview.current?.(), [])
  const times = [300, 480, 600, 900]
  if (new URLSearchParams(location.search).get('demo') === '1') times.push(20, 30)
  if (!door) return <Waiting error={error} retry={refresh} />
  const linked = door.contacts.filter(c => c.linked)
  function preview() {
    stopPreview.current?.()
    const audio = sound.enable()
    if (audio) stopPreview.current = playKnock(audio, lang)
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    if (name.trim() && linked.length) start(name.trim(), seconds)
  }

  return <Page layout="column check-in">
    <form id="check-in" className="stack check-fields" onSubmit={submit}>
      <h1>{door.name}</h1>
      <label>{t.name}
        <input autoComplete="given-name" required maxLength={60} value={name} onChange={e => setName(e.target.value)} />
      </label>
      <fieldset><legend>{t.check}</legend>
        <div className="times">{times.map(value => <button key={value} type="button"
          aria-pressed={value === seconds} onClick={() => setSeconds(value)}>
          {value < 60 ? value : value / 60} {value < 60 ? t.second : t.minute}
        </button>)}</div>
      </fieldset>
      <div className="reminders">
        <label><input type="checkbox" />{t.window}</label>
        <label><input type="checkbox" />{t.unlocked}</label>
      </div>
      <ErrorNote error={error} />
      {linked.length > 0
        ? <p>{t.who} <strong>{linked.map(c => c.name).join(', ')}</strong></p>
        : <div role="status"><p>{t.no_contacts}</p><button onClick={refresh} type="button">{t.retry}</button></div>}
      {sound.unavailable ? <p role="status">{t.soundUnavailable}</p> :
        <div className="sound-test">
          <button type="button" onClick={preview}>{t.testSound}</button>
          <p>{t.volume}</p>
        </div>}
      <p className="hint"><Icon name="info" />{t.disclaimer}</p>
    </form>
    <button form="check-in" className="primary" disabled={!name.trim() || !linked.length}>
      <Icon name="clock" />{t.start}
    </button>
  </Page>
}

function Hold({ onHelp, busy }: { onHelp: () => void; busy: boolean }) {
  const { t } = useWords()
  const timer = useRef<number | undefined>(undefined)
  const [holding, setHolding] = useState(false)
  const cancel = () => {
    window.clearTimeout(timer.current)
    timer.current = undefined
    setHolding(false)
  }
  useEffect(() => () => window.clearTimeout(timer.current), [])
  function press() {
    if (busy || timer.current !== undefined) return
    setHolding(true)
    timer.current = window.setTimeout(() => { cancel(); onHelp() }, 1000)
  }
  return <button className={'help' + (holding ? ' holding' : '')} disabled={busy}
    onPointerDown={e => {
      if (!e.isPrimary || e.button !== 0) return
      e.currentTarget.setPointerCapture(e.pointerId)
      press()
    }}
    onPointerUp={cancel} onPointerCancel={cancel} onLostPointerCapture={cancel} onBlur={cancel}
    onContextMenu={e => e.preventDefault()}
    onKeyDown={e => {
      if (e.key === ' ' || e.key === 'Enter') {
        e.preventDefault()
        if (!e.repeat) press()
      }
    }}
    onKeyUp={cancel}>{t.help}<span>{t.hold}</span></button>
}

function Status({ lost, error, busy }: { lost: boolean; error?: Failure; busy: boolean }) {
  const { t } = useWords()
  return <>
    {lost && <p className="lost" role="alert">{t.lost}</p>}
    <ErrorNote error={error} />
    {busy && <p role="status">{t.sending}</p>}
  </>
}

function LiveBather({ initial, token, remember, again, sound }: {
  initial: NonNullable<RecordOfStart['confirmed']>; token: string; sound: Sound
  remember: (sample: Sample) => void; again: () => void
}) {
  const { t, lang } = useWords()
  // On reload bridge the gap until the first poll with the last server sample.
  const [sample] = useState(() => ({
    session: initial.session, received: performance.now() - Math.max(0, Date.now() - initial.savedAt),
  }))
  const live = useSession(initial.session.id, token, sample, remember)
  const { now, act, busy } = live
  const s = live.session!
  const left = s.deadline - now
  const knocking = s.state === 'KNOCKING' || (s.state === 'ARMED' && left <= 0)
  // The server has no such session, so nothing is watching over the bather.
  const gone = live.loadingError === 'not_found'
  const running = s.state === 'ARMED' && !knocking
  const done = s.state === 'SAFE'
  const alarm = s.state === 'ALERTING' || s.state === 'CLAIMED'
  const open = !gone && !done && s.state !== 'UNRESOLVED'
  useKnock(open, knocking || alarm, lang, sound)
  const tone = running ? 'running' : knocking ? 'knocking' : done ? '' : 'danger'
  const title = running ? t.running : knocking ? t.knock : done ? t.ended : alarm ? t.alerted : t.urgent

  if (gone) return <Page tone="danger" layout="column center">
    <Icon name="alert" /><h1 role="alert">{t.failed}</h1>
    <p>{t.gone}</p>
    <button className="primary" onClick={again}>{t.again}</button>
  </Page>

  return <Page tone={tone} layout="column center">
    <Status {...live} />
    {open && !sound.running && (sound.unavailable
      ? <p role="status">{t.soundUnavailable}</p>
      : <button onClick={sound.enable}>{t.soundOff}</button>)}
    <p className="place">{s.place} · {s.bather}</p>
    <h1 aria-live="assertive">{title}</h1>
    {running && <>
      <div><div className="digits" role="timer">{clock(left)}</div><p>{t.until}</p></div>
      <p>{t.volume}</p>
      <button className="primary" disabled={busy} onClick={() => act('out')}>{t.out}</button>
      <Hold busy={busy} onHelp={() => act('help')} />
    </>}
    {alarm && <p aria-live="assertive">{s.claimedBy && t.coming(s.claimedBy.name)}
      {s.events.at(-1)?.type === 'DELIVERY_FAILED' && t.delivery}</p>}
    {(knocking || alarm) && <button className={'primary ' + (knocking ? 'giant' : 'large')}
      disabled={busy} onClick={() => act('ok')}>{t.fine}</button>}
    {alarm && <button className="primary" disabled={busy} onClick={() => act('out')}>{t.out}</button>}
    {done && !pretend() && <button className="primary" onClick={again}>{t.again}</button>}
    {s.state === 'UNRESOLVED' && <>
      <Call className="primary" />
      {!pretend() && <button onClick={again}>{t.again}</button>}
    </>}
  </Page>
}

function Rescue() {
  const { t } = useWords()
  return <section className="rescue">
    <h2>{t.rescue}</h2>
    <ol>{t.steps.map(step => <li key={step}>{step}</li>)}
      <li><Call className="call" /></li>
    </ol>
    <p><Icon name="alert" />{t.warning}</p>
  </section>
}

export function Family({ id, token }: { id: string; token: string }) {
  const { t } = useWords()
  const live = useSession(id, token)
  const { session: s, busy, act, now } = live
  if (!s) return <Waiting error={live.loadingError} retry={live.refresh} />
  const alerting = s.state === 'ALERTING'
  const claimed = s.state === 'CLAIMED'
  const mine = claimed && !!s.me && s.claimedBy?.id === s.me.id
  const unresolved = s.state === 'UNRESOLVED'
  const done = s.state === 'SAFE'
  const last = s.events.findLast(e => ['KNOCK', 'HELP', 'OK', 'ARMED'].includes(e.type))
  const confirmed = s.events.findLast(e => e.type === 'SAFE' || e.type === 'OUT')?.by
  const seconds = last ? Math.max(0, Math.floor((now - last.at) / 1000)) : 0
  const ago = (seconds >= 60 ? Math.floor(seconds / 60) + ' ' + t.minute + ' ' : '') + (seconds % 60) + ' ' + t.second

  let title = last?.type === 'OK' ? t.answered(s.bather) : t.quiet
  if (alerting) title = last?.type === 'HELP' ? t.requested(s.bather) : t.unanswered(s.bather)
  if (claimed && s.claimedBy) title = mine ? t.mine : t.coming(s.claimedBy.name)
  if (done) title = t.ended
  if (unresolved) title = t.unresolved

  return <Page tone={alerting || claimed || unresolved ? 'danger' : ''} layout="column family">
    <Status {...live} />
    <p className="place">{s.place}{!alerting && ' · ' + s.bather}</p>
    <h1 aria-live="assertive">{title}</h1>
    {alerting && <>
      {last?.type === 'KNOCK' && <p role="timer">{t.ago(ago)}</p>}
      <button className="primary large" disabled={busy} onClick={() => act('claim')}>{t.going}</button>
      <Call />
    </>}
    {mine && <p>{t.expires} <strong role="timer">{clock(s.deadline - now)}</strong></p>}
    {(claimed || unresolved) && <>
      <Rescue />
      <button className="primary large" disabled={busy} onClick={() => act('safe')}>{t.safe}</button>
      {mine && <button disabled={busy} onClick={() => act('release')}>{t.release}</button>}
    </>}
    {done && confirmed && <p>{t.confirmed(confirmed)}</p>}
  </Page>
}
