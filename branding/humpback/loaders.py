"""Generate the animated Humpback loaders (animated SVG + GIF) into loaders/.

- humpback-loader*: a tail fin rises out of the three waves, hangs while drops fall
  from its tips, then slowly sinks (5 s loop).
- humpback-loader-dive*: the logo's flipper dives, the tail fin comes up and dives,
  then the flipper rises back up (8 s loop).
- humpback-loader-swim*: the logo's flipper swims forward, turns round, swims the
  other way, turns again and settles where it started (6 s loop).

The shapes come from generate.py (same fin, waves and colours as the logo). The
animated SVGs are plain CSS keyframes sampled from the same motion as the GIF
frames, and stand still under prefers-reduced-motion.

Run from the repo root:  python3 branding/humpback/loaders.py
Needs what generate.py needs, plus rsvg-convert and Pillow for the GIFs.
"""

import math
import os
import runpy
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
g = runpy.run_path(str(HERE / 'generate.py'))
pathops = g['pathops']; to = g['to']; d = g['d']; xf = g['xf']; f = g['f']
flipper = g['flipper']; cub = g['cub']; fin_noise = g['fin_noise']
W = g['W']; wpaths = g['wpaths']; wcols = g['wcols']
OUT = HERE / 'loaders'; OUT.mkdir(exist_ok=True)
VB = (-14, -8, 228, 228)

# ---------- waves: the logo's, 15% bigger, centred in the frame and raised a little ----------
WK = 1.15
_b = [w.bounds for w in wpaths]
_wx = (min(v[0] for v in _b) + max(v[2] for v in _b)) / 2
_wy = (min(v[1] for v in _b) + max(v[3] for v in _b)) / 2
WTX = 100 - _wx * WK; WTY = (_wy - 8) - _wy * WK
wpaths = [xf(w, WK, 0, 0, WK, WTX, WTY) for w in wpaths]
W = [([(x * WK + WTX, y * WK + WTY) for x, y in t], [(x * WK + WTX, y * WK + WTY) for x, y in b]) for t, b in W]
WAVES = [d(w) for w in wpaths]
_mid = [(p[0], (p[1] + q[1]) / 2) for p, q in zip(*W[0])]
# everything above the middle of the front wave: fins are clipped to this, so they sink into the water
CLIP = 'M-400 -400L600 -400L600 ' + f(_mid[-1][1]) + ''.join('L' + f(x) + ' ' + f(y) for x, y in reversed(_mid)) + 'L-400 ' + f(_mid[0][1]) + 'Z'

def wave_at(i, t):
    """Each wave drifts and bobs, out of step with the others (t: fraction of a 5 s cycle)."""
    ph = [0, 1.9, 3.6][i]; ax = [3.0, 4.0, 4.8][i]; ay = [1.0, 0.8, 0.6][i]
    return ax * math.sin(2 * math.pi * 2 * t + ph), ay * math.sin(2 * math.pi * 4 * t + ph)

# ---------- the logo's flipper, without the water cutting it ----------
SP = ((76, 206), (78, 128), (118, 70), (166, 28)); W0 = 54
_p = flipper(w0=W0, amp=5, nb=5, wob=0.9, seed=9, skew=0.4, s1=0.84, spine=SP, n=260)
_fin = pathops.op(to(_p), to([_p[0], (_p[0][0] - 2, 300), (_p[-1][0] + 2, 300), _p[-1]]), pathops.PathOp.UNION)
_a = []; _c = []
for k in range(41):
    s = 0.25 + 0.55 * k / 40; p = cub(*SP, s); q = cub(*SP, s + 1e-3)
    dx, dy = q[0] - p[0], q[1] - p[1]; ln = math.hypot(dx, dy); nx, ny = -dy / ln, dx / ln
    if nx > 0: nx, ny = -nx, -ny
    off = -W0 * (1 - 0.45 * s) * ((1 - s) ** 0.32) * 0.22; th = 2.2 * math.sin(math.pi * k / 40)
    _a.append((p[0] + nx * (off + th), p[1] + ny * (off + th))); _c.append((p[0] + nx * (off - th * 0.4), p[1] + ny * (off - th * 0.4)))
_fhl = to(_a + list(reversed(_c)))
FIN = d(_fin); FIN_HL = d(_fhl); FIN_KNOCK = d(pathops.op(_fin, _fhl, pathops.PathOp.DIFFERENCE))
PIV = (98, 182)   # where the flipper meets the water, in the logo's measures

