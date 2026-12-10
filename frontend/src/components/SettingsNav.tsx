import type { ReactNode } from 'react'
import { NavLink } from 'react-router'
import { settingsLink, settingsSubLink, type Group, type Section } from '../settingsSearch'

/** A settings tab with a sidebar: the list of its pages beside the page shown (on a phone, a
 * picker above it), under the page's name. */
export function SettingsSide({
  label,
  nav,
  picker,
  heading,
  children,
}: {
  label: string
  nav: ReactNode
  picker: ReactNode
  heading: ReactNode
  children: ReactNode
}) {
  return (
    <div className="grid gap-6 lg:grid-cols-[13rem_minmax(0,1fr)] lg:gap-8">
      <nav aria-label={label} className="hidden lg:block">
        {nav}
      </nav>
      <div className="min-w-0">
        <div className="mb-4 space-y-2 lg:hidden">{picker}</div>
        <h2 className="mb-4 hidden text-lg font-semibold lg:block">{heading}</h2>
        {children}
      </div>
    </div>
  )
}

/** A settings sidebar's groups of pages, each under its name if it has one (`open`: whether a page's parts show under it). */
export function SettingsNavGroups({ groups, open }: { groups: Group[]; open: (s: Section) => boolean }) {
  return groups.map((g) => (
    <div key={g.name} className="mb-5">
      {g.name && <p className="mb-1 px-3 text-[11px] font-semibold uppercase tracking-wider text-muted">{g.name}</p>}
      {g.sections.map((s) => (
        <div key={s.to}>
          <NavLink to={s.children ? s.children[0].to : s.to} end={s.end} className={settingsLink}>
            {s.label}
          </NavLink>
          {s.children && open(s) && (
            <div className="mb-1 ml-3 mt-0.5 border-l border-border pl-2">
              {s.children.map((c) => (
                <NavLink key={c.to} to={c.to} end={c.end} className={settingsSubLink}>
                  {c.label}
                </NavLink>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  ))
}

/** The search field above the settings' list: it narrows the list as you type; Enter opens
 * the first page left, Esc clears it. */
export function SettingsSearch({
  query,
  onChange,
  onOpen,
  className = '',
}: {
  query: string
  onChange: (query: string) => void
  onOpen: () => void
  className?: string
}) {
  return (
    <label
      className={`pop-field flex items-center gap-2 rounded-lg border border-border bg-surface px-2.5 text-muted focus-within:border-accent ${className}`}
    >
      <svg
        viewBox="0 0 24 24"
        className="size-4 shrink-0"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        aria-hidden
      >
        <circle cx="11" cy="11" r="6.5" />
        <path d="M16 16l4.5 4.5" />
      </svg>
      <input
        type="search"
        value={query}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') onOpen()
          if (e.key === 'Escape') onChange('')
        }}
        placeholder="Search settings"
        aria-label="Search settings"
        className="focus-in-box w-full bg-transparent py-1.5 text-sm text-text placeholder:text-muted"
      />
    </label>
  )
}
