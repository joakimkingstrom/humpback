import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useMe } from '../api/hooks'
import { useArtistsToChoose, useRulePreview, type LibraryArtist } from '../api/myLibrary'
import { useSoniverse } from '../api/soniverse'
import { useConfirm } from '../components/Confirm'
import { Dialog } from '../components/Dialog'
import { Artwork } from '../components/library'
import { iconButton } from '../components/looks'
import { Tooltip } from '../components/Tooltip'
import { Button, Chip } from '../components/ui'
import { formatCount } from '../format'
import { usePhone } from '../motion'
import { genreColour, genreName, GENRES, type GenreKey } from './genres'
import { LibraryMap } from './LibraryMap'
import { ListenStep } from './ListenStep'
import { MachineStep } from './MachineStep'
import { MapChooser } from './MapChooser'
import { Degrees, Icon, IconButton, LeaveOut } from './parts'
import { isIn, pick, pickOf, setGenre, varied, type Pick, type Place, type Rule } from './rule'
import { skyOf, useSkyArtists } from './skyArtists'
import { useUndoNote } from './undoNote'
import { leftOutText } from './words'

type Step = 'genres' | 'machine' | 'listen' | 'artists' | 'far'
const STEPS: [Step, string][] = [
  ['genres', 'Genres'],
  ['listen', 'Listen'],
  ['artists', 'Artists'],
  ['far', 'How far'],
]

/** Builds a library from what someone likes: genres, then examples to hear, artists to add or
 * cross out, and how far to stray from them, with the map filling in beside it. Nothing is kept
 * until they finish. */
