import type { Schemas } from '../api/client'
import { useInstruments } from '../api/sonic'
import { Segmented } from './Segmented'
import { Select } from './Select'

export type Instrument = { name: string; much: number }

/** How much of a track an instrument must be heard in (Instrument.much, 0 to 4). */
export const MUCH: [string, string][] = [
  ['0', 'A touch'],
  ['1', 'Some'],
  ['2', 'A fair bit'],
  ['3', 'Half'],
  ['4', 'All through'],
]
export const muchText = (much: number) => MUCH[much]?.[1] ?? MUCH[1][1]

export const instrumentOf = (i: Schemas['Instrument'] | null | undefined): Instrument | null =>
  i ? { name: i.name, much: i.much ?? 1 } : null

/** How much of it: its own control, so it can sit apart from the instrument's name. */
export function HowMuch({ value, onChange }: { value: Instrument; onChange: (value: Instrument) => void }) {
  return (
    <Segmented
      label={`How much ${value.name}`}
      size="sm"
      value={String(value.much)}
      options={MUCH}
      onChange={(much) => onChange({ ...value, much: Number(much) })}
    />
  )
}

/**
 * An instrument a track must have, and how much of it: from Humpback's own analysis, so
 * there's nothing to choose (and nothing shown) until it has listened for instruments.
 */
export function InstrumentPick({
  libraryId,
  value,
  onChange,
}: {
  libraryId: number
  value: Instrument | null
  onChange: (value: Instrument | null) => void
}) {
  const known = useInstruments(libraryId).data ?? []
  if (known.length === 0 && !value) return null
  // (One it no longer listens for can still be taken off.)
  const names = value && !known.some((i) => i.name === value.name) ? [{ name: value.name, tracks: 0 }, ...known] : known
  return (
    <>
      <Select
        label="Instrument"
        value={value?.name ?? ''}
        options={[
          { value: '', label: 'Any instrument' },
          ...names.map((i) => ({ value: i.name, label: `${i.name} (${i.tracks.toLocaleString('en-GB')})` })),
        ]}
        onChange={(name) => onChange(name ? { name, much: value?.much ?? 1 } : null)}
      />
      {value && <HowMuch value={value} onChange={onChange} />}
    </>
  )
}

/** Whether there's an instrument to choose (or one chosen), so its row or field shows. */
export function useHasInstruments(libraryId: number, value: Instrument | null): boolean {
  return (useInstruments(libraryId).data?.length ?? 0) > 0 || value !== null
}
