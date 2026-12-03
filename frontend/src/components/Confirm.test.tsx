import { fireEvent, render, screen, within } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { useConfirm } from './Confirm'

function Page({ onYes }: { onYes: () => void }) {
  const [ask, dialog] = useConfirm()
  return (
    <>
      <button onClick={() => ask({ title: 'Delete this gig?', yes: 'Delete it', danger: true, then: onYes })}>Delete</button>
      {dialog}
    </>
  )
}

it('asks in its own dialog, and goes ahead only on yes', () => {
  const onYes = vi.fn()
  render(<Page onYes={onYes} />)
  fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
  fireEvent.click(within(screen.getByRole('dialog', { name: 'Delete this gig?' })).getByRole('button', { name: 'Cancel' }))
  expect(onYes).not.toHaveBeenCalled()
  expect(screen.queryByRole('dialog')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
  fireEvent.click(screen.getByRole('button', { name: 'Delete it' }))
  expect(onYes).toHaveBeenCalledOnce()
  expect(screen.queryByRole('dialog')).toBeNull()
})
