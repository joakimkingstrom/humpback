import type { CSSProperties, KeyboardEvent, ReactNode } from 'react'
import { DISCS, handOf, inkOf, paperOf, SHELLS, sideSplit, type MixKind, type MixLook } from '../../player/mixtape'
import '@fontsource/caveat/600.css'
import '@fontsource/caveat/700.css'
import '@fontsource/permanent-marker/400.css'
import '@fontsource/homemade-apple/400.css'
import '@fontsource/indie-flower/400.css'
import '@fontsource/shadows-into-light/400.css'
import '@fontsource/reenie-beanie/400.css'
import './mixtape.css'

export type MixSong = { title: string; artist: string | null }

/**
 * A mix tape in its case, or a CD in its jewel case (as in the Play mockup), shut or open. The
 * card's front has the picture and what's written on it; its inside, the songs (a tape's by
 * side). Open, a tape's cassette slides out of the lid onto the table (`out`), and can be turned
 * over (`turned`: side B up); a CD's disc spins while it plays (the page's `is-spinning`).
 */
export function MixCase({
  kind,
  look,
  songs,
  seconds,
  picture,
  open = false,
  out = false,
  now = -1,
  wound = 0,
  where,
  onOpen,
  onPick,
  flip,
  slide,
}: {
  kind: MixKind
  look: MixLook
  songs: MixSong[]
  /** Each song's length (a tape's sides). */
  seconds: number[]
  picture: string | null
  open?: boolean
  out?: boolean
  /** The song playing (marked on the card). */
  now?: number
  /** How far through the side the tape is (0 to 1): the reels' packs. */
  wound?: number
  /** Unique per page (the cassette's clip paths). */
  where: string
  onOpen?: () => void
  /** A CD: a song on the card, to play it. */
  onPick?: (n: number) => void
  /** The cassette's turning element (to animate it), and where the tape lands. */
  flip?: (el: HTMLDivElement | null) => void
  slide?: { x: number; y: number; r: number }
}) {
  const tape = kind === 'tape'
  const vars = {
    '--paper': paperOf(look.paper),
    '--ink': inkOf(look.ink),
    '--cedge': SHELLS[look.shell][0],
    // (The tape's case takes the cassette's colour: clear, none.)
    ...(look.shell !== 'clear' ? { '--case': SHELLS[look.shell][0] } : {}),
    // The handwriting: on the card, the cassette and the disc, as on the note.
    '--hand': `'${handOf(look.hand)[0]}', cursive`,
    '--dtop': DISCS[look.disc][0],
    ...(slide ? { '--sx': `${slide.x}px`, '--sy': `${slide.y}px`, '--sr': `${slide.r}deg` } : {}),
  } as CSSProperties
  const shut = !open && onOpen
  const props = shut
    ? {
        role: 'button',
        tabIndex: 0,
        'aria-label': tape ? 'The mix tape: open it' : 'The CD: open it',
        onClick: onOpen,
        onKeyDown: (e: KeyboardEvent) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            onOpen()
          }
        },
      }
    : {}
  const front = (
    <div className={`mt-jfront ${look.cover === 'full' && picture ? 'is-full' : ''}`}>
      {picture && <img src={picture} alt="" draggable={false} />}
      <div className="mt-words">
        <div className="mt-ttl mt-hand">{look.title}</div>
        {look.note && <div className="mt-sub mt-hand">{look.note}</div>}
      </div>
    </div>
  )
  const list = (
    <SongCard
      kind={kind}
      sideA={look.side_a ?? null}
      songs={songs}
      seconds={seconds}
      now={open ? now : -1}
      onPick={open ? onPick : undefined}
    />
  )

  if (tape) {
    const spd = (x: number, y: number) => (
      <span className="mt-spd" style={{ left: x, top: y }}>
        <i />
        <i />
        <i />
        <i />
      </span>
    )
    return (
      <div className={`mt-case is-tape ${open ? 'is-open' : ''} ${out ? 'is-out' : ''}`} style={vars} {...props}>
        <div className="mt-tshadow" />
        <div className="mt-pk">
          <div className="mt-floor" />
          {spd(145, 170)}
          {spd(145, 270)}
          <div className="mt-pw is-t" />
          <div className="mt-pw is-b" />
          <div className="mt-pw is-l" />
          <div className="mt-pw is-r" />
        </div>
        <i className="mt-pin is-t" />
        <i className="mt-pin is-b" />
        <div className="mt-lid3">
          <div className="mt-lo">{front}</div>
          <div className="mt-li" />
          {list}
          <div className="mt-c3">
            <div className="mt-csh" />
            <div className="mt-c3flip" ref={flip}>
              <div className="mt-ca">
                <Cassette look={look} side="A" wound={wound} where={where} />
              </div>
              <div className="mt-cb">
                <Cassette look={look} side="B" wound={wound} where={where} />
              </div>
              <div className="mt-ce is-t" />
              <div className="mt-ce is-b" />
              <div className="mt-ce is-l" />
              <div className="mt-ce is-r" />
            </div>
          </div>
          <div className="mt-lwall" />
          <div className="mt-ledge" />
          <div className="mt-le is-t" />
          <div className="mt-le is-b" />
          <div className="mt-le is-r" />
          <div className="mt-spine3">
            <b className="mt-hand">{look.title}</b>
          </div>
        </div>
      </div>
    )
  }
  return (
    // The jewel case in 3D (as its model): the base an open box (the tray its floor, clear walls,
    // the tray's black spine on the left), the lid a plate with flanges along its top and bottom,
    // turning on thin arms at their spine ends, pinned into the base's sides.
    <div className={`mt-case is-cd ${open ? 'is-open' : ''}`} style={vars} {...props}>
      <div className="mt-cshadow" />
      <div className="mt-cdb">
        <div className="mt-tray">
          <i className="mt-notch" />
          <i className="mt-notch" />
          <div className="mt-discwrap">
            <div className="mt-disc">
              <div className="mt-dw">
                <b>{look.title}</b>
                {look.note && <span>{look.note}</span>}
              </div>
            </div>
            <div className="mt-dsheen" />
          </div>
        </div>
        <div className="mt-cw is-t" />
        <div className="mt-cw is-b" />
        <div className="mt-cw is-r" />
        <div className="mt-cw is-l" />
      </div>
      <div className="mt-lid">
        <div className="mt-fr">{front}</div>
        <div className="mt-bk">{list}</div>
        <div className="mt-cf is-t" />
        <div className="mt-cf is-b" />
        <div className="mt-cf is-r" />
        <i className="mt-arm is-t" />
        <i className="mt-arm is-b" />
      </div>
    </div>
  )
}

