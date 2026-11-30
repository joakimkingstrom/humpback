import type { WearMode } from './albumArt'
import { useStoredChoice } from './storedChoice'

/** Stage: the current cover facing you, the others turned either side on a glossy floor.
 * Crate: records standing in a row to flip through, falling towards you onto a pile. */
export type FlowMode = 'stage' | 'crate'
export type AlbumView = 'grid' | FlowMode
export const ALBUM_VIEWS: AlbumView[] = ['grid', 'stage', 'crate']

const WEAR_MODES: WearMode[] = ['plays', 'age', 'none']

/** How worn the crate's sleeves look (remembered in this browser, for every page). */
export function useWearMode() {
  return useStoredChoice<WearMode>('album-wear', WEAR_MODES, 'plays')
}
