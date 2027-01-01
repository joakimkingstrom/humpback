import { PageName } from '../pageName'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, type ReactNode } from 'react'
import { useNavigate, useParams } from 'react-router'
import { errorMessage } from '../api/client'
import { useActiveLibrary, useLibraryAlbums, useTags } from '../api/library'
import { useArtPresets, useArtPreview, type ArtPreset } from '../api/playlistArt'
import { useHasFolders, usePlaylists, usePlaylistSearch } from '../api/playlists'
import { useAnalysed, useInstruments } from '../api/sonic'
import {
  createStation,
  deleteStation,
  radioKeys,
  updateStation,
  useRadioStations,
  type RadioStationIn,
  type StationSpec,
} from '../api/radio'
import { ColorPicker } from '../components/controls'
import { Dial } from '../components/DjDials'
import { FolderPick } from '../components/FolderPick'
import { HowMuch, InstrumentPick, instrumentOf, muchText, useHasInstruments } from '../components/InstrumentPick'
import { Segmented } from '../components/Segmented'
import { SearchPick, type Found } from '../components/SearchPick'
import { Select } from '../components/Select'
import { Tooltip } from '../components/Tooltip'
import { Button, Help, Notice, Spinner } from '../components/ui'
import { fieldClass } from '../components/looks'
import { useLibrary } from '../components/useLibrary'
import { dialGrid, NO_DIALS, turnedOwnDials, useDials, useOwnDials } from '../dials'
import { startStation } from '../player/playingOn'
import { DJ_ABOUT, DJ_NAMES, NO_ANALYSIS_ABOUT, rulesText, SOURCE_ABOUT, SOURCE_NAMES, sourceText, stationDjs } from '../player/stations'

/**
 * A station of yours, made or edited (as in the Play mockup's radio station editor): its name
 * and picture, where it plays from, its DJ, what it leaves out, its dials, and whether it's "a
 * real radio" (what shows of the queue, skipping, going back). Try it plays it as it is.
 */

type Source = StationSpec['source']
type LeftOut = StationSpec['left_out'][number]

const BLANK: RadioStationIn = {
  name: 'New radio',
  picture: 0,
  picture_preset: null,
  source: { kind: 'library' },
  dj: 'bridge',
  left_out: [],
  dials: NO_DIALS,
  instrument: null,
  without: [],
  rules: { queue: 'shown', skip: true, back: true },
}

export function StationEditorPage() {
  const { active, blocker } = useLibrary()
  const { id } = useParams()
  const libraryId = active?.id ?? 0
  const stations = useRadioStations(blocker ? null : libraryId)
  if (blocker) return blocker
  const isNew = id === 'new'
  if (!isNew && stations.isPending) return <Spinner />
  const found = isNew ? null : stations.data?.find((s) => s.id === Number(id))
  if (!isNew && !found) return <Notice tone="error">This radio doesn’t exist.</Notice>
  return <Editor key={found?.id ?? 'new'} libraryId={libraryId} id={found?.id ?? null} start={found ?? BLANK} />
}

