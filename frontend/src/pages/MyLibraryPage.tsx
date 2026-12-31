import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { errorMessage } from '../api/client'
import { useActiveLibrary } from '../api/library'
import {
  useArtistsToChoose,
  useForgetMyLibrary,
  useMyLibrary,
  useRulePreview,
  useSaveMyLibrary,
  useShowMyLibrary,
  type LibraryArtist,
  type MyLibrary,
} from '../api/myLibrary'
import { useConfirm } from '../components/Confirm'
import { Artwork } from '../components/library'
import { fieldClass } from '../components/looks'
import { Segmented } from '../components/Segmented'
import { Switch } from '../components/Switch'
import { Button, Card, Chip, Notice, Spinner } from '../components/ui'
import { formatCount } from '../format'
import { usePhone } from '../motion'
import { GENRES, genreColour, genreName, type GenreKey } from '../myLibrary/genres'
import { LibraryMap } from '../myLibrary/LibraryMap'
import { MapChooser } from '../myLibrary/MapChooser'
import { Degrees, Icon, IconButton, LeaveOut } from '../myLibrary/parts'
import { choose, isBuilt, isIn, letIn, ruleOf, type Rule } from '../myLibrary/rule'
import { skyOf, useSkyArtists } from '../myLibrary/skyArtists'
import { useUndoNote } from '../myLibrary/undoNote'
import { Wizard } from '../myLibrary/Wizard'
import { leftOutText, whyText } from '../myLibrary/words'

/** Library → My library: which of the server's artists are someone's own. Until they've made
 * one, the three ways to start. */
export function MyLibraryPage() {
  const { active, servers } = useActiveLibrary()
  const mine = useMyLibrary(active?.id ?? null)
  if (servers.isPending || (active && mine.isPending)) return <Spinner />
  if (!active) return <Notice>There’s no library yet.</Notice>
  if (mine.isError) return <Notice tone="error">{errorMessage(mine.error)}</Notice>
  return <Mine key={active.id} libraryId={active.id} mine={mine.data!} />
}

function Mine({ libraryId, mine }: { libraryId: number; mine: MyLibrary }) {
  const save = useSaveMyLibrary(libraryId)
  // The rule as it's being changed: shown at once, and saved behind it.
  const [changed, setChanged] = useState<Rule | null>(null)
  const [wizard, setWizard] = useState(false)
  const [tab, setTab] = useState<Tab>('every')
  const saved = useMemo(() => ruleOf(mine.rule), [mine.rule])
  const rule = changed ?? saved
  const keep = (next: Rule, on: boolean | null = null) => {
    setChanged(next)
    save.mutate({ rule: next, radio_degrees: mine.radio_degrees, on }, { onError: () => setChanged(null) })
  }
  return (
    <>
      {save.isError && (
        <div className="mb-4">
          <Notice tone="error">{errorMessage(save.error)}</Notice>
        </div>
      )}
      {mine.made || changed ? (
        <Chosen
          libraryId={libraryId}
          mine={mine}
          rule={rule}
          tab={tab}
          onTab={setTab}
          onRule={(next) => keep(next)}
          onWizard={() => setWizard(true)}
          onForgotten={() => setChanged(null)}
        />
      ) : (
        <Start libraryId={libraryId} onWizard={() => setWizard(true)} onWay={(way) => keep({ ...rule, way }, true)} />
      )}
      {wizard && (
        <Wizard
          libraryId={libraryId}
          start={rule}
          onClose={() => setWizard(false)}
          onDone={(next) => {
            setWizard(false)
            setTab('in')
            keep(next, true)
          }}
        />
      )}
    </>
  )
}

// --- starting -------------------------------------------------------------------------------

/** Ninety places in a picture 240 by 96, scattered but the same every time. */
const PLACES = (() => {
  let seed = 3
  const next = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  return Array.from({ length: 90 }, (): [number, number] => [4 + next() * 232, 4 + next() * 88])
})()

