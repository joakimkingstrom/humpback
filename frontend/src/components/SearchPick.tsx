import { useState } from 'react'
import { fieldClass } from './looks'

export type Found = { key: number; label: string; sub?: string | null }

/** A search field with the app's own list of matches under it. */
export function SearchPick({
  placeholder,
  query,
  onQuery,
  found,
  loading,
  onPick,
}: {
  placeholder: string
  query: string
  onQuery: (q: string) => void
  found: Found[]
  loading: boolean
  onPick: (f: Found) => void
}) {
  const [open, setOpen] = useState(false)
  return (
    <div className="relative max-w-md" onBlur={(e) => !e.currentTarget.contains(e.relatedTarget as Node) && setOpen(false)}>
      <input
        type="search"
        value={query}
        placeholder={placeholder}
        aria-label={placeholder}
        onChange={(e) => {
          onQuery(e.target.value)
          setOpen(true)
        }}
        onFocus={() => setOpen(true)}
        className={`w-full ${fieldClass}`}
      />
      {open && query.trim().length >= 2 && (
        <ul
          role="listbox"
          className="absolute z-20 mt-1 max-h-64 w-full overflow-y-auto rounded-xl border border-border glass bg-surface p-1 shadow-2xl"
        >
          {found.length === 0 && <li className="px-3 py-2 text-sm text-muted">{loading ? 'Looking…' : 'Nothing found'}</li>}
          {found.map((f) => (
            <li key={f.key}>
              <button
                type="button"
                role="option"
                aria-selected={false}
                // (Safari doesn't focus a button it's clicking: the field would lose focus to
                // nothing, close the list, and the click would land on nothing. So it stays.)
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => {
                  onPick(f)
                  setOpen(false)
                }}
                className="block w-full rounded-lg px-3 py-1.5 text-left text-sm hover:bg-surface-2"
              >
                {f.sub && <span className="text-muted">{f.sub} · </span>}
                {f.label}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
