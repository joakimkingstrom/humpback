"""Generate the animated "filling" logo into loaders/: the logo with its word slowly
filling with water, sloshing for a moment, then draining (7 s loop).

The mark and word are the ones generate.py makes; the water is the brand's two
teals, with a moving surface. Animated SVGs (on dark, on light) are CSS keyframes,
standing still under prefers-reduced-motion; GIFs are rendered from the same motion.

Run from the repo root:  python3 branding/humpback/lockup_fill.py
Needs what generate.py needs, plus rsvg-convert and Pillow for the GIFs.
"""

import math
import runpy
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
g = runpy.run_path(str(HERE / 'generate.py'))
f = g['f']; d = g['d']; xf = g['xf']
LVB = g['lvb']; MARKP = g['markp']; MARK = g['mark']
TX = g['TX']; BASE = g['baseline']
WORD_DARK = d(xf(g['word_light'], 1, 0, 0, 1, TX, BASE))   # plain weight, for light text on dark
WORD_LIGHT = d(xf(g['word'], 1, 0, 0, 1, TX, BASE))        # slightly bolder, for dark text on light
WB = xf(g['word'], 1, 0, 0, 1, TX, BASE).bounds
WX0, WY0, WX1, WY1 = WB[0] - 6, WB[1], WB[2] + 6, WB[3]
WH = WY1 - WY0
WCX = (WX0 + WX1) / 2
OUT = HERE / 'loaders'; OUT.mkdir(exist_ok=True)

DUR = 9.0
FRONT, BACK = '#4FD1C5', '#278681'
WAVE_L = 46.0          # length of one wave along the word
AMP = WH * 0.045       # height of the surface's waves
PERIODS = {'front': DUR / 5, 'back': DUR / 4}   # scroll times that divide the loop, so it repeats seamlessly

def smooth(x): return x * x * (3 - 2 * x)
# (start, end, level from, level to): it fills in three goes, stopping twice to slosh
STEPS = [(0.00, 0.06, 0, 0), (0.06, 0.18, 0, 0.36), (0.18, 0.30, 0.36, 0.36), (0.30, 0.41, 0.36, 0.68),
         (0.41, 0.53, 0.68, 0.68), (0.53, 0.63, 0.68, 1), (0.63, 0.72, 1, 1), (0.72, 0.92, 1, 0), (0.92, 1.0, 0, 0)]
PAUSES = [(0.18, 0.30), (0.41, 0.53), (0.63, 0.72)]
def level(t):
    """Water surface height, 0 = below the word, 1 = above it (with room for the waves)."""
    for a, b, l0, l1 in STEPS:
        if a <= t < b: return l0 + (l1 - l0) * smooth((t - a) / (b - a))
    return 0
def tilt(t):
    """After each stop the surface rocks from side to side and settles (degrees)."""
    for a, b in PAUSES:
        if a <= t < b:
            u = (t - a) / (b - a); return 3.2 * math.exp(-3.2 * u) * math.sin(2 * math.pi * 2.2 * u)
    return 0
def level_y(t):
    lo = WY1 + AMP * 2 + 2; hi = WY0 - AMP * 2 - 4
    return lo + (hi - lo) * level(t)
def slosh(t):
    """Waves are higher just after each stop, and calm down as the water settles."""
    for a, b in PAUSES:
        if a <= t < b: u = (t - a) / (b - a); return 1 + 0.9 * math.exp(-2.5 * u)
    return 1.15

def wave_path(phase=0.0):
    """A long wave: surface at y=0, filled down to y=WH*2. Repeats every WAVE_L, so it can scroll."""
    x0 = WX0 - WAVE_L * 2; x1 = WX1 + WAVE_L * 2; n = int((x1 - x0) / 2)
    pts = [(x0 + (x1 - x0) * i / n, AMP * math.sin(2 * math.pi * ((x0 + (x1 - x0) * i / n) / WAVE_L) + phase)) for i in range(n + 1)]
    return 'M' + ' L'.join(f(x) + ' ' + f(y) for x, y in pts) + f' L{f(x1)} {f(WH * 2.2)} L{f(x0)} {f(WH * 2.2)}Z'
FRONT_D = wave_path(0); BACK_D = wave_path(2.1)

def scroll(t, which, direction):
    p = PERIODS[which]; return direction * WAVE_L * ((t * DUR / p) % 1)

def light_mark(front, middle, back):
    """The full-colour mark with its waves recoloured, for light backgrounds."""
    m = MARK()
    for old, new in (('#4FD1C5', front), ('#278681', middle), ('#1C5F62', back)):
        m = m.replace(f'fill="{old}"', f'fill="__{new}"')
    return m.replace('fill="__', 'fill="')

STYLE = {
    True: dict(word=WORD_DARK, ink='#EAF4F4', mark=lambda: MARK(), front=FRONT, back=BACK),
    # on light: the full-colour mark, and slightly deeper water so it stands out against white
    False: dict(word=WORD_LIGHT, ink='#0B1C2C', mark=lambda: MARK(), front='#2BB3A7', back='#1C5F62'),
}

