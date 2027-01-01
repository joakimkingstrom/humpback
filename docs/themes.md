# Themes

A theme changes what Humpback looks like: its corners, lines, shadows, outlines, and colours. It sits
beside light and dark, so a theme can look right in both. The app comes with four: **Soft** (its
own look), **Pop** (bold borders and solid shadows), **Chart** (a nautical chart), and
**Receiver** (the front of a seventies hi-fi). Anyone can make
another one, and upload it in **Settings → You → Appearance**.

A theme is a small JSON file of settings. It holds no CSS, HTML, or script: the app writes the
CSS itself from the settings, so a theme can only choose from what's described here. The app
checks every file before it shows it, and the server checks it again before it keeps it.
Anything it doesn't recognise is refused, with the reasons.

## A start

The quickest start is Pop: download it from the ⤓ button by **Upload a theme**, change what you
like, give it an `id` and `name` of its own, and upload it. Here is a whole theme:

```json
{
  "format": 1,
  "id": "newsprint",
  "name": "Newsprint",
  "description": "Black ink on warm paper, thin rules, no shadows",
  "author": "Your name",
  "corners": 0,
  "pills": "square",
  "lines": { "width": 1, "colour": "text" },
  "outlines": { "width": 1, "colour": "muted" },
  "buttons": "outlined",
  "toggles": "filled",
  "pictures": 1,
  "headings": { "weight": 900, "tracking": -0.02 },
  "colours": {
    "light": { "bg": "#f4efe4", "surface": "#fbf8f1", "surface_2": "#ebe4d4", "border": "#cfc6b2", "text": "#161512", "muted": "#5d584d" },
    "dark": { "bg": "#151412", "surface": "#1d1c19", "surface_2": "#272521", "border": "#3a3731", "text": "#efe9dc", "muted": "#a59f91" }
  }
}
```

Only `format`, `id`, and `name` are needed. Anything left out stays as Soft has it, so a theme can
be as small as one setting.

More examples are in [frontend/src/themes/examples/good](../frontend/src/themes/examples/good).
Pop's own file is [frontend/src/themes/pop.json](../frontend/src/themes/pop.json).

## The settings

| Setting       | What it is                                                                                             | Values                                    |
| ------------- | ------------------------------------------------------------------------------------------------------ | ----------------------------------------- |
| `format`      | The format's version.                                                                                  | `1`                                       |
| `id`          | What the app knows it by. Not `soft`, `pop`, `chart`, or `receiver`.                                    | 2–30 of `a-z`, `0-9` and `-`, a letter first |
| `name`        | What the app calls it.                                                                                 | 1–30 characters                           |
| `description` | A line about it, shown under its name.                                                                 | Up to 140 characters                      |
| `author`      | Who made it.                                                                                           | Up to 60 characters                       |
| `corners`     | The corners of cards, in pixels. Smaller things follow: buttons and fields a pixel or two less.        | 0–24 (Soft has about 12)                  |
| `pills`       | Pills: tags, genre filters, and so on.                                                               | `"square"` or `"round"`                   |
| `lines`       | The frames: under the header, beside the sidebars, above the player bar, round cards, menus, and dialogs. | `width` 1–4 pixels, `colour`            |
| `outlines`    | The smaller things: fields, dropdowns, pills, toggles, checkboxes, and small pictures.                  | `width` 1–3 pixels, `colour`              |
| `shadows`     | Solid shadows (no blur), down and to the right, on cards and what floats.                              | `offset` 1–12 pixels, `colour`            |
| `lift`        | How far a hovered tile or card moves up and to the left, in pixels. Not with reduced motion.            | 0–8                                       |
| `buttons`     | The main buttons (play, MOAR!): framed with a solid shadow they sink into when pressed, or just framed. | `"solid"` or `"outlined"`                |
| `toggles`     | Segment toggles (like Light, Dark, System): one frame, the chosen one filled.                          | `"filled"`                                |
| `pictures`    | An outline round album covers and artist pictures, in pixels (not the stage's or the crate's sleeves). | 0–4                                       |
| `headings`    | The page headings' `weight` and `tracking` (letter spacing, in em).                                     | `weight` 400–900 in 100s, `tracking` −0.08 to 0.08 |
| `colours`     | The app's own colours, for `dark`, `light`, or both (see below).                                        |                                           |

