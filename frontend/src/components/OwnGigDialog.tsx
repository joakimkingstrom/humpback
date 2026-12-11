import { useDeferredValue, useId, useState } from 'react'
import { errorMessage } from '../api/client'
import { useAddGig, useChangeGig, useGigSharing, usePlaces, type LiveShow, type OwnGigIn, type Place } from '../api/live'
import { DatePicker } from './DatePicker'
import { Dialog } from './Dialog'
import { fieldClass } from './looks'
import { Switch } from './Switch'
import { Button, Notice, Spinner } from './ui'

const TIME = /^([01]\d|2[0-3]):[0-5]\d$/
const LINK = /^https?:\/\/\S+$/i

/** "Radiohead, Caribou" as acts, the first the headliner. */
const actsOf = (text: string) =>
  text
    .split(/[,\n]/)
    .map((name) => name.trim())
    .filter(Boolean)
    .map((name) => ({ name }))

/**
 * Add a gig yourself, or change one you added: who plays, when and where. Sharing it with
 * other servers is a choice of its own, off unless you share all the gigs you add.
 */
export function OwnGigDialog({ show, onClose }: { show?: LiveShow; onClose: () => void }) {
  const add = useAddGig()
  const change = useChangeGig()
  const sharing = useGigSharing()
  const [acts, setActs] = useState(show ? show.performers.map((p) => p.name).join(', ') : '')
  const [date, setDate] = useState(show?.start_date ?? '')
  const [time, setTime] = useState(show?.start_time ?? '')
  const [venue, setVenue] = useState(show?.venue ?? '')
  const [link, setLink] = useState(show?.page_url ?? '')
  const [place, setPlace] = useState<Place | null>(
    show?.city && show.latitude != null && show.longitude != null
      ? { name: show.city, latitude: show.latitude, longitude: show.longitude, country: show.country }
      : null,
  )
  const [query, setQuery] = useState('')
  const q = useDeferredValue(query.trim())
  const places = usePlaces(q)
  const ownShared = sharing.data?.sources.find((s) => s.source === 'own')?.shared ?? false
  const [shared, setShared] = useState<boolean | null>(show?.shared_choice ?? null)
  const share = shared ?? ownShared
  const ids = { acts: useId(), date: useId(), time: useId(), venue: useId(), place: useId(), link: useId(), share: useId() }
  const named = actsOf(acts)
  const valid = named.length > 0 && date !== '' && (time === '' || TIME.test(time)) && (link.trim() === '' || LINK.test(link.trim()))
  const saving = add.isPending || change.isPending
  const failed = add.error ?? change.error

  const save = () => {
    const gig: OwnGigIn = {
      acts: named,
      start_date: date,
      start_time: time || null,
      venue: venue.trim() || null,
      city: place ? (place.name.split(',')[0] ?? place.name).trim() : null,
      country: place?.country ?? null,
      latitude: place?.latitude ?? null,
      longitude: place?.longitude ?? null,
      url: link.trim() || null,
      festival: false,
      // The same as all the gigs you add: no choice of this gig's own.
      shared: share === ownShared ? null : share,
    }
    if (show) change.mutate({ id: show.id, gig }, { onSuccess: onClose })
    else add.mutate(gig, { onSuccess: onClose })
  }

  return (
    <Dialog title={show ? 'Change this gig' : 'Add a gig'} onClose={onClose} panelClassName="max-h-[90dvh] w-full max-w-lg">
      <form
        className="space-y-4 text-sm"
        onSubmit={(e) => {
          e.preventDefault()
          if (valid) save()
        }}
      >
        <div className="space-y-1">
          <label htmlFor={ids.acts} className="block">
            Who’s playing
          </label>
          <input
            id={ids.acts}
            value={acts}
            onChange={(e) => setActs(e.target.value)}
            placeholder="The headliner first, then the others, with commas between"
            className={`w-full ${fieldClass}`}
          />
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="space-y-1">
            <span id={ids.date} className="block">
              When
            </span>
            <DatePicker value={date} onChange={setDate} labelledBy={ids.date} className="w-full" />
          </div>
          <div className="space-y-1">
            <label htmlFor={ids.time} className="block">
              Doors or start, if you know
            </label>
            <input
              id={ids.time}
              value={time}
              onChange={(e) => setTime(e.target.value)}
              placeholder="20:00"
              inputMode="numeric"
              aria-invalid={time !== '' && !TIME.test(time)}
              className={`w-full ${fieldClass}`}
            />
          </div>
        </div>
        <div className="space-y-1">
          <label htmlFor={ids.venue} className="block">
            Venue
          </label>
          <input id={ids.venue} value={venue} onChange={(e) => setVenue(e.target.value)} className={`w-full ${fieldClass}`} />
        </div>
        <div className="space-y-1">
          <label htmlFor={ids.place} className="block">
            Town or city
          </label>
          {place ? (
            <p className="flex items-center justify-between gap-2">
              <span className="font-medium">{place.name}</span>
              <Button variant="ghost" onClick={() => setPlace(null)}>
                Change
              </Button>
            </p>
          ) : (
            <>
              <input
                id={ids.place}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search for a place"
                className={`w-full ${fieldClass}`}
              />
              {q.length >= 2 &&
                (places.isPending ? (
                  <Spinner small />
                ) : places.isError ? (
                  <Notice tone="error">{errorMessage(places.error)}</Notice>
                ) : places.data.length === 0 ? (
                  <p className="text-muted">No places found.</p>
                ) : (
                  <ul className="divide-y divide-border overflow-hidden rounded-lg border border-border" aria-label="Places">
                    {places.data.map((p) => (
                      <li key={`${p.latitude},${p.longitude}`}>
                        <button
                          type="button"
                          className="w-full px-3 py-2 text-left hover:bg-surface-2"
                          onClick={() => {
                            setPlace(p)
                            setQuery('')
                          }}
                        >
                          {p.name}
                        </button>
                      </li>
                    ))}
                  </ul>
                ))}
            </>
          )}
          <p className="text-xs text-muted">Where it is decides how far away it’s shown as, here and on other servers if you share it.</p>
        </div>
        <div className="space-y-1">
          <label htmlFor={ids.link} className="block">
            A link, if there is one
          </label>
          <input
            id={ids.link}
            type="url"
            value={link}
            onChange={(e) => setLink(e.target.value)}
            placeholder="https://…"
            className={`w-full ${fieldClass}`}
          />
        </div>
        <div className="flex items-start gap-3 border-t border-border pt-3">
          <Switch on={share} onChange={setShared} labelledBy={ids.share} />
          <span>
            <span id={ids.share} className="block font-medium">
              Share it with other servers
            </span>
            <span className="block text-muted">
              People on other Humpback servers who listen to these artists, near enough to go, are shown it. Who’s playing, when and where
              goes out; nothing about you does.
            </span>
          </span>
        </div>
        {failed && <Notice tone="error">{errorMessage(failed)}</Notice>}
        <div className="flex gap-2">
          <Button type="submit" variant="primary" disabled={!valid} busy={saving}>
            {show ? 'Save' : 'Add the gig'}
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
