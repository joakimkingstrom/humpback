import { useEffect, useState } from 'react'
import { countryName } from '../places'

/**
 * Countries' flags, drawn (flag-icons' SVGs), not emoji: each is its own small file, loaded
 * when it's first shown.
 */
const FILES = import.meta.glob('../../node_modules/flag-icons/flags/4x3/*.svg', { query: '?url', import: 'default' }) as Record<string, () => Promise<string>>
const loaded = new Map<string, string>()

/** A country's flag picture (its ISO code: "SE"), once it's loaded; null when there's none. */
export function useFlag(code: string | null | undefined): string | null {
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

/** A small flag, beside a name. */
export function FlagIcon({ code, className = 'h-4' }: { code: string; className?: string }) {
  const url = useFlag(code)
  if (!url) return null
  return <img src={url} alt={`From ${countryName(code.toUpperCase())}`} className={`inline-block aspect-[4/3] rounded-[3px] object-cover shadow-sm ${className}`} />
}

/**
 * The flag across the foot of a panel, faded upwards (as in the Play mockup). Put it last in
 * the panel's scrolling content (in an `isolate` flex column at least as tall as the panel):
 * it's at the foot, and stays there as the content scrolls, behind it (above what covers the
 * panel's foot: `--flag-foot`).
 */
export function FlagBackdrop({ code }: { code: string | null | undefined }) {
  const url = useFlag(code)
  if (!url) return null
  return (
    <div aria-hidden className="pointer-events-none sticky bottom-[var(--flag-foot,0px)] -z-10 -mx-5 mt-auto h-0">
      <div
        data-testid="flag-backdrop"
        className="absolute inset-x-0 bottom-0 h-[min(34vh,18rem)] bg-cover bg-[center_75%] opacity-[0.24] [mask-image:linear-gradient(to_top,#000_10%,rgba(0,0,0,.4)_45%,transparent_85%)]"
        style={{ backgroundImage: `url("${url}")` }}
      />
    </div>
  )
}
