/**
 * The machine that makes someone's library: leftover vinyl goes in, a record comes out.
 *
 * Everything on it is worked out from one time (`draw(t)`, seconds), so it can be skipped,
 * watched again, or shown finished at once. The gears really mesh: each is placed, and turned,
 * by the one that drives it. It's drawn in an SVG 0 to about 1,700 wide with the belt at 430,
 * and a camera follows the vinyl along it.
 */

/** When it's over, and when the finished record sets off towards you. */
export const END = 9.9
export const GO = 8.75

/** What's happening, from when. */
const CAPTIONS: [number, string][] = [
  [0, 'Gathering leftover vinyl'],
  [1.5, 'Melting it down'],
  [2.45, 'Squeezing it out'],
  [4.1, 'Sticking the label on'],
  [6, 'Pressing your record'],
  [8.8, 'Your library is ready'],
]
export const captionAt = (t: number) => CAPTIONS.findLast(([from]) => t >= from)![1]

// Where things stand: the pot, the nozzle over the belt, the label's grabber, the press, the
// belt's end, and the belt's top.
const POT = 290
const NOZZLE = 720
const LABELLER = 950
const PRESS = 1330
const OUT = 1560
const BELT = 430

/** The camera: at each time, the middle and the size of what it shows at the least. */
const CAMERA: [number, number, number, number, number][] = [
  [0, 190, 290, 600, 560],
  [1.9, 200, 290, 590, 560],
  [2.7, 630, 312, 400, 540],
  [3.9, 640, 312, 390, 540],
  [4.6, 1010, 312, 360, 540],
  [5.75, 1000, 312, 360, 540],
  [6.5, PRESS, 300, 380, 570],
  [8.15, PRESS, 300, 380, 570],
  [8.75, OUT - 60, 330, 420, 540],
]

const INK = '#071420'
const VINYL = '#11161c'
const SHINE = '#9fc3d3'
const LINE = `stroke="${INK}" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"`

// --- motion ---------------------------------------------------------------------------------

const TURN = Math.PI * 2
const DEG = 180 / Math.PI
const clamp = (v: number) => Math.max(0, Math.min(1, v))
/** How far through a stretch of time: 0 before `a`, 1 after `b`. */
const through = (t: number, a: number, b: number) => clamp((t - a) / (b - a))
const ease = (u: number) => u * u * (3 - 2 * u)
const eased = (t: number, a: number, b: number) => ease(through(t, a, b))
const mix = (a: number, b: number, u: number) => a + (b - a) * u
/** A wobble that starts at `a` and dies away. */
const boing = (t: number, a: number, quick = 14, dies = 5) => (t < a ? 0 : Math.sin((t - a) * quick) * Math.exp(-(t - a) * dies))
const many = (n: number, f: (i: number) => string) => Array.from({ length: n }, (_, i) => f(i)).join('')

// --- gears ----------------------------------------------------------------------------------

type Gear = { id: string; teeth: number; size: number; x: number; y: number; colour: string; from?: number; towards: number; angle: number }
/** A gear driven by another: which one, its teeth, in which direction it sits, its colour. */
type Driven = [from: number, teeth: number, degrees: number, colour: string]

/** Gears that mesh, the first placed by hand and each of the others by the one that turns it. */
function train(name: string, size: number, first: { teeth: number; x: number; y: number; colour: string }, driven: Driven[]): Gear[] {
  const list: Gear[] = [{ id: `${name}0`, size, towards: 0, angle: 0, ...first }]
  for (const [from, teeth, degrees, colour] of driven) {
    const by = list[from]
    const towards = degrees / DEG
    const far = ((by.teeth + teeth) * size) / 2
    list.push({
      id: `${name}${list.length}`,
      teeth,
      size,
      from,
      towards,
      angle: 0,
      colour,
      x: by.x + Math.cos(towards) * far,
      y: by.y + Math.sin(towards) * far,
    })
  }
  return list
}

/** Turns the first gear to an angle, and the rest as their teeth make them. */
function turnTrain(gears: Gear[], angle: number, set: (id: string, value: string) => void) {
  for (const g of gears) {
    const by = g.from === undefined ? null : gears[g.from]
    g.angle = by ? g.towards + Math.PI + ((g.towards - by.angle) * by.teeth - Math.PI) / g.teeth : angle
    set(g.id, `rotate(${(g.angle * DEG) % 360})`)
  }
}

function gear(g: Gear): string {
  const r = (g.teeth * g.size) / 2
  const [tip, root] = [r + g.size * 0.85, r - g.size * 1.05]
  const step = TURN / g.teeth
  let outline = ''
  for (let i = 0; i < g.teeth; i++) {
    for (const [f, q] of [
      [-0.29, root],
      [-0.15, tip],
      [0.15, tip],
      [0.29, root],
    ]) {
      const a = (i + f) * step
      outline += `${outline ? 'L' : 'M'}${(Math.cos(a) * q).toFixed(1)} ${(Math.sin(a) * q).toFixed(1)}`
    }
  }
  const holes = g.teeth > 13 ? 5 : 4
  return `<g transform="translate(${g.x} ${g.y})"><g id="${g.id}"><path d="${outline}Z" fill="${g.colour}" ${LINE}/>
    <circle r="${root * 0.86}" fill="none" stroke="#fff" stroke-opacity=".18" stroke-width="3"/>
    ${many(holes, (i) => `<circle cx="${Math.cos((i / holes) * TURN) * r * 0.55}" cy="${Math.sin((i / holes) * TURN) * r * 0.55}" r="${r * 0.185}" fill="#1c3e55" ${LINE}/>`)}
    <circle r="${r * 0.24}" fill="#33566d" ${LINE}/><path d="M${-r * 0.1} 0H${r * 0.1}" stroke="${INK}" stroke-width="4"/></g></g>`
}

// --- parts ----------------------------------------------------------------------------------

