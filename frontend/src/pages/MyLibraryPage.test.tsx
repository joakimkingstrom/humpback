import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { MyLibraryCard } from '../myLibrary/ProfileCard'
import { ruleOf, type Rule } from '../myLibrary/rule'
import { MyLibraryPage } from './MyLibraryPage'

type Mine = { made: boolean; on: boolean; rule: Rule; radio_degrees: number | null }
let mine: Mine
let asked: { path: string; body: unknown }[]
let analysed: boolean

const NAMES: [number, string, 'rock' | 'jazz'][] = [
  [1, 'Satin Tube', 'rock'],
  [2, 'Steel Blimp', 'rock'],
  [3, 'Blue Kettle', 'jazz'],
]
// (Rock is in, and Blue Kettle is a degree away.)
const place = (rule: Rule, key: number) => {
  const hand = rule.way === 'everything' ? rule.everything : rule.chosen
  if (hand.left_out.includes(key)) return { key, degree: null, why: 'left_out' }
  if (hand.added.includes(key)) return { key, degree: 0, why: 'added' }
  if (rule.way === 'everything') return { key, degree: 0, why: 'everything' }
  if (!rule.chosen.genres.includes('rock')) return { key, degree: null, why: 'far' }
  return key === 3 ? { key, degree: 1, why: 'near' } : { key, degree: 0, why: 'genre' }
}

beforeEach(() => {
  mine = { made: false, on: false, rule: ruleOf(), radio_degrees: null }
  asked = []
  analysed = true
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: query.includes('reduced-motion'),
    addEventListener: () => {},
    removeEventListener: () => {},
  }))
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname.replace('/api/libraries/1', '')
      const json = (data: unknown) => new Response(JSON.stringify(data), { headers: { 'content-type': 'application/json' } })
      const body = input.method === 'GET' || input.method === 'DELETE' ? null : await input.json()
      if (input.method === 'PUT' || input.method === 'DELETE') asked.push({ path, body })
      const answer = () => json({ ...mine, artists: 2, tracks: 20 })
      if (path === '/my-library') {
        if (input.method === 'PUT') mine = { made: true, on: true, rule: ruleOf(body.rule), radio_degrees: body.radio_degrees }
        if (input.method === 'DELETE') mine = { made: false, on: false, rule: ruleOf(), radio_degrees: null }
        return answer()
      }
      if (path === '/my-library/radios') {
        mine = { ...mine, radio_degrees: body.radio_degrees }
        return answer()
      }
      if (path === '/my-library/artists')
        return json(
          NAMES.map(([key, name, genre]) => ({
            key,
            name,
            genres: [genre],
            thumb: null,
            tracks: 10,
            style: genre === 'rock' ? 'Punk' : 'Hard Bop',
            popularity: 50,
            alike: key === 1 ? 2 : 0,
          })),
        )
      if (path === '/my-library/preview') {
        const all = NAMES.map(([key]) => place(ruleOf(body), key))
        const within = (degree: number) => all.filter((p) => p.degree !== null && p.degree <= degree).length
        return json({
          artists: all,
          degrees: [0, 1, 2, 3, 4, 5, 6].map((degree) => ({ degree, artists: within(degree), tracks: within(degree) * 10 })),
        })
      }
      if (path === '/my-library/examples')
        return json([
          {
            item_key: 9,
            title: 'Commuter Song',
            artist_key: 1,
            artist: 'Satin Tube',
            album: null,
            thumb: null,
            style: 'Punk',
            duration_ms: 1000,
            start_ms: 0,
          },
        ])
      if (path === '/soniverse')
        return json({
          state: analysed ? 'ready' : 'waiting',
          missing: 0,
          made_at: null,
          artists: analysed
            ? NAMES.map(([key, name, genre], i) => ({
                key,
                name,
                genre,
                style: null,
                tracks: 10,
                p2: [i / 3, 0],
                p3: [0, 0, 0],
                crowd2: 0,
                crowd3: 0,
                near: [],
              }))
            : [],
        })
      if (path === '/api/auth/me') return json({ id: 1, username: 'alex', is_admin: false, preferences: {} })
      return json([{ id: 1, name: 'Home', kind: 'own', is_owner: true, my_library_made: mine.made, my_library_on: mine.on }])
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const show = (what = <MyLibraryPage />) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>{what}</MemoryRouter>
    </QueryClientProvider>,
  )

it('starts with everything, and leaves out an artist with their switch', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: /Start with everything/ }))
  await waitFor(() => expect(asked[0]).toMatchObject({ path: '/my-library', body: { on: true, rule: { way: 'everything' } } }))
  const one = await screen.findByRole('switch', { name: /Satin Tube/ })
  await waitFor(() => expect(one).toBeChecked())
  fireEvent.click(one)
  await waitFor(() => expect(asked.at(-1)).toMatchObject({ body: { on: null, rule: { everything: { left_out: [1] } } } }))
  await waitFor(() => expect(screen.getByRole('switch', { name: /Satin Tube/ })).not.toBeChecked())
})

it('needs the sonic analysis only to build it from what you like', async () => {
  analysed = false
  show()
  await waitFor(() => expect(screen.getByRole('button', { name: /Build it from what I like/ })).toBeDisabled())
  expect(screen.getByRole('button', { name: /Start from nothing/ })).toBeEnabled()
})

it('builds one from genres, and keeps nothing until it’s finished', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: /Build it from what I like/ }))
  const wizard = await screen.findByRole('dialog', { name: 'Build my library' })
  expect(within(wizard).getByRole('button', { name: 'Next' })).toBeDisabled()
  fireEvent.click(await within(wizard).findByRole('button', { name: /Rock/ }))
  fireEvent.click(within(wizard).getByRole('button', { name: 'Next' }))
  // (With reduced motion the machine has finished at once.)
  fireEvent.click(await within(wizard).findByRole('button', { name: 'Play some of it' }))
  expect(await within(wizard).findByText(/Commuter Song/)).toBeInTheDocument()
  expect(asked).toEqual([])
  fireEvent.click(within(wizard).getByRole('button', { name: 'I’m happy, finish' }))
  await waitFor(() => expect(asked[0]).toMatchObject({ path: '/my-library', body: { on: true, rule: { way: 'chosen', degrees: 0 } } }))
  expect(asked[0].body).toMatchObject({ rule: { chosen: { genres: ['rock'] } } })
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
})

it('has how far it and the radios stray on the profile', async () => {
  mine = { ...mine, made: true, on: true, rule: ruleOf({ way: 'chosen', chosen: { genres: ['rock'] } }) }
  show(<MyLibraryCard />)
  fireEvent.change(await screen.findByRole('slider', { name: 'How far my library strays' }), { target: { value: '2' } })
  await waitFor(() => expect(asked[0]).toMatchObject({ path: '/my-library', body: { rule: { degrees: 2 } } }))
  // Radios go as far as the library, until they're given their own.
  expect(screen.queryByRole('slider', { name: 'How far radios stray' })).toBeNull()
  fireEvent.click(screen.getByRole('switch', { name: 'Radios stray as far as my library' }))
  const radios = await screen.findByRole('slider', { name: 'How far radios stray' })
  expect(asked.at(-1)).toEqual({ path: '/my-library/radios', body: { radio_degrees: 0 } })
  fireEvent.change(radios, { target: { value: '1' } })
  await waitFor(() => expect(asked.at(-1)).toEqual({ path: '/my-library/radios', body: { radio_degrees: 1 } }))
})
