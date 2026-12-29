import { fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { expect, it } from 'vitest'
import { useConfirm } from './Confirm'
import { Dialog } from './Dialog'

function Page() {
  const [open, setOpen] = useState(false)
  const [ask, asking] = useConfirm()
  return (
    <>
      <button onClick={() => setOpen(true)}>Open</button>
      {open && (
        <Dialog title="Steps" onClose={() => ask({ title: 'Sure?', yes: 'Leave', then: () => setOpen(false) })}>
          {asking}
        </Dialog>
      )}
    </>
  )
}

it('lets the page scroll again when a dialog closes with a question open over it', () => {
  render(<Page />)
  fireEvent.click(screen.getByText('Open'))
  expect(document.body.style.overflow).toBe('hidden')
  fireEvent.click(screen.getByLabelText('Close'))
  expect(screen.getByText('Sure?')).toBeInTheDocument()
  fireEvent.click(screen.getByText('Leave'))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(document.body.style.overflow).toBe('')
})
