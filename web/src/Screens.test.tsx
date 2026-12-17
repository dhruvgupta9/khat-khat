// @vitest-environment jsdom
import { act, type ReactNode } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter } from 'react-router'
import { beforeEach, afterEach, it, expect, vi } from 'vitest'
import { Bather, Family } from './Screens'
import { OwnerScreen } from './Owner'
import { Demo } from './Demo'
import { Languages } from './ui'
import type { Session } from './api'

const person = { id: 'c1', name: 'Ravi' }
const door = { door: 'bath', name: 'Upstairs', lang: 'en', contacts: [{ ...person, linked: true }] }
const time = 1_800_000_000_000
const session: Session = {
  id: 's1', bather: 'Asha', place: door.name, lang: 'en', state: 'ARMED',
  serverNow: time, deadline: time + 480000, checkAfterSeconds: 480,
  role: 'bather', me: null, claimedBy: null, contacts: [{ ...person, alerted: false }], events: [],
}
const json = (value: unknown, status = 200) => Response.json(value, { status })
const fetchMock = vi.fn<typeof fetch>()
let root: Root
let node: HTMLDivElement

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(time + 300_000)
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('scrollTo', vi.fn())
  vi.stubGlobal('fetch', fetchMock.mockReset())
  const data = new Map<string, string>()
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => data.set(key, value),
    removeItem: (key: string) => data.delete(key),
  })
  node = document.createElement('div')
  document.body.append(node)
  root = createRoot(node)
})

afterEach(async () => {
  await act(() => root.unmount())
  node.remove()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

async function show(view: ReactNode = <Bather door="bath" />) {
  await act(async () => root.render(<Languages>{view}</Languages>))
}
function button(text: string) {
  const found = [...node.querySelectorAll('button')].find(b => b.textContent === text)
  if (!found) throw Error('Missing button ' + text + ' in ' + node.textContent)
  return found
}
async function click(text: string) {
  await act(async () => button(text).click())
}
async function enter(value: string) {
  const input = node.querySelector('input')!
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, value)
    input.dispatchEvent(new Event('input', { bubbles: true }))
  })
}
async function prepare() {
  fetchMock.mockResolvedValueOnce(json(door))
  await show()
  await enter('Asha')
}
async function start() {
  await prepare()
  fetchMock.mockResolvedValueOnce(json(session, 201)).mockImplementation(async () => json(session))
  await click('Start')
}

it('stays neutral while starting and rejects even a 200 with an ARMED body', async () => {
  await prepare()
  let reply!: (response: Response) => void
  fetchMock.mockImplementationOnce(() => new Promise(resolve => { reply = resolve }))
  await click('Start')
  expect(node.textContent).toContain('Starting…')
  expect(node.querySelector('.running')).toBeNull()
  await act(async () => reply(json(session, 200)))
  expect(node.querySelector('.danger')?.textContent).toContain('NOT PROTECTED')
  expect(node.querySelector('.running')).toBeNull()
})

it('persists the exact body before sending, then retries it after a lost reply and reload', async () => {
  await prepare()
  let persisted = ''
  fetchMock.mockImplementationOnce(async () => {
    persisted = JSON.stringify(JSON.parse(localStorage.getItem('kk:timer:bath')!).body)
    throw Error('offline')
  })
  await click('Start')
  expect(node.textContent).toContain('NOT PROTECTED')
  const request = fetchMock.mock.calls[1][1]!.body
  expect(persisted).toBe(request)
  expect(JSON.parse(persisted).batherKey.length).toBeGreaterThanOrEqual(64)
  await show(null)
  await show()
  fetchMock.mockResolvedValueOnce(json(session, 201)).mockResolvedValueOnce(json(session))
  await click('Retry')
  expect(fetchMock.mock.calls[2][1]!.body).toBe(request)
  expect(node.querySelector('.running')).toBeTruthy()
})

it('shows the server countdown when the phone is five minutes fast, even with reminders unticked', async () => {
  await start()
  expect(node.querySelector('[role=timer]')?.textContent).toBe('08:00')
  await act(async () => vi.advanceTimersByTime(1000))
  expect(node.querySelector('[role=timer]')?.textContent).toBe('07:59')
})