function Editor({ libraryId, id, start }: { libraryId: number; id: number | null; start: RadioStationIn }) {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [d, setD] = useState<RadioStationIn>(() => ({
    name: start.name,
    // (A new one gets a picture at random.)
    picture: id === null ? Math.floor(Math.random() * 100_000) : start.picture,
    picture_preset: start.picture_preset ?? null,
    picture_colours: start.picture_colours ?? null,
    source: start.source,
    dj: start.dj,
    left_out: start.left_out,
    dials: start.dials,
    own_dials: start.own_dials ?? {},
    instrument: instrumentOf(start.instrument),
    without: (start.without ?? []).map((w) => ({ name: w.name, much: w.much ?? 1 })),
    rules: start.rules,
  }))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [deleting, setDeleting] = useState(false)
  const put = (patch: Partial<RadioStationIn>) => setD((x) => ({ ...x, ...patch }))
  const friends = useActiveLibrary().active?.shared === 'all'
  const { dials } = useDials(libraryId, d.dials)
  const ownDials = useOwnDials(libraryId)
  const own = d.own_dials ?? {}
  const instruments = useHasInstruments(libraryId, instrumentOf(d.instrument))
  // Without the sound analysis: the DJ and the sound dials greyed out, as they're kept.
  const analysed = useAnalysed(libraryId)
  const needsPick = ['playlist', 'artist', 'album', 'song'].includes(d.source.kind) && d.source.ref == null

  const save = async () => {
    setBusy(true)
    setError(null)
    try {
      if (id === null) await createStation(libraryId, d)
      else await updateStation(libraryId, id, d)
      await qc.invalidateQueries({ queryKey: radioKeys.stations(libraryId) })
      navigate('/play/radios')
    } catch (e) {
      setError(errorMessage(e))
      setBusy(false)
    }
  }
  const remove = async () => {
    if (id === null) return
    setBusy(true)
    try {
      await deleteStation(libraryId, id)
      await qc.invalidateQueries({ queryKey: radioKeys.stations(libraryId) })
      navigate('/play/radios')
    } catch (e) {
      setError(errorMessage(e))
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Button variant="ghost" size="sm" onClick={() => navigate('/play/radios')} aria-label="Back to Radios">
          ←
        </Button>
        <h1 className="font-display text-3xl font-bold tracking-tight">{id === null ? 'New radio' : 'Edit radio'}</h1>
        <PageName name={id === null ? 'New radio' : 'Edit radio'} />
      </div>
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <form className="space-y-7" onSubmit={(e) => e.preventDefault()}>
          <Field title="Name">
            <input
              type="text"
              value={d.name}
              maxLength={60}
              onChange={(e) => put({ name: e.target.value })}
              aria-label="Name"
              className={`w-full max-w-md ${fieldClass}`}
            />
          </Field>
          <Field title="Picture" about="The radio’s name, in one of the playlist image styles.">
            <PicturePick
              libraryId={libraryId}
              name={d.name}
              seed={d.picture}
              preset={d.picture_preset}
              colours={d.picture_colours ?? null}
              onChange={(patch) => put(patch)}
            />
          </Field>
          <Field title="Plays from" about="The starting point. The DJ continues from there.">
            <Segmented
              label="Plays from"
              value={d.source.kind}
              options={Object.entries(SOURCE_NAMES) as [Source['kind'], string][]}
              tips={SOURCE_ABOUT}
              onChange={(kind) => put({ source: { kind } })}
              className="flex-wrap"
            />
            <SourcePick libraryId={libraryId} source={d.source} onChange={(source) => put({ source })} />
          </Field>
          <Field title="DJ">
            <Select
              label="DJ"
              value={d.dj}
              options={stationDjs(friends, d.dj).map((k) => ({ value: k, label: DJ_NAMES[k] }))}
              disabled={!analysed}
              onChange={(dj) => put({ dj })}
            />
            <p className="text-xs text-muted">{analysed ? DJ_ABOUT[d.dj] : NO_ANALYSIS_ABOUT}</p>
          </Field>
          {instruments && (
            <Field
              title="Instrument (beta)"
              about="Only tracks where Humpback’s analysis detects the instrument. Tracks with more of it play more often. Beta: it finds where an instrument stands out most, for example a saxophone solo in a track that otherwise has no saxophone."
            >
              <fieldset disabled={!analysed} className="flex flex-wrap items-center gap-x-3 gap-y-2 disabled:opacity-50">
                <InstrumentPick libraryId={libraryId} value={instrumentOf(d.instrument)} onChange={(instrument) => put({ instrument })} />
              </fieldset>
            </Field>
          )}
          <Field title="Leave out" about="These are never played.">
            <LeaveOut libraryId={libraryId} value={d.left_out} onChange={(left_out) => put({ left_out })} />
            <fieldset disabled={!analysed} className="disabled:opacity-50">
              <Without libraryId={libraryId} value={d.without ?? []} onChange={(without) => put({ without })} />
            </fieldset>
          </Field>
          <Field
            title="Dials"
            about="The dials for the type of music, such as Energy and Heaviness, decide what the radio plays. Popularity, Crowd size, and Your rating make some tracks more likely. You can also adjust them while it plays."
          >
            <div className={dialGrid(dials.length + ownDials.length)}>
              {dials.map((x) => (
                <Dial
                  key={x.name}
                  label={x.label}
                  positions={x.positions}
                  value={d.dials[x.name] ?? 0}
                  disabled={(d.dj === 'arc' && analysed && x.name === 'energy') || (!analysed && x.name === 'heavy')}
                  onChange={(v) => put({ dials: { ...d.dials, [x.name]: v } })}
                />
              ))}
              {ownDials.map((x) => (
                <Dial
                  key={x.slug}
                  label={x.label}
                  positions={x.positions}
                  value={own[x.slug] ?? 0}
                  disabled={!analysed}
                  onChange={(v) => put({ own_dials: turnedOwnDials({ ...own, [x.slug]: v }) })}
                />
              ))}
            </div>
            {d.dj === 'arc' && analysed && <p className="text-xs text-muted">With the energy arc, the arc controls the Energy dial.</p>}
          </Field>
          <Field title="Like a real radio" about="Leave these on for a radio you can steer. Turn them off for one that just plays.">
            <Segmented
              label="How much of the queue is shown"
              value={d.rules.queue}
              options={[
                ['shown', 'Whole queue'],
                ['next', 'Next track only'],
                ['hidden', 'Nothing'],
              ]}
              onChange={(queue) => put({ rules: { ...d.rules, queue } })}
              className="flex-wrap"
            />
            <Check
              label="Skipping"
              about="Next, and skipping ahead in the queue."
              checked={d.rules.skip}
              onChange={(skip) => put({ rules: { ...d.rules, skip } })}
            />
            <Check
              label="Going back"
              about="Previous, and the tracks already played."
              checked={d.rules.back}
              onChange={(back) => put({ rules: { ...d.rules, back } })}
            />
          </Field>
          {error && <Notice tone="error">{error}</Notice>}
          <div className="flex flex-wrap items-center gap-2 border-t border-border pt-4">
            {id !== null &&
              (deleting ? (
                <>
                  <Button variant="danger" onClick={() => void remove()} busy={busy}>
                    Remove for good
                  </Button>
                  <Button variant="ghost" onClick={() => setDeleting(false)}>
                    Keep it
                  </Button>
                </>
              ) : (
                <Button variant="danger" onClick={() => setDeleting(true)}>
                  Remove
                </Button>
              ))}
            <span className="flex-1" />
            <Button variant="ghost" onClick={() => navigate('/play/radios')}>
              Cancel
            </Button>
            <Button variant="primary" onClick={() => void save()} busy={busy} disabled={!d.name.trim() || needsPick}>
              Save
            </Button>
          </div>
        </form>
        <aside className="space-y-3 self-start lg:sticky lg:top-20">
          <StationArt
            libraryId={libraryId}
            name={d.name || 'A radio'}
            seed={d.picture}
            preset={d.picture_preset}
            colours={d.picture_colours ?? null}
          />
          <ul className="space-y-1.5 text-sm">
            <li>{sourceText(d)}</li>
            <li className="text-muted">{DJ_NAMES[d.dj]}</li>
            {d.instrument && (
              <li className="text-muted">
                Only tracks with {d.instrument.name} ({muchText(d.instrument.much ?? 1).toLowerCase()} or more)
              </li>
            )}
            {d.left_out.length > 0 && <li className="text-muted">Leaves out {d.left_out.map((x) => x.name).join(', ')}</li>}
            {(d.without ?? []).length > 0 && (
              <li className="text-muted">Leaves out tracks with {(d.without ?? []).map((w) => w.name).join(', ')}</li>
            )}
            {rulesText(d.rules) && <li className="text-muted">{rulesText(d.rules)}</li>}
          </ul>
          <Button
            className="w-full"
            disabled={needsPick}
            onClick={() => void startStation(libraryId, { id, name: d.name || 'A radio', spec: d, rules: d.rules })}
          >
            ▶ Try it
          </Button>
        </aside>
      </div>
    </div>
  )
}

/** The look it's drawn in: the chosen preset, or the server's default. */
function useLook(libraryId: number, preset: number | null): ArtPreset | null {
  const presets = useArtPresets(libraryId).data ?? []
  return presets.find((p) => p.id === preset) ?? presets.find((p) => p.is_default) ?? presets[0] ?? null
}

const art = (look: ArtPreset, name: string, seed: number, size: number, colours: string[] | null = null) => ({
  style: colours ? { ...look.style, colors: colours } : look.style,
  title: name || 'A radio',
  seed,
  size,
  name_on_image: true,
})

/** The name once typing pauses (each change of it draws the pictures again). */
function useSettled(name: string): string {
  const [settled, setSettled] = useState(name)
  useEffect(() => {
    const t = window.setTimeout(() => setSettled(name), 400)
    return () => window.clearTimeout(t)
  }, [name])
  return settled
}

/** The picture as it'll be: its name in its look. */
function StationArt({
  libraryId,
  name: typed,
  seed,
  preset,
  colours,
}: {
  libraryId: number
  name: string
  seed: number
  preset: number | null
  colours: string[] | null
}) {
  const name = useSettled(typed)
  const look = useLook(libraryId, preset)
  const image = useArtPreview(libraryId, look ? art(look, name, seed, 600, colours) : null)
  return (
    <div className="aspect-square w-full overflow-hidden rounded-xl bg-surface-2 shadow">
      {image.data && <img src={image.data.image} alt="" className="size-full object-cover" />}
    </div>
  )
}

/** Its look (one of the playlist image presets), another picture in it, and its colours (the
 * look's, changed: back to the look's own when another look is picked). */
function PicturePick({
  libraryId,
  name: typed,
  seed,
  preset,
  colours,
  onChange,
}: {
  libraryId: number
  name: string
  seed: number
  preset: number | null
  colours: string[] | null
  onChange: (patch: { picture?: number; picture_preset?: number | null; picture_colours?: string[] | null }) => void
}) {
  const name = useSettled(typed)
  const presets = useArtPresets(libraryId).data ?? []
  const look = useLook(libraryId, preset)
  const shown = colours ?? look?.style.colors ?? []
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <div role="radiogroup" aria-label="Picture" className="flex flex-wrap gap-2">
          {presets.map((p) => (
            <LookTile
              key={p.id}
              libraryId={libraryId}
              look={p}
              name={name}
              seed={seed}
              colours={look?.id === p.id ? colours : null}
              on={look?.id === p.id}
              onPick={() => look?.id !== p.id && onChange({ picture_preset: p.is_default ? null : p.id, picture_colours: null })}
            />
          ))}
        </div>
        <Tooltip content="Another picture, in the same style">
          <Button
            variant="ghost"
            size="sm"
            aria-label="Another picture"
            onClick={() => onChange({ picture: Math.floor(Math.random() * 100_000) })}
          >
            <svg
              viewBox="0 0 24 24"
              className="size-4"
              fill="none"
              stroke="currentColor"
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden
            >
              <path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5" />
            </svg>
          </Button>
        </Tooltip>
      </div>
      {look && shown.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-sm text-muted">
          <span className="mr-1">Colours</span>
          {shown.slice(0, 3).map((c, i) => (
            <ColorPicker
              key={i}
              label={`Picture colour ${i + 1}`}
              value={c}
              onChange={(hex) => onChange({ picture_colours: shown.map((x, j) => (j === i ? hex : x)) })}
            />
          ))}
          {colours && (
            <Tooltip content="Reset to the style’s own colours">
              <button
                type="button"
                onClick={() => onChange({ picture_colours: null })}
                className="ml-1 text-xs text-accent hover:underline"
              >
                Style’s own colours
              </button>
            </Tooltip>
          )}
        </div>
      )}
    </div>
  )
}

