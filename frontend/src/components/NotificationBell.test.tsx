import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { NotificationBell } from './NotificationBell'

const now = new Date().toISOString()
let posted: string[] = []

beforeEach(() => {
  posted = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      const json = (body: unknown, status = 200) =>
        new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
      if (url.pathname === '/api/libraries') return json([])
      if (input.method === 'POST') {
        posted.push(`${url.pathname} ${await input.text()}`)
        if (url.pathname.startsWith('/api/shared-libraries/')) return json({ libraries: [], most: 10 })
        return json(null, 204)
      }
      return json({
        items: [
          {
            id: 1,
            ids: [1],
            parts: [],
            level: 'error',
            title: 'Koito isn’t working',
            detail: 'Koito rejected the token.',
            link: '/settings/scrobbling',
            instance: false,
            first_at: now,
            updated_at: now,
            resolved_at: null,
            read: false,
          },
          {
            id: 2,
            ids: [2],
            parts: [],
            level: 'warning',
            title: 'JamBase needs a look',
            detail: '765 of 900 requests this month',
            link: '/settings/services/gigs',
            instance: true,
            first_at: now,
            updated_at: now,
            resolved_at: null,
            read: true,
          },
          {
            id: 4,
            ids: [4],
            parts: [],
            level: 'info',
            title: '2 new gigs',
            detail: 'Portishead, Radiohead',
            link: '/gigs?show=new',
            instance: false,
            first_at: now,
            updated_at: now,
            resolved_at: null,
            read: true,
          },
          {
            id: 9,
            ids: [9, 8, 7, 6, 3, 10],
            parts: ['Six', 'Five', 'Four', 'Three', 'Two', 'One'].map((n) => ({ title: '1 album', detail: `Artist · ${n}` })),
            level: 'info',
            title: 'New in your library',
            detail: null,
            link: '/settings/about/jobs',
            instance: false,
            first_at: now,
            updated_at: now,
            resolved_at: null,
            read: true,
          },
          {
            id: 5,
            ids: [5],
            parts: [],
            level: 'info',
            title: 'Away shares a library with you',
            detail: 'Add it to have its music alongside yours.',
            link: '/settings/you/profile',
            instance: false,
            first_at: now,
            updated_at: now,
            resolved_at: null,
            read: true,
            offer: 7,
          },
        ],
        unread: 1,
      })
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('The bell', () => {
  it('counts new problems, lists them with a way to fix, and reads them when opened', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <NotificationBell isAdmin />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    const bell = await screen.findByRole('button', { name: 'Notifications: 1 new' })
    fireEvent.click(bell)
    expect(screen.getByText('Koito rejected the token.')).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: 'Fix' }).map((a) => a.getAttribute('href'))).toEqual([
      '/settings/scrobbling',
      '/settings/services/gigs',
    ])
    // News (new gigs): shown, with a way there.
    expect(screen.getAllByRole('link', { name: 'Show' })[0]).toHaveAttribute('href', '/gigs?show=new')
    await vi.waitFor(() => expect(posted).toContain('/api/notifications/read {"ids":[1]}'))

    fireEvent.click(screen.getByRole('button', { name: 'Hide for all admins' }))
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss: Koito isn’t working' }))
    await vi.waitFor(() => expect(posted).toEqual(expect.arrayContaining(['/api/notifications/2/hide ', '/api/notifications/1/dismiss '])))
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByText('Koito rejected the token.')).not.toBeInTheDocument()
  })

  it('offers a library shared with you: Add takes it, Ignore puts the notification away', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <NotificationBell isAdmin={false} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Notifications: 1 new' }))
    expect(screen.getByText('Away shares a library with you')).toBeInTheDocument()
    // (Ignore in place of the cross.)
    expect(screen.queryByRole('button', { name: 'Dismiss: Away shares a library with you' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Add' }))
    await vi.waitFor(() => expect(posted).toContain('/api/shared-libraries/7/accept '))
    fireEvent.click(screen.getByRole('button', { name: 'Ignore' }))
    await vi.waitFor(() => expect(posted).toContain('/api/notifications/5/dismiss '))
  })

  it('lists what several shown as one say, and dismisses them all', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <NotificationBell isAdmin={false} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Notifications: 1 new' }))
    expect(screen.getByText('Artist · Three')).toBeInTheDocument()
    expect(screen.queryByText('Artist · Two')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'And 2 more' }))
    expect(screen.getByText('Artist · One')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss: New in your library' }))
    await vi.waitFor(() =>
      expect(posted).toEqual(expect.arrayContaining([9, 8, 7, 6, 3, 10].map((id) => `/api/notifications/${id}/dismiss `))),
    )
  })
})
