import { useEffect } from 'react'
import { usePlaylists } from '../api/playlists'
import { current, playingSource, usePlayer } from '../player/engine'
import { itemId, playedPin, useSidebar } from '../player/sidebar'

/** Keeps "Recently played" (Play's sidebar): each album, playlist or radio started is put
 * first, once it plays. Nothing to draw. */
export function RememberPlays({ serverId }: { serverId: number }) {
  const player = usePlayer()
  const playlists = usePlaylists(serverId)
  const sidebar = useSidebar()
  const item = current()
  const pin =
    player.status === 'playing' && player.serverId === serverId
      ? playedPin(playingSource(), player.station, item ? { album: item.album, artist: item.artist, thumb: item.thumb } : null, player.label, playlists.data ?? [])
      : null
  const id = pin ? itemId(pin) : null
  useEffect(() => {
    if (pin) sidebar.played(pin)
    // (Once for each thing started, not on every render.)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id])
  return null
}
