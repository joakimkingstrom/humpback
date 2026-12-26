import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { OtherPlayer } from '../api/player'

const line = vi.hoisted(() => ({ list: [] as OtherPlayer[] }))
vi.mock('../player/commands', async (original) => ({
  ...(await original<object>()),
  otherPlayers: () => line.list,
  useOtherPlayers: () => line.list,
  lineLibrary: () => 1,
}))

const { PlayingOnButton } = await import('./PlayingOn')
const { control, controlling } = await import('../player/playingOn')

const player = (player: string, client: string, more: Partial<OtherPlayer> = {}) =>
  ({
    player,
    client,
    kind: 'browser',
    there: true,
    state: 'playing',
    playing: true,
    can_start: true,
    volume: 1,
    muted: false,
    queue_id: 7,
    queue_version: 1,
    item_id: 70,
    item_key: 700,
    title: 'Lighthouse',
    artist: 'Saltwater Choir',
    album: null,
    thumb: null,
    position_ms: 0,
    duration_ms: 200_000,
    reported_at: '2026-12-24T10:00:00Z',
    ...more,
  }) as OtherPlayer

afterEach(() => {
  cleanup()
  act(() => control(null))
})

it('lists this player and the open others; choosing one makes the controls its remote', () => {
  line.list = [player('mac', 'Humpback on Studio Mac', { kind: 'desktop' }), player('old', 'Firefox · Windows', { there: false })]
  render(<PlayingOnButton />)
  fireEvent.click(screen.getByRole('button', { name: 'Playing on' }))
  const rows = screen.getAllByRole('menuitemradio')
  expect(rows.map((r) => r.textContent)).toEqual(['This browserNothing playing', 'Studio MacSaltwater Choir · Lighthouse'])
  expect(rows[0]).toHaveAttribute('aria-checked', 'true')
  // (Nothing plays here: nothing to move.)
  expect(screen.queryByRole('button', { name: 'Move the music to Studio Mac' })).toBeNull()

  fireEvent.click(rows[1])
  expect(controlling()).toBe('mac')
  expect(screen.getByRole('button', { name: 'Playing on Studio Mac' })).toBeInTheDocument()
  // (Its music can be moved here.)
  fireEvent.click(screen.getByRole('button', { name: 'Playing on Studio Mac' }))
  expect(screen.getByRole('button', { name: 'Move the music here' })).toBeInTheDocument()
})

it('says so when no other player is open', () => {
  line.list = [player('old', 'Firefox · Windows', { there: false })]
  render(<PlayingOnButton />)
  fireEvent.click(screen.getByRole('button', { name: 'Playing on' }))
  expect(screen.getByText(/No other players are open/)).toBeInTheDocument()
})
