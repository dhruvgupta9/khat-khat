import { useState, type FormEvent } from 'react'
import { QRCodeSVG } from 'qrcode.react'
import { Link } from 'react-router'
import { api, doorPath, read, reason, save, type Owner, type Contact, type Failure, type Person } from './api'
import { words, type Lang } from './strings'
import { Icon, Page, useWords, ErrorNote } from './ui'
import { useDoor } from './useDoor'

const ownersKey = 'kk:doors'

export function OwnerScreen() {
  const [owners, setOwners] = useState(() => read<Owner[]>(ownersKey, []))
  const [current, setCurrent] = useState<Owner | undefined>(owners[0])
  const { t } = useWords()
  function store(owner: Owner) {
    const all = [owner, ...owners.filter(item => item.door !== owner.door)]
    setOwners(all)
    setCurrent(owner)
    save(ownersKey, all)
  }

  const chooser = owners.length > 0 && <nav aria-label={t.myDoors}>
    {owners.filter(o => o !== current).map(o =>
      <button className="text" key={o.door} onClick={() => setCurrent(o)}>{o.name}</button>)}
    {current && <button className="text" onClick={() => setCurrent(undefined)}>{t.newDoor}</button>}
    {current && <Link className="see" to="/demo">{t.demoTitle}</Link>}
  </nav>
  return current
    ? <Page layout="manage"><Manage key={current.door} owner={current} store={store} />{chooser}</Page>
    : <Page layout="setup"><img className="scene" src="/bathroom.svg" alt="" />
        <div><Create store={store} />{chooser}</div>
      </Page>
}

function Create({ store }: { store: (owner: Owner) => void }) {
  const { t, lang } = useWords()
  const [choice, setChoice] = useState<Lang>()
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Failure>()
  const language = choice ?? lang
  async function create(e: FormEvent) {
    e.preventDefault()
    if (!name.trim()) return setError('bad_request')
    setBusy(true)
    try {
      save(ownersKey, read(ownersKey, []))
      const owner = await api<Omit<Owner, 'invites'>>('/doors', {
        method: 'POST', body: { name: name.trim(), lang: language }, created: true,
      })
      store({ ...owner, invites: {} })
    } catch (e) { setError(reason(e)) }
    finally { setBusy(false) }
  }
  return <form className="stack" onSubmit={create}>
    <div><h1>{t.setup}</h1><p className="intro">{t.intro}</p>
      <Link className="see" to="/demo">{t.demoTitle}<Icon name="arrow" /></Link></div>
    <label>{t.doorName}
      <span className="field"><Icon name="door" />
        <input required maxLength={60} placeholder={t.example} value={name} onChange={e => setName(e.target.value)} />
      </span>
    </label>
    <fieldset><legend>{t.alertLang}</legend>
      <div className="choices">{(['en', 'hi'] as const).map(l =>
        <button type="button" key={l} lang={l} aria-pressed={language === l} onClick={() => setChoice(l)}>
          <span className="radio" />{words[l].language}
        </button>)}</div>
    </fieldset>
    <ErrorNote error={error} />
    <button className="primary" disabled={busy}>{busy ? t.sending : t.create}<Icon name="arrow" /></button>
    <p className="hint"><Icon name="qr" />{t.next}</p>
  </form>
}

function Invitation({ url }: { url: string }) {
  const { t } = useWords()
  const [copied, setCopied] = useState<boolean>()
  async function copy() {
    try { await navigator.clipboard.writeText(url); setCopied(true) }
    catch { setCopied(false) }
  }
  return <>
    <div className="row"><a href={url} target="_blank" rel="noreferrer">{url}</a>
      <button onClick={copy}>{copied ? t.copied : t.copy}</button>
    </div>
    {copied === false && <p role="alert">{t.copyFailed}</p>}
  </>
}

type Delivery = Person & { delivered: boolean }