export function Wizard({
  libraryId,
  start,
  onClose,
  onDone,
}: {
  libraryId: number
  /** The rule as it is: its choices are there to change. */
  start: Rule
  onClose: () => void
  onDone: (rule: Rule) => void
}) {
  const [step, setStep] = useState<Step>('genres')
  const [rule, setRule] = useState<Rule>(() => ({ ...start, way: 'chosen' }))
  const [ask, asking] = useConfirm()
  const [large, setLarge] = useState(false)
  const [note, say, hideNote] = useUndoNote()
  const phone = usePhone()
  const name = useMe().data?.username ?? 'My'
  const chosen = rule.chosen.genres.length > 0 || rule.chosen.artists.length > 0
  const sky = useSkyArtists(libraryId)
  const list = useArtistsToChoose(libraryId).data
  const byKey = useMemo(() => new Map((list ?? []).map((a) => [a.key, a])), [list])
  const preview = useRulePreview(libraryId, chosen ? rule : null)
  const places = useMemo(() => new Map((chosen ? (preview.data?.artists ?? []) : []).map((p) => [p.key, p])), [chosen, preview.data])
  const shown = useMemo(() => skyOf(rule, [...places.values()]), [rule, places])
  const total = chosen ? preview.data?.degrees[rule.degrees] : undefined
  const [tab, setTab] = useState<GenreKey | null>(null)
  const genre = tab && rule.chosen.genres.includes(tab) ? tab : (rule.chosen.genres[0] ?? null)

  const go = (to: Step) => {
    hideNote()
    setStep(to)
  }
  const close = () => {
    // (Esc closes what's open over it first.)
    if (asking || large) return
    if (JSON.stringify({ ...rule, way: start.way }) === JSON.stringify(start)) onClose()
    else
      ask({
        title: 'Close without finishing?',
        body: 'The choices you’ve made here aren’t kept, and your library stays as it is.',
        yes: 'Close',
        no: 'Carry on',
        then: onClose,
      })
  }
  const choose = (a: LibraryArtist, as: Pick) => {
    const before = rule
    setRule(pick(rule, a.key, as, genre))
    if (as === 'left_out_alike' || (as === 'left_out' && step === 'listen')) {
      say(leftOutText(a, as === 'left_out_alike'), () => setRule(before))
    } else hideNote()
  }
  // On the map, a click goes from picked to left out to neither.
  const cycle = (key: number) => {
    const a = byKey.get(key)
    const now = pickOf(rule, key)
    if (a) choose(a, now === null ? 'yes' : now === 'yes' ? 'left_out' : null)
  }

  const map = (
    <LibraryMap
      artists={sky ?? []}
      shown={shown}
      className={phone ? 'h-full' : 'min-h-0 flex-1'}
      onPick={step !== 'artists' ? undefined : phone ? () => setLarge(true) : (a) => cycle(a.key)}
    >
      <p className="pointer-events-none absolute bottom-2.5 left-3 text-xs tabular-nums text-white/80 [text-shadow:0_1px_4px_#000]">
        {total && total.artists > 0
          ? `${formatCount(total.artists)} artists · ${formatCount(total.tracks)} tracks`
          : 'Your soniverse fills in as you choose'}
      </p>
      {step === 'artists' && (
        <Tooltip content="Choose on the map" className="absolute right-2 top-2">
          <button
            type="button"
            aria-label="Choose on the map"
            onClick={() => setLarge(true)}
            className="rounded-lg bg-black/40 p-1.5 text-white/80 hover:text-white"
          >
            <Icon name="larger" />
          </button>
        </Tooltip>
      )}
    </LibraryMap>
  )

  const back = (to: Step) => (
    <Button variant="ghost" onClick={() => go(to)}>
      <Icon name="back" className="size-4" />
      Back
    </Button>
  )
  const finish = (label: string, variant: 'primary' | 'secondary' = 'secondary') => (
    <Button variant={variant} onClick={() => onDone(rule)}>
      {label}
    </Button>
  )
  const picked = rule.chosen.artists.length
  const crossed = rule.chosen.left_out.length + rule.chosen.left_out_alike.length

  return (
    <Dialog
      bare
      keep
      title="Build my library"
      onClose={close}
      // (Solid: it fills the window, and the dimmed page behind would grey it.)
      panelClassName="h-dvh w-full max-w-[96rem] overflow-hidden bg-surface! max-sm:rounded-none max-sm:border-0 sm:h-[calc(100dvh-2rem)]"
    >
      {step === 'machine' ? (
        <MachineStep
          genres={rule.chosen.genres}
          name={name}
          artists={total?.artists ?? 0}
          tracks={total?.tracks ?? 0}
          all={(list ?? []).reduce((n, a) => n + a.tracks, 0)}
          onDone={() => go('listen')}
        />
      ) : (
        <>
          <Header step={step} onClose={close} />
          <div className="flex min-h-0 flex-1 flex-col md:grid md:grid-cols-[minmax(0,1fr)_minmax(20rem,44%)]">
            {phone && <Strip step={step}>{map}</Strip>}
            <div data-wizard-page className="min-h-0 flex-1 space-y-5 overflow-y-auto p-4 md:p-7">
              {step === 'genres' && <Genres artists={list ?? []} rule={rule} onRule={setRule} />}
              {step === 'listen' && (
                <ListenStep
                  libraryId={libraryId}
                  rule={rule}
                  places={preview.isPlaceholderData || !preview.data ? null : places}
                  artists={byKey}
                  onLeaveOut={(a, wide) => choose(a, wide ? 'left_out_alike' : 'left_out')}
                />
              )}
              {step === 'artists' && genre && (
                <Artists
                  libraryId={libraryId}
                  artists={list ?? []}
                  rule={rule}
                  places={places}
                  genre={genre}
                  onGenre={setTab}
                  onChoose={choose}
                />
              )}
              {step === 'far' && <Far rule={rule} artists={list ?? []} places={places} onRule={setRule} />}
            </div>
            {!phone && <div className="flex min-h-0 flex-col p-4 pl-0">{map}</div>}
          </div>
          <footer className="flex flex-wrap items-center gap-2 border-t border-border px-4 py-3 pb-[calc(env(safe-area-inset-bottom)+0.75rem)] text-sm">
            {step === 'genres' && (
              <>
                <span className="text-muted">{rule.chosen.genres.length > 0 && `${rule.chosen.genres.length} chosen`}</span>
                <Button variant="primary" className="ml-auto" disabled={rule.chosen.genres.length === 0} onClick={() => go('machine')}>
                  Next
                </Button>
              </>
            )}
            {step === 'listen' && (
              <>
                {back('genres')}
                <div className="ml-auto flex gap-2 max-sm:w-full max-sm:flex-col-reverse">
                  {finish('I’m happy, finish')}
                  <Button variant="primary" onClick={() => go('artists')}>
                    Customise further
                  </Button>
                </div>
              </>
            )}
            {step === 'artists' && (
              <>
                {back('listen')}
                <span className="text-xs text-muted max-sm:hidden">
                  {[picked > 0 && `${formatCount(picked)} added`, crossed > 0 && `${formatCount(crossed)} left out`]
                    .filter(Boolean)
                    .join(', ')}
                </span>
                <div className="ml-auto flex gap-2">
                  {finish('Finish here')}
                  <Button variant="primary" onClick={() => go('far')}>
                    Next
                  </Button>
                </div>
              </>
            )}
            {step === 'far' && (
              <>
                {back('artists')}
                <span className="ml-auto" />
                {finish('Finish', 'primary')}
              </>
            )}
          </footer>
        </>
      )}
      {asking}
      {note}
      {large && sky && (
        <MapChooser artists={sky} shown={shown} onClose={() => setLarge(false)}>
          {(key) => {
            const a = byKey.get(key)
            if (!a) return null
            const as = pickOf(rule, key)
            return (
              <>
                <IconButton
                  icon={as === 'yes' ? 'tick' : 'plus'}
                  label={as === 'yes' ? `Don’t add ${a.name}` : `Add ${a.name}`}
                  pressed={as === 'yes'}
                  tone="text-accent"
                  onClick={() => choose(a, as === 'yes' ? null : 'yes')}
                />
                <LeaveOutPick artist={a} as={as} onChoose={choose} />
              </>
            )
          }}
        </MapChooser>
      )}
    </Dialog>
  )
}

