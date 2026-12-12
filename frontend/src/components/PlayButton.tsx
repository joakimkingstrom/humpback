import { playSample, playTrack, sampleKey, stopAudio, unlockAudio, useAudio } from '../audio'
import type { GameMode } from '../api/game'
import { Loader } from './Mark'
import { Tooltip } from './Tooltip'

/** Play / stop a 40-second preview (one plays at a time, app-wide): of a song, or with
 * `kind`, the song for a rating card (an album's or artist's popular song). */
export function PlayButton({
  libraryId,
  ratingKey,
  title,
  size = 'size-8',
  kind,
  onPlay,
  onStop,
}: {
  libraryId: number
  ratingKey: number
  title: string
  size?: string
  kind?: GameMode
  /** Instead of playing this one preview (e.g. "keep playing" on the Rate cards). */
  onPlay?: () => void
  onStop?: () => void
}) {
  const audio = useAudio()
  const key = kind ? sampleKey(libraryId, kind, ratingKey) : `track:${libraryId}:${ratingKey}`
  const mine = audio.key === key
  const loading = mine && audio.status === 'loading'
  const playing = mine && audio.status === 'playing'
  return (
    <Tooltip content={playing ? 'Stop' : kind && kind !== 'track' ? 'Play one of the most popular tracks' : 'Play a preview'}>
      <button
        type="button"
        aria-label={playing ? `Stop ${title}` : `Play a preview of ${title}`}
        aria-pressed={playing}
        onPointerDown={(e) => e.stopPropagation()}
        onClick={(e) => {
          e.stopPropagation()
          if (playing || loading) {
            stopAudio()
            onStop?.()
            return
          }
          unlockAudio()
          if (onPlay) onPlay()
          else void (kind ? playSample(libraryId, kind, ratingKey) : playTrack(libraryId, ratingKey))
        }}
        className={`pop-outline flex ${size} shrink-0 items-center justify-center rounded-full ${
          playing ? 'bg-accent text-on-accent' : 'bg-surface-2 text-text hover:bg-border'
        }`}
      >
        {loading ? (
          <Loader className="size-4 scale-150" />
        ) : playing ? (
          <svg viewBox="0 0 12 12" className="size-3" aria-hidden>
            <rect x="2" y="2" width="8" height="8" rx="1" fill="currentColor" />
          </svg>
        ) : (
          // A note, not a play icon: a song's own play button is often beside it.
          <svg
            viewBox="0 0 24 24"
            className="size-3.5"
            fill="none"
            stroke="currentColor"
            strokeWidth={2.4}
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
          >
            <path d="M9 18V5l11-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM20 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0z" />
          </svg>
        )}
      </button>
    </Tooltip>
  )
}
