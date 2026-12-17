import { useCallback, useEffect, useRef, useState } from 'react'
import { sessionApi, ApiError, reason, type Session, type Action, type Failure } from './api'
import { useWords } from './ui'

export interface Sample { session: Session; received: number }

export function serverTime(sample: Sample, now: number) {
  return sample.session.serverNow + Math.max(0, now - sample.received)
}

export function clock(ms: number) {
  const seconds = Math.max(0, Math.ceil(ms / 1000))
  return [Math.floor(seconds / 60), seconds % 60].map(n => String(n).padStart(2, '0')).join(':')
}

// A repeated action does no harm, so a busy server is asked again before bothering anyone.
async function whileBusy<T>(send: () => Promise<T>, tries = 3): Promise<T> {
  try { return await send() }
  catch (e) {
    if (tries <= 1 || !(e instanceof ApiError) || e.status < 429) throw e
    await new Promise(resolve => setTimeout(resolve, 700))
    return whileBusy(send, tries - 1)
  }
}

export function useSession(id: string, key: string, initial?: Sample, remember?: (data: Sample) => void) {
  const [sample, setSample] = useState(initial)
  const [now, setNow] = useState(() => performance.now())
  const [error, setError] = useState<Failure>()
  const [loadingError, setLoadingError] = useState<Failure>()
  const [busy, setBusy] = useState(false)
  const { useDefault: setLanguage } = useWords()
  const path = '/sessions/' + encodeURIComponent(id)
  const sequence = useRef(0)
  const latest = useRef({ request: 0, serverNow: 0 })
  const mounted = useRef(true)
  const ended = sample?.session.state === 'SAFE'

  const accept = useCallback((session: Session, request: number) => {
    if (!mounted.current || request < latest.current.request || session.serverNow < latest.current.serverNow) return
    latest.current = { request, serverNow: session.serverNow }
    const next = { session, received: performance.now() }
    setSample(next)
    setNow(next.received)
    setLoadingError(undefined)
    setLanguage(session.lang)
    remember?.(next)
  }, [setLanguage, remember])

  const refresh = useCallback(async () => {
    const request = ++sequence.current
    try {
      accept(await sessionApi(path, { key }), request)
    } catch (e) {
      if (mounted.current && request >= latest.current.request) setLoadingError(reason(e))
    }
  }, [accept, key, path])

  useEffect(() => {
    mounted.current = true
    if (ended) return
    void refresh()
    const poll = setInterval(refresh, 2000)
    const tick = setInterval(() => setNow(performance.now()), 250)
    window.addEventListener('online', refresh)
    document.addEventListener('visibilitychange', refresh)
    return () => {
      mounted.current = false
      clearInterval(poll)
      clearInterval(tick)
      window.removeEventListener('online', refresh)
      document.removeEventListener('visibilitychange', refresh)
    }
  }, [refresh, ended])

  async function act(action: Action) {
    if (busy) return
    setBusy(true)
    setError(undefined)
    try {
      const updated = await whileBusy(() => sessionApi(path + '/' + action, { key, method: 'POST' }))
      // Discard reads started before the action was acknowledged.
      accept(updated, ++sequence.current)
    } catch (e) {
      setError(reason(e, 'failedAction'))
      if (e instanceof ApiError && e.status === 409) void refresh()
    } finally { setBusy(false) }
  }

  return {
    session: sample?.session, now: sample ? serverTime(sample, now) : 0,
    lost: !ended && !!sample && now - sample.received > 6000,
    busy, act, error, loadingError, refresh,
  }
}
