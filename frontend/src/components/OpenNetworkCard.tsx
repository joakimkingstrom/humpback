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
  useSetStartingList,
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
  blocked: { name: 'Blocked', tone: 'danger', why: 'You blocked it. Nothing is asked of it or answered to it, and what it gave is gone.' },
}

/** How another server says it sees this one, as it said when last met. */
const SEES_US: Record<NonNullable<Schemas['OpenServerOut']['sees_us']>, string> = {
  new: 'hasn’t checked this server yet',
  checking: 'is checking this server’s answers',
  standing: 'gives this server standing',
  long_standing: 'has given this server standing for three months or more',
  doubted: 'doubts this server: an answer of its didn’t match lately',
  stopped: 'has stopped this server and answers it nothing',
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
  const starting = useSetStartingList()
  const [ask, asking] = useConfirm()
  const [address, setAddress] = useState('')
  const [listTyped, setList] = useState<string | null>(null)
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <Card title="humpback.network" className={className}>
      <div className="space-y-3 text-sm">
        <div className="flex items-center gap-6">
          <div className="min-w-0 flex-1 space-y-3">
            <SwitchRow
              label="Take part in humpback.network"
              help={`Humpback servers that find each other without being paired, so that what one has looked up the others needn’t. Your library is never shared this way, and nothing these servers say is believed without being checked. ${
                now.through_echo
                  ? 'Through the echo, servers nobody here has paired with know this one by its network key alone: never its address or name.'
                  : 'Taking part makes this server’s address and name known to servers nobody here has paired with.'
              } Turning it off keeps the servers it learnt of, for when it’s turned on again.`}
              on={now.on}
              onChange={(on) => set.mutate({ on })}
              disabled={set.isPending || (!now.on && !now.can)}
            />
            <SwitchRow
              label="Reached through the echo"
              help={`Other servers reach this one through the echo${now.echo ? ` (${now.echo})` : ''}, which passes on sealed messages it can’t read: they never learn this server’s address or name, and no port needs opening. Off: they reach it at its own address, which taking part then makes known, with its name.`}
              on={now.through_echo}
              onChange={(through_echo) => set.mutate({ through_echo })}
              disabled={set.isPending}
            />
          </div>
          {/* (Raised beside the title, where nothing's clickable; left out on a phone.) */}
          {logo && <NetworkLogo className="hidden shrink-0 place-items-center sm:-mt-12 sm:grid" />}
        </div>
        {now.on && now.echo_address && (
          <p className="text-muted">
            <Help text="Give it to the admin of another server that takes part, so theirs can find this one.">
              This server’s echo address
            </Help>
            : <code className="break-all">{now.echo_address}</code>
          </p>
        )}
        {now.trial && (
          <Notice tone="warn">
            This is a trial (OPEN_NETWORK_TRIAL is set): servers at private and http addresses may take part. Never leave it set on a real
            server.
          </Notice>
        )}
        {now.on && !now.container && (
          <Notice tone="warn">
            The network container isn’t running, so no other server is asked anything. Start it with{' '}
            <code>docker compose up -d network</code>.
          </Notice>
        )}
        {!now.can && !now.on && (
          <Notice>
            {now.through_echo
              ? 'Taking part through the echo needs an echo to connect to (ECHO_URL).'
              : 'Taking part at this server’s address needs an https address for it (APP_URL).'}
          </Notice>
        )}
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
              <Help text="What these servers have looked up is kept apart and used by nothing. A few of each one’s answers a day are checked against the source; a server has standing once fifty have matched over three weeks, and is stopped when they keep being wrong. One that’s only off by a spelling or an accent is put right and not held against it.">
                {now.known === 0
                  ? 'No servers known yet.'
                  : `${formatCount(now.known)} ${now.known === 1 ? 'server' : 'servers'} known, ${formatCount(now.servers.filter((s) => s.neighbour).length)} of them asked in turn every few minutes.`}
              </Help>
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <Help text="What this server sends to and takes from servers of humpback.network in a day, together. Past it, it asks nobody and tells the rest to try later.">
                Give these servers at most
              </Help>
              <Stepper
                label="Megabytes a day given to humpback.network"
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
              <Help text="Requests this server makes to these servers and answers for them, together, in a day. Past it, it asks nobody and tells the rest to try later.">
                ...and at most
              </Help>
              <Stepper
                label="Requests a day, asked and answered"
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
                  : '. None established yet: that takes five servers, each for a month.'}{' '}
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
                                body: 'Nothing more is asked of it or answered to it, and what it gave is taken out. You can unblock it again.',
                                yes: 'Block it',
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
                          ? `${formatCount(s.checked)} of its answers checked against the source: ${s.near === 0 ? 'all matched' : 'none wrong'}`
                          : `${formatCount(s.mismatches)} of its ${formatCount(s.checked)} answers checked against the source didn’t match`}
                        {s.near > 0 ? ` · ${formatCount(s.near)} slightly off (a spelling, an accent)` : ''}
                      </span>
                    )}
                    {s.stopped_at && s.problem && !s.blocked_at && (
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
                <span className="mb-1 block font-medium">
                  <Help text="A paired server that takes part is found by itself. To start from another, give its address, or its echo address (echo://…) if it takes part through the echo.">
                    A server that takes part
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
              <Tooltip content="Block the server at this address, met or not">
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
              <p className="text-muted">{`Looked up through the echo at the next round: ${now.waiting?.addresses?.join(', ')}`}</p>
            )}
            {now.waiting?.problem && <Notice tone="warn">{now.waiting.problem}</Notice>}
            {blockAddress.isError && <Notice tone="error">{errorMessage(blockAddress.error)}</Notice>}
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault()
                starting.mutate((listTyped ?? '').trim(), { onSuccess: () => setList(null) })
              }}
            >
              <label className="min-w-0 flex-1">
                <span className="mb-1 block font-medium">
                  <Help text="A file anyone can publish, listing servers that take part. It’s read once a day, only while this server has room for more neighbours and nobody else to ask. Leave it empty to read none.">
                    Starting list
                  </Help>
                </span>
                <input
                  value={listTyped ?? now.starting_list?.url ?? ''}
                  onChange={(e) => setList(e.target.value)}
                  maxLength={500}
                  placeholder="https://example.org/humpback-servers.json"
                  className={`w-full ${fieldClass}`}
                />
                {now.starting_list?.url && (
                  <span className="mt-1 block text-xs text-muted">
                    {now.starting_list.problem
                      ? now.starting_list.problem
                      : now.starting_list.read_at
                        ? `${formatCount(now.starting_list.servers)} ${now.starting_list.servers === 1 ? 'server' : 'servers'} listed, read ${formatRelative(now.starting_list.read_at)}`
                        : 'Not read yet: it is when there’s nobody else to ask.'}
                  </span>
                )}
              </label>
              <Button type="submit" busy={starting.isPending} disabled={listTyped === null}>
                Save
              </Button>
            </form>
            {starting.isError && <Notice tone="error">{errorMessage(starting.error)}</Notice>}
            {block.isError && <Notice tone="error">{errorMessage(block.error)}</Notice>}
          </>
        )}
      </div>
      {asking}
    </Card>
  )
}