/** The wizard's name, where it's got to, and its close button. */
function Header({ step, onClose }: { step: Step; onClose: () => void }) {
  const at = STEPS.findIndex(([s]) => s === step)
  return (
    <header className="flex items-center gap-4 border-b border-border px-4 py-3">
      <h2 className="truncate text-lg max-md:sr-only">Build my library</h2>
      <ol className="flex items-center gap-2 text-sm text-muted md:ml-auto">
        {STEPS.map(([s, label], i) => (
          <li key={s} aria-current={i === at ? 'step' : undefined} className={`flex items-center gap-2 ${i === at ? 'text-text' : ''}`}>
            {i > 0 && <span aria-hidden className="h-px w-4 bg-border lg:w-6" />}
            <span
              className={`flex size-6 items-center justify-center rounded-full border text-xs tabular-nums ${
                i === at
                  ? 'border-transparent bg-accent font-semibold text-on-accent'
                  : i < at
                    ? 'border-accent text-accent'
                    : 'border-border'
              }`}
            >
              {i < at ? <Icon name="tick" className="size-3.5" /> : i + 1}
            </span>
            <span className={i === at ? 'whitespace-nowrap' : 'max-lg:sr-only'}>{label}</span>
          </li>
        ))}
      </ol>
      <Tooltip content="Close" className="max-md:ml-auto">
        <button type="button" aria-label="Close" onClick={onClose} className={iconButton}>
          <Icon name="cross" />
        </button>
      </Tooltip>
    </header>
  )
}

/** On a phone, the map over the page: a third of the window, and a strip once you've scrolled
 * down what's under it. */
function Strip({ step, children }: { step: Step; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null)
  const [small, setSmall] = useState(false)
  useEffect(() => {
    const page = box.current?.parentElement?.querySelector('[data-wizard-page]')
    if (!page) return
    page.scrollTop = 0
    const scrolled = () => setSmall((was) => page.scrollTop > (was ? 4 : 48))
    scrolled()
    page.addEventListener('scroll', scrolled, { passive: true })
    return () => page.removeEventListener('scroll', scrolled)
  }, [step])
  return (
    <div
      ref={box}
      className={`shrink-0 px-3 pt-3 transition-[height] duration-300 motion-reduce:transition-none ${small ? 'h-24' : 'h-[30dvh]'}`}
    >
      {children}
    </div>
  )
}

function Title({ children, text }: { children: ReactNode; text: string }) {
  return (
    <div>
      <h2 className="text-2xl">{children}</h2>
      <p className="mt-1 max-w-prose text-sm text-muted">{text}</p>
    </div>
  )
}

/** The first step: broad genres. */
function Genres({ artists, rule, onRule }: { artists: LibraryArtist[]; rule: Rule; onRule: (rule: Rule) => void }) {
  const counts = useMemo(() => {
    const out = new Map<GenreKey, number>()
    for (const a of artists) for (const g of a.genres) out.set(g, (out.get(g) ?? 0) + 1)
    return out
  }, [artists])
  return (
    <>
      <Title text="Choose as many as you want. You can go into detail later.">What do you like?</Title>
      <div role="group" aria-label="Genres" className="grid grid-cols-2 gap-3 sm:grid-cols-[repeat(auto-fill,minmax(9.5rem,1fr))]">
        {GENRES.filter((g) => counts.get(g.key)).map((g) => {
          const on = rule.chosen.genres.includes(g.key)
          const n = counts.get(g.key)!
          return (
            <button
              key={g.key}
              type="button"
              aria-pressed={on}
              onClick={() => onRule(setGenre(rule, g.key, !on))}
              style={{
                background: `radial-gradient(circle at 80% 15%, hsl(${g.hue + 25} 80% 62%), transparent 55%), linear-gradient(140deg, hsl(${g.hue} 65% 42%), hsl(${g.hue - 25} 60% 20%))`,
              }}
              className={`relative flex h-24 flex-col justify-end overflow-hidden rounded-xl border-2 p-3 text-left text-white transition duration-200 motion-reduce:transition-none ${
                on
                  ? '-translate-y-0.5 border-white'
                  : 'border-transparent brightness-[0.62] saturate-50 hover:brightness-90 hover:saturate-[0.8]'
              }`}
            >
              <span className="text-lg leading-tight [font-family:var(--font-heading)]">{g.name}</span>
              <span className="text-xs text-white/85">{`${formatCount(n)} ${n === 1 ? 'artist' : 'artists'}`}</span>
              <Icon name="tick" className={`absolute right-2.5 top-2.5 size-5 transition duration-200 ${on ? '' : 'scale-50 opacity-0'}`} />
            </button>
          )
        })}
      </div>
    </>
  )
}