it('resumes with the original key after reload without another start', async () => {
  await start()
  const { batherKey } = JSON.parse(String(fetchMock.mock.calls[1][1]!.body))
  await show(null)
  fetchMock.mockReset().mockResolvedValueOnce(json({ ...session, state: 'KNOCKING' }))
  await show()
  expect(fetchMock).toHaveBeenCalledExactlyOnceWith(expect.stringMatching(/\/sessions\/s1$/),
    expect.objectContaining({ method: 'GET', headers: { Authorization: 'Bearer ' + batherKey } }))
  expect(button("I'm fine")).toBeTruthy()
})

function suspendedAudio() {
  const hit = vi.fn()
  const soundNode = {
    connect: () => soundNode, start: hit, stop: vi.fn(), frequency: { value: 0 },
    gain: { setValueAtTime: vi.fn(), linearRampToValueAtTime: vi.fn(), exponentialRampToValueAtTime: vi.fn() },
  }
  const audio = {
    state: 'suspended', currentTime: 0, sampleRate: 44100,
    resume: vi.fn(async () => { audio.state = 'running' }),
    close: vi.fn(async () => {}), onstatechange: () => {},
    createBuffer: () => ({ getChannelData: () => new Float32Array(10) }),
    createBufferSource: vi.fn(() => soundNode), createBiquadFilter: () => soundNode,
    createGain: () => soundNode, createOscillator: () => soundNode,
  }
  vi.stubGlobal('AudioContext', class { constructor() { return audio } })
  return audio
}

it('offers sound on reload during a knock and plays immediately after a tap', async () => {
  await start()
  await show(null)
  const audio = suspendedAudio()
  fetchMock.mockImplementation(async url => String(url).endsWith('.mp3')
    ? json({}, 404) : json({ ...session, state: 'KNOCKING' }))
  await show()
  expect(button("I'm fine")).toBeTruthy()
  expect(audio.createBufferSource).not.toHaveBeenCalled()
  await click('Sound is off. Tap to turn it on')
  expect(audio.resume).toHaveBeenCalled()
  expect(node.textContent).not.toContain('Sound is off')
  expect(audio.createBufferSource).toHaveBeenCalledTimes(2)

  await act(async () => { audio.state = 'suspended'; audio.onstatechange() })
  expect(node.textContent).toContain('Sound is off')
  await act(async () => { document.dispatchEvent(new KeyboardEvent('keydown', { key: 'a' })) })
  expect(node.textContent).not.toContain('Sound is off')
})

it('keeps the timer usable without AudioContext and explains the limitation', async () => {
  vi.stubGlobal('AudioContext', undefined)
  await start()
  expect(node.textContent).toContain('Sound is not available on this phone')
  expect(node.textContent).not.toContain('Tap to turn it on')
  expect(button("I'm out").disabled).toBe(false)
})

it('previews one pair of knocks and a voice without sending any request or starting a session', async () => {
  const audio = suspendedAudio()
  const speak = vi.fn()
  vi.stubGlobal('speechSynthesis', { speak, cancel: vi.fn() })
  vi.stubGlobal('SpeechSynthesisUtterance', class { constructor(public text: string) {} })
  fetchMock.mockImplementation(async () => json({}, 404))
  await prepare()
  fetchMock.mockClear()
  await click('Test the sound')
  await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
  expect(audio.createBufferSource).toHaveBeenCalledTimes(2)
  expect(speak).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ text: 'Khat khat. Are you okay?' }))
  expect(fetchMock).not.toHaveBeenCalled()
  expect(localStorage.getItem('kk:timer:bath')).toBeNull()
  expect(button('Start').disabled).toBe(false)
})

it('asks again by itself when the server is busy', async () => {
  await start()
  fetchMock.mockReset().mockResolvedValueOnce(json({ message: 'Service Unavailable' }, 503))
    .mockImplementation(async () => json({ ...session, state: 'SAFE' }))
  await click("I'm out")
  await act(async () => { await vi.advanceTimersByTimeAsync(1000) })
  expect(fetchMock.mock.calls.filter(([url]) => String(url).endsWith('/out'))).toHaveLength(2)
  expect(node.textContent).toContain('Timer ended')
  expect(node.textContent).not.toContain('busy')
})

it('refetches immediately on 409 wrong_state and renders the server decision', async () => {
  await start()
  fetchMock.mockReset().mockResolvedValueOnce(json({ error: 'wrong_state' }, 409))
    .mockResolvedValueOnce(json({ ...session, state: 'CLAIMED', claimedBy: person }))
  await click("I'm out")
  expect(fetchMock.mock.calls.map(([url]) => String(url).split('/').pop())).toEqual(['out', 's1'])
  expect(node.textContent).toContain('Ravi is on the way')
  expect(button("I'm out").disabled).toBe(false)
})

