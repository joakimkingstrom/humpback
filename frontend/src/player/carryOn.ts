import { useQuery } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'
import { imageUrl, useActiveLibrary } from '../api/library'
import { fetchElsewhere, type Elsewhere } from '../api/player'
import { carryOn, current, playedHere, usePlayer } from './engine'
import { playerName } from './playerName'
import { useControlled } from './playingOn'

/**
 * Carrying on here from another of the person's players (the iPhone app, another browser, the
 * desktop app), as the iPhone app does from here: while nothing plays here, what the latest of
 * them is on (or was last), when that's newer than what last played here. Asked again as the
 * window comes back, and every half minute while it waits. Carrying on pauses the other one,
 * and stops it once this one plays (player/commands.ts).
 */

const DECLINED_KEY = 'humpback-elsewhere-declined'
const LOOK_EVERY_MS = 30_000

/** The offer turned down: that player at that track (a new track there offers again). */
const mark = (one: Elsewhere) => `${one.player} ${one.queue_id} ${one.item_id}`

function declined(): string | null {
  return localStorage.getItem(DECLINED_KEY)
}

// (Turned down in one place, the bar or Now playing, it's gone from both.)
const watching = new Set<() => void>()
function watchDeclined(told: () => void) {
  watching.add(told)
  return () => void watching.delete(told)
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
function useElsewhere(libraryId: number | null): {
  there: Elsewhere | null
  carryOnHere: () => Promise<void>
  notNow: () => void
} {
  const player = usePlayer()
  const playing = player.status === 'playing' || player.status === 'loading'
  const turnedDown = useSyncExternalStore(watchDeclined, declined)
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
      await carryOn(libraryId, there.queue_id, there.item_id, there.position_ms / 1000, there.player)
    },
    notNow: () => {
      if (!there) return
      localStorage.setItem(DECLINED_KEY, mark(there))
      for (const told of watching) told()
    },
  }
}

/** What the other player is, for people (see playerName). */
export function elsewhereName(one: Pick<Elsewhere, 'client'>): string {
  return playerName(one.client)
}

/** What "Playing on" offers to carry on with here. */
export type Offer = {
  there: Elsewhere
  /** The other player, in words. */
  name: string
  cover: string | null
  carryOnHere: () => Promise<void>
  notNow: () => void
}

/** What an offer is, in words, for its region's name. */
export function offerLabel({ there, name }: Offer): string {
  return `${there.title}${there.artist ? `, ${there.artist}` : ''}: carry on from ${name}`
}

/** The offer, if there's one. */
export function useOffer(): Offer | null {
  const { active } = useActiveLibrary()
  const libraryId = active?.id ?? null
  const { there, carryOnHere, notNow } = useElsewhere(libraryId)
  // (Not while another is controlled from here: the controls are its.)
  const controlling = useControlled() !== null
  if (!there || libraryId === null || controlling) return null
  return {
    there,
    name: elsewhereName(there),
    cover: imageUrl(libraryId, there.thumb, 160),
    carryOnHere,
    notNow,
  }
}
