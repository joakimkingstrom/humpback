/** A passing word on what just happened, with something to do about it (Undo): the player's
 * over its bar, and My library's. */
export function Note({
  text,
  action,
  className = '',
}: {
  text: string
  action?: { label: string; run: () => void } | null
  className?: string
}) {
  return (
    <div
      role="status"
      className={`flex max-w-md items-center gap-2 rounded-full border border-border bg-surface-2 px-3 py-1.5 text-xs shadow-lg ${className}`}
    >
      <span className="truncate">{text}</span>
      {action && (
        <button type="button" onClick={action.run} className="shrink-0 font-semibold text-accent hover:underline">
          {action.label}
        </button>
      )}
    </div>
  )
}
