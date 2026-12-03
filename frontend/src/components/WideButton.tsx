import { useWidePage, type WidePage } from '../player/pageWidth'
import { Tooltip } from './Tooltip'

/** The whole width, or the usual: the page's own choice, kept in this browser. */
export function WideButton({ page, className = '' }: { page: WidePage; className?: string }) {
  const [wide, setWide] = useWidePage(page)
  const label = wide ? 'Back to the usual width' : 'Use the whole width'
  return (
    <Tooltip content={label}>
      <button
        type="button"
        aria-label="The whole width"
        aria-pressed={wide}
        onClick={() => setWide(!wide)}
        className={`flex size-9 items-center justify-center rounded-full hover:bg-surface-2 ${wide ? 'text-accent' : 'text-muted hover:text-text'} ${className}`}
      >
        <svg viewBox="0 0 24 24" className="size-[18px]" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          {wide ? <path d="M9 4v16M15 4v16M3 12h3M21 12h-3M5 10l-2 2 2 2M19 10l2 2-2 2" /> : <path d="M3 12h18M6 8l-4 4 4 4M18 8l4 4-4 4M3 4v0" />}
        </svg>
      </button>
    </Tooltip>
  )
}
