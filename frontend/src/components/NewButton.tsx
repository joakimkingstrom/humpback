import { Link } from 'react-router'
import { buttonClass } from './looks'

/** Making something new (a station, a playlist, a mix tape): at the top right of its page, in
 * the accent colour, with a plus. */
export function NewButton({ to, label, quiet = false }: { to: string; label: string; quiet?: boolean }) {
  return (
    <Link to={to} className={`${buttonClass(quiet ? 'secondary' : 'primary', 'none', true)} shrink-0 gap-1.5 py-2 pl-3 pr-4 text-sm`}>
      <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" aria-hidden>
        <path d="M12 5v14M5 12h14" />
      </svg>
      {label}
    </Link>
  )
}
