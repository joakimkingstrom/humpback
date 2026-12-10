/**
 * The made-up music in the screenshots: bands that poke fun at famous ones, their albums and
 * tracks, and a cartoon cover for each album (flat shapes, thick outlines). The covers nod to
 * the joke in each name; none copies a real record's artwork or logo.
 */

const INK = '#1c1d21'
/** A thick cartoon outline (thinner with `w`). */
const line = (w = 8, colour = INK) => `stroke="${colour}" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round"`
const svg = (body: string) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 600" width="600" height="600">${body}</svg>`
const bg = (fill: string) => `<rect width="600" height="600" fill="${fill}"/>`
const gradient = (id: string, a: string, b: string, vertical = true) =>
  `<defs><linearGradient id="${id}" x1="0" y1="0" x2="${vertical ? 0 : 1}" y2="${vertical ? 1 : 0}"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs>`
const FONT = {
  heavy: "'Arial Black', 'Helvetica Neue', Arial, sans-serif",
  hand: "'Marker Felt', 'Chalkboard SE', 'Comic Sans MS', cursive",
  script: "'Bradley Hand', 'Marker Felt', cursive",
  serif: "Didot, 'Bodoni 72', Georgia, serif",
  type: "'American Typewriter', 'Courier New', monospace",
  round: "Futura, 'Avenir Next', 'Helvetica Neue', sans-serif",
}
const text = (x: number, y: number, s: string, size: number, fill: string, font: string, anchor = 'start', more = '') =>
  `<text x="${x}" y="${y}" font-family="${font}" font-size="${size}" font-weight="bold" fill="${fill}" text-anchor="${anchor}" ${more}>${s}</text>`

/** A hamster (three bands have one): its head's middle at (x, y). */
function hamster(x: number, y: number, k = 1, headOnly = false) {
  const fur = '#e3a868'
  const belly = '#fbeedd'
  const body = headOnly
    ? ''
    : `<ellipse cx="0" cy="95" rx="100" ry="80" fill="${fur}" ${line()}/><ellipse cx="0" cy="110" rx="58" ry="52" fill="${belly}"/>` +
      `<ellipse cx="-45" cy="170" rx="22" ry="12" fill="#f4a3a8" ${line(6)}/><ellipse cx="45" cy="170" rx="22" ry="12" fill="#f4a3a8" ${line(6)}/>`
  return (
    `<g transform="translate(${x} ${y}) scale(${k})">${body}` +
    `<circle cx="-58" cy="-52" r="24" fill="${fur}" ${line()}/><circle cx="58" cy="-52" r="24" fill="${fur}" ${line()}/>` +
    `<circle cx="-58" cy="-52" r="11" fill="#f4a3a8"/><circle cx="58" cy="-52" r="11" fill="#f4a3a8"/>` +
    `<ellipse cx="0" cy="0" rx="85" ry="68" fill="${fur}" ${line()}/><ellipse cx="0" cy="22" rx="48" ry="36" fill="${belly}"/>` +
    `<circle cx="-30" cy="-12" r="8" fill="${INK}"/><circle cx="30" cy="-12" r="8" fill="${INK}"/>` +
    `<circle cx="-27" cy="-15" r="3" fill="white"/><circle cx="33" cy="-15" r="3" fill="white"/>` +
    `<ellipse cx="0" cy="8" rx="10" ry="7" fill="#e86d7a"/><path d="M-13 20 Q0 31 13 20" fill="none" ${line(5)}/>` +
    `<circle cx="-55" cy="16" r="13" fill="#f4a3a8" opacity=".7"/><circle cx="55" cy="16" r="13" fill="#f4a3a8" opacity=".7"/></g>`
  )
}

/** A cartoon face: two dot eyes and a mouth (`smile`, `frown`, `asleep`, `cross`). */
function face(x: number, y: number, mood: 'smile' | 'frown' | 'asleep' | 'cross' = 'smile', k = 1) {
  const eyes =
    mood === 'asleep'
      ? `<path d="M-26 -6 Q-17 2 -8 -6 M8 -6 Q17 2 26 -6" fill="none" ${line(5)}/>`
      : `<circle cx="-17" cy="-6" r="6" fill="${INK}"/><circle cx="17" cy="-6" r="6" fill="${INK}"/>`
  const brows = mood === 'cross' ? `<path d="M-30 -24 L-6 -14 M30 -24 L6 -14" ${line(6)}/>` : ''
  const mouth =
    mood === 'frown' || mood === 'cross'
      ? `<path d="M-14 22 Q0 10 14 22" fill="none" ${line(5)}/>`
      : `<path d="M-14 14 Q0 28 14 14" fill="none" ${line(5)}/>`
  return `<g transform="translate(${x} ${y}) scale(${k})">${eyes}${brows}${mouth}</g>`
}