const LeaveOutPick = ({ artist, as, onChoose }: { artist: LibraryArtist; as: Pick; onChoose: (a: LibraryArtist, as: Pick) => void }) => (
  <LeaveOut
    artist={artist}
    out={as === 'yes' ? null : as}
    onOut={(wide) => {
      const to = wide ? 'left_out_alike' : 'left_out'
      onChoose(artist, as === to ? null : to)
    }}
  />
)

/** The third step: artists of each genre to add or cross out, and from each one, those who
 * sound like them, as deep as you like. */
function Artists({
  libraryId,
  artists,
  rule,
  places,
  genre,
  onGenre,
  onChoose,
}: {
  libraryId: number
  artists: LibraryArtist[]
  rule: Rule
  places: Map<number, Place>
  genre: GenreKey
  onGenre: (genre: GenreKey) => void
  onChoose: (artist: LibraryArtist, as: Pick) => void
}) {
  const map = useSoniverse(libraryId, true).data
  const [path, setPath] = useState<number[]>([])
  const top = useRef<HTMLDivElement>(null)
  const byKey = useMemo(() => new Map(artists.map((a) => [a.key, a])), [artists])
  const near = useMemo(() => new Map((map?.artists ?? []).map((a) => [a.key, a.near ?? []])), [map])
  const from = path.length ? byKey.get(path[path.length - 1]) : undefined
  const list = useMemo(() => {
    if (!from) {
      return varied(
        artists.filter((a) => a.genres.includes(genre)),
        12,
      )
    }
    return (near.get(from.key) ?? []).flatMap((k) => (path.includes(k) ? [] : (byKey.get(k) ?? [])))
  }, [from, artists, genre, near, byKey, path])
  const pickedIn = (g: GenreKey) => rule.chosen.artists.filter((a) => a.genre === g).length
  const deeper = (to: number[]) => {
    setPath(to)
    top.current?.scrollIntoView({ block: 'start' })
  }
  const wasOut = from && ['left_out', 'left_out_alike'].includes(pickOf(rule, from.key) ?? '')
  const about = from
    ? `These sound like ${from.name}. ${wasOut ? 'Leave out more of them?' : 'Add the ones you like.'}`
    : pickedIn(genre) > 0
      ? `Your ${genreName(genre)} is what’s around the artists you added.`
      : `All of ${genreName(genre)} is in for now. Add an artist to keep to what’s around them.`
  return (
    <>
      <div ref={top}>
        <Title text="Add the artists you like and cross out those you don’t. From each one, you can go deeper into who they sound like.">
          Make it yours
        </Title>
      </div>
      <div role="group" aria-label="Genre" className="flex flex-wrap gap-1.5">
        {rule.chosen.genres.map((g) => (
          <Chip
            key={g}
            on={g === genre}
            className="inline-flex items-center gap-1.5"
            onClick={() => {
              onGenre(g)
              setPath([])
            }}
          >
            <i className="size-2 rounded-full" style={{ background: genreColour(g) }} />
            {genreName(g)}
            <span className="tabular-nums opacity-70">{pickedIn(g) || 'All'}</span>
          </Chip>
        ))}
      </div>
      <div className="space-y-1">
        {path.length > 0 && (
          <nav aria-label="Where you are" className="-ml-1.5 flex flex-wrap items-center gap-0.5 text-sm">
            {[null, ...path].map((key, i) => (
              <span key={key ?? 'genre'} className="flex items-center gap-0.5">
                {i > 0 && (
                  <span aria-hidden className="text-muted">
                    ›
                  </span>
                )}
                <button
                  type="button"
                  aria-current={i === path.length ? 'true' : undefined}
                  onClick={() => deeper(path.slice(0, i))}
                  className={`rounded-md px-1.5 py-0.5 hover:bg-surface-2 ${i === path.length ? 'text-text' : 'text-muted hover:text-text'}`}
                >
                  {key === null ? genreName(genre) : byKey.get(key)?.name}
                </button>
              </span>
            ))}
          </nav>
        )}
        <p className="text-sm text-muted">{about}</p>
      </div>
      <ul className="grid gap-2 md:grid-cols-[repeat(auto-fill,minmax(9.5rem,1fr))] md:gap-3">
        {list.map((a) => {
          const as = pickOf(rule, a.key)
          const place = places.get(a.key)
          const like = as === null && place?.why === 'alike' && place.like != null ? byKey.get(place.like)?.name : undefined
          const out = like !== undefined || as === 'left_out' || as === 'left_out_alike'
          return (
            <li
              key={a.key}
              className={`flex min-w-0 items-center gap-3 rounded-xl border p-2 transition-colors md:flex-col md:gap-1 md:p-3 md:pt-4 md:text-center ${
                as === 'yes' ? 'border-accent bg-accent/10' : out ? 'border-danger/60 bg-danger/10' : 'border-border bg-surface'
              }`}
            >
              <Artwork
                libraryId={libraryId}
                path={a.thumb}
                title={a.name}
                round
                className={`size-12 shrink-0 md:mb-1 md:size-18 ${out ? 'opacity-50 grayscale' : ''}`}
              />
              <div className="min-w-0 flex-1 md:w-full md:flex-none">
                <p className="truncate font-medium">{a.name}</p>
                <p className="truncate text-xs text-muted">{like ? `Sounds a lot like ${like}` : (a.style ?? '')}</p>
                {/* (On a phone under the name, where there's room; else at the card's foot.) */}
                {as && (
                  <button
                    type="button"
                    onClick={() => deeper([...path, a.key])}
                    className={`text-xs font-medium hover:underline md:hidden ${out ? 'text-danger' : 'text-accent'}`}
                  >
                    {out ? 'Leave out more like this' : 'More like this'}
                  </button>
                )}
              </div>
              <div className="flex shrink-0">
                <IconButton
                  icon={as === 'yes' ? 'tick' : 'plus'}
                  label={as === 'yes' ? `Don’t add ${a.name}` : `Add ${a.name}`}
                  pressed={as === 'yes'}
                  tone="text-accent"
                  onClick={() => onChoose(a, as === 'yes' ? null : 'yes')}
                />
                <LeaveOutPick artist={a} as={as} onChoose={onChoose} />
              </div>
              <button
                type="button"
                onClick={() => deeper([...path, a.key])}
                className={`text-xs font-medium hover:underline max-md:hidden ${out ? 'text-danger' : 'text-accent'} ${as ? '' : 'invisible'}`}
              >
                {out ? 'Leave out more like this' : 'More like this'}
              </button>
            </li>
          )
        })}
      </ul>
      {from && list.length === 0 && <p className="text-sm text-muted">Nobody else here sounds like them.</p>}
    </>
  )
}