# ---------- the tail fin: outline drawn once, then given the logo's hand-drawn wobble ----------
TAIL_OUTLINE = [
    (86, 200), (86, 158.6), (86.3, 152.6), (86.1, 146.9), (85.5, 141.3), (84.5, 135.9),
    (83.2, 130.7), (81.4, 125.6), (79.3, 120.6), (76.9, 115.7), (74.2, 110.8), (71.1, 106),
    (67.8, 101.1), (64.2, 96.3), (60.4, 91.5), (56.4, 86.6), (52.2, 81.6), (47.8, 76.5),
    (43.2, 71.4), (38.5, 66), (33.6, 60.6), (28.6, 54.9), (23.6, 49), (18.4, 42.9),
    (13.2, 36.6), (8, 30), (8, 30), (8.2, 29.5), (8.6, 29.1), (9.2, 28.7),
    (9.9, 28.5), (10.8, 28.3), (11.8, 28.2), (13, 28.2), (14.3, 28.2), (15.7, 28.4),
    (17.3, 28.6), (19, 28.9), (20.8, 29.3), (22.6, 29.7), (24.6, 30.3), (26.7, 30.9),
    (28.9, 31.6), (31.1, 32.4), (33.4, 33.2), (35.8, 34.2), (38.2, 35.2), (40.7, 36.3),
    (43.2, 37.5), (45.8, 38.8), (48.4, 40.1), (51.1, 41.5), (53.7, 43.1), (56.4, 44.6),
    (59.1, 46.3), (61.8, 48.1), (64.5, 49.9), (67.1, 51.8), (69.8, 53.8), (72.4, 55.9),
    (75, 58), (77.6, 60.3), (80.1, 62.6), (82.6, 65), (85, 67.5), (87.3, 70),
    (89.6, 72.6), (91.9, 75.4), (94, 78.2), (96, 81), (98, 84), (101, 80),
    (104, 83), (106, 80), (108.1, 77.1), (110.3, 74.3), (112.6, 71.5), (115, 68.9),
    (117.5, 66.4), (120, 64), (122.6, 61.7), (125.2, 59.4), (127.9, 57.3), (130.6, 55.2),
    (133.3, 53.3), (136.1, 51.4), (138.9, 49.5), (141.7, 47.8), (144.5, 46.1), (147.3, 44.5),
    (150, 43), (152.8, 41.5), (155.5, 40.1), (158.2, 38.8), (160.8, 37.5), (163.4, 36.3),
    (165.9, 35.1), (168.4, 34), (170.8, 32.9), (173.1, 31.9), (175.3, 31), (177.4, 30),
    (179.4, 29.1), (181.3, 28.3), (183, 27.5), (184.7, 26.7), (186.2, 26), (187.6, 25.2),
    (188.8, 24.5), (189.8, 23.9), (190.7, 23.2), (191.5, 22.6), (192, 22), (192, 22),
    (187.5, 28.1), (182.9, 34), (178.2, 39.7), (173.6, 45.1), (169, 50.5), (164.4, 55.7),
    (159.8, 60.8), (155.4, 65.8), (151.1, 70.8), (146.9, 75.8), (142.9, 80.8), (139, 85.9),
    (135.4, 91), (131.9, 96.2), (128.8, 101.6), (125.9, 107.1), (123.4, 112.9), (121.1, 118.8),
    (119.2, 125), (117.7, 131.5), (116.6, 138.3), (116, 145.5), (115.7, 153), (116, 160.9),
    (116, 200),
]
_body = TAIL_OUTLINE[1:-1]
_seg = [math.dist(_body[i], _body[i + 1]) for i in range(len(_body) - 1)]; _tot = sum(_seg)
def _at(u):
    dd = u * _tot
    for i, l in enumerate(_seg):
        if dd <= l or i == len(_seg) - 1:
            t = min(1, dd / l); return (_body[i][0] + (_body[i + 1][0] - _body[i][0]) * t, _body[i][1] + (_body[i + 1][1] - _body[i][1]) * t)
        dd -= l
_N = 420; _P = [_at(i / _N) for i in range(_N + 1)]; _nz = fin_noise(5, base=0.9); _out = []
for i, p in enumerate(_P):
    a = _P[max(0, i - 1)]; b = _P[min(_N, i + 1)]; dx, dy = b[0] - a[0], b[1] - a[1]; L = math.hypot(dx, dy) or 1
    u = i / _N; w = _nz(u * 3) * min(1, u * 10, (1 - u) * 10)
    _out.append((p[0] + dy / L * w, p[1] - dx / L * w))
