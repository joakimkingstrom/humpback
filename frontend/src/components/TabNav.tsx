import { NavLink } from 'react-router'
import { Tooltip } from './Tooltip'

/** `help`: what the page is for, a tooltip on the tab. */
export type Tab = { to: string; label: string; end?: boolean; help?: string }

/** A tab's look: the current one underlined. */
const tabLook = (on: boolean) =>
  `border-b-2 px-1 pb-2 text-sm font-medium ${on ? 'border-accent text-text' : 'border-transparent text-muted hover:text-text'}`

/** A page's tabs (History, Library, Gigs): links under the title, the current one underlined. */
export function TabNav({ label, tabs, className = '' }: { label: string; tabs: Tab[]; className?: string }) {
  const tab = ({ isActive }: { isActive: boolean }) => tabLook(isActive)
  return (
    <nav
      className={`pop-tabs no-scrollbar mb-6 flex gap-6 overflow-x-auto whitespace-nowrap border-b border-border ${className}`}
      aria-label={label}
    >
      {tabs.map((t) => (
        <NavLink key={t.to} to={t.to} end={t.end} title={t.help} className={tab}>
          {t.label}
        </NavLink>
      ))}
    </nav>
  )
}

/** Tabs within a panel (no pages of their own), looking like TabNav's: `help` is a tooltip on
 * the tab. */
export function Tabs<T extends string>({
  label,
  tabs,
  value,
  onChange,
  className = '',
}: {
  label: string
  tabs: { value: T; label: string; help?: string }[]
  value: T
  onChange: (value: T) => void
  className?: string
}) {
  return (
    <div
      role="tablist"
      aria-label={label}
      className={`no-scrollbar flex gap-5 overflow-x-auto whitespace-nowrap border-b border-border ${className}`}
    >
      {tabs.map((t) => {
        const button = (
          <button
            key={t.value}
            type="button"
            role="tab"
            aria-selected={t.value === value}
            onClick={() => onChange(t.value)}
            className={`-mb-px ${tabLook(t.value === value)}`}
          >
            {t.label}
          </button>
        )
        return t.help ? (
          <Tooltip key={t.value} content={t.help}>
            {button}
          </Tooltip>
        ) : (
          button
        )
      })}
    </div>
  )
}
