import networkLogoDark from '../assets/network/humpback-network-oneline-dark.svg?url'
import networkLogoLight from '../assets/network/humpback-network-oneline-light.svg?url'
import { useState } from 'react'
import { errorMessage } from '../api/client'
import {
  useChangeKey,
  useEndPairing,
  useFederation,
  useLimitPairing,
  useMakePeerInvite,
  usePairWith,
  useRemovePeerInvite,
  useRenameServer,
  useSayHello,
  useSharedWith,
  useShareWith,
  useStopSharing,
  type Peer,
} from '../api/federation'
import { useConfirm } from '../components/Confirm'
import { fieldClass, cardGrid } from '../components/looks'
import { NetworkFiguresCard } from '../components/NetworkFiguresCard'
import { NetworkMapCard } from '../components/NetworkMapCard'
import { OpenAnalysisCard } from '../components/OpenAnalysisCard'
import { OpenSaidCard } from '../components/OpenSaidCard'
import { OpenTextsCard } from '../components/OpenTextsCard'
import { SharedGigsCard } from '../components/SharedGigsCard'
import { OpenNetworkCard } from '../components/OpenNetworkCard'
import { ToCopy } from '../components/ToCopy'
import { Tooltip } from '../components/Tooltip'
import { Badge, Button, Card, Help, Notice, Spinner } from '../components/ui'
import { formatBytes, formatCount, formatRelative, formatTime } from '../format'

/** A key's id in fours, to read out or compare by eye. */
const inFours = (id: string) => id.match(/.{1,4}/g)?.join(' ') ?? id

/** This server as others see it: its name, its address and its key. */
function ThisServer({ name, address, keyId, reachable }: { name: string; address: string; keyId: string; reachable: boolean }) {
  const rename = useRenameServer()
  const change = useChangeKey()
  const [ask, asking] = useConfirm()
  const [typed, setTyped] = useState<string | null>(null)
  const shown = typed ?? name
  return (
    <Card title="This humpback" className="lg:col-span-2">
      <div className="space-y-3 text-sm">
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (shown.trim()) rename.mutate(shown.trim(), { onSuccess: () => setTyped(null) })
          }}
        >
          <label className="min-w-0 flex-1">
            <span className="mb-1 block font-medium">
              <Help text="The name other servers show for this one. Its address and key are how they know it.">
                What other servers call it
              </Help>
            </span>
            <input value={shown} onChange={(e) => setTyped(e.target.value)} maxLength={120} className={`w-full ${fieldClass}`} />
          </label>
          <Button type="submit" busy={rename.isPending} disabled={!shown.trim() || shown.trim() === name}>
            Save
          </Button>
        </form>
        <dl className="space-y-1 text-muted">
          <div className="flex flex-wrap gap-2">
            <dt className="w-16 shrink-0">Address</dt>
            <dd className="min-w-0 break-all text-text">{address}</dd>
          </div>
          <div className="flex items-baseline gap-2">
            <dt className="w-16 shrink-0">Key</dt>
            <dd className="min-w-0 font-mono text-xs text-text">{inFours(keyId)}</dd>
          </div>
        </dl>
        {!reachable && (
          <Notice tone="warn">
            This address isn’t https. A link made here only works for a server that can reach this address as it is (on the same network or
            tailnet). You can always use another server’s link instead: that needs only their address to be reachable.
          </Notice>
        )}
        <div className="border-t border-border pt-3">
          <Button
            busy={change.isPending}
            onClick={() =>
              ask({
                title: 'Change this server’s key?',
                body: 'For when the key may have got out. Paired servers are told, signed with the old key; one that can’t be reached now follows the change when it next checks.',
                yes: 'Change the key',
                then: () => change.mutate(),
              })
            }
          >
            Change the key
          </Button>
        </div>
        {change.data && (
          <Notice>
            The key is changed. {change.data.told.length > 0 && `Told: ${change.data.told.join(', ')}. `}
            {change.data.missed.length > 0 && `Couldn’t be reached: ${change.data.missed.join(', ')}.`}
          </Notice>
        )}
        {(rename.isError || change.isError) && <Notice tone="error">{errorMessage(rename.error ?? change.error)}</Notice>}
      </div>
      {asking}
    </Card>
  )
}

