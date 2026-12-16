import { useState } from 'react'
import { errorMessage } from '../api/client'
import {
  useAddOpenServer,
  useBlockOpenAddress,
  useBlockOpenServer,
  useForgetOpenServers,
  useOpenNetwork,
  useSetOpenBudget,
  useSetOpenNetwork,
} from '../api/federation'
import { formatCount, formatRelative } from '../format'
import { useConfirm } from './Confirm'
import { Stepper } from './controls'
import { fieldClass, iconButton } from './looks'
import { NetworkLogo } from './NetworkLogo'
import { SwitchRow } from './Switch'
import { Tooltip } from './Tooltip'
import { Badge, Button, Card, Help, Notice, Spinner } from './ui'
import type { Schemas } from '../api/client'

/** How far this server trusts another, from what it has itself seen of it: its name, its
 * look, and why. (This server's own view: the network has no rank for all.) */
const STATUS: Record<
  Schemas['OpenServerOut']['status'],
  { name: string; tone: 'muted' | 'accent' | 'ok' | 'warn' | 'danger'; why: string }
> = {
  new: { name: 'New', tone: 'muted', why: 'No answers checked against the source yet.' },
  checking: {
    name: 'Being checked',
    tone: 'accent',
    why: 'Some answers checked. Standing needs 50 matches over three weeks.',
  },
  standing: { name: 'Has standing', tone: 'ok', why: '50 answers matched the source, over three weeks or more.' },
  long_standing: { name: 'Long-standing', tone: 'ok', why: 'Had standing here for three months or more.' },
  doubted: { name: 'Doubted', tone: 'warn', why: 'An answer didn’t match the source in the last two weeks.' },
  stopped: { name: 'Stopped', tone: 'danger', why: 'Answers kept being wrong. No more requests are sent.' },
  blocked: { name: 'Blocked', tone: 'danger', why: 'Blocked. No requests are sent or answered, and everything shared is removed.' },
}

/** How another server says it sees this one, as it said when last met. */
const SEES_US: Record<NonNullable<Schemas['OpenServerOut']['sees_us']>, string> = {
  new: 'hasn’t checked this server yet',
  checking: 'is checking this server’s answers',
  standing: 'gives this server standing',
  long_standing: 'has given this server standing for three months or more',
  doubted: 'doubts this server: an answer didn’t match recently',
  stopped: 'has stopped this server and doesn’t answer requests from here',
}

/** A circle with a line through it: block (or, crossed out again, unblock). */
function BlockIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden>
      <circle cx="12" cy="12" r="9" />
      <path d="M5.6 5.6l12.8 12.8" />
    </svg>
  )
}

function UnblockIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden>
      <circle cx="12" cy="12" r="9" />
      <path d="M8 12l3 3 5-6" />
    </svg>
  )
}

/**
 * Taking part in humpback.network: Humpback servers that find each other without their
 * admins pairing them. Off until an admin turns it on (here, or when Get started asks). So
 * far it's only who is there: nothing is shared with these servers and nothing they say is
 * believed. Turning it off keeps the servers it learnt of, for turning it on again;
 * forgetting them is a button of its own.
 */
