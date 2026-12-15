import { errorMessage } from '../api/client'
import { useAcceptShared, useLeaveShared, useRefreshShared, useSharedLibraries, type SharedLibrary } from '../api/federation'
import { formatCount, formatRelative } from '../format'
import { useMe, useSetPreferences } from '../api/hooks'
import { useConfirm } from './Confirm'
import { SwitchRow } from './Switch'
import { Badge, Button, Card, Notice } from './ui'

/** What a server calls its library unless its admin named it: nothing to tell anyone. */
const OWN_NAME = 'Your music'

function about(library: SharedLibrary): string {
  if (!library.accepted) return 'Shared with you. Add it to see its music alongside yours: in search, albums, playlists, and queues.'
  if (library.problem) return library.problem
  if (!library.synced_at) return 'Loading. Its music appears in a moment.'
  const own = library.doubles > 0 ? ` (${formatCount(library.doubles)} you already have: yours are played)` : ''
  return `${formatCount(library.tracks)} tracks on ${formatCount(library.albums)} albums${own} · checked ${formatRelative(library.synced_at)}`
}

/** Whether its tracks are in what goes by sound here (radios, the bridge, sounds like). */
function sound(library: SharedLibrary): string | null {
  if (library.analysis_note) return library.analysis_note
  if (!library.synced_at || library.analysed === 0) return null
  return `${formatCount(library.analysed)} with their sound analysed, so they’re in your radios and sounds like.`
}

/** Profile: libraries that servers paired with this one share with the person. Nothing
 * while there are none: an offer shows here when another server's admin names them. */
export function SharedWithYouCard() {
  const mine = useSharedLibraries()
  const accept = useAcceptShared()
  const leave = useLeaveShared()
  const refresh = useRefreshShared()
  const [ask, asking] = useConfirm()
  const prefs = useMe().data?.preferences
  const save = useSetPreferences()
  const libraries = mine.data?.libraries
  if (!libraries?.length) return null
  const failed = accept.error ?? leave.error ?? refresh.error
  return (
    <Card
      help="Music from friends' Humpback servers, as part of your own library. It plays straight from their server. Nothing is copied here, and their server sees which tracks you play. Your scrobbles and ratings stay on this server."
      title="Shared with you"
      action={
        <Button size="sm" variant="ghost" busy={refresh.isPending} onClick={() => refresh.mutate(undefined)}>
          Check again
        </Button>
      }
    >
      <ul className="divide-y divide-border">
        {libraries.map((library) => (
          <li key={library.id} className="flex flex-wrap items-center gap-3 py-2 text-sm">
            <span className="min-w-0 flex-1">
              <span className="flex flex-wrap items-center gap-2 font-medium">
                {library.server}
                {library.name !== OWN_NAME && <Badge>{library.name}</Badge>}
              </span>
              <span className={`block text-xs ${library.accepted && library.problem ? 'text-danger' : 'text-muted'}`}>
                {about(library)}
              </span>
              {library.accepted && sound(library) && <span className="block text-xs text-muted">{sound(library)}</span>}
              {library.slow && (
                <span className="block text-xs text-warn">
                  Slow to respond lately, so tracks may take a while to start. Browsing isn’t affected (it uses the copy kept here).
                </span>
              )}
            </span>
            {library.accepted ? (
              <Button
                variant="ghost"
                busy={leave.isPending && leave.variables === library.id}
                onClick={() =>
                  ask({
                    title: `Remove ${library.server}’s music from your library?`,
                    body: "The music is removed from your library, along with your ratings of it. It's still shared with you, so you can add it again.",
                    yes: 'Remove',
                    then: () => leave.mutate(library.id),
                  })
                }
              >
                Remove
              </Button>
            ) : (
              <Button
                variant="primary"
                busy={accept.isPending && accept.variables === library.id}
                onClick={() => accept.mutate(library.id)}
              >
                Add to my library
              </Button>
            )}
          </li>
        ))}
      </ul>
      {libraries.some((l) => l.accepted) && (
        <SwitchRow
          className="border-t border-border pt-3 text-sm"
          label="Search friends’ libraries too"
          help="The header’s search, to start with: off, it looks in your own music only, and a switch under its results looks in friends’ libraries too."
          on={prefs?.search_shared ?? false}
          onChange={(search_shared) => save.mutate({ search_shared })}
        />
      )}
      {failed && <Notice tone="error">{errorMessage(failed)}</Notice>}
      {asking}
    </Card>
  )
}
