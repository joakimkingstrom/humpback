import { fireEvent, screen } from '@testing-library/react'

/** The help text of what's named `name`: the tooltip that shows on hovering it or reaching it. */
export async function helpOf(name: string | RegExp, nth = 0): Promise<string> {
  const el = screen.getAllByText(name)[nth]
  fireEvent.focus(el)
  const text = (await screen.findByRole('tooltip')).textContent ?? ''
  fireEvent.blur(el)
  return text
}
