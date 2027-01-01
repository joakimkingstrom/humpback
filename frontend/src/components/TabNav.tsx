import { usePageName } from '../pageName'
import { NavLink, useLocation } from 'react-router'
import { NAV_ON, navClass, TAB_ON } from './looks'
import { useSlidingMarker } from './slidingPill'
import { Tooltip } from './Tooltip'

/** `help`: what the page is for, a tooltip on the tab. */
export type Tab = { to: string; label: string; end?: boolean; help?: string }

/** A tab's look: the current one's words firmer. Its underline is the row's: one that slides
 * from tab to tab (TAB_ON, for useSlidingMarker). */
const tabLook = (on: boolean) =>
  `relative z-[1] border-b-2 border-transparent px-1 pb-2 text-sm font-medium transition-colors ${on ? 'text-text' : 'text-muted hover:text-text'}`

/** A page's tabs (History, Library, Gigs): links under the title, the current one underlined. */
export function TabNav({ label, tabs, className = '' }: { label: string; tabs: Tab[]; className?: string }) {
  const { pathname } = useLocation()
  const marker = useSlidingMarker<HTMLElement>(pathname, TAB_ON)
  const tab = ({ isActive }: { isActive: boolean }) => tabLook(isActive)
  const open = tabs.find((t) => pathname === t.to || (!t.end && pathname.startsWith(`${t.to}/`)))
  usePageName(open && `${open.label} · ${label}`, 'tab')
  return (
    <nav
      ref={marker.box}
      className={`pop-tabs no-scrollbar relative mb-6 flex gap-6 overflow-x-auto whitespace-nowrap border-b border-border ${className}`}
      aria-label={label}
    >
      {marker.node}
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
  const marker = useSlidingMarker<HTMLDivElement>(value, TAB_ON)
  return (
    <div
      ref={marker.box}
      role="tablist"
      aria-label={label}
      className={`no-scrollbar relative flex gap-5 overflow-x-auto whitespace-nowrap border-b border-border ${className}`}
    >
      {marker.node}
      {tabs.map((t) => {
        const button = (
          <button
            key={t.value}
            type="button"
            role="tab"
            aria-selected={t.value === value}
            data-on={t.value === value || undefined}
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

/** Tabs at the top of a side panel (About, Lyrics, the queue), looking like the header's pages:
 * the one you're on on a background that slides from tab to tab (NAV_ON). */
export function PanelTabs<T extends string>({
  tabs,
  value,
  onChange,
  className = '',
}: {
  tabs: { value: T; label: string }[]
  value: T
  onChange: (value: T) => void
  className?: string
}) {
  const marker = useSlidingMarker<HTMLDivElement>(value, NAV_ON)
  return (
    <div ref={marker.box} role="tablist" className={`relative flex items-center gap-1 ${className}`}>
      {marker.node}
      {tabs.map((t) => (
        <button
          key={t.value}
          type="button"
          role="tab"
          aria-selected={t.value === value}
          onClick={() => onChange(t.value)}
          className={navClass({ isActive: t.value === value })}
        >
          {t.label}
        </button>
      ))}
    </div>
  )
}
