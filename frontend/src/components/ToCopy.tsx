import { useState } from 'react'
import { Button } from './ui'

/** Something to copy and take elsewhere (a password for an app, a link for another server),
 * with what it is beside it and a button that copies it. */
export function ToCopy({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="w-24 shrink-0 text-muted">{label}</span>
      <code className="min-w-0 flex-1 break-all rounded bg-surface-2 px-2 py-1 text-xs">{value}</code>
      <Button
        size="sm"
        aria-label={`Copy the ${label.toLowerCase()}`}
        onClick={() => void navigator.clipboard?.writeText(value).then(() => setCopied(true))}
      >
        {copied ? 'Copied' : 'Copy'}
      </Button>
    </div>
  )
}
