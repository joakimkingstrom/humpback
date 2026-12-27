/** Parts of About, shared by now playing's panel and a broadcast's page. */

type Member = { mbid?: string; name: string; instruments: string[]; begin: string | null; end: string | null; current: boolean }

/** The short facts under a bio: where they're from, their genres. */
export function Facts({ facts }: { facts: [string, string][] }) {
  if (!facts.length) return null
  return (
    <dl className="mt-4 flex flex-wrap gap-x-6 gap-y-2">
      {facts.map(([k, v]) => (
        <div key={k}>
          <dt className="text-[11px] font-semibold uppercase tracking-wider text-muted">{k}</dt>
          <dd className="font-medium">{v}</dd>
        </div>
      ))}
    </dl>
  )
}

/** Who's in the band, and who was. */
export function Members({ band }: { band: Member[] }) {
  if (!band.length) return null
  return (
    <section className="relative">
      <h4 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted">Members</h4>
      <ul className="space-y-1.5">
        {band.slice(0, 8).map((m) => (
          <li key={m.mbid ?? m.name} className={`flex items-center gap-2.5 ${m.current ? '' : 'opacity-60'}`}>
            <Initials name={m.name} />
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium">{m.name}</span>
              {m.instruments.length > 0 && (
                <span className="block truncate text-xs text-muted">{m.instruments.slice(0, 3).join(', ')}</span>
              )}
            </span>
            <span className="shrink-0 text-xs text-muted tabular-nums">
              {m.begin?.slice(0, 4) ?? ''}–{m.end?.slice(0, 4) ?? ''}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Initials({ name }: { name: string }) {
  const letters = name
    .split(/\s+/)
    .map((w) => w[0])
    .join('')
    .slice(0, 2)
    .toUpperCase()
  const hue = [...name].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7)
  return (
    <span
      aria-hidden
      className="flex size-8 shrink-0 items-center justify-center rounded-full text-[11px] font-bold text-white"
      style={{ background: `hsl(${hue} 35% 38%)` }}
    >
      {letters}
    </span>
  )
}
