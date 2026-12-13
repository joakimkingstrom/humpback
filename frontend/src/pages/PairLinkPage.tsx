import { useState } from 'react'
import { Button } from '../components/ui'
import { LoginShell } from './LoginPage'

/** Where a pairing link leads when it's opened in a browser. The link isn't for people: it's
 * for another Humpback server's admin to paste into their own. So this says what to do with
 * it, and nothing about whether it still works. */
export function PairLinkPage() {
  const [copied, setCopied] = useState(false)
  const link = `${window.location.origin}${window.location.pathname}`
  return (
    <LoginShell>
      <div className="space-y-4 text-left text-sm">
        <p className="font-medium">This is a link for pairing two Humpback servers.</p>
        <p className="text-muted">
          It isn’t a page to sign in on. If you run a Humpback server and were sent this link, copy it and paste it into your own server,
          under <b className="font-medium text-text">Settings → humpback.network → Sharing → Pair with another humpback</b>. Only an admin
          can do that.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <code className="min-w-0 flex-1 break-all rounded bg-surface-2 px-2 py-1 text-xs">{link}</code>
          <Button
            onClick={() => {
              void navigator.clipboard.writeText(link).then(() => setCopied(true))
            }}
          >
            {copied ? 'Copied' : 'Copy'}
          </Button>
        </div>
        <p className="text-muted">A link works once, and for a limited time. If it has run out, ask whoever sent it for a new one.</p>
      </div>
    </LoginShell>
  )
}