_tail = to([(86, 260)] + _out + [(116, 260)])
_i0 = min(range(len(TAIL_OUTLINE)), key=lambda i: math.dist(TAIL_OUTLINE[i], (8, 30)))
_i1 = min(range(len(TAIL_OUTLINE)), key=lambda i: math.dist(TAIL_OUTLINE[i], (96, 81)))
_left = TAIL_OUTLINE[_i0:_i1]; _a = []; _c = []; _n = len(_left)
for k in range(_n):   # highlight inside the left fluke, along its upper edge
    if k < 0.12 * _n or k > 0.72 * _n: continue
    p = _left[k]; q = _left[min(_n - 1, k + 1)]; r = _left[max(0, k - 1)]
    dx, dy = q[0] - r[0], q[1] - r[1]; L = math.hypot(dx, dy) or 1; nx, ny = -dy / L, dx / L
    if ny < 0: nx, ny = -nx, -ny
    u = (k / _n - 0.12) / 0.6; th = 2.0 * math.sin(math.pi * u)
    _a.append((p[0] + nx * (7 - th * 0.5), p[1] + ny * (7 - th * 0.5))); _c.append((p[0] + nx * (7 + th), p[1] + ny * (7 + th)))
_thl = pathops.op(to(_a + list(reversed(_c))), _tail, pathops.PathOp.INTERSECTION)
TAIL = d(_tail); TAIL_HL = d(_thl); TAIL_KNOCK = d(pathops.op(_tail, _thl, pathops.PathOp.DIFFERENCE))
S = 0.88; CX = 88; BASEY = 176   # tail size, its x, and where its stem meets the water
DROPS = [(-60, -118, 2.4), (-52, -104, 1.7), (68, -128, 2.2), (60, -112, 1.5), (74, -100, 1.3)]  # from the stem, radius

def smooth(x): return x * x * (3 - 2 * x)
def ease_out(x): return 1 - (1 - x) ** 3
def ease_out_back(x, s=1.2): x -= 1; return 1 + (s + 1) * x ** 3 + s * x ** 2

# ---------- the two motions ----------
class Tail:
    """Tail fin rises, hangs, sinks slowly; a moment of calm water; again."""
    dur = 5.0; flipper = False; drop_t0 = [0.22, 0.27, 0.25, 0.31, 0.36]; drop_len = 0.16
    def tail(self, t):
        if t < 0.2: u = t / 0.2; return (1 - ease_out(u)) * 175, -5 * (1 - u), 0.92 + 0.08 * u
        if t < 0.36: u = (t - 0.2) / 0.16; return 0, 1.2 * math.sin(math.pi * u), 1
        if t < 0.86: u = (t - 0.36) / 0.5; return smooth(u) * 175, 7 * smooth(u), 1 - 0.12 * smooth(u)
        return 175, 7, 0.88
    def waves(self, i, t): return wave_at(i, t)

class Dive(Tail):
    """The flipper dives, the tail fin comes up and dives, the flipper rises again."""
    dur = 8.0; flipper = True; drop_t0 = [0.50, 0.53, 0.51, 0.55, 0.58]; drop_len = 0.1
    FS = 0.84   # the flipper a little smaller than in the logo, so the frame fits both fins
    def fin(self, t):
        if t < 0.08: return 0, 0
        if t < 0.30: u = (t - 0.08) / 0.22; return smooth(u) * 150, 16 * smooth(u) ** 1.3
        if t < 0.84: return 150, 16
        u = (t - 0.84) / 0.16; return (1 - ease_out_back(u)) * 150, -8 * (1 - u)
    def tail(self, t):
        if t < 0.36: return 175, 0, 0.92
        if t < 0.48: u = (t - 0.36) / 0.12; return (1 - ease_out(u)) * 175, -5 * (1 - u), 0.92 + 0.08 * u
        if t < 0.58: u = (t - 0.48) / 0.10; return 0, 1.2 * math.sin(math.pi * u), 1
        if t < 0.80: u = (t - 0.58) / 0.22; return smooth(u) * 175, 7 * smooth(u), 1 - 0.12 * smooth(u)
        return 175, 7, 0.88
    def waves(self, i, t): return wave_at(i, (t * self.dur / 5.0) % 1)   # same wave speed as the tail loader