/** The two ways to pair: make a link for the other server, or use one it made. */
function Pair({ invites }: { invites: { id: number; note?: string | null; expires_at: string }[] }) {
  const make = useMakePeerInvite()
  const remove = useRemovePeerInvite()
  const pair = usePairWith()
  const [note, setNote] = useState('')
  const [link, setLink] = useState('')
  return (
    <Card title="Pair with another humpback" className="lg:col-span-2">
      <div className="space-y-4 text-sm">
        <p className="text-muted">
          Two Humpback servers know each other once their admins have paired them: one makes a link, the other uses it. A link works once,
          for a week. Send it however you like; nobody else can do anything with it but pair with this server.
        </p>
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            make.mutate(note.trim(), { onSuccess: () => setNote('') })
          }}
        >
          <label className="min-w-0 flex-1">
            <span className="mb-1 block font-medium">A link for (only you see this)</span>
            <input
              value={note}
              onChange={(e) => setNote(e.target.value)}
              maxLength={120}
              placeholder="Anna’s server"
              className={`w-full ${fieldClass}`}
            />
          </label>
          <Button type="submit" variant="primary" busy={make.isPending}>
            Create link
          </Button>
        </form>
        {make.data?.link && (
          <div className="space-y-2 rounded-lg border border-border bg-surface-2/60 p-3">
            <p className="text-muted">Shown only now: copy it and send it to the other server’s admin.</p>
            <ToCopy label="Link" value={make.data.link} />
          </div>
        )}
        {invites.length > 0 && (
          <ul className="divide-y divide-border">
            {invites.map((i) => (
              <li key={i.id} className="flex flex-wrap items-center gap-3 py-2">
                <span className="min-w-0 flex-1">
                  <span className="block font-medium">{i.note || 'A link'}</span>
                  <span className="block text-xs text-muted">Not used yet · works until {new Date(i.expires_at).toLocaleDateString()}</span>
                </span>
                <Button variant="ghost" busy={remove.isPending && remove.variables === i.id} onClick={() => remove.mutate(i.id)}>
                  Take back
                </Button>
              </li>
            ))}
          </ul>
        )}
        <form
          className="flex flex-wrap items-end gap-2 border-t border-border pt-4"
          onSubmit={(e) => {
            e.preventDefault()
            if (link.trim()) pair.mutate(link.trim(), { onSuccess: () => setLink('') })
          }}
        >
          <label className="min-w-0 flex-1">
            <span className="mb-1 block font-medium">A link from another server</span>
            <input
              value={link}
              onChange={(e) => setLink(e.target.value)}
              placeholder="https://…/pair/…"
              className={`w-full ${fieldClass}`}
            />
          </label>
          <Button type="submit" busy={pair.isPending} disabled={!link.trim()}>
            Pair
          </Button>
        </form>
        {pair.data && <Notice>Paired with {pair.data.name}.</Notice>}
        {(make.isError || remove.isError || pair.isError) && (
          <Notice tone="error">{errorMessage(make.error ?? remove.error ?? pair.error)}</Notice>
        )}
      </div>
    </Card>
  )
}

/** A whole number typed into a field, from 0 to `most` (null: not one). */
function wholeNumber(typed: string, most: number): number | null {
  const n = Number(typed)
  return typed.trim() !== '' && Number.isInteger(n) && n >= 0 && n <= most ? n : null
}

/** This server's library, shared with people at one paired server: who, what each has been
 * sent, and how much a day each may be. */
