import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ServiceKeyCard } from './ServiceKeyCard'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })

const card = (data: { source: string | null; configured: boolean }, mutate = vi.fn()) => (
  <QueryClientProvider client={client}>
    <ServiceKeyCard
      title="Example API key"
      id="acoustid"
      service="Example"
      env="EXAMPLE_API_KEY"
      field="API key"
      valid={/^[a-z]{6}$/}
      query={{ isPending: false, isError: false, error: null, data }}
      save={{ mutate, isPending: false, isError: false, error: null, variables: undefined }}
      status={<p>12 of 100 requests.</p>}
    >
      What it&rsquo;s for.
    </ServiceKeyCard>
  </QueryClientProvider>
)

it('says where the key comes from, and only saves one that looks like a key', () => {
  const mutate = vi.fn((_key: string | null, options?: { onSuccess?: () => void }) => options?.onSuccess?.())
  const { rerender } = render(card({ source: null, configured: false }, mutate))
  expect(screen.getByText('No key is set.')).toBeInTheDocument()
  expect(screen.queryByText('12 of 100 requests.')).toBeNull() // (nothing to say about no key)
  expect(screen.queryByRole('button', { name: 'Remove' })).toBeNull()
  const save = screen.getByRole('button', { name: 'Check and save' })
  expect(save).toBeDisabled()
  fireEvent.change(screen.getByLabelText('API key'), { target: { value: ' abcdef ' } })
  expect(save).toBeEnabled()
  fireEvent.click(save)
  expect(mutate).toHaveBeenCalledWith('abcdef', expect.anything())
  expect(screen.getByText('Saved. Example accepted the key.')).toBeInTheDocument()
  expect(screen.getByLabelText('API key')).toHaveValue('')

  // From the environment: said so, and nothing to remove here.
  rerender(card({ source: 'environment', configured: true }, mutate))
  expect(screen.getByText('Using EXAMPLE_API_KEY from the environment. A key saved here takes priority.')).toBeInTheDocument()
  expect(screen.getByText('12 of 100 requests.')).toBeInTheDocument()
  // Set up: the field's folded away until Edit.
  expect(screen.queryByLabelText('Replace key')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Edit' }))
  expect(screen.getByLabelText('Replace key')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Remove' })).toBeNull()

  // Set on this page: it can be removed.
  rerender(card({ source: 'settings', configured: true }, mutate))
  expect(screen.getByText('A key is set on this page.')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
  expect(mutate).toHaveBeenLastCalledWith(null)
})
