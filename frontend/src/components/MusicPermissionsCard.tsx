import { useState } from 'react'
import { errorMessage, type Schemas } from '../api/client'
import { useMusicPermissions, useSetMusicPermissions, type MusicPermission } from '../api/requests'
import { Segmented } from './Segmented'
import { Avatar, Button, Card, Help, Notice, Spinner } from './ui'
import { fieldFrame } from './looks'

type Kind = NonNullable<Schemas['Limits']['kinds']>[number]
type Limits = Schemas['Limits'] & { kinds: Kind[] }

const PERMISSIONS: [MusicPermission['permission'], string][] = [
  ['none', 'Nothing'],
  ['request', 'Request'],
  ['add', 'Add'],
]
const KINDS: [Kind, string][] = [
  ['album', 'Albums'],
  ['ep', 'EPs'],
  ['single', 'Singles'],
  ['live', 'Live'],
  ['compilation', 'Compilations'],
  ['soundtrack', 'Soundtracks'],
  ['other', 'Other'],
]
const ALL_KINDS = KINDS.map(([k]) => k)
const NO_LIMITS: Limits = { period: 'month', albums: null, tracks: null, gigabytes: null, kinds: ALL_KINDS }

/** A number field that's empty for "no limit". */
function LimitField({
  label,
  value,
  onChange,
  step = 1,
}: {
  label: string
  value: number | null | undefined
  onChange: (v: number | null) => void
  step?: number
}) {
  return (
    <label className="block space-y-1">
      <span className="block text-xs font-medium text-muted">{label}</span>
      <input
        type="number"
        min={0}
        step={step}
        value={value ?? ''}
        placeholder="No limit"
        onChange={(e) => onChange(e.target.value === '' ? null : Math.max(0, Number(e.target.value)))}
        className={`w-full ${fieldFrame} px-2.5 py-1.5 text-sm`}
      />
    </label>
  )
}

/** What someone (or everyone) may do: nothing, request, or add, and the limits for adding. */
function PermissionEditor({ value, onChange }: { value: MusicPermission; onChange: (v: MusicPermission) => void }) {
  const limits: Limits = { ...NO_LIMITS, ...value.limits, kinds: value.limits?.kinds ?? ALL_KINDS }
  const setLimits = (patch: Partial<Limits>) => onChange({ ...value, limits: { ...limits, ...patch } })
  return (
    <div className="space-y-3">
      <Segmented
        label="May"
        value={value.permission ?? 'request'}
        options={PERMISSIONS}
        onChange={(permission) => onChange({ ...value, permission })}
      />
      <p className="text-xs text-muted">
        {value.permission === 'none'
          ? 'No request or add buttons.'
          : value.permission === 'add'
            ? 'Albums go straight to Lidarr within these limits. Artists, and anything beyond the limits, become requests.'
            : 'Requests; an admin approves or declines.'}
      </p>
      {value.permission === 'add' && (
        <div className="space-y-3 rounded-xl border border-border p-3">
          <div className="flex flex-wrap items-end gap-3">
            <Segmented
              label="Each"
              size="sm"
              value={limits.period}
              options={[
                ['week', 'Week'],
                ['month', 'Month'],
              ]}
              onChange={(period) => setLimits({ period })}
            />
          </div>
          <div className="grid grid-cols-3 gap-2">
            <LimitField label="Albums" value={limits.albums} onChange={(albums) => setLimits({ albums })} />
            <LimitField label="Tracks" value={limits.tracks} onChange={(tracks) => setLimits({ tracks })} />
            <LimitField label="Gigabytes" value={limits.gigabytes} step={0.5} onChange={(gigabytes) => setLimits({ gigabytes })} />
          </div>
          <fieldset className="space-y-1">
            <legend className="text-xs font-medium text-muted">
              <Help text="Others become requests.">Release types</Help>
            </legend>
            <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
              {KINDS.map(([kind, label]) => (
                <label key={kind} className="inline-flex items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={limits.kinds.includes(kind)}
                    onChange={(e) =>
                      setLimits({
                        kinds: e.target.checked
                          ? ALL_KINDS.filter((k) => k === kind || limits.kinds.includes(k))
                          : limits.kinds.filter((k) => k !== kind),
                      })
                    }
                  />
                  {label}
                </label>
              ))}
            </div>
          </fieldset>
          <p className="text-xs text-muted">Gigabytes count once Lidarr has downloaded an album, so the last one can go over the limit.</p>
        </div>
      )}
    </div>
  )
}

