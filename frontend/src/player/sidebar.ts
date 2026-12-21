import type { Schemas } from '../api/client'
import { useMe, useSetPreferences } from '../api/hooks'
import type { QueueSource } from '../api/player'
import type { Pin } from './pins'

/**
 * Play's sidebar as each person has it (saved to the account): its sections in order, shown
 * or not, and how many items each shows; the items taken off it (a swipe right); the order its
 * playlists are in (dragged there); and what was played lately (albums, playlists and radios,
 * not tracks).
 */

export type SectionId = Schemas['SidebarSection']['id']
export type Section = Schemas['SidebarSection']
export type Layout = { sections: Section[]; hidden: string[]; playlists: string[] }

export const SECTION_NAMES: Record<SectionId, string> = {
  sessions: 'Sessions',
  pinned: 'Pinned',
  recent: 'Recently played',
  radios: 'Your radios',
  playlists: 'Playlists',
}
const ORDER: SectionId[] = ['sessions', 'pinned', 'recent', 'radios', 'playlists']
const STANDARD: Section[] = ORDER.map((id) => ({ id, shown: true, count: id === 'recent' ? 5 : null }))
const MOST_RECENT = 30

/** The sections, in order: the saved ones (each once), then any new kind at the end. */
export function sections(saved: Section[] | null | undefined): Section[] {
  const seen = new Set<SectionId>()
  const out = (saved?.length ? saved : STANDARD).filter((s) => ORDER.includes(s.id) && !seen.has(s.id) && seen.add(s.id))
  return [...out, ...STANDARD.filter((s) => !seen.has(s.id))]
}

/** An item's id on the sidebar (what's taken off, and what's pinned, are told by it). */
export function itemId(pin: Pick<Pin, 'kind' | 'key'>): string {
  return pin.key.startsWith('radio:') ? pin.key : `${pin.kind}:${pin.key}`
}

/** What was played, as the sidebar shows it: an album, a playlist (ours by its id, another by its key), a
 * radio (one of yours); tracks and artists aren't kept. */
export function playedPin(
  source: QueueSource | null,
  station: { id: number | null; name: string } | null,
  item: { album: string | null; artist: string | null; thumb: string | null } | null,
  label: string | null,
  playlists: { id: number; name: string; playlist_key: number | null }[],
): Pin | null {
  if (station?.id) return { kind: 'station', key: `radio:${station.id}`, title: station.name, subtitle: 'Your station', thumb: null }
  if (!source) return null
  if (source.kind === 'album' && source.key)
    return {
      kind: 'album',
      key: String(source.key),
      title: item?.album ?? label ?? 'An album',
      subtitle: item?.artist ?? null,
      thumb: item?.thumb ?? null,
    }
  if (source.kind === 'playlist' && source.key) {
    const ours = playlists.find((p) => p.playlist_key === source.key)
    // (Another of theirs: by its key.)
    return ours
      ? { kind: 'playlist', key: String(ours.id), title: ours.name, subtitle: 'Playlist', thumb: null }
      : { kind: 'playlist', key: `other:${source.key}`, title: label ?? 'A playlist', subtitle: 'Playlist', thumb: null }
  }
  return null
}

/** Playlists in the order dragged into (`order`, their sidebar ids); the rest after them, as
 * they came. */
export function inOrder<T extends { id: string }>(items: T[], order: string[]): T[] {
  const at = new Map(order.map((id, i) => [id, i]))
  return items
    .map((item, i) => ({ item, at: at.get(item.id) ?? order.length + i }))
    .sort((a, b) => a.at - b.at)
    .map((x) => x.item)
}

/** All of them (`all`, in order), with those shown (`shown`, in their new order) in the places
 * they had: what's hidden or pinned keeps its own place among them. */
export function refill(all: string[], shown: string[]): string[] {
  const these = new Set(shown)
  let next = 0
  return all.map((id) => (these.has(id) ? shown[next++] : id))
}

/** The list with this one first (once), the oldest dropped past the most. */
export function withPlayed(list: Pin[], pin: Pin): Pin[] {
  return [pin, ...list.filter((p) => itemId(p) !== itemId(pin))].slice(0, MOST_RECENT)
}

export function useSidebar() {
  const prefs = useMe().data?.preferences
  const save = useSetPreferences()
  const layout: Layout = {
    sections: sections(prefs?.play_sidebar?.sections),
    hidden: prefs?.play_sidebar?.hidden ?? [],
    playlists: prefs?.play_sidebar?.playlists ?? [],
  }
  const recent = prefs?.play_recent ?? []
  const put = (next: Layout) => save.mutate({ play_sidebar: next })
  return {
    layout,
    recent,
    setSections: (next: Section[]) => put({ ...layout, sections: next }),
    /** Out of Recently played (swiped there), or off the sidebar (radios, playlists). Returns
     * how to put it back (its Undo). */
    takeOff: (id: string, fromRecent = false): (() => void) => {
      if (fromRecent) {
        const was = recent
        save.mutate({ play_recent: recent.filter((p) => itemId(p) !== id) })
        return () => save.mutate({ play_recent: was })
      }
      put({ ...layout, hidden: [...new Set([...layout.hidden, id])].slice(-300) })
      return () => put({ ...layout, hidden: layout.hidden.filter((x) => x !== id) })
    },
    putBack: () => put({ ...layout, hidden: [] }),
    played: (pin: Pin) => {
      if (recent[0] && itemId(recent[0]) === itemId(pin)) return
      save.mutate({ play_recent: withPlayed(recent, pin) })
    },
  }
}
