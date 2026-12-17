import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { api, reason, save, type Failure, type Session } from './api'
import { ErrorNote, Icon, Page, useWords } from './ui'
import { clock, useSession } from './useSession'

interface Run { session: Session; familyToken: string }

// Both phones are the real pages, talking to the real timer. Only the people are pretend.
export function Demo() {
  const { t, lang } = useWords()
  const [run, setRun] = useState<Run>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Failure>()

  async function start() {
    setBusy(true)
    setError(undefined)
    try {
      const body = { requestId: crypto.randomUUID(), batherKey: crypto.randomUUID() + crypto.randomUUID(), lang }
      const reply = await api<Run>('/demo', { method: 'POST', created: true, body })
      // The bather's page picks its timer up from here, as it does after a reload.
      save('kk:timer:demo', { body, confirmed: { session: reply.session, savedAt: Date.now() } })
      setRun(reply)
    } catch (e) { setError(reason(e)) }
    finally { setBusy(false) }
  }

  const button = (label: string) => <>
    <ErrorNote error={error} />
    <button className="primary" disabled={busy} onClick={start}>{busy ? t.starting : label}</button>
  </>
  if (run) return <Stage key={run.session.id} run={run} again={button(t.demoAgain)} />
  return <Page layout="column">
    <h1>{t.demoTitle}</h1>
    <p className="intro">{t.demoIntro}</p>
    <p className="hint"><Icon name="info" />{t.demoNote}</p>
    {button(t.demoStart)}
  </Page>
}

function Stage({ run, again }: { run: Run; again: ReactNode }) {
  const { t } = useWords()
  const { session = run.session } = useSession(run.session.id, run.familyToken)
  const [off, setOff] = useState(false)
  const { id, state, bather, events } = session
  const family = session.contacts[0].name
  const over = state === 'SAFE' || state === 'UNRESOLVED'

  // Small screens show one phone at a time, and follow the story unless told otherwise.
  const lead = state === 'ARMED' || state === 'KNOCKING' ? 'bather' : 'family'
  const [choice, setChoice] = useState({ lead, show: lead })
  const show = choice.lead === lead ? choice.show : lead

  const story = state === 'ARMED' ? (events.length > 1 ? t.demoAnswered : t.demoArmed)
    : state === 'KNOCKING' ? (off ? t.demoKnockOff : t.demoKnock)
      : state === 'ALERTING' ? t.demoAlert
        : state === 'CLAIMED' ? t.demoClaimed
          : state === 'SAFE' ? t.demoSafe : t.demoUnresolved

  return <Page layout="demo">
    <section className="stack story">
      <h1 aria-live="polite">{story}</h1>
      {over && <>{again}<Link to="/">{t.demoOwn}</Link></>}
      <div>
        <h2>{t.demoLog}</h2>
        <ol className="log">{events.map((e, i) => <li key={i}>
          <span>{clock(Math.floor((e.at - events[0].at) / 1000) * 1000)}</span>
          {t.demoEvents[e.type] ?? e.type}
        </li>)}</ol>
      </div>
    </section>
    <div className="phones" data-show={show}>
      <div className="tabs">{([['bather', bather], ['family', family]] as const).map(([who, name]) =>
        <button key={who} aria-pressed={show === who} onClick={() => setChoice({ lead, show: who })}>
          {t.phoneOf(name)}
        </button>)}</div>
      <figure className="bather">
        <figcaption>{t.phoneOf(bather)}</figcaption>
        <div className="screen">{off ? <p>{t.phoneOff}</p>
          : <iframe title={t.phoneOf(bather)} src={'/d/demo?try=' + id} allow="autoplay" />}</div>
        <button onClick={() => setOff(!off)} disabled={over}>{off ? t.turnOn : t.turnOff}</button>
      </figure>
      <figure className="family-phone">
        <figcaption>{t.phoneOf(family)}</figcaption>
        <div className="screen">
          <iframe title={t.phoneOf(family)} src={`/f/${id}?try=1#${run.familyToken}`} allow="autoplay" />
        </div>
      </figure>
    </div>
  </Page>
}
