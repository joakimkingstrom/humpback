import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { ArtistHeaderChooser } from './ArtistLogosPage'

const json = (body: unknown, status = 200) =>
  new Response(body === null ? null : JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

/** What the artist's round picture was made from, as the server says (null: not known). */
let roundSource: Record<string, unknown> | null = null

function serve(owner = true, search = true, pick = 'popular', plugins: unknown[] = []) {
  const calls: { call: string; body: unknown; query?: string }[] = []
  let chosen: string | null = null
  let header: string | null = null
  let view: { spot: number | null; zoom: number; across: number } = { spot: null, zoom: 1, across: 0.5 }
  // (The logos chosen, kept as versions.)
  const versions: { id: number; source: string; ref: string | null; by: string; at: string; view: null; kept: boolean }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : new Request(new URL(String(input), 'http://localhost'), init)
      const url = new URL(request.url)
      const call = `${request.method} ${url.pathname}`
      const text = request.method === 'GET' ? '' : await request.text()
      calls.push({ call, body: text.startsWith('{') ? JSON.parse(text) : text, query: url.search })
      if (url.pathname === '/api/libraries')
        return json([
          {
            id: 1,
            machine_identifier: 'm',
            name: 'Home',
            is_owner: owner,
            approved: true,
            connection_kind: 'local',
            kind: 'own',
            music_section_keys: ['3'],
          },
        ])
      if (call === 'GET /api/artwork/fonts')
        return json([
          {
            name: 'Sans serif',
            fonts: ['Anton', 'Raleway'],
            styles: {
              Anton: { bold: false, italic: false, bold_italic: false },
              Raleway: { bold: true, italic: true, bold_italic: true },
            },
          },
        ])
      if (call === 'GET /api/about/plugins') return json(plugins)
      const round = '/api/libraries/1/artwork/artists/99'
      if (call === `GET ${round}`)
        return json({
          item_key: 99,
          title: 'Portishead',
          thumb: '/own/a',
          status: 'done',
          source: 'fanart',
          applied_at: null,
          locked: true,
        })
      if (call === `GET ${round}/candidates`)
        return json({ candidates: [{ token: 'tok-r', thumb: '/thumb/r?t=1', label: 'HD logo', id: '12', likes: 3 }], note: null })
      if (call === `GET ${round}/versions`)
        return json({
          versions: [{ id: 5, source: 'upload', by: 'joakim', at: '2026-12-13T10:00:00Z', transform: null, kept: true }],
          current: null,
        })
      if (call === `GET ${round}/source`)
        return roundSource ? json(roundSource) : json({ detail: 'Only the finished artist logo is kept.' }, 422)
      if (call === `GET ${round}/original`) return new Response(new Blob(['png']), { status: 200 })
      if (call === `POST ${round}/preview`) return new Response(new Blob(['jpg']), { status: 200 })
      if (call === `POST ${round}/apply` || call.startsWith(`POST ${round}/versions/`) || call === `DELETE ${round}/chosen`) return json({})
      if (call === 'POST /api/libraries/1/library/artists/99/fanart/logo/source')
        return json({
          source: { kind: 'candidate', token: 'tok-h' },
          adjust: { contrast: 1, invert: true, greyscale: false, white: false, tint: null },
        })
      if (call === 'GET /api/libraries/1/artwork/artists/99/plugins/example-headers')
        return json({
          candidates: [{ token: 'tok-p', thumb: '/thumb/p', label: null, likes: null, width: 1280, height: 720, up_to: null }],
          note: null,
        })
      if (url.pathname === '/api/libraries/1/library/artists')
        return json({ items: url.searchParams.get('q') === 'port' ? [{ item_key: 99, title: 'Portishead' }] : [], total: 1 })
      if (call === 'GET /api/libraries/1/library/artists/99/fanart/logo/choices')
        return json({
          choices: [
            { id: '11', likes: 9 },
            { id: '12', likes: 1 },
          ],
          chosen,
          note: null,
          pick,
          shown: '11',
          search,
        })
      if (call === 'GET /api/libraries/1/library/artists/99/fanart/logo/search')
        return json({
          candidates: [
            { token: 'tok-l', thumb: '/thumb/l', label: 'logos.example.org', likes: null, width: null, height: null, up_to: null },
          ],
          note: null,
        })
      if (call === 'PUT /api/libraries/1/library/artists/99/fanart/logo/adjust') return json(null, 204)
      if (call === 'POST /api/libraries/1/library/artists/99/fanart/pick-again') return json(null, 204)
      if (call === 'POST /api/libraries/1/library/artists/99/fanart/text-logo') return new Response(new Blob(['png']), { status: 200 })
      if (call === 'PUT /api/libraries/1/library/artists/99/fanart/logo') {
        chosen = JSON.parse(text).id ?? 'text'
        versions.unshift({
          id: versions.length + 1,
          source: 'fanart',
          ref: chosen,
          by: 'joakim',
          at: '2026-12-13T10:00:00Z',
          view: null,
          kept: true,
        })
        return json(null, 204)
      }
      if (call === 'GET /api/libraries/1/library/artists/99/fanart/logo/versions')
        return json({ versions, current: chosen ? (versions.find((v) => v.ref === chosen)?.id ?? null) : null })
      const use = /^POST \/api\/libraries\/1\/library\/artists\/99\/fanart\/logo\/versions\/(\d+)\/use$/.exec(call)
      if (use) {
        chosen = versions.find((v) => v.id === Number(use[1]))?.ref ?? null
        return json(null, 204)
      }
      if (call === 'POST /api/libraries/1/library/artists/99/fanart/logo')
        return json({ detail: 'That picture’s background isn’t see-through, so it can’t be a logo.' }, 422)
      if (call === 'DELETE /api/libraries/1/library/artists/99/fanart/logo') {
        chosen = null
        return json(null, 204)
      }
      if (call === 'GET /api/libraries/1/library/artists/99/fanart/background/choices')
        return json({ choices: [], chosen: header, note: null, ...view, search })
      if (call === 'PUT /api/libraries/1/library/artists/99/fanart/background/spot') {
        view = JSON.parse(text)
        return json(null, 204)
      }
      if (call === 'GET /api/libraries/1/library/artists/99/fanart/background/search')
        return json({
          candidates: [
            { token: 'tok-1', thumb: '/thumb/1', label: 'pics.example.org', likes: null, width: 1920, height: 1080, up_to: null },
          ],
          note: null,
        })
      if (call === 'PUT /api/libraries/1/library/artists/99/fanart/background') {
        header = 'search'
        return json(null, 204)
      }
      return json([])
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <ArtistHeaderChooser libraryId={1} artist={99} title="Portishead" />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return calls
}

// (jsdom has no pointer events of its own: a mouse event knows where it is just the same.)
window.PointerEvent ??= MouseEvent as unknown as typeof PointerEvent

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const lock = (what = 'logo') => screen.getByRole('switch', { name: `Lock the ${what}` })
const saved = () => waitFor(() => expect(screen.queryByText('Not saved yet.')).toBeNull())

/** The editor opens on the header picture: over to the logo. */
async function onLogo() {
  fireEvent.click(await screen.findByRole('button', { name: 'Header logo' }))
}

const changes = (calls: { call: string; body: unknown }[]) =>
  calls.filter((c) => !c.call.startsWith('GET')).map(({ call, body }) => ({ call, body }))

it('picks a logo, and nothing changes until it’s saved', async () => {
  const calls = serve()
  // It opens on the header picture, left of the logo: nothing on fanart.tv for it here, so
  // an upload is offered, and there's nothing to lock. The logo: unlocked, picked by itself.
  expect(await screen.findByText('fanart.tv has no header picture for this artist. You can upload one.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Header picture' })).toHaveAttribute('aria-pressed', 'true')
  expect(
    within(screen.getByRole('group', { name: 'Which picture' }))
      .getAllByRole('button')
      .map((b) => b.textContent),
  ).toEqual(['Header picture', 'Header logo', 'Artist logo'])
  fireEvent.click(screen.getByRole('tab', { name: 'Upload' }))
  expect(screen.getByLabelText('Upload a picture')).toBeInTheDocument()
  expect(lock('picture')).toBeDisabled()
  fireEvent.click(screen.getByRole('button', { name: 'Header logo' }))
  expect(await screen.findByRole('switch', { name: 'Lock the logo' })).toHaveAttribute('aria-checked', 'false')
  // The header in small, at its own shape: the picture and the logo over it.
  const logoNow = () => screen.getByRole('img', { name: 'Portishead’s logo' }).getAttribute('src')!
  expect(logoNow()).toMatch(/^\/api\/libraries\/1\/library\/artists\/99\/fanart\/logo\?v=/)
  const preview = screen.getByTestId('header-preview')
  const shape = () => preview.style.aspectRatio
  const standard = shape()
  expect(standard).toMatch(/^\d+ \/ \d/)
  // (Its size starts at the one set, and can be changed to look: taller once the picture's own shape is known.)
  expect(screen.getByRole('button', { name: 'Standard' })).toHaveAttribute('aria-pressed', 'true')
  const picture = screen.getByRole('img', { name: 'Portishead’s header picture' })
  Object.defineProperty(picture, 'naturalWidth', { value: 1000 })
  Object.defineProperty(picture, 'naturalHeight', { value: 500 })
  fireEvent.load(picture)
  fireEvent.click(screen.getByRole('button', { name: 'Whole' }))
  expect(shape()).not.toBe(standard)
  fireEvent.click(screen.getByRole('button', { name: 'Standard' }))
  expect(shape()).toBe(standard)
  expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()

  // Locked: the one it has now (fanart.tv's 11) stays, once saved. Switched off again: as it was.
  fireEvent.click(lock())
  expect(lock()).toHaveAttribute('aria-checked', 'true')
  expect(logoNow()).toBe('/api/libraries/1/library/artists/99/fanart/logo/choices/11')
  fireEvent.click(lock())
  expect(lock()).toHaveAttribute('aria-checked', 'false')
  expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()

  // Picked: shown in the preview, and not kept.
  fireEvent.click(screen.getByRole('button', { name: 'Logo 12, 1 like' }))
  expect(lock()).toHaveAttribute('aria-checked', 'true')
  expect(screen.getByRole('button', { name: 'Logo 12, 1 like' })).toHaveAttribute('aria-pressed', 'true')
  expect(logoNow()).toBe('/api/libraries/1/library/artists/99/fanart/logo/choices/12')
  expect(screen.getByText('Not saved yet.')).toBeInTheDocument()
  expect(changes(calls)).toEqual([])
  // Given up: as it was.
  fireEvent.click(screen.getByRole('button', { name: 'Undo changes' }))
  expect(screen.getByRole('button', { name: 'Logo 12, 1 like' })).toHaveAttribute('aria-pressed', 'false')
  expect(changes(calls)).toEqual([])

  // Picked again and saved.
  fireEvent.click(screen.getByRole('button', { name: 'Logo 12, 1 like' }))
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await saved()
  expect(lock()).toHaveAttribute('aria-checked', 'true')
  expect(changes(calls)).toEqual([{ call: 'PUT /api/libraries/1/library/artists/99/fanart/logo', body: { id: '12' } }])

  // An upload that won't do: said when it's saved.
  fireEvent.click(screen.getByRole('tab', { name: 'Upload' }))
  fireEvent.change(screen.getByLabelText('Upload a logo'), { target: { files: [new File(['x'], 'logo.png', { type: 'image/png' })] } })
  expect(lock()).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect(await screen.findByText(/isn’t see-through/)).toBeInTheDocument()

  // Unlocked: picked by itself again, once saved.
  fireEvent.click(screen.getByRole('button', { name: 'Undo changes' }))
  fireEvent.click(lock())
  expect(lock()).toHaveAttribute('aria-checked', 'false')
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await saved()
  expect(lock()).toHaveAttribute('aria-checked', 'false')
  expect(changes(calls).at(-1)?.call).toBe('DELETE /api/libraries/1/library/artists/99/fanart/logo')

  // Nothing chosen is lost: the one chosen before, used again (locked once saved).
  fireEvent.click(screen.getByRole('tab', { name: 'Previous' }))
  const before = await screen.findByRole('button', { name: /^Chosen .*, by joakim$/ })
  fireEvent.click(before)
  expect(before).toHaveAttribute('aria-pressed', 'true')
  expect(logoNow()).toBe('/api/libraries/1/library/artists/99/fanart/logo/versions/1')
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await saved()
  expect(changes(calls).at(-1)?.call).toBe('POST /api/libraries/1/library/artists/99/fanart/logo/versions/1/use')
})

