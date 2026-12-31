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
  useSetAllExchanges,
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
import { Segmented } from '../components/Segmented'
import { Switch } from '../components/Switch'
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
              <Help text="This server’s display name on humpback.network. Don’t use the server’s URL or IP address.">Display name</Help>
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
                body: 'Use this if the key may have leaked. Paired servers are told, signed with the old key. Servers that can’t be reached now pick up the change next time they check.',
                yes: 'Rotate key',
                then: () => change.mutate(),
              })
            }
          >
            Rotate key
          </Button>
        </div>
        {!reachable && (
          <Notice tone="warn">
            This address isn’t https. A link created here only works for a server that can reach this address as it is (on the same network
            or tailnet). You can always use another server’s link instead, which only needs their address to be reachable.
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
      help="Two Humpback servers are paired when their admins connect them: one creates a link, the other uses it. A link works once, for a week. Send it however you like: nobody else can do anything with it except pair with this server."
      title="Pair with another Humpback"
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
            <span className="mb-1 block font-medium">
              <Help text="Only you see this.">Who it’s for</Help>
            </span>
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
            <p className="text-muted">Only shown now. Copy it and send it to the other server’s admin.</p>
            <ToCopy label="Link" value={make.data.link} />
          </div>
        )}
        {invites.length > 0 && (
          <ul className="divide-y divide-border">
            {invites.map((i) => (
              <li key={i.id} className="flex flex-wrap items-center gap-3 py-2">
                <span className="min-w-0 flex-1">
                  <span className="block font-medium">{i.note || 'A link'}</span>
                  <span className="block text-xs text-muted">Not used yet · valid until {new Date(i.expires_at).toLocaleDateString()}</span>
                </span>
                <Button variant="ghost" busy={remove.isPending && remove.variables === i.id} onClick={() => remove.mutate(i.id)}>
                  Revoke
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
  // (Who's there that it isn't shared with yet, when the server shows who's there.)
  const left = (theirs.data?.listed ? theirs.data.people : []).filter(
    (name) => !people.data?.some((p) => p.person.toLowerCase() === name.toLowerCase()),
  )
  // Everyone there has it (or no one's there): nobody to choose, and no empty list to open.
  const nobody = Boolean(theirs.data?.listed && people.data && left.length === 0)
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
                    body: 'Your music is removed from their library immediately, and anything they’re playing from here stops.',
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
      {nobody ? (
        <p className="text-muted">
          {people.data?.length ? `Shared with everyone at ${peer.name}.` : `No one at ${peer.name} to share with yet.`}
        </p>
      ) : (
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
                options={[{ value: '', label: 'Choose someone' }, ...left.map((name) => ({ value: name, label: name }))]}
                onChange={setPerson}
                label={`Someone at ${peer.name} to share with`}
                className="w-full"
              />
            </div>
          ) : (
            <label className="min-w-0 flex-1">
              <span className="mb-1 block text-muted">Their name at {peer.name} (their username on that server)</span>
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
      )}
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
    /** Its row in the table. */
    row: string
    /** How much it has on offer, in words. */
    amount: (n: number) => string
    take: (name: string) => string
    takeHelp: (name: string) => string
    give: string
    giveHelp: string
    held: (n: number, name: string) => string
    checked: string
    out: (name: string, n: number) => { title: string; body: string }
  }
> = {
  analysis: {
    row: 'Analysed tracks',
    amount: (n) => `${formatCount(n)} ${n === 1 ? 'recording' : 'recordings'}`,
    take: (name) => `Request ${name}’s analysis`,
    takeHelp: (name) =>
      `For recordings in your library that haven’t been analysed yet, so sounds like, radios, the dials, and levelling work before your own analyser gets there, or without one. ${name} learns which recordings they are. Your own analyser’s results replace them as it processes each track, and are checked against them. If too many don’t match, everything shared is removed.`,
    give: 'Share your analysis',
    giveHelp:
      'Shares what your analyser worked out about recordings both servers have: measurements, styles, and the numbers used to compare tracks. Never the music, and only what was analysed here.',
    held: (n, name) => `${tracks(n)} ${n === 1 ? 'uses' : 'use'} ${name}’s analysis`,
    checked: 'checked against yours',
    out: (name, n) => ({
      title: `Stop requesting ${name}’s analysis?`,
      body: `${tracks(n)} ${n === 1 ? 'has' : 'have'} no analysis until your own analyser, or another server, processes ${n === 1 ? 'it' : 'them'}.`,
    }),
  },
  said: {
    row: 'Similar artists, styles, and moods',
    amount: (n) => `${formatCount(n)} ${n === 1 ? 'artist' : 'artists'}`,
    take: (name) => `Request ${name}’s similar artists, styles, and moods`,
    takeHelp: (name) =>
      `Data that can’t be looked up anywhere: similar artists, the styles and moods of artists and albums, and track popularity. Only used where your library has none of its own, and never shared on as yours. ${name} learns which artists, albums, and tracks they are. When turned off, everything filled in is removed.`,
    give: 'Share your similar artists, styles, and moods',
    giveHelp: 'Shares your library’s own similar artists, styles, moods, and popularity: never what was filled in from elsewhere.',
    held: (n) => `${formatCount(n)} filled in`,
    checked: 'checked',
    out: (name, n) => ({
      title: `Stop requesting from ${name}?`,
      body: `Everything filled in (${formatCount(n)}) is removed, and only filled in again from other servers.`,
    }),
  },
  texts: {
    row: 'Biographies, reviews, and ratings',
    amount: (n) => `${formatCount(n)} ${n === 1 ? 'item' : 'items'}`,
    take: (name) => `Request ${name}’s biographies, reviews, and ratings`,
    takeHelp: (name) =>
      `What sources like Wikipedia have written about artists and albums, and how sources rate albums, where your library has none yet. Used before what humpback.network agrees on, and never shared on as yours. ${name} learns which artists and albums they are. A few texts per hour are checked against the source: if too many don’t match, everything shared is removed.`,
    give: 'Share your biographies, reviews, and ratings',
    giveHelp: 'Shares the texts and ratings this server looked up at the source: never what came from elsewhere.',
    held: (n) => `${formatCount(n)} ${n === 1 ? 'text or rating' : 'texts and ratings'} received`,
    checked: 'checked against the source',
    out: (name, n) => ({
      title: `Stop requesting ${name}’s biographies, reviews, and ratings?`,
      body: `Everything shared (${formatCount(n)}) is removed, until the sources are looked up here or another server shares ${n === 1 ? 'it' : 'them'}.`,
    }),
  },
  dials: {
    row: 'Taught dials',
    amount: (n) => (n === 1 ? '1 dial' : `${n} dials`),
    take: (name) => `Request ${name}’s taught dials`,
    takeHelp: (name) =>
      `How the soft-to-heavy and calm-to-energetic dials were taught by ${name}’s listeners. A starting point for your dials while they have few answers of their own, and an alternative later, used only while nothing taught here does better. Used before what humpback.network agrees on. Requesting reveals nothing about your library.`,
    give: 'Share your taught dials',
    giveHelp:
      'Shares how your listeners taught each dial, once the dial agrees well enough with answers it wasn’t trained on. Never the answers themselves.',
    held: (n) => `${n === 1 ? '1 dial' : `${n} dials`} received`,
    checked: 'checked',
    out: (name) => ({
      title: `Stop requesting ${name}’s taught dials?`,
      body: 'Your dials go back to your own answers, or what humpback.network agrees on, from their next update.',
    }),
  },
  gigs: {
    row: 'Gigs',
    amount: (n) => `${formatCount(n)} upcoming ${n === 1 ? 'gig' : 'gigs'}`,
    take: (name) => `Request ${name}’s gigs`,
    takeHelp: (name) =>
      `Gigs people on ${name} chose to share: who’s playing, when, and where, nothing about the people. Shown to people here who choose to see shared gigs, filtered by artists they listen to and their location, worked out on this server. Requesting reveals nothing about your library or your users.`,
    give: 'Share your gigs',
    giveHelp:
      'The gigs people here chose to share, as one list signed by this server: who’s playing, when, and where, nothing about who shared them.',
    held: (n) => `${n === 1 ? '1 upcoming gig' : `${formatCount(n)} upcoming gigs`} received`,
    checked: 'checked',
    out: (name) => ({
      title: `Stop requesting ${name}’s gigs?`,
      body: `${name}’s gigs are no longer shown here, from the next gig update.`,
    }),
  },
  figures: {
    row: 'Library figures and shape',
    amount: (n) => (n >= 2 ? 'Both' : n === 1 ? 'One of the two' : 'Neither yet'),
    take: (name) => `Request ${name}’s figures and library shape`,
    takeHelp: (name) =>
      `${name}’s counts and library shape, as on humpback.network. They’re added to your figures and compared with your library on the map of gaps, under General, even if this server isn’t on humpback.network. Never what the library holds, and requesting reveals nothing about yours.`,
    give: 'Share your figures and library shape',
    giveHelp:
      'Shares your server’s counts and library shape, as made for humpback.network: only what’s allowed under General (Share stats, Share your library’s shape). Never what the library holds.',
    held: (n) => (n >= 2 ? 'both in use here' : n === 1 ? 'one of the two in use here' : 'not in use yet'),
    checked: 'checked',
    out: (name) => ({
      title: `Stop requesting ${name}’s figures and library shape?`,
      body: `${name}’s counts are removed from the figures, and ${name}’s library shape from the map, straight away.`,
    }),
  },
  pictures: {
    row: 'Artists’ pictures',
    amount: (n) => `${formatCount(n)} ${n === 1 ? 'picture' : 'pictures'}`,
    take: (name) => `Count ${name}’s artist picture choices`,
    takeHelp: (name) =>
      `Which of fanart.tv’s header pictures and logos are used in your library. Each counts towards what’s popular: offered first when you choose, and what an artist gets where nobody here chose (Settings → Library → Folders → Pictures). ${name} learns which artists they are. Artists with locked choices don’t change.`,
    give: 'Share your artist picture choices',
    giveHelp:
      'Shares which of fanart.tv’s pictures and logos are used here, including how they’re cropped. Only fanart.tv’s IDs are shared, never the pictures themselves. Uploads and pictures found through image search can’t be shared.',
    held: (n) => `${formatCount(n)} ${n === 1 ? 'artist' : 'artists'} counted`,
    checked: 'checked',
    out: (name, n) => ({
      title: `Stop counting ${name}’s picture choices?`,
      body: `Choices for ${formatCount(n)} ${n === 1 ? 'artist' : 'artists'} are no longer counted, and popularity is recounted without them.`,
    }),
  },
  artwork: {
    row: 'Album covers',
    amount: (n) => `${formatCount(n)} ${n === 1 ? 'cover' : 'covers'}`,
    take: (name) => `Request ${name}’s album covers`,
    takeHelp: (name) =>
      `Covers ${name} chose from sources like the Cover Art Archive, Deezer, and iTunes, for albums your library has. Albums with no cover here, or one under your low-resolution limit on Album covers, get a bigger one straight away, kept as if you’d chosen it. Covers marked as fine stay. ${name} learns which albums they are. At most 5 MB a cover.`,
    give: 'Share your album covers',
    giveHelp:
      'Shares the covers chosen here from a source, and the pictures themselves, for albums with a MusicBrainz ID. Uploads, pictures found through image search, and covers from other servers are never shared.',
    held: (n) => `${formatCount(n)} ${n === 1 ? 'album' : 'albums'} with a cover on offer`,
    checked: 'checked',
    out: (name) => ({
      title: `Stop requesting ${name}’s album covers?`,
      body: 'Covers already put on albums stay, like any cover you chose.',
    }),
  },
}

/** Each kind in a few words, for how a pairing is doing. */
const KIND_NAME: Record<Exchanged['kind'], string> = {
  analysis: 'analysis',
  said: 'similar artists, styles, and moods',
  texts: 'biographies, reviews, and ratings',
  dials: 'dials',
  gigs: 'gigs',
  figures: 'figures',
  pictures: 'artists’ pictures',
  artwork: 'album covers',
}

/** How taking from a paired server is doing, all kinds together, in a line: what went
 * wrong first, then what's still being copied, then whether it's all here. */
function pairingStatus(peer: Peer): { text: string; tone: 'ok' | 'busy' | 'warn' | 'error' | 'quiet'; help?: string } {
  const kinds = peer.exchange ?? []
  const stopped = kinds.filter((kind) => kind.take && kind.stopped_at)
  if (stopped.length > 0)
    return {
      text: `Stopped requesting its ${stopped.map((kind) => KIND_NAME[kind.kind]).join(', ')}: too many answers were wrong`,
      tone: 'error',
    }
  const taking = kinds.filter((kind) => kind.take && !kind.stopped_at)
  if (taking.length === 0) return { text: 'Requests nothing from it', tone: 'quiet' }
  const failing = taking.find((kind) => kind.problem)
  if (failing) return { text: `Couldn’t copy its ${KIND_NAME[failing.kind]}: ${failing.problem}`, tone: 'warn' }
  const left = taking.reduce((sum, kind) => sum + (kind.to_ask ?? 0), 0)
  if (left > 0) return { text: 'Copying data…', tone: 'busy', help: `${formatCount(left)} still to request` }
  if (taking.some((kind) => !kind.looked_at)) return { text: 'Starts copying within the hour', tone: 'busy' }
  return { text: 'Up to date: all that’s useful here is copied', tone: 'ok' }
}

const STATUS_TONE = { ok: 'text-accent', busy: 'text-text', warn: 'text-warn', error: 'text-danger', quiet: 'text-muted' }

/** How a pairing's kinds are switched, all together or each by itself. */
type Mode = 'nothing' | 'both' | 'share' | 'request' | 'custom'

const MODES: [Mode, string][] = [
  ['nothing', 'Nothing'],
  ['both', 'Share & request all'],
  ['share', 'Share all'],
  ['request', 'Request all'],
  ['custom', 'Custom'],
]

const MODE_TIPS: Partial<Record<Mode, string>> = {
  nothing: 'Share and request nothing besides libraries.',
  both: 'Share everything below, and request everything on offer.',
  share: 'Share everything below, and request nothing.',
  request: 'Request everything on offer, and share nothing.',
  custom: 'Choose each row with its switches.',
}

/** Which preset the switches are at (custom: none of them). User accounts have a switch
 * of their own, outside the presets. */
function modeOf(kinds: Exchanged[]): Mode {
  // (With no metadata to exchange, there's nothing to share or request.)
  if (kinds.length === 0) return 'nothing'
  const takes = kinds.every((kind) => kind.take)
  const gives = kinds.every((kind) => kind.give)
  const takesNone = kinds.every((kind) => !kind.take)
  const givesNone = kinds.every((kind) => !kind.give)
  if (takes && gives) return 'both'
  if (gives && takesNone) return 'share'
  if (takes && givesNone) return 'request'
  if (takesNone && givesNone) return 'nothing'
  return 'custom'
}

/** What a paired server has on offer, kind by kind, and what goes each way: all together with
 * the presets, or each by itself (Custom), with the switches in the table. */
function Exchanges({ peer, canShare }: { peer: Peer; canShare: boolean }) {
  const set = useSetExchange()
  const setAll = useSetAllExchanges()
  const limit = useLimitPairing()
  const [ask, asking] = useConfirm()
  const [custom, setCustom] = useState(false)
  // (Metadata only with a library of this server's own; user accounts always.)
  const kinds = canShare ? (peer.exchange ?? []).filter((kind) => kind.kind in EXCHANGED) : []
  const showsPeople = peer.shows_people ?? false
  const mode = custom ? 'custom' : modeOf(kinds)
  const busy = set.isPending || setAll.isPending || limit.isPending
  const people = peer.offer ? peer.offer.people : undefined
  const held = kinds.reduce((sum, kind) => sum + (kind.take ? kind.held : 0), 0)
  const choose = (next: Mode) => {
    if (next === 'custom') return setCustom(true)
    setCustom(false)
    const take = next === 'both' || next === 'request'
    const give = next === 'both' || next === 'share'
    const change = () => setAll.mutate({ id: peer.id, take, give })
    if (take || held === 0) change()
    else
      ask({
        title: `Stop requesting from ${peer.name}?`,
        body: 'Everything it shared is removed. Your own server, or other servers, can fill it in again.',
        yes: 'Stop requesting',
        danger: true,
        then: change,
      })
  }
  const take = (now: Exchanged, on: boolean) => {
    const change = () => set.mutate({ id: peer.id, kind: now.kind, take: on })
    if (on || now.held === 0) change()
    else ask({ ...EXCHANGED[now.kind].out(peer.name, now.held), yes: 'Stop requesting', danger: true, then: change })
  }
  return (
    <div className="space-y-3 rounded-lg border border-border bg-surface-2/40 p-3">
      <Segmented value={mode} options={MODES} tips={MODE_TIPS} onChange={choose} label={`What goes between this server and ${peer.name}`} />
      <table className="w-full text-left text-sm">
        <thead className="text-xs text-muted">
          <tr className="border-b border-border">
            <th className="py-1.5 pr-3 font-medium">{peer.name}</th>
            <th className="py-1.5 pr-3 font-medium">On offer</th>
            <th className="w-20 py-1.5 text-center font-medium">Share</th>
            <th className="w-20 py-1.5 text-center font-medium">Request</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {kinds.map((now) => {
            const words = EXCHANGED[now.kind]
            const stopped = Boolean(now.stopped_at)
            const offer = peer.offer ? peer.offer[now.kind] : undefined
            const amount =
              offer === null
                ? 'Not shared with you'
                : offer !== undefined
                  ? words.amount(offer)
                  : now.offered > 0
                    ? words.amount(now.offered)
                    : '—'
            let note: string | null = null
            if (stopped) note = `Stopped ${formatRelative(now.stopped_at!)}: nothing more is requested`
            else if (now.take) {
              const parts = [words.held(now.held, peer.name)]
              if (now.checked > 0) parts.push(`${formatCount(now.checked)} ${words.checked}, ${formatCount(now.mismatches)} wrong`)
              note = parts.join(' · ')
            }
            return (
              <tr key={now.kind}>
                <td className="py-2 pr-3 align-top">
                  <Help text={`${words.takeHelp(peer.name)} Sharing yours: ${words.giveHelp}`}>{words.row}</Help>
                </td>
                <td className="py-2 pr-3 align-top">
                  <span className="block">{amount}</span>
                  {note && <span className={`block text-xs ${stopped ? 'text-danger' : 'text-muted'}`}>{note}</span>}
                </td>
                <td className="py-2 text-center align-top">
                  <Switch
                    on={now.give}
                    onChange={(on) => set.mutate({ id: peer.id, kind: now.kind, give: on })}
                    label={words.give}
                    disabled={mode !== 'custom' || busy}
                  />
                </td>
                <td className="py-2 text-center align-top">
                  <Switch
                    on={now.take && !stopped}
                    onChange={(on) => take(now, on)}
                    label={words.take(peer.name)}
                    disabled={mode !== 'custom' || busy}
                  />
                </td>
              </tr>
            )
          })}
          <tr>
            <td className="py-2 pr-3 align-top">
              <Help
                text={`Share usernames with ${peer.name}. Admins there can then choose who to share a library with instead of typing names. When off, ${peer.name} can only check whether a username exists.`}
              >
                User accounts
              </Help>
            </td>
            <td className="py-2 pr-3 align-top">
              {people === null
                ? 'Not shared with you'
                : people !== undefined
                  ? `${formatCount(people)} ${people === 1 ? 'account' : 'accounts'}`
                  : '—'}
            </td>
            <td className="py-2 text-center align-top">
              <Switch
                on={showsPeople}
                onChange={(on) => limit.mutate({ id: peer.id, showsPeople: on })}
                label={`Share usernames with ${peer.name}`}
                disabled={limit.isPending}
              />
            </td>
            <td className="py-2" />
          </tr>
        </tbody>
      </table>
      {kinds
        .filter((now) => now.problem)
        .map((now) => (
          <Notice key={now.kind} tone={now.stopped_at ? 'error' : 'warn'}>
            {EXCHANGED[now.kind].row}: {now.problem}
          </Notice>
        ))}
      {(set.isError || setAll.isError || limit.isError) && (
        <Notice tone="error">{errorMessage(set.error ?? setAll.error ?? limit.error)}</Notice>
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
            <Badge>{peer.invited ? 'Used your link' : 'You used their link'}</Badge>
          </span>
          <span className="block break-all text-xs text-muted">{peer.address}</span>
          <span className="block text-xs text-muted">
            Paired {new Date(peer.created_at).toLocaleDateString()}
            {' · '}
            <span className={`font-medium ${STATUS_TONE[status.tone]}`}>
              {status.help ? <Help text={status.help}>{status.text}</Help> : status.text}
            </span>
            {peer.last_heard_at ? ` · last heard from ${formatRelative(peer.last_heard_at)}` : ' · not heard from yet'}
            {peer.key_changed_at ? ` · key changed ${formatRelative(peer.key_changed_at)}` : ''}
            {peer.reply_ms != null ? ` · responds in about ${formatCount(peer.reply_ms)} ms` : ''}
            {peer.busy_until ? ` · busy: paused until ${formatTime(peer.busy_until)}` : ''}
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
              body: `From then on, no requests from ${peer.name} are answered. ${peer.name} is told, if reachable. Pairing again needs a new link.`,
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
                aria-label={`Requests per hour from ${peer.name}`}
                className={`w-24 ${fieldClass}`}
              />
              <span>requests per hour</span>
            </label>
            {wanted !== null && wanted !== peer.requests_per_hour && (
              <Button type="submit" size="sm" busy={limit.isPending}>
                Save
              </Button>
            )}
          </form>
          <Exchanges peer={peer} canShare={canShare} />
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
          Library sharing is for people you know, with music that’s yours to share: named people only, {now.most_people} at most (now{' '}
          {now.shared_with}). They play it from this server, in their own Humpback. Nothing is copied. You can see how much each person has
          played, and this server sees which tracks.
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
