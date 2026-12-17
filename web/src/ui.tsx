import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { words, type Lang, type Words } from './strings'
import { message, type Failure } from './api'

interface Locale { lang: Lang; t: Words; useDefault: (value: Lang) => void; toggle: () => void }
const Language = createContext<Locale | null>(null)

export function useWords() {
  return useContext(Language)!
}

export function Languages({ children }: { children: ReactNode }) {
  const [preferred, setPreferred] = useState<Lang>()
  const [initial, setInitial] = useState<Lang>('en')
  const lang = preferred ?? initial
  useEffect(() => {
    document.documentElement.lang = lang
    document.title = words[lang].brand
  }, [lang])
  return <Language.Provider value={{
    lang, t: words[lang], useDefault: setInitial,
    toggle: () => setPreferred(lang === 'en' ? 'hi' : 'en'),
  }}>{children}</Language.Provider>
}

const icons = {
  globe: <><circle cx="12" cy="12" r="10"/><ellipse cx="12" cy="12" rx="4.5" ry="10"/><path d="M2 12h20"/></>,
  arrow: <path d="M3 12h18m-8-8 8 8-8 8"/>,
  check: <path d="m4 12 5 5L20 6"/>,
  door: <><path d="M2 21h20M5 21V3h14v18M5 3l10 3v15"/><circle cx="12" cy="13" r=".6"/></>,
  info: <><circle cx="12" cy="12" r="10"/><path d="M12 11v6m0-10v.2"/></>,
  clock: <><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></>,
  qr: <path d="M3 3h6v6H3zM15 3h6v6h-6zM3 15h6v6H3zm12 0h2v2h-2zm6 0v3m-6 3h3m3 0h.01"/>,
  alert: <path d="M10.3 4a2 2 0 0 1 3.4 0l8 14a2 2 0 0 1-1.7 3H4a2 2 0 0 1-1.7-3zM12 9v4m0 4v.1"/>,
}

export function Icon({ name }: { name: keyof typeof icons }) {
  return <svg aria-hidden="true" viewBox="0 0 24 24" width="24" height="24" fill="none"
    stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">{icons[name]}</svg>
}

export function Page({ children, tone = '', layout = 'column' }: {
  children: ReactNode; tone?: string; layout?: string
}) {
  const { t, lang, toggle } = useWords()
  useEffect(() => { window.scrollTo?.(0, 0) }, [tone, layout])
  return <div className={'page ' + tone}>
    <header>
      <div className="brand"><img src="/door.svg" width="47" height="46" alt="" />{t.brand}</div>
      <button className="toggle" lang={lang === 'en' ? 'hi' : 'en'} onClick={toggle}>
        <Icon name="globe" />{t.switchTo}
      </button>
    </header>
    <main className={layout}>{children}</main>
  </div>
}

export function ErrorNote({ error }: { error?: Failure }) {
  const { t } = useWords()
  return error && <p role="alert" className="error">{message(t, error)}</p>
}

export function Waiting({ error, retry }: { error?: Failure; retry?: () => void }) {
  const { t } = useWords()
  return <Page layout="column center">{error
    ? <><ErrorNote error={error} />{retry && <button className="primary" onClick={retry}>{t.retry}</button>}</>
    : <p role="status">{t.loading}</p>}</Page>
}