it('searches the web for a header picture, zooms in and chooses the part that shows, then saves', async () => {
  const calls = serve()
  fireEvent.click(await screen.findByRole('button', { name: 'Header picture' }))
  fireEvent.click(screen.getByRole('tab', { name: 'Search' }))
  // Searching is asked for, not done by itself: with the words typed, or for the artist.
  const box = await screen.findByLabelText('Search the web for pictures')
  expect(calls.some((c) => c.call.endsWith('/background/search'))).toBe(false)
  // (What it searches for unless changed is in the field already.)
  expect(box).toHaveValue('Portishead band')
  fireEvent.change(box, { target: { value: 'portishead live' } })
  fireEvent.click(screen.getByRole('button', { name: 'Search' }))
  const found = await screen.findByRole('button', { name: 'Found picture 1, from pics.example.org, 1,920 × 1,080' })
  expect(calls.find((c) => c.call.endsWith('/background/search'))?.query).toBe('?q=portishead%20live')
  fireEvent.click(found)
  expect(found).toHaveAttribute('aria-pressed', 'true')
  // The picture picked, whole, in the preview: nothing kept yet.
  const picture = screen.getByRole('img', { name: 'Portishead’s header picture' })
  expect(picture.getAttribute('src')).toBe('/api/libraries/1/library/artists/99/fanart/background/draft?token=tok-1')
  expect(changes(calls)).toEqual([])

  // Big enough to zoom into, and taller than the header: a slider to zoom, and it can be dragged.
  expect(screen.queryByLabelText(/Zoom/)).toBeNull()
  Object.defineProperty(picture, 'naturalWidth', { value: 3000 })
  Object.defineProperty(picture, 'naturalHeight', { value: 3000 })
  fireEvent.load(picture)
  const zoom = await screen.findByLabelText('Zoom')
  expect(screen.queryByLabelText(/Left to right/)).toBeNull()
  expect(screen.queryByLabelText(/Which part/)).toBeNull()
  fireEvent.change(zoom, { target: { value: '2' } })
  expect(zoom).toHaveAttribute('aria-valuetext', '2.00×')
  expect(picture.style.width).toBe('200%')
  expect(picture.style.left).toBe('-50%')
  // Dragged to the left and far up: further across the picture, and its bottom.
  const preview = screen.getByTestId('header-preview')
  Object.defineProperty(preview, 'clientWidth', { value: 600 })
  fireEvent.pointerDown(preview, { clientX: 300, clientY: 50, pointerId: 1 })
  fireEvent.pointerMove(preview, { clientX: 0, clientY: -2000, pointerId: 1 })
  fireEvent.pointerUp(preview, { pointerId: 1 })
  expect(picture.style.left).toBe('-100%')
  expect(changes(calls)).toEqual([])

  // Saved: the picture, then what shows of it.
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await saved()
  await waitFor(() => expect(lock('picture')).toHaveAttribute('aria-checked', 'true'))
  expect(changes(calls)).toEqual([
    { call: 'PUT /api/libraries/1/library/artists/99/fanart/background', body: { token: 'tok-1' } },
    { call: 'PUT /api/libraries/1/library/artists/99/fanart/background/spot', body: { spot: 1, zoom: 2, across: 0.75 } },
  ])
  // What it has now is the whole picture kept; and back to how it is by itself.
  await waitFor(() =>
    expect(screen.getByRole('img', { name: 'Portishead’s header picture' }).getAttribute('src')).toMatch(/\/fanart\/background\/whole\?v=/),
  )
  const kept = screen.getByRole('img', { name: 'Portishead’s header picture' })
  Object.defineProperty(kept, 'naturalWidth', { value: 3000 })
  Object.defineProperty(kept, 'naturalHeight', { value: 3000 })
  fireEvent.load(kept)
  expect(screen.getByLabelText('Zoom')).toHaveAttribute('aria-valuetext', '2.00×')
  fireEvent.click(await screen.findByRole('button', { name: 'Reset' }))
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await waitFor(() => expect(changes(calls).at(-1)?.body).toEqual({ spot: null, zoom: 1, across: 0.5 }))
})

