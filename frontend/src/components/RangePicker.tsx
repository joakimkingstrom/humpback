import { rangeOptions } from '../ranges'
import { Chip } from './ui'

/** A row of period chips (scrolls sideways on small screens). */
export function RangePicker({
  range,
  firstListen,
  onChange,
}: {
  range: string
  firstListen: string | null | undefined
  onChange: (range: string) => void
}) {
  return (
    <div className="no-scrollbar -mx-4 overflow-x-auto px-4">
      <div className="flex w-max gap-1.5" role="group" aria-label="Period">
        {rangeOptions(firstListen).map(([key, label]) => (
          <Chip key={key} on={key === range} onClick={() => onChange(key)} size="md">
            {label}
          </Chip>
        ))}
      </div>
    </div>
  )
}
