import { useState } from 'react'
import { errorMessage } from '../api/client'
import {
  useChangeKey,
  useEndPairing,
  useFederation,
  useLimitPairing,
  usePeerPeople,
  useMakePeerInvite,
  usePairWith,
  useRemovePeerInvite,
  useRenameServer,
  useSayHello,
  useSetExchange,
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
import { OpenPicturesCard } from '../components/OpenPicturesCard'
import { OpenSaidCard } from '../components/OpenSaidCard'
import { OpenTextsCard } from '../components/OpenTextsCard'
import { SharedGigsCard } from '../components/SharedGigsCard'
import { OpenNetworkCard } from '../components/OpenNetworkCard'
import { Select } from '../components/Select'
import { SwitchRow } from '../components/Switch'
import { ToCopy } from '../components/ToCopy'
import { Badge, Button, Card, Columns, FoldChevron, Help, Notice, Spinner } from '../components/ui'
import { useCardOpen } from '../components/cardOpen'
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
              <Help text="This server’s display name on the humpback.network.">Display name</Help>
            </span>
            <input value={shown} onChange={(e) => setTyped(e.target.value)} maxLength={120} className={`w-full ${fieldClass}`} />
          </label>
          <Button type="submit" busy={rename.isPending} disabled={!shown.trim() || shown.trim() === name}>
            Save
          </Button>
        </form>
        <div className="flex items-center gap-3">
          <dl className="min-w-0 flex-1 space-y-1 text-muted">
            <div className="flex flex-wrap gap-2">
              <dt className="w-16 shrink-0">Address</dt>
              <dd className="min-w-0 break-all text-text">{address}</dd>
            </div>
            <div className="flex items-baseline gap-2">
              <dt className="w-16 shrink-0">Key</dt>
              <dd className="min-w-0 font-mono text-xs text-text">{inFours(keyId)}</dd>
            </div>
          </dl>
          <Button
            className="shrink-0"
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
        {!reachable && (
          <Notice tone="warn">
            This address isn’t https. A link made here only works for a server that can reach this address as it is (on the same network or
            tailnet). You can always use another server’s link instead: that needs only their address to be reachable.
          </Notice>
        )}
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
    <Card
      help="Two Humpback servers know each other once their admins have paired them: one makes a link, the other uses it. A link works once, for a week. Send it however you like; nobody else can do anything with it but pair with this server."
      title="Pair with another humpback"
      className="lg:col-span-2"
    >
      <div className="space-y-4 text-sm">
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
  const theirs = usePeerPeople(peer.id)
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
        {theirs.data?.listed ? (
          // (It shows who's there: picked, not typed.)
          <div className="min-w-0 flex-1">
            <span className="mb-1 block text-muted">Someone at {peer.name}</span>
            <Select
              value={person}
              options={[
                { value: '', label: 'Choose someone' },
                ...theirs.data.people
                  .filter((name) => !people.data?.some((p) => p.person.toLowerCase() === name.toLowerCase()))
                  .map((name) => ({ value: name, label: name })),
              ]}
              onChange={setPerson}
              label={`Someone at ${peer.name} to share with`}
              className="w-full"
            />
          </div>
        ) : (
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
        )}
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

type Exchanged = NonNullable<Peer['exchange']>[number]

const tracks = (n: number) => `${formatCount(n)} ${n === 1 ? 'track' : 'tracks'}`

/** Each kind paired servers give each other, in words. */
const EXCHANGED: Record<
  Exchanged['kind'],
  {
    take: (name: string) => string
    takeHelp: string
    give: string
    giveHelp: string
    held: (n: number) => string
    offered?: (n: number) => string
    checked: string
    out: (name: string, n: number) => { title: string; body: string }
  }
> = {
  analysis: {
    take: (name) => `Take ${name}’s analysis`,
    takeHelp:
      'For recordings your library has that nothing has analysed yet: sounds like, radios, the dials and levelling work before your own analyser gets there, or with none at all. The other server learns which recordings those are. Your own analyser’s results take its place as it gets to the tracks, and what it gave is checked against them: when too much isn’t right, it’s all taken out.',
    give: 'Give it your analysis',
    giveHelp:
      'It may ask what your analyser worked out about recordings it has too: measurements, styles and the numbers tracks are compared by. Never the music, and only what was analysed here.',
    held: (n) => `${tracks(n)} ${n === 1 ? 'goes' : 'go'} by its analysis`,
    offered: (n) => `it has analysed ${formatCount(n)} recordings`,
    checked: 'checked against yours',
    out: (name, n) => ({
      title: `Stop taking ${name}’s analysis?`,
      body: `${tracks(n)} ${n === 1 ? 'has' : 'have'} no analysis again until your own analyser, or another server, gets to ${n === 1 ? 'it' : 'them'}.`,
    }),
  },
  said: {
    take: (name) => `Take ${name}’s similar artists, styles and moods`,
    takeHelp:
      'What no source can be asked about: the similar artists, styles and moods of artists and albums, and how popular tracks are. Used only where your library has none of its own, and never given on as yours. The other server learns which artists, albums and tracks those are. Turned off, what it filled in is taken out.',
    give: 'Give it your similar artists, styles and moods',
    giveHelp: 'It may ask for your library’s own similar artists, styles, moods and popularity: never what was filled in from elsewhere.',
    held: (n) => `${formatCount(n)} filled in from what it says`,
    offered: (n) => `it has ${formatCount(n)} to give`,
    checked: 'checked',
    out: (name, n) => ({
      title: `Stop taking what ${name} says?`,
      body: `What it filled in (${formatCount(n)}) is taken out, and filled in again only from what other servers say.`,
    }),
  },
  texts: {
    take: (name) => `Take ${name}’s biographies, reviews and ratings`,
    takeHelp:
      'What sources like Wikipedia have written about artists and albums, and how sources rate albums, where your library has none yet. Used before what humpback.network agrees on, and never given on as yours. The other server learns which artists and albums those are. A few texts an hour are held up against the source: when too many aren’t the same, all it gave is taken out.',
    give: 'Give it your biographies, reviews and ratings',
    giveHelp: 'It may ask for the texts and ratings your server looked up itself: never what came from elsewhere.',
    held: (n) => `${formatCount(n)} ${n === 1 ? 'text or rating' : 'texts and ratings'} from it`,
    offered: (n) => `it has ${formatCount(n)} to give`,
    checked: 'held up against the source',
    out: (name, n) => ({
      title: `Stop taking ${name}’s biographies, reviews and ratings?`,
      body: `What it gave (${formatCount(n)}) is taken out, until the sources are asked here or another server gives ${n === 1 ? 'it' : 'them'}.`,
    }),
  },
  dials: {
    take: (name) => `Take what ${name}’s listeners taught the dials`,
    takeHelp:
      'Which way soft to heavy and calm to energetic go, as its listeners taught them: a start for your dials while they have few answers of their own, and one more way to try once they have more, used only while nothing taught here does better. Used before what humpback.network agrees on. Asking tells it nothing about your library.',
    give: 'Give it what your listeners taught the dials',
    giveHelp:
      'It may ask which way each dial goes as your listeners taught it, once the dial agrees well enough with answers it wasn’t taught with. Never the answers themselves.',
    held: (n) => `${n === 1 ? '1 dial' : `${n} dials`} from it`,
    offered: (n) => `it has ${n === 1 ? '1 dial' : `${n} dials`} to give`,
    checked: 'checked',
    out: (name) => ({
      title: `Stop taking what ${name}’s listeners taught the dials?`,
      body: 'Your dials go by your own answers again, or by what humpback.network agrees on, from their next update.',
    }),
  },
  gigs: {
    take: (name) => `Take the gigs ${name}’s people share`,
    takeHelp:
      'Gigs the people of that server chose to share with other servers: who plays, when and where, nothing about them. Shown to the people here who choose to see gigs other servers shared, by artists they listen to and near them, which is worked out here. Asking tells it nothing about your library or your people.',
    give: 'Give it the gigs your people share',
    giveHelp:
      'The gigs your people chose to share with other servers, as one list this server signs: who plays, when and where, nothing about who shared them.',
    held: (n) => `${n === 1 ? '1 upcoming gig' : `${formatCount(n)} upcoming gigs`} from it`,
    offered: (n) => `it shares ${n === 1 ? '1 gig' : `${formatCount(n)} gigs`}`,
    checked: 'checked',
    out: (name) => ({
      title: `Stop taking the gigs ${name}’s people share?`,
      body: 'Its gigs aren’t shown here any more, from the next time people’s gigs are looked for.',
    }),
  },
  figures: {
    take: (name) => `Take ${name}’s figures and library shape`,
    takeHelp:
      'Its counts and the shape of its library, as it would give them on humpback.network: added up with your own in the figures, and compared with yours on the map of gaps in your library, both under General, even while this server isn’t on humpback.network. Never what its library holds, and asking tells it nothing about yours.',
    give: 'Give it your figures and library shape',
    giveHelp:
      'It may ask for your server’s counts and the shape of your library, as made for humpback.network: only what you let go out under General (Be counted, Give this library’s shape). Never what the library holds.',
    held: (n) => (n >= 2 ? 'both in use here' : n === 1 ? 'one of the two in use here' : 'not in use yet'),
    checked: 'checked',
    out: (name) => ({
      title: `Stop taking ${name}’s figures and library shape?`,
      body: 'Its counts come out of the figures, and its library’s shape out of the map, straight away.',
    }),
  },
  pictures: {
    take: (name) => `Count the artists’ pictures ${name}’s people chose`,
    takeHelp:
      'Which of fanart.tv’s header pictures and logos its people chose for artists your library has, and the part of a picture they showed. Each counts towards what’s popular: offered first when you choose, and what an artist gets where nobody here chose (Settings → Library → Folders → Pictures). Never replaces one chosen here. The other server learns which artists those are.',
    give: 'Give it the artists’ pictures your people chose',
    giveHelp:
      'It may ask which of fanart.tv’s header pictures and logos your people chose, and the part of a picture they showed: by fanart.tv’s numbers, never the pictures. Uploads and pictures found on the web stay here.',
    held: (n) => `${formatCount(n)} ${n === 1 ? 'artist' : 'artists'} counted from it`,
    offered: (n) => `it has chosen for ${formatCount(n)} ${n === 1 ? 'artist' : 'artists'}`,
    checked: 'checked',
    out: (name, n) => ({
      title: `Stop counting the pictures ${name}’s people chose?`,
      body: `Its choices for ${formatCount(n)} ${n === 1 ? 'artist' : 'artists'} aren’t counted any more; what’s popular is counted again without them.`,
    }),
  },
}

/** Each kind in a few words, for how a pairing is doing. */
const KIND_NAME: Record<Exchanged['kind'], string> = {
  analysis: 'analysis',
  said: 'similar artists, styles and moods',
  texts: 'biographies, reviews and ratings',
  dials: 'dials',
  gigs: 'gigs',
  figures: 'figures',
  pictures: 'artists’ pictures',
}

/** How taking from a paired server is doing, all kinds together, in a line: what went
 * wrong first, then what's still being copied, then whether it's all here. */
function pairingStatus(peer: Peer): { text: string; tone: 'ok' | 'busy' | 'warn' | 'error' | 'quiet' } {
  const kinds = peer.exchange ?? []
  const stopped = kinds.filter((kind) => kind.take && kind.stopped_at)
  if (stopped.length > 0)
    return { text: `Stopped taking its ${stopped.map((kind) => KIND_NAME[kind.kind]).join(', ')}: too much wasn’t right`, tone: 'error' }
  const taking = kinds.filter((kind) => kind.take && !kind.stopped_at)
  if (taking.length === 0) return { text: 'Takes nothing from it', tone: 'quiet' }
  const failing = taking.find((kind) => kind.problem)
  if (failing) return { text: `Couldn’t take its ${KIND_NAME[failing.kind]}: ${failing.problem}`, tone: 'warn' }
  const left = taking.reduce((sum, kind) => sum + (kind.to_ask ?? 0), 0)
  if (left > 0) return { text: `Copying what’s useful here: ${formatCount(left)} still to ask for`, tone: 'busy' }
  if (taking.some((kind) => !kind.looked_at)) return { text: 'Starts copying within the hour', tone: 'busy' }
  return { text: 'Up to date: all that’s useful here is copied', tone: 'ok' }
}

const STATUS_TONE = { ok: 'text-accent', busy: 'text-text', warn: 'text-warn', error: 'text-danger', quiet: 'text-muted' }

/** One kind between this server and a paired one: whether each gives the other its own, and
 * how what the other gave is used and has checked out here. */
function Exchange({ peer, now }: { peer: Peer; now: Exchanged }) {
  const set = useSetExchange()
  const [ask, asking] = useConfirm()
  const words = EXCHANGED[now.kind]
  const stopped = Boolean(now.stopped_at)
  const change = (body: { take?: boolean; give?: boolean }) => set.mutate({ id: peer.id, kind: now.kind, ...body })
  const take = (on: boolean) => {
    if (on || now.held === 0) change({ take: on })
    else ask({ ...words.out(peer.name, now.held), yes: 'Stop taking it', danger: true, then: () => change({ take: false }) })
  }
  let note: string | null = null
  if (stopped) note = `Stopped ${formatRelative(now.stopped_at!)}: nothing more is taken from it.`
  else if (now.take) {
    const parts = [words.held(now.held)]
    if (now.offered > 0 && words.offered) parts.push(words.offered(now.offered))
    if (now.checked > 0) parts.push(`${formatCount(now.checked)} ${words.checked}, ${formatCount(now.mismatches)} not right`)
    note = parts.join(' · ')
  }
  return (
    <div className="space-y-2 py-3">
      <SwitchRow
        label={words.take(peer.name)}
        help={words.takeHelp}
        note={note}
        on={now.take && !stopped}
        onChange={take}
        disabled={set.isPending}
      />
      <SwitchRow label={words.give} help={words.giveHelp} on={now.give} onChange={(on) => change({ give: on })} disabled={set.isPending} />
      {now.problem && <Notice tone={stopped ? 'error' : 'warn'}>{now.problem}</Notice>}
      {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      {asking}
    </div>
  )
}

/** What this server and a paired one give each other besides their libraries, kind by kind. */
function Exchanges({ peer }: { peer: Peer }) {
  const kinds = (peer.exchange ?? []).filter((kind) => kind.kind in EXCHANGED)
  if (kinds.length === 0) return null
  return (
    <div className="divide-y divide-border rounded-lg border border-border bg-surface-2/40 px-3">
      {kinds.map((now) => (
        <Exchange key={now.kind} peer={peer} now={now} />
      ))}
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
  // (Closed at first: what it gives and takes, and who it's shared with, open below.)
  const [open, toggle] = useCardOpen(`paired-${peer.id}`)
  const status = pairingStatus(peer)
  return (
    <li className="space-y-2 py-3 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-2 font-medium">
            <button type="button" aria-expanded={open} onClick={toggle} className="flex items-center gap-2 text-left hover:text-accent">
              <FoldChevron open={open} />
              {peer.name}
            </button>
            <Badge>{peer.invited ? 'Used your link' : 'You used its link'}</Badge>
          </span>
          <span className={`block text-xs font-medium ${STATUS_TONE[status.tone]}`}>{status.text}</span>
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
      {open && (
        <>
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
          <SwitchRow
            label="Show it who has an account here"
            help={`Lets ${peer.name} pick from the names your people sign in with, when it shares its library with them, instead of typing them. Off, it can still ask whether a name it was given is here, and nothing else.`}
            on={peer.shows_people ?? false}
            onChange={(on) => limit.mutate({ id: peer.id, showsPeople: on })}
            disabled={limit.isPending}
          />
          {canShare && <Exchanges peer={peer} />}
          {canShare && <Sharing peer={peer} full={full} />}
        </>
      )}
      {hello.data && <Notice tone={hello.data.ok ? undefined : 'warn'}>{hello.data.detail}</Notice>}
      {(hello.isError || end.isError || limit.isError) && (
        <Notice tone="error">{errorMessage(hello.error ?? end.error ?? limit.error)}</Notice>
      )}
      {asking}
    </li>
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
  // Figures go to a paired server or come from one: the figures and the map are worth showing,
  // and their switches decide what goes, also while this server isn't on the open network.
  const paired = now.peers.some((peer) =>
    (peer.exchange ?? []).some((kind) => kind.kind === 'figures' && (kind.give || (kind.take && !kind.stopped_at))),
  )
  return (
    <div className="space-y-4">
      <div className={cardGrid}>
        <ThisServer name={now.name} address={now.address} keyId={now.key_id} reachable={now.reachable} />
        <OpenNetworkCard className="lg:col-span-2" />
        <NetworkFiguresCard className="lg:col-span-2" paired={paired} />
      </div>
      <Columns
        left={
          <>
            <NetworkMapCard paired={paired} />
            <SharedGigsCard />
            <OpenTextsCard />
          </>
        }
        right={
          <>
            <OpenAnalysisCard />
            <OpenSaidCard />
            <OpenPicturesCard />
          </>
        }
      />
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
