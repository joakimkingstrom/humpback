import { useState } from 'react'
import { errorMessage } from '../api/client'
import { useHomeAddress, useSetHomeAddress } from '../api/hooks'
import { formatRelative } from '../format'
import { fieldClass } from './looks'
import { Button, Card, Notice, Spinner } from './ui'

/**
 * Settings → Services → Other (admins): where this server is, so plays at home are placed on
 * the listens map. Its public address is looked up once a day, or set by hand.
 */
export function HomeAddressCard() {
  const found = useHomeAddress()
  const set = useSetHomeAddress()
  const [address, setAddress] = useState('')
  if (found.isError) return null // (not an admin, or no library of its own)
  const now = found.data
  return (
    <Card
      title="Where this server is"
      help="Scrobbles at home are placed on the map where this server is. Its public address is looked up once a day at ipify.org. If that gives the wrong place, for example behind a VPN, enter the address yourself."
    >
      <div className="space-y-3 text-sm">
        {found.isPending ? (
          <Spinner small />
        ) : now?.address ? (
          <p>
            {now.place ?? 'A place the IP database doesn’t know'} <span className="text-muted">· {now.address}</span>
            <br />
            <span className="text-xs text-muted">
              {now.manual ? 'Set by hand' : now.looked_up_at ? `Looked up ${formatRelative(now.looked_up_at)}` : 'Looked up'}
            </span>
          </p>
        ) : (
          <p className="text-muted">Not known yet: it’s looked up within the hour.</p>
        )}
        <form
          className="flex flex-wrap gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (address.trim()) set.mutate(address.trim(), { onSuccess: () => setAddress('') })
          }}
        >
          <input
            aria-label="Public IP address"
            className={`${fieldClass} min-w-0 flex-1 font-mono`}
            placeholder="Public IP address"
            value={address}
            onChange={(e) => setAddress(e.target.value)}
          />
          <Button type="submit" busy={set.isPending} disabled={!address.trim()}>
            Save
          </Button>
          {now?.manual && (
            <Button variant="ghost" onClick={() => set.mutate(null)}>
              Look it up instead
            </Button>
          )}
        </form>
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