it('keeps a working response button after action failure and knocks locally without polls', async () => {
  await prepare()
  const short = { ...session, deadline: time + 8000 }
  fetchMock.mockResolvedValueOnce(json(short, 201)).mockRejectedValue(Error('offline'))
  await click('Start')
  await act(async () => { await vi.advanceTimersByTimeAsync(6500) })
  expect(node.textContent).toContain('Connection lost')
  expect(node.querySelector('.running')).toBeTruthy()
  await act(async () => { await vi.advanceTimersByTimeAsync(1500) })
  await click("I'm fine")
  expect(node.textContent).toContain('Couldn’t send')
  expect(button("I'm fine").disabled).toBe(false)
  fetchMock.mockResolvedValueOnce(json(session))
  await act(async () => { window.dispatchEvent(new Event('online')) })
  expect(node.textContent).not.toContain('Connection lost')
})

it('never shows a running timer once the server has lost the session', async () => {
  await start()
  expect(node.querySelector('.running')).toBeTruthy()
  fetchMock.mockReset().mockResolvedValueOnce(json({ error: 'not_found' }, 404)).mockResolvedValueOnce(json(door))
  await act(async () => { await vi.advanceTimersByTimeAsync(2000) })
  expect(node.querySelector('.running')).toBeNull()
  expect(node.textContent).toContain('NOT PROTECTED')
  await click('Start again')
  expect(button('Start')).toBeTruthy()
})

it('blocks the start without linked contacts', async () => {
  fetchMock.mockResolvedValueOnce(json({ ...door, contacts: [] }))
  await show()
  await enter('Asha')
  expect(button('Start').disabled).toBe(true)
  expect(node.textContent).toContain('Nobody is linked')
})

it('requires a continuous one-second keyboard hold for help', async () => {
  await start()
  const help = node.querySelector('button.help')!
  const key = (type: string) => act(async () => {
    help.dispatchEvent(new KeyboardEvent(type, { bubbles: true, key: ' ' }))
  })
  fetchMock.mockReset().mockResolvedValueOnce(json({ ...session, state: 'ALERTING' }))
  await key('keydown')
  await act(async () => vi.advanceTimersByTime(300))
  await key('keyup')
  await key('keydown')
  await act(async () => vi.advanceTimersByTime(999))
  expect(fetchMock).not.toHaveBeenCalled()
  await act(async () => { await vi.advanceTimersByTimeAsync(1) })
  expect(fetchMock.mock.calls[0][0]).toMatch(/\/sessions\/s1\/help$/)
  expect(node.textContent).toContain('Family has been alerted')
})

it('keeps the latest state when an older poll arrives late or a proxy sends invalid JSON data', async () => {
  await start()
  let late!: (response: Response) => void
  fetchMock.mockReset().mockImplementationOnce(() => new Promise(resolve => { late = resolve }))
    .mockResolvedValueOnce(json({ ...session, state: 'KNOCKING' }))
    .mockResolvedValueOnce(json({}))
  await act(async () => { await vi.advanceTimersByTimeAsync(2000) })
  await act(async () => { document.dispatchEvent(new Event('visibilitychange')) })
  await act(async () => late(json(session)))
  await act(async () => { await vi.advanceTimersByTimeAsync(2000) })
  expect(fetchMock).toHaveBeenCalledTimes(3)
  expect(button("I'm fine").disabled).toBe(false)
})

it('saves admin access and invite URLs, refreshes at three seconds, then stops once linked', async () => {
  const inviteUrl = 'https://t.me/example?start=test'
  const contact = { ...person, linked: false }
  fetchMock.mockResolvedValueOnce(json({ ...door, adminKey: 'admin' }, 201))
    .mockResolvedValueOnce(json({ ...door, contacts: [] }))
    .mockResolvedValueOnce(json({ ...contact, inviteUrl }, 201))
    .mockResolvedValueOnce(json({ ...door, contacts: [contact] }))
    .mockResolvedValueOnce(json(door))
  await show(<MemoryRouter><OwnerScreen /></MemoryRouter>)
  await enter('Upstairs')
  await click('Create door')
  await enter('Ravi')
  await click('Add')
  expect(node.textContent).toContain('Waiting for link')
  expect(localStorage.getItem('kk:doors')).toContain(inviteUrl)
  expect(fetchMock.mock.calls[2][1]?.headers).toMatchObject({ Authorization: 'Bearer admin' })
  await act(async () => { await vi.advanceTimersByTimeAsync(3000) })
  expect(node.textContent).toContain('Linked')
  await act(async () => { await vi.advanceTimersByTimeAsync(6000) })
  expect(fetchMock).toHaveBeenCalledTimes(5)
})

