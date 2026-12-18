import { useState } from 'react'
import { useDevPart } from '../devOptions'
import { useTrackSound } from '../api/sonic'
import { Along } from './Along'
import { Button, FoldChevron } from './ui'

const HEAVY = ['Very soft', 'Soft', 'In the middle', 'Heavy', 'Very heavy']
const ENERGY = ['Very calm', 'Calm', 'In the middle', 'Lively', 'Very lively']
/** A place on a dial (-1 to 1, by rank among the library's tracks), in words. */
const placed = (words: string[], at: number) => words[at < -0.6 ? 0 : at < -0.2 ? 1 : at < 0.2 ? 2 : at < 0.6 ? 3 : 4]

// A key or a tempo the analysis isn't sure of isn't shown (as the DJ doesn't mix by it).
const KEY_SURE = 0.5
const TEMPO_SURE = 0.2
const STYLE_SURE = 0.15

/** A style as Discogs names it ("Rock---Doom Metal"): its own name. */
const styleName = (style: string) => style.split('---').at(-1) ?? style

/**
 * What the track sounds like, from Humpback's own analysis: its key and tempo, where it sits on
 * the dials, the styles it sounds like and the instruments heard in it (and where along it).
 * Nothing for a track that hasn't been analysed.
 */
export function TrackSound({ libraryId, itemKey, title = 'The sound' }: { libraryId: number; itemKey: number; title?: string }) {
  const sound = useTrackSound(libraryId, itemKey)
  const dev = useDevPart('numbers')
  if (!sound) return null
  const m = sound.measures ?? {}
  const facts: [string, string][] = []
  if (typeof m.key === 'string' && Number(m.key_strength) >= KEY_SURE) facts.push(['Key', `${m.key} ${m.mode ?? ''}`.trim()])
  if (typeof m.tempo_bpm === 'number' && Number(m.tempo_strength) >= TEMPO_SURE) facts.push(['Tempo', `${Math.round(m.tempo_bpm)} BPM`])
  if (typeof sound.heavy === 'number') facts.push(['Heaviness', placed(HEAVY, sound.heavy)])
  if (typeof sound.energy === 'number') facts.push(['Energy', placed(ENERGY, sound.energy)])
  const styles = (sound.styles ?? [])
    .filter((s) => s.score >= STYLE_SURE)
    .slice(0, 3)
    .map((s) => styleName(s.style))
  if (styles.length) facts.push(['Sounds like', styles.join(', ')])
  const instruments = sound.instruments ?? []
  if (facts.length === 0 && instruments.length === 0 && !dev) return null
  return (
    <section aria-label={title} className="relative">
      <h4 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted">{title}</h4>
      {facts.length > 0 && (
        <dl className="flex flex-wrap gap-x-6 gap-y-2">
          {facts.map(([k, v]) => (
            <div key={k}>
              <dt className="text-[11px] font-semibold uppercase tracking-wider text-muted">{k}</dt>
              <dd className="font-medium">{v}</dd>
            </div>
          ))}
        </dl>
      )}
      {instruments.length > 0 && (
        <ul aria-label="Instruments heard" className={`space-y-1.5 ${facts.length ? 'mt-3' : ''}`}>
          {instruments.map((i) => (
            <li key={i.name} className="flex items-center gap-3">
              <span className="w-32 shrink-0 truncate font-medium">{i.name}</span>
              <Along along={i.along} label={`Where ${i.name} is heard along the track`} className="h-2.5 min-w-0 flex-1" />
            </li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-xs text-muted">
        From Humpback’s own analysis of the track
        {instruments.length ? '; the instruments are a guess (beta): the ones that stand out most, brighter where it hears them' : ''}.
      </p>
      {dev && <AnalysisNumbers sound={sound} />}
    </section>
  )
}

type Sound = NonNullable<ReturnType<typeof useTrackSound>>

const two = (n: unknown) => (typeof n === 'number' ? (Math.round(n * 100) / 100).toString() : String(n))

/** Dev mode (see private/dev-mode.md): every number the analysis has for the track, the ones too
 * unsure to be shown above too, against the limits they're shown by. */
function AnalysisNumbers({ sound }: { sound: Sound }) {
  const [open, setOpen] = useState(false)
  const m = sound.measures ?? {}
  const sure = (value: unknown, limit: number) => (Number(value) >= limit ? 'shown' : `not shown: under ${limit}`)
  const rows: [string, string][] = [
    ...(m.key !== undefined
      ? [
          ['Key', `${String(m.key)} ${String(m.mode ?? '')}, strength ${two(m.key_strength)} (${sure(m.key_strength, KEY_SURE)})`] as [
            string,
            string,
          ],
        ]
      : []),
    ...(m.tempo_bpm !== undefined
      ? [
          ['Tempo', `${two(m.tempo_bpm)} BPM, strength ${two(m.tempo_strength)} (${sure(m.tempo_strength, TEMPO_SURE)})`] as [
            string,
            string,
          ],
        ]
      : []),
    ['Heaviness', sound.heavy === null || sound.heavy === undefined ? 'not placed' : `${two(sound.heavy)} (−1 to 1, by rank)`],
    ['Energy', sound.energy === null || sound.energy === undefined ? 'not placed' : `${two(sound.energy)} (−1 to 1, by rank)`],
    ...Object.entries(m)
      .filter(([k]) => !['key', 'mode', 'key_strength', 'tempo_bpm', 'tempo_strength'].includes(k))
      .map(([k, v]) => [k, two(v)] as [string, string]),
    ['Audio', sound.audio_id],
  ]
  return (
    <div className="mt-2 text-xs">
      <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen(!open)} className="-ml-3">
        <FoldChevron open={open} />
        The analysis’s numbers
      </Button>
      {open && (
        <div className="mt-1 space-y-3">
          <dl aria-label="Measures" className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 tabular-nums">
            {rows.map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="text-muted">{k}</dt>
                <dd className="min-w-0 break-words">{v}</dd>
              </div>
            ))}
          </dl>
          <div>
            <p className="mb-1 text-muted">Styles (shown: the top three at {STYLE_SURE} or more)</p>
            <ol aria-label="Styles" className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 tabular-nums">
              {(sound.styles ?? []).map((st, k) => (
                <li key={st.style} className={`contents ${k < 3 && st.score >= STYLE_SURE ? '' : 'text-muted'}`}>
                  <span className="min-w-0 truncate">{st.style.replace('---', ' · ')}</span>
                  <span>{st.score.toFixed(3)}</span>
                </li>
              ))}
            </ol>
          </div>
          {(sound.instruments ?? []).length > 0 && (
            <div>
              <p className="mb-1 text-muted">Instruments (share of the track)</p>
              <ul className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 tabular-nums">
                {(sound.instruments ?? []).map((i) => (
                  <li key={i.name} className="contents">
                    <span>{i.name}</span>
                    <span>{two(i.share)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
