import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import { moved } from '../reorder'
import { useNavigate, useParams, useSearchParams } from 'react-router'
import { useArtPresets, useArtPreview, type ArtPreset } from '../api/playlistArt'
import { usePlaylist, usePlaylistSongs } from '../api/playlists'
import { keepMix, mixKeys, mixPicture, useMix, useMixSearch } from '../api/mixes'
import { useQueryClient } from '@tanstack/react-query'
import { errorMessage } from '../api/client'
import { streamUrl } from '../api/player'
import { useSharing } from '../api/sharing'
import { Artwork } from '../components/library'
import { MixCase, MixNote, type MixSong } from '../components/mixtape/MixCase'
import { MixPlayer } from '../components/mixtape/MixPlayer'
import { Segmented } from '../components/Segmented'
import { Select } from '../components/Select'
import { ShareDialog } from '../components/ShareDialog'
import { Tooltip } from '../components/Tooltip'
import { Button, Notice, Spinner } from '../components/ui'
import { useLibraryServer } from '../components/useLibraryServer'
import { CD_S, DEFAULT_LOOK, DISCS, fill, fits, handOf, HANDS, INKS, loadHand, OWN_HAND, inkOf, minutes, PAPERS, paperOf, room, SHELLS, SIDE_S, sideSplit, TAPE_SOUNDS, type MixKind, type MixLook } from '../player/mixtape'
import { ColorPicker, FilePicker } from '../components/controls'
import { useFonts } from '../api/artwork'

/**
 * Make a mix tape or burn a CD (as in the Play mockup): from one of your playlists, as many of
 * its songs as fit (a cassette's 45 minutes a side, a CD-R's 74), written on by hand, with a
 * note beside it, in the colours you pick and a picture in one of the playlist image looks. Try
 * it as they'll see it; then make the link to give it to someone.
 */
export function MixTapeMakerPage() {
  const { active, blocker } = useLibraryServer()
  const { id, mix } = useParams()
  const [params] = useSearchParams()
  if (blocker) return blocker
  const serverId = active?.id ?? 0
  const kind = params.get('kind') === 'cd' ? 'cd' : 'tape'
  // Three ways in: a playlist's songs, from scratch (/new), or one kept to come back to.
  if (mix) return <Saved serverId={serverId} id={Number(mix)} />
  if (id === 'new') return <Maker serverId={serverId} playlistId={null} name={null} all={[]} kind={kind} />
  return <Loaded serverId={serverId} id={Number(id)} kind={kind} />
}

function Loaded({ serverId, id, kind }: { serverId: number; id: number; kind: MixKind }) {
  const playlist = usePlaylist(serverId, id)
  const songs = usePlaylistSongs(serverId, id, playlist.data?.last_built_at)
  if (playlist.isPending || songs.isPending) return <Spinner />
  if (!playlist.data || !songs.data) return <Notice tone="error">There's no such playlist.</Notice>
  return <Maker serverId={serverId} playlistId={id} name={playlist.data.name} all={songs.data.songs} kind={kind} />
}

/** A mix kept to come back to: as it was left (its picture as one's own). */
function Saved({ serverId, id }: { serverId: number; id: number }) {
  const mix = useMix(serverId, id)
  const [picture, setPicture] = useState<string | null | undefined>(undefined)
  useEffect(() => {
    if (!mix.data) return
    if (!mix.data.picture) return setPicture(null)
    void fetch(mixPicture(serverId, id))
      .then((r) => r.blob())
      .then((b) => new Promise<string>((ok) => {
        const reader = new FileReader()
        reader.onload = () => ok(String(reader.result))
        reader.readAsDataURL(b)
      }))
      .then(setPicture, () => setPicture(null))
  }, [mix.data, serverId, id])
  if (mix.isPending || picture === undefined) return mix.isError ? <Notice tone="error">There's no such mix.</Notice> : <Spinner />
  if (!mix.data) return <Notice tone="error">There's no such mix.</Notice>
  return (
    <Maker
      serverId={serverId}
      playlistId={mix.data.playlist_id}
      name={null}
      all={mix.data.songs}
      kind={mix.data.kind}
      saved={{ id, look: mix.data.look, songs: mix.data.songs, picture }}
    />
  )
}

type Song = { rating_key: number; title: string; artist: string | null; thumb: string | null; duration_ms: number | null }
const secs = (s: Song) => (s.duration_ms ?? 0) / 1000