export function OpenNetworkCard({ className = '', logo = false }: { className?: string; logo?: boolean }) {
  const found = useOpenNetwork()
  const set = useSetOpenNetwork()
  const add = useAddOpenServer()
  const forget = useForgetOpenServers()
  const budget = useSetOpenBudget()
  const block = useBlockOpenServer()
  const blockAddress = useBlockOpenAddress()
  const [ask, asking] = useConfirm()
  const [address, setAddress] = useState('')
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <Card title="humpback.network" className={className}>
      <div className="space-y-3 text-sm">
        <div className="flex items-center gap-6">
          <div className="min-w-0 flex-1 space-y-3">
            <SwitchRow
              label="Join humpback.network"
              help={
                'humpback.network lets Humpback servers work together to improve your music experience, either paired directly or through buoys.\n\nNo personal data is ever shared, and you’re always in control of what you share.'
              }
              on={now.on}
              onChange={(on) => set.mutate({ on })}
              disabled={set.isPending || (!now.on && !now.can)}
            />
            <SwitchRow
              label="Reached through the buoy"
              help={`Other servers reach this one through the buoy${now.buoy ? ` (${now.buoy})` : ''}, which passes on encrypted messages it can’t read. Neither the buoys nor other servers on the network learn this server’s address or name, and no port needs opening.\n\nSwitched off, other servers reach this one at its own address, so they learn the address and name.`}
              on={now.through_buoy}
              onChange={(through_buoy) => set.mutate({ through_buoy })}
              disabled={set.isPending}
            />
          </div>
          {/* (Raised beside the title, where nothing's clickable; left out on a phone.) */}
          {logo && <NetworkLogo className="hidden shrink-0 place-items-center sm:-mt-12 sm:grid" />}
        </div>
        {now.on && now.buoy_address && (
          <p className="text-muted">
            <Help text="Share it with the admin of another server on the network, so their server can find this one.">
              This server’s buoy address
            </Help>
            : <code className="break-all">{now.buoy_address}</code>
          </p>
        )}
        {now.trial && (
          <Notice tone="warn">
            Trial mode (OPEN_NETWORK_TRIAL is set): servers at private and http addresses can join. Never set this on a real server.
          </Notice>
        )}
        {now.on && !now.container && (
          <Notice tone="warn">
            The echo container isn’t running, so no requests are sent to other servers. Start it with <code>docker compose up -d echo</code>
            .
          </Notice>
        )}
        {!now.can && !now.on && (
          <Notice>
            {now.through_buoy
              ? 'Joining through a buoy needs a buoy to connect to (BUOY_URL).'
              : 'Joining at this server’s own address needs an https address (APP_URL).'}
          </Notice>
        )}
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
        {!now.on && now.known > 0 && (
          <div className="flex flex-wrap items-center gap-3">
            <p className="min-w-0 flex-1 text-muted">
              {`${formatCount(now.known)} ${now.known === 1 ? 'server' : 'servers'} remembered from when this was on. No requests are sent while it’s off.`}
            </p>
            <Button
              busy={forget.isPending}
              onClick={() =>
                ask({
                  title: now.known === 1 ? 'Forget the server?' : `Forget the ${formatCount(now.known)} servers?`,
                  body: 'Joining again then starts from scratch: through a paired server on the network, the buoy’s introductions, or an address you enter.',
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
              <Help text="What these servers have looked up is kept separate and isn’t used. A few of each server’s answers a day are checked against the source. A server earns standing once 50 have matched over three weeks, and is stopped if they keep being wrong. An answer that’s only off by a spelling or an accent is corrected and not held against the server.">
                {now.known === 0
                  ? 'No servers known yet.'
                  : `${formatCount(now.known)} ${now.known === 1 ? 'server' : 'servers'} known, ${formatCount(now.servers.filter((s) => s.neighbour).length)} of them contacted in turn every few minutes.`}
              </Help>
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <Help text="Data sent to and received from humpback.network servers per day, combined. Past this limit, no requests are sent, and other servers are asked to try later.">
                Use at most
              </Help>
              <Stepper
                label="Megabytes per day for humpback.network"
                value={now.mb_a_day}
                min={0}
                max={100000}
                onChange={(value) => Number.isFinite(value) && value !== now.mb_a_day && budget.mutate({ mb_a_day: Math.round(value) })}
              />
              <span className="min-w-0 flex-1">
                MB a day <span className="text-muted">({formatCount(Math.round(now.used_mb))} so far today)</span>
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <Help text="Requests sent to these servers and answered for them per day, combined. Past this limit, no requests are sent, and other servers are asked to try later.">
                …and at most
              </Help>
              <Stepper
                label="Requests per day, sent and answered"
                value={now.requests_a_day}
                min={0}
                max={1000000}
                onChange={(value) =>
                  Number.isFinite(value) && value !== now.requests_a_day && budget.mutate({ requests_a_day: Math.round(value) })
                }
              />
              <span className="min-w-0 flex-1">
                requests a day <span className="text-muted">({formatCount(now.used_requests)} so far today)</span>
              </span>
            </div>
            {budget.isError && <Notice tone="error">{errorMessage(budget.error)}</Notice>}
            {now.agreed > 0 && (
              <p className="text-muted">
                {`${formatCount(now.agreed)} ${now.agreed === 1 ? 'answer' : 'answers'} agreed on by three servers with standing`}
                {now.established > 0
                  ? `, ${formatCount(now.established)} of them established: five servers, each for a month.`
                  : '. None established yet: that needs five servers, each for a month.'}{' '}
                What’s done with them is under Metadata → Ingest.
              </p>
            )}
            {now.servers.length > 0 && (
              <ul className="divide-y divide-border">
                {now.servers.map((s) => (
                  <li key={s.key_id} className="py-2">
                    <span className="flex items-center gap-2 font-medium">
                      <span className="min-w-0 flex-1">
                        {s.name}
                        <Tooltip content={STATUS[s.status].why} className="ml-2 inline-block align-middle">
                          <Badge tone={STATUS[s.status].tone}>{STATUS[s.status].name}</Badge>
                        </Tooltip>
                      </span>
                      {s.blocked_at ? (
                        <Tooltip content="Unblock this server">
                          <button
                            type="button"
                            aria-label={`Unblock ${s.name}`}
                            className={iconButton}
                            disabled={block.isPending}
                            onClick={() => block.mutate({ keyId: s.key_id, blocked: false })}
                          >
                            <UnblockIcon />
                          </button>
                        </Tooltip>
                      ) : (
                        <Tooltip content="Block this server">
                          <button
                            type="button"
                            aria-label={`Block ${s.name}`}
                            className={iconButton}
                            disabled={block.isPending}
                            onClick={() =>
                              ask({
                                title: `Block ${s.name}?`,
                                body: 'No more requests are sent or answered, and everything shared is removed. You can unblock later.',
                                yes: 'Block',
                                danger: true,
                                then: () => block.mutate({ keyId: s.key_id, blocked: true }),
                              })
                            }
                          >
                            <BlockIcon />
                          </button>
                        </Tooltip>
                      )}
                    </span>
                    <span className="block break-all text-xs text-muted">
                      {s.address}
                      {s.last_reached_at ? ` · reached ${formatRelative(s.last_reached_at)}` : ' · not reached yet'}
                      {s.silent > 0 ? ` · hasn’t answered ${formatCount(s.silent)} ${s.silent === 1 ? 'time' : 'times'}` : ''}
                    </span>
                    {s.sees_us && (
                      <span className={`block text-xs ${s.sees_us === 'stopped' || s.sees_us === 'doubted' ? 'text-warn' : 'text-muted'}`}>
                        {`It ${SEES_US[s.sees_us]}`}
                        {s.sees_us_at ? ` (said ${formatRelative(s.sees_us_at)})` : ''}
                      </span>
                    )}
                    {s.checked > 0 && (
                      <span className="block text-xs text-muted">
                        {s.mismatches === 0
                          ? `${formatCount(s.checked)} answers checked against the source: ${s.near === 0 ? 'all matched' : 'none wrong'}`
                          : `${formatCount(s.mismatches)} of ${formatCount(s.checked)} answers checked against the source didn’t match`}
                        {s.near > 0 ? ` · ${formatCount(s.near)} slightly off (a spelling, an accent)` : ''}
                      </span>
                    )}
                    {s.stopped_at && s.problem && !s.blocked_at && (
                      <span className="block text-xs text-muted">{s.problem} No more requests are sent.</span>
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
                <span className="mb-1 block font-medium">
                  <Help text="Paired servers on the network are found automatically, and the buoy introduces others while there’s room for more neighbours. To add a server yourself, enter its address, or its buoy address (buoy://…) if it joins through a buoy.">
                    A server on the network
                  </Help>
                </span>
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
              <Tooltip content="Block the server at this address, even if not yet contacted">
                <Button
                  variant="ghost"
                  busy={blockAddress.isPending}
                  disabled={!address.trim()}
                  onClick={() => blockAddress.mutate(address.trim(), { onSuccess: () => setAddress('') })}
                >
                  Block
                </Button>
              </Tooltip>
            </form>
            {add.isError && <Notice tone="error">{errorMessage(add.error)}</Notice>}
            {(now.waiting?.addresses?.length ?? 0) > 0 && (
              <p className="text-muted">{`Added in the next round: ${now.waiting?.addresses?.join(', ')}`}</p>
            )}
            {(now.waiting?.blocks?.length ?? 0) > 0 && (
              <p className="text-muted">{`Blocked in the next round: ${now.waiting?.blocks?.join(', ')}`}</p>
            )}
            {now.waiting?.problem && <Notice tone="warn">{now.waiting.problem}</Notice>}
            {blockAddress.isError && <Notice tone="error">{errorMessage(blockAddress.error)}</Notice>}
            {block.isError && <Notice tone="error">{errorMessage(block.error)}</Notice>}
          </>
        )}
      </div>
      {asking}
    </Card>
  )
}
