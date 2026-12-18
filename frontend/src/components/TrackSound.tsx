import { useTrackSound } from '../api/sonic'
import { Along } from './Along'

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
  if (facts.length === 0 && instruments.length === 0) return null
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
    </section>
  )
}
