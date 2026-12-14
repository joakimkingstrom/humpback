import { errorMessage } from '../api/client'
import { useAdminLibraries, useAdminUsers, useApproveLibrary, useRemoveUser, useUpdateUser } from '../api/hooks'
import { Avatar, Badge, Button, Card, Help, Notice, Spinner } from '../components/ui'
import { useAchievementSettings, useSetAchievementSettings } from '../api/achievements'
import { useConfirm } from '../components/Confirm'
import { LinkToCopy } from '../components/InvitesCard'
import { useResetLink } from '../api/accounts'
import { useEveryoneSharedWith, useStopSharing } from '../api/federation'
import { formatCount, formatRelative } from '../format'

/** Users & access: which servers people may use. Only while Plex servers are connected
 * (the music folder's library alone is everyone's). */
export function ServersCard() {
  const servers = useAdminLibraries()
  const approve = useApproveLibrary()
  if (servers.data && servers.data.length <= 1) return null
  return (
    <Card title="Servers">
      {servers.isPending && <Spinner small />}
      {servers.isError && <Notice tone="error">{errorMessage(servers.error)}</Notice>}
      {servers.data?.length === 0 && <p className="text-sm text-muted">No servers connected yet.</p>}
      <ul className="divide-y divide-border">
        {servers.data?.map((s) => (
          <li key={s.id} className="flex items-center justify-between gap-3 py-3 text-sm">
            <span>
              <span className="font-medium">{s.name}</span>
              <span className="ml-2 text-xs text-muted">
                {s.user_count} {s.user_count === 1 ? 'user' : 'users'}
              </span>
            </span>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="size-4 accent-accent"
                checked={s.approved}
                disabled={approve.isPending}
                onChange={(e) => approve.mutate({ id: s.id, approved: e.target.checked })}
              />
              Approved
            </label>
          </li>
        ))}
      </ul>
    </Card>
  )
}

export function UsersCard({ selfId }: { selfId: number }) {
  const users = useAdminUsers()
  const outside = useEveryoneSharedWith()
  const stop = useStopSharing()
  const update = useUpdateUser()
  const remove = useRemoveUser()
  const reset = useResetLink()
  const [ask, asking] = useConfirm()
  return (
    <Card title="Users" className="lg:col-span-2">
      {asking}
      {reset.isError && <Notice tone="error">{errorMessage(reset.error)}</Notice>}
      {reset.data?.token && (
        <LinkToCopy token={reset.data.token}>
          A link that sets {reset.data.username}s password. It works once, for a day, and is only shown now: send it to them.
        </LinkToCopy>
      )}
      {users.isPending && <Spinner small />}
      {users.isError && <Notice tone="error">{errorMessage(users.error)}</Notice>}
      {(update.isError || remove.isError || stop.isError) && (
        <Notice tone="error">{errorMessage(update.error ?? remove.error ?? stop.error)}</Notice>
      )}
      <ul className="divide-y divide-border">
        {users.data?.map((u) => (
          <li key={u.id} className="flex flex-wrap items-center gap-3 py-3 text-sm">
            <Avatar url={u.thumb_url} name={u.username} />
            <span className="min-w-0 flex-1">
              <span className="flex items-center gap-2 font-medium">
                {u.username}
                {u.is_admin && <Badge tone="accent">Admin</Badge>}
                {!u.plex && <Badge>No Plex account</Badge>}
              </span>
              <span className="block truncate text-xs text-muted">
                {u.server_count} {u.server_count === 1 ? 'server' : 'servers'}
                {u.last_login_at && ` · last signed in ${new Date(u.last_login_at).toLocaleDateString()}`}
              </span>
            </span>
            {u.id !== selfId && (
              <span className="flex gap-1">
                <Button variant="ghost" busy={reset.isPending && reset.variables === u.id} onClick={() => reset.mutate(u.id)}>
                  {u.has_password ? 'Reset password' : 'Password link'}
                </Button>
                <Button variant="ghost" onClick={() => update.mutate({ id: u.id, isAdmin: !u.is_admin })}>
                  {u.is_admin ? 'Remove admin' : 'Make admin'}
                </Button>
                <Button
                  variant="danger"
                  onClick={() =>
                    ask({
                      title: `Remove ${u.username}?`,
                      body: 'All their Humpback data is deleted too. This can’t be undone.',
                      yes: 'Remove',
                      danger: true,
                      then: () => remove.mutate(u.id),
                    })
                  }
                >
                  Remove
                </Button>
              </span>
            )}
          </li>
        ))}
        {/* People at paired servers this library is shared with: not accounts here, but
            they use the library, so they're listed with everyone who does. */}
        {outside.data?.map((g) => {
          const name = `${g.person}@${g.server}`
          return (
            <li key={`peer-${g.id}`} className="flex flex-wrap items-center gap-3 py-3 text-sm">
              <Avatar name={g.person} />
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-2 font-medium">
                  <span className="truncate">{name}</span>
                  <Help
                    text={`Signs in at ${g.server}, a paired server. Your library is shared with them there (Settings → Common → humpback.network → Sharing).`}
                  >
                    <Badge>Shared library</Badge>
                  </Help>
                </span>
                <span className="block truncate text-xs text-muted">
                  {`${formatCount(g.tracks_sent)} ${g.tracks_sent === 1 ? 'track' : 'tracks'} played`}
                  {g.last_used_at && ` · last listened ${formatRelative(g.last_used_at)}`}
                </span>
              </span>
              <Button
                variant="danger"
                onClick={() =>
                  ask({
                    title: `Stop sharing with ${name}?`,
                    body: 'Your library leaves theirs at once, and links they already have stop working.',
                    yes: 'Stop sharing',
                    danger: true,
                    then: () => stop.mutate({ id: g.peer_id, grant: g.id }),
                  })
                }
              >
                Stop sharing
              </Button>
            </li>
          )
        })}
      </ul>
    </Card>
  )
}

/** Achievements on or off for everyone (each person can also turn them off on their profile). */
export function AchievementsCard() {
  const settings = useAchievementSettings(true)
  const set = useSetAchievementSettings()
  const on = set.isPending ? set.variables : (settings.data?.enabled ?? true)
  return (
    <Card title="Achievements">
      <label className="flex items-start gap-3 text-sm">
        <input
          type="checkbox"
          checked={on}
          disabled={settings.isPending}
          onChange={(e) => set.mutate(e.target.checked)}
          className="mt-0.5"
        />
        <span>
          <span className="font-medium">
            <Help text="Small rewards for milestones, with a pop-up when one unlocks. When off, there are no pop-ups and no list, for anyone. Each person can also turn them off for themselves on their profile.">
              On for everyone
            </Help>
          </span>
        </span>
      </label>
    </Card>
  )
}