/** The inside of the card: the songs, by hand, smaller as the list gets longer so it all fits
 * (a tape's by side; a long CD list in two columns, just the songs' names). */
function SongCard({
  kind,
  sideA,
  songs,
  seconds,
  now,
  onPick,
}: {
  kind: MixKind
  sideA: number | null
  songs: MixSong[]
  seconds: number[]
  now: number
  onPick?: (n: number) => void
}) {
  const tape = kind === 'tape'
  const two = !tape && songs.length > 11
  const half = tape ? sideSplit(seconds, sideA) : Math.ceil(songs.length / 2)
  const rows = tape ? songs.length + 2 : two ? Math.max(half, songs.length - half) : songs.length
  const lh = Math.max(8, Math.min(28, Math.floor(((tape ? 440 : 310) - 34) / Math.max(1, rows))))
  const item = (s: MixSong, n: number) => {
    const words: ReactNode = (
      <>
        {!two && s.artist && <span style={{ opacity: 0.7 }}>{s.artist} – </span>}
        {s.title}
      </>
    )
    return (
      <li key={n} className={n === now ? 'is-now' : ''}>
        {onPick ? (
          <button type="button" onClick={() => onPick(n)} aria-label={`Play ${s.title}${s.artist ? ` by ${s.artist}` : ''}`}>
            {words}
          </button>
        ) : (
          words
        )}
      </li>
    )
  }
  // (A tape's side B is numbered from 1 again; a CD's second column carries on.)
  const ol = (from: number, to: number, numbered = from) => (
    <ol style={{ '--from': numbered } as CSSProperties}>{songs.slice(from, to).map((s, i) => item(s, i + from))}</ol>
  )
  return (
    <div className="mt-jlist">
      <div className={`mt-cols ${two ? 'is-two' : ''}`} style={{ '--lh': `${lh}px` } as CSSProperties}>
        {tape ? (
          <>
            <h6>Side A</h6>
            {ol(0, half)}
            <h6>Side B</h6>
            {ol(half, songs.length, 0)}
          </>
        ) : two ? (
          <>
            <div>{ol(0, half)}</div>
            <div>{ol(half, songs.length)}</div>
          </>
        ) : (
          ol(0, songs.length)
        )}
      </div>
    </div>
  )
}

