---
title: Styles and themes
description: Soft and Pop, and making and uploading your own theme.
---

Beside light and dark, Humpback has a **style**: how its corners, lines, shadows and outlines look. Choose it in **Settings → You → Appearance**, or from the sun or moon in the header.

- **Soft**: rounded and soft, the app's own look.
- **Pop**: bold borders, solid shadows and square corners, as gethumpback.app has them.

The style is kept in each browser, like the theme. With **Use this theme and style on all your devices** ticked, it's kept on your account too.

## Your own themes

A theme is a small file of settings. Under **Your own styles**, **Upload a theme** checks the file first, then shows it on the page to try. **Keep it** saves it to your account and chooses it; **Cancel** goes back to the style you had. If something in the file is wrong, the app says what, and nothing changes.

Your kept themes are listed there, each with a button to download it (to share it, or to change it) and one to remove it. An account keeps up to 10. Uploading a theme with the same `id` as one you have replaces it, which is how to update one.

## Making a theme

The quickest start is Pop: the download button next to **Upload a theme** gives you Pop's file. Change what you like, give it an `id` and a `name` of its own, and upload it.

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
  "headings": { "weight": 900, "tracking": -0.02 }
}
```

Only `format`, `id` and `name` are needed. Anything left out stays as Soft has it, so a theme can be as small as one setting.

| Setting | What it is | Values |
| --- | --- | --- |
| `format` | The format's version. | `1` |
| `id` | What the app knows it by. Not `soft` or `pop`. | 2–30 of `a-z`, `0-9` and `-`, a letter first |
| `name` | What the app calls it. | 1–30 characters |
| `description` | A line about it, shown under its name. | Up to 140 characters |
| `author` | Who made it. | Up to 60 characters |
| `corners` | Cards' corners, in pixels. Smaller things follow. | 0–24 |
| `pills` | Pills: tags, genre filters and the like. | `"square"` or `"round"` |
| `lines` | The frames: header, sidebars, player bar, cards, menus and dialogs. | `width` 1–4, `colour` |
| `outlines` | The smaller things: fields, dropdowns, pills, toggles, small pictures. | `width` 1–3, `colour` |
| `shadows` | Solid shadows, down and to the right, on cards and what floats. | `offset` 1–12, `colour` |
| `lift` | How far a hovered tile moves up and to the left, in pixels. | 0–8 |
| `buttons` | The main buttons (play, MOAR!): with a shadow they sink into, or just framed. | `"solid"` or `"outlined"` |
| `toggles` | Segment toggles: one frame, the chosen one filled. | `"filled"` |
| `pictures` | An outline round covers and artist pictures, in pixels. | 0–4 |
| `headings` | The page headings' weight and letter spacing (in em). | `weight` 400–900 in 100s, `tracking` −0.08 to 0.08 |
| `colours` | The app's own colours, for `dark`, `light` or both. | See below |

A `colour` is one of the app's own: `"text"`, `"muted"`, `"border"` or `"accent"` (the accent you pick). Left out, it's `"text"`. That way a theme looks right in light and dark, and with anyone's accent.

### Colours

Under `colours`, `dark` and `light` each take all six of the app's colours, as `#rrggbb`: `bg` (the page), `surface` (cards and panels), `surface_2` (fields, and things on cards), `border` (hairlines), `text` and `muted` (quieter text). The accent stays your own.

```json
"colours": {
  "light": { "bg": "#f4efe4", "surface": "#fbf8f1", "surface_2": "#ebe4d4", "border": "#cfc6b2", "text": "#161512", "muted": "#5d584d" }
}
```

The text has to be easy to read: `text` needs a contrast of at least 4.5 on `bg`, `surface` and `surface_2`, and `muted` at least 3 on `bg`.

## What's checked

A theme is only ever settings: the app writes the look from them itself, so nothing in a file can run. A file is turned down, with the reasons, when:

- it's bigger than 16 KB, or isn't JSON;
- it has a setting that isn't listed here (spelling counts);
- a number is out of range, or a choice isn't one of those listed;
- a colour isn't `#rrggbb`, or the text would be hard to read;
- its `id` is `soft` or `pop`;
- its `format` is newer than your version of Humpback knows.

The app checks the file before it shows it, and the server checks it again before it keeps it.
