#!/usr/bin/env python3
"""Copies the DJs' logos from Play (frontend/src/components/DjLogo.tsx) into Sources/DjMarks.swift,
as SVG the widget draws (Sources/DjLogo.swift). Run it again when a logo changes or a DJ comes:

    python3 clients/desktop/macos-widget/update-dj-logos.py
"""

import pathlib
import re

here = pathlib.Path(__file__).resolve().parent
source = (here.parent.parent.parent / "frontend" / "src" / "components" / "DjLogo.tsx").read_text()


def svg_of(jsx: str) -> str:
    """JSX's drawing as plain SVG, painted `ink` (the text's colour), `accent`, or `bg` (what's
    behind: where one part covers another, cut out)."""
    svg = jsx.replace("<>", "").replace("</>", "")
    svg = re.sub(r"\b(stroke|fill)=\"var\(--color-accent\)\"", r'\1="accent"', svg)
    svg = re.sub(r"\b(stroke|fill)=\"var\(--dj-bg[^\"]*\"", r'\1="bg"', svg)
    svg = svg.replace('"currentColor"', '"ink"')
    svg = re.sub(r"\b([a-z]+)([A-Z])([a-z]+)=", lambda k: f"{k.group(1)}-{k.group(2).lower()}{k.group(3)}=", svg)
    return " ".join(line.strip() for line in svg.splitlines() if line.strip())


body = source[source.index("const MARKS") :]
body = body[: body.index("\n}\n") + 2]
marks = {}
for m in re.finditer(r"^  (\w+): \(\n(.*?)\n  \),", body, re.S | re.M):
    marks[m.group(1)] = svg_of(m.group(2))

# The radio (a station with no DJ, or a DJ this widget doesn't know yet): its speaker's centre is
# a mask on the web, a cut-out here.
radio = source[source.index("export function RadioLogo") :]
radio = radio[radio.index("</defs>") + len("</defs>") : radio.index("</svg>")]
radio = re.sub(r' mask=\{`url\(#\$\{mask\}\)`\}', "", radio)
radio = radio.replace(
    '<circle cx="15.5" cy="32" r="6.5" fill="var(--color-accent)" />',
    '<circle cx="15.5" cy="32" r="6.5" fill="var(--color-accent)" />\n<circle cx="15.5" cy="32" r="2" fill="var(--dj-bg)" />',
)
assert 'r="2" fill="var(--dj-bg)"' in radio, "the radio's speaker has changed: look at RadioLogo"
marks["radio"] = svg_of(radio)

out = here / "Sources" / "DjMarks.swift"
lines = [
    "// Made by update-dj-logos.py from Play's DjLogo.tsx: don't change it here.",
    "",
    "/// The DJs' logos, as Play's: SVG on a 48-unit square, painted `ink` (the text's colour),",
    "/// `accent`, or `bg` (what's behind: where one part covers another). `radio` is a station",
    "/// with no DJ, and a DJ this widget doesn't know yet.",
    "enum DjMarks {",
    "    static let svg: [String: String] = [",
]
for name, svg in marks.items():
    lines.append(f'        "{name}": #"<svg>{svg}</svg>"#,')
lines += ["    ]", "}", ""]
out.write_text("\n".join(lines))
print(f"{len(marks)} logos: {', '.join(marks)}")
