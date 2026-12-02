import { useState, type CSSProperties } from 'react'
import { useMe, usePlayerSettings, useSetPreferences, type PlayerSettings } from '../api/hooks'
import { Segmented } from '../components/Segmented'
import { CastSettings } from '../components/CastSettings'
import { SharingSettings } from '../components/SharingSettings'
import { ThemeOptions } from '../components/ThemeOptions'
import { Card } from '../components/ui'
import { useTheme } from '../theme'
import { AppearancePage } from './SettingsPage'
import { ServersPage } from './ServersPage'

/** Settings → Player: how the player behaves (as in the Play mockup's Player tab). Only what
 * the player does so far is here; quality, fades and the rest come with them. */
export function PlayerSettingsPage() {
  const settings = usePlayerSettings()
  const save = useSetPreferences()
  const put = (patch: Partial<PlayerSettings>) => save.mutate({ player: { ...settings, ...patch } })
  const taps: [PlayerSettings['tap'], string, string][] = [
    ['one', '1-tap', "A cover's play button plays it, and its … opens the quick menu (play next, radio, go to the artist…)."],
    ['two', '2-tap', 'A click on a cover or a song opens the quick menu, and the choice is the second tap. No play or … buttons.'],
  ]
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
      <Card title="Play mode">
        <label className="flex items-start gap-3 text-sm">
          <input type="checkbox" checked={settings.sidebar} onChange={(e) => put({ sidebar: e.target.checked })} className="mt-0.5" />
          <span>
            <span className="font-medium">Sidebar</span>
            <span className="block text-muted">
              Beside the page: your saved sessions, what you've pinned (from the menus of artists, albums, playlists and
              radios), your radios and your playlists.
            </span>
          </span>
        </label>
      </Card>
      <Card title="Fades">
        <div className="space-y-4 text-sm">
          <label className="flex items-start gap-3">
            <input type="checkbox" checked={settings.fades} onChange={(e) => put({ fades: e.target.checked })} className="mt-0.5" />
            <span>
              <span className="font-medium">Sweet fades</span>
              <span className="block text-muted">
                Each song fades into the next, overlapping its quiet ending with the next one's quiet intro (from Plex's loudness analysis), so the music hardly dips and
                nothing loud is cut off. Without that analysis it's a plain crossfade. Songs that follow each other on an album stay gapless.
              </span>
            </span>
          </label>
          <div className={`flex flex-wrap items-center gap-3 ${settings.fades ? '' : 'opacity-50'}`}>
            <span className="font-medium">At most</span>
            <FadeLength value={settings.fade_seconds} disabled={!settings.fades} onSave={(fade_seconds) => put({ fade_seconds })} />
          </div>
          <label className="flex items-start gap-3">
            <input type="checkbox" checked={settings.skip_fade} onChange={(e) => put({ skip_fade: e.target.checked })} className="mt-0.5" />
            <span>
              <span className="font-medium">Fade when you skip</span>
              <span className="block text-muted">Next, previous or a song in the queue crossfade over a few seconds, rather than cutting.</span>
            </span>
          </label>
        </div>
      </Card>
      <Card title="Radios">
        <div className="space-y-4">
          <label className="flex items-start gap-3 text-sm">
            <input type="checkbox" checked={settings.autoplay} onChange={(e) => put({ autoplay: e.target.checked })} className="mt-0.5" />
            <span>
              <span className="font-medium">Autoplay</span>
              <span className="block text-muted">When what you started ends (an album, a playlist, songs), a radio of its last song carries on.</span>
            </span>
          </label>
          <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
            <span>
              <span className="block font-medium">How far Plex's radios roam</span>
              <span className="block text-muted">Degrees of separation from where they start: 1 stays close by, 6 goes far and wide.</span>
            </span>
            <Segmented
              label="How far Plex's radios roam"
              value={String(settings.radio_degrees) as '1' | '2' | '3' | '4' | '5' | '6'}
              options={(['1', '2', '3', '4', '5', '6'] as const).map((n) => [n, n])}
              onChange={(n) => put({ radio_degrees: Number(n) })}
            />
          </div>
        </div>
      </Card>
      <Card title="The mini player">
        <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
          <span className="text-muted">Its size, when you make the bar small (the button at the bar's right end).</span>
          <Segmented
            label="The mini player's size"
            value={settings.mini_size}
            options={[
              ['s', 'Small'],
              ['m', 'Medium'],
              ['l', 'Large'],
            ]}
            onChange={(mini_size) => put({ mini_size })}
          />
        </div>
      </Card>
    </div>
  )
}

/** The fade length: moved freely, saved when let go. */
function FadeLength({ value, disabled, onSave }: { value: number; disabled: boolean; onSave: (seconds: number) => void }) {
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
        min={5}
        max={30}
        step={1}
        value={shown}
        disabled={disabled}
        aria-label="The longest a fade is"
        onChange={(e) => setMoving(Number(e.target.value))}
        onPointerUp={done}
        onKeyUp={done}
        onBlur={done}
        className="w-48"
        style={{ '--fill': `${((shown - 5) / 25) * 100}%` } as CSSProperties}
      />
      <span className="tabular-nums text-muted">{shown} seconds</span>
    </>
  )
}

/** Settings → Common: what both Play and Explore use: the theme and the look, and the Plex
 * server. */
export function CommonSettingsPage() {
  const me = useMe()
  const save = useSetPreferences()
  const [theme, setChoice, choice] = useTheme()
  const prefs = me.data?.preferences
  return (
    <div className="space-y-8">
      <section>
        <h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-muted">Theme</h2>
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
          <ThemeOptions />
          <label className="mt-4 flex items-start gap-2 border-t border-border pt-3 text-sm">
            <input
              type="checkbox"
              className="mt-0.5"
              checked={Boolean(prefs?.theme)}
              onChange={(e) => {
                // The account keeps light or dark: the system's is each device's own.
                if (e.target.checked && choice === 'system') setChoice(theme)
                save.mutate({ theme: e.target.checked ? theme : null })
              }}
            />
            <span>
              <span className="font-medium">Use this theme on all your devices</span>
              <span className="block text-xs text-muted">
                Saved to your account, so every device you sign in on follows it (System becomes the theme it shows now).
                Off: each browser keeps its own.
              </span>
            </span>
          </label>
          <label className="mt-3 flex items-start gap-2 border-t border-border pt-3 text-sm">
            <input
              type="checkbox"
              className="mt-0.5"
              checked={prefs?.cover_colours === true}
              onChange={(e) => save.mutate({ cover_colours: e.target.checked })}
            />
            <span>
              <span className="font-medium">Colours from what's playing</span>
              <span className="block text-xs text-muted">
                The whole app takes its colours from the cover that's playing: the accent, and a tint of the background,
                changing slowly from song to song. Pausing keeps them; stopping goes back to your own.
              </span>
            </span>
          </label>
          </Card>
        </div>
      </section>
      <section>
        <h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-muted">Appearance</h2>
        <AppearancePage />
      </section>
      <section>
        <h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-muted">Plex server</h2>
        <ServersPage />
      </section>
      <section>
        <h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-muted">Sharing</h2>
        <SharingSettings />
      </section>
      <CastSettings />
    </div>
  )
}
