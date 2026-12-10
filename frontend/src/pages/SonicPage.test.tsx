import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { playClip } from '../audio'
import { SonicPart } from './SonicPage'

/** Every part of Sonic analysis at once (each is a page of its own in Settings). */
function SonicPage() {
  return (
    <>
      <SonicPart part="general" />
      <SonicPart part="training" />
      <SonicPart part="dials" />
      <SonicPart part="instruments" />
    </>
  )
}

vi.mock('../audio', () => ({
  playClip: vi.fn(async () => undefined),
  stopAudio: vi.fn(),
  seekAudio: vi.fn(),
  useAudioPosition: () => null,
  unlockAudio: vi.fn(),
  useAudio: () => ({ key: null, status: 'idle', error: null }),
  playTrack: vi.fn(),
  playSample: vi.fn(),
  sampleKey: () => '',
}))

const track = (rating_key: number, artist: string, title: string) => ({
  rating_key,
  artist,
  title,
  album: 'An album',
  duration_ms: 240_000,
})
let owner = true
let status: Record<string, unknown>
let posted: { path: string; body: unknown }[]
let deleted: string[]
let dial: Record<string, unknown>
let hearAnswers = 0
let own: Record<string, unknown>[]
let admin = false
let analyser: Record<string, unknown>
let put: unknown[]

beforeEach(() => {
  // (The cards that start closed, open.)
  // (Model training's cards start closed; these tests are about what's in them.)
  for (const card of ['like', 'heavy', 'energy']) localStorage.setItem(`card-open:sonic-train-${card}`, '1')
  localStorage.setItem('card-open:sonic-agree', '1')
  owner = true
  posted = []
  hearAnswers = 0
  deleted = []
  own = []
  admin = false
  put = []
  analyser = {
    level: null,
    quick_first: null,
    jobs: null,
    looked_at: '2026-12-09T10:00:00Z',
    levels: { quick: 1200, thorough: 250 },
    first: 900,
    problem: null,
    benchmark: { at: '2026-12-09T09:00:00Z', tracks: 20, files: 90000, jobs: 5, seconds: { quick: 1, good: 3.5, thorough: 10 } },
  }
  status = { available: true, imported_at: '2026-12-08T10:00:00Z', tracks: 1000, matched: 250, in_file: 250, unreadable: 2, problem: null }
  dial = { dial: 'heavy', placed: 0, answers: 3, decided: 2, needed: 20, sets: [], best: null, heaviest: [], softest: [] }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url, 'http://localhost')
      const json = (body: unknown, code = 200) =>
        new Response(code === 204 ? null : JSON.stringify(body), { status: code, headers: { 'content-type': 'application/json' } })
      if (input.method === 'POST')
        posted.push({
          path: url.pathname + url.search,
          body: await input
            .clone()
            .json()
            .catch(() => null),
        })
      if (input.method === 'DELETE') {
        deleted.push(url.pathname)
        return json(null, 204)
      }
      switch (url.pathname) {
        case '/api/servers':
          return json([
            {
              id: 1,
              machine_identifier: 'm',
              name: 'Home',
              is_owner: owner,
              approved: true,
              connection_kind: 'local',
              music_section_keys: ['3'],
            },
          ])
        case '/api/servers/1/sonic':
          return json(status)
        case '/api/auth/me':
          return json({ id: 1, is_admin: admin, preferences: {} })
        case '/api/sonic/analyser':
          if (input.method === 'PUT') {
            analyser = { ...analyser, ...((await input.clone().json()) as object) }
            put.push(analyser)
          }
          return json(analyser)
        case '/api/servers/1/sonic/compare':
          return json({
            by: 'effnet_track',
            depth: 5,
            tracks: 400,
            overlap: 0.31,
            plex_same_artist: 0.4,
            ours_same_artist: 0.2,
            genres: [{ genre: 'Doom Metal', tracks: 40, overlap: 0.52 }],
            pairs: [
              { one: 'plex', other: 'effnet_track', overlap: 0.31 },
              { one: 'plex', other: 'clap', overlap: 0.22 },
              { one: 'effnet_track', other: 'clap', overlap: 0.47 },
            ],
          })
        case '/api/servers/1/sonic/follow':
          return json([
            {
              by: 'effnet_track',
              ours: 6,
              plex: 2,
              both: 2,
              neither: 1,
              genres: [{ genre: 'Rock', ours: 6, plex: 2, both: 2, neither: 1 }],
              ours_odd: 0,
              plex_odd: 1,
              odd: [{ whose: 'plex', track: track(300, 'Radiohead', 'Lucky'), pick: track(310, 'ABBA', 'Waterloo') }],
            },
          ])
        case '/api/servers/1/sonic/follow/next':
          return json({
            id: 7,
            by: 'effnet_track',
            track: track(300, 'Radiohead', 'Paranoid Android'),
            first: track(304, 'Portishead', 'Glory Box'),
            second: track(305, 'Secret Band', 'Secret Song'),
          })
        case '/api/servers/1/sonic/follow/7':
          return json({ ours: 'second' })
        case '/api/servers/1/sonic/dials':
          if (input.method === 'POST') {
            own = [
              {
                slug: 'd1',
                low: 'Dark',
                high: 'Bright',
                low_artists: [],
                high_artists: [],
                examples: 4,
                answers: 0,
                placed: 0,
                agreement: null,
                guess: true,
              },
            ]
            return json(own[0], 201)
          }
          return json(own)
        case '/api/servers/1/playlists/search':
          return json({ artists: [{ rating_key: 101, title: 'Portishead' }], albums: [], tracks: [] })
        case '/api/servers/1/sonic/heavier':
          return json(dial)
        case '/api/servers/1/sonic/heavier/next':
          return json({ id: 9, a: track(300, 'Radiohead', 'Paranoid Android'), b: track(304, 'Portishead', 'Glory Box') })
        case '/api/servers/1/player/tracks/305/levels':
          return json({ levels: [-30, -12, -8, -20] })
        case '/api/servers/1/sonic/instruments':
          return json([
            { name: 'Flute', tracks: 3 },
            { name: 'Hammond organ', tracks: 12 },
          ])
        case '/api/servers/1/sonic/instruments/Hammond%20organ':
          return json([{ track: track(300, 'Deep Purple', 'Lazy'), share: 0.6, along: '0029940' }])
        case '/api/servers/1/sonic/instruments/Flute':
          return json([])
        case '/api/servers/1/sonic/instruments/Hammond%20organ/rounds/next':
          return json({ id: 21, track: track(301, 'Uriah Heep', 'Gypsy'), start_ms: 80_000, seconds: 10 })
        case '/api/servers/1/sonic/instruments/Hammond%20organ/rounds/21':
          hearAnswers += 1
          return json({ said: true })
        case '/api/servers/1/sonic/instruments/Hammond%20organ/rounds':
          return json(
            hearAnswers ? { said_yes: 4, right_yes: 3, said_no: 2, missed: 1 } : { said_yes: 0, right_yes: 0, said_no: 0, missed: 0 },
          )
        case '/api/servers/1/sonic/heavier/9':
          return json(null, 204)
      }
      return json({ detail: 'Not found' }, 404)
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function show() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <SonicPage />
    </QueryClientProvider>,
  )
}

