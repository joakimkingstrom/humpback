import { useState } from 'react'
import { errorMessage } from '../api/client'
import { useMusicBrainzContact, useSetMusicBrainzContact } from '../api/musicbrainz'
import { useCardEdit } from './cardEditing'
import { Button, Card, EditFields, Notice, Spinner } from './ui'
import { fieldClass } from './looks'
import { ServiceUse } from './ServiceUse'

// An email address or a web page (what the server accepts).
const VALID = /^(?:[^\s@()]+@[^\s@()]+\.[^\s@()]+|https?:\/\/[^\s()]+)$/

/** The contact sent to MusicBrainz with every request (admins). */
export function MusicBrainzContactCard() {
  const current = useMusicBrainzContact()
  const save = useSetMusicBrainzContact()
  const [value, setValue] = useState('')
  const [saved, setSaved] = useState(false)
  const edit = useCardEdit()
  const trimmed = value.trim()
  const valid = trimmed.length <= 200 && VALID.test(trimmed)
  return (
    <Card
      title="MusicBrainz contact"
      help="MusicBrainz asks every app for a way to contact whoever runs it, so Humpback makes no requests until one is set. Covers, new releases, band members, and identifying files all wait for it. An email address or a web page, sent only to MusicBrainz with each request."
      editable={Boolean(current.data?.source)}
      edit={edit}
    >
      <div className="space-y-3">
        {!current.isPending && !current.data?.source && <p className="text-sm text-muted">Required: an email address or a web page.</p>}
        {current.isPending ? (
          <Spinner small />
        ) : current.isError ? (
          <Notice tone="error">{errorMessage(current.error)}</Notice>
        ) : (
          <p className="text-sm">
            {current.data.source === 'settings' ? (
              <>
                Set on this page: <span className="font-medium">{current.data.contact}</span>
              </>
            ) : current.data.source === 'environment' ? (
              <>
                Using MUSICBRAINZ_CONTACT from the environment: <span className="font-medium">{current.data.contact}</span>. A contact saved
                here takes priority.
              </>
            ) : null}
          </p>
        )}
        {current.data && !current.data.source && (
          <Notice tone="warn">No contact is set, so no requests are made to MusicBrainz until there is one.</Notice>
        )}
        <EditFields>
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              if (valid)
                save.mutate(trimmed, {
                  onSuccess: () => {
                    setValue('')
                    setSaved(true)
                    edit.fold()
                  },
                })
            }}
          >
            <label className="min-w-0 flex-1">
              <span className="mb-1 block text-sm font-medium">{current.data?.contact ? 'Change' : 'Email address or web page'}</span>
              <input
                type="text"
                value={value}
                autoComplete="off"
                spellCheck={false}
                onChange={(e) => {
                  setSaved(false)
                  setValue(e.target.value)
                }}
                placeholder="you@example.com or https://…"
                className={`w-full ${fieldClass}`}
              />
            </label>
            <Button type="submit" variant="primary" disabled={!valid} busy={save.isPending && save.variables !== null}>
              Save
            </Button>
            {current.data?.source === 'settings' && (
              <Button variant="ghost" busy={save.isPending && save.variables === null} onClick={() => save.mutate(null)}>
                Remove
              </Button>
            )}
          </form>
          {trimmed && !valid && <p className="text-xs text-muted">An email address, or a web page starting with https://.</p>}
        </EditFields>
        {saved && <Notice>Saved. The worker uses it within a minute.</Notice>}
        {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
        <ServiceUse service="musicbrainz" />
      </div>
    </Card>
  )
}