/** Settings → Users & access → Music requests: the default for everyone, and each person's own. */
export function MusicPermissionsCard() {
  const found = useMusicPermissions(true)
  const { setDefault, setOwn } = useSetMusicPermissions()
  const [draft, setDraft] = useState<MusicPermission | null>(null)
  const [editing, setEditing] = useState<{ id: number; own: MusicPermission } | null>(null)
  if (found.isPending)
    return (
      <Card title="Music requests">
        <Spinner />
      </Card>
    )
  if (found.isError)
    return (
      <Card title="Music requests">
        <Notice tone="error">{errorMessage(found.error)}</Notice>
      </Card>
    )
  const { default: fallback, people } = found.data
  const shown = draft ?? fallback
  const error = setDefault.error ?? setOwn.error
  return (
    <Card
      help="Who can request music (Library → Explore → Requests), and who can add it themselves. Admins can always add music, without limits."
      title="Music requests"
    >
      <div className="space-y-5 text-sm">
        <div className="space-y-3">
          <p className="font-medium">Everyone, unless set below</p>
          <PermissionEditor value={shown} onChange={setDraft} />
          {draft && (
            <div className="flex gap-2">
              <Button
                variant="primary"
                size="sm"
                busy={setDefault.isPending}
                onClick={() => setDefault.mutate(draft, { onSuccess: () => setDraft(null) })}
              >
                Save
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setDraft(null)}>
                Undo
              </Button>
            </div>
          )}
        </div>
        <div className="space-y-2 border-t border-border pt-4">
          <p className="font-medium">People</p>
          <ul className="divide-y divide-border">
            {people.map((p) => (
              <li key={p.id} className="space-y-3 py-2">
                <div className="flex items-center gap-3">
                  <Avatar url={p.thumb_url} name={p.username} />
                  <span className="min-w-0 flex-1 truncate">{p.username}</span>
                  <span className="text-xs text-muted">
                    {p.is_admin ? 'Admin: adds' : p.own ? `Own: ${PERMISSIONS.find(([k]) => k === p.own!.permission)?.[1]}` : 'The default'}
                  </span>
                  {!p.is_admin && editing?.id !== p.id && (
                    <Button size="xs" variant="ghost" onClick={() => setEditing({ id: p.id, own: p.own ?? fallback })}>
                      Change
                    </Button>
                  )}
                </div>
                {editing?.id === p.id && (
                  <div className="space-y-3 pl-11">
                    <PermissionEditor value={editing.own} onChange={(own) => setEditing({ id: p.id, own })} />
                    <div className="flex flex-wrap gap-2">
                      <Button
                        variant="primary"
                        size="sm"
                        busy={setOwn.isPending}
                        onClick={() => setOwn.mutate(editing, { onSuccess: () => setEditing(null) })}
                      >
                        Save
                      </Button>
                      {p.own && (
                        <Button size="sm" onClick={() => setOwn.mutate({ id: p.id, own: null }, { onSuccess: () => setEditing(null) })}>
                          Back to the default
                        </Button>
                      )}
                      <Button variant="ghost" size="sm" onClick={() => setEditing(null)}>
                        Cancel
                      </Button>
                    </div>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
        {error && <Notice tone="error">{errorMessage(error)}</Notice>}
      </div>
    </Card>
  )
}
