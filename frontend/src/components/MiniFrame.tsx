import { useEffect, useState, type ReactNode } from 'react'
import { openInPlayer } from '../player/mini'
import { nativeBridge, type MiniLook } from '../player/native'
import { Tooltip } from './Tooltip'

/**
 * The mini window's own buttons, in the desktop app, where it starts without the system's frame:
 * close (without a frame), stay on top, the frame, and the app itself. They show with the pointer
 * over the window. Without a frame it's moved by its background, or by the top when it's large
 * (index.css, .mini-bare). In a browser there's none of this: the browser's window has its own.
 *
 * `children` gets whether the pointer's over the window: where it's moved by, the page itself
 * doesn't hear of one.
 */
export function MiniFrame({ large, children }: { large: boolean; children: (over: boolean) => ReactNode }) {
  const own = nativeBridge()?.mini
  const [look, setLook] = useState<MiniLook | null>(null)
  const [over, setOver] = useState(false)
  useEffect(() => own?.onLook(setLook), [own])
  useEffect(() => own?.onPointer(setOver), [own])
  const bare = look?.frame === false
  useEffect(() => {
    document.documentElement.classList.toggle('mini-bare', bare)
    return () => document.documentElement.classList.remove('mini-bare')
  }, [bare])
  return (
    <div className="group/window" data-over={over || undefined}>
      {bare && <div className={`mini-move pointer-events-none fixed inset-x-0 top-0 ${large ? 'h-14' : 'h-full'}`} aria-hidden />}
      {children(over)}
      {own && look && (
        <div
          className={`pointer-events-none fixed inset-x-0 top-0 z-[45] flex p-1.5 opacity-0 transition-opacity focus-within:opacity-100 group-hover/window:opacity-100 group-data-over/window:opacity-100 motion-reduce:transition-none ${large ? 'gap-1' : 'justify-between'}`}
        >
          <div className="flex">
            {bare && (
              <Own label="Close" onClick={() => nativeBridge()?.closeMini?.()}>
                <path d="M6 6l12 12M18 6 6 18" />
              </Own>
            )}
          </div>
          <div className="flex gap-1">
            <Own label="Stay on top" on={look.onTop} onClick={() => own.setLook({ onTop: !look.onTop })}>
              <path d="M9 3h6l-1 7 4 4H6l4-4zM12 14v7" />
            </Own>
            <Own label="The window’s frame" on={look.frame} onClick={() => own.setLook({ frame: !look.frame })}>
              <rect x="4" y="5" width="16" height="14" rx="2" />
              <path d="M4 9.5h16" />
            </Own>
            <Own label="Open the app" onClick={() => openInPlayer(null)}>
              <path d="M14 4h6v6M20 4l-8 8M10 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4" />
            </Own>
          </div>
        </div>
      )}
    </div>
  )
}

function Own({ label, on, onClick, children }: { label: string; on?: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <Tooltip content={label}>
      <button
        type="button"
        aria-label={label}
        aria-pressed={on}
        onClick={onClick}
        className={`pointer-events-auto flex size-[26px] items-center justify-center rounded-full bg-black/55 hover:bg-black/80 ${on ? 'text-accent' : 'text-white'}`}
      >
        <svg
          viewBox="0 0 24 24"
          className="size-3.5"
          fill="none"
          stroke="currentColor"
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          {children}
        </svg>
      </button>
    </Tooltip>
  )
}