/** Dots for a way to start: which of them are lit. */
function Dots({ lit }: { lit: (x: number, y: number, i: number) => boolean }) {
  return (
    <svg viewBox="0 0 240 96" className="mb-2 h-24 w-full" aria-hidden>
      {PLACES.map(([x, y], i) => {
        const on = lit(x, y, i)
        const genre = GENRES[Math.min(GENRES.length - 1, Math.floor((x / 240) * GENRES.length))]
        return <circle key={i} cx={x} cy={y} r={on ? 3.4 : 2.2} fill={on ? genreColour(genre.key, 62, 70) : 'var(--color-border)'} />
      })}
    </svg>
  )
}

function Start({ libraryId, onWizard, onWay }: { libraryId: number; onWizard: () => void; onWay: (way: Rule['way']) => void }) {
  const artists = useArtistsToChoose(libraryId).data
  const sky = useSkyArtists(libraryId)
  const analysed = sky === null || sky.length > 0
  const way = (title: string, text: string, onClick: () => void, dots: ReactNode, disabled = false) => (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className="pop-card flex flex-col gap-2 rounded-2xl border border-border bg-surface p-5 text-left transition-colors enabled:hover:border-accent disabled:cursor-not-allowed disabled:opacity-60"
    >
      {dots}
      <h3 className="text-lg [font-family:var(--font-heading)]">{title}</h3>
      <p className="text-sm text-muted">{text}</p>
    </button>
  )
  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl">My library</h2>
        <p className="mt-2 max-w-prose text-sm text-muted">
          {`Choose which of the server’s ${artists ? `${formatCount(artists.length)} ` : ''}artists are yours. Your lists, search, radios, and DJs then keep to them. Playlists and your history stay as they are, and you can switch back to the whole server at any time.`}
        </p>
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        {way(
          'Build it from what I like',
          analysed
            ? 'Choose genres and artists, listen to examples, and get the rest by what it sounds like.'
            : 'This needs the sonic analysis, which hasn’t got to your music yet.',
          onWizard,
          <Dots lit={(x, y) => Math.hypot(x - 70, y - 45) < 34 || Math.hypot(x - 170, y - 55) < 26} />,
          !analysed,
        )}
        {way(
          'Start with everything',
          'Leave out the artists you don’t want. New music on the server is yours too.',
          () => onWay('everything'),
          <Dots lit={(_x, _y, i) => i % 9 !== 0} />,
        )}
        {way(
          'Start from nothing',
          'Add only the artists you want. New artists stay out until you add them.',
          () => onWay('chosen'),
          <Dots lit={(_x, _y, i) => i % 14 === 0} />,
        )}
      </div>
    </div>
  )
}

// --- choosing -------------------------------------------------------------------------------

type Tab = 'every' | 'in' | 'out'
const PAGE = 40

