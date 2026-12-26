import { Suspense, useEffect, useRef, useState, type MouseEvent } from 'react'
import { Navigate, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { DEFAULT_PLAYER, useDevMode, useLogout, useMe, usePlayerSettings } from '../api/hooks'
import { useOnline } from '../online'
import { InstallPrompt } from './InstallPrompt'
import { UpdateBanner } from './UpdateBanner'
import { applyAppColours } from '../accent'
import { applyPointers } from '../pointers'
import { usePlayingColour } from '../player/coverColour'
import { DevMenu } from './DevMenu'
import { SoundLevelPanel } from './SoundLevelPanel'
import { goBack, setAnalysed, setFades, setLevelling, setPlayerOptions, stop, usePlayer } from '../player/engine'
import { useAnalysed } from '../api/sonic'
import { setQuality } from '../player/quality'
import { useGuestDjSetting } from '../player/guestDjSetting'
import { serveTvWindow } from '../player/tv'
import { glows, useStyle, useTheme } from '../theme'
import { setOwnThemes } from '../themes/styles'
import { usePhone, useReducedMotion, useRoomForBackgrounds } from '../motion'
import { CoverBackground } from './CoverBackground'
import { ThemeBackdrop } from './ThemeBackdrop'
import { ThemeMenu } from './ThemeMenu'
import { ServerStatsButton } from './ServerStatsButton'
import { AppNavButtons, SwipeArrow } from './AppNav'
import { HeaderWhoseMusic } from './WhoseMusic'
import { HeaderSearch } from './HeaderSearch'
import { frameGlass, iconButton, modeKnob, modeTrack, modeWord, NAV_ON, navClass, navMenuItem, navMenuPanel } from './looks'
import { MarkedNav } from './MarkedNav'
import { followLine, setLineLibrary } from '../player/commands'
import { followChosen } from '../player/playingOn'
import { PageEnter } from './PageEnter'
import { usePageKey } from '../reload'
import { FIN_WAVE, WAVE_MS } from '../brand'
import { Loader, Mark, Wordmark } from './Mark'
import { Avatar, Button, Spinner } from './ui'
import { useAppTime } from '../appTime'
import { NotificationBell } from './NotificationBell'
import { AchievementCelebration } from './Achievements'
import { NowPlayingBar } from './NowPlayingBar'
import { Shortcuts } from './Shortcuts'
import { PlaySidebar } from './PlaySidebar'
import { RememberPlays } from './RememberPlays'
import { LookUpLyrics } from './AboutLyrics'
import { useActiveLibrary } from '../api/library'
import { QuickMenu } from './QuickMenu'
import { GetStarted } from './GetStarted'
import { applyFonts } from '../fonts'
import { ImportWizard } from './ImportWizard'
import { TourHost, TourOffer } from './Tour'
import { useCastSettings } from '../api/cast'
import { initCast, stopCasting } from '../player/cast'
import { Karaoke, TvKaraokeFeed } from './karaoke/Karaoke'
import { NowPlaying } from './NowPlaying'
import { InfoSide } from './InfoPanel'
import { QueueSide } from './QueuePanel'
import { Tooltip } from './Tooltip'
import { setHolding } from '../player/quickMenu'
import { closeNowPlaying } from '../player/nowPlaying'
import { enterPlay, explorePath, leavePlay, switchMode, usePlayMode } from '../player/mode'

type NavItem = { to: string; label: string; end?: boolean; match?: string }
type NavGroup = { label: string; items: NavItem[] }

/** Play mode's own nav (its albums and artists are the library's pages, shown in Play): two of
 * them menus, opening right under them as the pointer comes onto them (a click goes to the
 * first page in it). */
const PLAY_NAV: (NavItem | NavGroup)[] = [
  { to: '/play', label: 'Home', end: true },
  {
    label: 'Library',
    items: [
      { to: '/library/artists', label: 'Artists', end: true },
      { to: '/library/albums', label: 'Albums', end: true },
      { to: '/play/tracks', label: 'Tracks' },
    ],
  },
  {
    label: 'Mixes',
    items: [
      { to: '/play/radios', label: 'Radios' },
      { to: '/library/playlists', label: 'Playlists' },
      { to: '/library/collections', label: 'Collections' },
      { to: '/play/share', label: 'Share' },
    ],
  },
  { to: '/play/games', label: 'Games' },
  { to: '/settings/play', label: 'Settings', match: '/settings' },
]

const NAV: NavItem[] = [
  { to: '/', label: 'Home', end: true },
  { to: '/library', label: 'Library' },
  { to: '/history', label: 'History' },
  { to: '/gigs', label: 'Gigs' },
  { to: '/settings', label: 'Settings' },
]

/** The flipper waves once (on clicking the logo), unless the user prefers less motion. */
function waveFin(link: HTMLElement) {
  if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
  link.querySelector('.mark-fin')?.animate?.(FIN_WAVE, { duration: WAVE_MS, easing: 'ease-in-out' })
}

/** Full-page loading state using the animated brand loader. */
function PageLoader() {
  return (
    <div className="flex min-h-dvh items-center justify-center" role="status" aria-label="Loading">
      <Loader className="size-24" />
    </div>
  )
}

/** Back to what played before what's playing was started (a radio tapped by mistake, say),
 * where it was: shown once there's something to go back to. */
function GoBack() {
  const { previous } = usePlayer()
  if (!previous) return null
  const what = previous.label ? `Back to ${previous.label}` : 'Back to what was playing'
  return (
    <Tooltip content={`${what}, where it was`}>
      <button type="button" aria-label={what} onClick={() => void goBack()} className={`shrink-0 ${iconButton}`}>
        <svg
          viewBox="0 0 24 24"
          className="size-5"
          fill="none"
          stroke="currentColor"
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d="M9 14 4 9l5-5" />
          <path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11" />
        </svg>
      </button>
    </Tooltip>
  )
}

/** Shell for signed-in pages; redirects to /login when signed out. */
/** The mode switch, an on/off switch: Explore off, Play on (desktop only, as Play is). A click
 * anywhere on it switches; the knob slides over at once, and the page follows. */
function ModeSwitch({ play }: { play: boolean }) {
  const navigate = useNavigate()
  // Where it's going, until it's there (the page fades out first: switchMode): kept with the
  // mode it left, and forgotten once the mode changes (however it changed).
  const [going, setGoing] = useState<{ from: boolean; to: boolean } | null>(null)
  if (going && going.from !== play) setGoing(null)
  const on = going && going.from === play ? going.to : play
  const toggle = () => {
    if (going) return // (already on its way)
    const toPlay = !play
    setGoing({ from: play, to: toPlay })
    switchMode(() => {
      if (toPlay) return navigate(enterPlay())
      leavePlay()
      navigate(explorePath())
    })
  }
  return (
    <Tooltip content={on ? 'Back to Explore: the rest of the app' : 'Play: the player'}>
      <button
        type="button"
        role="switch"
        aria-checked={on}
        aria-label="Play mode"
        onClick={toggle}
        data-tour="mode"
        className={`hidden md:grid ${modeTrack()}`}
      >
        <span aria-hidden className={modeKnob(on)} />
        <span aria-hidden className={modeWord(!on)}>
          Explore
        </span>
        <span aria-hidden className={modeWord(on)}>
          Play
        </span>
      </button>
    </Tooltip>
  )
}

export function Layout() {
  const { data: me, isPending, isError, refetch, isRefetching } = useMe()
  const play = usePlayMode()
  const phone = usePhone()
  // (A reload draws the page afresh: see reload.ts.)
  const pageKey = usePageKey()
  // The part of the app you're in: the header's pages (and Play's own, under /play).
  const parts = useLocation().pathname.split('/')
  const section = parts[1] === 'play' ? `play/${parts[2] ?? ''}` : parts[1]
  const playerSettings = usePlayerSettings()
  const { active } = useActiveLibrary()
  // The engine knows whether the sound analysis is there (a station says so as it starts).
  const analysed = useAnalysed(active?.id)
  useEffect(() => setAnalysed(analysed), [analysed])
  // The line to the server: this is a player your others can choose and tell what to do, and
  // it hears about them (player/commands.ts).
  useEffect(() => followLine(), [])
  useEffect(() => setLineLibrary(active?.id ?? null), [active?.id])
  // Controlling another of your players: let go of it as it closes, or as something starts
  // here; a word when it couldn't do as told (player/playingOn.ts).
  useEffect(() => followChosen(), [])
  const dev = useDevMode()
  // The engine follows the fade settings.
  useEffect(
    () =>
      setFades({
        on: playerSettings.fades,
        // (Outside dev mode, the advanced ones as they're set by default: theirs are kept.)
        seconds: dev ? playerSettings.fade_seconds : DEFAULT_PLAYER.fade_seconds,
        quietEnd: dev ? playerSettings.fade_end_db : DEFAULT_PLAYER.fade_end_db,
        quietStart: dev ? playerSettings.fade_start_db : DEFAULT_PLAYER.fade_start_db,
        silentIntro: dev ? playerSettings.fade_silent_intro : DEFAULT_PLAYER.fade_silent_intro,
        onSkip: playerSettings.skip_fade,
        onHold: playerSettings.hold_fade,
        skipSeconds: playerSettings.skip_fade_seconds,
        skipTalk: playerSettings.skip_talk,
      }),
    [
      dev,
      playerSettings.fades,
      playerSettings.fade_seconds,
      playerSettings.fade_end_db,
      playerSettings.fade_start_db,
      playerSettings.fade_silent_intro,
      playerSettings.skip_fade,
      playerSettings.hold_fade,
      playerSettings.skip_fade_seconds,
      playerSettings.skip_talk,
    ],
  )
  // The engine follows the levelling chosen (and downmixing).
  const { loudness, preamp_db, limiter, dsd_gain_db, headroom_db, downmix } = playerSettings
  useEffect(
    () => setLevelling({ on: loudness, preamp: preamp_db, limiter, dsd: dsd_gain_db, headroom: headroom_db, downmix }),
    [loudness, preamp_db, limiter, dsd_gain_db, headroom_db, downmix],
  )
  // The engine follows the quality chosen (for Wi-Fi and wired, and for mobile data).
  useEffect(
    () => setQuality({ home: playerSettings.quality, mobile: playerSettings.quality_mobile }),
    [playerSettings.quality, playerSettings.quality_mobile],
  )
  // A TV window, if one is opened, follows what plays here.
  useEffect(serveTvWindow, [])
  // Play's pointers that say what a click does (index.css); not in 2-tap mode.
  const pointers = play && playerSettings.tap !== 'two'
  useEffect(() => {
    if (pointers) document.documentElement.dataset.pointers = ''
    else delete document.documentElement.dataset.pointers
  }, [pointers])
  // The engine follows the player's settings (autoplay).
  useEffect(
    () =>
      setPlayerOptions({
        autoplay: playerSettings.autoplay,
        albums: playerSettings.autoplay_albums,
      }),
    [playerSettings.autoplay, playerSettings.autoplay_albums],
  )
  // The engine follows the DJ chosen for what plays (kept for the person).
  useGuestDjSetting()
  // Casting (in Chrome): ready once we know whose receiver it is.
  const cast = useCastSettings(Boolean(me))
  const appId = cast.data?.app_id ?? null
  useEffect(() => {
    if (cast.isSuccess) void initCast(appId)
  }, [cast.isSuccess, appId])
  const online = useOnline()
  const location = useLocation()
  const navigate = useNavigate()
  // Play's click and hold (Settings → Play). Swapping needs 1-tap (in 2-tap a click opens
  // the menu).
  const { hold, hold_ms: ms, hold_swap: swap, tap } = playerSettings
  useEffect(() => {
    setHolding(
      play
        ? {
            action: hold,
            swap: swap && tap !== 'two',
            ms,
            go: (to) => {
              closeNowPlaying()
              void navigate(to)
            },
          }
        : null,
    )
    return () => setHolding(null)
  }, [play, hold, ms, swap, tap, navigate])
  const logout = useLogout()
  const [theme, setTheme, , themeName] = useTheme()
  const room = useRoomForBackgrounds()
  const reduced = useReducedMotion()
  const background = me?.preferences?.background
  // The blur behind the page's content, when there are covers behind it.
  const blurred = room && (background?.mode ?? 'off') !== 'off'
  // (Covers show only with room, and not when the system asks for less motion.)
  const coversShown = blurred && !reduced
  useEffect(() => {
    document.documentElement.style.setProperty('--page-blur', `${background?.blur ?? 0}px`)
  }, [background?.blur])
  // The user's accent colour, worked out for the current theme; or the main colour of the
  // cover playing ("Current track", as "Colours from what's playing" was before).
  const chosenAccent = me?.preferences?.accent ?? null
  const fromTrack = chosenAccent === 'track' || (chosenAccent === null && me?.preferences?.cover_colours === true)
  const accent = fromTrack ? null : chosenAccent
  const cover = usePlayingColour(fromTrack)
  useEffect(() => {
    applyAppColours(accent, cover, theme)
    // (Play's pointers are drawn in them.)
    applyPointers()
  }, [accent, cover, theme])
  // Fonts of their own choosing (Settings → You → Appearance).
  const fonts = me?.preferences?.fonts
  useEffect(() => applyFonts(fonts), [fonts])
  useAppTime(Boolean(me))
  // A theme saved to the account wins over this browser's own choice.
  const savedTheme = me?.preferences?.theme ?? null
  useEffect(() => {
    if (savedTheme) setTheme(savedTheme)
  }, [savedTheme, setTheme])
  // The person's own themes (checked again as they arrive), then the style, kept with the theme.
  const savedThemes = me?.preferences?.themes
  useEffect(() => {
    if (savedThemes) setOwnThemes(savedThemes)
  }, [savedThemes])
  const [styleId, setStyle] = useStyle()
  const savedStyle = me?.preferences?.style ?? null
  useEffect(() => {
    if (savedStyle) setStyle(savedStyle)
  }, [savedStyle, setStyle])

  if (isPending) {
    return <PageLoader />
  }
  // Couldn't ask the server (offline, or it's down): that's not the same as signed out.
  if (isError && me === undefined) {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center gap-4 p-6 text-center">
        <Mark className="size-12" />
        <h1 className="font-display text-xl font-bold">{online ? 'Humpback can’t be reached' : 'You’re offline'}</h1>
        <p className="max-w-sm text-sm text-muted">
          {online
            ? 'The server is not answering right now. Check that it is running, then try again.'
            : 'Humpback needs a connection to your server. It will work again as soon as you are back online.'}
        </p>
        <Button onClick={() => void refetch()} busy={isRefetching}>
          Try again
        </Button>
      </div>
    )
  }
  if (!me) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  // On a phone the app opens on Rate (a preference). Only the page the app was opened on
  // (React Router's "default" location) is redirected, so Home stays reachable.
  if (
    location.key === 'default' &&
    location.pathname === '/' &&
    (me.preferences?.phone_start ?? 'rate') === 'rate' &&
    window.matchMedia?.('(max-width: 767px)').matches
  ) {
    return <Navigate to="/library/rate" replace />
  }

  const nav = play ? PLAY_NAV : NAV

  // On a phone, Rate and Guess the intro take the whole screen (no header or tab bar); they
  // have their own close button.
  const focus = location.pathname === '/library/rate' || location.pathname === '/play/games/intro'
  // Play: every page the whole width, but Settings (at the left, as wide as in Explore).
  const settingsPage = location.pathname.startsWith('/settings')
  const phoneHidden = focus ? 'max-md:hidden' : ''
  return (
    <div className="flex min-h-dvh flex-col">
      {/* (Dark and Light's glow, unless the covers are behind the page instead.) */}
      {glows(themeName) && !coversShown && (
        <ThemeBackdrop
          theme={theme}
          styleId={styleId}
          settings={{
            style: me.preferences?.backdrop,
            moves: me.preferences?.backdrop_moves,
            strength: me.preferences?.backdrop_strength,
            speed: me.preferences?.backdrop_speed,
          }}
        />
      )}
      <CoverBackground theme={theme} settings={me.preferences?.background} speed={me.preferences?.backdrop_speed} />
      <header className={`pop-header sticky top-0 z-30 border-b border-border ${frameGlass} pt-[env(safe-area-inset-top)] ${phoneHidden}`}>
        {/* (The whole width in both modes, as in the mockup: the logo at the left, the menus at the right.) */}
        <div className="flex h-14 items-center gap-6 px-4">
          {/* (The same in both modes: it stays put as the mode changes; only the nav fades.) */}
          {/* (2px down, so the word sits on the same line as the nav's text.) */}
          <NavLink
            to={play ? '/play' : '/'}
            aria-label={play ? 'Play: home' : 'Humpback home'}
            className="translate-y-0.5"
            onClick={(e) => waveFin(e.currentTarget)}
          >
            {/* (Its mark alone on a phone: the icons need the room.) */}
            {phone ? <Mark className="size-8" /> : <Wordmark />}
          </NavLink>
          <MarkedNav
            key={play ? 'play' : 'explore'}
            at={location.pathname}
            look={NAV_ON}
            className="mode-fade mode-in hidden shrink-0 gap-1 md:flex"
            label={play ? 'Play' : 'Main'}
          >
            {nav.map((item) =>
              'items' in item ? (
                <NavMenu key={item.label} group={item} navClass={navClass} />
              ) : (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    navClass({ isActive: isActive || Boolean(item.match && location.pathname.startsWith(item.match)) })
                  }
                >
                  {item.label}
                </NavLink>
              ),
            )}
            {/* (Which library: beside the pages, as it's what they show; not by the search.) */}
            {!phone && <HeaderWhoseMusic />}
          </MarkedNav>
          {/* (The search takes what room there is, up to a point.) */}
          <div className="ml-auto flex min-w-0 flex-1 items-center justify-end gap-2">
            {play && <GoBack />}
            {/* (In the desktop app: back, forward and reload, as a browser has them; by the search.) */}
            <AppNavButtons />
            {phone && <HeaderWhoseMusic compact />}
            <HeaderSearch />
            <ModeSwitch play={play} />
            {/* (Only in dev mode: see private/dev-mode.md.) */}
            <DevMenu />
            <ThemeMenu />
            <ServerStatsButton />
            <NotificationBell isAdmin={me.is_admin} />
            {/* (The demo has no one to be, nor to sign out.) */}
            {import.meta.env.MODE !== 'demo' && (
              <>
                <NavLink to="/settings/you/profile" aria-label="Your profile" className="rounded-full focus-visible:outline-2">
                  <Avatar url={me.thumb_url} name={me.username} />
                </NavLink>
                <button
                  type="button"
                  aria-label="Sign out"
                  title="Sign out"
                  className={iconButton}
                  onClick={() => {
                    // (The music ends first: signed out, it would play on without your sound settings.)
                    stop()
                    stopCasting()
                    logout.mutate(undefined, { onSuccess: () => navigate('/login?local') })
                  }}
                >
                  <svg
                    viewBox="0 0 24 24"
                    className="size-5"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.8"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden
                  >
                    <path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3" />
                    <path d="M10 17l-5-5 5-5" />
                    <path d="M5 12h11" />
                  </svg>
                </button>
              </>
            )}
          </div>
        </div>
      </header>

      {/* Everything under the header, over the blur (when there is one). */}
      <div className="relative flex flex-1 flex-col">
        {blurred && (
          // Behind the content, over the covers, from the header to the bottom of the page: past
          // the content's sides on wide windows (the fade happens outside the cards), within them
          // on narrower ones (nothing to scroll).
          <div
            aria-hidden
            className={`page-blur pointer-events-none absolute inset-y-0 left-1/2 -z-[5] w-full -translate-x-1/2 ${play ? '' : 'max-w-6xl xl:max-w-[80rem]'}`}
          />
        )}
        <InstallPrompt />
        <UpdateBanner />
        {!online && (
          <div role="status" className="border-b border-warn/40 bg-warn/10 px-4 py-2 text-center text-xs text-warn">
            You’re offline. What’s on screen may be out of date, and changes can’t be saved until you’re back online.
          </div>
        )}
        {/* (Clipped at the sides: a panel slides in from beyond the window's edge.) */}
        <div className="flex flex-1 overflow-x-clip">
          {play && playerSettings.sidebar && (
            // (A row, so the sidebar's room is as tall as the page: it stays at the top as you scroll.)
            <div className="mode-fade mode-in flex shrink-0">
              <PlaySidebar />
            </div>
          )}
          {/* The page's whole width (a wide Stage spreads to it): between the sidebar and the panels. */}
          <div data-page-area className="flex min-w-0 flex-1">
            <main
              key={play ? 'play' : 'explore'}
              className={`mode-fade mode-in mx-auto w-full min-w-0 flex-1 px-4 py-6 md:pb-6 ${play ? (settingsPage ? 'ml-0 max-w-6xl md:px-6' : 'max-w-none md:px-6') : 'max-w-6xl'} ${
                focus ? 'max-md:pb-[calc(env(safe-area-inset-bottom)+1rem)] max-md:pt-[calc(env(safe-area-inset-top)+0.5rem)]' : 'pb-24'
              }`}
            >
              {/* (A page that's still being fetched: see lazyPages.) */}
              <Suspense
                key={pageKey}
                fallback={
                  <div className="flex justify-center py-24">
                    <Spinner large />
                  </div>
                }
              >
                {/* (A new part of the app comes in as you move to it; a part's own tabs and
                    menus bring in their pages themselves.) */}
                <PageEnter at={section}>
                  <Outlet />
                </PageEnter>
              </Suspense>
            </main>
          </div>
          <QueueSide />
          <InfoSide />
        </div>
        <Shortcuts />
        <SwipeArrow />
        {active && <RememberPlays libraryId={active.id} />}
        <LookUpLyrics />
        <NowPlayingBar />
        <SoundLevelPanel />
        <QuickMenu />
        <GetStarted />
        <ImportWizard />
        {import.meta.env.MODE !== 'demo' && <TourOffer />}
        <TourHost />
        <NowPlaying />
        <Karaoke />
        <TvKaraokeFeed />
      </div>
      <AchievementCelebration enabled={me.preferences?.achievements !== false} />

      {/* Mobile bottom navigation */}
      <nav
        className={`pop-bar fixed inset-x-0 bottom-0 z-10 grid grid-cols-5 border-t border-border bg-bg/80 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden ${phoneHidden}`}
        aria-label="Main"
      >
        {NAV.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) =>
              `truncate px-0.5 py-3 text-center text-[10px] font-medium ${isActive ? 'text-accent' : 'text-muted'}`
            }
          >
            {item.label}
          </NavLink>
        ))}
      </nav>
    </div>
  )
}

