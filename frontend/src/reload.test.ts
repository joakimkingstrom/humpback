import { QueryClient } from '@tanstack/react-query'
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const handOver = vi.hoisted(() => vi.fn())
vi.mock('./player/engine', () => ({ handOver }))
const health = vi.hoisted(() => ({ version: '0.2.1500' }))
vi.mock('./api/client', async (actual) => ({
  ...(await actual<typeof import('./api/client')>()),
  api: { GET: vi.fn(async () => ({ data: health, response: new Response() })) },
}))
vi.mock('./version', async (actual) => ({ ...(await actual<typeof import('./version')>()), BUILD_VERSION: '0.2.1500' }))

import { page, reloadPlay, usePageKey } from './reload'

describe('Reload', () => {
  let reload: ReturnType<typeof vi.spyOn>
  beforeEach(() => {
    health.version = '0.2.1500'
    reload = vi.spyOn(page, 'reload').mockImplementation(() => undefined)
  })
  afterEach(() => vi.restoreAllMocks())

  it('fetches everything again and draws the page afresh, leaving the music be', async () => {
    const qc = new QueryClient()
    const invalidate = vi.spyOn(qc, 'invalidateQueries')
    const shown = renderHook(() => usePageKey())
    const before = shown.result.current
    await act(() => reloadPlay(qc))
    expect(invalidate).toHaveBeenCalled()
    expect(shown.result.current).toBe(before + 1)
    expect(handOver).not.toHaveBeenCalled()
    expect(reload).not.toHaveBeenCalled()
  })

  it('loads the whole page once Plekstender’s been updated, carrying the music on', async () => {
    health.version = '0.2.1510'
    await reloadPlay(new QueryClient())
    expect(handOver).toHaveBeenCalled()
    expect(reload).toHaveBeenCalled()
  })

  it('loads the whole page when asked to (⇧⌘R)', async () => {
    await reloadPlay(new QueryClient(), { fully: true })
    expect(handOver).toHaveBeenCalled()
    expect(reload).toHaveBeenCalled()
  })
})
