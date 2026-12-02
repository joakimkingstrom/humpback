import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { useNavigate } from 'react-router'
import { useAlbum, useArtist } from '../api/library'
import { fetchLyrics, type Lyrics, type QueueItem } from '../api/player'
import { countryFlag, countryName } from '../places'
import { seek, type PlayerState } from '../player/engine'
import { closeNowPlaying } from '../player/nowPlaying'

/** About (the artist, the album) and the lyrics following the song: in now playing's panel,
 * and in the panel beside the page. */

export function useLyrics(serverId: number, ratingKey: number) {
  return useQuery<Lyrics>({ queryKey: ['player', serverId, 'lyrics', ratingKey], queryFn: () => fetchLyrics(serverId, ratingKey), staleTime: 60 * 60_000 })
}

export function About({ serverId, item }: { serverId: number; item: QueueItem }) {
  const artist = useArtist(serverId, item.artist_rating_key ?? 0)
  const album = useAlbum(serverId, item.album_rating_key ?? 0)
  const navigate = useNavigate()
  const a = item.artist_rating_key ? artist.data : undefined
  const al = item.album_rating_key ? album.data : undefined
  return (
    <div className="space-y-6 text-sm leading-relaxed">
      {a && (
        <section>
          <h3 className="mb-2 flex items-center gap-2 font-display text-xl font-bold">
            {a.title}
            {a.country && countryFlag(a.country) && (
              <span role="img" aria-label={`From ${countryName(a.country)}`}>
                {countryFlag(a.country)}
              </span>
            )}
          </h3>
          {a.summary ? <p className="whitespace-pre-line text-muted">{a.summary}</p> : <p className="text-muted">Nothing written about this artist yet.</p>}
          {a.similar.length > 0 && (
            <div className="mt-4">
              <h4 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted">Similar artists</h4>
              <div className="flex flex-wrap gap-1.5">
                {a.similar.slice(0, 10).map((s) =>
                  s.rating_key ? (
                    <button
                      key={s.name}
                      type="button"
                      onClick={() => {
                        closeNowPlaying()
                        navigate(`/library/artists/${s.rating_key}`)
                      }}
                      className="rounded-full bg-surface-2 px-2.5 py-1 text-xs hover:bg-border"
                    >
                      {s.name}
                    </button>
                  ) : (
                    <span key={s.name} className="rounded-full border border-border px-2.5 py-1 text-xs text-muted">
                      {s.name}
                    </span>
                  ),
                )}
              </div>
            </div>
          )}
        </section>
      )}
      {al?.summary && (
        <section>
          <h3 className="mb-2 font-display text-lg font-bold">{al.title}</h3>
          <p className="whitespace-pre-line text-muted">{al.summary}</p>
        </section>
      )}
      {!a && !al && <p className="text-muted">Nothing to tell about this one.</p>}
    </div>
  )
}

/** The lyrics, following the song: the line being sung lit (and kept in view), its words lit
 * as they're sung when the file has them; a click on a line goes there. */
export function LyricsView({ serverId, item, player }: { serverId: number; item: QueueItem; player: PlayerState }) {
  const lyrics = useLyrics(serverId, item.rating_key)
  const box = useRef<HTMLOListElement>(null)
  const ms = player.position * 1000
  const lines = lyrics.data?.lines ?? []
  const timed = lyrics.data?.kind === 'word' || lyrics.data?.kind === 'synced'
  let now = -1
  if (timed) for (let i = 0; i < lines.length; i++) if ((lines[i].time_ms ?? 0) <= ms) now = i
  useEffect(() => {
    // The panel's list scrolls (not the page: scrollIntoView would shift the whole view).
    const el = box.current?.children[now] as HTMLElement | undefined
    const scroller = box.current?.parentElement
    if (now < 0 || !el || !scroller) return
    scroller.scrollTo?.({ top: el.offsetTop - scroller.clientHeight / 2 + el.offsetHeight / 2, behavior: 'smooth' })
  }, [now])
  if (lyrics.isPending) return <p className="text-muted">Looking for the lyrics…</p>
  if (!lines.length) return <p className="text-muted">No lyrics for this song in its files or in Plex.</p>
  return (
    <ol ref={box} className="space-y-3 py-[30vh] font-display text-xl font-bold leading-snug">
      {lines.map((line, i) => (
        <li key={i}>
          <button
            type="button"
            disabled={!timed}
            onClick={() => line.time_ms !== null && seek(line.time_ms / 1000)}
            className={`text-left transition-colors ${!timed ? 'cursor-default text-text' : i === now ? 'text-text' : i < now ? 'text-muted/70 hover:text-text' : 'text-muted hover:text-text'}`}
          >
            {line.words.length && i === now
              ? line.words.map((w, j) => (
                  <span key={j} className={w.time_ms <= ms ? 'text-accent' : ''}>
                    {w.text}{' '}
                  </span>
                ))
              : line.text || '♪'}
          </button>
        </li>
      ))}
    </ol>
  )
}
