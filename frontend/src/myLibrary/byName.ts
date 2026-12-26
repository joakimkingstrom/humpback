import { useQueryClient } from '@tanstack/react-query'
import { errorMessage } from '../api/client'
import { artistsToChoose, myLibrary, useChooseArtist, useSaveMyLibrary } from '../api/myLibrary'
import { useActiveLibrary } from '../api/library'
import { showError } from '../player/engine'
import { choose, handOf, ruleOf, type Rule } from './rule'

/** What was just done to My library, and the library as it was, to go back to (null: there
 * wasn't one). */
export type MineDone = { text: string; before: { rule: Rule; radio_degrees: number | null } | null }

/** Leaves an artist out of My library, or adds them, from an artist's menu. For someone who
 * has no My library yet, leaving one out makes it: everything here but them. */
export function useMineByName(libraryId: number, onDone: (done: MineDone) => void) {
  const qc = useQueryClient()
  const { active } = useActiveLibrary()
  const chooseOne = useChooseArtist(libraryId)
  const save = useSaveMyLibrary(libraryId, true)
  return async (key: number, name: string, choice: 'left_out' | 'added') => {
    try {
      // (With friends' music shown too, the artist may be one of theirs: never in My library.)
      if (active?.shared === 'all' && !(await qc.ensureQueryData(artistsToChoose(libraryId))).some((a) => a.key === key)) {
        showError(`${name} is in a friend’s library. My library only has this server’s music.`)
        return
      }
      // (As it is now, not as last seen: it may have been changed on another device.)
      const mine = await qc.fetchQuery({ ...myLibrary(libraryId), staleTime: 0 })
      if (!mine.made) {
        await save.mutateAsync({ rule: choose(ruleOf({ way: 'everything' }), [key], choice), radio_degrees: null })
        onDone({ text: `Left out ${name}, and switched to My library`, before: null })
        return
      }
      const rule = ruleOf(mine.rule)
      const hand = handOf(rule)
      // (Already out, which the menu can't tell while the whole server is shown. Left as it
      // is: those left out with them stay out.)
      if (choice === 'left_out' && [...hand.left_out, ...hand.left_out_alike].includes(key)) {
        showError(`${name} is already left out of My library.`)
        return
      }
      await chooseOne.mutateAsync({ key, choice })
      onDone({
        text: choice === 'added' ? `Added ${name} to My library` : `Left out ${name}`,
        before: { rule, radio_degrees: mine.radio_degrees },
      })
    } catch (error) {
      showError(errorMessage(error))
    }
  }
}
