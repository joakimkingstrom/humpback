import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type PointerEvent } from 'react'
import { api, unwrap } from '../api/client'
import { usePlayerSettings } from '../api/hooks'
import { forgetRamps } from '../player/engine'
import { quietSpan } from '../player/fades'
import { decibels, wholeLevel } from '../player/soundLevel'
import { Dialog } from './Dialog'
import { Button, Notice, Spinner } from './ui'

type Levels = { levels: number[]; start_ramp?: number[][] | null; end_ramp?: number[][] | null }

const W = 560
const H = 120

/** Dev mode (see private/dev-mode.md), from a track's menu: its loudness as measured, along it
 * and finely at each end, against the quiet ending and intro as they're set; and "Measure again",
 * which reads the file afresh. */
export function LoudnessDialog({
  libraryId,
  itemKey,
  title,
  onClose,
}: {
  libraryId: number
  itemKey: number
  title: string
  onClose: () => void
}) {
  const qc = useQueryClient()
  const settings = usePlayerSettings()
  const key = ['player', libraryId, 'levels-dev', itemKey]
  const found = useQuery({
    queryKey: key,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/player/tracks/{item_key}/levels', {
          params: { path: { library_id: libraryId, item_key: itemKey } },
        }),
      ) as Promise<Levels>,
  })
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState<string | null>(null)
  const again = async () => {
    setBusy(true)
    setFailed(null)
    try {
      const r = await fetch(
        new Request(new URL(`/api/libraries/${libraryId}/player/tracks/${itemKey}/levels/again`, window.location.origin), {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'X-Humpback': '1' },
        }),
      )
      if (!r.ok) throw new Error(`The server said ${r.status}.`)
      qc.setQueryData(key, (await r.json()) as Levels)
      void qc.invalidateQueries({ queryKey: ['player', libraryId, 'levels', itemKey] })
      forgetRamps(itemKey)
    } catch (error) {
      setFailed(error instanceof Error ? error.message : 'It couldn’t be measured again.')
    } finally {
      setBusy(false)
    }
  }
  const d = found.data
  const whole = wholeLevel(d?.levels)
  return (
    <Dialog
      title="Loudness"
      subtitle={title}
      onClose={onClose}
      actions={
        <Button size="sm" busy={busy} onClick={() => void again()}>
          Measure again
        </Button>
      }
    >
      {found.isPending ? (
        <Spinner />
      ) : !d || d.levels.length === 0 ? (
        <p className="text-sm text-muted">Not measured: the file couldn’t be read.</p>
      ) : (
        <div className="space-y-6 text-sm">
          <Chart
            name="Along the track"
            about={`Each of ${d.levels.length} stretches, against full scale. The whole track: ${whole !== null ? decibels(whole) : 'not known'}.`}
            points={d.levels.map((db, k) => [db, k])}
            low={-60}
            high={0}
            x={(k) => `${Math.round((k / (d.levels.length - 1)) * 100)}% in`}
            line={whole}
          />
          <Chart
            name="Intro"
            about={quietAbout(d.start_ramp, settings.fade_start_db, 'intro')}
            points={d.start_ramp ?? []}
            low={-60}
            high={6}
            x={(s) => `${s.toFixed(2)} s in`}
            line={settings.fade_start_db}
            quiet={quietSpan(d.start_ramp, settings.fade_start_db)}
          />
          <Chart
            name="Ending"
            about={quietAbout(d.end_ramp, settings.fade_end_db, 'ending')}
            points={d.end_ramp ?? []}
            low={-60}
            high={6}
            x={(s) => `${s.toFixed(2)} s before the end`}
            line={settings.fade_end_db}
            quiet={quietSpan(d.end_ramp, settings.fade_end_db)}
            backwards
          />
          {failed && <Notice tone="error">{failed}</Notice>}
        </div>
      )}
    </Dialog>
  )
}

