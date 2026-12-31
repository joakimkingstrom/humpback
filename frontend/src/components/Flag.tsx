import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import hif from '../assets/flags/hif.svg?url'
import { countryName } from '../places'

/**
 * Countries' flags, drawn (flag-icons' SVGs), not emoji: each is its own small file, loaded
 * when it's first shown.
 */
const FILES = import.meta.glob('../../node_modules/flag-icons/flags/4x3/*.svg', { query: '?url', import: 'default' }) as Record<
  string,
  () => Promise<string>
>
const loaded = new Map<string, string>()

/** Flags of their own a few artists have, shown in place of their country's (the server says
 * whose: an easter egg). */
const OWN = { hif: { url: hif, name: 'Hammarby IF' } }
export type OwnFlag = keyof typeof OWN

/** A country's flag picture (its ISO code: "SE"), once it's loaded; null when there's none. */
function useFlag(code: string | null | undefined): string | null {
  const key = code && /^[A-Za-z]{2}$/.test(code) ? code.toLowerCase() : null
  const [url, setUrl] = useState<{ key: string; url: string } | null>(null)
  useEffect(() => {
    if (!key || loaded.has(key)) return
    const file = FILES[`../../node_modules/flag-icons/flags/4x3/${key}.svg`]
    if (!file) return
    let live = true
    void file().then((u) => {
      loaded.set(key, u)
      if (live) setUrl({ key, url: u })
    })
    return () => {
      live = false
    }
  }, [key])
  if (!key) return null
  return loaded.get(key) ?? (url?.key === key ? url.url : null)
}

/** A small flag, beside a name: the country's, or the artist's own (`own`). */
export function FlagIcon({ code, own, className = 'h-4' }: { code?: string | null; own?: OwnFlag | null; className?: string }) {
  const country = useFlag(own ? null : code)
  const url = own ? OWN[own].url : country
  if (!url) return null
  return (
    <img src={url} alt={flagLabel(code, own)} className={`inline-block aspect-[4/3] rounded-[3px] object-cover shadow-sm ${className}`} />
  )
}

/** What a flag says to somebody who can't see it: where they're from, else whose flag it is. */
function flagLabel(code: string | null | undefined, own: OwnFlag | null | undefined): string {
  if (code) return `From ${countryName(code.toUpperCase())}`
  return own ? OWN[own].name : ''
}

const FlagSlot = createContext<HTMLElement | null>(null)

/**
 * Where a panel's flag goes: across its foot, behind what's in it, pinned there however the
 * content scrolls (above `foot`: what covers the panel's bottom, as the now-playing bar). The
 * panel's box needs `relative isolate`.
 */
export function FlagArea({ foot = '0px', children }: { foot?: string; children: ReactNode }) {
  const [slot, setSlot] = useState<HTMLElement | null>(null)
  return (
    <FlagSlot.Provider value={slot}>
      <div
        ref={setSlot}
        aria-hidden
        className="pointer-events-none absolute inset-x-0 top-0 -z-10 overflow-hidden"
        style={{ bottom: foot }}
      />
      {children}
    </FlagSlot.Provider>
  )
}

/** The flag across the foot of the panel it's in (its FlagArea), faded upwards, as in the Play
 * mockup. */
export function FlagBackdrop({ code, own }: { code: string | null | undefined; own?: OwnFlag | null }) {
  const country = useFlag(own ? null : code)
  const url = own ? OWN[own].url : country
  const slot = useContext(FlagSlot)
  if (!url || !slot) return null
  return createPortal(
    <div
      data-testid="flag-backdrop"
      className="absolute inset-x-0 bottom-0 h-[min(34vh,18rem)] bg-cover bg-[center_75%] opacity-[0.24] [mask-image:linear-gradient(to_top,#000_10%,rgba(0,0,0,.4)_45%,transparent_85%)]"
      style={{ backgroundImage: `url("${url}")` }}
    />,
    slot,
  )
}
