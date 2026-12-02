import { useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import { deleteMix, mixKeys, mixPicture, useMixes, type Mix } from '../api/mixes'
import { INKS, PAPERS } from '../player/mixtape'
import { showError } from '../player/engine'
import { Tooltip } from './Tooltip'

// A named paper or pen, or (a colour of one's own) the colour itself.
const paperOf = (v: string) => (PAPERS as Record<string, [string, string]>)[v]?.[0] ?? v
const inkOf = (v: string) => (INKS as Record<string, [string, string]>)[v]?.[0] ?? v

/** Playlists → Your mix tapes: the mix tapes and CDs kept to come back to (a click opens one
 * to carry on), and recording one from scratch. */
export function YourMixes({ serverId }: { serverId: number }) {
  const mixes = useMixes(serverId)
  const qc = useQueryClient()
  const remove = async (m: Mix) => {
    try {
      await deleteMix(serverId, m.id)
    } catch (e) {
      showError(errorMessage(e))
    }
    void qc.invalidateQueries({ queryKey: mixKeys.all(serverId) })
  }
  return (
    <section aria-label="Your mix tapes" className="space-y-3 pt-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-display text-lg font-semibold">Your mix tapes</h2>
        <div className="flex gap-2">
          <Link to="/play/mixtape/new?kind=tape" className="rounded-lg border border-border px-3 py-1.5 text-sm font-medium hover:bg-surface-2">
            Record a mix tape
          </Link>
          <Link to="/play/mixtape/new?kind=cd" className="rounded-lg border border-border px-3 py-1.5 text-sm font-medium hover:bg-surface-2">
            Burn a CD
          </Link>
        </div>
      </div>
      {mixes.data?.length ? (
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {mixes.data.map((m) => (
            <li key={m.id} className="group relative">
              <Link to={`/play/mixtape/saved/${m.id}`} className="block">
                <span
                  className="flex aspect-square flex-col overflow-hidden rounded-xl shadow ring-1 ring-border"
                  style={{ background: paperOf(m.look.paper), color: inkOf(m.look.ink) }}
                >
                  {m.picture ? <img src={mixPicture(serverId, m.id)} alt="" className="h-1/2 w-full object-cover" /> : <span className="h-1/2" />}
                  <span className="flex flex-1 flex-col justify-center px-3 font-[Caveat,cursive] text-2xl leading-tight">{m.title}</span>
                </span>
                <span className="mt-1.5 block truncate text-sm font-medium">{m.title}</span>
                <span className="block text-xs text-muted">
                  {m.kind === 'cd' ? 'A CD' : 'A mix tape'} · {m.count} {m.count === 1 ? 'track' : 'tracks'}
                </span>
              </Link>
              <Tooltip content="Throw it away" className="absolute right-1.5 top-1.5">
                <button
                  type="button"
                  aria-label={`Throw ${m.title} away`}
                  onClick={() => void remove(m)}
                  className="flex size-7 items-center justify-center rounded-full bg-black/55 text-white opacity-0 transition-opacity focus-visible:opacity-100 group-hover:opacity-100"
                >
                  <svg viewBox="0 0 24 24" className="size-3.5" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" aria-hidden>
                    <path d="M6 6l12 12M18 6 6 18" />
                  </svg>
                </button>
              </Tooltip>
            </li>
          ))}
        </ul>
      ) : (
        !mixes.isPending && <p className="text-sm text-muted">The ones you keep while recording show here, to carry on with later.</p>
      )}
    </section>
  )
}
