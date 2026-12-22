import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { fetchElsewhere, type Elsewhere } from '../api/player'
import { carryOn, current, playedHere, usePlayer } from './engine'

/**
 * Carrying on here from another of the person's players (the iPhone app, another browser, the
 * desktop app), as the iPhone app does from here: while nothing plays here, what the latest of
 * them is on (or was last), when that's newer than what last played here. Asked again as the
 * window comes back, and every half minute while it waits.
 */

const DECLINED_KEY = 'humpback-elsewhere-declined'
const LOOK_EVERY_MS = 30_000

/** The offer turned down: that player at that track (a new track there offers again). */
const mark = (one: Elsewhere) => `${one.player} ${one.queue_id} ${one.item_id}`

function declined(): string | null {
  return localStorage.getItem(DECLINED_KEY)
}

/** The other player to offer, if any: the latest, unless it was turned down at that track,
 * something's played here since, or it's on what's here already. */
export function pickElsewhere(
  found: Elsewhere[],
  here: { queueId: number | null; itemId: number | null; playedAt: number; declined: string | null },
): Elsewhere | null {
  const one = found[0]
  if (!one) return null
  if (here.declined === mark(one)) return null
  if (here.playedAt >= Date.parse(one.reported_at)) return null
  // (Already here, at that track.)
  if (here.queueId === one.queue_id && here.itemId === one.item_id) return null
  return one
}

/** What another player is on, to carry on with here, while nothing plays here; with what to do
 * about it. */
export function useElsewhere(libraryId: number | null): {
  there: Elsewhere | null
  carryOnHere: () => Promise<void>
  notNow: () => void
} {
  const player = usePlayer()
  const playing = player.status === 'playing' || player.status === 'loading'
  const [turnedDown, setTurnedDown] = useState(declined)
  const found = useQuery({
    queryKey: ['player', 'elsewhere', libraryId],
    queryFn: () => fetchElsewhere(libraryId!),
    enabled: libraryId !== null && !playing,
    refetchInterval: LOOK_EVERY_MS,
    refetchOnWindowFocus: true,
    retry: false,
  })
  const item = current()
  const there =
    playing || !found.data
      ? null
      : pickElsewhere(found.data, { queueId: player.queueId, itemId: item?.item_id ?? null, playedAt: playedHere(), declined: turnedDown })
  return {
    there,
    carryOnHere: async () => {
      if (!there || libraryId === null) return
      await carryOn(libraryId, there.queue_id, there.item_id, there.position_ms / 1000)
    },
    notNow: () => {
      if (!there) return
      const m = mark(there)
      localStorage.setItem(DECLINED_KEY, m)
      setTurnedDown(m)
    },
  }
}

/** What the other player is, for people: "the iPhone app", "Firefox on macOS" (the server says
 * "Firefox · macOS"), "the desktop app on macOS", or "another player". */
export function elsewhereName(one: Pick<Elsewhere, 'client'>): string {
  const client = one.client?.trim()
  if (!client) return 'another player'
  if (client.startsWith('Humpback iOS')) return 'the iPhone app'
  const [app, system] = client.split(' · ')
  const named = app === 'Humpback' ? 'the desktop app' : app
  return system ? `${named} on ${system}` : named
}