function Chosen({
  libraryId,
  mine,
  rule,
  tab,
  onTab,
  onRule,
  onWizard,
  onForgotten,
}: {
  libraryId: number
  mine: MyLibrary
  rule: Rule
  tab: Tab
  onTab: (tab: Tab) => void
  onRule: (rule: Rule) => void
  onWizard: () => void
  onForgotten: () => void
}) {
  const all = useArtistsToChoose(libraryId)
  const preview = useRulePreview(libraryId, rule)
  const show = useShowMyLibrary(libraryId)
  const sky = useSkyArtists(libraryId)
  const phone = usePhone()
  const [q, setQ] = useState('')
  const [genre, setGenre] = useState<GenreKey | null>(null)
  const [most, setMost] = useState(PAGE)
  const [large, setLarge] = useState(false)
  const [note, say, hideNote] = useUndoNote()
  const places = useMemo(() => new Map((preview.data?.artists ?? []).map((p) => [p.key, p])), [preview.data])
  const shown = useMemo(() => (preview.data ? skyOf(rule, preview.data.artists) : null), [rule, preview.data])
  const byKey = useMemo(() => new Map((all.data ?? []).map((a) => [a.key, a])), [all.data])

  if (all.isError || preview.isError) return <Notice tone="error">{errorMessage(all.error ?? preview.error)}</Notice>
  if (!all.data || !preview.data) return <Spinner />
  const total = preview.data.degrees[rule.degrees]
  const inside = (a: LibraryArtist) => isIn(rule, places.get(a.key))
  const wanted = q.trim().toLowerCase()
  const list = all.data.filter(
    (a) =>
      (!genre || a.genres.includes(genre)) &&
      (tab === 'every' || (tab === 'in') === inside(a)) &&
      (!wanted || a.name.toLowerCase().includes(wanted) || (a.style ?? '').toLowerCase().includes(wanted)),
  )
  const genres = GENRES.filter((g) => all.data.some((a) => a.genres.includes(g.key)))
  const built = isBuilt(rule)
  const analysed = sky === null || sky.length > 0

  const change = (next: Rule, text: string) => {
    const before = rule
    onRule(next)
    say(text, () => onRule(before))
  }
  const put = (artists: LibraryArtist[], on: boolean) => {
    const keys = artists.map((a) => a.key)
    const who = artists.length === 1 ? artists[0].name : `${formatCount(artists.length)} artists`
    change(on ? letIn(rule, keys) : choose(rule, keys, 'left_out'), `${on ? 'Added' : 'Left out'} ${who}`)
  }
  const leave = (a: LibraryArtist, wide: boolean) =>
    wide ? change(choose(rule, [a.key], 'left_out_alike'), leftOutText(a, true)) : put([a], false)

  const controls = (a: LibraryArtist) =>
    phone ? (
      inside(a) ? (
        <LeaveOut artist={a} onOut={(wide) => leave(a, wide)} />
      ) : (
        <IconButton icon="plus" label={`Add ${a.name}`} onClick={() => put([a], true)} />
      )
    ) : (
      <>
        {inside(a) && <LeaveOut artist={a} both={false} onOut={(wide) => leave(a, wide)} />}
        <Switch on={inside(a)} onChange={(on) => put([a], on)} label={`${a.name} in my library`} />
      </>
    )

  const map = (sky?.length ?? 0) > 0 && (
    <LibraryMap
      artists={sky!}
      shown={shown}
      className="h-full"
      onPick={(p) => {
        const a = byKey.get(p.key)
        if (phone) setLarge(true)
        else if (a) put([a], !inside(a))
      }}
    >
      <button
        type="button"
        aria-label="Choose on the map"
        title="Choose on the map"
        onClick={() => setLarge(true)}
        className="absolute right-2 top-2 rounded-lg bg-black/40 p-1.5 text-white/80 hover:text-white"
      >
        <Icon name="larger" />
      </button>
    </LibraryMap>
  )
  const about = (
    <WhatsIn
      libraryId={libraryId}
      rule={rule}
      out={all.data.length - total.artists}
      nameOf={(key) => byKey.get(key)?.name}
      onDegrees={(degrees) => onRule({ ...rule, degrees })}
      onForgotten={() => {
        hideNote()
        onForgotten()
      }}
    />
  )
  return (
    <>
      <div className="mb-4 flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 className="text-2xl">My library</h2>
        <p className="text-sm tabular-nums text-muted">
          {`${formatCount(total.artists)} of ${formatCount(all.data.length)} artists · ${formatCount(total.tracks)} of ${formatCount(all.data.reduce((n, a) => n + a.tracks, 0))} tracks`}
        </p>
        {mine.made && !mine.on && (
          <Button size="sm" className="ml-auto" busy={show.isPending} onClick={() => show.mutate(true)}>
            Switch to it
          </Button>
        )}
      </div>
      {phone && map && <PhoneMap>{map}</PhoneMap>}
      <div className="grid items-start gap-4 md:grid-cols-[minmax(0,1fr)_18rem] lg:grid-cols-[minmax(0,1fr)_24rem]">
        <Card className="min-w-0">
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Segmented
                label="What’s in it"
                value={rule.way}
                options={[
                  ['everything', 'Everything, except…'],
                  ['chosen', 'Only what I choose'],
                ]}
                tips={{
                  everything: 'Every artist is in until you leave them out, new ones too.',
                  chosen: 'Only what you add, or what the wizard finds. Each way keeps its own choices.',
                }}
                onChange={(way) => onRule({ ...rule, way })}
              />
              {analysed && (
                <Button size="sm" onClick={onWizard}>
                  <Icon name="wand" className="size-4" />
                  {built ? 'Customise' : 'Build it from what I like'}
                </Button>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="search"
                aria-label="Find an artist or a style"
                placeholder="Find an artist or a style"
                value={q}
                onChange={(e) => {
                  setQ(e.target.value)
                  setMost(PAGE)
                }}
                className={`${fieldClass} min-w-44 flex-1`}
              />
              <Segmented
                label="Show"
                value={tab}
                options={[
                  ['every', 'All'],
                  ['in', 'In'],
                  ['out', 'Out'],
                ]}
                onChange={(to) => {
                  onTab(to)
                  setMost(PAGE)
                }}
              />
            </div>
            <div
              role="group"
              aria-label="Genre"
              className="flex gap-1.5 max-md:no-scrollbar max-md:-mx-4 max-md:overflow-x-auto max-md:px-4 md:flex-wrap"
            >
              {genres.map((g) => (
                <Chip
                  key={g.key}
                  on={genre === g.key}
                  className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap"
                  onClick={() => {
                    setGenre(genre === g.key ? null : g.key)
                    setMost(PAGE)
                  }}
                >
                  <i className="size-2 rounded-full" style={{ background: genreColour(g.key) }} />
                  {g.name}
                </Chip>
              ))}
            </div>
            <div className="flex flex-wrap items-center justify-between gap-x-2 text-xs text-muted">
              <span className="tabular-nums">{`${formatCount(list.length)} ${list.length === 1 ? 'artist' : 'artists'}`}</span>
              <span className="flex">
                <Button variant="ghost" size="sm" disabled={!list.length} onClick={() => put(list, true)}>
                  <Icon name="plus" className="size-3.5" />
                  Add these
                </Button>
                <Button variant="ghost" size="sm" disabled={!list.length} onClick={() => put(list, false)}>
                  <Icon name="cross" className="size-3.5" />
                  Leave these out
                </Button>
              </span>
            </div>
          </div>
          <ul className="-mx-2 mt-1">
            {list.slice(0, most).map((a) => {
              const on = inside(a)
              return (
                <li
                  key={a.key}
                  className="grid grid-cols-[2.5rem_minmax(0,1fr)_auto] items-center gap-3 rounded-lg px-2 py-1.5 hover:bg-surface-2 lg:grid-cols-[2.5rem_minmax(0,1.3fr)_minmax(0,1fr)_5rem_auto]"
                >
                  <Artwork
                    libraryId={libraryId}
                    path={a.thumb}
                    title={a.name}
                    size={96}
                    round
                    className={`size-10 ${on ? '' : 'opacity-45'}`}
                  />
                  <div className="min-w-0">
                    <p className={`truncate text-sm font-medium ${on ? '' : 'opacity-60'}`}>{a.name}</p>
                    <p className="truncate text-xs text-muted lg:hidden">
                      {whyText(rule, a, places.get(a.key), (key) => byKey.get(key)?.name) ?? a.style}
                    </p>
                  </div>
                  <p className="truncate text-xs text-muted max-lg:hidden">
                    {whyText(rule, a, places.get(a.key), (key) => byKey.get(key)?.name) ?? a.style}
                  </p>
                  <p className="text-right text-xs tabular-nums text-muted max-lg:hidden">
                    {`${formatCount(a.tracks)} ${a.tracks === 1 ? 'track' : 'tracks'}`}
                  </p>
                  <div className="flex items-center justify-end gap-2">{controls(a)}</div>
                </li>
              )
            })}
          </ul>
          {list.length === 0 && <p className="py-5 text-sm text-muted">No artists here.</p>}
          {list.length > most && (
            <div className="mt-2 flex justify-center">
              <Button variant="ghost" size="sm" onClick={() => setMost(most + 60)}>
                Show more
              </Button>
            </div>
          )}
        </Card>
        <div className="space-y-4 max-md:order-first md:sticky md:top-20 md:max-h-[calc(100dvh-6rem)] md:overflow-y-auto">
          {!phone && map && <div className="aspect-[3/2]">{map}</div>}
          {about}
        </div>
      </div>
      {note}
      {large && sky && (
        <MapChooser artists={sky} shown={shown} onClose={() => setLarge(false)}>
          {(key) => {
            const a = byKey.get(key)
            return a ? controls(a) : null
          }}
        </MapChooser>
      )}
    </>
  )
}

const TALL = 176
const STRIP = 72

/** On a phone, the map over the list: it stays under the header, down to a strip, as the page
 * is scrolled. (Its place on the page keeps its height, so nothing jumps.) */
function PhoneMap({ children }: { children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null)
  const [height, setHeight] = useState(TALL)
  useEffect(() => {
    const el = box.current
    if (!el) return
    const measure = () => {
      const header = document.querySelector('header')?.getBoundingClientRect().bottom ?? 0
      setHeight(Math.round(Math.max(STRIP, Math.min(TALL, el.getBoundingClientRect().bottom - header))))
    }
    window.addEventListener('scroll', measure, { passive: true })
    return () => window.removeEventListener('scroll', measure)
  }, [])
  return (
    <div
      ref={box}
      className="pointer-events-none sticky z-20 mb-4"
      style={{ height: TALL, top: `calc(env(safe-area-inset-top) + 3.5rem - ${TALL - STRIP}px)` }}
    >
      <div className="pointer-events-auto absolute inset-x-0 bottom-0" style={{ height }}>
        {children}
      </div>
    </div>
  )
}

/** What's in it, in words, and how far it strays. */
function WhatsIn({
  libraryId,
  rule,
  out,
  nameOf,
  onDegrees,
  onForgotten,
}: {
  libraryId: number
  rule: Rule
  /** How many of the server's artists aren't in it. */
  out: number
  nameOf: (key: number) => string | undefined
  onDegrees: (degrees: number) => void
  onForgotten: () => void
}) {
  const forget = useForgetMyLibrary(libraryId)
  const [ask, asking] = useConfirm()
  const names = (keys: number[], most = 5) => {
    const known = keys.flatMap((k) => nameOf(k) ?? [])
    const rest = known.length - most
    return rest > 0 ? `${known.slice(0, most).join(', ')}, and ${formatCount(rest)} more` : known.join(', ')
  }
  const c = rule.chosen
  return (
    <Card
      title="What’s in it"
      action={
        <Button
          variant="ghost"
          size="sm"
          busy={forget.isPending}
          onClick={() =>
            ask({
              title: 'Start over?',
              body: 'All you’ve chosen here is forgotten, and you see the whole server again. Your playlists, ratings, and history stay as they are.',
              yes: 'Start over',
              danger: true,
              then: () => forget.mutate(undefined, { onSuccess: onForgotten }),
            })
          }
        >
          Start over
        </Button>
      }
    >
      <div className="space-y-3 text-sm">
        {rule.way === 'everything' ? (
          <p className="text-muted">
            {`Everything on the server${out ? `, except ${formatCount(out)} ${out === 1 ? 'artist' : 'artists'}` : ''}. New artists join automatically${rule.everything.left_out_alike.length ? ', unless they sound a lot like an artist you left out together with similar ones' : ''}.`}
          </p>
        ) : isBuilt(rule) ? (
          <>
            {c.genres.length > 0 && (
              <ul className="flex flex-wrap gap-1.5">
                {c.genres.map((g) => (
                  <li key={g} className="flex items-center gap-1.5 rounded-full border border-border px-2.5 py-0.5 text-xs">
                    <i className="size-2 rounded-full" style={{ background: genreColour(g) }} />
                    {genreName(g)}
                  </li>
                ))}
              </ul>
            )}
            {c.artists.length > 0 && <p className="text-xs text-muted">{`Around ${names(c.artists.map((a) => a.key))}`}</p>}
            {c.left_out_alike.length > 0 && <p className="text-xs text-muted">{`Nothing like ${names(c.left_out_alike)}`}</p>}
            {c.left_out.length > 0 && <p className="text-xs text-muted">{`Not ${names(c.left_out)}`}</p>}
            <Degrees
              label="How far it strays"
              help="How many steps from artist to similar artist your library may go."
              value={rule.degrees}
              onChange={onDegrees}
            />
          </>
        ) : (
          <p className="text-muted">Only the artists you’ve added.</p>
        )}
        <p className="text-xs text-muted">Artists you add or leave out by hand always win.</p>
        {forget.isError && <Notice tone="error">{errorMessage(forget.error)}</Notice>}
      </div>
      {asking}
    </Card>
  )
}
