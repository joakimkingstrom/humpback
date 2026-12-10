import { cardGrid } from '../components/looks'
import { useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import { NavLink, useNavigate, useParams } from 'react-router'
import { useActiveServer, useIsOwn } from '../api/library'
import { Select } from '../components/Select'
import { QUALITIES, type Quality } from '../player/quality'
import { useMe, usePlayerSettings, useSetPreferences, type PlayerSettings } from '../api/hooks'
import { Segmented } from '../components/Segmented'
import { Switch } from '../components/Switch'
import { CastSettings } from '../components/CastSettings'
import { EqualiserCard } from '../components/EqualiserCard'
import { SharingSettings } from '../components/SharingSettings'
import { ShortcutSettings } from '../components/ShortcutSettings'
import { ThemeOptions } from '../components/ThemeOptions'
import { FontsCard } from '../components/FontsCard'
import { Card } from '../components/ui'
import { Stepper } from '../components/controls'
import { YourNewsFeedsCard } from '../components/News'
import { useStyle, useTheme } from '../theme'
import { SettingsNavGroups, SettingsSearch, SettingsSide } from '../components/SettingsNav'
import {
  COMMON_PAGES,
  commonSearchGroups,
  commonSections,
  commonTo,
  playerSearchGroups,
  searchGroups,
  settingsLink,
  settingsSubLink,
  type CommonPage,
} from '../settingsSearch'
import { useMyNews } from '../api/news'
import { AppearancePage } from './SettingsPage'
import { ServersPage } from './ServersPage'

/** Settings → Player → Playing's parts, each its own page (as Services' kinds are). */
const PLAYING_PARTS = [
  { slug: 'taps', label: 'Tapping and holding', about: 'What a click, a tap or a hold on a cover or a track does in Play.' },
  { slug: 'autoplay', label: 'Autoplay and history', about: 'What carries on when your music ends, and whether what plays is recorded.' },
  { slug: 'sound', label: 'Sound', about: 'How tracks reach you and how they sound: the quality, the loudness and the equaliser.' },
] as const
type PlayingPart = (typeof PLAYING_PARTS)[number]['slug']

/** Settings → Player's pages (a sidebar, as Explore's has): what the player does, each its own page. */
const PLAYER_PAGES = [
  { slug: 'playing', label: 'Playing', parts: PLAYING_PARTS },
  { slug: 'fades', label: 'Fades and skipping' },
  { slug: 'radios', label: 'Radios and MOAR!' },
  { slug: 'layout', label: 'Layout' },
  { slug: 'casting', label: 'Casting' },
  { slug: 'links', label: 'Public links' },
  { slug: 'shortcuts', label: 'Keyboard shortcuts' },
] as const
type PlayerPage = (typeof PLAYER_PAGES)[number]['slug']

/** Settings → Player: how the player behaves (as in the Play mockup's Player tab), a page for
 * each part, chosen in the sidebar. */
export function PlayerSettingsPage() {
  const { part, sub } = useParams()
  const navigate = useNavigate()
  const page: PlayerPage = PLAYER_PAGES.find((p) => p.slug === part)?.slug ?? 'playing'
  // (Playing's first part, for /settings/player/playing as it was before it had parts.)
  const playing: PlayingPart = PLAYING_PARTS.find((p) => p.slug === sub)?.slug ?? PLAYING_PARTS[0].slug
  const shown = page === 'playing' ? PLAYING_PARTS.find((p) => p.slug === playing)! : null
  const title = shown?.label ?? PLAYER_PAGES.find((p) => p.slug === page)!.label
  const to = (p: (typeof PLAYER_PAGES)[number]) => `/settings/player/${p.slug}${'parts' in p ? `/${p.parts[0].slug}` : ''}`
  // The search (as Explore's): Player's pages first, then the rest of the settings.
  const { data: me } = useMe()
  const { active } = useActiveServer()
  const [query, setQuery] = useState('')
  const searching = query.trim() !== ''
  const found = searching ? searchGroups(playerSearchGroups(Boolean(active?.is_owner), Boolean(me?.is_admin)), query) : []
  const foundPages = found.flatMap((g) => g.sections.flatMap((s) => s.children ?? [s]))
  const search = (className?: string) => (
    <SettingsSearch query={query} onChange={setQuery} onOpen={() => foundPages[0] && navigate(foundPages[0].to)} className={className} />
  )
  // On a phone, one list: Playing's parts in place of Playing (what the search leaves, searching).
  const choices = searching
    ? foundPages.map((s) => ({ value: s.to, label: s.label }))
    : PLAYER_PAGES.flatMap((p) =>
        'parts' in p
          ? p.parts.map((c) => ({ value: `/settings/player/${p.slug}/${c.slug}`, label: `${p.label}: ${c.label}` }))
          : [{ value: `/settings/player/${p.slug}`, label: p.label }],
      )
  return (
    <SettingsSide
      label="Player settings"
      nav={
        <>
          {search('mb-4')}
          {searching && found.length === 0 && <p className="px-3 text-sm text-muted">No settings match.</p>}
          {searching && <SettingsNavGroups groups={found} open={() => true} />}
          {!searching &&
            PLAYER_PAGES.map((p) => (
              <div key={p.slug}>
                <NavLink to={to(p)} className={() => settingsLink({ isActive: p.slug === page })}>
                  {p.label}
                </NavLink>
                {'parts' in p && p.slug === page && (
                  <div className="mb-1 ml-3 mt-0.5 border-l border-border pl-2">
                    {p.parts.map((c) => (
                      <NavLink
                        key={c.slug}
                        to={`/settings/player/${p.slug}/${c.slug}`}
                        className={() => settingsSubLink({ isActive: c.slug === playing })}
                      >
                        {c.label}
                      </NavLink>
                    ))}
                  </div>
                )}
              </div>
            ))}
        </>
      }
      picker={
        <>
          {search()}
          {searching && found.length === 0 && <p className="text-sm text-muted">No settings match.</p>}
          <Select
            label="Player settings"
            value={`/settings/player/${page === 'playing' ? `playing/${playing}` : page}`}
            options={choices.length ? choices : [{ value: `/settings/player/${page}`, label: title }]}
            onChange={(to) => navigate(to)}
          />
        </>
      }
      heading={title}
    >
      {shown && <p className="-mt-2 mb-4 text-sm text-muted">{shown.about}</p>}
      {page === 'playing' && <Playing part={playing} />}
      {page === 'fades' && <Fades />}
      {page === 'radios' && <Radios />}
      {page === 'layout' && <Layout />}
      {page === 'casting' && <CastSettings />}
      {page === 'links' && <SharingSettings />}
      {page === 'shortcuts' && <ShortcutSettings />}
    </SettingsSide>
  )
}

function usePut() {
  const settings = usePlayerSettings()
  const save = useSetPreferences()
  return [settings, (patch: Partial<PlayerSettings>) => save.mutate({ player: { ...settings, ...patch } })] as const
}

const HOLD_LENGTHS: { value: number; label: string }[] = [
  { value: 700, label: '0.7 seconds' },
  { value: 1000, label: '1 second' },
  { value: 1500, label: '1.5 seconds' },
  { value: 2000, label: '2 seconds' },
  { value: 3000, label: '3 seconds' },
]

const HOLDS: { value: PlayerSettings['hold']; label: string }[] = [
  { value: 'next', label: 'Play next' },
  { value: 'queue', label: 'Add to the queue' },
  { value: 'menu', label: 'Open the quick menu' },
  { value: 'artist', label: 'Go to the artist' },
  { value: 'album', label: 'Go to the album' },
]

function Playing({ part }: { part: PlayingPart }) {
  const [settings, put] = usePut()
  const taps: [PlayerSettings['tap'], string, string][] = [
    ['one', '1-tap', "A cover's play button plays it, and its … opens the quick menu (play next, radio, go to the artist…)."],
    ['two', '2-tap', 'A click on a cover or a track opens the quick menu, and the choice is the second tap. No play or … buttons.'],
  ]
  if (part === 'sound')
    return (
      <div className="space-y-6">
        <Quality settings={settings} put={put} />
        <Levelling settings={settings} put={put} />
        <EqualiserCard />
      </div>
    )
  if (part === 'autoplay')
    return (
      <div className="space-y-6">
        <Autoplay settings={settings} put={put} />
        <History settings={settings} put={put} />
      </div>
    )
  return (
    <div className="space-y-6">
      <Card title="Tapping a cover">
        <div role="radiogroup" aria-label="Tapping a cover" className="grid gap-3 sm:grid-cols-2">
          {taps.map(([value, name, about]) => (
            <label
              key={value}
              className={`cursor-pointer rounded-xl border p-3 text-sm ${settings.tap === value ? 'border-accent bg-accent/10' : 'border-border hover:border-muted'}`}
            >
              <span className="flex items-center gap-2 font-semibold">
                <input type="radio" name="tap" value={value} checked={settings.tap === value} onChange={() => put({ tap: value })} />
                {name}
              </span>
              <span className="mt-1.5 block text-muted">{about}</span>
            </label>
          ))}
        </div>
        <p className="mt-3 text-xs text-muted">A right click opens the quick menu either way.</p>
      </Card>
      <Card title="Click and hold">
        <div className="space-y-4 text-sm">
          <div className="flex items-start justify-between gap-4">
            <span className="min-w-0">
              <span id="hold-does" className="block font-medium">
                Holding a track, an album or an artist
              </span>
              <span className="block text-muted">
                With a mouse or a finger, anywhere in Play. A ring fills while you hold, and a note says what it did.
              </span>
            </span>
            <span className="shrink-0">
              <Select<PlayerSettings['hold']>
                labelledBy="hold-does"
                size="sm"
                value={settings.hold}
                options={HOLDS}
                onChange={(hold) => put({ hold })}
              />
            </span>
          </div>
          <div className="flex items-start justify-between gap-4">
            <span className="min-w-0">
              <span id="hold-ms" className="block font-medium">
                How long
              </span>
              <span className="block text-muted">Until a hold does its thing (a click is anything shorter).</span>
            </span>
            <span className="shrink-0">
              <Select<number>
                labelledBy="hold-ms"
                size="sm"
                value={settings.hold_ms}
                options={HOLD_LENGTHS}
                onChange={(hold_ms) => put({ hold_ms })}
              />
            </span>
          </div>
          <div className={`flex items-start justify-between gap-4 ${settings.tap === 'two' ? 'pointer-events-none opacity-50' : ''}`}>
            <span className="min-w-0">
              <span id="hold-swap" className="block font-medium">
                Swap them
              </span>
              <span className="block text-muted">
                A click on a track does what holding does, and holding it plays it. With nothing playing yet, a click still plays.
                {settings.tap === 'two' && ' (Not with 2-tap, where a click opens the menu.)'}
              </span>
            </span>
            <span className="shrink-0">
              <Switch
                on={settings.hold_swap}
                onChange={(hold_swap) => put({ hold_swap })}
                labelledBy="hold-swap"
                disabled={settings.tap === 'two'}
              />
            </span>
          </div>
        </div>
      </Card>
    </div>
  )
}

/** Whether what plays goes into the listening history (and on to scrobbling). */
function History({ settings, put }: { settings: PlayerSettings; put: (patch: Partial<PlayerSettings>) => void }) {
  return (
    <Card title="Listening history">
      <label className="flex items-start gap-3 text-sm">
        <input type="checkbox" checked={settings.history} onChange={(e) => put({ history: e.target.checked })} className="mt-0.5" />
        <span>
          <span className="font-medium">Record what plays</span>
          <span className="block text-muted">
            What you play goes into your listening history, and from there to any scrobbling (ListenBrainz, Last.fm). From a Plex server it
            goes into Plex&rsquo;s history too. Off: nothing played is recorded, for trying things out (a staging build) or listening
            privately. While it&rsquo;s off, the play bar says so.
          </span>
        </span>
      </label>
    </Card>
  )
}

/** What carries on when what you started ends. */
function Autoplay({ settings, put }: { settings: PlayerSettings; put: (patch: Partial<PlayerSettings>) => void }) {
  return (
    <Card title="Autoplay">
      <div className="space-y-4 text-sm">
        <label className="flex items-start gap-3">
          <input type="checkbox" checked={settings.autoplay} onChange={(e) => put({ autoplay: e.target.checked })} className="mt-0.5" />
          <span>
            <span className="font-medium">On</span>
            <span className="block text-muted">
              When what you started ends (an album, a playlist, an artist, a mix), something carries on. Not after tracks you picked one by
              one, nor a radio (it goes on by itself).
            </span>
          </span>
        </label>
        <div className={`flex flex-wrap items-center justify-between gap-3 ${settings.autoplay ? '' : 'pointer-events-none opacity-50'}`}>
          <span>
            <span id="autoplay-albums" className="block font-medium">
              After an album
            </span>
            <span className="block text-muted">Anything else (and an album with none after it): a radio of its last track.</span>
          </span>
          <Segmented
            label="After an album"
            value={settings.autoplay_albums}
            options={[
              ['next', 'Their next album'],
              ['previous', 'The one before'],
              ['radio', 'A radio'],
            ]}
            onChange={(autoplay_albums) => put({ autoplay_albums })}
            size="sm"
          />
        </div>
        <label className={`flex items-start gap-3 ${settings.autoplay ? '' : 'pointer-events-none opacity-50'}`}>
          <input
            type="checkbox"
            checked={settings.autoplay_recent}
            disabled={!settings.autoplay}
            onChange={(e) => put({ autoplay_recent: e.target.checked })}
            className="mt-0.5"
          />
          <span>
            <span className="font-medium">Add to Recently played</span>
            <span className="block text-muted">What autoplay starts goes into Play&rsquo;s Recently played, as what you start does.</span>
          </span>
        </label>
        <p className="text-xs text-muted">The artist&rsquo;s next album is the one released after it (1970&rsquo;s, then 1971&rsquo;s).</p>
      </div>
    </Card>
  )
}

/** How tracks are sent: at home and on mobile data. */
function Quality({ settings, put }: { settings: PlayerSettings; put: (patch: Partial<PlayerSettings>) => void }) {
  return (
    <Card title="Quality">
      <div className="space-y-4 text-sm">
        <p className="text-muted">
          How tracks are sent to you. A file above the quality chosen is converted by Humpback on its way (to AAC, or hi-res to CD quality),
          and so is a format this browser can&rsquo;t play (ALAC in Chrome, DSD, WavPack, APE). Humpback converts each track once, a second
          or two&rsquo;s work, and keeps it for a while; otherwise the file is sent as it is.
        </p>
        {(
          [
            ['quality', 'quality-home', 'On Wi-Fi and wired'],
            ['quality_mobile', 'quality-mobile', 'On mobile data'],
          ] as const
        ).map(([key, id, name]) => (
          <div key={key} className="flex flex-wrap items-center justify-between gap-3">
            <span id={id} className="font-medium">
              {name}
            </span>
            <Select<Quality>
              labelledBy={id}
              size="sm"
              value={settings[key]}
              options={QUALITIES}
              onChange={(value) => put({ [key]: value })}
            />
          </div>
        ))}
        <p className="text-xs text-muted">
          Only some browsers say when they&rsquo;re on mobile data (Chrome on Android does; Safari doesn&rsquo;t). Where one can&rsquo;t
          tell, the first is used.
        </p>
      </div>
    </Card>
  )
}

const DB = (from: number, to: number, sign = true) =>
  Array.from({ length: to - from + 1 }, (_, i) => from + i).map((v) => ({ value: v, label: `${sign && v > 0 ? '+' : ''}${v} dB` }))

/** Loudness levelling (as Plexamp has it), and downmixing to stereo. */
function Levelling({ settings, put }: { settings: PlayerSettings; put: (patch: Partial<PlayerSettings>) => void }) {
  const row = (id: string, name: string, about: string, control: ReactNode, dim = false) => (
    <div className={`flex items-start justify-between gap-4 ${dim ? 'opacity-50' : ''}`}>
      <span className="min-w-0">
        <span id={id} className="block font-medium">
          {name}
        </span>
        <span className="block text-xs text-muted">{about}</span>
      </span>
      <span className="shrink-0">{control}</span>
    </div>
  )
  const on = settings.loudness
  return (
    <Card title="Loudness levelling">
      <div className="space-y-4 text-sm">
        {row(
          'lv-on',
          'Loudness levelling',
          'Every track at the same loudness, from the analysis of it (Humpback’s own for a music folder, Plex’s for a Plex server). An album’s tracks played together keep the album’s levels, so its quiet songs stay quiet.',
          <Switch on={on} onChange={(loudness) => put({ loudness })} labelledBy="lv-on" />,
        )}
        {row(
          'lv-pre',
          'Preamp',
          'How much louder than the reference level (ReplayGain’s −18 LUFS) to play.',
          <Select<number>
            labelledBy="lv-pre"
            size="sm"
            value={settings.preamp_db}
            options={DB(-12, 12)}
            onChange={(preamp_db) => put({ preamp_db })}
          />,
          !on,
        )}
        {row(
          'lv-lim',
          'Limiter',
          'Catches the peaks of a track that’s turned up, so nothing clips.',
          <Switch on={settings.limiter} onChange={(limiter) => put({ limiter })} labelledBy="lv-lim" disabled={!on} />,
          !on,
        )}
        {row(
          'lv-head',
          'Headroom',
          'Without the limiter: turns everything down a little, so the loudest tracks have room before they clip.',
          <Select<number>
            labelledBy="lv-head"
            size="sm"
            value={-settings.headroom_db}
            options={DB(-12, 0)}
            onChange={(v) => put({ headroom_db: -v })}
          />,
          !on || settings.limiter,
        )}
        {row(
          'lv-dsd',
          'DSD gain',
          'Added to DSD files, which are quiet once they’re turned into PCM to play.',
          <Select<number>
            labelledBy="lv-dsd"
            size="sm"
            value={settings.dsd_gain_db}
            options={DB(0, 12)}
            onChange={(dsd_gain_db) => put({ dsd_gain_db })}
          />,
        )}
        {row(
          'lv-down',
          'Downmix to stereo',
          'Multichannel files (5.1 and the like) played as stereo, the centre and the surrounds folded into left and right.',
          <Switch on={settings.downmix} onChange={(downmix) => put({ downmix })} labelledBy="lv-down" />,
        )}
        <p className="text-xs text-muted">
          In Safari, levelling only turns tracks down (so AirPlay keeps working), and on an iPhone or iPad the volume can’t be changed by a
          page at all. Casting plays at the TV’s own level.
        </p>
      </div>
    </Card>
  )
}

/** MOAR! by the artist: from the deep cuts to the favourites (saved a moment after it stops). */
function MoarPick({ settings, put }: { settings: PlayerSettings; put: (patch: Partial<PlayerSettings>) => void }) {
  const [pick, setPick] = useState(settings.moar_pick)
  useEffect(() => {
    if (pick === settings.moar_pick) return
    const t = setTimeout(() => put({ moar_pick: pick }), 400)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pick])
  const byArtist = settings.moar_mode === 'artist'
  return (
    <div className={`mt-4 text-sm ${byArtist ? '' : 'opacity-50'}`}>
      <span className="block font-medium">More by the artist: which tracks</span>
      <span className="mt-2 flex items-center gap-3 text-xs text-muted">
        <span>Deep cuts</span>
        <input
          type="range"
          min={0}
          max={1}
          step={0.01}
          value={pick}
          disabled={!byArtist}
          aria-label="Deep cuts to favourites"
          onChange={(e) => setPick(Number(e.target.value))}
          className="min-w-0 flex-1"
          style={{ '--fill': `${pick * 100}%` } as CSSProperties}
        />
        <span>Favourites</span>
      </span>
      <span className="mt-1 block text-xs text-muted">How popular a track is (Last.fm) and how you’ve rated it, together.</span>
    </div>
  )
}

function Fades() {
  const [settings, put] = usePut()
  const ways: ['skip' | 'fade', string][] = [
    ['skip', 'Skips at once'],
    ['fade', 'Fades'],
  ]
  return (
    <div className="space-y-6">
      <Card title="Between tracks">
        <div className="space-y-4 text-sm">
          <label className="flex items-start gap-3">
            <input type="checkbox" checked={settings.fades} onChange={(e) => put({ fades: e.target.checked })} className="mt-0.5" />
            <span>
              <span className="font-medium">Sweet fades</span>
              <span className="block text-muted">
                Each track fades into the next, overlapping its quiet ending with the next one's quiet intro (from the loudness analysis),
                so the music hardly dips and nothing loud is cut off. Without that analysis it's a plain crossfade. Tracks that follow each
                other on an album stay gapless.
              </span>
            </span>
          </label>
          <div className={`flex flex-wrap items-center gap-3 ${settings.fades ? '' : 'opacity-50'}`}>
            <span className="font-medium">At most</span>
            <FadeLength
              value={settings.fade_seconds}
              min={5}
              max={30}
              label="The longest a fade is"
              disabled={!settings.fades}
              onSave={(fade_seconds) => put({ fade_seconds })}
            />
          </div>
        </div>
      </Card>
      <Card title="When you skip">
        <div className="space-y-4 text-sm">
          {(
            [
              ['A click on Next', 'Previous, and picking a track in the queue, do the same.', 'skip_fade'],
              ['Holding Next down', 'A long press on Next, in the bar or in now playing.', 'hold_fade'],
            ] as const
          ).map(([name, about, key]) => (
            <div key={key} className="flex flex-wrap items-center justify-between gap-3">
              <span>
                <span className="block font-medium">{name}</span>
                <span className="block text-muted">{about}</span>
              </span>
              <Segmented
                label={name}
                value={settings[key] ? 'fade' : 'skip'}
                options={ways}
                onChange={(v) => put({ [key]: v === 'fade' })}
              />
            </div>
          ))}
          <div className={`flex flex-wrap items-center gap-3 ${settings.skip_fade || settings.hold_fade ? '' : 'opacity-50'}`}>
            <span className="font-medium">Its fade takes</span>
            <FadeLength
              value={settings.skip_fade_seconds}
              min={1}
              max={10}
              label="How long a fade when you skip takes"
              disabled={!settings.skip_fade && !settings.hold_fade}
              onSave={(skip_fade_seconds) => put({ skip_fade_seconds })}
            />
            <span className="basis-full text-muted">
              The track playing fades out over this long, and the next one comes in as a sweet fade brings it in.
            </span>
          </div>
        </div>
      </Card>
    </div>
  )
}

function Radios() {
  const [settings, put] = usePut()
  // A music folder has no Plex radios to tune, and only Humpback's own analysis to go by.
  const own = useIsOwn()
  return (
    <div className="space-y-6">
      {!own && (
        <Card title="Radios">
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
              <span>
                <span className="block font-medium">How far Plex's radios roam</span>
                <span className="block text-muted">
                  Degrees of separation from where they start: 1 stays close by, 6 goes far and wide.
                </span>
              </span>
              <Segmented
                label="How far Plex's radios roam"
                value={String(settings.radio_degrees) as '1' | '2' | '3' | '4' | '5' | '6'}
                options={(['1', '2', '3', '4', '5', '6'] as const).map((n) => [n, n])}
                onChange={(n) => put({ radio_degrees: Number(n) })}
              />
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
              <span>
                <span className="block font-medium">Go by Humpback's own analysis (beta)</span>
                <span className="block text-muted">
                  The DJs and stations pick what sounds alike, and what lies between two tracks, from Humpback's own analysis of the sound
                  in place of Plex's. Only for tracks it has analysed; Plex's for the rest.
                </span>
              </span>
              <Switch
                on={settings.own_ears ?? false}
                onChange={(own_ears) => put({ own_ears })}
                label="Go by Humpback's own analysis (beta)"
              />
            </div>
          </div>
        </Card>
      )}
      <Card title="The bridge DJ">
        <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
          <span>
            <span className="block font-medium">Tracks it puts between two of yours</span>
            <span className="block text-muted">
              The fewest for two a little apart, the most for two far apart, on what's playing and on stations. Two that already sound alike
              get none: the queue says they’re already close enough.
            </span>
          </span>
          <span className="flex items-center gap-2">
            <Stepper
              label="The fewest tracks"
              value={settings.bridge_min}
              min={0}
              max={settings.bridge_max}
              onChange={(n) => {
                if (Number.isInteger(n) && n >= 0 && n <= settings.bridge_max) put({ bridge_min: n })
              }}
            />
            <span className="text-muted">to</span>
            <Stepper
              label="The most tracks"
              value={settings.bridge_max}
              min={Math.max(1, settings.bridge_min)}
              max={7}
              onChange={(n) => {
                if (Number.isInteger(n) && n >= Math.max(1, settings.bridge_min) && n <= 7) put({ bridge_max: n })
              }}
            />
          </span>
        </div>
      </Card>
      <Card title="MOAR!">
        <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
          <span className="text-muted">
            One more track, next: one like what's playing (also chosen from its own menu, in the bar). It's extra, so a station or DJ
            carries on as it was: the DJ doesn't play off it.
          </span>
          <Segmented
            label="What MOAR! adds"
            value={settings.moar_mode}
            options={[
              ['artist', 'More by the artist'],
              ['alike', 'Something that sounds like it'],
            ]}
            onChange={(moar_mode) => put({ moar_mode })}
          />
        </div>
        <MoarPick settings={settings} put={put} />
      </Card>
    </div>
  )
}

function Layout() {
  const [settings, put] = usePut()
  const row = (name: string, about: string, control: ReactNode) => (
    <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
      <span>
        <span className="block font-medium">{name}</span>
        <span className="block text-muted">{about}</span>
      </span>
      {control}
    </div>
  )
  return (
    <div className="space-y-6">
      <Card title="Play mode">
        <label className="flex items-start gap-3 text-sm">
          <input type="checkbox" checked={settings.sidebar} onChange={(e) => put({ sidebar: e.target.checked })} className="mt-0.5" />
          <span>
            <span className="font-medium">Sidebar</span>
            <span className="block text-muted">
              Beside the page: your saved sessions, what you've pinned (from the menus of artists, albums, playlists and radios), your
              radios and your playlists.
            </span>
          </span>
        </label>
        <div className="mt-4">
          {row(
            'Artist pictures',
            'How much of the picture an artist’s page shows at first: the usual height, half as tall again, or the whole picture. The button on the picture changes it, and it’s remembered.',
            <Segmented
              label="Artist pictures"
              value={settings.artist_hero}
              options={[
                ['standard', 'Standard'],
                ['large', '1½ times'],
                ['whole', 'Whole'],
              ]}
              onChange={(artist_hero) => put({ artist_hero })}
            />,
          )}
        </div>
      </Card>
      <Card title="Now playing">
        <div className="space-y-4">
          {row(
            'The cover',
            'Which side of the screen it sits on.',
            <Segmented
              label="The cover in now playing"
              value={settings.cover_side}
              options={[
                ['left', 'On the left'],
                ['right', 'On the right'],
              ]}
              onChange={(cover_side) => put({ cover_side })}
            />,
          )}
          {row(
            'The track list',
            'A click on the big cover shows it.',
            <Segmented
              label="The track list"
              value={settings.track_list}
              options={[
                ['flip', 'Turns the cover over'],
                ['fade', 'Fades in'],
              ]}
              onChange={(track_list) => put({ track_list })}
            />,
          )}
          {row(
            'Sound curve (beta)',
            'The progress curve also shows how the track sounds along it: thin bars for soft, wide for heavy; blue for calm, through amber, to red for energetic. Only for tracks Humpback has analysed, and only once the dials have been taught; otherwise the loudness curve as it is.',
            <Switch on={settings.sound_curve ?? false} onChange={(sound_curve) => put({ sound_curve })} label="Sound curve (beta)" />,
          )}
        </div>
      </Card>
      <Card title="The mini player">
        {row(
          'Its size',
          'When you make the bar small (the button at its right end).',
          <Segmented
            label="The mini player's size"
            value={settings.mini_size}
            options={[
              ['s', 'Small'],
              ['m', 'Medium'],
              ['l', 'Large'],
            ]}
            onChange={(mini_size) => put({ mini_size })}
          />,
        )}
      </Card>
    </div>
  )
}

/** The fade length: moved freely, saved when let go. */
function FadeLength({
  value,
  min,
  max,
  label,
  disabled,
  onSave,
}: {
  value: number
  min: number
  max: number
  label: string
  disabled: boolean
  onSave: (seconds: number) => void
}) {
  const [moving, setMoving] = useState<number | null>(null)
  const shown = moving ?? value
  const done = () => {
    if (moving !== null && moving !== value) onSave(moving)
    setMoving(null)
  }
  return (
    <>
      <input
        type="range"
        min={min}
        max={max}
        step={1}
        value={shown}
        disabled={disabled}
        aria-label={label}
        onChange={(e) => setMoving(Number(e.target.value))}
        onPointerUp={done}
        onKeyUp={done}
        onBlur={done}
        className="w-48"
        style={{ '--fill': `${((shown - min) / (max - min)) * 100}%` } as CSSProperties}
      />
      <span className="tabular-nums text-muted">
        {shown} second{shown === 1 ? '' : 's'}
      </span>
    </>
  )
}

/** Settings → Common: what both Play and Explore use: the theme and the look, and where the
 * music is (the music folder, Plex servers), a page each, chosen in the sidebar (as Explore's
 * and Player's are). (Public links and casting are the Player's.) */
export function CommonSettingsPage() {
  const { part } = useParams()
  const navigate = useNavigate()
  const { data: me } = useMe()
  const { active } = useActiveServer()
  const news = Boolean(useMyNews().data?.enabled)
  const pages = commonSections(news)
  const page: CommonPage = COMMON_PAGES.find((p) => p.slug === part)?.slug ?? 'look'
  const title = COMMON_PAGES.find((p) => p.slug === page)!.label
  const [query, setQuery] = useState('')
  const searching = query.trim() !== ''
  const found = searching ? searchGroups(commonSearchGroups(Boolean(active?.is_owner), Boolean(me?.is_admin), news), query) : []
  const foundPages = found.flatMap((g) => g.sections.flatMap((s) => s.children ?? [s]))
  const search = (className?: string) => (
    <SettingsSearch query={query} onChange={setQuery} onOpen={() => foundPages[0] && navigate(foundPages[0].to)} className={className} />
  )
  const choices = (searching ? foundPages : pages).map((s) => ({ value: s.to, label: s.label }))
  return (
    <SettingsSide
      label="Common settings"
      nav={
        <>
          {search('mb-4')}
          {searching && found.length === 0 && <p className="px-3 text-sm text-muted">No settings match.</p>}
          <SettingsNavGroups groups={searching ? found : [{ name: '', sections: pages }]} open={() => true} />
        </>
      }
      picker={
        <>
          {search()}
          {searching && found.length === 0 && <p className="text-sm text-muted">No settings match.</p>}
          <Select
            label="Common settings"
            value={commonTo(page)}
            options={choices.length ? choices : [{ value: commonTo(page), label: title }]}
            onChange={(to) => navigate(to)}
          />
        </>
      }
      heading={title}
    >
      {page === 'look' && <Look />}
      {page === 'music' && <ServersPage />}
      {/* (Only while news is on.) */}
      {page === 'news' && <YourNewsFeedsCard />}
    </SettingsSide>
  )
}

/** Common → Theme and appearance: the theme and the style (this browser's, or the account's),
 * then the accent colour and how it opens on a phone. */
function Look() {
  const me = useMe()
  const save = useSetPreferences()
  const [theme, setChoice, choice] = useTheme()
  const [style] = useStyle()
  const prefs = me.data?.preferences
  return (
    <div className="space-y-4">
      <div className={cardGrid}>
        <Card title="Theme">
          <ThemeOptions about />
          <label className="mt-4 flex items-start gap-2 border-t border-border pt-3 text-sm">
            <input
              type="checkbox"
              className="mt-0.5"
              checked={Boolean(prefs?.theme)}
              onChange={(e) => {
                // The account keeps light or dark: the system's is each device's own.
                if (e.target.checked && choice === 'system') setChoice(theme)
                // (And the style with it: Soft or Pop.)
                save.mutate(e.target.checked ? { theme, style } : { theme: null, style: null })
              }}
            />
            <span>
              <span className="font-medium">Use this theme and style on all your devices</span>
              <span className="block text-xs text-muted">
                Saved to your account, so every device you sign in on follows it (System becomes the theme it shows now). Off: each browser
                keeps its own.
              </span>
            </span>
          </label>
        </Card>
        <FontsCard />
      </div>
      <AppearancePage />
    </div>
  )
}
