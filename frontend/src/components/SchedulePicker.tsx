import { here } from '../timeZone'
import { Select } from './Select'

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const HOURS = Array.from({ length: 24 }, (_, h) => ({ value: String(h), label: `at ${String(h).padStart(2, '0')}:00` }))

type When = { every: 'day' | 'week'; weekday: number; hour: number; tz: string }

/** Every day or every week, on which day, and at what time. A change comes with this browser's
 * time zone, which the hour is then in. */
export function SchedulePicker({ every, weekday, hour, tz, onChange }: When & { onChange: (change: Partial<When>) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Select<'day' | 'week'>
        size="sm"
        label="How often"
        value={every}
        options={[
          { value: 'day', label: 'Every day' },
          { value: 'week', label: 'Every week' },
        ]}
        onChange={(e) => onChange({ every: e, tz: here() })}
      />
      {every === 'week' && (
        <Select
          size="sm"
          label="On"
          value={String(weekday)}
          options={WEEKDAYS.map((d, i) => ({ value: String(i), label: `on ${d}` }))}
          onChange={(d) => onChange({ weekday: Number(d), tz: here() })}
        />
      )}
      <Select size="sm" label="At" value={String(hour)} options={HOURS} onChange={(h) => onChange({ hour: Number(h), tz: here() })} />
      <span className="text-xs text-muted">({tz.replace(/_/g, ' ')} time)</span>
    </div>
  )
}
