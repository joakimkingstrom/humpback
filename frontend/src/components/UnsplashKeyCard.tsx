import { useState } from 'react'
import { errorMessage } from '../api/client'
import { useSetUnsplashKey, useUnsplashKey } from '../api/playlistArt'
import { Button, Card, Notice, Spinner } from './ui'

/** The instance's Unsplash access key (admins): photos for playlist images. */
export function UnsplashKeyCard() {
  const key = useUnsplashKey(true)
  const save = useSetUnsplashKey()
  const [value, setValue] = useState('')
  const [saved, setSaved] = useState(false)
  const valid = /^[A-Za-z0-9_-]{20,100}$/.test(value.trim())
  return (
    <Card title="Unsplash">
      <div className="space-y-3">
        <p className="text-sm text-muted">
          Lets people search Unsplash’s photos for a playlist’s image (the playlist editor → Image → Unsplash). Make an app at{' '}
          <a href="https://unsplash.com/oauth/applications" target="_blank" rel="noreferrer" className="text-accent underline">
            unsplash.com/oauth/applications
          </a>{' '}
          and paste its <em>Access Key</em>. A new app is in demo mode, 50 searches an hour, which is plenty here. Each photo is
          credited to its photographer in Plekstender, as Unsplash asks.
        </p>
        {key.isPending ? (
          <Spinner small />
        ) : key.isError ? (
          <Notice tone="error">{errorMessage(key.error)}</Notice>
        ) : (
          <p className="text-sm">
            {key.data.source === 'settings'
              ? 'A key is set on this page.'
              : key.data.source === 'environment'
                ? 'Using UNSPLASH_ACCESS_KEY from the environment. A key saved here takes precedence.'
                : 'No key is set.'}
          </p>
        )}
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (valid)
              save.mutate(value.trim(), {
                onSuccess: () => {
                  setValue('')
                  setSaved(true)
                },
              })
          }}
        >
          <label className="min-w-0 flex-1">
            <span className="mb-1 block text-sm font-medium">{key.data?.configured ? 'Replace key' : 'Access key'}</span>
            <input
              type="password"
              value={value}
              autoComplete="off"
              spellCheck={false}
              onChange={(e) => {
                setSaved(false)
                setValue(e.target.value)
              }}
              className="w-full rounded-lg border border-border bg-surface-2 px-3 py-2 font-mono text-sm"
            />
          </label>
          <Button type="submit" variant="primary" disabled={!valid} busy={save.isPending && save.variables !== null}>
            Check and save
          </Button>
          {key.data?.source === 'settings' && (
            <Button variant="ghost" busy={save.isPending && save.variables === null} onClick={() => save.mutate(null)}>
              Remove
            </Button>
          )}
        </form>
        {saved && <Notice>Saved. Unsplash accepted the key.</Notice>}
        {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
      </div>
    </Card>
  )
}