it('picks another at random, under random popular', async () => {
  const calls = serve(true, true, 'random')
  await onLogo()
  fireEvent.click(await screen.findByRole('button', { name: 'Choose another' }))
  await waitFor(() => expect(changes(calls)).toEqual([{ call: 'POST /api/libraries/1/library/artists/99/fanart/pick-again', body: '' }]))
})

it('says when the web can’t be searched', async () => {
  serve(true, false)
  fireEvent.click(await screen.findByRole('button', { name: 'Header picture' }))
  fireEvent.click(screen.getByRole('tab', { name: 'Search' }))
  expect(await screen.findByText(/needs the image search \(SearXNG\)/)).toBeInTheDocument()
  expect(screen.queryByLabelText('Search the web for pictures')).toBeNull()
})

it('shows one source at a time: fanart.tv’s, the web’s, an upload, or the ones chosen before', async () => {
  serve()
  await onLogo()
  const tabs = () => screen.getAllByRole('tab').map((t) => t.textContent)
  // fanart.tv's first, and only theirs.
  expect(await screen.findByRole('tab', { name: 'fanart.tv' })).toHaveAttribute('aria-selected', 'true')
  expect(tabs()).toEqual(['fanart.tv', 'Search', 'Custom', 'Upload', 'Previous'])
  expect(await screen.findByRole('button', { name: 'Logo 12, 1 like' })).toBeInTheDocument()
  expect(screen.queryByRole('searchbox')).toBeNull()
  expect(screen.queryByLabelText('Upload a logo')).toBeNull()
  // The logo's adjustments only with fanart.tv's, the web's, and uploads.
  expect(screen.getByRole('checkbox', { name: 'Invert' })).toBeInTheDocument()
  fireEvent.click(screen.getByRole('tab', { name: 'Search' }))
  expect(screen.getByRole('searchbox', { name: 'Search the web for logos' })).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: 'Invert' })).toBeInTheDocument()
  for (const tab of ['Custom', 'Previous']) {
    fireEvent.click(screen.getByRole('tab', { name: tab }))
    expect(screen.queryByRole('checkbox', { name: 'Invert' })).toBeNull()
  }
  fireEvent.click(screen.getByRole('tab', { name: 'fanart.tv' }))
  expect(screen.getByRole('checkbox', { name: 'Invert' })).toBeInTheDocument()
  fireEvent.click(screen.getByRole('tab', { name: 'Search' }))
  expect(screen.queryByRole('button', { name: 'Logo 12, 1 like' })).toBeNull()
  // The header picture: nothing to create, and its own tab kept apart from the logo's.
  fireEvent.click(screen.getByRole('button', { name: 'Header picture' }))
  expect(tabs()).toEqual(['fanart.tv', 'Search', 'Upload', 'Previous'])
  expect(screen.getByRole('tab', { name: 'fanart.tv' })).toHaveAttribute('aria-selected', 'true')
  fireEvent.click(screen.getByRole('button', { name: 'Header logo' }))
  expect(screen.getByRole('tab', { name: 'Search' })).toHaveAttribute('aria-selected', 'true')
})

