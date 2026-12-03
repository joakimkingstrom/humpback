import { Link } from 'react-router'

/** Making something new (a station, a playlist, a mix tape): at the top right of its page, in
 * the accent colour, with a plus. */
export function NewButton({ to, label, quiet = false }: { to: string; label: string; quiet?: boolean }) {
  return (
    <Link
      to={to}
      className={`inline-flex shrink-0 items-center gap-1.5 rounded-full py-2 pl-3 pr-4 text-sm font-semibold ${
        quiet ? 'border border-border hover:bg-surface-2' : 'bg-accent text-on-accent hover:bg-accent-strong'
      }`}
    >
      <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" aria-hidden>
        <path d="M12 5v14M5 12h14" />
      </svg>
      {label}
    </Link>
  )
}