/** The last step: how many degrees it strays. */
function Far({
  rule,
  artists,
  places,
  onRule,
}: {
  rule: Rule
  artists: LibraryArtist[]
  places: Map<number, Place>
  onRule: (rule: Rule) => void
}) {
  const farthest =
    rule.degrees === 0 ? [] : artists.filter((a) => places.get(a.key)?.degree === rule.degrees && isIn(rule, places.get(a.key))).slice(0, 6)
  return (
    <>
      <Title text="One degree goes to the artists yours sound like, two to the artists those sound like, and so on.">
        How far may it stray?
      </Title>
      <div className="rounded-2xl border border-border bg-surface p-5">
        <Degrees large label="How far my library strays" value={rule.degrees} onChange={(degrees) => onRule({ ...rule, degrees })} />
      </div>
      {farthest.length > 0 && (
        <div>
          <h3 className="mb-2 text-sm font-semibold">As far away as it gets</h3>
          <ul className="flex flex-wrap gap-2">
            {farthest.map((a) => (
              <li key={a.key} className="flex items-center gap-1.5 rounded-full border border-border px-3 py-1 text-xs">
                <i className="size-2 rounded-full" style={{ background: genreColour(a.genres[0]) }} />
                {a.name}
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="text-sm text-muted">
        You can change this later on My library or in your profile. Radios follow it too, unless you give them their own.
      </p>
    </>
  )
}