it('has a tab for each header picture plugin that’s on, after the search, and chooses from it', async () => {
  const calls = serve(true, true, 'popular', [
    { id: 'example-headers', source: 'plugin:example-headers', name: 'Example Headers', kind: 'picture', pictures: 'header', attribution: 'Pictures from Example', homepage: null },
    { id: 'example-covers', source: 'plugin:example-covers', name: 'Example Covers', kind: 'picture', pictures: 'cover', attribution: 'Covers from Example', homepage: null },
  ]) // prettier-ignore
  const tabs = () => screen.getAllByRole('tab').map((t) => t.textContent)
  fireEvent.click(await screen.findByRole('button', { name: 'Header picture' }))
  await waitFor(() => expect(tabs()).toEqual(['fanart.tv', 'Search', 'Example Headers', 'Upload', 'Previous']))
  // (Not the logo's: no logo plugin is on.)
  fireEvent.click(screen.getByRole('button', { name: 'Header logo' }))
  expect(tabs()).toEqual(['fanart.tv', 'Search', 'Custom', 'Upload', 'Previous'])
  fireEvent.click(screen.getByRole('button', { name: 'Header picture' }))
  fireEvent.click(screen.getByRole('tab', { name: 'Example Headers' }))
  const found = await screen.findByRole('button', { name: 'Found picture 1, 1,280 × 720' })
  fireEvent.click(found)
  expect(screen.getByRole('img', { name: 'Portishead’s header picture' }).getAttribute('src')).toBe(
    '/api/libraries/1/library/artists/99/fanart/background/draft?token=tok-p',
  )
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await saved()
  expect(changes(calls)).toEqual([{ call: 'PUT /api/libraries/1/library/artists/99/fanart/background', body: { token: 'tok-p' } }])
})

