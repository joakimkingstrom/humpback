import { useState, type ReactNode } from 'react'
import { Dialog } from './Dialog'
import { Button } from './ui'

type Ask = {
  /** The question, as the dialog's title. */
  title: string
  /** What happens, in a sentence (optional). */
  body?: ReactNode
  /** The button that goes ahead, saying what it does. */
  yes: string
  /** The button that doesn't (default "Cancel"). */
  no?: string
  /** Something that can't be undone: the button's in the danger colour. */
  danger?: boolean
  then: () => void
}

/** The app's own "Are you sure?" (not the browser's): `ask({...})` opens it, and `dialog` goes
 * in the page. */
export function useConfirm(): [(ask: Ask) => void, ReactNode] {
  const [open, setOpen] = useState<Ask | null>(null)
  const dialog = open && (
    <Dialog title={open.title} onClose={() => setOpen(null)} panelClassName="w-full max-w-md">
      <div className="space-y-4 text-sm">
        {open.body && <p>{open.body}</p>}
        <div className="flex flex-wrap gap-2">
          <Button
            variant={open.danger ? 'danger' : 'primary'}
            onClick={() => {
              setOpen(null)
              open.then()
            }}
          >
            {open.yes}
          </Button>
          <Button variant="ghost" onClick={() => setOpen(null)}>
            {open.no ?? 'Cancel'}
          </Button>
        </div>
      </div>
    </Dialog>
  )
  return [setOpen, dialog]
}
