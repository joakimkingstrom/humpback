import { useEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Note } from '../components/Note'

/** A word on what was just done, with Undo, for seven seconds: `[note, say, hide]`. */
export function useUndoNote(): [ReactNode, (text: string, undo: () => void) => void, () => void] {
  const [note, setNote] = useState<{ text: string; undo: () => void } | null>(null)
  const timer = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  const hide = () => {
    window.clearTimeout(timer.current)
    setNote(null)
  }
  const say = (text: string, undo: () => void) => {
    window.clearTimeout(timer.current)
    setNote({ text, undo })
    timer.current = window.setTimeout(() => setNote(null), 7000)
  }
  const node =
    note &&
    createPortal(
      <div className="pointer-events-none fixed inset-x-3 bottom-[calc(env(safe-area-inset-bottom)+5.5rem)] z-[60] flex justify-center">
        <Note
          text={note.text}
          action={{
            label: 'Undo',
            run: () => {
              hide()
              note.undo()
            },
          }}
          className="pointer-events-auto"
        />
      </div>,
      document.body,
    )
  return [node, say, hide]
}
