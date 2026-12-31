import { useEffect, useRef, useState } from 'react'
import { errorMessage } from '../api/client'
import type { Example, LibraryArtist } from '../api/myLibrary'
import { streamUrl } from '../api/player'
import { blockedByBrowser, interrupted, playClip, stopAudio, useAudio, useAudioPosition } from '../audio'
import { Artwork } from '../components/library'
import { Button, Notice, Spinner } from '../components/ui'
import { genreColour, genreName } from './genres'
import { Icon, LeaveOut } from './parts'
import { isIn, type Place, type Rule } from './rule'
import { useExamples } from './useExamples'

/** How much of each track is played. */
const SECONDS = 20
const keyOf = (e: Example) => `my-library:${e.item_key}`

/** The wizard's second step: eight tracks the library's radios could play, one after another,
 * and artists to leave out as you hear them. */
export function ListenStep({
  libraryId,
  rule,
  places,
  artists,
  onLeaveOut,
}: {
  libraryId: number
  rule: Rule
  /** Where the rule puts everyone (null until that's known). */
  places: Map<number, Place> | null
  artists: Map<number, LibraryArtist>
  onLeaveOut: (artist: LibraryArtist, wide: boolean) => void
}) {
  const { list: examples, error, others } = useExamples(libraryId, rule, places)
  // (One who's been left out is about to be replaced.)
  const inside = (key: number) => !places || isIn(rule, places.get(key))
  const audio = useAudio()
  // The row it's on, and whether it's meant to be playing. (One left out is replaced in place.)
  const [on, setOn] = useState(0)
  const [playing, setPlaying] = useState(true)
  const [silent, setSilent] = useState(false)
  const failed = useRef(0)
  const started = useRef<string | null>(null)
  const list = examples ?? []
  const current: Example | undefined = list[on] ?? list[0]

  const after = (e: Example) => list[(list.indexOf(e) + 1) % list.length]
  const play = (e: Example) => {
    setOn(list.indexOf(e))
    setPlaying(true)
    begin(e)
  }
  const begin = (e: Example) => {
    const key = keyOf(e)
    started.current = key
    playClip(key, { item_key: e.item_key, url: streamUrl(libraryId, e.item_key), start_ms: e.start_ms, quiet_intro: false }, SECONDS).then(
      () => {
        failed.current = 0
        setSilent(false)
      },
      (problem: unknown) => {
        if (started.current !== key || interrupted(problem)) return
        // (A format this browser can't play: on to the next, unless none of them can be.)
        started.current = null
        failed.current++
        if (blockedByBrowser(problem) || failed.current >= list.length) {
          setPlaying(false)
          setSilent(!blockedByBrowser(problem))
        } else play(after(e))
      },
    )
  }
  const pause = () => {
    started.current = null
    setPlaying(false)
    stopAudio()
  }

  // Plays on by itself: the first as they come, the next as one ends, and another in the place
  // of one left out.
  useEffect(() => {
    if (!playing || !current) return
    const key = keyOf(current)
    if (started.current !== key) {
      if (inside(current.artist_key)) begin(current)
      return
    }
    if (audio.key === key || audio.status === 'error') return
    // (Ended: a breath, then the next. Something else playing: it's been taken over.)
    const timer = window.setTimeout(() => {
      if (audio.key !== null) pause()
      else play(after(current))
    }, 200)
    return () => window.clearTimeout(timer)
  })
  useEffect(
    () => () => {
      if (started.current) stopAudio()
      started.current = null
    },
    [],
  )

  if (error && !examples) return <Notice tone="error">{errorMessage(error)}</Notice>
  if (!examples) {
    return (
      <div className="flex justify-center py-16">
        <Spinner large />
      </div>
    )
  }
  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-2xl">This is what it sounds like</h2>
          <p className="mt-1 text-sm text-muted">Tracks your radios could play. They play on by themselves, 20 seconds each.</p>
        </div>
        <Button
          size="sm"
          onClick={() => {
            pause()
            setOn(0)
            setPlaying(true)
            others()
          }}
        >
          <Icon name="dice" className="size-4" />
          Others
        </Button>
      </div>
      {silent && <Notice tone="warn">This browser can’t play any of these files. Try others, or carry on without listening.</Notice>}
      {list.length === 0 && <Notice>There’s nothing to play in it yet. Go back and choose another genre.</Notice>}
      <ul className="-mx-2 flex flex-col">
        {list.map((e) => {
          const artist = artists.get(e.artist_key)
          const isOn = e === current
          const genre = artist?.genres[0]
          return (
            <li
              key={e.item_key}
              aria-current={isOn || undefined}
              className={`relative flex items-center gap-3 rounded-xl px-2 py-2 transition-opacity ${isOn ? 'bg-surface-2' : 'hover:bg-surface-2/60'} ${inside(e.artist_key) ? '' : 'opacity-40'}`}
            >
              <button
                type="button"
                aria-label={`${isOn && playing ? 'Pause' : 'Play'} ${e.title}`}
                onClick={() => (isOn && playing ? pause() : play(e))}
                className="relative size-12 shrink-0 overflow-hidden rounded-lg"
              >
                <Artwork libraryId={libraryId} path={e.thumb} title={e.album ?? e.title} size={96} className="size-12" />
                <span className="absolute inset-0 flex items-center justify-center bg-black/35 text-white">
                  <svg viewBox="0 0 24 24" className="size-5" fill="currentColor" aria-hidden>
                    <path d={isOn && playing ? 'M7 5h3.5v14H7zM13.5 5H17v14h-3.5z' : 'M8 5l11 7-11 7z'} />
                  </svg>
                </span>
              </button>
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{`${e.artist} · ${e.title}`}</p>
                <p className="flex items-center gap-1.5 truncate text-xs text-muted">
                  <i className="size-2 shrink-0 rounded-full" style={{ background: genreColour(genre) }} />
                  <span className="truncate">{e.style ?? (genre ? genreName(genre) : '')}</span>
                </p>
              </div>
              {artist && (
                <div className="flex shrink-0">
                  <LeaveOut artist={artist} onOut={(wide) => onLeaveOut(artist, wide)} />
                </div>
              )}
              {isOn && <Progress example={e} />}
            </li>
          )
        })}
      </ul>
    </>
  )
}

/** How far through its 20 seconds it is, along the row's foot. */
function Progress({ example }: { example: Example }) {
  const at = useAudioPosition(keyOf(example))
  const done = at === null ? 0 : Math.max(0, Math.min(1, (at + 1 - example.start_ms / 1000) / SECONDS))
  return (
    <span
      aria-hidden
      className="absolute bottom-0 left-2 h-0.5 rounded-full bg-accent transition-[width] duration-1000 ease-linear"
      style={{ width: `calc(${done * 100}% - ${done}rem)` }}
    />
  )
}
