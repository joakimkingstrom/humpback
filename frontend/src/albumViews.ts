import { useStoredChoice } from './storedChoice'

/** Stage: the current cover facing you, the others turned either side on a glossy floor.
 * Crate: records standing in a row to flip through, falling towards you onto a pile. */
export type FlowMode = 'stage' | 'crate'
export type AlbumView = 'grid' | FlowMode
export const ALBUM_VIEWS: AlbumView[] = ['grid', 'stage', 'crate']
/** Play mode's Albums: the Stage and the crate (as in the Play mockup). */
export const PLAY_VIEWS: AlbumView[] = ['stage', 'crate', 'grid']
/** The artist page: no Stage (it didn't sit well in a card in the page's column). */
export const ARTIST_VIEWS: AlbumView[] = ['grid', 'crate']

/** Whether the Stage spreads to the window's width (remembered in this browser). */
export function useStageWide(): [boolean, (wide: boolean) => void] {
  const [width, setWidth] = useStoredChoice<'fit' | 'wide'>('album-stage-wide', ['fit', 'wide'], 'fit')
  return [width === 'wide', (wide) => setWidth(wide ? 'wide' : 'fit')]
}