def edge(sx):
    """Mid-turn the fin is seen edge-on: keep a little width instead of a hairline."""
    return math.copysign(max(abs(sx), 0.14), sx)

class Swim(Dive):
    """The logo's flipper swims forward, turns round, swims back past its start, turns
    again and settles where it began. No tail."""
    dur = 6.0; drop_t0 = [9] * 5; drop_len = 0.1
    X = 26   # how far it swims each way, in the logo's measures
    def fin(self, t):
        X = self.X
        if t < 0.08: return 0, 0, 0, 1
        if t < 0.32: u = (t - 0.08) / 0.24; return 0, 4 * math.sin(math.pi * u), X * smooth(u), 1
        if t < 0.44: u = (t - 0.32) / 0.12; return 18 * math.sin(math.pi * u), 0, X, edge(math.cos(math.pi * smooth(u)))
        if t < 0.76: u = (t - 0.44) / 0.32; return 0, 4 * math.sin(math.pi * u), X - 2 * X * smooth(u), -1
        if t < 0.88: u = (t - 0.76) / 0.12; return 18 * math.sin(math.pi * u), 0, -X, edge(-math.cos(math.pi * smooth(u)))
        u = (t - 0.88) / 0.12; return 0, 3 * math.sin(math.pi * u), -X + X * smooth(u), 1
    def tail(self, t): return 175, 0, 0.92   # stays under water

def drop_at(m, i, t):
    x, y, r = DROPS[i]; dt = t - m.drop_t0[i]
    if dt < 0 or dt > m.drop_len: return None
    u = dt / m.drop_len; return (CX + x * S, BASEY + y * S + u * u * 120 * S, r, 1 - u * u)

def tail_tf(m, t, px=''):
    dy, rot, sx = m.tail(t)
    return (f'translate({CX}{px}{"," if px else " "}{f(BASEY + dy)}{px}) rotate({f(rot)}{"deg" if px else ""}) '
            f'scale({f(S * sx)}{"," if px else " "}{S}) translate(-101{px}{"," if px else " "}-180{px})')
def fin_tf(m, t, px=''):
    r = m.fin(t); dy, rot = r[0], r[1]
    dx = r[2] if len(r) > 2 else 0; sx = r[3] if len(r) > 3 else 1   # sideways move, and turning (mirroring) round
    c = ',' if px else ' '; dg = 'deg' if px else ''
    return (f'translate({f(WTX)}{px}{c}{f(WTY)}{px}) scale({WK}) translate({PIV[0]}{px}{c}{PIV[1]}{px}) scale({m.FS}) '
            f'translate(-{PIV[0]}{px}{c}-{PIV[1]}{px}) translate({f(dx)}{px}{c}{f(dy)}{px}) '
            f'translate({PIV[0]}{px}{c}{PIV[1]}{px}) scale({f(sx)}{c}1) rotate({f(rot)}{dg}) translate(-{PIV[0]}{px}{c}-{PIV[1]}{px})')

def shapes(mono):
    fin = f'<path fill="{mono}" d="{FIN_KNOCK}"/>' if mono else f'<path fill="#FF7A5C" d="{FIN}"/><path fill="#FFB49F" d="{FIN_HL}"/>'
    tail = f'<path fill="{mono}" d="{TAIL_KNOCK}"/>' if mono else f'<path fill="#FF7A5C" d="{TAIL}"/><path fill="#FFB49F" d="{TAIL_HL}"/>'
    return fin, tail

def frame(m, t, bg, mono=None):
    fin, tail = shapes(mono)
    b = f'<rect x="{VB[0]}" y="{VB[1]}" width="{VB[2]}" height="{VB[3]}" fill="{bg}"/><defs><clipPath id="c"><path d="{CLIP}"/></clipPath></defs><g clip-path="url(#c)">'
    if m.flipper: b += f'<g transform="{fin_tf(m, t)}">{fin}</g>'
    b += f'<g transform="{tail_tf(m, t)}">{tail}</g>'
    for i in range(len(DROPS)):
        dp = drop_at(m, i, t)
        if dp: b += f'<circle cx="{f(dp[0])}" cy="{f(dp[1])}" r="{f(dp[2])}" fill="{mono or "#4FD1C5"}" opacity="{f(dp[3])}"/>'
    b += '</g>'
    for i in (2, 1, 0):
        x, y = m.waves(i, t); b += f'<path transform="translate({f(x)} {f(y)})" fill="{mono or wcols[i]}" d="{WAVES[i]}"/>'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{" ".join(map(str, VB))}">{b}</svg>'