/** A cassette's face (side A or B): its label, written on; the window with the reels and the
 * tape wound on them. */
function Cassette({ look, side, wound, where }: { look: MixLook; side: 'A' | 'B'; wound: number; where: string }) {
  const [body, edge] = SHELLS[look.shell]
  const ink = inkOf(look.ink)
  const paper = paperOf(look.paper)
  const clip = `mt-win-${where}-${side}`
  const screws = [
    [16, 16],
    [384, 16],
    [16, 240],
    [384, 240],
  ]
  const reel = (cx: number) => (
    <g className="mt-reel" style={{ transformOrigin: `${cx}px 123px` }}>
      <circle cx={cx} cy={123} r={14} fill="#f2efe8" />
      <circle cx={cx} cy={123} r={6} fill="#2a2420" />
      {[0, 60, 120, 180, 240, 300].map((a) => (
        <rect key={a} x={cx - 1.6} y={110} width={3.2} height={5} fill="#2a2420" transform={`rotate(${a} ${cx} 123)`} />
      ))}
    </g>
  )
  const f = Math.max(0, Math.min(1, wound))
  return (
    <svg className="mt-cass" viewBox="0 0 400 256" aria-hidden>
      <defs>
        <clipPath id={clip}>
          <rect x={110} y={97} width={180} height={52} rx={26} />
        </clipPath>
      </defs>
      <rect x={2} y={2} width={396} height={252} rx={14} fill={body} stroke={edge} strokeWidth={2} />
      {screws.map(([x, y]) => (
        <g key={`${x}-${y}`}>
          <circle cx={x} cy={y} r={4.5} fill={edge} />
          <path d={`M${x - 2.6} ${y}h5.2`} stroke={body} strokeWidth={1.3} />
        </g>
      ))}
      <rect x={26} y={22} width={348} height={150} rx={8} fill={paper} />
      <rect x={26} y={22} width={348} height={24} rx={8} fill={ink} opacity={0.8} />
      <rect x={26} y={38} width={348} height={8} fill={paper} />
      <text x={42} y={80} fontFamily="Caveat" fontWeight={700} fontSize={32} fill={ink}>
        {look.title}
      </text>
      <text x={358} y={80} textAnchor="end" fontFamily="system-ui, sans-serif" fontWeight={800} fontSize={22} fill={ink} opacity={0.65}>
        {side}
      </text>
      <text
        x={358}
        y={164}
        textAnchor="end"
        fontFamily="system-ui, sans-serif"
        fontWeight={800}
        fontSize={15}
        letterSpacing={1}
        fill={ink}
        opacity={0.5}
      >
        90
      </text>
      <rect x={104} y={91} width={192} height={64} rx={32} fill="#2a2420" />
      <g clipPath={`url(#${clip})`}>
        <rect x={104} y={91} width={192} height={64} fill="#3b312b" />
        {/* the side that's up: its left reel gives, its right takes */}
        <circle cx={150} cy={123} r={18 + 22 * (1 - f)} fill="#5a3c2a" />
        <circle cx={250} cy={123} r={18 + 22 * f} fill="#5a3c2a" />
      </g>
      {reel(150)}
      {reel(250)}
      <path d="M86 254 L106 204 H294 L314 254" fill={edge} opacity={0.55} />
      <circle cx={140} cy={230} r={6} fill="#2a2420" />
      <circle cx={260} cy={230} r={6} fill="#2a2420" />
      <rect x={188} y={222} width={24} height={14} rx={2} fill="#2a2420" />
    </svg>
  )
}

/** The note beside it: a piece of paper, in the chosen handwriting and the pen's colour. */
export function MixNote({ look, mini = false }: { look: MixLook; mini?: boolean }) {
  if (!look.message.trim()) return null
  const [family, , size, weight] = handOf(look.hand)
  // (Wider as there's more to read, so a long note isn't a long strip.)
  const width = Math.round(240 + Math.min(1, look.message.trim().length / 240) * 130)
  return (
    <div
      className={`mt-note ${mini ? 'is-mini' : ''}`}
      style={
        {
          '--nw': `${width}px`,
          fontFamily: `'${family}', cursive`,
          fontSize: size,
          fontWeight: weight,
          color: inkOf(look.ink),
          background: paperOf(look.paper),
        } as CSSProperties
      }
    >
      {look.message}
    </div>
  )
}
