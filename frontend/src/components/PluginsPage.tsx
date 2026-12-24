import { useRef, useState } from 'react'
import { errorMessage } from '../api/client'
import {
  useAddPlugin,
  useChangePlugin,
  useCheckPlugin,
  usePlugins,
  useRemovePlugin,
  type PluginCheck,
  type PluginInfo,
} from '../api/plugins'
import { formatCount, formatCountInText } from '../format'
import { useConfirm } from './Confirm'
import { fieldClass } from './looks'
import { Switch } from './Switch'
import { Button, Card, Columns, Notice, Spinner } from './ui'

/** What a plugin supplies and how it's asked, in a few words. */
function what(p: PluginInfo): string {
  if (p.kind === 'album_rating') return 'Album ratings, asked for each album'
  if (p.kind === 'news') return 'News stories, asked every hour with the news feeds'
  if (p.kind === 'lyrics') return 'Lyrics, asked for each track LRCLIB has none for'
  if (p.kind === 'picture')
    return p.pictures === 'cover'
      ? 'Album covers, a tab of its own where covers are chosen'
      : p.pictures === 'logo'
        ? 'Artists’ logos, a tab of its own where logos are chosen'
        : 'Artists’ header pictures, a tab of its own in the header editor'
  if (p.kind === 'text') return p.by === 'album' ? 'Texts about albums, shown in About' : 'Texts about artists, shown in About'
  return p.by === 'artist' ? 'Gigs, asked for each artist people follow' : 'Gigs, asked once for everything near each person'
}

