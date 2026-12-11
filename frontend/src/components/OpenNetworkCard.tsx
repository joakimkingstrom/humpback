import { useId, useState } from 'react'
import { errorMessage } from '../api/client'
import { useAddOpenServer, useOpenNetwork, useSetOpenNetwork } from '../api/federation'
import { formatCount, formatRelative } from '../format'
import { fieldClass } from './looks'
import { Switch } from './Switch'
import { Button, Card, Notice, Spinner } from './ui'

/**
 * Taking part in the open network: Humpback servers that find each other without their
 * admins pairing them. Off until an admin turns it on (here, or when Get started asks). So
 * far it's only who is there: nothing is shared with these servers and nothing they say is
 * believed.
 */
export function OpenNetworkCard({ className = '' }: { className?: string }) {
  const found = useOpenNetwork()
  const set = useSetOpenNetwork()
  const add = useAddOpenServer()
  const label = useId()
  const [address, setAddress] = useState('')
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <Card title="The open network" className={className}>
      <div className="space-y-3 text-sm">
        <div className="flex items-start gap-3">
          <Switch on={now.on} onChange={(on) => set.mutate(on)} labelledBy={label} disabled={set.isPending || (!now.on && !now.can)} />
          <span>
            <span id={label} className="block font-medium">
              Take part in the open network
            </span>
            <span className="block text-muted">
              Humpback servers that find each other without being paired, so that what one has looked up the others needn’t. Your library is
              never shared this way, and nothing these servers say is believed without being checked.
            </span>
          </span>
        </div>
        <p className="text-muted">
          Taking part makes this server’s address and name known to servers nobody here has paired with. Turning it off forgets the servers
          it learnt of.
        </p>
        {!now.can && !now.on && <Notice>Taking part needs an https address for this server (APP_URL).</Notice>}
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
        {now.on && (
          <>
            <p className="text-muted">
              {now.known === 0
                ? 'No servers known yet. A paired server that takes part is found by itself; or give the address of one that does.'
                : `${formatCount(now.known)} ${now.known === 1 ? 'server' : 'servers'} known, ${formatCount(now.servers.length)} of them asked in turn every few minutes.`}
            </p>
            {now.servers.length > 0 && (
              <ul className="divide-y divide-border">
                {now.servers.map((s) => (
                  <li key={s.key_id} className="py-2">
                    <span className="block font-medium">{s.name}</span>
                    <span className="block break-all text-xs text-muted">
                      {s.address}
                      {s.last_reached_at ? ` · reached ${formatRelative(s.last_reached_at)}` : ' · not reached yet'}
                      {s.silent > 0 ? ` · hasn’t answered ${formatCount(s.silent)} ${s.silent === 1 ? 'time' : 'times'}` : ''}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault()
                if (address.trim()) add.mutate(address.trim(), { onSuccess: () => setAddress('') })
              }}
            >
              <label className="min-w-0 flex-1">
                <span className="mb-1 block font-medium">A server that takes part</span>
                <input
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  maxLength={500}
                  placeholder="https://music.example.org"
                  className={`w-full ${fieldClass}`}
                />
              </label>
              <Button type="submit" busy={add.isPending}>
                Add
              </Button>
            </form>
            {add.isError && <Notice tone="error">{errorMessage(add.error)}</Notice>}
          </>
        )}
      </div>
    </Card>
  )
}