function Maker({
  serverId,
  playlistId,
  name,
  all,
  kind: firstKind,
  saved,
}: {
  serverId: number
  /** The playlist it's made from (null: from scratch). */
  playlistId: number | null
  name: string | null
  all: Song[]
  kind: MixKind
  saved?: { id: number; look: MixLook; songs: Song[]; picture: string | null }
}) {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const sharing = useSharing()
  const presets = useArtPresets(serverId)
  const [kind, setKind] = useState<MixKind>(firstKind)
  const [look, setLook] = useState<MixLook>(() => saved?.look ?? { ...DEFAULT_LOOK, title: (name ?? '').slice(0, 28) })
  // The handwritings: the app's six, then the fonts offered in Settings as handwriting (their
  // files from this server), and the mix's own if it's no longer offered.
  const offered = useFonts()
  const builtIn = new Set(Object.values(HANDS).map(([family]) => family))
  const ownFonts = (offered.data ?? []).find((g) => g.name === 'Handwriting')?.fonts.filter((f) => !builtIn.has(f)) ?? []
  const ownKeys = ownFonts.map((f) => `${OWN_HAND}${f}`)
  if (look.hand.startsWith(OWN_HAND) && !ownKeys.includes(look.hand)) ownKeys.push(look.hand)
  const hands: [string, [string, string, number, number]][] = [...Object.entries(HANDS), ...ownKeys.map((k): [string, [string, string, number, number]] => [k, handOf(k)])]
  const ownList = ownKeys.join('|')
  useEffect(() => {
    for (const k of ownList ? ownList.split('|') : []) {
      const family = k.slice(OWN_HAND.length)
      loadHand(family, `/api/artwork/fonts/file?family=${encodeURIComponent(family)}`)
    }
  }, [ownList])
  const [picked, setPicked] = useState<Song[]>(() => saved?.songs ?? fill(all, firstKind, secs))
  // Kept to come back to: its id, and whether what's here is kept as it is.
  const [mixId, setMixId] = useState<number | null>(saved?.id ?? null)
  const [keeping, setKeeping] = useState(false)
  const [kept, setKept] = useState<string | null>(null)
  const [adding, setAdding] = useState<string>('')
  const [picture, setPicture] = useState<number | 'own' | null>(saved?.picture ? 'own' : null) // a preset's id, or one's own
  const [colours, setColours] = useState<string[] | null>(null) // (a preset's, changed)
  const [uploaded, setUploaded] = useState<string | null>(saved?.picture ?? null) // one's own, as a data: URL
  const own = async (file: File) => {
    try {
      setUploaded(await squared(file))
      setPicture('own')
    } catch {
      setNotice("That picture can't be read")
    }
  }
  const [seed, setSeed] = useState(() => Math.floor(Math.random() * 100_000))
  const [notice, setNotice] = useState<string | null>(null)
  const [trying, setTrying] = useState(false)
  const [sharingIt, setSharingIt] = useState(false)
  const put = (patch: Partial<MixLook>) => setLook((x) => ({ ...x, ...patch }))
  // Moving a track: dragged by its handle, it goes where the pointer is in the list.
  const list = useRef<HTMLOListElement>(null)
  const [dragging, setDragging] = useState<number | null>(null)
  const grab = (song: Song, e: ReactPointerEvent) => {
    if (e.button !== 0) return
    e.preventDefault()
    setDragging(song.rating_key)
    const move = (ev: PointerEvent) => {
      const rows = [...(list.current?.querySelectorAll<HTMLElement>('[data-row]') ?? [])]
      const at = rows.findIndex((r) => ev.clientY < r.getBoundingClientRect().top + r.getBoundingClientRect().height / 2)
      setPicked((now) => moved(now, song, at === -1 ? now.length - 1 : at > now.indexOf(song) ? at - 1 : at))
    }
    const up = () => {
      setDragging(null)
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }
  const tape = kind === 'tape'
  const seconds = picked.map(secs)
  const preset = presets.data?.find((p) => p.id === picture) ?? null
  const chosen = useArtPreview(serverId, preset ? previewOf(preset, seed, colours) : null)
  const pictureUrl = picture === 'own' ? uploaded : preset ? (chosen.data?.image ?? null) : null
  // Songs found anywhere in the library, to put on.
  const [query, setQuery] = useState('')
  const found = useMixSearch(serverId, query)
  const putFound = (s: { rating_key: number; title: string; artist: string | null; thumb: string | null; duration_ms?: number | null }) => {
    if (picked.some((p) => p.rating_key === s.rating_key)) return setNotice(`${s.title} is on it already`)
    const song = { rating_key: s.rating_key, title: s.title, artist: s.artist, thumb: s.thumb, duration_ms: s.duration_ms ?? null }
    if (!fits(kind, [...seconds, secs(song)])) {
      setNotice(`That won’t fit: ${minutes(left)} left${tape ? ' on side B' : ''}`)
      return
    }
    setPicked([...picked, song])
    setNotice(null)
  }
  const keep = async () => {
    setKeeping(true)
    try {
      const out = await keepMix(serverId, { kind, look, songs: picked.map((s) => s.rating_key), playlist_id: playlistId, picture: pictureUrl ?? '' }, mixId)
      setMixId(out.id)
      setKept('Saved: it’s in Mixes → Share')
      void qc.invalidateQueries({ queryKey: mixKeys.all(serverId) })
      if (mixId === null) navigate(`/play/mixtape/saved/${out.id}`, { replace: true })
    } catch (e) {
      setNotice(errorMessage(e))
    } finally {
      setKeeping(false)
    }
  }
  const rest = all.filter((s) => !picked.some((p) => p.rating_key === s.rating_key))
  const split = tape ? sideSplit(seconds) : seconds.length
  const sideA = seconds.slice(0, split).reduce((a, x) => a + x, 0)
  const sideB = seconds.slice(split).reduce((a, x) => a + x, 0)
  const total = sideA + sideB
  const left = room(kind, seconds)
  const songsOn: MixSong[] = picked.map((s) => ({ title: s.title, artist: s.artist }))

  const switchKind = (k: MixKind) => {
    setKind(k)
    // (A CD holds less than a tape: what doesn't fit comes off the end.)
    let list = picked
    while (list.length && !fits(k, list.map(secs))) list = list.slice(0, -1)
    if (list.length < picked.length) setNotice(`Took ${picked.length - list.length} off the end to fit ${k === 'cd' ? '74' : '90'} minutes`)
    setPicked(list)
  }
  const putOn = () => {
    const song = rest.find((s) => String(s.rating_key) === adding) ?? rest[0]
    if (!song) return
    if (!fits(kind, [...seconds, secs(song)])) {
      setNotice(`That won’t fit: ${minutes(left)} left${tape ? ' on side B' : ''}`)
      return
    }
    setPicked([...picked, song])
    setAdding('')
    setNotice(null)
  }
  useEffect(() => {
    if (!notice) return
    const t = window.setTimeout(() => setNotice(null), 5000)
    return () => window.clearTimeout(t)
  }, [notice])

  const ready = look.title.trim() !== '' && picked.length > 0 && (picture === null || pictureUrl !== null)
  // Making it first (the link, and trying it as they'll see it), then keeping it or not.
  const actions = (
    <div className="grid justify-items-center gap-2">
      <div className="flex flex-wrap justify-center gap-2">
        <Button variant="primary" onClick={() => setSharingIt(true)} disabled={!ready || !sharing.data?.enabled}>
          Create link
        </Button>
        <Button onClick={() => setTrying(true)} disabled={!ready}>
          Preview
        </Button>
      </div>
      <div className="flex flex-wrap justify-center gap-2">
        <Button busy={keeping} onClick={() => void keep()} disabled={!look.title.trim()}>
          Save
        </Button>
        <Button variant="ghost" onClick={() => navigate(-1)}>
          Cancel
        </Button>
      </div>
    </div>
  )
  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Tooltip content="Back">
          <Button variant="ghost" size="sm" onClick={() => navigate(-1)} aria-label="Back">
            ←
          </Button>
        </Tooltip>
        <h1 className="font-display text-3xl font-bold tracking-tight">{tape ? 'Record a mix tape' : 'Burn a CD'}</h1>
      </div>
      <div className="grid gap-8 xl:grid-cols-[minmax(0,40rem)_22rem]">
        <form className="space-y-7" onSubmit={(e) => e.preventDefault()}>
          <Field title="A mix tape or a CD" about={`${name ? `From ${name}. ` : ''}A cassette holds 90 minutes (45 a side), a CD-R 74.`}>
            <Segmented
              label="A mix tape or a CD"
              value={kind}
              options={[
                ['tape', 'A mix tape'],
                ['cd', 'A CD'],
              ]}
              onChange={switchKind}
            />
          </Field>
          <Field title="Written on it" about={`In handwriting, on the card${tape ? ' and the cassette' : ' and the disc'}.`}>
            <input type="text" value={look.title} maxLength={28} onChange={(e) => put({ title: e.target.value })} aria-label="Title" placeholder="To William" className="w-full max-w-md rounded-lg border border-border bg-surface-2 px-3 py-2 text-sm" />
            <textarea
              value={look.note}
              maxLength={100}
              rows={2}
              onChange={(e) => put({ note: e.target.value.replace(/\n/g, ' ') })}
              aria-label="Underneath"
              placeholder="Listen to Tommy with a candle burning, and you will see your entire future."
              className="w-full max-w-md resize-none rounded-lg border border-border bg-surface-2 px-3 py-2 text-sm"
            />
          </Field>
          <Field title="A note beside it" about={`On a piece of paper next to the ${tape ? 'tape' : 'CD'} when it's opened from the link (not on the case), in the pen's colour. Leave it empty for none.`}>
            <textarea value={look.message} maxLength={240} rows={4} onChange={(e) => put({ message: e.target.value })} aria-label="The note" className="w-full resize-y rounded-lg border border-border bg-surface-2 px-3 py-2 text-sm" />
            <div role="radiogroup" aria-label="Its handwriting" className="grid grid-cols-3 gap-2">
              {hands.map(([k, [family, label, size, weight]]) => (
                <Tooltip key={k} content={label} className="block">
                  <button
                    type="button"
                    role="radio"
                    aria-checked={look.hand === k}
                    aria-label={label}
                    onClick={() => put({ hand: k })}
                    className={`w-full truncate rounded-lg px-1.5 py-2 text-center leading-tight ring-1 ring-border ${look.hand === k ? 'ring-2 ring-accent' : ''}`}
                    style={{ fontFamily: `'${family}', cursive`, fontSize: Math.round(size * 0.78), fontWeight: weight, color: inkOf(look.ink), background: paperOf(look.paper) }}
                  >
                    {look.message.trim().split('\n').at(-1)?.slice(0, 18) || 'Love, Anita'}
                  </button>
                </Tooltip>
              ))}
            </div>
          </Field>
          {tape && (
            <Field
              title="Tape quality"
              about="A filter that makes the music sound as if it's played from a real cassette: warmer, a softer top, the pitch drifting a little, a hiss under it. The more worn the tape, the more of it. Whoever listens can switch it off."
            >
              <Segmented label="Tape quality" value={look.sound} options={(Object.entries(TAPE_SOUNDS) as [MixLook['sound'], [string, string]][]).map(([k, [n]]) => [k, n])} onChange={(sound) => put({ sound })} className="flex-wrap" />
              <p className="text-xs text-muted">{TAPE_SOUNDS[look.sound][1]}.</p>
            </Field>
          )}
          <Field title="The look" about="A pen, the paper, and the picture in one of the playlist image looks.">
            <div className="grid grid-cols-[6rem_1fr] items-center gap-x-3 gap-y-2.5 text-sm text-muted">
              {tape ? (
                <>
                  <span>Cassette</span>
                  <Swatches label="The cassette’s colour" value={look.shell} set={Object.fromEntries(Object.entries(SHELLS).map(([k, [c, , n]]) => [k, [c, n]])) as Record<MixLook['shell'], [string, string]>} onChange={(shell) => put({ shell })} />
                </>
              ) : (
                <>
                  <span>Disc</span>
                  <Swatches label="The disc’s colour" value={look.disc} set={DISCS} onChange={(disc) => put({ disc })} />
                </>
              )}
              <span>Paper</span>
              <div className="flex flex-wrap items-center gap-2">
                <Swatches label="The paper" value={look.paper} set={PAPERS} onChange={(paper) => put({ paper })} />
                <ColorPicker label="Your own paper" value={paperOf(look.paper)} onChange={(paper) => put({ paper })} />
              </div>
              <span>Pen</span>
              <div className="flex flex-wrap items-center gap-2">
                <Swatches label="The pen" value={look.ink} set={INKS} onChange={(ink) => put({ ink })} />
                <ColorPicker label="Your own pen" value={inkOf(look.ink)} onChange={(ink) => put({ ink })} />
              </div>
              <span className="self-start pt-3">Picture</span>
              <div className="flex flex-wrap items-center gap-2">
                <div role="radiogroup" aria-label="The picture" className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    role="radio"
                    aria-checked={picture === null}
                    onClick={() => setPicture(null)}
                    className={`grid size-14 place-items-center rounded-lg text-xs ring-1 ring-border ${picture === null ? 'ring-2 ring-accent' : ''}`}
                    style={{ background: paperOf(look.paper), color: inkOf(look.ink) }}
                  >
                    None
                  </button>
                  {presets.data?.map((p) => (
                    <PresetPick
                      key={p.id}
                      serverId={serverId}
                      preset={p}
                      seed={seed}
                      colours={picture === p.id ? colours : null}
                      on={picture === p.id}
                      onPick={() => {
                        setPicture(p.id)
                        setColours(null)
                      }}
                    />
                  ))}
                  {uploaded && (
                    <Tooltip content="Your own picture">
                      <button
                        type="button"
                        role="radio"
                        aria-checked={picture === 'own'}
                        aria-label="Your own picture"
                        onClick={() => setPicture('own')}
                        className={`size-14 overflow-hidden rounded-lg ring-1 ring-border ${picture === 'own' ? 'ring-2 ring-accent' : ''}`}
                      >
                        <img src={uploaded} alt="" className="size-full object-cover" />
                      </button>
                    </Tooltip>
                  )}
                </div>
                {(presets.data?.length ?? 0) > 0 && (
                  <Tooltip content="Other pictures, in the same looks">
                    <Button variant="ghost" size="sm" aria-label="Other pictures" onClick={() => setSeed(Math.floor(Math.random() * 100_000))}>
                      <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                        <path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5" />
                      </svg>
                    </Button>
                  </Tooltip>
                )}
              </div>
            </div>
            {preset && (
              <div className="flex flex-wrap items-center gap-2 text-sm text-muted">
                <span className="w-[6rem]">Its colours</span>
                {(colours ?? preset.style.colors ?? []).slice(0, 3).map((c, i) => (
                  <ColorPicker
                    key={i}
                    label={`The picture's colour ${i + 1}`}
                    value={c}
                    onChange={(hex) => setColours((colours ?? preset.style.colors ?? []).map((x, j) => (j === i ? hex : x)))}
                  />
                ))}
              </div>
            )}
            <FilePicker accept="image/*" label="Your own picture" hint="A photo or an image: it's made square" onFile={(file) => void own(file)} />
            {picture !== null && (
              <div className="flex flex-wrap items-center gap-3 text-sm text-muted">
                <span className="w-[6rem]">The picture</span>
                <Segmented
                  label="Where the picture goes"
                  value={look.cover}
                  options={[
                    ['half', 'Above the writing'],
                    ['full', 'Over the whole front'],
                  ]}
                  onChange={(cover) => put({ cover })}
                />
              </div>
            )}
          </Field>
          <Field
            title="The tracks"
            about={`${name ? (rest.length ? `${name} has ${all.length} tracks: as many as fit are on it. Take some off to put others on.` : `All of ${name}.`) : 'Find tracks to put on it.'}${tape ? ' Side A is filled first (45 minutes), then side B.' : ''}`}
          >
            {/* Any track in the library, found by its title or its artist. */}
            <div className="relative max-w-md">
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Find a track or an artist"
                aria-label="Find a track to put on"
                className="w-full rounded-lg border border-border bg-surface-2 px-3 py-2 text-sm"
              />
              {query.trim().length >= 2 && (
                <ul role="listbox" aria-label="Found" className="mt-1 max-h-64 overflow-y-auto rounded-lg border border-border bg-surface p-1">
                  {found.isPending && <li className="px-2 py-1.5 text-xs text-muted">Looking…</li>}
                  {found.data?.length === 0 && <li className="px-2 py-1.5 text-xs text-muted">Nothing found.</li>}
                  {found.data?.map((s) => (
                    <li key={s.rating_key} role="option" aria-selected={false}>
                      {/* (The whole row puts it on: a click anywhere on it.) */}
                      <button
                        type="button"
                        aria-label={`Put ${s.title} on`}
                        onClick={() => putFound(s)}
                        className="group/found flex w-full items-center gap-2.5 rounded-md px-1.5 py-1 text-left text-sm hover:bg-surface-2"
                      >
                        <Artwork serverId={serverId} path={s.thumb} title={s.title} size={64} className="size-8 shrink-0 text-xs" />
                        <span className="min-w-0 flex-1 truncate">
                          {s.artist && <span className="text-muted">{s.artist} · </span>}
                          {s.title}
                        </span>
                        <span className="text-xs text-muted tabular-nums">{minutes((s.duration_ms ?? 0) / 1000)}</span>
                        <svg viewBox="0 0 24 24" className="size-4 shrink-0 text-muted group-hover/found:text-text" fill="none" stroke="currentColor" strokeWidth={2.2} strokeLinecap="round" aria-hidden>
                          <path d="M12 5v14M5 12h14" />
                        </svg>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <ol ref={list} className="grid gap-px">
              {picked.map((s, i) => (
                <li key={s.rating_key} data-row>
                  {tape && i === split && <div className="px-1.5 pb-1 pt-2.5 text-[11px] font-bold uppercase tracking-wider text-muted">Side B</div>}
                  <div className={`flex items-center gap-2.5 rounded-lg px-1.5 py-1 text-sm hover:bg-surface-2 ${dragging === s.rating_key ? 'bg-surface-2 ring-1 ring-accent' : ''}`}>
                    <Tooltip content="Drag to move it (or the arrow keys)">
                      <button
                        type="button"
                        aria-label={`Move ${s.title}`}
                        onPointerDown={(e) => grab(s, e)}
                        onKeyDown={(e) => {
                          if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
                            e.preventDefault()
                            setPicked(moved(picked, s, i + (e.key === 'ArrowUp' ? -1 : 1)))
                          }
                        }}
                        className="flex size-6 cursor-grab touch-none items-center justify-center rounded text-muted hover:text-text active:cursor-grabbing"
                      >
                        <svg viewBox="0 0 24 24" className="size-3.5" fill="currentColor" aria-hidden>
                          {[6, 12, 18].flatMap((y) => [9, 15].map((x) => <circle key={`${x}-${y}`} cx={x} cy={y} r="1.6" />))}
                        </svg>
                      </button>
                    </Tooltip>
                    <span className="w-5 text-right text-muted tabular-nums">{i + 1}</span>
                    <Artwork serverId={serverId} path={s.thumb} title={s.title} size={64} className="size-8 shrink-0 text-xs" />
                    <span className="min-w-0 flex-1 truncate">
                      {s.artist && <span className="text-muted">{s.artist} · </span>}
                      {s.title}
                    </span>
                    <span className="text-muted tabular-nums">{minutes(secs(s))}</span>
                    <Tooltip content="Take it off">
                      <button type="button" aria-label={`Take ${s.title} off`} onClick={() => setPicked(picked.filter((x) => x !== s))} className="rounded-md p-1 text-muted hover:bg-surface hover:text-text">
                        <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2.2} strokeLinecap="round" aria-hidden>
                          <path d="M6 6l12 12M18 6 6 18" />
                        </svg>
                      </button>
                    </Tooltip>
                  </div>
                </li>
              ))}
            </ol>
            <div className="flex flex-wrap justify-between gap-2 px-1.5 text-xs text-muted">
              <span>
                {picked.length} tracks · {minutes(left)} left{tape ? ' on side B' : ''}
              </span>
              <span>
                {tape ? (
                  <>
                    Side A {minutes(sideA)} · <span className={sideB > SIDE_S ? 'text-warn' : ''}>Side B {minutes(sideB)}</span> of 45:00 each
                  </>
                ) : (
                  <span className={total > CD_S ? 'text-warn' : ''}>{minutes(total)} of 74:00</span>
                )}
              </span>
            </div>
            {rest.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <div className="min-w-0 flex-1">
                  <Select
                    label="A track to put on"
                    value={adding || String(rest[0].rating_key)}
                    options={rest.map((s) => ({ value: String(s.rating_key), label: `${s.artist ? `${s.artist} · ` : ''}${s.title} (${minutes(secs(s))})` }))}
                    onChange={setAdding}
                  />
                </div>
                <Button onClick={putOn}>Put it on</Button>
              </div>
            )}
            {notice && <p className="text-sm text-warn">{notice}</p>}
          </Field>
          {kept && (
            <p role="status" className="text-sm text-accent">
              {kept}
            </p>
          )}
          {!sharing.data?.enabled && <Notice tone="info">Public links are off, so you can try it but not give it: an admin can turn them on (Settings → Common).</Notice>}
          {/* (Narrow windows: no preview beside it, so the buttons are here.) */}
          <div className="border-t border-border pt-4 xl:hidden">{actions}</div>
        </form>
        <aside className="hidden xl:block">
          {/* (Below the header as it scrolls along: none of it cut off.) */}
          <div className="mt-preview sticky top-16 pt-12">
            <MixCase kind={kind} look={look} songs={songsOn} seconds={seconds} picture={pictureUrl} where="maker" />
            <MixNote look={look} mini />
            {actions}
          </div>
        </aside>
      </div>
      {trying && (
        <Trying onClose={() => setTrying(false)}>
          <MixPlayer
            kind={kind}
            look={look}
            songs={songsOn}
            seconds={seconds}
            picture={pictureUrl}
            by="You"
            lasts="until it’s revoked"
            stream={(n) => streamUrl(serverId, picked[n].rating_key)}
            top={
              <>
                <span>As they’ll see it (nothing’s sent yet)</span>
                <Button size="sm" onClick={() => setTrying(false)}>
                  Back to making it
                </Button>
              </>
            }
          />
        </Trying>
      )}
      {sharingIt && (
        <ShareDialog
          serverId={serverId}
          kind={kind}
          ratingKey={playlistId ?? 0}
          title={look.title}
          mix={{ songs: picked.map((s) => s.rating_key), look, picture: pictureUrl }}
          onClose={() => setSharingIt(false)}
        />
      )}
    </div>
  )
}

const previewOf = (preset: ArtPreset, seed: number, colours: string[] | null = null) => ({
  style: colours ? { ...preset.style, colors: colours } : preset.style,
  title: 'Mix',
  seed,
  size: 600,
  name_on_image: false,
})

/** A picture of one's own, made square (600 px, the middle of it) as a data: URL. */
function squared(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const img = new Image()
    const url = URL.createObjectURL(file)
    img.onload = () => {
      const side = Math.min(img.naturalWidth, img.naturalHeight)
      const c = document.createElement('canvas')
      c.width = c.height = 600
      const g = c.getContext('2d')
      if (!g || !side) return reject(new Error('unreadable'))
      g.drawImage(img, (img.naturalWidth - side) / 2, (img.naturalHeight - side) / 2, side, side, 0, 0, 600, 600)
      URL.revokeObjectURL(url)
      resolve(c.toDataURL('image/jpeg', 0.88))
    }
    img.onerror = () => {
      URL.revokeObjectURL(url)
      reject(new Error('unreadable'))
    }
    img.src = url
  })
}