def body(t, dark, animated=False, cid='hbfill', style=None):
    st = style or STYLE[dark]
    word = st['word']; ink = st['ink']; mark = st['mark'](); FRONT = st['front']; BACK = st['back']
    b = MARKP(mark)
    b += f'<defs><clipPath id="{cid}"><path d="{word}"/></clipPath></defs>'
    b += f'<path fill="{ink}" d="{word}"/>'
    if animated:
        b += (f'<g clip-path="url(#{cid})"><g class="a lv">'
              f'<g class="a bk"><path fill="{BACK}" transform="translate(0 {f(-AMP * 1.4)})" d="{BACK_D}"/></g>'
              f'<g class="a fr"><path fill="{FRONT}" d="{FRONT_D}"/></g></g></g>')
    else:
        y = level_y(t); s = slosh(t)
        b += (f'<g clip-path="url(#{cid})"><g transform="translate({f(WCX)} {f(y)}) rotate({f(tilt(t))}) translate({f(-WCX)} 0)">'
              f'<g transform="translate({f(scroll(t, "back", 1))} {f(-AMP * 1.4)}) scale(1 {f(s)})"><path fill="{BACK}" d="{BACK_D}"/></g>'
              f'<g transform="translate({f(scroll(t, "front", -1))} 0) scale(1 {f(s)})"><path fill="{FRONT}" d="{FRONT_D}"/></g></g></g>')
    return b

def svg_frame(t, dark, bg, style=None):
    r = f'<rect x="{f(LVB[0])}" y="{f(LVB[1])}" width="{f(LVB[2])}" height="{f(LVB[3])}" fill="{bg}"/>' if bg else ''
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{" ".join(f(v) for v in LVB)}">{r}{body(t, dark, style=style)}</svg>'

def animated_svg(dark, cid):
    n = int(DUR * 16)
    def kf(name, fn, steps):
        return f'@keyframes {name}{{' + ''.join(f'{f(k / steps * 100)}%{{{fn(k / steps)}}}' for k in range(steps + 1)) + '}'
    css = ['.a{transform-box:view-box;transform-origin:0 0;animation-iteration-count:infinite;animation-timing-function:linear}',
           kf('lv', lambda t: f'transform:translate({f(WCX)}px,{f(level_y(t))}px) rotate({f(tilt(t))}deg) translate({f(-WCX)}px,0px) scale(1,{f(slosh(t))})', n),
           '@keyframes fr{from{transform:translate(0px,0px)}to{transform:translate(%spx,0px)}}' % f(-WAVE_L),
           '@keyframes bk{from{transform:translate(0px,0px)}to{transform:translate(%spx,0px)}}' % f(WAVE_L),
           '.lv{animation-name:lv;animation-duration:%ss}.fr{animation-name:fr;animation-duration:%ss}.bk{animation-name:bk;animation-duration:%ss}' % (DUR, f(PERIODS['front']), f(PERIODS['back'])),
           # reduced motion: no water, just the logo
           '@media (prefers-reduced-motion:reduce){.a{animation:none}.lv{display:none}}']
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{" ".join(f(v) for v in LVB)}" role="img" aria-label="Humpback"><title>Humpback</title>'
            f'<style>{"".join(css)}</style>{body(0, dark, True, cid)}</svg>\n')

(OUT / 'humpback-lockup-fill-on-dark.svg').write_text(animated_svg(True, 'hbfill-dark'))
(OUT / 'humpback-lockup-fill.svg').write_text(animated_svg(False, 'hbfill-light'))

if shutil.which('rsvg-convert'):
    from PIL import Image
    nf = int(DUR * 20)
    def frames(dark, bg, w):
        out = []
        with tempfile.TemporaryDirectory() as tmp:
            for k in range(nf):
                sp = f'{tmp}/{k:03d}.svg'; pp = f'{tmp}/{k:03d}.png'
                open(sp, 'w').write(svg_frame(k / nf, dark, bg))
                subprocess.run(['rsvg-convert', '-w', str(w), sp, '-o', pp], check=True)
                out.append(Image.open(pp).convert('RGBA' if bg is None else 'RGB'))
        return out
    for name, dark, bg in (('on-dark', True, '#0B1C2C'), ('light', False, '#FFFFFF')):
        big = frames(dark, bg, 1600)   # drawn at twice the size, then scaled down: smooth edges
        for w in (400, 800):
            h = round(big[0].height * w / big[0].width)
            sm = [x.resize((w, h), Image.LANCZOS) for x in big]
            # one shared 255-colour palette (taken from frames across the loop) and no dithering:
            # clean letter edges, and frames that compress well against each other
            sheet = Image.new('RGB', (w, h * 6))
            for i, k in enumerate(range(0, nf, nf // 6)[:6]): sheet.paste(sm[k], (0, h * i))
            pal = sheet.quantize(colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
            fs = [x.quantize(palette=pal, dither=Image.Dither.NONE) for x in sm]
            fs[0].save(OUT / f'humpback-lockup-fill-{name}-{w}.gif', save_all=True, append_images=fs[1:], duration=50, loop=0, optimize=True, disposal=1)
    # transparent versions, with real (soft) edges: animated WebP and PNG (APNG)
    for name, dark in (('on-dark', True), ('light', False)):
        big = frames(dark, None, 1600)
        fs = [x.resize((800, round(x.height * 800 / x.width)), Image.LANCZOS) for x in big]
        fs[0].save(OUT / f'humpback-lockup-fill-{name}-transparent-800.webp', save_all=True, append_images=fs[1:], duration=50, loop=0, quality=90, method=4)
        fs[0].save(OUT / f'humpback-lockup-fill-{name}-transparent-800.png', save_all=True, append_images=fs[1:], duration=50, loop=0, optimize=True)
print('wrote filling logo')