it('is for the owner', async () => {
  owner = false
  show()
  expect((await screen.findAllByText('This is for the server’s owner.'))[0]).toBeInTheDocument()
})

it('says how to start the analyser when there are no results', async () => {
  status = { available: false, tracks: 0, matched: 0, in_file: 0, unreadable: 0, problem: null }
  show()
  expect(await screen.findByText('docker compose --profile sonic up -d')).toBeInTheDocument()
  expect(screen.queryByText('Which sounds more like it?')).not.toBeInTheDocument()
})

it('lets an admin choose what the analyser does, and says how many tracks are at each level', async () => {
  admin = true
  show()
  const card = (await screen.findByText('Analyser')).closest('section, div')!.parentElement!
  expect(await screen.findByText(/Analysed so far: 1,200 quick · 250 thorough\./)).toBeInTheDocument()
  expect(screen.getByText(/900 tracks are on its list/)).toBeInTheDocument()
  // Real times, from the analyser's own timing of a few tracks: 90,000 tracks, 5 at once.
  expect(
    screen.getByText(/all 90,000 tracks with 5 at once: quick about 5 hours · good about 18 hours · thorough about 2 days\. Timed on 20/),
  ).toBeInTheDocument()
  expect(screen.getByText('Not chosen here yet: it goes by how it was started.')).toBeInTheDocument()
  fireEvent.click(within(card).getByRole('button', { name: 'Quick' }))
  await waitFor(() => expect(put.at(-1)).toMatchObject({ level: 'quick', quick_first: null, jobs: null }))
  fireEvent.click(screen.getByRole('switch', { name: 'Quick first' }))
  await waitFor(() => expect(put.at(-1)).toMatchObject({ level: 'quick', quick_first: true }))
})

