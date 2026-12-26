import { useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import { Select } from '../components/Select'
import { QUALITIES, type Quality } from '../player/quality'
import { useDevMode, useMe, usePlayerSettings, useSetPreferences, type PlayerSettings } from '../api/hooks'
import { Segmented } from '../components/Segmented'
import { Switch } from '../components/Switch'
import { EqualiserCard } from '../components/EqualiserCard'
import { ThemeOptions } from '../components/ThemeOptions'
import { FontsCard } from '../components/FontsCard'
import { Button, Card, Columns, FoldChevron, Help, Unfold } from '../components/ui'
import { cardGrid } from '../components/looks'
import { Stepper } from '../components/controls'
import { useStyle, useTheme } from '../theme'
import { IgnoreArticlesCard, LyricsIconsCard, TrackPreviewsCard } from './ProfilePage'
import { AccentCard } from './SettingsPage'
import { WhoseSwitchCard } from '../components/WhoseMusic'

/** Play → Player's parts that share the taps' page: tapping and holding, the sound, and autoplay. */
export type PlayingPart = 'taps' | 'autoplay' | 'sound'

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
  { value: 'menu', label: 'Quick menu' },
  { value: 'artist', label: 'Go to the artist' },
  { value: 'album', label: 'Go to the album' },
]