function LookTile({
  libraryId,
  look,
  name,
  seed,
  colours,
  on,
  onPick,
}: {
  libraryId: number
  look: ArtPreset
  name: string
  seed: number
  colours: string[] | null
  on: boolean
  onPick: () => void
}) {
  const image = useArtPreview(libraryId, art(look, name, seed, 240, colours))
  return (
    <Tooltip content={look.name}>
      <button
        type="button"
        role="radio"
        aria-checked={on}
        aria-label={look.name}
        onClick={onPick}
        className={`size-14 overflow-hidden rounded-lg bg-surface-2 ${on ? 'ring-2 ring-accent ring-offset-2 ring-offset-bg' : ''}`}
      >
        {image.data && <img src={image.data.image} alt="" className="size-full object-cover" />}
      </button>
    </Tooltip>
  )
}

function Field({ title, about, children }: { title: string; about?: string; children: ReactNode }) {
  return (
    <fieldset className="space-y-2.5">
      <legend className="mb-1 font-semibold">{about ? <Help text={about}>{title}</Help> : title}</legend>
      {children}
    </fieldset>
  )
}

function Check({ label, about, checked, onChange }: { label: string; about: string; checked: boolean; onChange: (on: boolean) => void }) {
  return (
    <label className="flex items-start gap-3 text-sm">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="mt-0.5" />
      <span className="font-medium">
        <Help text={about}>{label}</Help>
      </span>
    </label>
  )
}

