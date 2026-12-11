import { useId, useState } from 'react'
import { errorMessage } from '../api/client'
import { useAddOpenServer, useForgetOpenServers, useOpenNetwork, useSetOpenBudget, useSetOpenNetwork } from '../api/federation'
import { formatCount, formatRelative } from '../format'
import { useConfirm } from './Confirm'
import { Stepper } from './controls'
import { fieldClass } from './looks'
import { Switch } from './Switch'
import { Tooltip } from './Tooltip'
import { Badge, Button, Card, Notice, Spinner } from './ui'
import type { Schemas } from '../api/client'

/** How far this server trusts another, from what it has itself seen of it: its name, its
 * look, and why. (This server's own view: the network has no rank for all.) */
const STATUS: Record<
  Schemas['OpenServerOut']['status'],
  { name: string; tone: 'muted' | 'accent' | 'ok' | 'warn' | 'danger'; why: string }
> = {
  new: { name: 'New', tone: 'muted', why: 'None of its answers has been checked against the source yet.' },
  checking: {
    name: 'Being checked',
    tone: 'accent',
    why: 'Some of its answers have been checked. Standing takes fifty that matched, over three weeks.',
  },
  standing: { name: 'Has standing', tone: 'ok', why: 'Fifty of its answers matched the source, over three weeks or more.' },
  long_standing: { name: 'Long-standing', tone: 'ok', why: 'It has had standing here for three months or more.' },
  doubted: { name: 'Doubted', tone: 'warn', why: 'An answer of its didn’t match the source in the last two weeks.' },
  stopped: { name: 'Stopped', tone: 'danger', why: 'Its answers kept being wrong. Nothing more is asked of it.' },
}

/**
 * Taking part in the open network: Humpback servers that find each other without their
 * admins pairing them. Off until an admin turns it on (here, or when Get started asks). So
 * far it's only who is there: nothing is shared with these servers and nothing they say is
 * believed. Turning it off keeps the servers it learnt of, for turning it on again;
 * forgetting them is a button of its own.
 */
export function OpenNetworkCard({ className = '' }: { className?: string }) {
  const found = useOpenNetwork()
  const set = useSetOpenNetwork()
  const add = useAddOpenServer()
  const forget = useForgetOpenServers()
  const budget = useSetOpenBudget()
  const [ask, asking] = useConfirm()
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
          Taking part makes this server’s address and name known to servers nobody here has paired with. Turning it off keeps the servers it
          learnt of, for when it’s turned on again.
        </p>
        {now.trial && (
          <Notice tone="warn">
            This is a trial (OPEN_NETWORK_TRIAL is set): servers at private and http addresses may take part. Never leave it set on a real
            server.
          </Notice>
        )}
        {!now.can && !now.on && <Notice>Taking part needs an https address for this server (APP_URL).</Notice>}
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
        {!now.on && now.known > 0 && (
          <div className="flex flex-wrap items-center gap-3">
            <p className="min-w-0 flex-1 text-muted">
              {`${formatCount(now.known)} ${now.known === 1 ? 'server' : 'servers'} remembered from when this was on. Nothing is asked of them while it’s off.`}
            </p>
            <Button
              busy={forget.isPending}
              onClick={() =>
                ask({
                  title: now.known === 1 ? 'Forget the server?' : `Forget the ${formatCount(now.known)} servers?`,
                  body: 'Taking part again then starts from nothing: from a paired server that takes part, or an address you give.',
                  yes: 'Forget them',
                  danger: true,
                  then: () => forget.mutate(undefined),
                })
              }
            >
              Forget them
            </Button>
          </div>
        )}
        {forget.isError && <Notice tone="error">{errorMessage(forget.error)}</Notice>}
        {now.on && (
          <>
            <p className="text-muted">
              {now.known === 0
                ? 'No servers known yet. A paired server that takes part is found by itself; or give the address of one that does.'
                : `${formatCount(now.known)} ${now.known === 1 ? 'server' : 'servers'} known, ${formatCount(now.servers.filter((s) => s.neighbour).length)} of them asked in turn every few minutes.`}
            </p>
            <p className="text-muted">
              What these servers have looked up is kept apart and used by nothing. A few of each one’s answers a day are checked against the
              source; a server has standing once fifty have matched over three weeks, and is stopped when they keep being wrong. One that’s
              only off by a spelling or an accent is put right and not held against it.
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <span>Give these servers at most</span>
              <Stepper
                label="Megabytes a day given to the open network"
                value={now.mb_a_day}
                min={0}
                max={100000}
                onChange={(value) => Number.isFinite(value) && value !== now.mb_a_day && budget.mutate(Math.round(value))}
              />
              <span className="min-w-0 flex-1">
                MB a day{' '}
                <span className="text-muted">
                  ({formatCount(Math.round(now.used_mb))} so far today). Past it they’re asked to try later.
                </span>
              </span>
            </div>
            {budget.isError && <Notice tone="error">{errorMessage(budget.error)}</Notice>}
            {now.agreed > 0 && (
              <p className="text-muted">
                {`${formatCount(now.agreed)} ${now.agreed === 1 ? 'answer' : 'answers'} agreed on by three servers with standing`}
                {now.established > 0
                  ? `, ${formatCount(now.established)} of them established: five servers, each for a month.`
                  : '. None established yet: that takes five servers, each for a month.'}{' '}
                What’s done with them is under Metadata → Ingest.
              </p>
            )}
            {now.servers.length > 0 && (
              <ul className="divide-y divide-border">
                {now.servers.map((s) => (
                  <li key={s.key_id} className="py-2">
                    <span className="block font-medium">
                      {s.name}
                      <Tooltip content={STATUS[s.status].why} className="ml-2 inline-block align-middle">
                        <Badge tone={STATUS[s.status].tone}>{STATUS[s.status].name}</Badge>
                      </Tooltip>
                    </span>
                    <span className="block break-all text-xs text-muted">
                      {s.address}
                      {s.last_reached_at ? ` · reached ${formatRelative(s.last_reached_at)}` : ' · not reached yet'}
                      {s.silent > 0 ? ` · hasn’t answered ${formatCount(s.silent)} ${s.silent === 1 ? 'time' : 'times'}` : ''}
                    </span>
                    {s.checked > 0 && (
                      <span className="block text-xs text-muted">
                        {s.mismatches === 0
                          ? `${formatCount(s.checked)} of its answers checked against the source: ${s.near === 0 ? 'all matched' : 'none wrong'}`
                          : `${formatCount(s.mismatches)} of its ${formatCount(s.checked)} answers checked against the source didn’t match`}
                        {s.near > 0 ? ` · ${formatCount(s.near)} slightly off (a spelling, an accent)` : ''}
                      </span>
                    )}
                    {s.stopped_at && s.problem && (
                      <span className="block text-xs text-muted">{s.problem} Nothing more is asked of it.</span>
                    )}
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
      {asking}
    </Card>
  )
}
