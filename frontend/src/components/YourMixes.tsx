import { useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import { deleteMix, mixKeys, mixPicture, useMixes, type Mix } from '../api/mixes'
import { inkOf, paperOf } from '../player/mixtape'
import { showError } from '../player/engine'
import { Tooltip } from './Tooltip'

/** Share → Your mix tapes and CDs: the ones saved to come back to (a click opens one to carry
 * on). */
export function YourMixes({ libraryId }: { libraryId: number }) {
  const mixes = useMixes(libraryId)
  const qc = useQueryClient()
  const remove = async (m: Mix) => {
    try {
      await deleteMix(libraryId, m.id)
    } catch (e) {
      showError(errorMessage(e))
    }
    void qc.invalidateQueries({ queryKey: mixKeys.all(libraryId) })
  }
  return (
    <section aria-label="Your mix tapes" className="space-y-3">
      <h2 className="font-display text-lg font-semibold">Your mix tapes and CDs</h2>
      {mixes.data?.length ? (
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {mixes.data.map((m) => (
            <li key={m.id} className="group relative">
              <Link to={`/play/mixtape/saved/${m.id}`} className="block">
                <span
                  className="flex aspect-square flex-col overflow-hidden rounded-xl shadow ring-1 ring-border"
                  style={{ background: paperOf(m.look.paper), color: inkOf(m.look.ink) }}
                >
                  {m.picture ? (
                    <img src={mixPicture(libraryId, m.id)} alt="" className="h-1/2 w-full object-cover" />
                  ) : (
                    <span className="h-1/2" />
                  )}
                  <span className="flex flex-1 flex-col justify-center px-3 font-[Caveat,cursive] text-2xl leading-tight">{m.title}</span>
                </span>
                <span className="mt-1.5 block truncate text-sm font-medium">{m.title}</span>
                <span className="block text-xs text-muted">
                  {m.kind === 'cd' ? 'A CD' : 'A mix tape'} · {m.count} {m.count === 1 ? 'track' : 'tracks'}
                </span>
              </Link>
              <Tooltip content="Remove" className="absolute right-1.5 top-1.5">
                <button
                  type="button"
                  aria-label={`Remove ${m.title}`}
                  onClick={() => void remove(m)}
                  className="flex size-7 items-center justify-center rounded-full bg-black/55 text-white opacity-0 transition-opacity focus-visible:opacity-100 group-hover:opacity-100"
                >
                  <svg
                    viewBox="0 0 24 24"
                    className="size-3.5"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth={2.4}
                    strokeLinecap="round"
                    aria-hidden
                  >
                    <path d="M6 6l12 12M18 6 6 18" />
                  </svg>
                </button>
              </Tooltip>
            </li>
          ))}
        </ul>
      ) : (
        !mixes.isPending && (
          <p className="text-sm text-muted">Mix tapes you save while recording appear here, so you can finish them later.</p>
        )
      )}
    </section>
  )
}
