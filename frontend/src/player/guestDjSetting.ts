import { useEffect } from 'react'
import { DEFAULT_PLAYER, useMe, usePlayerSettings, useSetPreferences } from '../api/hooks'
import { setPreferredDj } from './engine'
import { guestDjOf } from './stations'

/** Where the DJ on what plays was kept before it was kept for the person. */
const BROWSER_KEY = 'humpback-guest-dj'

/** The engine knows the DJ the person chose last for what plays (kept with their settings, so
 * it follows them to every device). One chosen while it was kept in the browser moves over,
 * once. */
export function useGuestDjSetting() {
  const me = useMe().data
  const chosen = usePlayerSettings().guest_dj ?? null
  const { mutate: save } = useSetPreferences()
  useEffect(() => setPreferredDj(chosen), [chosen])
  useEffect(() => {
    if (!me) return
    let kept: ReturnType<typeof guestDjOf> = null
    try {
      kept = guestDjOf(localStorage.getItem(BROWSER_KEY))
      localStorage.removeItem(BROWSER_KEY)
    } catch {
      return // (storage turned off: nothing was kept there)
    }
    const player = me.preferences?.player
    if (kept && !player?.guest_dj) save({ player: { ...DEFAULT_PLAYER, ...player, guest_dj: kept } })
  }, [me, save])
}