/** A playlist image look, as a picture for the mix (in its own colours, once changed). */
function PresetPick({ serverId, preset, seed, colours, on, onPick }: { serverId: number; preset: ArtPreset; seed: number; colours: string[] | null; on: boolean; onPick: () => void }) {
  const image = useArtPreview(serverId, previewOf(preset, seed, colours))
  return (
    <Tooltip content={preset.name}>
      <button type="button" role="radio" aria-checked={on} aria-label={preset.name} onClick={onPick} className={`size-14 overflow-hidden rounded-lg bg-surface-2 ring-1 ring-border ${on ? 'ring-2 ring-accent' : ''}`}>
        {image.data && <img src={image.data.image} alt="" className="size-full object-cover" />}
      </button>
    </Tooltip>
  )
}

function Swatches<K extends string>({ label, value, set, onChange }: { label: string; value: K; set: Record<K, [string, string]>; onChange: (v: K) => void }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-2">
      {(Object.entries(set) as [K, [string, string]][]).map(([k, [colour, name]]) => (
        <Tooltip key={k} content={name}>
          <button
            type="button"
            role="radio"
            aria-checked={value === k}
            aria-label={name}
            onClick={() => onChange(k)}
            className={`size-[30px] rounded-full shadow-[inset_0_0_0_1px_rgba(0,0,0,.25)] outline-2 outline-offset-2 ${value === k ? 'outline outline-accent' : ''}`}
            style={{ background: colour }}
          />
        </Tooltip>
      ))}
    </div>
  )
}

/** The page as they'll see it, over the app (Escape comes back). */
function Trying({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const key = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [onClose])
  return <div role="dialog" aria-modal="true" aria-label="The mix, as they'll see it">{children}</div>
}

function Field({ title, about, children }: { title: string; about?: string; children: ReactNode }) {
  return (
    <fieldset className="space-y-2.5">
      <legend className="mb-1 font-semibold">{title}</legend>
      {about && <p className="-mt-1 text-xs text-muted">{about}</p>}
      {children}
    </fieldset>
  )
}
