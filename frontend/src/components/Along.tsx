/** How clearly something is heard along a track: a strip, a step for every ten seconds, the
 * clearer the brighter (digits 0 to 9). */
export function Along({ along, label, className = 'h-3 min-w-24 flex-1' }: { along: string; label: string; className?: string }) {
  return (
    <span role="img" aria-label={label} className={`flex gap-px overflow-hidden rounded-sm ${className}`}>
      {[...along].map((digit, i) => (
        <span key={i} className="flex-1 bg-accent" style={{ opacity: 0.12 + (Number(digit) / 9) * 0.88 }} />
      ))}
    </span>
  )
}