it('keeps the analyser’s choices to admins, and says when they can’t reach it', async () => {
  show()
  expect(await screen.findByText('Analysis')).toBeInTheDocument()
  expect(screen.queryByText('Analyser')).not.toBeInTheDocument()
  cleanup()
  admin = true
  analyser = { ...analyser, problem: 'read-only' }
  show()
  expect(await screen.findByText(/The worker can’t write to the analyser’s folder/)).toBeInTheDocument()
})

it('says why the results could not be matched', async () => {
  status = { ...status, available: false, problem: 'no-folder' }
  show()
  expect(await screen.findByText(/The music folder isn’t set up/)).toBeInTheDocument()
})

it('shows how much is analysed, and the overlap when asked', async () => {
  show()
  expect(await screen.findByText('250 of 1,000')).toBeInTheDocument()
  expect(screen.getByText(/2 files couldn’t be read/)).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Work it out' }))
  expect((await screen.findAllByText('31%'))[0]).toBeInTheDocument() // (the headline; also its row among the pairs)
  expect(screen.getByText('Doom Metal')).toBeInTheDocument()
  // Every two of them.
  expect(within(screen.getByText('EffNet, by track and CLAP').closest('tr')!).getByText('47%')).toBeInTheDocument()
})

it('keeps the two picks nameless until the round is answered', async () => {
  show()
  const card = (await screen.findByText('Which sounds more like it?')).closest('section')!
  // The answers so far.
  expect(await within(card).findByText('Ours 6')).toBeInTheDocument()
  expect(within(card).getByText(/ours as good or better in 80%, leaving out neither/)).toBeInTheDocument()
  expect(within(card).getByText('Odd picks: ours 0 · Plex’s 1')).toBeInTheDocument()
  expect(within(card).getByText(/ABBA · Waterloo after Radiohead · Lucky/)).toBeInTheDocument()
  fireEvent.click(within(card).getByRole('button', { name: 'Start' }))
  expect(await within(card).findByText('Radiohead · Paranoid Android')).toBeInTheDocument()
  expect(within(card).getByText('The first')).toBeInTheDocument()
  expect(within(card).queryByText('Portishead · Glory Box')).not.toBeInTheDocument()
  expect(within(card).getByRole('button', { name: 'Equally good' })).toBeInTheDocument()
  // Each has a bar to move about in it, with the track's curve where Plex has one: let go
  // of, the track plays on from there.
  await waitFor(() => expect(within(card).getAllByTestId('seek-curve')).toHaveLength(1))
  const bar = within(card).getByRole('slider', { name: 'Position in the second track' })
  expect(bar).toHaveValue('96') // (where its clip starts: 40% in)
  fireEvent.change(bar, { target: { value: '60' } })
  fireEvent.pointerUp(bar)
  expect(vi.mocked(playClip)).toHaveBeenLastCalledWith('track:1:305', expect.objectContaining({ start_ms: 60_000 }), undefined)
  // A pick can be flagged as an odd one, while it's still nameless.
  fireEvent.click(within(card).getByRole('button', { name: 'Flag the first track as an odd pick' }))
  fireEvent.click(within(card).getByRole('button', { name: 'The first sounds more like it' }))
  // Answered: what they were, and whose pick each was.
  expect(await within(card).findByText('Portishead · Glory Box')).toBeInTheDocument()
  expect(within(card).getByText('Secret Band · Secret Song')).toBeInTheDocument()
  // (The second was ours; the words are also the results table's headings.)
  const row = (text: string) => within(within(card).getByText(text).parentElement!.parentElement!)
  expect(row('Secret Band · Secret Song').getByText('Ours')).toBeInTheDocument()
  expect(row('Portishead · Glory Box').getByText('Plex’s')).toBeInTheDocument()
  expect(posted.find((p) => p.path === '/api/servers/1/sonic/follow/7')?.body).toEqual({ pick: 'first', odd: ['first'] })
  expect(within(card).getByRole('button', { name: 'Next' })).toBeInTheDocument()
})

it('starts a listening test over, once sure', async () => {
  show()
  const card = (await screen.findByText('Which sounds more like it?')).closest('section')!
  fireEvent.click(await within(card).findByRole('button', { name: 'Start over' }))
  expect(deleted).toEqual([])
  fireEvent.click(await screen.findByRole('button', { name: 'Throw them away' }))
  await waitFor(() => expect(deleted).toEqual(['/api/servers/1/sonic/follow']))
})