const COVERS = {
  zucchini: () =>
    svg(
      bg('#f3efe6') +
        `<g transform="rotate(-35 300 330)"><rect x="90" y="265" width="420" height="130" rx="65" fill="#3c8a3e" ${line()}/>` +
        `<path d="M135 300 Q300 282 470 300" stroke="#7cc26b" stroke-width="12" fill="none" stroke-linecap="round"/>` +
        `<path d="M150 352 Q300 366 455 352" stroke="#2a6b2e" stroke-width="10" fill="none" stroke-linecap="round"/>` +
        `<rect x="500" y="303" width="56" height="54" rx="14" fill="#8a9a3b" ${line()}/><circle cx="96" cy="330" r="20" fill="#e8c34a" ${line(6)}/></g>` +
        `<circle cx="455" cy="150" r="70" fill="#f2c94c" ${line()}/>` +
        text(455, 135, 'GRATE', 22, INK, FONT.heavy, 'middle') +
        text(455, 162, 'SLOWLY', 22, INK, FONT.heavy, 'middle') +
        text(455, 189, 'AND SEE', 22, INK, FONT.heavy, 'middle') +
        `<path d="M500 102 L522 82" ${line(5)}/>` +
        text(560, 560, 'satin tube', 40, INK, FONT.script, 'end'),
    ),
  seagull: () =>
    svg(
      bg('#9fd3e6') +
        `<g transform="rotate(-4 300 300)"><rect x="90" y="60" width="420" height="480" rx="8" fill="#fbfaf6" ${line(6)}/>` +
        `<rect x="120" y="90" width="360" height="330" fill="#cfe9f5"/><rect x="120" y="345" width="360" height="75" fill="#5aa9d6"/>` +
        `<circle cx="425" cy="150" r="32" fill="#ffd25a"/>` +
        `<path d="M318 330 L312 372 M352 330 L360 372" ${line(6)}/>` +
        `<ellipse cx="300" cy="295" rx="88" ry="52" fill="white" ${line()}/>` +
        `<path d="M235 290 Q290 238 345 300 Q290 300 235 290Z" fill="#b9c2c9" ${line(6)}/>` +
        `<circle cx="370" cy="235" r="40" fill="white" ${line()}/>` +
        `<path d="M404 236 L448 248 L404 258Z" fill="#f2a13b" ${line(6)}/><circle cx="382" cy="226" r="6" fill="${INK}"/>` +
        [
          [338, 198],
          [362, 190],
          [386, 196],
          [326, 220],
          [322, 246],
          [328, 270],
        ]
          .map(([cx, cy]) => `<circle cx="${cx}" cy="${cy}" r="17" fill="#f4f1ea" ${line(5)}/>`)
          .join('') +
        `<rect x="120" y="90" width="360" height="330" fill="none" ${line(5)}/>` +
        text(300, 500, '1689', 72, INK, FONT.hand, 'middle') +
        `</g>`,
    ),
  blimp: () =>
    svg(
      gradient('sky', '#bcd9e8', '#eef6f8') +
        `<rect width="600" height="600" fill="url(#sky)"/><rect y="480" width="600" height="120" fill="#3f7fa6"/>` +
        `<path d="M120 470 Q160 430 200 470 M380 470 Q420 430 460 470" fill="none" stroke="white" stroke-width="7" stroke-linecap="round"/>` +
        `<path d="M372 315 L400 470" ${line(5)}/><path d="M400 470 L400 520 M378 500 Q400 530 422 500 M386 480 H414" fill="none" ${line(7)}/>` +
        `<g transform="rotate(16 300 240)">` +
        `<path d="M118 225 L68 175 L95 240Z M118 255 L68 305 L95 240Z" fill="#7d868e" ${line()}/>` +
        `<ellipse cx="300" cy="240" rx="200" ry="85" fill="#9aa3ab" ${line()}/>` +
        `<path d="M220 160 Q200 240 220 320 M300 155 Q285 240 300 325 M380 160 Q370 240 380 320" fill="none" stroke="#6f777e" stroke-width="5"/>` +
        Array.from(
          { length: 18 },
          (_, i) => `<circle cx="${150 + (i % 6) * 55}" cy="${200 + Math.floor(i / 6) * 40}" r="5" fill="#5d656c"/>`,
        ).join('') +
        `<rect x="270" y="318" width="80" height="32" rx="6" fill="#5d656c" ${line(6)}/></g>` +
        `<path d="M150 90 L230 70 M140 120 L210 104 M170 150 L240 132" stroke="white" stroke-width="7" stroke-linecap="round"/>` +
        text(40, 70, 'STEEL BLIMP II', 40, INK, FONT.heavy),
    ),
  keyboard: () =>
    svg(
      bg('#1d1d1d') +
        `<rect x="70" y="20" width="510" height="470" fill="#bdbab3"/>` +
        `<path d="M310 330 L285 445 M350 330 L380 445" ${line(14)}/>` +
        `<path d="M300 225 L255 120 M360 225 L405 108" ${line(14)}/>` +
        `<rect x="290" y="210" width="80" height="125" rx="16" fill="#2b2b2b" ${line()}/>` +
        `<circle cx="330" cy="175" r="42" fill="#f1d1b5" ${line()}/>` +
        face(330, 178, 'cross', 0.9) +
        `<g transform="rotate(-12 330 90)"><rect x="215" y="62" width="230" height="60" rx="8" fill="#ececec" ${line()}/>` +
        Array.from(
          { length: 16 },
          (_, i) => `<rect x="${228 + (i % 8) * 26}" y="${72 + Math.floor(i / 8) * 22}" width="20" height="16" rx="3" fill="#cfcfcf"/>`,
        ).join('') +
        `</g>` +
        [
          [140, 90, 'Q', -20],
          [470, 200, 'Z', 25],
          [175, 230, '?', 10],
          [500, 70, '!', -15],
          [150, 360, '@', 18],
        ]
          .map(
            ([x, y, k, r]) =>
              `<g transform="rotate(${r} ${x} ${y})"><rect x="${Number(x) - 20}" y="${Number(y) - 20}" width="40" height="40" rx="6" fill="#ececec" ${line(5)}/>${text(Number(x), Number(y) + 10, String(k), 26, INK, FONT.heavy, 'middle')}</g>`,
          )
          .join('') +
        `<text x="52" y="30" transform="rotate(90 52 30)" font-family="${FONT.heavy}" font-size="78" font-weight="bold" fill="#f08bb0">LONDON</text>` +
        text(80, 575, 'TEXTING', 96, '#5fbf6a', FONT.heavy),
    ),
  pills: () => {
    const pill = (x: number, r: number) =>
      `<g transform="translate(${x} 320) rotate(${r})">` +
      `<rect x="-55" y="-130" width="110" height="260" rx="55" fill="#f7f4ee"/>` +
      `<path d="M-55 0 V-75 A55 55 0 0 1 55 -75 V0Z" fill="#e0464f"/>` +
      `<rect x="-55" y="-130" width="110" height="260" rx="55" fill="none" ${line()}/><path d="M-55 0 H55" ${line(6)}/>` +
      `<rect x="-62" y="-62" width="124" height="34" rx="6" fill="${INK}"/><path d="M58 -50 L92 -70 M58 -40 L95 -36" ${line(7)}/>` +
      `<path d="M-20 40 Q0 58 20 40" fill="none" ${line(6)}/></g>`
    return svg(bg('#1f2235') + pill(210, -12) + pill(400, 12) + text(300, 90, 'DOUBLE BLIND', 50, '#f7f4ee', FONT.heavy, 'middle'))
  },
  pebbles: () => {
    const chair = (x: number) =>
      `<path d="M${x - 70} 470 L${x + 50} 300 M${x + 70} 470 L${x - 30} 330" ${line(10, '#a9713c')}/>` +
      `<path d="M${x - 50} 330 L${x + 45} 330 L${x + 60} 450 L${x - 45} 450Z" fill="url(#stripe)" ${line(6)}/>`
    const pebble = (x: number, y: number, tint: string) =>
      `<ellipse cx="${x}" cy="${y}" rx="58" ry="46" fill="${tint}" ${line()}/>` +
      `<circle cx="${x - 20}" cy="${y - 8}" r="15" fill="${INK}"/><circle cx="${x + 20}" cy="${y - 8}" r="15" fill="${INK}"/><path d="M${x - 6} ${y - 8} H${x + 6}" ${line(5)}/>` +
      `<path d="M${x - 14} ${y + 16} Q${x} ${y + 28} ${x + 14} ${y + 16}" fill="none" ${line(5)}/>`
    return svg(
      `<defs><pattern id="stripe" width="30" height="30" patternUnits="userSpaceOnUse"><rect width="15" height="30" fill="#e2483d"/><rect x="15" width="15" height="30" fill="#fbf3e4"/></pattern></defs>` +
        bg('#f3d36b') +
        `<rect y="470" width="600" height="130" fill="#e7bf57"/>` +
        chair(130) +
        chair(300) +
        chair(470) +
        pebble(130, 380, '#9ea3a6') +
        pebble(300, 380, '#b5aea4') +
        pebble(470, 380, '#8d9396') +
        `<path d="M560 470 V120" ${line(10)}/><rect x="510" y="70" width="80" height="80" rx="10" fill="#2f6fd6" ${line(6)}/>` +
        text(550, 132, 'P', 62, 'white', FONT.heavy, 'middle') +
        text(40, 80, 'STAYCATION', 44, INK, FONT.hand) +
        text(40, 128, 'ON SIDE STREET', 36, INK, FONT.hand),
    )
  },
  teabag: () =>
    svg(
      gradient('tea', '#e8643c', '#f2a046', false) +
        `<rect width="600" height="600" fill="url(#tea)"/>` +
        Array.from(
          { length: 7 },
          (_, i) =>
            `<path d="M-20 ${120 + i * 55} C 150 ${60 + i * 55}, 260 ${200 + i * 55}, 620 ${90 + i * 60}" fill="none" stroke="#fff4e0" stroke-opacity=".35" stroke-width="10"/>`,
        ).join('') +
        `<path d="M300 380 Q320 220 420 140" fill="none" ${line(4)}/><rect x="400" y="100" width="60" height="50" rx="6" fill="#fff4e0" ${line(6)}/>` +
        `<path d="M200 380 H400 L380 500 Q300 530 220 500Z" fill="#fff4e0" ${line()}/><path d="M400 405 Q450 410 440 450 Q430 480 390 470" fill="none" ${line()}/>` +
        `<ellipse cx="300" cy="384" rx="98" ry="14" fill="#b5652a"/>` +
        text(40, 70, 'wild rooibok', 34, '#fff4e0', FONT.round) +
        text(40, 570, 'STEEPING', 52, '#fff4e0', FONT.round),
    ),
  admins: () => {
    const admin = (x: number, cape: string) =>
      `<path d="M${x - 60} 250 L${x - 100} 470 L${x + 100} 470 L${x + 60} 250Z" fill="${cape}" ${line()}/>` +
      `<rect x="${x - 45}" y="240" width="90" height="170" rx="20" fill="#3a3f55" ${line()}/>` +
      `<path d="M${x - 15} 250 L${x} 300 L${x + 15} 250" fill="white" ${line(5)}/>` +
      `<circle cx="${x}" cy="195" r="50" fill="#f1d1b5" ${line()}/>` +
      `<circle cx="${x - 20}" cy="190" r="20" fill="${INK}"/><circle cx="${x + 20}" cy="190" r="20" fill="${INK}"/><circle cx="${x - 20}" cy="190" r="9" fill="#7fc8f8"/><circle cx="${x + 20}" cy="190" r="9" fill="#7fc8f8"/>` +
      `<path d="M${x - 14} 222 Q${x} 232 ${x + 14} 222" fill="none" ${line(5)}/>`
    const paper = (x: number, y: number, r: number) =>
      `<g transform="rotate(${r} ${x} ${y})"><rect x="${x - 28}" y="${y - 36}" width="56" height="72" fill="white" ${line(5)}/><path d="M${x - 16} ${y - 18} H${x + 16} M${x - 16} ${y - 4} H${x + 16} M${x - 16} ${y + 10} H${x + 6}" ${line(4)}/></g>`
    return svg(
      bg('#7b5bd6') +
        Array.from({ length: 12 }, (_, i) => {
          const a = (i / 12) * Math.PI * 2
          const b = a + 0.18
          return `<path d="M300 300 L${300 + 600 * Math.cos(a)} ${300 + 600 * Math.sin(a)} L${300 + 600 * Math.cos(b)} ${300 + 600 * Math.sin(b)}Z" fill="#8f73e0"/>`
        }).join('') +
        admin(200, '#e0464f') +
        admin(400, '#f2c94c') +
        paper(80, 330, -20) +
        paper(520, 300, 18) +
        paper(110, 160, 12) +
        paper(500, 150, -14) +
        paper(300, 520, 6) +
        text(300, 100, 'ADMN', 84, 'white', FONT.round, 'middle'),
    )
  },
  hutch: () =>
    svg(
      bg('#f6c7d0') +
        `<rect y="470" width="600" height="130" fill="#9ed39a"/>` +
        `<path d="M200 360 H400 L300 470Z" fill="#d9534f" ${line()}/>` +
        `<rect x="215" y="230" width="170" height="130" fill="#f5efe2" ${line()}/>` +
        `<rect x="285" y="230" width="40" height="62" fill="#a9713c" ${line(6)}/><rect x="230" y="300" width="40" height="36" fill="#9fd3e6" ${line(6)}/><rect x="340" y="300" width="34" height="36" fill="#9fd3e6" ${line(6)}/>` +
        hamster(300, 130, 0.62) +
        text(300, 70, "Furry's Hutch", 52, INK, FONT.hand, 'middle') +
        text(300, 560, 'furry vibes', 30, INK, FONT.round, 'middle'),
    ),
  spoon: () =>
    svg(
      bg('#111214') +
        `<path d="M0 340 L262 300" stroke="white" stroke-width="9"/>` +
        ['#e0464f', '#f2913d', '#f2d43d', '#4caf50', '#3d7fd6', '#8b5bd6']
          .map((c, i) => `<path d="M330 300 L600 ${250 + i * 26}" stroke="${c}" stroke-width="16"/>`)
          .join('') +
        `<g transform="rotate(-25 300 300)"><rect x="288" y="345" width="24" height="200" rx="12" fill="#c9ced3" stroke="#f4f4f4" stroke-width="6"/>` +
        `<ellipse cx="300" cy="290" rx="62" ry="86" fill="#c9ced3" stroke="#f4f4f4" stroke-width="6"/><ellipse cx="285" cy="270" rx="18" ry="40" fill="white" opacity=".5"/></g>`,
    ),
  goldfish: () =>
    svg(
      gradient('sea', '#2b86cf', '#0b3a66') +
        `<rect width="600" height="600" fill="url(#sea)"/>` +
        Array.from(
          { length: 5 },
          (_, i) => `<path d="M${-40 + i * 140} 60 q35 -20 70 0 t70 0" fill="none" stroke="white" stroke-opacity=".3" stroke-width="6"/>`,
        ).join('') +
        `<path d="M370 0 V275" stroke="white" stroke-width="3"/><path d="M370 275 V300 Q370 322 350 318" fill="none" stroke="#d8dde2" stroke-width="6" stroke-linecap="round"/>` +
        `<g transform="rotate(-8 370 300)"><rect x="300" y="300" width="140" height="70" rx="6" fill="#f7e27a" ${line(6)}/><rect x="310" y="310" width="120" height="50" fill="none" stroke="${INK}" stroke-width="3" stroke-dasharray="8 6"/>` +
        text(370, 345, '10% OFF', 26, INK, FONT.heavy, 'middle') +
        `</g>` +
        `<path d="M95 420 L40 380 L50 460Z" fill="#f28c28" ${line()}/>` +
        `<ellipse cx="170" cy="420" rx="85" ry="52" fill="#f28c28" ${line()}/><path d="M160 380 Q175 350 200 375" fill="#f5a54a" ${line(6)}/>` +
        `<circle cx="215" cy="408" r="9" fill="${INK}"/><path d="M248 425 Q256 430 248 436" fill="none" ${line(5)}/>` +
        `<circle cx="275" cy="370" r="9" fill="none" stroke="white" stroke-width="4"/><circle cx="292" cy="335" r="6" fill="none" stroke="white" stroke-width="4"/>`,
    ),
  snails: () => {
    const snail = (x: number) =>
      `<g transform="translate(${x} 450) scale(.78) translate(${-x} -450)"><path d="M${x - 60} 450 Q${x - 60} 425 ${x - 20} 425 H${x + 50} Q${x + 75} 425 ${x + 70} 400 L${x + 62} 362 M${x + 70} 400 L${x + 86} 366" fill="#c7d36f" ${line(6)}/>` +
      `<circle cx="${x + 62}" cy="358" r="7" fill="${INK}"/><circle cx="${x + 87}" cy="362" r="7" fill="${INK}"/>` +
      `<circle cx="${x - 5}" cy="395" r="44" fill="#d99a4e" ${line(6)}/><path d="M${x - 5} 395 m0 -8 a8 8 0 1 1 -8 8 a16 16 0 1 1 16 16 a24 24 0 1 1 -24 -24" fill="none" ${line(4)}/></g>`
    return svg(
      bg('#a8d8ea') +
        `<rect y="250" width="600" height="350" fill="#8b8f94"/><path d="M0 250 H600" stroke="#6fbf5b" stroke-width="30"/>` +
        Array.from({ length: 8 }, (_, i) => `<rect x="${20 + i * 75}" y="420" width="45" height="80" fill="#f4f4f4"/>`).join('') +
        `<circle cx="480" cy="110" r="45" fill="#fff6c2"/>` +
        [95, 235, 375, 515].map(snail).join(''),
    )
  },
  toaster: () =>
    svg(
      bg('#7fa3b8') +
        `<path d="M110 500 H490 L540 560 H60Z" fill="#c9ced3" ${line()}/><rect x="150" y="300" width="300" height="200" rx="10" fill="#2d3540" ${line()}/>` +
        `<rect x="235" y="250" width="190" height="150" rx="22" fill="#d7dde2" ${line()}/>` +
        `<path d="M270 255 Q268 170 300 170 Q332 170 330 255" fill="#e3b36a" ${line(6)}/>` +
        `<rect x="262" y="243" width="76" height="16" rx="6" fill="#4a535e"/><rect x="350" y="243" width="56" height="16" rx="6" fill="#4a535e"/>` +
        face(330, 330, 'frown') +
        `<path d="M300 336 Q292 352 300 360 Q308 352 300 336Z" fill="#7fc8f8" ${line(3)}/>` +
        text(300, 80, 'FINE,', 52, INK, FONT.type, 'middle') +
        text(300, 135, 'CALCULATOR', 52, INK, FONT.type, 'middle'),
    ),
  monks: () => {
    const monk = (x: number) =>
      `<path d="M${x - 70} 520 L${x - 45} 330 H${x + 45} L${x + 70} 520Z" fill="#8a5a2b" ${line()}/>` +
      `<circle cx="${x}" cy="270" r="68" fill="#d6d9de" ${line()}/><rect x="${x - 52}" y="248" width="104" height="44" rx="20" fill="#22252b"/>` +
      `<path d="M${x - 40} 268 H${x + 40}" stroke="#f2c94c" stroke-width="6" stroke-linecap="round"/>`
    return svg(
      bg('#0c0c10') +
        Array.from({ length: 14 }, (_, i) => {
          const x = (i * 137) % 580
          const y = 30 + ((i * 89) % 220)
          return `<path d="M${x} ${y - 12} L${x + 4} ${y - 4} L${x + 12} ${y} L${x + 4} ${y + 4} L${x} ${y + 12} L${x - 4} ${y + 4} L${x - 12} ${y} L${x - 4} ${y - 4}Z" fill="#f2c94c"/>`
        }).join('') +
        monk(130) +
        monk(280) +
        `<rect x="370" y="300" width="190" height="220" rx="14" fill="#eef0f2" ${line()}/><circle cx="465" cy="420" r="66" fill="#6aa9e0" ${line()}/>` +
        `<circle cx="445" cy="400" r="12" fill="white" opacity=".8"/><circle cx="480" cy="438" r="9" fill="white" opacity=".8"/><circle cx="400" cy="330" r="8" fill="#f2c94c"/>` +
        text(300, 575, 'RANDOM EXCESS LAUNDRY', 34, '#f2c94c', FONT.round, 'middle'),
    )
  },
  donkey: () =>
    svg(
      bg('#14203d') +
        Array.from(
          { length: 22 },
          (_, i) => `<circle cx="${(i * 173) % 600}" cy="${(i * 97) % 300}" r="${2 + (i % 3)}" fill="white"/>`,
        ).join('') +
        `<circle cx="480" cy="110" r="50" fill="#f6efc6"/><circle cx="500" cy="95" r="48" fill="#14203d"/>` +
        `<path d="M40 600 L120 430 L220 470 L300 380 L420 450 L560 410 L600 600Z" fill="#e9f4fb" ${line()}/>` +
        `<path d="M250 250 L232 140 L280 225Z M330 250 L360 140 L310 225Z" fill="#9b9b9b" ${line()}/>` +
        `<ellipse cx="295" cy="290" rx="70" ry="85" fill="#9b9b9b" ${line()}/><ellipse cx="295" cy="345" rx="52" ry="40" fill="#d8d2c6" ${line(6)}/>` +
        `<circle cx="275" cy="345" r="6" fill="${INK}"/><circle cx="315" cy="345" r="6" fill="${INK}"/><circle cx="268" cy="275" r="8" fill="${INK}"/><circle cx="322" cy="275" r="8" fill="${INK}"/>` +
        `<path d="M222 390 Q295 420 368 390 L372 412 Q295 445 218 412Z" fill="#e0464f" ${line(6)}/><path d="M345 410 L360 470 L330 465Z" fill="#e0464f" ${line(6)}/>` +
        text(40, 130, 'PM', 120, 'white', FONT.round),
    ),
  snores: () => {
    const rows = Array.from({ length: 16 }, (_, r) => {
      const y = 110 + r * 20
      const h = 12 + 40 * Math.sin((r / 15) * Math.PI)
      return `<path d="M130 ${y} H240 Q260 ${y} 270 ${y - h * 0.4} T300 ${y - h} T330 ${y - h * 0.4} Q340 ${y} 360 ${y} H470" fill="#0b0b0d" stroke="white" stroke-width="3"/>`
    }).join('')
    return svg(
      bg('#0b0b0d') +
        rows +
        `<path d="M235 520 Q230 450 300 450 Q370 450 365 505 Q362 530 330 530 H250 Q236 530 235 520Z" fill="#0b0b0d" stroke="white" stroke-width="5"/>` +
        `<path d="M250 470 L245 440 L270 455 M330 455 L355 440 L350 470" fill="none" stroke="white" stroke-width="5" stroke-linejoin="round"/>` +
        `<path d="M275 490 Q285 498 295 490 M305 490 Q315 498 325 490" fill="none" stroke="white" stroke-width="4" stroke-linecap="round"/>` +
        text(390, 470, 'z', 30, 'white', FONT.round) +
        text(415, 440, 'z', 38, 'white', FONT.round) +
        text(445, 400, 'Z', 48, 'white', FONT.round),
    )
  },
  sandwiches: () => {
    const sandwich = (x: number, flip: boolean) =>
      `<g transform="translate(${x} 330) scale(${flip ? -1 : 1} 1)"><path d="M-110 120 L0 -140 L110 120Z" fill="#e9c27d" ${line()}/>` +
      `<path d="M-95 95 Q-50 80 0 95 T95 95" fill="none" stroke="#6fbf5b" stroke-width="14"/><path d="M-80 108 H80" stroke="#e0464f" stroke-width="10"/>` +
      `<path d="M-110 120 L0 -140 L110 120Z" fill="none" stroke="#b5803c" stroke-width="10" stroke-linejoin="round"/></g>`
    return svg(
      bg('#f5e6c8') +
        sandwich(190, false) +
        sandwich(410, true) +
        face(190, 330) +
        face(410, 330, 'smile') +
        `<path d="M250 260 Q300 230 330 260 M260 230 Q300 195 340 230" fill="none" ${line(5)}/>` +
        text(300, 175, 'psst', 34, INK, FONT.hand, 'middle') +
        text(300, 90, 'TEA', 80, INK, FONT.hand, 'middle') +
        text(300, 560, 'fleetwood snack', 30, INK, FONT.round, 'middle'),
    )
  },
  opera: () =>
    svg(
      bg('#9e1b2c') +
        Array.from(
          { length: 10 },
          (_, i) => `<path d="M${30 + i * 60} 0 Q${10 + i * 60} 300 ${30 + i * 60} 600" fill="none" stroke="#7a1221" stroke-width="12"/>`,
        ).join('') +
        `<circle cx="300" cy="340" r="62" fill="#f1d1b5" ${line()}/>` +
        face(300, 345, 'asleep') +
        `<path d="M262 285 L268 250 L285 272 L300 245 L315 272 L332 250 L338 285Z" fill="#f2c94c" ${line(6)}/>` +
        `<path d="M120 420 Q300 360 480 420 L460 520 Q300 560 140 520Z" fill="#d4a437" ${line()}/>` +
        `<path d="M150 450 Q300 410 450 450" fill="none" stroke="#a87e22" stroke-width="8"/>` +
        text(400, 270, 'z', 34, '#f2c94c', FONT.serif) +
        text(425, 235, 'z', 44, '#f2c94c', FONT.serif) +
        text(455, 190, 'Z', 56, '#f2c94c', FONT.serif) +
        text(300, 90, 'A NAP AT THE OPERA', 40, '#f2c94c', FONT.serif, 'middle') +
        text(300, 135, 'duchess', 30, '#f6e3c6', FONT.serif, 'middle'),
    ),
  cable: () =>
    svg(
      bg('#d8c7a6') +
        text(50, 210, 'USB', 130, '#6b5a3c', FONT.heavy) +
        `<path d="M372 90 L330 170 L362 170 L332 250 L410 150 L375 150 L402 90Z" fill="#f2c94c" ${line(6)}/>` +
        text(420, 210, 'C', 130, '#6b5a3c', FONT.heavy) +
        text(52, 290, 'BACK IN BEIGE', 44, INK, FONT.heavy) +
        `<path d="M30 560 C 150 560, 160 420, 280 450 S 420 540, 470 430" fill="none" stroke="${INK}" stroke-width="30" stroke-linecap="round"/>` +
        `<path d="M30 560 C 150 560, 160 420, 280 450 S 420 540, 470 430" fill="none" stroke="#efe6d4" stroke-width="16" stroke-linecap="round"/>` +
        `<g transform="rotate(-30 485 400)"><rect x="455" y="370" width="60" height="80" rx="14" fill="#efe6d4" ${line()}/><rect x="467" y="322" width="36" height="54" rx="16" fill="#b8bcc2" ${line(6)}/></g>`,
    ),
  umbrella: () =>
    svg(
      bg('#8e9aa6') +
        Array.from({ length: 30 }, (_, i) => {
          const x = (i * 83) % 640
          const y = (i * 151) % 560
          return `<path d="M${x} ${y} l-14 34" stroke="white" stroke-opacity=".5" stroke-width="4" stroke-linecap="round"/>`
        }).join('') +
        `<ellipse cx="300" cy="530" rx="160" ry="22" fill="#7a8590"/>` +
        `<path d="M300 280 V470 Q300 500 272 500 Q248 500 248 476" fill="none" ${line(10)}/>` +
        `<path d="M120 290 Q300 60 480 290 Q450 268 420 290 Q390 268 360 290 Q330 268 300 290 Q270 268 240 290 Q210 268 180 290 Q150 268 120 290Z" fill="#f4c430" ${line()}/>` +
        `<path d="M300 140 V125" ${line(10)}/>` +
        text(300, 585, 'umbrellas', 34, 'white', FONT.round, 'middle'),
    ),
  hammock: () =>
    svg(
      gradient('dusk', '#f6a04d', '#e0603a') +
        `<rect width="600" height="600" fill="url(#dusk)"/><circle cx="300" cy="260" r="80" fill="#ffd27a"/>` +
        `<path d="M0 470 Q300 400 600 470 V600 H0Z" fill="#e8b46a"/>` +
        `<path d="M150 470 V230 M150 330 H100 V280 M150 300 H200 V250 M450 470 V240 M450 320 H500 V270 M450 350 H400 V310" fill="none" stroke="#3f8a4a" stroke-width="38" stroke-linecap="round"/>` +
        `<path d="M170 330 Q300 430 430 330" fill="none" stroke="#e44c4c" stroke-width="16"/><path d="M170 330 Q300 410 430 330" fill="none" stroke="#fbf3e4" stroke-width="6" stroke-dasharray="14 10"/>` +
        text(300, 70, "(WHAT'S THE PLAN)", 32, '#3b1f10', FONT.round, 'middle') +
        text(300, 115, 'AFTERNOON NAP', 46, '#3b1f10', FONT.round, 'middle') +
        text(300, 565, 'mirage', 30, '#3b1f10', FONT.round, 'middle'),
    ),
  tablecloth: () =>
    svg(
      `<defs><pattern id="check" width="80" height="80" patternUnits="userSpaceOnUse"><rect width="80" height="80" fill="#fbf3e4"/><rect width="40" height="40" fill="#d9363e"/><rect x="40" y="40" width="40" height="40" fill="#d9363e"/><rect x="40" width="40" height="40" fill="#e98a8e"/><rect y="40" width="40" height="40" fill="#e98a8e"/></pattern></defs>` +
        `<rect width="600" height="600" fill="url(#check)"/>` +
        hamster(300, 250, 1.25) +
        `<rect x="30" y="520" width="300" height="56" rx="10" fill="#fbf3e4" ${line(5)}/>` +
        text(180, 558, 'the beige polka dots', 24, INK, FONT.round, 'middle'),
    ),
  bed: () =>
    svg(
      bg('#3b6fb6') +
        `<rect x="40" y="200" width="40" height="320" rx="10" fill="#a9713c" ${line()}/><rect x="60" y="380" width="480" height="70" rx="10" fill="#f5efe2" ${line()}/>` +
        `<path d="M60 380 Q80 290 200 300 H480 Q530 300 520 380Z" fill="#f2c94c" ${line()}/>` +
        Array.from(
          { length: 9 },
          (_, i) => `<circle cx="${150 + (i % 5) * 75}" cy="${330 + Math.floor(i / 5) * 30}" r="7" fill="#e0464f"/>`,
        ).join('') +
        `<ellipse cx="110" cy="320" rx="52" ry="30" fill="white" ${line()}/>` +
        `<path d="M520 335 Q570 330 572 300 Q560 280 540 290 L520 300Z M520 370 Q575 368 578 340 Q566 320 545 330 L520 340Z" fill="#f1c9a5" ${line(6)}/>` +
        `<rect x="60" y="450" width="20" height="70" fill="#a9713c" ${line(6)}/><rect x="510" y="450" width="20" height="70" fill="#a9713c" ${line(6)}/>` +
        text(300, 110, 'REMAIN IN BED', 52, '#f5efe2', FONT.heavy, 'middle') +
        text(300, 160, 'mumbling feet', 32, '#f2c94c', FONT.round, 'middle'),
    ),
  werewolf: () =>
    svg(
      bg('#cfe3ef') +
        `<rect y="380" width="600" height="220" fill="#6fbf5b"/>` +
        Array.from({ length: 5 }, (_, i) => `<rect x="${i * 130}" y="380" width="65" height="220" fill="#7fcb6a"/>`).join('') +
        `<rect x="30" y="250" width="150" height="130" fill="#f5efe2" ${line()}/><path d="M15 255 L105 180 L195 255Z" fill="#d9534f" ${line()}/><rect x="90" y="310" width="36" height="70" fill="#a9713c" ${line(6)}/>` +
        `<rect x="420" y="430" width="120" height="60" rx="8" fill="#e0464f" ${line()}/><circle cx="440" cy="500" r="18" fill="${INK}"/><circle cx="520" cy="500" r="18" fill="${INK}"/>` +
        `<path d="M430 435 L370 330" ${line(10)}/>` +
        `<path d="M300 500 L310 420 M350 500 L340 420" ${line(16)}/><rect x="285" y="300" width="80" height="130" rx="24" fill="#7d7d85" ${line()}/>` +
        `<path d="M350 340 L375 330" ${line(14)}/>` +
        `<path d="M290 200 L280 150 L310 185Z M350 200 L365 150 L335 185Z" fill="#7d7d85" ${line(6)}/>` +
        `<circle cx="322" cy="240" r="52" fill="#7d7d85" ${line()}/><path d="M340 250 L392 262 L345 280Z" fill="#a9a9b0" ${line(6)}/>` +
        `<circle cx="310" cy="230" r="6" fill="${INK}"/><circle cx="388" cy="264" r="6" fill="${INK}"/>` +
        text(300, 70, 'Modern Vampires', 42, INK, FONT.serif, 'middle', 'font-style="italic"') +
        text(300, 115, 'of the Suburbs', 36, INK, FONT.serif, 'middle', 'font-style="italic"'),
    ),
  hamsterz: () =>
    svg(
      bg('#2b2b3d') +
        `<path d="M0 470 H600" stroke="#4a4a63" stroke-width="200"/>` +
        [90, 230, 370, 510]
          .map(
            (x, i) =>
              hamster(x, 330, 0.62, true) +
              (i % 2 === 0
                ? `<path d="M${x - 60} 300 Q${x} 240 ${x + 60} 300" fill="none" ${line(10, '#e0464f')}/><rect x="${x - 72}" y="295" width="22" height="34" rx="8" fill="#e0464f" ${line(5)}/><rect x="${x + 50}" y="295" width="22" height="34" rx="8" fill="#e0464f" ${line(5)}/>`
                : `<rect x="${x - 50}" y="270" width="100" height="20" rx="8" fill="#7fc8f8" ${line(5)}/>`),
          )
          .join('') +
        text(300, 130, 'HAMSTERZ', 86, '#f2c94c', FONT.hand, 'middle', 'transform="rotate(-4 300 110)"') +
        text(300, 540, 'TUESDAY DAYS', 40, '#f5efe2', FONT.round, 'middle'),
    ),
  plaster: () =>
    svg(
      bg('#f2d5d0') +
        `<path d="M0 140 L90 170 L130 130 L210 190 L250 160 M600 360 L520 330 L480 380 L400 350 L360 400 L300 380 M120 600 L150 520 L110 480 L160 420" fill="none" stroke="#8a6a62" stroke-width="5" stroke-linejoin="round"/>` +
        `<circle cx="300" cy="300" r="110" fill="none" stroke="#e0464f" stroke-width="12"/>` +
        `<path d="M262 270 V290 M338 270 V290" stroke="#e0464f" stroke-width="12" stroke-linecap="round"/><path d="M245 330 Q300 380 355 330" fill="none" stroke="#e0464f" stroke-width="12" stroke-linecap="round"/>` +
        `<path d="M380 470 Q395 520 380 560 M410 480 Q400 525 420 560" fill="none" stroke="#c9b0aa" stroke-width="10" stroke-linecap="round"/>` +
        text(300, 90, 'the plaster', 50, INK, FONT.script, 'middle') +
        text(560, 560, 'MILD CRUMBLING', 30, '#8a6a62', FONT.type, 'end'),
    ),
}

