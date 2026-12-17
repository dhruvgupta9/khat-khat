import { useCallback, useEffect, useRef } from 'react'
import { words, type Lang } from './strings'

let context: AudioContext | undefined
const recordings = new Map<Lang, AudioBuffer>()

export function unlockAudio(lang: Lang) {
  try {
    context ??= new AudioContext()
    const audio = context
    void audio.resume().catch(() => {})
    if (!recordings.has(lang)) {
      void fetch('/audio/knock-' + lang + '.mp3').then(async response => {
        if (response.ok) recordings.set(lang, await audio.decodeAudioData(await response.arrayBuffer()))
      }).catch(() => { /* Speech synthesis is the fallback. */ })
    }
  } catch { /* The visual prompt works without audio. */ }
}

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

export function useKnock(active: boolean, lang: Lang) {
  useEffect(() => {
    if (!active) return
    unlockAudio(lang)
    let speechTimer: number
    let voice: AudioBufferSourceNode | undefined
    function repeat() {
      navigator.vibrate?.([220, 100, 220])
      if (context?.state === 'running') {
        knock(context, context.currentTime)
        knock(context, context.currentTime + 0.24)
      }
      speechTimer = window.setTimeout(() => {
        const file = recordings.get(lang)
        if (file && context?.state === 'running') {
          voice = context.createBufferSource()
          voice.buffer = file
          voice.connect(context.destination)
          voice.start()
        } else if (window.speechSynthesis && !speechSynthesis.speaking) {
          const phrase = new SpeechSynthesisUtterance(words[lang].knock)
          phrase.lang = lang === 'hi' ? 'hi-IN' : 'en-IN'
          speechSynthesis.speak(phrase)
        }
      }, 550)
    }
    repeat()
    const interval = setInterval(repeat, 4500)
    return () => {
      clearInterval(interval)
      clearTimeout(speechTimer)
      voice?.stop()
      window.speechSynthesis?.cancel()
      navigator.vibrate?.(0)
    }
  }, [active, lang])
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

