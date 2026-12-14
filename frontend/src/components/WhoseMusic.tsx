import { useShowShared } from '../api/hooks'
import { useActiveLibrary } from '../api/library'
import { useSharedLibraries } from '../api/federation'
import { Select } from './Select'
import type { Schemas } from '../api/client'

/** With libraries shared with you: everything as one library, only your own music, or one
 * friend's library on its own. */
export function WhoseMusic({ server }: { server: Schemas['LibraryOut'] }) {
  const show = useShowShared(server.id)
  const shared = useSharedLibraries()
  if (!server.shared || server.shared === 'none') return null
  const friends = (shared.data?.libraries ?? []).filter((l) => l.accepted)
  const current = server.shared === 'mine' ? 'mine' : server.shared_friend != null ? `friend-${server.shared_friend}` : 'all'
  // (The choice shows at once; the answer settles it.)
  const asked = show.variables
  const value = show.isPending && asked ? (!asked.shown ? 'mine' : asked.friend != null ? `friend-${asked.friend}` : 'all') : current
  return (
    <Select
      label="Whose music"
      size="sm"
      value={value}
      options={[
        { value: 'all', label: 'Everything' },
        { value: 'mine', label: 'Only mine' },
        ...friends.map((f) => ({ value: `friend-${f.peer_id}`, label: f.server, group: 'Friends' })),
      ]}
      onChange={(v) => {
        if (v === value) return
        if (v === 'all') show.mutate({ shown: true })
        else if (v === 'mine') show.mutate({ shown: false })
        else show.mutate({ shown: true, friend: Number(v.slice('friend-'.length)) })
      }}
    />
  )
}

/** The same choice in Play's header, beside the search: which library to browse and play
 * from. Only there when a library is shared with you. */
export function HeaderWhoseMusic() {
  const { active } = useActiveLibrary()
  if (!active) return null
  return (
    <div className="hidden shrink-0 md:block">
      <WhoseMusic server={active} />
    </div>
  )
}
