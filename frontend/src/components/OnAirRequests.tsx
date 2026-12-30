import { useEffect, useState, type ReactNode } from 'react'
import { askOnAir, onAirFoundCover, useOnAirSearch, voteOnAir, type OnAir, type OnAirRequest } from '../api/broadcasts'
import { errorMessage } from '../api/client'
import { fieldClass } from './looks'
import { Tooltip } from './Tooltip'
import { Button, Notice } from './ui'

/**
 * Asking for tracks on a broadcast's page: a search, what others have asked for with their
 * votes, and a name to ask as. The list itself comes down the page's line, so a vote shows for
 * everyone at once. Where listeners add tracks themselves, the same search puts them in the
 * queue.
 */

const NAME = 'humpback-live-name'

function useSettled(value: string, ms: number): string {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms)
    return () => clearTimeout(timer)
  }, [value, ms])
  return settled
}

function savedName(): string {
  try {
    return localStorage.getItem(NAME) ?? ''
  } catch {
    return ''
  }
}

export function OnAirRequests({ token, listener, now }: { token: string; listener: string; now: OnAir }) {
  const [text, setText] = useState('')
  const [name, setName] = useState(savedName)
  const [busy, setBusy] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [added, setAdded] = useState<string | null>(null)
  const adds = now.can === 'add'
  const requests = now.requests ?? []
  const q = useSettled(text.trim(), 250)
  // (Looked for again as the queue moves: what's playing or coming up has changed.)
  const found = useOnAirSearch(token, listener, q, `${now.track?.id}:${now.next_id}`)

  const run = async (key: number, what: () => Promise<unknown>) => {
    setBusy(key)
    setError(null)
    try {
      await what()
    } catch (e) {
      setError(errorMessage(e))
    }
    setBusy(null)
  }
  const vote = (r: OnAirRequest) => (
    <Tooltip content={r.voted ? 'Take your vote back' : 'Vote for it'}>
      <button
        type="button"
        aria-pressed={r.voted}
        aria-label={`Vote for ${r.title}: ${r.votes} so far`}
        disabled={busy === r.key}
        onClick={() => void run(r.key, () => voteOnAir(token, listener, r.id, !r.voted))}
        className={`pop-outline flex min-w-12 shrink-0 items-center justify-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-semibold tabular-nums disabled:opacity-50 ${
          r.voted ? 'border-accent bg-accent/15 text-accent' : 'border-border text-muted hover:text-text'
        }`}
      >
        <svg viewBox="0 0 24 24" className="size-3.5" fill="none" stroke="currentColor" strokeWidth={2.5} aria-hidden>
          <path d="m6 14 6-6 6 6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        {r.votes}
      </button>
    </Tooltip>
  )

  if (!now.requests_open)
    return <p className="text-sm text-muted">{adds ? 'No more tracks are taken for now.' : 'Requests are closed for now.'}</p>
  const results = found.data ?? []
  return (
    <div className="flex min-h-full flex-col text-sm">
      <input
        type="search"
        value={text}
        maxLength={100}
        placeholder={now.look_in ? `Search ${now.look_in}` : 'Search for a track'}
        aria-label={now.look_in ? `Search ${now.look_in}` : 'Search for a track'}
        onChange={(e) => {
          setText(e.target.value)
          setError(null)
          setAdded(null)
        }}
        className={`w-full ${fieldClass}`}
      />
      {error && (
        <div className="mt-3">
          <Notice tone="error">{error}</Notice>
        </div>
      )}
      <div className="flex-1 py-3">
        {text.trim() ? (
          results.length ? (
            <ul className="space-y-1" aria-label="Found">
              {results.map((f) => {
                const asked = requests.find((r) => r.key === f.key)
                return (
                  <Row
                    key={f.key}
                    cover={onAirFoundCover(token, f.key)}
                    title={f.title}
                    sub={[f.artist, f.album].filter(Boolean).join(' · ')}
                  >
                    {f.on ? (
                      <span className="shrink-0 text-xs text-muted">{f.on === 'playing' ? 'Playing' : 'Coming up'}</span>
                    ) : asked ? (
                      vote(asked)
                    ) : (
                      <Button
                        size="sm"
                        busy={busy === f.key}
                        aria-label={`${adds ? 'Add' : 'Request'} ${f.title}`}
                        onClick={() =>
                          void run(f.key, async () => {
                            await askOnAir(token, listener, f.key, name)
                            setText('')
                            if (adds) setAdded(f.title)
                          })
                        }
                      >
                        {adds ? 'Add' : 'Request'}
                      </Button>
                    )}
                  </Row>
                )
              })}
            </ul>
          ) : (
            <p className="text-muted">
              {found.isError ? errorMessage(found.error) : found.isFetching || q !== text.trim() ? 'Looking…' : `Nothing found for “${q}”.`}
            </p>
          )
        ) : adds ? (
          <p className="text-muted" aria-live="polite">
            {added ? `${added} is in the queue.` : 'Search for a track, and it goes in the queue.'}
          </p>
        ) : requests.length ? (
          <ul className="space-y-1" aria-label="Requests">
            {requests.map((r) => (
              <Row key={r.id} cover={onAirFoundCover(token, r.key)} title={r.title} sub={[r.artist, r.by].filter(Boolean).join(' · ')}>
                {vote(r)}
              </Row>
            ))}
          </ul>
        ) : (
          <p className="text-muted">No requests yet. Search for a track to make the first.</p>
        )}
      </div>
      <label className="flex items-center gap-3 border-t border-border/60 pt-3 text-muted">
        As
        <input
          value={name}
          maxLength={24}
          placeholder="Your name, if you like"
          aria-label="Your name"
          autoComplete="nickname"
          onChange={(e) => {
            setName(e.target.value)
            try {
              localStorage.setItem(NAME, e.target.value)
            } catch {
              // (Not kept, then: it's asked as all the same.)
            }
          }}
          className={`min-w-0 flex-1 text-text ${fieldClass}`}
        />
      </label>
    </div>
  )
}

function Row({ cover, title, sub, children }: { cover: string; title: string; sub: string; children: ReactNode }) {
  return (
    <li className="flex items-center gap-3 py-1.5">
      <span className="size-10 shrink-0 overflow-hidden rounded-md bg-surface-2">
        <img
          src={cover}
          alt=""
          loading="lazy"
          onError={(e) => (e.currentTarget.style.visibility = 'hidden')}
          className="size-full object-cover"
        />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium">{title}</span>
        <span className="block truncate text-xs text-muted">{sub}</span>
      </span>
      {children}
    </li>
  )
}
