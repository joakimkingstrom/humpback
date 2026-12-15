import { createContext, useState } from 'react'

/** Whether a set-up card's fields are folded away: given by `Card` (`editable`), read by
 * `EditFields`. */
export const CardFolded = createContext(false)

/** A set-up card's Edit button, held by the card's own component so saving can fold the
 * fields away again (`fold`). Given to `Card` as `edit`. */
export type CardEdit = { editing: boolean; setEditing: (on: boolean) => void; fold: () => void }

export function useCardEdit(): CardEdit {
  const [editing, setEditing] = useState(false)
  return { editing, setEditing, fold: () => setEditing(false) }
}
