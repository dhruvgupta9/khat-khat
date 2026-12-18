import type { Lang, Words } from './strings'

export interface Person { id: string; name: string }
export interface Contact extends Person { linked: boolean }
export interface Door { door: string; name: string; lang: Lang; contacts: Contact[] }
export interface Owner extends Omit<Door, 'contacts'> {
  adminKey: string
  invites: Record<string, string>
}
export interface StartBody {
  requestId: string
  batherKey: string
  bather: string
  checkAfterSeconds: number
}
export interface Session {
  id: string
  place: string
  bather: string
  lang: Lang
  state: 'ARMED' | 'KNOCKING' | 'ALERTING' | 'CLAIMED' | 'SAFE' | 'UNRESOLVED'
  deadline: number
  serverNow: number
  checkAfterSeconds: number
  role: 'bather' | 'family'
  me: Person | null
  claimedBy: Person | null
  contacts: (Person & { alerted: boolean })[]
  events: { at: number; type: string; by?: string }[]
}

export type Action = 'out' | 'ok' | 'help' | 'claim' | 'safe' | 'release'
export type Failure = 'network' | 'busy' | 'bad_request' | 'forbidden' | 'not_found' |
  'wrong_state' | 'already_claimed' | 'too_many_contacts' | 'not_armed' | 'no_contacts' |
  'unconfirmed' | 'interrupted' | 'failedAction' | 'storage' | 'secure' | 'invalid'

export class ApiError extends Error {
  constructor(readonly code: Failure, readonly status = 0) { super(code) }
}

export function reason(error: unknown, fallback: Failure = 'network'): Failure {
  return error instanceof ApiError ? error.code : fallback
}

export function message(t: Words, key: Failure) {
  return Object.hasOwn(t, key) && typeof t[key] === 'string' ? t[key] : t.busy
}

const base = (import.meta.env.VITE_API_URL || 'http://localhost:8787').replace(/\/+$/, '')
interface Options { method?: 'GET' | 'POST' | 'DELETE'; body?: object; key?: string; created?: boolean }

export async function api<T>(path: string, { method = 'GET', body, key, created }: Options = {}): Promise<T> {
  const headers: Record<string, string> = {}
  if (body) headers['Content-Type'] = 'application/json'
  if (key) headers.Authorization = 'Bearer ' + key
  const response = await fetch(base + path, {
    method, headers, body: JSON.stringify(body), cache: 'no-store',
    signal: AbortSignal.timeout(method === 'GET' ? 5000 : 12000),
  })
  if (response.status !== (created ? 201 : 200)) {
    const data = await response.json().catch(() => null)
    // A 404 without our error code did not come from our backend, so the backend is not there.
    const unknown = created ? 'unconfirmed' : response.status === 404 ? 'network' : 'busy'
    throw new ApiError(data?.error || unknown, response.status)
  }
  return response.json()
}

// A proxy or interrupted response must never replace the last usable timer.
export async function sessionApi(path: string, options: Options): Promise<Session> {
  const data = await api<Session>(path, options)
  if (!data?.id || !['bather', 'family'].includes(data.role)
    || (options.created && data.role !== 'bather')
    || !['ARMED', 'KNOCKING', 'ALERTING', 'CLAIMED', 'SAFE', 'UNRESOLVED'].includes(data.state)
    || !Number.isFinite(data.serverNow) || !Number.isFinite(data.deadline)
    || !Array.isArray(data.events) || (data.lang !== 'en' && data.lang !== 'hi')) {
    throw new ApiError(options.created ? 'unconfirmed' : 'network')
  }
  return data
}

export function read<T>(key: string, fallback: T): T {
  try { return JSON.parse(localStorage.getItem(key) ?? 'null') ?? fallback }
  catch { return fallback }
}

export function save(key: string, value: unknown) {
  try {
    if (value === null) localStorage.removeItem(key)
    else localStorage.setItem(key, JSON.stringify(value))
  } catch { throw new ApiError('storage') }
}

export const doorPath = (id: string) => '/doors/' + encodeURIComponent(id)