export function Playing({ part }: { part: PlayingPart }) {
  const [settings, put] = usePut()
  const taps: [PlayerSettings['tap'], string, string][] = [
    ['one', '1-tap', 'A cover’s play button plays it, and its … button opens the quick menu (play next, radio, go to artist…).'],
    ['two', '2-tap', 'Clicking a cover or track opens the quick menu, and a second tap chooses. No play or … buttons.'],
  ]
  if (part === 'sound')
    return (
      <div className="space-y-4">
        <Quality settings={settings} put={put} />
        <EqualiserCard />
        <Levelling settings={settings} put={put} />
      </div>
    )
  if (part === 'autoplay')
    return (
      <Columns
        left={
          <>
            <Autoplay settings={settings} put={put} />
            <History settings={settings} put={put} />
          </>
        }
        right={null}
      />
    )
  return (
    <div className="space-y-4">
      <Card help="Right-clicking always opens the quick menu." title="Tapping a cover">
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
      </Card>
      <Card title="Click and hold">
        <div className="space-y-4 text-sm">
          <div className="flex items-start justify-between gap-4">
            <span className="min-w-0">
              <span id="hold-does" className="block font-medium">
                <Help text="With a mouse or a finger, anywhere in Play. A ring fills while you hold, and a message says what happened.">
                  Holding
                </Help>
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
                <Help text="How long to hold (a shorter press is a click).">How long</Help>
              </span>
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
                <Help
                  text={`Clicking a track does what holding does, and holding plays it. When nothing is playing, a click still plays. ${settings.tap === 'two' && ' (Not with 2-tap, where a click opens the menu.)'}`}
                >
                  Swap them
                </Help>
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
          <span className="font-medium">
            <Help text="What you play is added to your listening history, and from there to any scrobbling (ListenBrainz, Last.fm). When off, nothing is recorded, for testing (a staging build) or listening privately. While it’s off, the play bar shows it.">
              On
            </Help>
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
            <span className="font-medium">
              <Help text="When what you started ends (an album, playlist, artist, or mix), something keeps playing. Not after tracks you chose one by one, or a radio (which keeps playing anyway).">
                On
              </Help>
            </span>
          </span>
        </label>
        <div className={`flex flex-wrap items-center justify-between gap-3 ${settings.autoplay ? '' : 'pointer-events-none opacity-50'}`}>
          <span>
            <span id="autoplay-albums" className="block font-medium">
              <Help text="The artist’s next album is the one released after it (1970's, then 1971's). For anything else, or an album with nothing after it: a radio based on its last track.">
                After an album
              </Help>
            </span>
          </span>
          <Segmented
            label="After an album"
            value={settings.autoplay_albums}
            options={[
              ['next', 'Next album'],
              ['previous', 'Previous album'],
              ['radio', 'Radio'],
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
            <span className="font-medium">
              <Help text="What autoplay starts is added to Play’s Recently played, like what you start yourself.">
                Add to Recently played
              </Help>
            </span>
          </span>
        </label>
      </div>
    </Card>
  )
}

/** How tracks are sent: at home and on mobile data. */
function Quality({ settings, put }: { settings: PlayerSettings; put: (patch: Partial<PlayerSettings>) => void }) {
  return (
    <Card
      help="How tracks are streamed to you. Humpback converts files above this quality (to AAC, or hi-res to CD quality), and formats this browser can’t play (ALAC in Chrome, DSD, WavPack, APE). Each track is converted once, in a second or two, and kept for a while. Other files are sent as they are.\n\nWi-Fi includes wired. Only some browsers report when they’re on mobile data (Chrome on Android does, Safari doesn’t). Where it can’t be detected, Wi-Fi’s quality is used."
      title="Quality"
    >
      <div className="space-y-4 text-sm">
        {(
          [
            ['quality', 'quality-home', 'Wi-Fi'],
            ['quality_mobile', 'quality-mobile', 'Mobile data'],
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
          <Help text={about}>{name}</Help>
        </span>
      </span>
      <span className="shrink-0">{control}</span>
    </div>
  )
  const on = settings.loudness
  return (
    <Card
      title="Loudness levelling"
      help="In Safari, levelling can only lower the volume (so AirPlay keeps working), and on iPhone or iPad web pages can’t change the volume at all. Casting plays at the TV’s own level."
    >
      <div className="space-y-4 text-sm">
        {row(
          'lv-on',
          'Loudness levelling',
          'Every track at the same loudness, based on Humpback’s analysis. Tracks from an album played together keep the album’s levels, so quiet tracks stay quiet.',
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
          'Catches the peaks of boosted tracks, so nothing clips.',
          <Switch on={settings.limiter} onChange={(limiter) => put({ limiter })} labelledBy="lv-lim" disabled={!on} />,
          !on,
        )}
        {row(
          'lv-head',
          'Headroom',
          'Without the limiter: lowers everything slightly, so the loudest tracks have room before they clip.',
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
          'Added to DSD files, which are quiet once converted to PCM for playback.',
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
          'Multichannel files (5.1 and similar) played as stereo, with the centre and surround channels mixed into left and right.',
          <Switch on={settings.downmix} onChange={(downmix) => put({ downmix })} labelledBy="lv-down" />,
        )}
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
      <span className="block font-medium">
        <Help text="Track popularity (Last.fm) and your ratings, combined.">Which tracks</Help>
      </span>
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
    </div>
  )
}

export function Fades() {
  const [settings, put] = usePut()
  const [advanced, setAdvanced] = useState(false)
  // (Between tracks' advanced settings: only in dev mode, see private/dev-mode.md.)
  const dev = useDevMode()
  const ways: ['skip' | 'fade', string][] = [
    ['skip', 'Skips at once'],
    ['fade', 'Fades'],
  ]
  return (
    <Columns
      left={
        <>
          <Card title="Between tracks">
            <div className="space-y-4 text-sm">
              <label className="flex items-start gap-3">
                <input type="checkbox" checked={settings.fades} onChange={(e) => put({ fades: e.target.checked })} className="mt-0.5" />
                <span>
                  <span className="font-medium">
                    <Help text="The next track starts in the quiet ending of the one before, timed by its own quiet intro, so the gap is as small as it can be. Both play at full volume. A quiet ending longer than the most they may overlap (rain, a hum) fades out over that time once the next track’s music comes in. Without the loudness analysis, the next track starts when the last one ends. Tracks in a row from one album stay gapless.">
                      Smooth fades
                    </Help>
                  </span>
                </span>
              </label>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span className="font-medium">
                  <Help text="Spoken intros and outros, like a DJ or the band talking, are skipped, so each track starts and ends with its music. Talk under three seconds, tracks that are mostly talk, and tracks in a row from one album are left as they are. It needs the sound analysis.">
                    Skip talk at the start and end
                  </Help>
                </span>
                <Switch
                  on={settings.skip_talk ?? false}
                  onChange={(skip_talk) => put({ skip_talk })}
                  label="Skip talk at the start and end"
                />
              </div>
              {dev && (
                <Button size="sm" variant="ghost" aria-expanded={advanced} onClick={() => setAdvanced(!advanced)} className="-ml-3">
                  <FoldChevron open={advanced} />
                  Advanced
                </Button>
              )}
              {dev && advanced && (
                <Unfold className="space-y-4">
                  <div className={`flex items-center justify-between gap-3 ${settings.fades ? '' : 'opacity-50'}`}>
                    <span className="shrink-0 font-medium">At most</span>
                    <FadeLength
                      value={settings.fade_seconds}
                      min={5}
                      max={30}
                      label="The longest two tracks overlap"
                      disabled={!settings.fades}
                      onSave={(fade_seconds) => put({ fade_seconds })}
                    />
                  </div>
                  {(
                    [
                      [
                        'fade_end_db',
                        'Quiet ending below',
                        'How much quieter than the rest of a track its ending must be before the next track starts. Lower: the next track starts later.',
                      ],
                      [
                        'fade_start_db',
                        'Quiet intro below',
                        'How much quieter than the rest of a track its intro must be to play under the end of the track before. Lower: less of it overlaps, so voices are less likely to clash.',
                      ],
                    ] as const
                  ).map(([key, name, about]) => (
                    <div key={key} className={`flex items-center justify-between gap-3 ${settings.fades ? '' : 'opacity-50'}`}>
                      <span className="shrink-0 font-medium">
                        <Help text={about}>{name}</Help>
                      </span>
                      <FadeLength
                        value={settings[key]}
                        min={-30}
                        max={-3}
                        label={name}
                        disabled={!settings.fades}
                        unit={(db) => `${db.toString().replace('-', '\u2212')} dB`}
                        onSave={(db) => put({ [key]: db })}
                      />
                    </div>
                  ))}
                  <div className={`flex flex-wrap items-center justify-between gap-3 ${settings.fades ? '' : 'opacity-50'}`}>
                    <span className="font-medium">
                      <Help text="The next track stays silent while the two overlap. When it gets louder than the ending of the track before, it comes in and that track fades out, so you only hear one at a time. Its quiet intro is skipped.">
                        Silent until it takes over
                      </Help>
                    </span>
                    <Switch
                      on={settings.fade_silent_intro ?? false}
                      onChange={(fade_silent_intro) => put({ fade_silent_intro })}
                      label="Silent until it takes over"
                      disabled={!settings.fades}
                    />
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <span className="font-medium">
                      <Help text="A panel over the page shows how loud the tracks playing are now, against the track’s own loudness (the scale the quiet ending and intro are set on) and against full scale. It also says when the next track starts and why, and keeps a log of what the player did, to copy into a bug report.">
                        Show the sound level
                      </Help>
                    </span>
                    <Switch
                      on={settings.sound_level_panel ?? false}
                      onChange={(sound_level_panel) => put({ sound_level_panel })}
                      label="Show the sound level"
                    />
                  </div>
                </Unfold>
              )}
            </div>
          </Card>
          <Card title="When you skip">
            <div className="space-y-4 text-sm">
              {(
                [
                  ['A click on Next', 'Previous, and choosing a track in the queue, work the same way.', 'skip_fade'],
                  ['Holding Next down', 'Long-press Next, in the bar or in Now playing.', 'hold_fade'],
                ] as const
              ).map(([name, about, key]) => (
                <div key={key} className="flex flex-wrap items-center justify-between gap-3">
                  <span>
                    <span className="block font-medium">
                      <Help text={about}>{name}</Help>
                    </span>
                  </span>
                  <Segmented
                    label={name}
                    value={settings[key] ? 'fade' : 'skip'}
                    options={ways}
                    onChange={(v) => put({ [key]: v === 'fade' })}
                  />
                </div>
              ))}
              <div className={`flex items-center justify-between gap-3 ${settings.skip_fade || settings.hold_fade ? '' : 'opacity-50'}`}>
                <span className="shrink-0 font-medium">
                  <Help text="The current track fades out over this time, and the next one fades in.">Fade length</Help>
                </span>
                <FadeLength
                  value={settings.skip_fade_seconds}
                  min={1}
                  max={10}
                  label="Fade length when skipping"
                  disabled={!settings.skip_fade && !settings.hold_fade}
                  onSave={(skip_fade_seconds) => put({ skip_fade_seconds })}
                />
              </div>
            </div>
          </Card>
        </>
      }
      right={null}
    />
  )
}

export function Radios() {
  const [settings, put] = usePut()
  return (
    <div className="space-y-4">
      <Columns
        left={null}
        right={
          <Card title="The Roadie">
            <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
              <span>
                <span className="block font-medium">
                  <Help text="Fewest for tracks that are a little apart, most for tracks far apart, on what’s playing and on stations. Tracks that already sound alike get none: the queue shows they’re already close enough.">
                    Tracks added
                  </Help>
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
        }
      />
      <div className={cardGrid}>
        <Card
          help="Adds one more track next, similar to what’s playing (also available from its own menu in the bar). It’s an extra, so the station or DJ carries on as before and doesn’t continue from it."
          title="MOAR!"
        >
          <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
            <Segmented
              label="What MOAR! adds"
              value={settings.moar_mode}
              options={[
                ['artist', 'By the artist'],
                ['alike', 'Sounds alike'],
              ]}
              onChange={(moar_mode) => put({ moar_mode })}
            />
          </div>
          <MoarPick settings={settings} put={put} />
        </Card>
      </div>
    </div>
  )
}

export function PlayLayout() {
  const [settings, put] = usePut()
  const row = (name: string, about: string, control: ReactNode) => (
    <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
      <span>
        <span className="block font-medium">
          <Help text={about}>{name}</Help>
        </span>
      </span>
      {control}
    </div>
  )
  return (
    <Columns
      left={
        <>
          <Card title="Play mode">
            <label className="flex items-start gap-3 text-sm">
              <input type="checkbox" checked={settings.sidebar} onChange={(e) => put({ sidebar: e.target.checked })} className="mt-0.5" />
              <span>
                <span className="font-medium">
                  <Help text="Next to the page: your saved sessions, what you’ve pinned (from the menus of artists, albums, playlists, and radios), your radios, and your playlists.">
                    Sidebar
                  </Help>
                </span>
              </span>
            </label>
          </Card>
          <Card title="Artist header">
            <div className="space-y-4">
              {row(
                'Artist pictures',
                'How much of the picture an artist’s page shows at first: standard height, one and a half times as tall, or the whole picture. The button on the picture changes it, and your choice is remembered.',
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
              {row(
                'The logo',
                'The size of the artist’s logo on the picture.',
                <Segmented
                  label="The logo’s size"
                  value={settings.artist_logo ?? 'standard'}
                  options={[
                    ['small', 'Small'],
                    ['standard', 'Standard'],
                    ['large', 'Large'],
                  ]}
                  onChange={(artist_logo) => put({ artist_logo })}
                />,
              )}
              {row(
                'Hide round picture',
                'Hides the round artist picture on their page when the header has a picture. Their logo is on it, or their name when there’s no logo.',
                <Switch
                  on={settings.hide_artist_picture ?? false}
                  onChange={(hide_artist_picture) => put({ hide_artist_picture })}
                  label="Hide round picture"
                />,
              )}
            </div>
          </Card>
          <Card title="Now playing">
            <div className="space-y-4">
              {row(
                'The cover',
                'Which side of the screen it’s on.',
                <Segmented
                  label="The cover"
                  value={settings.cover_side}
                  options={[
                    ['left', 'Left'],
                    ['right', 'Right'],
                  ]}
                  onChange={(cover_side) => put({ cover_side })}
                />,
              )}
              {row(
                'The track list',
                'Click the large cover to show it.',
                <Segmented
                  label="The track list"
                  value={settings.track_list}
                  options={[
                    ['flip', 'Flips over'],
                    ['fade', 'Fades in'],
                  ]}
                  onChange={(track_list) => put({ track_list })}
                />,
              )}
              {row(
                'Sound curve (beta)',
                'The progress curve also shows what the track sounds like: thin bars for soft, wide for heavy, and green for calm through amber to red for energetic. Only for tracks Humpback has analysed. Other tracks use the standard loudness curve.',
                <Switch on={settings.sound_curve ?? false} onChange={(sound_curve) => put({ sound_curve })} label="Sound curve (beta)" />,
              )}
            </div>
          </Card>
        </>
      }
      right={
        <>
          <Card title="The mini player">
            {row(
              'Size',
              'When you minimise the bar (the button at its right end).',
              <Segmented
                label="The mini player’s size"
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
          <WhoseSwitchCard />
          <LyricsIconsCard />
          <TrackPreviewsCard />
          <IgnoreArticlesCard />
        </>
      }
    />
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
  unit = (n) => `${n} second${n === 1 ? '' : 's'}`,
}: {
  value: number
  min: number
  max: number
  label: string
  disabled: boolean
  onSave: (value: number) => void
  /** How the value reads beside it (seconds unless said). */
  unit?: (value: number) => string
}) {
  const [moving, setMoving] = useState<number | null>(null)
  const shown = moving ?? value
  const done = () => {
    if (moving !== null && moving !== value) onSave(moving)
    setMoving(null)
  }
  // (On the row's right, as its switches and menus are; the value a set width beside it, so the
  // sliders of a card end in line. In a narrow card the slider gives way: the row stays one line.)
  return (
    <span className="flex min-w-0 items-center gap-2">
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
        className="w-40 min-w-0 shrink"
        style={{ '--fill': `${((shown - min) / (max - min)) * 100}%` } as CSSProperties}
      />
      <span className="w-20 shrink-0 tabular-nums text-muted">{unit(shown)}</span>
    </span>
  )
}

/** You → Appearance: the theme and the style (this browser's, or the account's) and the fonts,
 * beside the accent colour. */
export function Appearance() {
  const me = useMe()
  const save = useSetPreferences()
  const [, setChoice, choice, theme] = useTheme()
  const [style] = useStyle()
  const prefs = me.data?.preferences
  return (
    <div className="space-y-4">
      <Columns
        left={
          <Card title="Theme">
            <ThemeOptions about />
            <label className="mt-4 flex items-start gap-2 border-t border-border pt-3 text-sm">
              <input
                type="checkbox"
                className="mt-0.5"
                checked={Boolean(prefs?.theme)}
                onChange={(e) => {
                  // The account keeps a theme: the system's is each device's own.
                  if (e.target.checked && choice === 'system') setChoice(theme)
                  // (And the style with it: Soft or Pop.)
                  save.mutate(e.target.checked ? { theme, style } : { theme: null, style: null })
                }}
              />
              <span>
                <span className="font-medium">
                  <Help text="Saved to your account, so every device you sign in on uses it (System becomes the theme currently shown). When off, each browser keeps its own.">
                    Same on all devices
                  </Help>
                </span>
              </span>
            </label>
          </Card>
        }
        right={<AccentCard />}
      />
      <FontsCard />
    </div>
  )
}