def animated(m, mono=None, cid='hb'):
    fin, tail = shapes(mono)
    def kf(name, fn, n):
        return f'@keyframes {name}{{' + ''.join(f'{f(k / n * 100)}%{{{fn(k / n)}}}' for k in range(n + 1)) + '}'
    n = int(m.dur * 12)
    css = ['.a{transform-box:view-box;transform-origin:0 0;animation-duration:%ss;animation-iteration-count:infinite;animation-timing-function:linear}' % m.dur]
    css.append(kf('tail', lambda t: 'transform:' + tail_tf(m, t, 'px'), n))
    if m.flipper: css.append(kf('fin', lambda t: 'transform:' + fin_tf(m, t, 'px'), n))
    for i in range(3):
        css.append(kf(f'w{i}', lambda t, i=i: (lambda x, y: f'transform:translate({f(x)}px,{f(y)}px)')(*m.waves(i, t)), n))
    for i in range(len(DROPS)):
        def dcss(t, i=i):
            dp = drop_at(m, i, t); x, y, r = DROPS[i]
            if not dp: return f'transform:translate({f(CX + x * S)}px,{f(BASEY + y * S)}px);opacity:0'
            return f'transform:translate({f(dp[0])}px,{f(dp[1])}px);opacity:{f(dp[3])}'
        css.append(kf(f'd{i}', dcss, n * 2))
    css.append('.t{animation-name:tail}.f{animation-name:fin}' + ''.join(f'.w{i}{{animation-name:w{i}}}' for i in range(3)) + ''.join(f'.d{i}{{animation-name:d{i}}}' for i in range(len(DROPS))))
    # reduced motion: stand still (the tail loader shows the tail up; the dive loader shows the logo's flipper)
    still = (f'.d,.t{{display:none}}.f{{transform:{fin_tf(m, 0, "px")}}}' if m.flipper else f'.d{{display:none}}.t{{transform:{tail_tf(m, 0.3, "px")}}}')
    css.append('@media (prefers-reduced-motion:reduce){.a{animation:none}' + still + '}')
    drops = ''.join(f'<circle class="a d d{i}" r="{DROPS[i][2]}" fill="{mono or "#4FD1C5"}" opacity="0"/>' for i in range(len(DROPS)))
    waves = ''.join(f'<path class="a w{i}" fill="{mono or wcols[i]}" d="{WAVES[i]}"/>' for i in (2, 1, 0))
    finpart = f'<g class="a f">{fin}</g>' if m.flipper else ''
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{" ".join(map(str, VB))}" role="img" aria-label="Loading"><title>Loading</title>'
            f'<style>{"".join(css)}</style><defs><clipPath id="{cid}"><path d="{CLIP}"/></clipPath></defs>'
            f'<g clip-path="url(#{cid})">{finpart}<g class="a t">{tail}</g>{drops}</g>{waves}</svg>\n')

def gifs(m, name):
    from PIL import Image
    nf = int(m.dur * 20)
    with tempfile.TemporaryDirectory() as tmp:
        for theme, bg, mono in (('dark', '#0B1C2C', None), ('light', '#FFFFFF', '#0B1C2C')):
            frames = []
            for k in range(nf):
                sp = f'{tmp}/{k:03d}.svg'; pp = f'{tmp}/{k:03d}.png'
                open(sp, 'w').write(frame(m, k / nf, bg, mono))
                subprocess.run(['rsvg-convert', '-w', '256', '-h', '256', sp, '-o', pp], check=True)
                frames.append(Image.open(pp).convert('RGB'))
            for size in (128, 256):
                fs = [x.resize((size, size), Image.LANCZOS).convert('P', palette=Image.ADAPTIVE, colors=64) for x in frames]
                fs[0].save(OUT / f'{name}-{theme}-{size}.gif', save_all=True, append_images=fs[1:], duration=50, loop=0, optimize=True, disposal=2)

for m, name in ((Tail(), 'humpback-loader'), (Dive(), 'humpback-loader-dive'), (Swim(), 'humpback-loader-swim')):
    (OUT / f'{name}.svg').write_text(animated(m, cid=name))
    (OUT / f'{name}-navy.svg').write_text(animated(m, '#0B1C2C', cid=name + '-navy'))
    (OUT / f'{name}-white.svg').write_text(animated(m, '#FFFFFF', cid=name + '-white'))
    if shutil.which('rsvg-convert'): gifs(m, name)
print('wrote loaders')