const wheel = (id: string, x: number, y: number, r: number, colour = '#d9a441') =>
  `<g transform="translate(${x} ${y})"><g id="${id}"><circle r="${r}" fill="${colour}" ${LINE}/><path d="M${-r * 0.7} 0H${r * 0.7}M0 ${-r * 0.7}V${r * 0.7}" stroke="${INK}" stroke-opacity=".55" stroke-width="4"/><circle r="${r * 0.25}" fill="#33566d" ${LINE}/></g></g>`
const bolts = (places: [number, number][]) =>
  places.map(([x, y]) => `<circle cx="${x}" cy="${y}" r="4.5" fill="#8fa9b6" stroke="${INK}" stroke-width="2.5"/>`).join('')
const shade = (id: string, top: string, bottom: string) =>
  `<linearGradient id="${id}" x2="0" y2="1"><stop stop-color="${top}"/><stop offset="1" stop-color="${bottom}"/></linearGradient>`

const SQUIGGLES = [
  'M-34 0c8-18 14 16 22 0s12-18 22 2 14 12 24-6',
  'M-30 6c4-24 26-22 24-4s-20 10-10-6 34-8 44 8',
  'M-32-4c14 18 20-16 32-2s-8 20-12 6 28-20 46-2',
  'M-26 8c-6-20 16-26 24-10s22 16 30-8',
]

/** Puffs of steam: when, where, how far sideways and up, how big. */
const PUFFS: [number, number, number, number, number, number][] = [
  ...Array.from({ length: 16 }, (_, i): [number, number, number, number, number, number] => [
    1.2 + i * 0.17,
    POT - 60 + ((i * 47) % 120),
    232,
    10 - (i % 5) * 5,
    -120,
    13,
  ]),
  // (Out of the press's sides as it lands.)
  ...Array.from({ length: 20 }, (_, i): [number, number, number, number, number, number] => {
    const side = i % 2 ? 1 : -1
    return [7.04 + i * 0.028, PRESS + side * 112, 424, side * (90 + ((i * 31) % 90)), -20 - ((i * 17) % 80), 20]
  }),
  ...Array.from({ length: 8 }, (_, i): [number, number, number, number, number, number] => [
    7.75 + ((i * 37) % 8) * 0.05,
    PRESS - 80 + i * 23,
    415,
    (i - 4) * 8,
    -90 - ((i * 53) % 60),
    12 + (i % 3) * 4,
  ]),
]

/** Where the vinyl is along the belt. */
const along = (t: number) => {
  if (t < 4.15) return NOZZLE
  if (t < 5.95) return mix(NOZZLE, LABELLER, eased(t, 4.15, 4.8))
  if (t < 8.2) return mix(LABELLER, PRESS, eased(t, 5.95, 6.6))
  return mix(PRESS, OUT, eased(t, 8.2, 8.8))
}
/** How low the press is: it winds up, drops, bounces, and lifts. */
const pressAt = (t: number) =>
  300 -
  14 * eased(t, 6.4, 6.75) +
  138 * through(t, 6.78, 7) ** 3 -
  124 * eased(t, 7.7, 8.15) +
  (t > 7 && t < 7.7 ? -Math.abs(boing(t, 7, 30, 9)) * 10 : 0)

/** Where the camera looks at a time, for a frame of this shape: [left, top, width, height]. */
function viewAt(t: number, w: number, h: number, shake: number): [number, number, number, number] {
  const next = CAMERA.findIndex(([at]) => at > t)
  const b = CAMERA.at(next)! // (Past the last: it stays there.)
  const a = next > 0 ? CAMERA[next - 1] : b
  const u = a === b ? 0 : ease(through(t, a[0], b[0]))
  const [cx, cy, cw, ch] = [1, 2, 3, 4].map((k) => mix(a[k], b[k], u))
  const width = Math.max(cw, (ch * w) / h)
  const height = (width * h) / w
  return [cx - width / 2, Math.min(cy - height / 2, 690 - height) + shake, width, height]
}

// --- the machine ----------------------------------------------------------------------------

export type Machine = {
  /** Draws it at a time, in a frame this big. Where the record on the belt is then, in the
   * frame, and how wide: where the big one sets off from. */
  draw: (t: number, w: number, h: number) => { x: number; y: number; width: number }
}

/** Builds the machine in an SVG. `hues`: the chosen genres', for the label and the strings of
 * coloured vinyl among the black. */