function CheckResult({ result }: { result: PluginCheck }) {
  if (!result.ok) return <Notice tone="error">{result.error}</Notice>
  return (
    <div className="space-y-1 rounded-lg border border-border bg-surface-2/60 p-3 text-sm">
      <p>
        Asked about {result.asked_for}: {result.found === 0 ? 'found nothing.' : `found ${formatCountInText(result.found)}.`}
      </p>
      {result.sample.map((found, i) => (
        <p key={i} className="text-xs text-muted">
          {Object.entries(found)
            .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : String(v)}`)
            .join(' · ')}
        </p>
      ))}
    </div>
  )
}

function PluginCard({ plugin }: { plugin: PluginInfo }) {
  const change = useChangePlugin(plugin.id)
  const check = useCheckPlugin(plugin.id)
  const remove = useRemovePlugin(plugin.id)
  const [key, setKey] = useState('')
  const [ask, asking] = useConfirm()
  const needsKey = plugin.key != null && !plugin.has_key
  return (
    <Card
      title={plugin.name}
      help={plugin.about || undefined}
      action={
        <Switch
          label={`${plugin.name} on`}
          on={plugin.on}
          disabled={needsKey || change.isPending}
          onChange={(on) => change.mutate({ on })}
        />
      }
    >
      <div className="space-y-3 text-sm">
        <div className="space-y-0.5 text-muted">
          <p>{what(plugin)}.</p>
          <p>
            Version {plugin.version} by {plugin.author}
            {plugin.homepage && (
              <>
                {' · '}
                <a href={plugin.homepage} target="_blank" rel="noreferrer" className="underline hover:text-accent">
                  its page
                </a>
              </>
            )}
          </p>
          <p>Asks {plugin.hosts.join(', ')}.</p>
          <p>
            {formatCount(plugin.used_today)} of {formatCount(plugin.most_per_day)} requests today
          </p>
        </div>
        {plugin.origin !== 'index' && (
          <Notice tone="warn">
            {plugin.origin === 'file' ? 'Added from a file' : `Added from ${plugin.origin_url}`}, not from the plugin index: switch it on
            only if you trust it.
          </Notice>
        )}
        {plugin.key && (
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              if (key.trim()) change.mutate({ key: key.trim() }, { onSuccess: () => setKey('') })
            }}
          >
            <label className="min-w-0 flex-1">
              <span className="mb-1 block font-medium">{plugin.key.label}</span>
              <input
                value={key}
                onChange={(e) => setKey(e.target.value)}
                type="password"
                autoComplete="off"
                placeholder={plugin.has_key ? 'Saved' : ''}
                className={`w-full ${fieldClass}`}
              />
            </label>
            <Button type="submit" disabled={!key.trim()} busy={change.isPending && change.variables?.key != null}>
              Save
            </Button>
            {plugin.key.where && (
              <a href={plugin.key.where} target="_blank" rel="noreferrer" className="w-full text-xs text-muted underline hover:text-accent">
                Where to get one
              </a>
            )}
          </form>
        )}
        {plugin.error && <Notice tone="warn">Last time: {plugin.error}</Notice>}
        {change.isError && <Notice tone="error">{errorMessage(change.error)}</Notice>}
        {check.data && <CheckResult result={check.data} />}
        {check.isError && <Notice tone="error">{errorMessage(check.error)}</Notice>}
        {remove.isError && <Notice tone="error">{errorMessage(remove.error)}</Notice>}
        <div className="flex flex-wrap justify-end gap-2">
          <Button
            variant="ghost"
            busy={remove.isPending}
            onClick={() =>
              ask({
                title: `Remove ${plugin.name}?`,
                body: plugin.kind === 'gigs' ? 'The gigs it found go too.' : 'The album ratings it found go too.',
                yes: 'Remove',
                danger: true,
                then: () => remove.mutate(),
              })
            }
          >
            Remove
          </Button>
          <Button disabled={needsKey} busy={check.isPending} onClick={() => check.mutate()}>
            Check
          </Button>
        </div>
      </div>
      {asking}
    </Card>
  )
}

function AddPluginCard() {
  const add = useAddPlugin()
  const [url, setUrl] = useState('')
  const file = useRef<HTMLInputElement>(null)
  return (
    <Card
      title="Add a plugin"
      help="Plugins are sources other people describe, for gigs and album ratings. Humpback asks only the sites a plugin names, and what it finds stays on this server."
    >
      <form
        className="flex flex-wrap items-end gap-2 text-sm"
        onSubmit={(e) => {
          e.preventDefault()
          if (url.trim()) add.mutate({ url: url.trim() }, { onSuccess: () => setUrl('') })
        }}
      >
        <label className="min-w-0 flex-1">
          <span className="mb-1 block font-medium">The address of its file</span>
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://…/plugin.json"
            className={`w-full ${fieldClass}`}
          />
        </label>
        <Button
          type="submit"
          variant="primary"
          disabled={!url.trim().startsWith('https://')}
          busy={add.isPending && 'url' in (add.variables ?? {})}
        >
          Add
        </Button>
      </form>
      <div className="mt-3 flex items-center gap-2 text-sm">
        <span className="text-muted">Or</span>
        <Button busy={add.isPending && 'text' in (add.variables ?? {})} onClick={() => file.current?.click()}>
          Upload its file
        </Button>
        <input
          ref={file}
          type="file"
          accept=".json,application/json"
          className="hidden"
          aria-label="The plugin’s file"
          onChange={(e) => {
            const picked = e.target.files?.[0]
            e.target.value = ''
            if (picked) void picked.text().then((text) => add.mutate({ text }))
          }}
        />
      </div>
      {add.isError && (
        <div className="mt-3">
          <Notice tone="error">
            <span className="whitespace-pre-line">{errorMessage(add.error)}</span>
          </Notice>
        </div>
      )}
    </Card>
  )
}

/** Settings → Services → Plugins: each added plugin, and adding one. */
export function PluginsPage() {
  const plugins = usePlugins()
  if (plugins.isPending) return <Spinner />
  const cards = (plugins.data ?? []).map((p) => <PluginCard key={p.id} plugin={p} />)
  return <Columns left={cards.length ? cards : <AddPluginCard />} right={cards.length ? <AddPluginCard /> : null} />
}
