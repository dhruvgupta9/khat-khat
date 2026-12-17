import { useCallback, useEffect, useRef, useState } from 'react'
import { words, type Lang } from './strings'

const recordings = new Map<Lang, AudioBuffer>()

export function useAudio() {
  const context = useRef<AudioContext | undefined>(undefined)
  const [unavailable, setUnavailable] = useState(typeof AudioContext === 'undefined')
  const [running, setRunning] = useState(false)

  const prepare = useCallback(() => {
    if (context.current) return context.current
    try {
      const audio = new AudioContext()
      context.current = audio
      audio.onstatechange = () => setRunning(audio.state === 'running')
      setRunning(audio.state === 'running')
      return audio
    } catch {
      setUnavailable(true)
    }
  }, [])

  const enable = useCallback(() => {
    const audio = prepare()
    if (audio && audio.state !== 'running') {
      void audio.resume().then(() => setRunning(audio.state === 'running')).catch(() => {})
    }
    return audio
  }, [prepare])

  useEffect(() => () => {
    const audio = context.current
    if (audio) {
      audio.onstatechange = null
      void audio.close().catch(() => {})
      context.current = undefined
    }
  }, [])

  return { prepare, enable, running, unavailable }
}

export type Sound = ReturnType<typeof useAudio>

// A short, filtered impact followed by the resonances of a wooden panel.
function knock(audio: AudioContext, at: number) {
  const noise = audio.createBuffer(1, Math.floor(audio.sampleRate * 0.04), audio.sampleRate)
  const samples = noise.getChannelData(0)
  for (let i = 0; i < samples.length; i++) samples[i] = Math.random() * 2 - 1
  const hit = audio.createBufferSource()
  hit.buffer = noise
  const filter = audio.createBiquadFilter()
  filter.type = 'bandpass'
  filter.frequency.value = 1200
  const impact = audio.createGain()
  impact.gain.setValueAtTime(1, at)
  impact.gain.exponentialRampToValueAtTime(0.001, at + 0.04)
  hit.connect(filter).connect(impact).connect(audio.destination)
  hit.start(at)
  for (const frequency of [178, 355, 535]) {
    const tone = audio.createOscillator()
    tone.frequency.value = frequency
    const gain = audio.createGain()
    gain.gain.setValueAtTime(0, at)
    gain.gain.linearRampToValueAtTime(0.38, at + 0.002)
    gain.gain.exponentialRampToValueAtTime(0.001, at + 0.18)
    tone.connect(gain).connect(audio.destination)
    tone.start(at)
    tone.stop(at + 0.2)
  }
}

// Loaded early, so the voice still plays if the connection drops later.
export function useVoice(lang: Lang, { prepare, unavailable }: Sound) {
  useEffect(() => {
    const audio = unavailable ? undefined : prepare()
    if (audio && !recordings.has(lang)) {
      void fetch('/audio/knock-' + lang + '.mp3').then(async response => {
        if (response.ok) recordings.set(lang, await audio.decodeAudioData(await response.arrayBuffer()))
      }).catch(() => { /* Speech synthesis is the fallback. */ })
    }
  }, [lang, prepare, unavailable])
}

export function useKnock(open: boolean, active: boolean, lang: Lang, sound: Sound) {
  const { prepare, enable, running, unavailable } = sound
  useVoice(lang, sound)

  useEffect(() => {
    if (!open || running || unavailable) return
    // Touch browsers can require the end of a gesture to allow playback.
    const gestures = ['pointerdown', 'touchend', 'keydown', 'click']
    for (const event of gestures) document.addEventListener(event, enable, true)
    return () => {
      for (const event of gestures) document.removeEventListener(event, enable, true)
    }
  }, [open, running, unavailable, enable])

  useEffect(() => {
    if (!open || !active) return
    let stop: (() => void) | undefined
    function repeat() {
      navigator.vibrate?.([220, 100, 220])
      if (running || unavailable) stop = playKnock(running ? prepare() : undefined, lang)
    }
    repeat()
    const interval = setInterval(repeat, 4500)
    return () => {
      clearInterval(interval)
      stop?.()
      navigator.vibrate?.(0)
    }
  }, [open, active, lang, running, unavailable, prepare])
}

export function playKnock(audio: AudioContext | undefined, lang: Lang) {
  if (audio) {
    knock(audio, audio.currentTime)
    knock(audio, audio.currentTime + 0.24)
  }
  let voice: AudioBufferSourceNode | undefined
  const timer = window.setTimeout(() => {
    const file = recordings.get(lang)
    if (file && audio?.state === 'running') {
      voice = audio.createBufferSource()
      voice.buffer = file
      voice.connect(audio.destination)
      voice.start()
    } else if (window.speechSynthesis && !speechSynthesis.speaking) {
      const phrase = new SpeechSynthesisUtterance(words[lang].knock)
      phrase.lang = lang === 'hi' ? 'hi-IN' : 'en-IN'
      speechSynthesis.speak(phrase)
    }
  }, 550)
  return () => {
    clearTimeout(timer)
    voice?.stop()
    window.speechSynthesis?.cancel()
  }
}

export function useWakeLock() {
  const lease = useRef<WakeLockSentinel | undefined>(undefined)
  const active = useRef(false)
  const acquire = useCallback(async () => {
    active.current = true
    try {
      if (!navigator.wakeLock || (lease.current && !lease.current.released)) return
      const result = await navigator.wakeLock.request('screen')
      if (active.current) lease.current = result
      else await result.release()
    } catch { /* Low battery or an unsupported device can prevent locking. */ }
  }, [])
  const release = useCallback(() => {
    active.current = false
    void lease.current?.release().catch(() => {})
    lease.current = undefined
  }, [])
  useEffect(() => {
    function visible() {
      if (active.current && document.visibilityState === 'visible') void acquire()
    }
    document.addEventListener('visibilitychange', visible)
    return () => {
      document.removeEventListener('visibilitychange', visible)
      release()
    }
  }, [acquire, release])
  return { acquire, release }
}

