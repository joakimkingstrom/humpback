// Karaoke's timing on the TV: the same as frontend/src/player/karaoke.ts (the receiver has no
// build step; src/player/karaokeReceiver.test.ts keeps the two alike). The lines come from the
// computer already timed: [{t, e, text, words: [{t, e, text}]}], in seconds.
;(function (root) {
  const COUNT_IN_GAP = 6
  const INSTRUMENTAL_GAP = 8

  const lineAt = (lines, t) => lines.findIndex((l) => t < l.e)
  const filled = (t, from, to) => Math.max(0, Math.min(1, (t - from) / Math.max(0.05, to - from)))

  function karaokeAt(lines, t) {
    const cur = lineAt(lines, t)
    if (!lines.length || cur < 0) return { slots: [-1, -1], sung: -1, dots: 0, instrumental: null, title: false, done: lines.length > 0 }
    const line = lines[cur]
    const prevEnd = cur ? lines[cur - 1].e : 0
    const gap = line.t - prevEnd
    const waiting = t < line.t
    const title = cur === 0 && line.t > 4 && t < line.t - 3
    const counting = waiting && gap > COUNT_IN_GAP && line.t - t <= 3
    const dots = counting ? Math.min(3, Math.ceil(line.t - t)) : 0
    const away = (cur === 0 && title) || (cur > 0 && waiting && gap > COUNT_IN_GAP && line.t - t > 5)
    const instrumental = cur > 0 && waiting && gap > INSTRUMENTAL_GAP && !counting && t > prevEnd + 1 ? Math.ceil(line.t - t) : null
    if (away) return { slots: [-1, -1], sung: cur, dots, instrumental, title, done: false }
    const other = cur + 1 < lines.length ? cur + 1 : -1
    const slots = cur % 2 === 0 ? [cur, other] : [other, cur]
    return { slots, sung: cur, dots, instrumental, title, done: false }
  }

  function singRows(lines) {
    const rows = []
    lines.forEach((l, i) => {
      if (l.t - (i ? lines[i - 1].e : 0) > INSTRUMENTAL_GAP) rows.push({ gap: true, line: i })
      rows.push({ gap: false, line: i })
    })
    return rows
  }

  function singRowAt(rows, lines, t) {
    const cur = lineAt(lines, t)
    if (cur < 0) return rows.length
    const gapRow = rows.findIndex((r) => r.gap && r.line === cur)
    if (gapRow >= 0 && t < lines[cur].t) return gapRow
    return rows.findIndex((r) => !r.gap && r.line === cur)
  }

  root.humpbackKaraoke = { lineAt, filled, karaokeAt, singRows, singRowAt }
})(globalThis)