// --- picking what it plays from, and what it leaves out ---------------------------------------

function SourcePick({ libraryId, source, onChange }: { libraryId: number; source: Source; onChange: (s: Source) => void }) {
  const [q, setQ] = useState('')
  const term = q.trim()
  const search = usePlaylistSearch(libraryId, ['artist', 'song'].includes(source.kind) ? term : '')
  const albums = useLibraryAlbums(libraryId, source.kind === 'album' ? term : '', 'artist', null, null)
  const playlists = usePlaylists(libraryId)
  if (source.kind === 'library' || source.kind === 'rediscover' || source.kind === 'unheard') return null
  if (source.kind === 'playlist') {
    const options = (playlists.data ?? []).map((p) => ({ value: p.id, label: p.name }))
    if (!options.length)
      return <p className="text-xs text-muted">{playlists.isPending ? 'Loading your playlists…' : 'No playlists yet.'}</p>
    return (
      <Select
        label="Which playlist"
        value={source.ref ?? -1}
        options={[...(source.ref == null ? [{ value: -1, label: 'Choose a playlist' }] : []), ...options]}
        onChange={(ref) => ref !== -1 && onChange({ kind: 'playlist', ref, name: options.find((o) => o.value === ref)?.label ?? null })}
      />
    )
  }
  const found: Found[] =
    source.kind === 'artist'
      ? (search.data?.artists ?? []).map((a) => ({ key: a.item_key, label: a.title }))
      : source.kind === 'song'
        ? (search.data?.tracks ?? []).map((t) => ({ key: t.item_key, label: t.title, sub: t.artist }))
        : (albums.data?.pages[0]?.items ?? []).slice(0, 12).map((a) => ({ key: a.item_key, label: a.title, sub: a.artist_title }))
  return (
    <div className="space-y-1.5">
      {source.ref != null && (
        <p className="text-sm">
          <span className="text-muted">Starts from </span>
          <b className="font-semibold">{source.name ?? source.ref}</b>
        </p>
      )}
      <SearchPick
        placeholder={`Find ${SOURCE_NAMES[source.kind].toLowerCase()}`}
        query={q}
        onQuery={setQ}
        found={found}
        loading={search.isFetching || albums.isFetching}
        onPick={(f) => {
          onChange({ kind: source.kind, ref: f.key, name: f.sub ? `${f.sub} · ${f.label}` : f.label })
          setQ('')
        }}
      />
    </div>
  )
}