/** One of Play's nav menus: its name (a click: its first page; lit when one of its pages is
 * open), its pages right under it while the pointer's on it (or a key's moved into it). A
 * finger has nothing to hover with: its first tap on the name opens the menu (a second goes
 * to the first page), a tap elsewhere closes it. */
function NavMenu({ group, navClass }: { group: NavGroup; navClass: (s: { isActive: boolean }) => string }) {
  const { pathname } = useLocation()
  // (An album's or an artist's own page counts too: it's in the library.)
  const here = group.items.some((x) => pathname === x.to || pathname.startsWith(`${x.to}/`))
  const [open, setOpen] = useState(false)
  // Shut after a click on one of its pages (or its name), even with the pointer still on it and
  // the page's link focused (Chrome focuses a clicked link; the menu shows while it has focus),
  // until the pointer or the focus leaves it.
  const [shut, setShut] = useState(false)
  const close = (e: MouseEvent<HTMLElement>) => {
    setOpen(false)
    setShut(true)
    // (A click, not Enter on a key: the focus needn't stay.)
    if (e.detail > 0) e.currentTarget.blur()
  }
  const byFinger = useRef(false)
  const box = useRef<HTMLDivElement>(null)
  const [shownAt, setShownAt] = useState(pathname)
  if (shownAt !== pathname) {
    // (Another page: the menu has done its work.)
    setShownAt(pathname)
    setOpen(false)
  }
  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false)
    }
    const key = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('pointerdown', away, true)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('pointerdown', away, true)
      document.removeEventListener('keydown', key)
    }
  }, [open])
  return (
    <div
      ref={box}
      className="group/menu relative"
      onMouseLeave={() => setShut(false)}
      // (Focus moving on to something else; not the blur after a click, which goes nowhere.)
      onBlur={(e) => e.relatedTarget && !box.current?.contains(e.relatedTarget as Node) && setShut(false)}
    >
      <NavLink
        to={group.items[0].to}
        aria-haspopup="true"
        aria-expanded={open || undefined}
        className={`block ${navClass({ isActive: here })}`}
        onPointerDown={(e) => (byFinger.current = e.pointerType === 'touch')}
        onClick={(e) => {
          if (byFinger.current && !open) {
            e.preventDefault()
            setOpen(true)
            setShut(false)
          } else close(e)
          byFinger.current = false
        }}
      >
        <span className="inline-flex items-center gap-1">
          {group.label}
          <svg
            viewBox="0 0 12 12"
            className={`size-3 opacity-60 transition-transform ${shut ? '' : `group-hover/menu:rotate-180 ${open ? 'rotate-180' : ''}`}`}
            aria-hidden
          >
            <path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" />
          </svg>
        </span>
      </NavLink>
      {/* (pt-1.5: no gap to cross between the name and the menu) */}
      <div
        className={`absolute left-0 top-full z-40 pt-1.5 transition-[opacity,visibility] duration-150 ${shut ? 'invisible opacity-0' : `group-focus-within/menu:visible group-focus-within/menu:opacity-100 group-hover/menu:visible group-hover/menu:opacity-100 ${open ? 'visible opacity-100' : 'invisible opacity-0'}`}`}
      >
        <div role="menu" aria-label={group.label} className={navMenuPanel}>
          {group.items.map((x) => (
            <NavLink key={x.to} to={x.to} end={x.end} role="menuitem" onClick={close} className={({ isActive }) => navMenuItem(isActive)}>
              {x.label}
            </NavLink>
          ))}
        </div>
      </div>
    </div>
  )
}