it('keeps the rescue instructions and safe action when another contact claims', async () => {
  const family = { ...session, role: 'family', state: 'ALERTING', me: person,
    events: [{ type: 'KNOCK', at: time - 45000 }] }
  fetchMock.mockResolvedValueOnce(json(family))
  await show(<Family id="s1" token="family-token" />)
  expect(node.textContent).toContain('45 sec ago')
  expect(node.querySelector('a')?.href).toBe('tel:112')
  expect(fetchMock.mock.calls[0][1]?.headers).toEqual({ Authorization: 'Bearer family-token' })
  fetchMock.mockResolvedValueOnce(json({ error: 'already_claimed' }, 409))
    .mockResolvedValueOnce(json({ ...family, state: 'CLAIMED', claimedBy: { id: 'c2', name: 'Dev' } }))
  await click("I'm going")
  expect(node.textContent).toContain('Dev is on the way')
  expect(node.querySelector('a')?.href).toBe('tel:112')
  expect(button('They are safe').disabled).toBe(false)
  expect(node.textContent).not.toContain("I can't go")
})

it('tells the demo story with two phones, and keeps going when one is switched off', async () => {
  const event = (type: string, at: number) => ({ type, at: time + at })
  const run = { ...session, id: 'd1', events: [event('ARMED', 0)] }
  fetchMock.mockResolvedValueOnce(json({ session: run, familyToken: 'token' }, 201))
    .mockImplementation(async () => json({ ...run, role: 'family', me: person }))
  await show(<MemoryRouter><Demo /></MemoryRouter>)
  await click('Start Asha’s timer')
  const pages = () => [...node.querySelectorAll('iframe')].map(f => f.getAttribute('src'))
  expect(pages()).toEqual(['/d/demo?try=d1', '/f/d1?try=1#token'])
  expect(JSON.parse(localStorage.getItem('kk:timer:demo')!).confirmed.session.id).toBe('d1')

  await click('Switch this phone off')
  expect(pages()).toEqual(['/f/d1?try=1#token'])
  expect(node.textContent).toContain('This phone is off')
  fetchMock.mockImplementation(async () => json({ ...run, role: 'family', me: person, state: 'ALERTING',
    events: [event('ARMED', 0), event('KNOCK', 10_200), event('ALERT', 25_300)] }))
  await act(async () => { await vi.advanceTimersByTimeAsync(2000) })
  expect(node.querySelector('h1')!.textContent).toContain('No answer, so Ravi is alerted')
  expect(node.querySelector('.log')!.textContent).toBe('00:00Timer started00:10Time’s up00:25Ravi alerted')
  expect(node.querySelector('.phones')!.getAttribute('data-show')).toBe('family')
})

it('can never call 112 from a pretend phone', async () => {
  vi.stubGlobal('location', { ...location, search: '?try=1' })
  fetchMock.mockImplementation(async () => json({ ...session, role: 'family', me: person, state: 'CLAIMED', claimedBy: person }))
  await show(<Family id="s1" token="t" />)
  expect(node.textContent).toContain('Call 112 (off in this demo)')
  expect(node.querySelector('[href^="tel:"]')).toBeNull()
})

// Last, because a loaded recording is kept for the whole page.
it('loads the recorded voice before starting and plays it instead of speech synthesis', async () => {
  const audio = Object.assign(suspendedAudio(), { decodeAudioData: vi.fn(async () => ({})) })
  const speak = vi.fn()
  vi.stubGlobal('speechSynthesis', { speak, cancel: vi.fn() })
  fetchMock.mockImplementation(async () => new Response('voice'))
  await prepare()
  expect(fetchMock).toHaveBeenCalledWith('/audio/knock-en.mp3')
  await click('Test the sound')
  await act(async () => { await vi.advanceTimersByTimeAsync(1000) })
  expect(audio.createBufferSource).toHaveBeenCalledTimes(3)
  expect(speak).not.toHaveBeenCalled()
})
