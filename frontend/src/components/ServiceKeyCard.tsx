import { useState, type ReactNode } from 'react'
import { errorMessage } from '../api/client'
import type { ServiceId } from '../api/services'
import { ServiceSwitch } from './ServiceSwitch'
import { useCardEdit } from './cardEditing'
import { Button, Card, EditFields, Notice, Spinner } from './ui'
import { ServiceUse } from './ServiceUse'

/** A service's key as the server has it: where it comes from, and whether there is one. */
type KeyQuery = { isPending: boolean; isError: boolean; error: unknown; data?: { source: string | null; configured: boolean } }
/** Saving a key (checked against the service first), or removing it (null). */
type KeySave = {
  mutate: (key: string | null, options?: { onSuccess?: () => void }) => void
  isPending: boolean
  isError: boolean
  error: unknown
  variables: string | null | undefined
}

/**
 * The instance's key for one service (admins, Settings → Services): what it's for (the
 * children), where the key in use comes from (this page, or the environment), a field to set
 * or replace it (checked against the service before it's saved), and a way to remove it.
 * The cards for AcoustID, JamBase, setlist.fm, Ticketmaster and Unsplash are this one.
 */
export function ServiceKeyCard({
  title,
  id,
  service,
  env,
  field,
  valid,
  placeholder,
  query,
  save,
  status,
  children,
}: {
  title: string
  /** The service, for its on/off switch. */
  id: ServiceId
  /** The service's name, for "Saved. … accepted the key." */
  service: string
  /** The environment variable that can hold the key too. */
  env: string
  /** What the service calls its key ("API key", "Consumer Key"…). */
  field: string
  /** What a key of this service looks like: the button waits for it. */
  valid: RegExp
  placeholder?: string
  query: KeyQuery
  save: KeySave
  /** More about a key that's set (requests made this month, say). */
  status?: ReactNode
  children: ReactNode
}) {
  const [value, setValue] = useState('')
  const [saved, setSaved] = useState(false)
  const ok = valid.test(value.trim())
  const edit = useCardEdit()
  return (
    <Card title={title} action={<ServiceSwitch id={id} name={service} />} editable={Boolean(query.data?.configured)} edit={edit}>
      <div className="space-y-3">
        <p className="text-sm text-muted">{children}</p>
        {query.isPending ? (
          <Spinner small />
        ) : query.isError ? (
          <Notice tone="error">{errorMessage(query.error)}</Notice>
        ) : (
          <div className="space-y-1 text-sm">
            <p>
              {query.data?.source === 'settings'
                ? 'A key is set on this page.'
                : query.data?.source === 'environment'
                  ? `Using ${env} from the environment. A key saved here takes priority.`
                  : 'No key is set.'}
            </p>
            {query.data?.configured && status}
          </div>
        )}
        <EditFields>
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              if (ok)
                save.mutate(value.trim(), {
                  onSuccess: () => {
                    setValue('')
                    setSaved(true)
                    edit.fold()
                  },
                })
            }}
          >
            <label className="min-w-0 flex-1">
              <span className="mb-1 block text-sm font-medium">{query.data?.configured ? 'Replace key' : field}</span>
              <input
                type="password"
                value={value}
                autoComplete="off"
                spellCheck={false}
                onChange={(e) => {
                  setSaved(false)
                  setValue(e.target.value)
                }}
                placeholder={placeholder}
                className="w-full rounded-lg border border-border bg-surface-2 px-3 py-2 font-mono text-sm"
              />
            </label>
            <Button type="submit" variant="primary" disabled={!ok} busy={save.isPending && save.variables !== null}>
              Check and save
            </Button>
            {query.data?.source === 'settings' && (
              <Button variant="ghost" busy={save.isPending && save.variables === null} onClick={() => save.mutate(null)}>
                Remove
              </Button>
            )}
          </form>
        </EditFields>
        {saved && <Notice>Saved. {service} accepted the key.</Notice>}
        {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
        <ServiceUse service={id} />
      </div>
    </Card>
  )
}