function Sharing({ peer, full }: { peer: Peer; full: boolean }) {
  const people = useSharedWith(peer.id)
  const share = useShareWith()
  const stop = useStopSharing()
  const limit = useLimitPairing()
  const [ask, asking] = useConfirm()
  const [person, setPerson] = useState('')
  const [perDay, setPerDay] = useState<string | null>(null)
  const typed = perDay ?? String(peer.stream_mb_per_day)
  const wanted = wholeNumber(typed, 1_000_000)
  const name = person.trim()
  return (
    <div className="space-y-2 rounded-lg border border-border bg-surface-2/40 p-3">
      <p className="font-medium">Share your library with people at {peer.name}</p>
      {people.data && people.data.length > 0 && (
        <ul className="divide-y divide-border">
          {people.data.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center gap-3 py-1.5">
              <span className="min-w-0 flex-1">
                <span className="block font-medium">{p.person}</span>
                <span className="block text-xs text-muted">
                  {p.last_used_at
                    ? `${formatBytes(p.bytes_today)} today · ${formatCount(p.tracks_sent)} ${p.tracks_sent === 1 ? 'track' : 'tracks'} in all · last played ${formatRelative(p.last_used_at)}`
                    : 'Hasn’t played anything yet'}
                </span>
              </span>
              <Button
                variant="ghost"
                size="sm"
                busy={stop.isPending && stop.variables?.grant === p.id}
                onClick={() =>
                  ask({
                    title: `Stop sharing with ${p.person}?`,
                    body: 'Your music leaves their library at once, and what they’re playing from here stops.',
                    yes: 'Stop sharing',
                    then: () => stop.mutate({ id: peer.id, grant: p.id }),
                  })
                }
              >
                Stop sharing
              </Button>
            </li>
          ))}
        </ul>
      )}
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (name) share.mutate({ id: peer.id, person: name }, { onSuccess: () => setPerson('') })
        }}
      >
        <label className="min-w-0 flex-1">
          <span className="mb-1 block text-muted">Their name at {peer.name} (what they sign in with there)</span>
          <input
            value={person}
            onChange={(e) => setPerson(e.target.value)}
            maxLength={255}
            placeholder="anna"
            aria-label={`Someone at ${peer.name} to share with`}
            className={`w-full ${fieldClass}`}
          />
        </label>
        <Button type="submit" busy={share.isPending} disabled={!name || /[\s@"\\]/.test(name) || full}>
          Share
        </Button>
      </form>
      <form
        className="flex flex-wrap items-center gap-2 text-muted"
        onSubmit={(e) => {
          e.preventDefault()
          if (wanted !== null) limit.mutate({ id: peer.id, mbPerDay: wanted }, { onSuccess: () => setPerDay(null) })
        }}
      >
        <label className="flex flex-wrap items-center gap-2">
          <span>Each may play at most</span>
          <input
            value={typed}
            onChange={(e) => setPerDay(e.target.value)}
            inputMode="numeric"
            aria-label={`Megabytes a day for each person at ${peer.name}`}
            className={`w-24 ${fieldClass}`}
          />
          <span>MB a day</span>
        </label>
        {wanted !== null && wanted !== peer.stream_mb_per_day && (
          <Button type="submit" size="sm" busy={limit.isPending}>
            Save
          </Button>
        )}
      </form>
      {(people.isError || share.isError || stop.isError || limit.isError) && (
        <Notice tone="error">{errorMessage(people.error ?? share.error ?? stop.error ?? limit.error)}</Notice>
      )}
      {asking}
    </div>
  )
}

