import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { NewsAdminCard, NewsList, NewsSources } from './News'

const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
let on: boolean
let sent: unknown[]
const story = (id: number, title: string, artists: { item_key: number; name: string }[] = []) => ({
  id,
  title,
  link: `https://news.example.com/${id}`,
  summary: null,
  site: 'The Guardian (Music)',
  published_at: '2026-12-04T10:00:00Z',
  picture: id === 1,
  artists,
})

beforeEach(() => {
  on = true
  sent = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/news')
        return json({
          enabled: on,
          stories: on ? [story(1, "Radiohead's new album", [{ item_key: 100, name: 'Radiohead' }]), story(2, 'A festival')] : [],
        })
      if (url.pathname === '/api/news/sources')
        return json([
          { id: 1, name: 'The Guardian (Music)', yours: false, left_out: false },
          { id: 7, name: 'A blog', yours: true, left_out: true },
        ])
      if (url.pathname === '/api/auth/me/preferences') {
        sent.push([url.pathname, await input.json()])
        return json({})
      }
      if (url.pathname.startsWith('/api/news/admin')) {
        if (input.method === 'PUT') sent.push([url.pathname, await input.json()])
        return json({
          enabled: on,
          feeds: [
            {
              id: null,
              url: 'https://www.theguardian.com/music/rss',
              title: 'The Guardian (Music)',
              suggested: 'guardian',
              enabled: false,
              fetched_at: null,
              error: null,
              stories: 0,
            },
          ],
        })
      }
      return json({})
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const show = (ui: React.ReactNode) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )

it('lists the stories, the ones about your artists marked, each opening on its site', async () => {
  show(<NewsList libraryId={1} />)
  const link = await screen.findByRole('link', { name: /Radiohead's new album/ })
  expect(link.getAttribute('href')).toBe('https://news.example.com/1')
  expect(link.getAttribute('target')).toBe('_blank')
  expect(screen.getByText('Radiohead')).toBeTruthy()
  expect(link.querySelector('img')?.getAttribute('src')).toBe('/api/news/stories/1/picture')
})

it('has a cross on a story about your artists: no more news about them', async () => {
  show(<NewsList libraryId={1} />)
  fireEvent.click(await screen.findByRole('button', { name: 'No more news about Radiohead' }))
  await waitFor(() => expect(sent.at(-1)).toMatchObject(['/api/auth/me/preferences', { news_no_artists: ['Radiohead'] }]))
  expect(screen.queryByRole('button', { name: /No more news about $/ })).toBeNull()
})

it('says when news is off', async () => {
  on = false
  show(<NewsList libraryId={1} />)
  expect(await screen.findByText(/Music news is turned off/)).toBeTruthy()
})

it('lets an admin switch news and a suggested feed on, the feeds folded at first', async () => {
  show(<NewsAdminCard />)
  expect(await screen.findByRole('switch', { name: 'Music news' })).toBeInTheDocument()
  expect(screen.queryByRole('switch', { name: 'The Guardian (Music): on or off' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Music news', expanded: false }))
  fireEvent.click(await screen.findByRole('switch', { name: 'The Guardian (Music): on or off' }))
  await waitFor(() => expect(sent.at(-1)).toEqual(['/api/news/admin/suggested/guardian', { enabled: true }]))
})

it("lets you leave a news source out (the cog's panel), and back in", async () => {
  show(<NewsSources />)
  const guardian = await screen.findByRole('switch', { name: 'The Guardian (Music)' })
  expect(guardian.getAttribute('aria-checked')).toBe('true')
  expect(screen.getByRole('switch', { name: /A blog/ }).getAttribute('aria-checked')).toBe('false')
  fireEvent.click(guardian)
  await waitFor(() => expect(sent.at(-1)).toMatchObject(['/api/auth/me/preferences', { news_left_out: [7, 1] }]))
  fireEvent.click(screen.getByRole('switch', { name: /A blog/ }))
  await waitFor(() => expect(sent.at(-1)).toMatchObject(['/api/auth/me/preferences', { news_left_out: [] }]))
})
