import { useSyncExternalStore } from 'react'
import { api, unwrap, type Schemas } from './api/client'
import { fetchSample, type GameMode } from './api/game'

export type Preview = Schemas['PreviewOut']
type State = { key: string | null; status: 'idle' | 'loading' | 'playing' | 'error'; error: string | null }

/**
 * One audio element for the whole app, so only one preview plays at a time. iOS only lets
 * a page play sound after a tap: the first `unlock()` (from a tap) makes later plays work.
 */
let audio: HTMLAudioElement | null = null
let state: State = { key: null, status: 'idle', error: null }
let stopAt: number | null = null
const listeners = new Set<() => void>()
// Told as the sound moves on (several times a second): only what shows a position listens.
const moved = new Set<() => void>()

function set(next: Partial<State>) {
  state = { ...state, ...next }
  listeners.forEach((l) => l())
}

function element(): HTMLAudioElement {
  if (!audio) {
    audio = new Audio()
    audio.preload = 'auto'
    audio.addEventListener('ended', () => set({ status: 'idle', key: null }))
    audio.addEventListener('pause', () => {
      if (state.status === 'playing') set({ status: 'idle', key: null })
    })
    audio.addEventListener('timeupdate', () => {
      if (stopAt !== null && audio && audio.currentTime >= stopAt) audio.pause()
      moved.forEach((l) => l())
    })
    audio.addEventListener('seeked', () => moved.forEach((l) => l()))
  }
  return audio
}

/** 0.1 s of silence as a WAV data URL (8 kHz, 8-bit mono). */
function silentWav(): string {
  const samples = 800
  const bytes = new Uint8Array(44 + samples)
  const view = new DataView(bytes.buffer)
  const text = (offset: number, value: string) => [...value].forEach((c, i) => view.setUint8(offset + i, c.charCodeAt(0)))
  text(0, 'RIFF')
  view.setUint32(4, 36 + samples, true)
  text(8, 'WAVEfmt ')
  view.setUint32(16, 16, true) // fmt chunk size
  view.setUint16(20, 1, true) // PCM
  view.setUint16(22, 1, true) // mono
  view.setUint32(24, 8000, true) // sample rate
  view.setUint32(28, 8000, true) // byte rate
  view.setUint16(32, 1, true) // block align
  view.setUint16(34, 8, true) // bits per sample
  text(36, 'data')
  view.setUint32(40, samples, true)
  bytes.fill(128, 44) // 8-bit silence
  let binary = ''
  bytes.forEach((b) => (binary += String.fromCharCode(b)))
  return `data:audio/wav;base64,${btoa(binary)}`
}

// iOS lets an audio element play without a tap once it has played after one.
let unlocked = false
let unlocking: Promise<void> | null = null

/** Call from a tap before playing later without one (iOS). */
export function unlockAudio() {
  if (unlocked || unlocking) return
  const el = element()
  // A moment of silence, played and paused at once. A clip mustn't replace it before that
  // play has started, or the unlock never happens (see playClip).
  el.src = silentWav()
  unlocking = el.play().then(
    () => {
      unlocked = true
      el.pause()
    },
    () => undefined,
  )
  void unlocking.finally(() => (unlocking = null))
}

/** The browser refused to play without a tap (iOS, after a slow load). */
export function blockedByBrowser(e: unknown): boolean {
  return e instanceof Error && e.name === 'NotAllowedError'
}

/** The play was cut short by another one (or a stop): nothing went wrong. */
export function interrupted(e: unknown): boolean {
  return e instanceof Error && e.name === 'AbortError'
}

function previewInfo(libraryId: number, ratingKey: number): Promise<Preview> {
  return unwrap(
    api.GET('/api/libraries/{library_id}/tracks/{rating_key}/preview', {
      params: { path: { library_id: libraryId, rating_key: ratingKey } },
    }),
  )
}

const previewStarts = new Set<() => void>()

/** Called when a preview starts (the player pauses: one sound at a time). */
export function onPreviewPlay(f: () => void): () => void {
  previewStarts.add(f)
  return () => previewStarts.delete(f)
}

/** Play a prepared clip from where its music starts, for `seconds` (default: the clip).
 * The start goes in the URL (`#t=`), and play() is called straight away: iOS doesn't load
 * media until it's asked to play, so waiting for metadata first would never finish. */
export async function playClip(key: string, preview: Preview, seconds?: number): Promise<void> {
  previewStarts.forEach((f) => f())
  const el = element()
  set({ key, status: 'loading', error: null })
  if (unlocking) await unlocking
  const start = preview.start_ms / 1000
  el.src = start > 0 ? `${preview.url}#t=${start.toFixed(2)}` : preview.url
  stopAt = seconds ? start + seconds : null
  try {
    await el.play()
    unlocked = true
    if (state.key !== key) return // something else started meanwhile
    set({ status: 'playing' })
  } catch (e) {
    if (state.key === key) set({ status: 'error', error: e instanceof Error ? e.message : 'Playback failed.', key: null })
    throw e
  }
}

/** Fetch a song's preview and play it. */
export async function playTrack(libraryId: number, ratingKey: number): Promise<void> {
  const key = `track:${libraryId}:${ratingKey}`
  set({ key, status: 'loading', error: null })
  try {
    const preview = await previewInfo(libraryId, ratingKey)
    if (state.key !== key) return
    await playClip(key, preview)
  } catch (e) {
    if (state.key === key) set({ status: 'error', error: e instanceof Error ? e.message : 'Playback failed.', key: null })
  }
}

/** Play the song for a rating card: the song itself, or an album's or artist's popular one
 * (avoiding silent intros). */
export async function playSample(libraryId: number, mode: GameMode, ratingKey: number): Promise<void> {
  const key = sampleKey(libraryId, mode, ratingKey)
  set({ key, status: 'loading', error: null })
  try {
    const sample = await fetchSample(libraryId, mode, ratingKey)
    if (state.key !== key) return
    if (!sample.playable || !sample.preview) {
      set({ key: null, status: 'error', error: 'Nothing to play for this one (no audio file for it).' })
      return
    }
    await playClip(key, sample.preview)
  } catch (e) {
    if (state.key === key) set({ status: 'error', error: e instanceof Error ? e.message : 'Playback failed.', key: null })
  }
}

export function sampleKey(libraryId: number, mode: GameMode, ratingKey: number) {
  return `sample:${libraryId}:${mode}:${ratingKey}`
}

export function stopAudio() {
  audio?.pause()
  if (state.key !== null || state.status !== 'idle') set({ key: null, status: 'idle' })
}

/** Move what's playing to `seconds` into its file. It then plays on until stopped: whoever
 * moves about in a clip has taken over from its timed stop. */
export function seekAudio(seconds: number) {
  if (!audio || state.key === null) return
  stopAt = null
  audio.currentTime = Math.max(0, seconds)
}

/** How far into its file `key` is, in whole seconds; null while it isn't the one playing. */
export function useAudioPosition(key: string): number | null {
  const at = () => (state.key === key && state.status === 'playing' && audio ? Math.floor(audio.currentTime) : null)
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      moved.add(l)
      return () => {
        listeners.delete(l)
        moved.delete(l)
      }
    },
    at,
    at,
  )
}

export function useAudio(): State {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => state,
    () => state,
  )
}