it('asks which is heavier, one pair after another', async () => {
  show()
  const card = (await screen.findByText('Which is heavier?')).closest('section')!
  fireEvent.click(within(card).getByRole('button', { name: 'Start' }))
  expect(await within(card).findByText('Portishead · Glory Box')).toBeInTheDocument()
  fireEvent.click(within(card).getAllByRole('button', { name: 'Heavier' })[1])
  expect(await within(card).findByText('1 answered now')).toBeInTheDocument()
  expect(posted.find((p) => p.path === '/api/servers/1/sonic/heavier/9')?.body).toEqual({ pick: 'b' })
  expect(posted.filter((p) => p.path === '/api/servers/1/sonic/heavier/next?dial=heavy')).toHaveLength(2)
  // Skipping asks for another pair without answering this one.
  fireEvent.click(within(card).getByRole('button', { name: 'Skip' }))
  await waitFor(() => expect(posted.filter((p) => p.path === '/api/servers/1/sonic/heavier/next?dial=heavy')).toHaveLength(3))
  expect(posted.filter((p) => p.path === '/api/servers/1/sonic/heavier/9')).toHaveLength(1)
  expect(within(card).getByText('1 answered now')).toBeInTheDocument()
})

it('asks which is more energetic, for the other dial', async () => {
  show()
  const card = (await screen.findByText('Which is more energetic?')).closest('section')!
  fireEvent.click(within(card).getByRole('button', { name: 'Start' }))
  expect(await within(card).findByText('Portishead · Glory Box')).toBeInTheDocument()
  fireEvent.click(within(card).getAllByRole('button', { name: 'More energetic' })[0])
  expect(await within(card).findByText('1 answered now')).toBeInTheDocument()
  expect(posted.filter((p) => p.path === '/api/servers/1/sonic/heavier/next?dial=energy')).toHaveLength(2)
  expect(posted.filter((p) => p.path === '/api/servers/1/sonic/heavier/next?dial=heavy')).toHaveLength(0)
})

it('says when a dial is a first guess from the words at its ends', async () => {
  dial = { ...dial, guess: true, guess_from: 'words', placed: 1000, answers: 0, decided: 0, heaviest: [track(300, 'Radiohead', 'Lucky')] }
  show()
  const card = (await screen.findByText('Which is heavier?')).closest('section')!
  fireEvent.click(within(card).getByRole('button', { name: 'Show the dial so far' }))
  expect(
    await within(card).findByText(/A first guess, from the words at its two ends: 1,000 tracks have their place on it\./),
  ).toBeInTheDocument()
})

it('shows the dial once it has enough answers', async () => {
  show()
  const card = (await screen.findByText('Which is heavier?')).closest('section')!
  fireEvent.click(within(card).getByRole('button', { name: 'Show the dial so far' }))
  expect(await within(card).findByText(/2 of the 20 answers/)).toBeInTheDocument()
  cleanup()
  dial = {
    dial: 'heavy',
    placed: 9000,
    answers: 120,
    decided: 100,
    needed: 20,
    sets: [
      { name: 'measures', agreement: 0.84 },
      { name: 'clap', agreement: 0.71 },
    ],
    best: 'measures',
    heaviest: [track(1, 'Sleep', 'Dragonaut')],
    softest: [track(2, 'Enya', 'Watermark')],
  }
  show()
  const again = (await screen.findByText('Which is heavier?')).closest('section')!
  fireEvent.click(within(again).getByRole('button', { name: 'Show the dial so far' }))
  expect(await within(again).findByText('Good enough')).toBeInTheDocument()
  expect(within(again).getAllByText('84%')).toHaveLength(2)
  expect(within(again).getByText(/In use: 9,000 tracks have their place on it/)).toBeInTheDocument()
  expect(within(again).getByText('Sleep · Dragonaut')).toBeInTheDocument()
  expect(within(again).getByText('Enya · Watermark')).toBeInTheDocument()
})