export type Album = { artist: string; title: string; year: number; genre: string; tracks: string[]; art: string }

// [artist, album, year, genre, tracks, cover]: the first plays in the screenshots, the first
// nine are the ones on Play's home, the rest fill out the library.
const RAW: [string, string, number, string, string[], keyof typeof COVERS][] = [
  [
    'Satin Tube',
    'Grate Slowly and See',
    1967,
    'Art Rock',
    [
      'Walk on the Mild Side',
      'Sunday Afternoon',
      'Waiting for My Plumber',
      'Pale Green Eyes',
      "I'll Be Your Microwave",
      'Femme Fatigue',
      'Run Run Run Errands',
      'Venus in Fleece',
    ],
    'zucchini',
  ],
  ['Seamstress Hasty', '1689', 2014, 'Pop', ['Iron It Flat', 'Blank Spreadsheet', 'Hemline', 'Pro-Sidekick', 'Cruel Autumn'], 'seagull'],
  [
    'Steel Blimp',
    'Steel Blimp II',
    1969,
    'Hard Rock',
    ['Escalator to Purgatory', 'A Fair Amount of Fondness', 'Commuter Song', 'Beige Cat', 'Cashmere'],
    'blimp',
  ],
  [
    'The Skirmish',
    'London Texting',
    1979,
    'Punk',
    ['London Texting', 'Should I Stay or Should I Log Off', 'Rock the Casserole', 'I Fought the Lawn', 'Bus Mildly Late'],
    'keyboard',
  ],
  [
    'Double Blind',
    "Without You I'm Nothing in Particular",
    1998,
    'Alternative',
    ['Impure Afternoon', 'Every Him Every Her', 'Special Offer', 'The Slightly Sour Middle', 'Song to Say Hello'],
    'pills',
  ],
  [
    'Stationary Pebbles',
    'Staycation on Side Street',
    1972,
    'Rock',
    ['Paint It Eggshell', '(I Can Get Some) Mild Contentment', 'Gimme Shelf Space', 'Calm Ponies', 'Switch Me Off and On Again'],
    'pebbles',
  ],
  [
    'Wild Rooibok',
    'Steeping',
    2015,
    'Psychedelic',
    ['The More I Know the Worse', 'Let It Be Postponed', 'Feels Like We Only Go Sideways', 'Immediately', 'Bordering On'],
    'teabag',
  ],
  [
    'ADMN',
    'Binocular Spectacular',
    2007,
    'Synth-pop',
    ['Time to Admit', 'Battery Hunch', 'Adults', 'Weekday Truces', 'Condolences'],
    'admins',
  ],
  ['Furry Vibes', "Furry's Hutch", 2022, 'Pop', ['As It Is', 'Cantaloupe Salt', 'Sign of the Tides', 'Tolerate You', 'Beige'], 'hutch'],
  [
    'Salmon Lloyd',
    'The Dark Side of the Spoon',
    1973,
    'Prog Rock',
    ['Loose Change', 'Half Past', 'Glad You Are Over There', 'Moderately Comfy', 'Another Shelf on the Wall'],
    'spoon',
  ],
  [
    'Purgatory',
    'Whatever',
    1991,
    'Grunge',
    ['Smells Like Damp Laundry', 'Come When You Can', 'Magnesium', 'In Compost', 'Heart-Shaped Tupperware'],
    'goldfish',
  ],
  [
    'The Weevils',
    'Shabby Road',
    1969,
    'Rock',
    ['Come Separately', 'Anything', 'There Goes the Drizzle', 'Oi Gerald', 'Let It Simmer'],
    'snails',
  ],
  [
    'Toasterhead',
    'Fine, Calculator',
    1997,
    'Alternative',
    ['Mildly Concerned Toaster', 'Karma Traffic Warden', 'Some Surprises', 'Low and Damp', 'Tiptoe'],
    'toaster',
  ],
  [
    'Daft Monk',
    'Random Excess Laundry',
    2013,
    'Electronic',
    ['Get Moderately Fortunate', 'Gradual Fondness', 'Just This Once', 'Around the Block', 'Softer, Okay, Slower, Gentler'],
    'monks',
  ],
  [
    'Antarctic Donkeys',
    'PM',
    2013,
    'Indie Rock',
    ['Do I Need to Know?', 'R U OK?', "Why'd You Only Text Me When You're Peckish?", 'Incandescent Pensioner', '404'],
    'donkey',
  ],
  [
    'Mild Subtraction',
    'Known Inconveniences',
    1979,
    'Post-punk',
    ['Love Will Fold Us Neatly', 'Voicemail', 'Mild Untidiness', "She's Misplaced the Remote"],
    'snores',
  ],
  [
    'Fleetwood Snack',
    'Tea',
    1977,
    'Soft Rock',
    ['Naps', 'Go the Scenic Route', 'The Bike Lock', 'Small Rockfall', 'Most Places'],
    'sandwiches',
  ],
  [
    'Duchess',
    'A Nap at the Opera',
    1975,
    'Rock',
    ['Suburban Lullaby', 'We Will Gently Nudge You', 'Do Pause Me Now', 'Under Mild Stress', 'Another One Vacuums the Dust'],
    'opera',
  ],
  ['USB/C', 'Back in Beige', 1980, 'Hard Rock', ['Cul-de-sac to Heck', 'Drizzle-Dampened', 'You Nudged Me Until Ten', 'P.T.A.'], 'cable'],
  [
    'Lukewarm Work',
    'Umbrellas',
    2000,
    'Britpop',
    ['Mustard', 'Assemble You', 'Sundials', 'Viva la Siesta', 'The Lab Assistant'],
    'umbrella',
  ],
  [
    'Mirage',
    "(What's the Plan) Afternoon Nap",
    1995,
    'Britpop',
    ['Plasterboard', 'Do Look Back in Mild Irritation', 'Lemonade Supernova', 'Live Until Thursday', 'Subsonic'],
    'hammock',
  ],
  [
    'The Beige Polka Dots',
    'Hamster',
    2003,
    'Garage Rock',
    ['Six Neighbour Committee', 'Fell in Line with a Queue', 'Sticky Bump', "We're Going to Be Acquaintances"],
    'tablecloth',
  ],
  [
    'Mumbling Feet',
    'Remain in Bed',
    1980,
    'New Wave',
    ['Twice on a Tuesday', 'Psycho Kettle', 'Tidying Up the House', 'Path to Somewhere Nearby', 'This Could Be the Place'],
    'bed',
  ],
  [
    'Werewolf Monday',
    'Modern Vampires of the Suburbs',
    2013,
    'Indie Pop',
    ['A-Polite', 'Semicolon', 'Harmony Hallway', 'Cape Cod Casserole', 'Stair'],
    'werewolf',
  ],
  ['Hamsterz', 'Tuesday Days', 2005, 'Alternative', ['Feel Okay Ltd.', 'Clint Westwood', 'MAYBE', 'On Mildly Sad Hill'], 'hamsterz'],
  [
    'The Plaster',
    'Mild Crumbling',
    1989,
    'Post-punk',
    ["Thursday I'm Mildly Keen", "Boys Don't Iron", 'Just Like Leeds', 'Snooze Button', 'A Reasonable Distance from Me'],
    'plaster',
  ],
]

const dataUrl = (s: string) => 'data:image/svg+xml,' + encodeURIComponent(s)
export const ALBUMS: Album[] = RAW.map(([artist, title, year, genre, tracks, art]) => ({
  artist,
  title,
  year,
  genre,
  tracks,
  art: dataUrl(COVERS[art]()),
}))
export const ARTISTS = ALBUMS.map((a) => a.artist)

/** A drawn cover by album or artist name (an artist shows their album's), if there is one. */
export function drawnCover(name: string): string | undefined {
  return ALBUMS.find((a) => a.title === name || a.artist === name)?.art
}

/** What the playing track's lyrics say (written for these screenshots). */
export const LYRICS = [
  'Took the long way round to the corner shop',
  'Bought a zucchini and a brand new mop',
  'Nobody hurried and nobody fell',
  'The kettle was singing, the cat sang as well',
  'Hey babe, take a walk on the mild side',
  "Mind the puddles, there's plenty of time",
]
