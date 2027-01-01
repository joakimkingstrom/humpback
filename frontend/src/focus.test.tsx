import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useRef, useState } from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import { Dialog } from './components/Dialog'
import { MenuButton } from './components/Menu'
import { tabStops, useFocusBack } from './focus'

afterEach(cleanup)

const press = (key: string, more = {}) => fireEvent.keyDown(document.activeElement ?? document.body, { key, ...more })

function List({ onInfo }: { onInfo: () => void }) {
  const box = useRef<HTMLDivElement>(null)
  useFocusBack(box)
  return (
    <div ref={box} role="menu">
      <button role="menuitem" autoFocus onClick={onInfo}>
        Info
      </button>
    </div>
  )
}

/** A menu that opens a dialog, as the quick menu does. */
function Page() {
  const [menu, setMenu] = useState(false)
  const [info, setInfo] = useState(false)
  return (
    <>
      <button onClick={() => setMenu(true)}>More</button>
      <button onClick={() => setMenu(false)}>Shut</button>
      {menu && (
        <List
          onInfo={() => {
            setMenu(false)
            setInfo(true)
          }}
        />
      )}
      {info && (
        <Dialog title="Info" onClose={() => setInfo(false)}>
          <select aria-label="Kind" />
          <button disabled>Save</button>
        </Dialog>
      )}
    </>
  )
}

it('goes back to what opened a menu as it closes', () => {
  render(<Page />)
  const more = screen.getByText('More')
  more.focus()
  fireEvent.click(more)
  expect(screen.getByText('Info')).toHaveFocus()
  fireEvent.click(screen.getByText('Shut'))
  expect(more).toHaveFocus()
})

it('goes back to what opened the menu when a dialog opened from it closes', () => {
  render(<Page />)
  const more = screen.getByText('More')
  more.focus()
  fireEvent.click(more)
  fireEvent.click(screen.getByText('Info'))
  const dialog = screen.getByRole('dialog')
  expect(dialog.contains(document.activeElement)).toBe(true)
  press('Escape')
  expect(more).toHaveFocus()
})

it('keeps Tab in a dialog, whatever its last control is', () => {
  render(<Page />)
  fireEvent.click(screen.getByText('More'))
  fireEvent.click(screen.getByText('Info'))
  // (The last that can take the focus is the list: the button is off.)
  screen.getByLabelText('Kind').focus()
  press('Tab')
  expect(screen.getByLabelText('Close')).toHaveFocus()
  press('Tab', { shiftKey: true })
  expect(screen.getByLabelText('Kind')).toHaveFocus()
  // Lost (a click on nothing): Tab brings it back in.
  act(() => (document.activeElement as HTMLElement).blur())
  press('Tab')
  expect(screen.getByLabelText('Close')).toHaveFocus()
})

it('counts a group of radio buttons as one stop, and nothing that’s put away', () => {
  const { container } = render(
    <div>
      <input type="radio" name="a" aria-label="1" />
      <input type="radio" name="a" aria-label="2" defaultChecked />
      <input type="radio" name="a" aria-label="3" />
      <span tabIndex={-1} />
      <div inert>
        <button aria-label="4" />
      </div>
    </div>,
  )
  expect(tabStops(container).map((el) => el.getAttribute('aria-label'))).toEqual(['2'])
})

it('moves through a Tools menu with the arrow keys, and back to its button', () => {
  const scan = vi.fn()
  render(
    <MenuButton
      label="Tools"
      items={[
        { label: 'Scan', onSelect: scan },
        { label: 'Merge', onSelect: () => undefined },
      ]}
    />,
  )
  const button = screen.getByText('Tools')
  button.focus()
  fireEvent.click(button, { detail: 0 })
  expect(screen.getByText('Scan')).toHaveFocus()
  press('ArrowDown')
  expect(screen.getByText('Merge')).toHaveFocus()
  press('ArrowDown')
  expect(screen.getByText('Scan')).toHaveFocus()
  press('Escape')
  expect(screen.queryByRole('menu')).toBeNull()
  expect(button).toHaveFocus()
  fireEvent.click(button, { detail: 0 })
  fireEvent.click(screen.getByText('Scan'))
  expect(scan).toHaveBeenCalled()
  expect(button).toHaveFocus()
})