it('lists the tracks it hears an instrument in, each playing from where it’s clearest', async () => {
  show()
  const card = (await screen.findByText('Instruments list')).closest('section')!
  // The Hammond first: the one this is for.
  expect(await within(card).findByText('Deep Purple · Lazy')).toBeInTheDocument()
  expect(within(card).getByText('60%')).toBeInTheDocument()
  expect(within(card).getByRole('img', { name: 'Where it’s heard in Deep Purple · Lazy' }).children).toHaveLength(7)
  fireEvent.click(within(card).getByRole('button', { name: /Deep Purple · Lazy/ }))
  expect(vi.mocked(playClip)).toHaveBeenLastCalledWith('track:1:300', expect.objectContaining({ start_ms: 30_000 }), expect.anything())
})

it('asks whether an instrument is there, ten seconds at a time, and says how often the analysis was right', async () => {
  show()
  const card = (await screen.findByText('Instruments tuning')).closest('section')!
  fireEvent.click(await within(card).findByRole('button', { name: 'Start' }))
  // It plays the stretch at once, and again when asked.
  expect(await within(card).findByText('Uriah Heep · Gypsy')).toBeInTheDocument()
  expect(within(card).getByText(/ten seconds from 1:20/)).toBeInTheDocument()
  expect(vi.mocked(playClip)).toHaveBeenLastCalledWith('track:1:301', expect.objectContaining({ start_ms: 80_000 }), 10)
  expect(within(card).getByText('Do you hear Hammond organ?')).toBeInTheDocument()
  fireEvent.click(within(card).getByRole('button', { name: 'No' }))
  expect(await within(card).findByText('Last one: you said no, and the analysis had said yes.')).toBeInTheDocument()
  expect(posted.find((p) => p.path === '/api/servers/1/sonic/instruments/Hammond%20organ/rounds/21')?.body).toEqual({ heard: false })
  expect(await within(card).findByText('Where it said yes, you heard it in 3 of 4 (75%).')).toBeInTheDocument()
  expect(within(card).getByText('Where it said no, you heard it in 1 of 2 (50%).')).toBeInTheDocument()
  // Can't tell: another stretch, and no answer for this one.
  fireEvent.click(within(card).getByRole('button', { name: 'Can’t tell' }))
  await waitFor(() => expect(posted.filter((p) => p.path.endsWith('/rounds/next'))).toHaveLength(3))
  expect(posted.filter((p) => p.path.endsWith('/rounds/21'))).toHaveLength(1)
})

it('makes a dial of your own from two names and a few artists, and teaches it like the others', async () => {
  dial = { ...dial, dial: 'd1', guess: true, answers: 0, decided: 0, heaviest: [track(300, 'Radiohead', 'Lucky')], softest: [] }
  show()
  const card = (await screen.findByText('Dials of your own')).closest('section')!
  const makeIt = within(card).getByRole('button', { name: 'Make the dial' })
  expect(makeIt).toBeDisabled()
  fireEvent.change(within(card).getByLabelText('One end'), { target: { value: 'Dark' } })
  fireEvent.change(within(card).getByLabelText('The other end'), { target: { value: 'Bright' } })
  fireEvent.change(within(card).getByLabelText('Add an artist that sounds dark…'), { target: { value: 'port' } })
  fireEvent.click(await within(card).findByRole('option', { name: 'Portishead' }))
  expect(within(card).getByRole('button', { name: 'Remove Portishead' })).toBeInTheDocument()
  fireEvent.click(makeIt)
  await waitFor(() =>
    expect(posted.find((p) => p.path === '/api/servers/1/sonic/dials')?.body).toEqual({
      low: 'Dark',
      high: 'Bright',
      low_artists: [101],
      high_artists: [],
    }),
  )

  // The new dial has a card of its own: rounds in its own words, and its first guess.
  const mine = (await screen.findByText('Dark to Bright')).closest('section')!
  fireEvent.click(within(mine).getByRole('button', { name: 'Start' }))
  fireEvent.click((await within(mine).findAllByRole('button', { name: 'More bright' }))[0])
  await waitFor(() => expect(posted.filter((p) => p.path === '/api/servers/1/sonic/heavier/next?dial=d1')).toHaveLength(2))
  fireEvent.click(within(mine).getByRole('button', { name: 'Show the dial so far' }))
  expect(await within(mine).findByText(/A first guess, from the artists you gave it/)).toBeInTheDocument()
  expect(within(mine).getByText('The most bright in the whole library')).toBeInTheDocument()

  // And it can be taken away, once sure.
  fireEvent.click(within(mine).getByRole('button', { name: 'Delete the Dark to Bright dial' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Delete it' }))
  await waitFor(() => expect(deleted).toEqual(['/api/servers/1/sonic/dials/d1']))
})
