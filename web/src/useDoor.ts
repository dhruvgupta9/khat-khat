import { useCallback, useEffect, useRef, useState } from 'react'
import { api, doorPath, reason, type Door, type Failure } from './api'
import { useWords } from './ui'

export function useDoor(id: string) {
  const [door, setDoor] = useState<Door>()
  const [error, setError] = useState<Failure>()
  const { useDefault: setLanguage } = useWords()
  const requests = useRef({ sent: 0, applied: 0 })
  const refresh = useCallback(async () => {
    const queue = requests.current
    const current = ++queue.sent
    try {
      const result = await api<Door>(doorPath(id))
      // A slow response is still useful until a newer one has arrived.
      if (current <= queue.applied) return
      queue.applied = current
      setDoor(result)
      setLanguage(result.lang)
      setError(undefined)
    } catch (e) {
      if (current > queue.applied) setError(reason(e))
    }
  }, [id, setLanguage])

  useEffect(() => {
    const queue = requests.current
    void refresh()
    window.addEventListener('online', refresh)
    document.addEventListener('visibilitychange', refresh)
    return () => {
      queue.applied = queue.sent
      window.removeEventListener('online', refresh)
      document.removeEventListener('visibilitychange', refresh)
    }
  }, [refresh])

  const waiting = door?.contacts.some(c => !c.linked)
  useEffect(() => {
    if (!waiting) return
    const timer = setInterval(refresh, 3000)
    return () => clearInterval(timer)
  }, [waiting, refresh])

  return { door, error, refresh }
}