it('writes a text logo', async () => {
  const calls = serve()
  await onLogo()
  await screen.findByRole('switch', { name: 'Lock the logo' })
  // (Custom is a tab of its own, and shows the artist's name at once.)
  expect(screen.queryByLabelText('Text')).toBeNull()
  fireEvent.click(screen.getByRole('tab', { name: 'Custom' }))
  // Each font is shown with the artist's name in it.
  const raleway = (await screen.findByRole('button', { name: 'Raleway' })).querySelector('img')!
  expect(raleway.getAttribute('src')).toBe('/api/artwork/fonts/preview.png?family=Raleway&text=Portishead')
  // The artist's name, previewed in a font this server offers, then saved.
  fireEvent.change(screen.getByLabelText('Text'), { target: { value: 'PORTISHEAD' } })
  await waitFor(() => expect(calls.find((c) => c.call.endsWith('/fanart/text-logo'))?.body).toMatchObject({ text: 'PORTISHEAD', rows: 1 }))
  // A shadow under it from the start; an outline, in a colour of its own.
  const last = () => calls.findLast((c) => c.call.endsWith('/fanart/text-logo'))?.body
  expect(last()).toMatchObject({ shadow: true, align: 'center', bold: false })
  fireEvent.click(screen.getByRole('switch', { name: 'Outline' }))
  await waitFor(() => expect(last()).toMatchObject({ outline: true, outline_color: '#000000' }))
  expect(screen.getByRole('button', { name: 'Outline colour: #000000' })).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Right' }))
  await waitFor(() => expect(last()).toMatchObject({ align: 'right' }))
  // Anton has no bold of its own: no bold, and the tooltip says why. Raleway has.
  const bold = screen.getByRole('button', { name: 'Anton has no bold style.' })
  expect(bold).toBeDisabled()
  fireEvent.mouseEnter(bold.parentElement!)
  expect(await screen.findByRole('tooltip')).toHaveTextContent('Anton has no bold style.')
  fireEvent.click(screen.getByRole('button', { name: 'Raleway' }))
  fireEvent.click(screen.getByRole('button', { name: 'Bold' }))
  await waitFor(() => expect(last()).toMatchObject({ font: 'Raleway', bold: true }))
  expect(changes(calls).filter((c) => !c.call.endsWith('/text-logo'))).toEqual([])
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await waitFor(() =>
    expect(changes(calls).filter((c) => !c.call.endsWith('/text-logo'))).toEqual([
      {
        call: 'PUT /api/libraries/1/library/artists/99/fanart/logo',
        body: { text: expect.objectContaining({ text: 'PORTISHEAD', shadow: true }) },
      },
    ]),
  )
})