function Paired({ peer, canShare, full }: { peer: Peer; canShare: boolean; full: boolean }) {
  const hello = useSayHello()
  const end = useEndPairing()
  const limit = useLimitPairing()
  const [ask, asking] = useConfirm()
  const [perHour, setPerHour] = useState<string | null>(null)
  const typed = perHour ?? String(peer.requests_per_hour)
  const wanted = wholeNumber(typed, 100_000)
  return (
    <li className="space-y-2 py-3 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-2 font-medium">
            {peer.name}
            <Badge>{peer.invited ? 'Used your link' : 'You used its link'}</Badge>
          </span>
          <span className="block break-all text-xs text-muted">{peer.address}</span>
          <span className="block text-xs text-muted">
            Paired {new Date(peer.created_at).toLocaleDateString()}
            {peer.last_heard_at ? ` · last heard from ${formatRelative(peer.last_heard_at)}` : ' · not heard from yet'}
            {peer.key_changed_at ? ` · its key changed ${formatRelative(peer.key_changed_at)}` : ''}
            {peer.reply_ms != null ? ` · answers in about ${formatCount(peer.reply_ms)} ms` : ''}
            {peer.busy_until ? ` · busy: left alone until ${formatTime(peer.busy_until)}` : ''}
          </span>
        </span>
        <Button busy={hello.isPending} onClick={() => hello.mutate(peer.id)}>
          Say hello
        </Button>
        <Button
          variant="ghost"
          className="text-danger"
          busy={end.isPending}
          onClick={() =>
            ask({
              title: `End the pairing with ${peer.name}?`,
              body: 'From that moment nothing it asks is answered here. It’s told, if it can be reached. Pairing again takes a new link.',
              yes: 'End the pairing',
              danger: true,
              then: () => end.mutate(peer.id),
            })
          }
        >
          End pairing
        </Button>
      </div>
      <form
        className="flex flex-wrap items-center gap-2 text-muted"
        onSubmit={(e) => {
          e.preventDefault()
          if (wanted !== null) limit.mutate({ id: peer.id, perHour: wanted }, { onSuccess: () => setPerHour(null) })
        }}
      >
        <label className="flex flex-wrap items-center gap-2">
          <span>Answers at most</span>
          <input
            value={typed}
            onChange={(e) => setPerHour(e.target.value)}
            inputMode="numeric"
            aria-label={`Requests an hour from ${peer.name}`}
            className={`w-24 ${fieldClass}`}
          />
          <span>requests an hour from it</span>
        </label>
        {wanted !== null && wanted !== peer.requests_per_hour && (
          <Button type="submit" size="sm" busy={limit.isPending}>
            Save
          </Button>
        )}
      </form>
      {canShare && <Sharing peer={peer} full={full} />}
      {hello.data && <Notice tone={hello.data.ok ? undefined : 'warn'}>{hello.data.detail}</Notice>}
      {(hello.isError || end.isError || limit.isError) && (
        <Notice tone="error">{errorMessage(hello.error ?? end.error ?? limit.error)}</Notice>
      )}
      {asking}
    </li>
  )
}

/** The network's own logo (three whales nose to tail), as its brand licence has it: unchanged. */
function NetworkLogo() {
  return (
    <div className="flex justify-center">
      <Tooltip content="Humpback servers working together. There’s no central service, and everything one server asks of another is signed.">
        <span tabIndex={0}>
          <img src={networkLogoDark} alt="Humpback network" className="logo-on-dark h-16 w-auto" />
          <img src={networkLogoLight} alt="Humpback network" className="logo-on-light h-16 w-auto" />
        </span>
      </Tooltip>
    </div>
  )
}

/**
 * Settings → humpback.network → General (admins): this server as others see it, the open
 * network and its figures.
 */
export function OtherServersPage() {
  const found = useFederation()
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <div className="space-y-4">
      <NetworkLogo />
      <div className={cardGrid}>
        <ThisServer name={now.name} address={now.address} keyId={now.key_id} reachable={now.reachable} />
        <OpenNetworkCard className="lg:col-span-2" />
        <NetworkFiguresCard className="lg:col-span-2" />
        <NetworkMapCard />
        <OpenAnalysisCard />
        <OpenSaidCard />
        <OpenTextsCard />
        <SharedGigsCard />
      </div>
    </div>
  )
}

/**
 * Settings → humpback.network → Sharing (admins): the Humpback servers this one is paired
 * with, and which of their people this server's library is shared with. Pairing is also
 * what passing metadata on goes by.
 */
export function SharingPage() {
  const found = useFederation()
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">
        Servers whose admins know each other: two servers are paired by their admins, one making a link and the other using it. Pairing by
        itself shares nothing.
      </p>
      {now.has_library && now.peers.length > 0 && (
        <Notice>
          Sharing your library is for people you know, with music that’s yours to share with them: named people only, {now.most_people} at
          most (now {now.shared_with}). They play it from this server, in their own Humpback; nothing is copied to theirs. You see how much
          each has played, and this server sees which tracks.
        </Notice>
      )}
      <div className={cardGrid}>
        <Pair invites={now.invites} />
        <Card title="Paired humpbacks" className="lg:col-span-2">
          {now.peers.length === 0 ? (
            <p className="text-sm text-muted">None yet.</p>
          ) : (
            <ul className="divide-y divide-border">
              {now.peers.map((peer) => (
                <Paired key={peer.id} peer={peer} canShare={now.has_library} full={now.shared_with >= now.most_people} />
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  )
}