A `colour` is one of the app's own: `"text"`, `"muted"`, `"border"`, or `"accent"` (the accent each
person picks). Left out, it's `"text"`. Using the app's colours keeps a theme right in light and
dark, and with each person's accent.

### Colours

Under `colours`, `dark` and `light` each take all six of the app's colours, as `#rrggbb`:

| Colour      | Where                       |
| ----------- | --------------------------- |
| `bg`        | The page.                   |
| `surface`   | Cards and panels.           |
| `surface_2` | Fields, and things on cards. |
| `border`    | Hairlines.                  |
| `text`      | Text.                       |
| `muted`     | Quieter text.               |

The accent stays each person's own. The text has to be easy to read: `text` needs a contrast of
at least 4.5 on `bg`, `surface`, and `surface_2`, and `muted` at least 3 on `bg` (WCAG's contrast
ratio). A theme that leaves out `light` or `dark` keeps the app's colours there.

## What's refused

A theme file is refused, with the reasons, when:

- it's bigger than 16 KB, or isn't JSON;
- it has a setting that isn't described here (spelling counts);
- a number is out of range or not a whole number, or a choice isn't one of those listed;
- a colour isn't `#rrggbb`, or the text would be hard to read;
- its `id` is one of the app's own (`soft`, `pop`, `chart`, `receiver`);
- its `format` is newer than this version of the app knows.

A theme with the same `id` as one you already have replaces it: that's how to update one. An
account keeps up to 10.

The files in [frontend/src/themes/examples/bad](../frontend/src/themes/examples/bad) show each
of these; the app's tests and the server's both check them.

## For the app's own code

- The format: `ThemeDefinition` in
  [backend/src/humpback/api/schemas/themes.py](../backend/src/humpback/api/schemas/themes.py)
  (the server's check) and
  [frontend/src/themes/definition.ts](../frontend/src/themes/definition.ts) (the app's). A new
  setting goes in both, with an example of it in `examples/`.
- The CSS: [frontend/src/themes/compile.ts](../frontend/src/themes/compile.ts) writes it, under
  `:root[data-styled]`, from the numbers (clamped again) and the colour names. It never uses text
  from the file.
- The rules hang on classes in the markup: `pop-card`, `pop-header`, `pop-bar`, `side-panel`,
  `pop-btn`, `pop-outline`, `pop-field`, `pop-seg`, `pop-art`, `pop-thin`, `pop-pick`, `pop-row`, `pop-tabs`, `pop-shape`,
  `tile-lift`, and others. A new part of the app takes a theme by having the right class.
- Most controls get theirs from the shared parts, so they all change together: `Button`, `Chip`,
  `Badge`, `Segmented`, and `Select` (in `components/`), and, for a link or field made by hand,
  the looks in [frontend/src/components/looks.ts](../frontend/src/components/looks.ts)
  (`buttonClass`, `fieldClass`, `iconButton`, `pillClass`, `roundButton`, `statTile`). A new control uses one of them
  rather than copying its classes.
- A new built-in theme is a JSON file next to `pop.json`, added to `BUILT_IN` in
  [frontend/src/themes/styles.ts](../frontend/src/themes/styles.ts) and to `LATER_STYLES` on the server
  (a theme someone uploaded with that id before then makes way for it).
- Chart and Receiver also have a stylesheet each, [chart.css](../frontend/src/themes/chart.css) and
  [receiver.css](../frontend/src/themes/receiver.css), for what the settings can't say: their fonts,
  the page behind, the play bar's scale, and an accent for anyone who hasn't chosen one (also in
  `STYLE_ACCENTS` in [frontend/src/accent.ts](../frontend/src/accent.ts)). Uploaded themes can't
  have one.