it('searches the web for a logo, adjusts it, and saves both', async () => {
  const calls = serve()
  await onLogo()
  fireEvent.click(await screen.findByRole('tab', { name: 'Search' }))
  const search = await screen.findByRole('searchbox', { name: 'Search the web for logos' })
  expect(search).toHaveValue('Portishead logo')
  fireEvent.click(screen.getByRole('button', { name: 'Search' }))
  // (Only see-through ones come back: the server checks each.)
  fireEvent.click(await screen.findByRole('button', { name: 'Found logo 1, from logos.example.org' }))
  const logoNow = () => screen.getByRole('img', { name: 'Portishead’s logo' }).getAttribute('src')!
  expect(logoNow()).toBe('/api/libraries/1/library/artists/99/fanart/logo/draft?token=tok-l')
  // Adjusted like the artist logo tool does it (only what a see-through logo needs).
  expect(screen.queryByText('Background')).toBeNull()
  fireEvent.click(screen.getByRole('checkbox', { name: 'Invert' }))
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await saved()
  expect(changes(calls)).toEqual([
    { call: 'PUT /api/libraries/1/library/artists/99/fanart/logo', body: { token: 'tok-l' } },
    {
      call: 'PUT /api/libraries/1/library/artists/99/fanart/logo/adjust',
      body: { contrast: 1, invert: true, greyscale: false, white: false, tint: null },
    },
  ])
})

