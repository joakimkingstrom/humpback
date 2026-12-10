import type { ReactNode } from 'react'

/** One of a list of things chosen (an artist, a word), with a cross to take it out again. */
export function Removable({ children, onRemove, label }: { children: ReactNode; onRemove: () => void; label: string }) {
  return (
    <li className="inline-flex items-center gap-1 rounded-full border border-border bg-surface-2 py-1 pl-3 pr-1 text-sm">
      {children}
      <button
        type="button"
        onClick={onRemove}
        aria-label={label}
        className="flex size-5 items-center justify-center rounded-full text-muted hover:bg-border hover:text-text"
      >
        ×
      </button>
    </li>
  )
}
