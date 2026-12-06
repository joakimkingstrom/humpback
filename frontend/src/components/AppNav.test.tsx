import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { connectAppNavigation, type AppHistory } from '../appNavigation'
import { AppNavButtons } from './AppNav'

const reloadPlay = vi.hoisted(() => vi.fn(async () => undefined))
vi.mock('../reload', async (actual) => ({ ...(await actual<typeof import('../reload')>()), reloadPlay }))

function show() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <AppNavButtons />
    </QueryClientProvider>,
  )
}

describe('the header’s back, forward and reload', () => {
  let stop = () => undefined as void
  afterEach(() => {
    cleanup()
    stop()
    delete (window as { plekstender?: unknown }).plekstender
  })

  it('aren’t there in a browser (it has its own)', () => {
    const { container } = show()
    expect(container).toBeEmptyDOMElement()
  })

  it('follow where the app’s window can go, and reload keeping the music', () => {
    let tell: (h: AppHistory) => void = () => undefined
    const native = {
      version: 2,
      platform: 'darwin',
      onHistory: (l: (h: AppHistory) => void) => {
        tell = l
        return () => undefined
      },
    }
    ;(window as { plekstender?: unknown }).plekstender = { native }
    stop = connectAppNavigation(native)
    show()
    act(() => tell({ back: true, forward: false }))
    expect(screen.getByRole('button', { name: 'Back' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Forward' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Back' })).toHaveAttribute('aria-keyshortcuts', '⌘[')
    act(() => screen.getByRole('button', { name: 'Reload' }).click())
    expect(reloadPlay).toHaveBeenCalledOnce()
  })
})
