/** Whether an artist's in My library, for a map's tooltip: green in, red out, and in words. */
export function MineMark({ inside }: { inside: boolean }) {
  return (
    <span className={`flex items-center gap-1.5 ${inside ? 'text-ok' : 'text-danger'}`}>
      <span aria-hidden className="size-2 shrink-0 rounded-full bg-current" />
      {inside ? 'In my library' : 'Not in my library'}
    </span>
  )
}