function Manage({ owner, store }: { owner: Owner; store: (owner: Owner) => void }) {
  const { t } = useWords()
  const { door, refresh, error: loadError } = useDoor(owner.door)
  const [name, setName] = useState('')
  const [remove, setRemove] = useState<string>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Failure>()
  const [results, setResults] = useState<Delivery[]>()
  const key = owner.adminKey
  const path = doorPath(owner.door)
  const contacts = door?.contacts ?? []

  async function submit(task: () => Promise<void>) {
    setError(undefined)
    setBusy(true)
    setResults(undefined)
    try { await task() }
    catch (e) { setError(reason(e)) }
    finally { setBusy(false) }
  }
  async function add() {
    const contact = await api<Contact & { inviteUrl: string | null }>(path + '/contacts', {
      key, method: 'POST', created: true, body: { name: name.trim() },
    })
    setName('')
    if (contact.inviteUrl) store({ ...owner, invites: { ...owner.invites, [contact.id]: contact.inviteUrl } })
    await refresh()
  }
  async function erase(id: string) {
    await api(path + '/contacts/' + encodeURIComponent(id), { key, method: 'DELETE' })
    setRemove(undefined)
    const invites = { ...owner.invites }
    delete invites[id]
    store({ ...owner, invites })
    await refresh()
  }
  async function test() {
    const data = await api<{ results: Delivery[] }>(path + '/test', { key, method: 'POST' })
    setResults(data.results)
  }

  return <>
    <section className="stack">
      <h1>{owner.name}</h1>
      <div><h2>{t.contacts}</h2><p>{t.order}</p></div>
      {!door && !loadError && <p role="status">{t.loading}</p>}
      {loadError && <><ErrorNote error={loadError} /><button onClick={refresh}>{t.retry}</button></>}
      {contacts.length > 0 && <ol className="contacts" aria-live="polite">{contacts.map(c =>
        <li key={c.id}>
          <div className="row"><strong>{c.name}</strong><span>{c.linked ? t.linked : t.pending}</span>
            <button disabled={busy} className="text" onClick={() => setRemove(c.id)}>{t.remove}</button>
          </div>
          {remove === c.id && <div><p>{t.removeCheck(c.name)}</p>
            <div className="row"><button onClick={() => setRemove(undefined)}>{t.cancel}</button>
              <button disabled={busy} onClick={() => submit(() => erase(c.id))}>{t.remove}</button>
            </div>
          </div>}
          {owner.invites[c.id] && <Invitation url={owner.invites[c.id]} />}
        </li>)}</ol>}
      {contacts.some(c => !c.linked) && <p>{t.invite}</p>}
      {door && contacts.length < 5 && <form onSubmit={e => { e.preventDefault(); void submit(add) }}>
        <label htmlFor="contact">{t.contactName}</label>
        <div className="row"><input id="contact" required maxLength={60} value={name} onChange={e => setName(e.target.value)} />
          <button className="yellow" disabled={busy || !name.trim()}>{t.add}</button>
        </div>
      </form>}
      <ErrorNote error={error} />
      <button className="primary" disabled={busy || !contacts.some(c => c.linked)} onClick={() => submit(test)}>
        {busy ? t.sending : t.test}
      </button>
      <div role="status">{results?.length === 0 && t.noTest}
        {results?.map(c => <p key={c.id}><strong>{c.name}</strong> · {c.delivered ? t.delivered : t.undelivered}</p>)}
      </div>
    </section>
    <Sticker owner={owner} />
  </>
}

function Sticker({ owner }: { owner: Owner }) {
  const { t } = useWords()
  const url = '/d/' + encodeURIComponent(owner.door)
  return <aside className="stack" aria-label={t.sticker}>
    <div className="sticker">
      <h2>{owner.name}</h2>
      <QRCodeSVG value={location.origin + url} size={260} marginSize={4} level="M" />
      <strong lang="en">{words.en.scan}</strong>
      <strong lang="hi">{words.hi.scan}</strong>
      <p lang="en">{words.en.reminder}</p>
      <p lang="hi">{words.hi.reminder}</p>
    </div>
    <button onClick={() => window.print()}>{t.print}</button>
    <Link to={url}>{t.open}</Link>
  </aside>
}
