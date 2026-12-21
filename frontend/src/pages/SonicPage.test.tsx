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

const track = (item_key: number, artist: string, title: string) => ({
  item_key,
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
let player: Record<string, unknown>
let gets: string[]

beforeEach(() => {
  // (The cards that start closed, open.)
  // (Dial presets' cards start closed; these tests are about what’s in them.)
  for (const card of ['like', 'heavy', 'energy']) localStorage.setItem(`card-open:sonic-train-${card}`, '1')
  localStorage.setItem('card-open:sonic-agree', '1')
  owner = true
  posted = []
  hearAnswers = 0
  deleted = []
  own = []
  admin = false
  put = []
  player = {}
  gets = []
  analyser = {
    level: null,
    quick_first: null,
    jobs: null,
    looked_at: '2026-12-09T10:00:00Z',
    levels: { quick: 1200, thorough: 250 },
    first: 900,
    tracks: 1000,
    problem: null,
    benchmark: { at: '2026-12-09T09:00:00Z', tracks: 20, files: 90000, jobs: 5, seconds: { quick: 1, good: 3.5, thorough: 10 } },
  }
  status = { available: true, imported_at: '2026-12-08T10:00:00Z', tracks: 1000, matched: 250, in_file: 250, unreadable: 2, problem: null }
  dial = { dial: 'heavy', placed: 0, answers: 3, decided: 2, needed: 20, sets: [], best: null, heaviest: [], softest: [] }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url, 'http://localhost')
      if (input.method === 'GET') gets.push(url.pathname)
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
        case '/api/libraries':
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
        case '/api/libraries/1/sonic':
          return json(status)
        case '/api/auth/me':
          return json({ id: 1, is_admin: admin, preferences: { player } })
        case '/api/sonic/analyser':
          if (input.method === 'PUT') {
            analyser = { ...analyser, ...((await input.clone().json()) as object) }
            put.push(analyser)
          }
          return json(analyser)
        case '/api/libraries/1/sonic/compare':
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
        case '/api/libraries/1/sonic/follow':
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
        case '/api/libraries/1/sonic/follow/next':
          return json({
            id: 7,
            by: 'effnet_track',
            track: track(300, 'Radiohead', 'Paranoid Android'),
            first: track(304, 'Portishead', 'Glory Box'),
            second: track(305, 'Secret Band', 'Secret Song'),
          })
        case '/api/libraries/1/sonic/follow/7':
          return json({ ours: 'second' })
        case '/api/libraries/1/sonic/dials':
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
        case '/api/libraries/1/playlists/search':
          return json({ artists: [{ item_key: 101, title: 'Portishead' }], albums: [], tracks: [] })
        case '/api/libraries/1/sonic/heavier':
          return json(dial)
        case '/api/libraries/1/sonic/heavier/next':
          return json({ id: 9, a: track(300, 'Radiohead', 'Paranoid Android'), b: track(304, 'Portishead', 'Glory Box') })
        case '/api/libraries/1/player/tracks/305/levels':
          return json({ levels: [-30, -12, -8, -20] })
        case '/api/libraries/1/sonic/instruments':
          return json([
            { name: 'Flute', tracks: 3 },
            { name: 'Hammond organ', tracks: 12 },
          ])
        case '/api/libraries/1/sonic/instruments/Hammond%20organ':
          return json([{ track: track(300, 'Deep Purple', 'Lazy'), share: 0.6, along: '0029940' }])
        case '/api/libraries/1/sonic/instruments/Flute':
          return json([])
        case '/api/libraries/1/sonic/instruments/Hammond%20organ/rounds/next':
          return json({ id: 21, track: track(301, 'Uriah Heep', 'Gypsy'), start_ms: 80_000, seconds: 10 })
        case '/api/libraries/1/sonic/instruments/Hammond%20organ/rounds/21':
          hearAnswers += 1
          return json({ said: true })
        case '/api/libraries/1/sonic/instruments/Hammond%20organ/rounds':
          return json(
            hearAnswers
              ? { said_yes: 4, right_yes: 3, said_no: 2, missed: 1, answers: 6, needed: 30, taught: null }
              : { said_yes: 0, right_yes: 0, said_no: 0, missed: 0, answers: 0, needed: 30, taught: null },
          )
        case '/api/libraries/1/sonic/heavier/9':
          return json(null, 204)
      }
      if (input.method === 'PUT' && url.pathname.startsWith('/api/libraries/1/sonic/tuner/')) {
        const dial = url.pathname.split('/').pop()!
        const { shown } = (await input.clone().json()) as { shown: boolean }
        const others = ((status.tuner_hidden as string[] | undefined) ?? []).filter((d) => d !== dial)
        status = { ...status, tuner_hidden: shown ? others : [...others, dial] }
        put.push({ dial, shown })
        return json(status.tuner_hidden)
      }
      if (input.method === 'PUT' && url.pathname.startsWith('/api/libraries/1/sonic/words/')) {
        const dial = url.pathname.split('/').pop()!
        const words = (await input.clone().json()) as { low: string | null; high: string | null }
        put.push({ dial, ...words })
        status = { ...status, dial_words: { [dial]: words } }
        return json(status.dial_words)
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
  expect(screen.queryByText('Which is heavier?')).not.toBeInTheDocument()
})

it('lets an admin choose what the analyser does, and shows how much is done at each level', async () => {
  admin = true
  show()
  const card = (await screen.findByText('Analyser')).closest('section, div')!.parentElement!
  // A bar per level, with how much of the library is done at it (more than there are: all of it).
  const quick = await screen.findByRole('progressbar', { name: 'Analysed at the quick level' })
  expect(quick).toHaveAttribute('aria-valuenow', '1000')
  expect(screen.getByRole('progressbar', { name: 'Analysed at the thorough level' })).toHaveAttribute('aria-valuenow', '250')
  expect(within(card).getByText('100%')).toBeInTheDocument()
  expect(within(card).getByText('25%')).toBeInTheDocument()
  expect(screen.queryByRole('progressbar', { name: 'Analysed at the good level' })).not.toBeInTheDocument()
  expect(screen.queryByText(/Timed on/)).not.toBeInTheDocument()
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

it('shows how much is analysed', async () => {
  show()
  expect(await screen.findByText('250 of 1,000')).toBeInTheDocument()
  expect(screen.getByText(/2 files couldn’t be read/)).toBeInTheDocument()
})

it('asks which is heavier, one pair after another', async () => {
  show()
  const card = (await screen.findByText('Which is heavier?')).closest('section')!
  fireEvent.click(within(card).getByRole('button', { name: 'Start' }))
  expect(await within(card).findByText('Portishead · Glory Box')).toBeInTheDocument()
  fireEvent.click(within(card).getAllByRole('button', { name: 'Heavier' })[1])
  expect(await within(card).findByText('1 answered now')).toBeInTheDocument()
  expect(posted.find((p) => p.path === '/api/libraries/1/sonic/heavier/9')?.body).toEqual({ pick: 'b' })
  expect(posted.filter((p) => p.path === '/api/libraries/1/sonic/heavier/next?dial=heavy')).toHaveLength(2)
  // Skipping asks for another pair without answering this one.
  fireEvent.click(within(card).getByRole('button', { name: 'Skip' }))
  await waitFor(() => expect(posted.filter((p) => p.path === '/api/libraries/1/sonic/heavier/next?dial=heavy')).toHaveLength(3))
  expect(posted.filter((p) => p.path === '/api/libraries/1/sonic/heavier/9')).toHaveLength(1)
  expect(within(card).getByText('1 answered now')).toBeInTheDocument()
})

it('draws the rounds’ tracks by their loudness, even with the sound curve on (it would give the answer away)', async () => {
  player = { sound_curve: true }
  show()
  const card = (await screen.findByText('Which is heavier?')).closest('section')!
  fireEvent.click(within(card).getByRole('button', { name: 'Start' }))
  expect(await within(card).findByText('Portishead · Glory Box')).toBeInTheDocument()
  await waitFor(() => expect(gets.some((p) => p.endsWith('/levels'))).toBe(true))
  expect(gets.filter((p) => p.startsWith('/api/libraries/1/sonic/tracks/'))).toEqual([])
})

it('asks which is more energetic, for the other dial', async () => {
  show()
  const card = (await screen.findByText('Which is more energetic?')).closest('section')!
  fireEvent.click(within(card).getByRole('button', { name: 'Start' }))
  expect(await within(card).findByText('Portishead · Glory Box')).toBeInTheDocument()
  fireEvent.click(within(card).getAllByRole('button', { name: 'More energetic' })[0])
  expect(await within(card).findByText('1 answered now')).toBeInTheDocument()
  expect(posted.filter((p) => p.path === '/api/libraries/1/sonic/heavier/next?dial=energy')).toHaveLength(2)
  expect(posted.filter((p) => p.path === '/api/libraries/1/sonic/heavier/next?dial=heavy')).toHaveLength(0)
})

it('has the ready-made dials beside the two, taught the same way and not among your own', async () => {
  own = [
    {
      slug: 'happy',
      low: 'Sad',
      high: 'Happy',
      preset: true,
      low_artists: [],
      high_artists: [],
      examples: 0,
      answers: 0,
      placed: 0,
      agreement: null,
      guess: false,
    },
  ]
  show()
  const title = await screen.findByText('Which is happier?')
  const card = title.closest('section')!
  fireEvent.click(title)
  fireEvent.click(within(card).getByRole('button', { name: 'Start' }))
  expect(await within(card).findByText('Portishead · Glory Box')).toBeInTheDocument()
  expect(within(card).getAllByRole('button', { name: 'Happier' })).toHaveLength(2)
  expect(posted.filter((p) => p.path === '/api/libraries/1/sonic/heavier/next?dial=happy')).toHaveLength(1)
  expect(screen.queryByRole('button', { name: 'Remove the Sad to Happy dial' })).not.toBeInTheDocument()
})

it('says when a dial is a first guess from the words at its ends', async () => {
  dial = { ...dial, guess: true, guess_from: 'words', placed: 1000, answers: 0, decided: 0, heaviest: [track(300, 'Radiohead', 'Lucky')] }
  show()
  const card = (await screen.findByText('Which is heavier?')).closest('section')!
  fireEvent.click(within(card).getByRole('button', { name: 'Show the dial so far' }))
  expect(
    await within(card).findByText(/A first guess, from the words at each end: 1,000 tracks have their place on it\./),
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
  expect(within(again).getByText(/In use: 9,000 tracks are placed on it/)).toBeInTheDocument()
  expect(within(again).getByText('Sleep · Dragonaut')).toBeInTheDocument()
  expect(within(again).getByText('Enya · Watermark')).toBeInTheDocument()
})

it('lists the tracks it hears an instrument in, each playing from where it’s clearest', async () => {
  show()
  const card = (await screen.findByText('Instruments list')).closest('section')!
  // The Hammond first: the one this is for.
  expect(await within(card).findByText('Deep Purple · Lazy')).toBeInTheDocument()
  expect(within(card).getByText('60%')).toBeInTheDocument()
  expect(within(card).getByRole('img', { name: 'Where it’s detected in Deep Purple · Lazy' }).children).toHaveLength(7)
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
  expect(await within(card).findByText('Last one: you said no, and the analysis said yes.')).toBeInTheDocument()
  expect(posted.find((p) => p.path === '/api/libraries/1/sonic/instruments/Hammond%20organ/rounds/21')?.body).toEqual({ heard: false })
  expect(await within(card).findByText('Where the analysis said yes, you heard it in 3 of 4 (75%).')).toBeInTheDocument()
  expect(within(card).getByText('Where the analysis said no, you heard it in 1 of 2 (50%).')).toBeInTheDocument()
  expect(
    within(card).getByText('The analysis learns from these answers once there are 30 about Hammond organ on this server. So far: 6.'),
  ).toBeInTheDocument()
  // Can’t tell: another stretch, and no answer for this one.
  fireEvent.click(within(card).getByRole('button', { name: 'Can’t tell' }))
  await waitFor(() => expect(posted.filter((p) => p.path.endsWith('/rounds/next'))).toHaveLength(3))
  expect(posted.filter((p) => p.path.endsWith('/rounds/21'))).toHaveLength(1)
})

it('makes a dial of your own from two names and a few artists, and teaches it like the others', async () => {
  dial = { ...dial, dial: 'd1', guess: true, answers: 0, decided: 0, heaviest: [track(300, 'Radiohead', 'Lucky')], softest: [] }
  show()
  const card = (await screen.findByText('Dials of your own')).closest('section')!
  const makeIt = within(card).getByRole('button', { name: 'Create the dial' })
  expect(makeIt).toBeDisabled()
  fireEvent.change(within(card).getByLabelText('One end'), { target: { value: 'Dark' } })
  fireEvent.change(within(card).getByLabelText('The other end'), { target: { value: 'Bright' } })
  fireEvent.change(within(card).getByLabelText('Add an artist that sounds dark…'), { target: { value: 'port' } })
  fireEvent.click(await within(card).findByRole('option', { name: 'Portishead' }))
  expect(within(card).getByRole('button', { name: 'Remove Portishead' })).toBeInTheDocument()
  fireEvent.click(makeIt)
  await waitFor(() =>
    expect(posted.find((p) => p.path === '/api/libraries/1/sonic/dials')?.body).toEqual({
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
  await waitFor(() => expect(posted.filter((p) => p.path === '/api/libraries/1/sonic/heavier/next?dial=d1')).toHaveLength(2))
  fireEvent.click(within(mine).getByRole('button', { name: 'Show the dial so far' }))
  expect(await within(mine).findByText(/A first guess, from the artists you added/)).toBeInTheDocument()
  expect(within(mine).getByText('The most bright in the whole library')).toBeInTheDocument()

  // And it can be taken away, once sure.
  fireEvent.click(within(mine).getByRole('button', { name: 'Remove the Dark to Bright dial' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Remove' }))
  await waitFor(() => expect(deleted).toEqual(['/api/libraries/1/sonic/dials/d1']))
})

it('chooses which dials are on the DJ button: each dial’s card, and one for the two with nothing to teach', async () => {
  status = { ...status, tuner_hidden: ['rating'] }
  localStorage.removeItem('card-open:sonic-train-heavy')
  show()
  // Folded, the switch is there all the same.
  const heavy = await screen.findByRole('switch', { name: 'Heaviness on the DJ button' })
  expect(heavy).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(heavy)
  await waitFor(() => expect(heavy).toHaveAttribute('aria-checked', 'false'))
  expect(put).toEqual([{ dial: 'heavy', shown: false }])

  const rating = screen.getByRole('switch', { name: 'Your rating on the DJ button' })
  expect(rating).toHaveAttribute('aria-checked', 'false')
  expect(screen.getByRole('switch', { name: 'Popularity on the DJ button' })).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(rating)
  await waitFor(() => expect(rating).toHaveAttribute('aria-checked', 'true'))
  expect(put).toEqual([
    { dial: 'heavy', shown: false },
    { dial: 'rating', shown: true },
  ])
})

it('gives a dial’s ends words of the owner’s own, for everyone', async () => {
  localStorage.removeItem('card-open:sonic-train-energy')
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Energy: the words at its ends' }))
  const dialog = await screen.findByRole('dialog')
  // (Empty: the dial's own words, there to see.)
  const low = within(dialog).getByRole('textbox', { name: 'Turned all the way down' })
  expect(low).toHaveAttribute('placeholder', 'Zen')
  expect(within(dialog).getByRole('textbox', { name: 'Turned all the way up' })).toHaveAttribute('placeholder', 'Techno Viking')
  fireEvent.change(low, { target: { value: 'Yoga class' } })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(put).toEqual([{ dial: 'energy', low: 'Yoga class', high: null }])
  // Opened again, it has them.
  fireEvent.click(screen.getByRole('button', { name: 'Energy: the words at its ends' }))
  expect(within(await screen.findByRole('dialog')).getByRole('textbox', { name: 'Turned all the way down' })).toHaveValue('Yoga class')
  // And the two dials with nothing to teach have theirs too.
  expect(screen.getByRole('button', { name: 'Your rating: the words at its ends' })).toBeInTheDocument()
})