function quietAbout(ramp: number[][] | null | undefined, limit: number, what: 'intro' | 'ending') {
  const span = quietSpan(ramp, limit)
  const n = ramp?.length ?? 0
  const known = n ? ramp![n - 1][1] : 0
  return span === null
    ? `Not measured.`
    : `Each half second of the ${what === 'intro' ? 'first' : 'last'} ${known.toFixed(1)} s, against the whole track. Quiet ${what} (below ${decibels(limit).replace('.0', '')}, the dashed line): ${span.toFixed(1)} s.`
}

/** One series, (value, x) points, as a line, with a dashed line at `line` (dB) and the quiet
 * part shaded; the value under the pointer said beside it. `backwards`: x counts back from the
 * right (an ending). */
function Chart({
  name,
  about,
  points,
  low,
  high,
  x,
  line,
  quiet,
  backwards = false,
}: {
  name: string
  about: string
  points: number[][]
  low: number
  high: number
  x: (at: number) => string
  line: number | null
  quiet?: number | null
  backwards?: boolean
}) {
  const [hover, setHover] = useState<number | null>(null)
  if (points.length < 2) return null
  const xs = points.map((p) => p[1])
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)]
  const px = (v: number) => {
    const share = x1 > x0 ? (v - x0) / (x1 - x0) : 0
    return (backwards ? 1 - share : share) * W
  }
  const py = (db: number) => ((high - Math.min(Math.max(db, low), high)) / (high - low)) * H
  const path = points.map((p, k) => `${k ? 'L' : 'M'}${px(p[1]).toFixed(1)},${py(p[0]).toFixed(1)}`).join('')
  const move = (e: PointerEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect()
    const at = ((e.clientX - box.left) / box.width) * W
    let best = 0
    points.forEach((p, k) => Math.abs(px(p[1]) - at) < Math.abs(px(points[best][1]) - at) && (best = k))
    setHover(best)
  }
  const shown = hover !== null ? points[hover] : null
  const quietTo = quiet != null && quiet > 0 ? px(Math.min(quiet, x1)) : null
  return (
    <figure>
      <figcaption className="mb-1 flex items-baseline justify-between gap-3">
        <span className="font-medium">{name}</span>
        <span className="text-xs tabular-nums text-muted">{shown ? `${decibels(shown[0])} · ${x(shown[1])}` : ''}</span>
      </figcaption>
      <div className="relative">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="h-28 w-full touch-none overflow-visible rounded-lg bg-surface-2"
          preserveAspectRatio="none"
          role="img"
          aria-label={`${name}: ${about}`}
          onPointerMove={move}
          onPointerLeave={() => setHover(null)}
        >
          {quietTo !== null && (
            <rect x={backwards ? quietTo : 0} width={backwards ? W - quietTo : quietTo} y={0} height={H} className="fill-accent/15" />
          )}
          {line !== null && (
            <line
              x1={0}
              x2={W}
              y1={py(line)}
              y2={py(line)}
              className="stroke-muted"
              strokeDasharray="4 4"
              vectorEffect="non-scaling-stroke"
            />
          )}
          <path d={path} fill="none" className="stroke-accent" strokeWidth={2} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
          {shown && <line x1={px(shown[1])} x2={px(shown[1])} y1={0} y2={H} className="stroke-text/40" vectorEffect="non-scaling-stroke" />}
        </svg>
        <span className="pointer-events-none absolute left-1.5 top-1 text-[10px] tabular-nums text-muted" aria-hidden>
          {`${high > 0 ? '+' : ''}${decibels(high).replace('.0', '')}`}
        </span>
        <span className="pointer-events-none absolute bottom-1 left-1.5 text-[10px] tabular-nums text-muted" aria-hidden>
          {decibels(low).replace('.0', '')}
        </span>
      </div>
      <p className="mt-0.5 flex justify-between text-[10px] tabular-nums text-muted" aria-hidden>
        <span>{x(backwards ? x1 : x0)}</span>
        <span>{x(backwards ? x0 : x1)}</span>
      </p>
      <p className="mt-1 text-xs text-muted">{about}</p>
    </figure>
  )
}
