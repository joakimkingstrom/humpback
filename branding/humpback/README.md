# Humpback branding

Humpback's branding. The app's copies are in `frontend/public/brand/` (icons; `npm run brand:sync` in `frontend/` copies them from here) and `frontend/src/brand.ts` (the mark and the word, as outlines).

![Overview](preview.png)


A humpback's broad front flipper, with knobs along its leading edge and a highlight stroke, rising out of three brush-stroke waves. The outlines are deliberately slightly irregular so it reads as drawn rather than constructed. The wordmark is "humpback" in Faculty Glyphic.

Every file is plain filled shapes: no fonts, strokes, gradients or effects, so it renders the same in browsers, design tools and print.

## Licence

The name and the artwork here are under [their own terms](../LICENSE.md), not the software's licence: free to use as they are to point at Humpback, not for a changed version or something else. The scripts are under the software's licence, and the font under its own (OFL).

## Files

| File | Use |
| --- | --- |
| `generate.py` | Regenerates everything below. |
| `fonts/` | Faculty Glyphic and its licence (OFL), used to outline the wordmark. |
| `svg/humpback-mark.svg` | Full-colour mark, transparent background. Best on dark backgrounds. |
| `svg/humpback-mark-navy.svg` | One-colour mark for light backgrounds, print, stamps (the highlight is cut out of the fin). |
| `svg/humpback-mark-white.svg` | One-colour mark for dark or photo backgrounds. |
| `svg/humpback-mark-coral.svg` | One-colour mark in coral. |
| `svg/humpback-lockup.svg` | Mark + wordmark for light backgrounds. |
| `svg/humpback-lockup-on-dark.svg` | Mark + wordmark on navy (background included). |
| `svg/humpback-lockup-navy.svg`, `-white.svg` | One-colour lockups. |
| `svg/humpback-wordmark-navy.svg`, `-white.svg`, `-foam.svg` | Wordmark on its own. |
| `svg/humpback-app-icon.svg` | 1024 × 1024 square app icon (iOS, Android and macOS apply their own corner masks). |
| `svg/humpback-app-icon-rounded.svg` | Pre-rounded icon for places that don't mask (web app manifest, docs, social). |
| `svg/humpback-app-icon-light.svg` | Light variant of the icon. |
| `svg/favicon.svg`, `favicon.ico` | Browser favicon (the .ico holds 16, 32 and 48 px). |
| `png/` | PNG exports of all of the above (180 = apple-touch-icon, 192/512 = web manifest). |
| `loaders.py` | Regenerates the animated loaders below from the same shapes. |
| `loaders/humpback-loader*.svg` | **Tail loader** (5 s loop): a tail fin rises out of the waves, hangs while drops fall from its tips, then slowly sinks. For everyday loading. Full colour, navy and white. |
| `loaders/humpback-loader-dive*.svg` | **Dive loader** (8 s loop): the logo's flipper dives, the tail comes up and dives, and the flipper rises again. For splash and empty screens, where it's on screen long enough to play through. |
| `loaders/humpback-loader-swim*.svg` | **Swim loader** (6 s loop): the logo's flipper swims forward, turns round, swims back past its start, turns again and settles where it began. Full colour, navy and white. |
| `lockup_fill.py` | Regenerates the filling logo below. |
| `loaders/humpback-lockup-fill*.svg` | **Filling logo** (9 s loop): the logo with "humpback" filling with water in three goes, sloshing at each stop, then draining. `-on-dark` for dark backgrounds, the other for light. |
| `loaders/humpback-lockup-fill-*-transparent-800.webp`, `.png` | The filling logo on a transparent background, as animated WebP and animated PNG (soft edges; GIF can't do that). |
| `loaders/*.gif` | Every animation as GIFs (loaders at 128 and 256 px, the filling logo at 400 and 800 px), on dark and on light, for places that can't play SVG animation. |

## Colours

| Name | Hex | Role |
| --- | --- | --- |
| Krill | `#FF7A5C` | The fin |
| Krill light | `#FFB49F` | The highlight stroke on the fin |
| Sonar | `#4FD1C5` | Front wave |
| Sonar deep | `#278681` | Middle wave |
| Sonar deepest | `#1C5F62` | Back wave |
| Abyss | `#0B1C2C` | Backgrounds, one-colour mark, wordmark on light |
| Foam | `#EAF4F4` | Wordmark on dark, light backgrounds |

## Wordmark

"humpback", lowercase, in [Faculty Glyphic](https://fonts.google.com/specimen/Faculty+Glyphic) with +0.5% letter spacing, converted to outlines. On light backgrounds it's slightly emboldened, to match how it looked in the design playground; on dark backgrounds (the white and foam versions) it uses the font's plain weight, because light text on a dark background looks heavier than it is. The font is under the SIL Open Font License, so it can be used freely in the app and on the website too. In the lockup the word tucks in close to the fin, as set in the playground.

## Usage

- **Clear space:** keep at least twice the height of the front wave free on every side of the mark.
- **Minimum size:** mark 24 px tall on screen, 8 mm in print; lockup 120 px wide. Below 24 px use the favicon, which fills its square more.
- **Don't** recolour the full-colour mark beyond the variants here, stretch it, add effects, or put the full-colour mark on a light background without checking the front wave still stands out (the navy one-colour version is the safe choice).

## Loaders

The animated SVGs are CSS keyframes inside the SVG, so they play when used as an `<img>` or inlined, and stand still when the viewer has reduce motion turned on (the tail loader shows the tail up, the dive loader shows the logo). The waves are the logo's, 15% larger and centred.

## Regenerating

```bash
pip install skia-pathops uharfbuzz fonttools pillow
python3 branding/humpback/generate.py
python3 branding/humpback/loaders.py
python3 branding/humpback/lockup_fill.py
```

The PNGs and `favicon.ico` also need `rsvg-convert` (librsvg). The wave and fin settings at the top of the build section match what was tuned in the design playground; the outlines' wobble is seeded, so a run reproduces the same shapes.

## Web snippet

```html
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/png/app-icon-180.png">
```