const OUT_KINDS: [LeftOut['kind'], string][] = [
  ['artist', 'Artists'],
  ['genre', 'Genres'],
  ['style', 'Styles'],
  ['mood', 'Moods'],
  ['folder', 'Folders'],
]

type Heard = { name: string; much: number }

/** What's heard in the tracks it never plays: an instrument, talking (skits, introductions)
 * or a live audience, from how much of the track up. From Humpback's own analysis, so
 * there's nothing to choose until it has listened for them. */
function Without({ libraryId, value, onChange }: { libraryId: number; value: Heard[]; onChange: (v: Heard[]) => void }) {
  const known = useInstruments(libraryId).data ?? []
  if (known.length === 0 && value.length === 0) return null
  const left = known.filter((i) => !value.some((w) => w.name === i.name))
  return (
    <div className="space-y-2 border-t border-border pt-2.5">
      <p className="text-xs text-muted">
        Or what’s detected in a track (beta, Humpback’s own guess): Talking for skits and introductions, Live audience for live recordings,
        or any instrument.
      </p>
      {value.length > 0 && (
        <ul className="space-y-1.5">
          {value.map((w) => (
            <li key={w.name} className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-medium">{w.name}</span>
              <span className="text-xs text-muted">from</span>
              <HowMuch value={w} onChange={(to) => onChange(value.map((x) => (x.name === w.name ? to : x)))} />
              <button
                type="button"
                aria-label={`Stop leaving out tracks with ${w.name}`}
                onClick={() => onChange(value.filter((x) => x.name !== w.name))}
                className="flex size-5 items-center justify-center rounded-full text-muted hover:bg-border hover:text-text"
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      )}
      {left.length > 0 && value.length < 10 && (
        <Select
          label="Leave out tracks with"
          value=""
          options={[{ value: '', label: 'Leave out tracks with…' }, ...left.map((i) => ({ value: i.name, label: i.name }))]}
          // (Half the track by default: a skit or a live recording is that all through.)
          onChange={(name) => name && onChange([...value, { name, much: 3 }])}
        />
      )}
    </div>
  )
}

function LeaveOut({ libraryId, value, onChange }: { libraryId: number; value: LeftOut[]; onChange: (v: LeftOut[]) => void }) {
  const [kind, setKind] = useState<LeftOut['kind']>('artist')
  const [q, setQ] = useState('')
  const term = q.trim().toLowerCase()
  const search = usePlaylistSearch(libraryId, kind === 'artist' ? q.trim() : '')
  const tags = useTags(libraryId, kind === 'artist' || kind === 'folder' ? 'genre' : kind)
  // (Folders only when there's more than one to choose from.)
  const kinds = useHasFolders(libraryId) ? OUT_KINDS : OUT_KINDS.filter(([k]) => k !== 'folder')
  const already = new Set(value.map((x) => `${x.kind}:${x.key}`))
  const found: Found[] = (
    kind === 'artist'
      ? (search.data?.artists ?? []).map((a) => ({ key: a.item_key, label: a.title }))
      : (tags.data ?? []).filter((t) => t.name.toLowerCase().includes(term)).map((t) => ({ key: t.id, label: t.name }))
  ).filter((f) => !already.has(`${kind}:${f.key}`))
  return (
    <div className="space-y-2.5">
      {value.length > 0 && (
        <ul className="flex flex-wrap gap-1.5">
          {value.map((x) => (
            <li
              key={`${x.kind}:${x.key}`}
              className="inline-flex items-center gap-1 rounded-full border border-border bg-surface-2 py-0.5 pl-2.5 pr-1 text-sm"
            >
              <span className="text-xs text-muted">{OUT_KINDS.find(([k]) => k === x.kind)?.[1].replace(/s$/, '')}</span>
              {x.name}
              <button
                type="button"
                aria-label={`Stop leaving out ${x.name}`}
                onClick={() => onChange(value.filter((y) => !(y.kind === x.kind && y.key === x.key)))}
                className="flex size-5 items-center justify-center rounded-full text-muted hover:bg-border hover:text-text"
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-start gap-2">
        <Segmented label="What to leave out" value={kind} options={kinds} onChange={(k) => (setKind(k), setQ(''))} />
        <div className="min-w-48 flex-1">
          {kind === 'folder' ? (
            <FolderPick
              libraryId={libraryId}
              chosen={value.filter((x) => x.kind === 'folder').map((x) => x.key)}
              onPick={(f) => onChange([...value, { kind, key: f.id, name: f.name }])}
            />
          ) : (
            <SearchPick
              placeholder={`Add ${OUT_KINDS.find(([k]) => k === kind)![1].toLowerCase()}…`}
              query={q}
              onQuery={setQ}
              found={kind === 'artist' ? found : term.length >= 2 ? found.slice(0, 20) : []}
              loading={search.isFetching || tags.isPending}
              onPick={(f) => {
                onChange([...value, { kind, key: f.key, name: f.label }])
                setQ('')
              }}
            />
          )}
        </div>
      </div>
    </div>
  )
}