it('locks the logo it has by itself when only adjusting it', async () => {
  const calls = serve()
  await onLogo()
  expect(await screen.findByRole('switch', { name: 'Lock the logo' })).toHaveAttribute('aria-checked', 'false')
  fireEvent.click(screen.getByRole('checkbox', { name: 'All white' }))
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await saved()
  expect(changes(calls).map((c) => c.call)).toEqual([
    'PUT /api/libraries/1/library/artists/99/fanart/logo',
    'PUT /api/libraries/1/library/artists/99/fanart/logo/adjust',
  ])
  expect(changes(calls)[0].body).toEqual({ id: '11' })
})

it('has which picture on the left of the row above the header, and its size on the right', async () => {
  serve()
  const which = await screen.findByRole('group', { name: 'Which picture' })
  const size = screen.getByRole('group', { name: 'Header size' })
  const row = which.parentElement!.parentElement!
  expect(row).toBe(size.parentElement!.parentElement)
  expect(which.parentElement).toBe(row.firstElementChild)
  expect(size.parentElement).toBe(row.lastElementChild)
  // (Above the header itself.)
  expect(row.compareDocumentPosition(screen.getByTestId('header-preview')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
})

it('puts fanart.tv’s logos and the web’s under the tabs, beside the adjustments, and on below them', async () => {
  serve()
  await onLogo()
  const adjust = (await screen.findByRole('checkbox', { name: 'All white' })).closest('.rounded-xl')!
  const tabs = screen.getByRole('tab', { name: 'fanart.tv' })
  const first = await screen.findByRole('button', { name: 'Logo 11, 9 likes' })
  // One grid: the tabs, the adjustments, and each logo, so the first two sit beside the
  // adjustments and the rest go on three to a row.
  const grid = adjust.parentElement!
  expect(grid.className).toContain('sm:grid-cols-3')
  expect(adjust.className).toContain('sm:row-span-3')
  expect(tabs.closest('.grid')).toBe(grid)
  expect(first.closest('.grid')).toBe(grid)

  // The web's the same, under the search box (no heading: the adjustments are a row shorter).
  fireEvent.click(screen.getByRole('tab', { name: 'Search' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Search' }))
  const found = await screen.findByRole('button', { name: 'Found logo 1, from logos.example.org' })
  expect(found.closest('.grid')).toBe(grid)
  expect(screen.getByRole('searchbox', { name: 'Search the web for logos' }).closest('.grid')).toBe(grid)
  expect(adjust.className).toContain('sm:row-span-2')
  fireEvent.click(screen.getByRole('tab', { name: 'fanart.tv' }))

  // A header picture has no adjustments: its pictures go under everything, as before.
  fireEvent.click(screen.getByRole('button', { name: 'Header picture' }))
  await screen.findByText('fanart.tv has no header picture for this artist. You can upload one.')
  expect(screen.queryByRole('checkbox', { name: 'All white' })).toBeNull()
  expect(screen.getByText('fanart.tv has no header picture for this artist. You can upload one.').closest('.sm\\:grid-cols-3')).toBeNull()
})

const onRound = async () => {
  fireEvent.click(await screen.findByRole('button', { name: 'Artist logo' }))
  await screen.findByText('Choose an image below')
}
const APPLY = 'POST /api/libraries/1/artwork/artists/99/apply'
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))

it('has the round artist logo on a tab of its own, saved with the rest', async () => {
  const calls = serve()
  await onLogo()
  fireEvent.click(await screen.findByRole('button', { name: /^Logo 12/ }))
  await onRound()
  expect(screen.getByRole('switch', { name: 'Lock the artist logo' })).toHaveAttribute('aria-checked', 'true')
  const images = await screen.findByRole('list', { name: 'Images found' })
  fireEvent.click(within(images).getAllByRole('button')[0])
  fireEvent.click(screen.getByRole('checkbox', { name: 'All white' }))
  const writes = () => changes(calls).filter((c) => !c.call.endsWith('/preview'))
  expect(writes()).toEqual([])
  // One Save for both logos.
  press('Save')
  await waitFor(() => expect(writes()).toHaveLength(2))
  expect(writes()[0].body).toEqual({ id: '12' })
  expect(writes()[1]).toMatchObject({ call: APPLY, body: { source: { kind: 'candidate', token: 'tok-r' }, transform: { white: true } } })
  await saved()
})

it('unlocks the artist logo, or takes one made before, only once saved', async () => {
  const calls = serve()
  await onRound()
  fireEvent.click(screen.getByRole('switch', { name: 'Lock the artist logo' }))
  expect(changes(calls)).toEqual([])
  press('Save')
  await saved()
  expect(changes(calls).map((c) => c.call)).toEqual(['DELETE /api/libraries/1/artwork/artists/99/chosen'])
  fireEvent.click(screen.getByRole('tab', { name: 'Previous versions' }))
  fireEvent.click(await screen.findByRole('button', { name: /^Created/ }))
  expect(changes(calls)).toHaveLength(1)
  press('Save')
  await saved()
  expect(changes(calls)[1].call).toBe('POST /api/libraries/1/artwork/artists/99/versions/5/use')
})

it('uses the header’s logo for the artist logo, with its adjustments', async () => {
  const calls = serve()
  await onRound()
  press('Use the header’s logo')
  await waitFor(() => expect(screen.getByRole('checkbox', { name: 'Invert' })).toBeChecked())
  press('Save')
  await saved()
  expect(changes(calls).find((c) => c.call === APPLY)?.body).toMatchObject({
    source: { kind: 'candidate', token: 'tok-h' },
    transform: { invert: true, fit: true },
  })
})

it('uses the artist logo for the header, saved or only just picked', async () => {
  roundSource = { id: null, token: null, text: null, original: true, transform: { greyscale: true } }
  const calls = serve()
  await onLogo()
  press('Use the artist logo')
  // (An upload: its file, as it was before it was made round.)
  await waitFor(() => expect(calls.some((c) => c.call.endsWith('/original'))).toBe(true))
  expect(await screen.findByText('Not saved yet.')).toBeInTheDocument()
  // Picked on the other tab and not saved: that one.
  await onRound()
  fireEvent.click(within(await screen.findByRole('list', { name: 'Images found' })).getAllByRole('button')[0])
  await onLogo()
  press('Use the artist logo')
  await waitFor(() => expect(screen.getByRole('button', { name: /^Logo 12/ })).toHaveAttribute('aria-pressed', 'true'))
  press('Save')
  await saved()
  expect(changes(calls).find((c) => c.call === 'PUT /api/libraries/1/library/artists/99/fanart/logo')?.body).toEqual({ id: '12' })
})

it('says why the artist logo can’t be the header’s', async () => {
  roundSource = null
  serve()
  await onLogo()
  press('Use the artist logo')
  expect(await screen.findByText('Only the finished artist logo is kept.')).toBeInTheDocument()
  expect(screen.queryByText('Not saved yet.')).toBeNull()
})
