import { useLayoutEffect, useRef, type ReactNode } from 'react'

/**
 * The page under a menu or a row of tabs, coming in (a short fade and rise) as you move to
 * another one there. `at` names the page shown: a change brings the new one in. Not the first
 * time it shows, nor when the system asks for less motion. It lays nothing out itself: its
 * children are the page's, as if it weren't there.
 */
export function PageEnter({ at, children }: { at: unknown; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null)
  const was = useRef(at)
  useLayoutEffect(() => {
    if (was.current === at) return
    was.current = at
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
    for (const page of box.current?.children ?? []) {
      page.animate?.(
        [
          { opacity: 0, transform: 'translateY(6px)' },
          { opacity: 1, transform: 'none' },
        ],
        {
          duration: 260,
          easing: 'cubic-bezier(0.3, 0.7, 0.2, 1)',
        },
      )
    }
  }, [at])
  return (
    <div ref={box} className="contents">
      {children}
    </div>
  )
}