export function buildMachine(svg: SVGSVGElement, hues: number[]): Machine {
  const hue = (i: number) => hues[i % hues.length] ?? 200
  const strand = (i: number, x: number, y: number, turned: number, size = 1, seen = 1) => {
    const path = SQUIGGLES[i % 4]
    const colour = i % 4 === 1 ? `hsl(${hue(i >> 2)} 75% 60%)` : VINYL
    return `<g transform="translate(${x} ${y}) rotate(${turned}) scale(${size})" opacity="${seen}" fill="none" stroke-linecap="round"><path d="${path}" stroke="${INK}" stroke-width="10"/><path d="${path}" stroke="${colour}" stroke-width="6.5"/><path d="${path}" stroke="${i % 4 === 1 ? '#fff' : SHINE}" stroke-opacity=".6" stroke-width="1.6" transform="translate(-1 -1.8)"/></g>`
  }
  const label = (x: number, y: number, size = 1) =>
    `<g transform="translate(${x} ${y}) scale(${size})"><ellipse rx="29" ry="8.5" fill="hsl(${hue(0)} 72% 58%)" stroke="${INK}" stroke-width="3"/><ellipse rx="19" ry="5" fill="#f7ecd0"/><ellipse rx="3" ry="1.2" fill="${INK}"/></g>`

  const squeezer = train('s', 9, { teeth: 20, x: 575, y: 165, colour: '#3f8ea0' }, [
    [0, 11, -38, '#f5c451'],
    [1, 16, 18, '#d9773f'],
    [0, 9, -152, '#f0616d'],
  ])
  const beltGears = train('b', 8, { teeth: 15, x: 850, y: 512, colour: '#d9773f' }, [
    [0, 9, -8, '#f5c451'],
    [1, 12, 14, '#3f8ea0'],
  ])
  const pressGears = [1, -1].map((side) => ({
    side,
    gears: train(side > 0 ? 'r' : 'l', 8, { teeth: 10, x: PRESS + side * 56, y: 175, colour: '#f5c451' }, [
      [0, 15, side > 0 ? -62 : 242, side > 0 ? '#3f8ea0' : '#d9773f'],
    ]),
  }))
  // The press's rack: teeth down both sides that fit the two gears it runs between.
  const pitch = Math.PI * 8
  let rack = 'M-14-60'
  for (let k = 9; k > -16; k--) {
    const y = 175 - 300 + k * pitch
    if (y < -66) rack += `L-14 ${y + 6}L-22 ${y + 3}V${y - 3}L-14 ${y - 6}`
  }
  rack += 'V-512H14'
  for (let k = -15; k < 10; k++) {
    const y = 175 - 300 + k * pitch
    if (y < -66) rack += `L14 ${y - 6}L22 ${y - 3}V${y + 3}L14 ${y + 6}`
  }

  const markup = `<defs>${shade('wall', '#3b6f8b', '#25506b')}${shade('iron', '#5d7c8d', '#2c4657')}${shade('steel', '#c3d4dc', '#6f8b9a')}${shade('brass', '#f8d57c', '#b9812b')}${shade('copper', '#ee9a63', '#a9501f')}${shade('red', '#ff8089', '#b8323f')}${shade('teal', '#7cdfd5', '#2a8f8a')}
  <radialGradient id="heat"><stop stop-color="#ffb347" stop-opacity=".75"/><stop offset="1" stop-color="#ffb347" stop-opacity="0"/></radialGradient>
  <clipPath id="window"><rect x="548" y="309" width="128" height="42" rx="12"/></clipPath>
  <clipPath id="mouth"><path d="M${POT - 101} 180H${POT + 101}V252a101 19 0 0 1-202 0z"/></clipPath></defs>
  <!-- the workshop -->
  <rect x="-1500" y="-1500" width="5200" height="2062" fill="url(#wall)"/><rect x="-1500" y="-1500" width="5200" height="1500" fill="#3b6f8b"/>
  <g stroke="#1d4560" stroke-opacity=".5" stroke-width="3">${many(14, (i) => `<path d="M-1500 ${562 - (i + 1) * 46}H3700"/>`)}${many(112, (i) => `<path d="M${-500 + (i % 28) * 92 + (((i / 28) | 0) % 2) * 46} ${562 - (((i / 28) | 0) * 2 + 1) * 46}v-46"/>`)}</g>
  ${[30, 760, 1130, 1640].map((x) => `<g transform="translate(${x} -190)"><path d="M-46 100V20a46 46 0 0 1 92 0v80z" fill="#9fd6ea" ${LINE}/><path d="M0-26V100M-46 40H46" stroke="${INK}" stroke-width="4"/></g>`).join('')}
  <path d="M-1500-20H3700" stroke="${INK}" stroke-width="22"/><path d="M-1500-22H3700" stroke="#ee9a63" stroke-width="12"/>
  <rect x="-1500" y="562" width="5200" height="1700" fill="#6b4a35"/>
  <g stroke="#4b3224" stroke-width="4"><path d="M-1500 562H3700" stroke="${INK}" stroke-width="5"/>${[600, 650, 712, 790, 890, 1010].map((y) => `<path d="M-1500 ${y}H3700"/>`).join('')}</g>
  <g id="bucketRope" fill="none" stroke="#d8b98a" stroke-width="5"></g>${wheel('pulley1', 195, 12, 20)}${wheel('pulley2', -86, 12, 20)}
  <!-- the whale who works it -->
  <g id="whale"><path d="M-48 84C-84 104-112 86-132 56c-6 34 6 52 26 60-14 4-22 12-26 24 40 8 76-4 98-30z" fill="#2d6d92" ${LINE}/><path d="M-62 118C-88 30-66-74 6-88c60-11 96 34 88 84-6 42-26 86-44 122z" fill="#3a83ac" ${LINE}/><path d="M94-6C88 40 66 84 50 118H2C32 70 40 24 34-8c20 12 44 12 60 2z" fill="#e6f1f2" ${LINE}/><path d="M42 20c12 6 30 6 44 0M40 44c12 6 26 6 38 0M32 70c12 6 24 6 34 0M22 94c10 5 22 5 32 0" fill="none" stroke="#9db9c2" stroke-width="4" stroke-linecap="round"/><path d="M92-10C74 2 50 2 32-10" fill="none" ${LINE}/>
  <g fill="#28607f"><circle cx="-40" cy="-10" r="5"/><circle cx="-48" cy="26" r="5"/><circle cx="-28" cy="48" r="5"/></g><ellipse cx="50" cy="-36" rx="14" ry="16" fill="#fff" ${LINE}/><circle id="eye" cx="54" cy="-34" r="6" fill="${INK}"/>
  <path d="M-44-62C-36-112 50-120 66-66z" fill="url(#brass)" ${LINE}/><path d="M-54-60C-10-74 40-76 88-60" fill="none" stroke="${INK}" stroke-width="13" stroke-linecap="round"/><path d="M-54-60C-10-74 40-76 88-60" fill="none" stroke="#f5c451" stroke-width="6" stroke-linecap="round"/></g><g id="spout"></g>
  <g transform="translate(108 545)"><g id="lever"><path d="M0 0V-92" stroke="${INK}" stroke-width="16" stroke-linecap="round"/><path d="M0 0V-92" stroke="#a9bfca" stroke-width="8" stroke-linecap="round"/><circle cy="-98" r="17" fill="url(#red)" ${LINE}/></g><path d="M-34 18V0a34 24 0 0 1 68 0v18z" fill="url(#iron)" ${LINE}/></g><g id="arm"></g>
  <!-- the pot and its fire -->
  <ellipse id="warmth" cx="${POT}" cy="470" rx="230" ry="150" fill="url(#heat)"/><g id="fire"></g>
  <path d="M${POT - 118} 562v-42h236v42z" fill="#9a4a38" ${LINE}/><path d="M${POT - 118} 541h236M${POT - 60} 520v21M${POT} 541v21M${POT + 60} 520v21" stroke="${INK}" stroke-width="3"/>
  <path d="M392 352C424 352 420 330 452 330" fill="none" stroke="${INK}" stroke-width="42"/><path id="hose" d="M392 352C424 352 420 330 452 330" fill="none" stroke="#d9773f" stroke-width="33"/><path d="M392 344C420 344 418 321 452 321" fill="none" stroke="#fff" stroke-opacity=".3" stroke-width="5"/>
  <g id="pot"><path d="M${POT - 84} 384l-22 138M${POT + 84} 384l22 138" stroke="${INK}" stroke-width="20" stroke-linecap="round"/><path d="M${POT - 84} 384l-22 138M${POT + 84} 384l22 138" stroke="#4d6b7b" stroke-width="11" stroke-linecap="round"/><path d="M${POT - 108} 250C${POT - 146} 360 ${POT - 90} 420 ${POT} 420S${POT + 146} 360 ${POT + 108} 250z" fill="url(#iron)" ${LINE}/><path d="M${POT - 104} 290C${POT - 112} 340 ${POT - 90} 376 ${POT - 62} 392" fill="none" stroke="#fff" stroke-opacity=".28" stroke-width="9" stroke-linecap="round"/><ellipse cx="${POT}" cy="250" rx="116" ry="25" fill="url(#steel)" ${LINE}/><ellipse cx="${POT}" cy="252" rx="101" ry="19" fill="#0b1117" ${LINE}/><g clip-path="url(#mouth)" id="soup"></g>${bolts(
    [
      [POT - 84, 306],
      [POT - 30, 318],
      [POT + 30, 318],
      [POT + 84, 306],
    ],
  )}</g>
  <g id="falling"></g><g id="bucket"><g id="heap"></g><path d="M-48-34L-36 44H36L48-34z" fill="url(#steel)" ${LINE}/><path d="M-45-14H45M-39 24H39" stroke="${INK}" stroke-width="4"/><path d="M-48-34H48" stroke="${INK}" stroke-width="10" stroke-linecap="round"/></g>
  <!-- the bellows, the drive, and the squeezer -->
  <g id="bellows"></g><path id="bellowsRod" stroke="#a9bfca" stroke-width="7"/>
  ${squeezer.map(gear).join('')}<g fill="none"><path d="M545 165L468 330M605 165L532 330" stroke="${INK}" stroke-width="9"/><path id="drive" d="M545 165L468 330M532 330L605 165" stroke="#8a5a3b" stroke-width="5" stroke-dasharray="14 5"/></g>${wheel('hub', 575, 165, 30, '#e6f1f2')}
  <path d="M535 366V562M640 366v60" stroke="${INK}" stroke-width="20"/><path d="M535 366V562M640 366v60" stroke="#4d6b7b" stroke-width="11"/>
  <path id="barrel" fill="url(#copper)" ${LINE}/><path d="M462 312H690" stroke="#fff" stroke-opacity=".35" stroke-width="6" stroke-linecap="round"/>${[540, 684].map((x) => `<rect x="${x - 7}" y="290" width="14" height="80" rx="5" fill="url(#brass)" ${LINE}/>`).join('')}
  <g clip-path="url(#window)"><rect x="540" y="300" width="140" height="60" fill="${VINYL}"/><g id="screw">${many(9, (i) => `<path d="M${500 + i * 32} 356c10-10 20-34 24-52" stroke="#c3d4dc" stroke-width="9" fill="none"/>`)}</g><path d="M540 330H680" stroke="#c3d4dc" stroke-width="7"/></g><rect x="548" y="309" width="128" height="42" rx="12" fill="none" stroke="${INK}" stroke-width="5"/><path d="M560 316h60" stroke="#fff" stroke-opacity=".6" stroke-width="4" stroke-linecap="round"/>
  ${wheel('collar', 500, 330, 33)}<g transform="translate(640 262)"><path d="M0 22V36" stroke="${INK}" stroke-width="10"/><circle r="25" fill="#f3ecd8" ${LINE}/><path d="M12-12a17 17 0 0 1 5 14" stroke="#f0616d" stroke-width="6" fill="none"/><path id="needle" d="M-4 0H16" stroke="${INK}" stroke-width="4" stroke-linecap="round"/></g>
  <!-- the labels and the rail over them -->
  <path d="M1090 345V470M1062 470h56" stroke="${INK}" stroke-width="18"/><path d="M1090 345V470" stroke="#4d6b7b" stroke-width="10"/><path d="M1044 336h92v13h-92z" fill="url(#steel)" ${LINE}/><g id="pile"></g>
  <path d="M860 100H1170" stroke="${INK}" stroke-width="22" stroke-linecap="round"/><path d="M860 100H1170" stroke="#7d9aa9" stroke-width="13" stroke-linecap="round"/><path d="M868-12V92M1162-12V92" stroke="${INK}" stroke-width="12"/><path id="cord" d="M880 76H1150" stroke="#d8b98a" stroke-width="5" stroke-dasharray="12 4"/>${wheel('pulley3', 880, 96, 21)}${wheel('pulley4', 1150, 96, 21)}
  <!-- the press, behind the belt -->
  ${[PRESS - 130, PRESS + 130]
    .map(
      (x) =>
        `<rect x="${x - 17}" y="96" width="34" height="466" fill="url(#iron)" ${LINE}/>${bolts([
          [x, 250],
          [x, 300],
          [x, 350],
        ])}`,
    )
    .join('')}
  <path id="weightRope" fill="none" stroke="#d8b98a" stroke-width="5"/><g id="weight"><path d="M-10-26a10 12 0 0 1 20 0" fill="none" stroke="${INK}" stroke-width="7"/><path d="M-32-24H32L44 44H-44z" fill="url(#iron)" ${LINE}/><text y="26" text-anchor="middle" font-family="Faculty Glyphic,sans-serif" font-size="19" fill="#fff">1 TON</text></g>
  <!-- the belt -->
  ${beltGears.map(gear).join('')}
  <rect x="622" y="416" width="1150" height="72" rx="36" fill="#22303a" ${LINE}/><rect x="626" y="420" width="1142" height="28" rx="14" fill="#47606e"/><g id="slats"></g>${many(18, (i) => `<g transform="translate(${660 + i * 63} 466)"><g class="roller"><circle r="15" fill="#8fa9b6" ${LINE}/><path d="M-9 0H9" stroke="${INK}" stroke-width="4"/></g></g>`)}${[700, 1130, 1530].map((x) => `<path d="M${x - 12} 488V562h24V488" fill="#4d6b7b" ${LINE}/>`).join('')}
  <g id="vinyl"></g><path id="nozzle" fill="url(#brass)" ${LINE}/><path d="M692 304h30q26 0 26 24v8h-52z" fill="url(#copper)" ${LINE}/>
  <g id="grabber"></g>
  <!-- the press, in front -->
  <g id="ram"><path d="${rack}L14-60z" fill="url(#steel)" ${LINE}/><path d="M-112-38V0a112 27 0 0 0 224 0V-38z" fill="url(#red)" ${LINE}/><ellipse cy="-38" rx="112" ry="27" fill="#ff9aa1" ${LINE}/><path d="M-94-14v16" stroke="#fff" stroke-opacity=".5" stroke-width="8" stroke-linecap="round"/><path d="M-26-62h52v26a26 7 0 0 1-52 0z" fill="url(#iron)" ${LINE}/></g>
  ${pressGears
    .flatMap((p) => p.gears)
    .map(gear)
    .join('')}<rect x="${PRESS - 160}" y="60" width="320" height="50" rx="12" fill="url(#iron)" ${LINE}/>${bolts([
    [PRESS - 140, 85],
    [PRESS + 140, 85],
    [PRESS - 60, 85],
    [PRESS + 60, 85],
  ])}${wheel('pulley5', PRESS + 100, 56, 19)}${wheel('pulley6', PRESS + 262, 56, 19)}
  <g id="steam"></g><g id="scraps"></g>`

  // (Names of its own, so nothing else on the page answers to them.)
  svg.innerHTML = markup.replaceAll(' id="', ' id="machine-').replaceAll('url(#', 'url(#machine-')
  const parts = new Map([...svg.querySelectorAll<SVGElement>('[id]')].map((e) => [e.id.slice('machine-'.length), e]))
  const rollers = [...svg.querySelectorAll('.roller')]
  const set = (id: string, value: string | number, what = 'transform') => parts.get(id)!.setAttribute(what, String(value))
  const fill = (id: string, html: string) => {
    parts.get(id)!.innerHTML = html.replaceAll('url(#', 'url(#machine-')
  }

  /** The whale pulls the lever, and spouts. */
  function whale(t: number) {
    const pull = eased(t, 0.25, 0.6)
    const lean = (34 - 66 * pull + boing(t, 0.6, 18, 6) * 8) / DEG
    const [hx, hy] = [108 + Math.sin(lean) * 98, 545 - Math.cos(lean) * 98]
    set('lever', `rotate(${lean * DEG})`)
    set('whale', `translate(-22 446) rotate(${4 - 9 * pull}) scale(1 ${1 + 0.012 * Math.sin(t * 6)})`)
    set('eye', 52 + 4 * Math.sin(t * 1.7), 'cx')
    const arm = `M16 474Q${mix(70, 24, pull)} ${mix(520, 528, pull)} ${hx - 4} ${hy + 4}`
    fill(
      'arm',
      `<path d="${arm}" fill="none" stroke="${INK}" stroke-width="31" stroke-linecap="round"/><path d="${arm}" fill="none" stroke="#3a83ac" stroke-width="23" stroke-linecap="round"/>`,
    )
    fill(
      'spout',
      many(18, (i) => {
        const v = through(t, 0.55 + i * 0.035, 1.1 + i * 0.035)
        if (v <= 0 || v >= 1) return ''
        return `<circle cx="${-22 + ((i % 5) - 2) * 15 * v}" cy="${342 - Math.sin(v * 2.7) * (62 + (i % 3) * 14)}" r="${8 - v * 3 - (i % 3)}" fill="#bfe9f7" stroke="${INK}" stroke-width="2.5"/>`
      }),
    )
  }

  /** The bucket comes down, tips its strings of vinyl into the pot, and goes up again. */
  function bucket(t: number) {
    const y = 92 + 30 * eased(t, 0.35, 0.85) + boing(t, 0.85, 16, 6) * 6 - 30 * eased(t, 2.1, 2.6)
    const tip = 128 * eased(t, 0.9, 1.2) + boing(t, 1.2, 20, 5) * 12 - 128 * eased(t, 2, 2.3)
    set('bucket', `translate(195 ${y}) rotate(${tip})`)
    fill(
      'bucketRope',
      `<path d="M195 ${y - 30}V12"/><path d="M215 12H215M195-8H-86M-106 12V562"/><path d="M147 ${y - 34}L195 ${y - 74}L243 ${y - 34}" transform="rotate(${tip * 0.12} 195 ${y - 74})"/>`,
    )
    set('pulley1', `rotate(${y * 3})`)
    set('pulley2', `rotate(${y * 3})`)
    const leaves = (i: number) => 1.02 + i * 0.035
    fill(
      'heap',
      many(20, (i) => (t < leaves(i) ? strand(i, -26 + ((i * 17) % 52), -40 - ((i * 7) % 26), i * 47, 0.62) : '')),
    )
    fill(
      'falling',
      many(20, (i) => {
        const v = through(t, leaves(i), leaves(i) + 0.48)
        if (v <= 0 || v >= 1) return ''
        return strand(i, mix(238, POT - 54 + ((i * 29) % 108), Math.sqrt(v)), mix(y + 34, 250, v * v), i * 47 + v * 260, 0.8)
      }),
    )
  }

  /** The fire is lit, and the pot boils. */
  function pot(t: number) {
    const lit = eased(t, 0.6, 1.1)
    const boil = through(t, 1.3, 1.9)
    const level = 262 - 9 * eased(t, 1.2, 1.8) + 8 * eased(t, 2.5, 3.9)
    set('pot', `rotate(${Math.sin(t * 23) * boil * 0.9} ${POT} 420)`)
    set('warmth', lit * (0.8 + 0.15 * Math.sin(t * 19)), 'opacity')
    const sinking = many(20, (i) => {
      const v = through(t, 1.5 + i * 0.035, 2.1 + i * 0.035)
      return v > 0 && v < 1 ? strand(i, POT - 54 + ((i * 29) % 108), level + v * 20, i * 47 + 260, 0.8 * (1 - v * 0.4)) : ''
    })
    const bubbles = many(9, (i) => {
      const v = (t * 1.7 + i * 0.37) % 1
      const r = Math.max(0, boil * (4 + (i % 4) * 3) * Math.sin(v * 3.14))
      return `<circle cx="${POT - 76 + ((i * 37) % 152)}" cy="${level - 3 + (i % 3) * 4}" r="${r}" fill="#2b3540" stroke="${i % 3 ? SHINE : `hsl(${hue(i)} 80% 65%)`}" stroke-width="2.5"/>`
    })
    fill(
      'soup',
      `<ellipse cx="${POT}" cy="${level}" rx="101" ry="18" fill="#1a2129" stroke="${SHINE}" stroke-opacity=".45" stroke-width="2"/>${sinking}${bubbles}`,
    )
    fill(
      'fire',
      lit === 0
        ? ''
        : many(9, (i) => {
            const x = POT - 92 + i * 23
            const h = (48 + (i % 3) * 22 + 16 * Math.sin(t * (13 + i) + i * 2)) * lit
            const q = 8 * Math.sin(t * 11 + i)
            return `<path d="M${x - 20} 522C${x - 26} ${522 - h * 0.5} ${x + q - 6} ${522 - h * 0.6} ${x + q} ${522 - h}C${x + q + 8} ${522 - h * 0.6} ${x + 26} ${522 - h * 0.5} ${x + 20} 522z" fill="${i % 2 ? '#ff7a2f' : '#f0483e'}" stroke="${INK}" stroke-width="3"/><path d="M${x - 9} 522C${x - 12} ${522 - h * 0.3} ${x + q * 0.5} ${522 - h * 0.4} ${x + q * 0.6} ${522 - h * 0.6}C${x + q + 4} ${522 - h * 0.35} ${x + 12} ${522 - h * 0.3} ${x + 9} 522z" fill="#ffd35c"/>`
          }),
    )
  }

  /** The gears turn the squeezer's screw and pump the bellows; lumps go along it and out. */
  function squeeze(t: number) {
    const run = Math.max(0, t - 0.55) * 2.1
    turnTrain(squeezer, run, set)
    set('hub', `rotate(${run * DEG})`)
    set('collar', `rotate(${run * 52})`)
    set('drive', -run * 30, 'stroke-dashoffset')
    const crank = squeezer[3]
    const open = 0.5 + 0.5 * Math.sin(crank.angle)
    const x = crank.x - 14
    const top = 476 + open * 16
    set('bellowsRod', `M${crank.x + Math.cos(crank.angle) * 22} ${crank.y + Math.sin(crank.angle) * 22}L${crank.x + 26} ${top}`, 'd')
    const boards = `M${x - 34} 536L${x + 48} ${top}M${x - 34} 540L${x + 48} 555`
    fill(
      'bellows',
      `<path d="M${x - 30} 528L402 524v14l${x - 432} 6z" fill="url(#brass)" ${LINE}/><path d="M${x - 34} 536L${x + 44} ${top}L${x + 30} ${mix(top, 556, 0.33)}L${x + 46} ${mix(top, 556, 0.5)}L${x + 30} ${mix(top, 556, 0.7)}L${x + 44} 552z" fill="#8a4b3a" ${LINE}/><path d="${boards}" stroke="${INK}" stroke-width="12" stroke-linecap="round"/><path d="${boards}" stroke="#d9a441" stroke-width="6"/>`,
    )
    const going = through(t, 2.25, 2.7) * (1 - through(t, 3.8, 4))
    const lump = (q: number) => {
      let sum = 0
      for (let i = 0; i < 3; i++) sum += Math.exp(-(((q - 440 - ((t * 0.85 + i / 3) % 1) * 300) / 20) ** 2))
      return sum * 13 * going
    }
    let upper = ''
    let lower = ''
    for (let q = 450; q <= 700; q += 10) {
      upper += `${upper ? 'L' : 'M'}${q} ${296 - lump(q)}`
      lower = `L${q} ${364 + lump(q)}${lower}`
    }
    set('barrel', `${upper}${lower}Z`, 'd')
    set('hose', 33 + going * 7 * Math.sin(t * 14), 'stroke-width')
    set('screw', `translate(${(run * 14) % 32} 0)`)
    set('needle', `rotate(${-200 + 190 * through(t, 1.6, 3.2) - 60 * eased(t, 3.9, 4.5) + Math.sin(t * 50) * 5 * going})`)
    const swell = going * 5 * Math.sin(t * 17)
    set('nozzle', `M${NOZZLE - 22} 336h44l${-8 + swell} 26h${-28 - 2 * swell}z`, 'd')
  }

  /** What's on the belt: a blob, then a blob with a label, then a record. */
  function vinyl(t: number, x: number, plate: number) {
    let drawn = ''
    const grown = eased(t, 2.75, 3.95)
    const wobble = boing(t, 3.95, 17, 4) * 0.09 + boing(t, 4.8, 19, 5) * 0.1 - boing(t, 5.42, 22, 6) * 0.2 + boing(t, 6.6, 19, 5) * 0.08
    const gap = BELT - plate
    const blob = 48 * grown * (1 + wobble)
    const pressed = t > 7 || (t > 6.7 && gap < blob)
    const h = !pressed ? blob : t > 7 ? 4 : Math.max(4, gap)
    const rx = pressed ? mix(66, t > 7 && t < 7.75 ? 120 : 93, 1 - (h - 4) / 44) : (24 + 42 * grown) * (1 - wobble * 0.7)
    if (t > 2.7 && t < 4.05) {
      // The stream from the nozzle, which thins and breaks off.
      const thick = t < 3.92 ? 1 : 1 - through(t, 3.92, 4.05)
      const end = t < 3.92 ? BELT - blob + 4 : 362 + 20 * thick
      const y = Math.min(end, 362 + 260 * through(t, 2.7, 2.95))
      const sway = Math.sin(t * 20) * 3
      const half = mix(358, y, 0.5)
      drawn += `<path d="M${NOZZLE - 12 * thick} 358C${NOZZLE - 7 * thick + sway} ${half} ${NOZZLE - 10 * thick - sway} ${y - 8} ${NOZZLE - 17 * thick} ${y}H${NOZZLE + 17 * thick}C${NOZZLE + 10 * thick - sway} ${y - 8} ${NOZZLE + 7 * thick + sway} ${half} ${NOZZLE + 12 * thick} 358z" fill="${VINYL}" ${LINE}/><path d="M${NOZZLE - 4} 362Q${NOZZLE - 2 + sway} ${half} ${NOZZLE - 6} ${y - 4}" stroke="${SHINE}" stroke-width="3" fill="none" stroke-linecap="round"/>`
    }
    if (t > 2.92 && t < GO) {
      const ry = rx * 0.25
      drawn += `<ellipse cx="${x}" cy="${BELT + 7}" rx="${rx + 8}" ry="${ry + 3}" fill="#000" opacity=".35"/>`
      if (t > 7) {
        const grooves = [0.86, 0.72, 0.58, 0.46]
          .map((q) => `<ellipse cx="${x}" cy="${BELT - 1}" rx="${rx * q}" ry="${ry * q}" fill="none" stroke="#5d7685" stroke-width="1.5"/>`)
          .join('')
        drawn += `<ellipse cx="${x}" cy="${BELT + 4}" rx="${rx}" ry="${ry}" fill="${VINYL}" ${LINE}/><ellipse cx="${x}" cy="${BELT - 1}" rx="${rx}" ry="${ry}" fill="#1a2129" stroke="${SHINE}" stroke-width="2"/>${grooves}<path d="M${x - rx * 0.8} ${BELT - 8}Q${x - rx * 0.5} ${BELT - ry * 0.85} ${x - rx * 0.2} ${BELT - ry * 0.9}" stroke="#fff" stroke-opacity=".7" stroke-width="3" fill="none"/>${label(x, BELT - 1, 1.05)}`
      } else {
        drawn += `<path d="M${x - rx} ${BELT}C${x - rx * 1.02} ${BELT - h * 0.85} ${x - rx * 0.62} ${BELT - h} ${x} ${BELT - h}S${x + rx * 1.02} ${BELT - h * 0.85} ${x + rx} ${BELT}A${rx} ${ry} 0 0 1 ${x - rx} ${BELT}z" fill="${VINYL}" ${LINE}/><path d="M${x - rx * 0.72} ${BELT - h * 0.42}Q${x - rx * 0.6} ${BELT - h * 0.78} ${x - rx * 0.42} ${BELT - h * 0.84}" stroke="${SHINE}" stroke-width="6" fill="none" stroke-linecap="round"/><path d="M${x + rx * 0.35} ${BELT + ry * 0.62}Q${x + rx * 0.7} ${BELT + ry * 0.4} ${x + rx * 0.84} ${BELT - 4}" stroke="${SHINE}" stroke-opacity=".45" stroke-width="4" fill="none" stroke-linecap="round"/>${t > 5.42 ? label(x, BELT - h + 3) : ''}`
      }
    }
    fill('vinyl', drawn)
    const moved = x - NOZZLE
    fill(
      'slats',
      many(27, (i) => `<path d="M${636 + ((i * 42 + moved) % 1134)} 421l-8 26" stroke="#22303a" stroke-width="4"/>`),
    )
    rollers.forEach((r) => r.setAttribute('transform', `rotate(${((moved / 15) * DEG) % 360})`))
    turnTrain(beltGears, moved / 60 + 0.2, set)
  }

  /** The grabber: lazy tongs on a rail that fetch a label and stick it on. */
  function grabber(t: number) {
    const x = mix(1090, LABELLER, eased(t, 4.72, 5.08)) + 140 * eased(t, 5.75, 6.4)
    const reach = 84 + 86 * (eased(t, 3.95, 4.3) - eased(t, 4.4, 4.68)) + 150 * (through(t, 5.12, 5.42) ** 2 - eased(t, 5.52, 5.8))
    const link = reach / 4
    const half = Math.sqrt(Math.max(60, 70 * 70 - link * link)) / 2
    const top = 128
    const tongs = (side: number) => many(5, (i) => `${i ? 'L' : 'M'}${x + (i % 2 ? -side : side) * half} ${top + i * link}`)
    fill(
      'grabber',
      `<path d="${tongs(1)}${tongs(-1)}" fill="none" stroke="${INK}" stroke-width="13" stroke-linejoin="round" stroke-linecap="round"/><path d="${tongs(1)}" fill="none" stroke="#b9812b" stroke-width="6.5"/><path d="${tongs(-1)}" fill="none" stroke="#f5c451" stroke-width="6.5"/>${many(4, (i) => `<circle cx="${x}" cy="${top + (i + 0.5) * link}" r="4.5" fill="#e6f1f2" stroke="${INK}" stroke-width="2.5"/>`)}<rect x="${x - 42}" y="106" width="84" height="26" rx="8" fill="url(#teal)" ${LINE}/><circle cx="${x - 24}" cy="100" r="9" fill="#e6f1f2" ${LINE}/><circle cx="${x + 24}" cy="100" r="9" fill="#e6f1f2" ${LINE}/>${t > 4.32 && t < 5.42 ? label(x, top + reach + 24) : ''}<path d="M${x - half} ${top + reach}H${x + half}" stroke="${INK}" stroke-width="11" stroke-linecap="round"/><path d="M${x - 7} ${top + reach}h14l10 20h-34z" fill="url(#red)" ${LINE}/>`,
    )
    fill(
      'pile',
      many(6, (i) => (i === 5 && t > 4.32 ? '' : label(1090 + (i % 2 ? 2 : -2), 331 - i * 5))),
    )
    set('pulley3', `rotate(${x * 3})`)
    set('pulley4', `rotate(${x * 3})`)
    set('cord', -x, 'stroke-dashoffset')
  }

  /** The press: a rack between two gears, and a ton on a rope that pulls it down. */
  function press(t: number, plate: number, hit: number) {
    const low = plate - 300
    set('ram', `translate(${PRESS} ${plate}) scale(${1 + hit * 0.05} ${1 - hit * 0.12})`)
    const tooth = TURN / 10 / 2
    for (const { side, gears } of pressGears) turnTrain(gears, side > 0 ? Math.PI - tooth - low / 40 : tooth + low / 40, set)
    set('weightRope', `M${PRESS + 82} ${plate - 44}V56M${PRESS + 100} 37H${PRESS + 262}M${PRESS + 281} 56V${264 - low}`, 'd')
    set('weight', `translate(${PRESS + 281} ${300 - low}) rotate(${boing(t, 7, 16, 3) * 9})`)
    set('pulley5', `rotate(${-low * 3})`)
    set('pulley6', `rotate(${-low * 3})`)
    let scraps = ''
    if (t > 7.72) {
      // (What was squeezed out at the edge flies off as it lifts.)
      scraps = many(9, (i) => {
        const v = through(t, 7.72 + i * 0.02, 8.5 + i * 0.02)
        const side = i % 2 ? 1 : -1
        if (v <= 0 || v >= 1) return ''
        return strand(
          i * 4,
          PRESS + side * (100 + v * (60 + i * 19)),
          BELT - Math.sin(v * 2.7) * (90 + i * 13) + v * v * 70,
          i * 50 + v * 500,
          0.75,
          1 - v ** 4,
        )
      })
    } else if (t > 7) {
      scraps = many(8, (i) => strand(i * 4, PRESS + (i % 2 ? 1 : -1) * (88 + i * 4), BELT + 12 - i * 2, i * 31, 0.55))
    }
    fill('scraps', scraps)
    fill(
      'steam',
      PUFFS.map(([from, x, y, side, up, size]) => {
        const v = through(t, from, from + 0.95)
        if (v <= 0 || v >= 1) return ''
        return `<circle cx="${x + side * Math.sqrt(v)}" cy="${y + up * v}" r="${size * (0.5 + v * 1.3)}" fill="#f2f8fa" stroke="${INK}" stroke-opacity=".5" stroke-width="2.5" opacity="${(1 - v) * 0.85}"/>`
      }).join(''),
    )
  }

  return {
    draw(t, w, h) {
      const x = along(t)
      const plate = pressAt(t)
      const hit = t > 7 ? Math.exp(-(t - 7) * 6) : 0
      const view = viewAt(t, w, h, Math.sin(t * 70) * 12 * hit)
      svg.setAttribute('viewBox', view.join(' '))
      whale(t)
      bucket(t)
      pot(t)
      squeeze(t)
      vinyl(t, x, plate)
      grabber(t)
      press(t, plate, hit)
      return { x: ((x - view[0]) / view[2]) * w, y: ((BELT - view[1]) / view[3]) * h, width: (186 * w) / view[2] }
    },
  }
}

/** Where the finished record is as it comes to you: its size, how far it's come (0 to 1), and
 * the transform that puts it there, from where it lay on the belt. */
export function recordAt(t: number, from: { x: number; y: number; width: number }, w: number, h: number) {
  const size = Math.min(w * 0.8, h * 0.86, 560)
  const f = through(t, GO, GO + 0.85)
  const come = 1 - (1 - f) ** 3
  const x = mix(from.x, w / 2, come) - size / 2
  const y = mix(from.y, h / 2, come) - size / 2 - Math.sin(f * 3.14) * h * 0.08
  const scale = mix(from.width / size, 1, come) + boing(t, GO + 0.6, 12, 5) * 0.05
  return {
    size,
    come: t >= GO ? come : 0,
    transform: `translate(${x}px, ${y}px) scale(${scale}) scaleY(${mix(0.25, 1, come)}) rotate(${(1 - come) * -560}deg)`,
  }
}

/** How much of the listening is done, for the number counting up under it. */
export const listenedAt = (t: number) => through(t, 0.6, 8.4)
