import { useRef, useState } from 'react'
import { errorMessage } from '../api/client'
import {
  useAddFromIndex,
  useAddPlugin,
  useChangePlugin,
  useCheckPlugin,
  usePluginIndex,
  usePlugins,
  useRemovePlugin,
  useUpdatePlugin,
  type PluginCheck,
  type PluginIndexEntry,
  type PluginInfo,
} from '../api/plugins'
import { formatCount, formatCountInText } from '../format'
import { useConfirm } from './Confirm'
import { fieldClass } from './looks'
import { Switch } from './Switch'
import { Badge, Button, Card, Columns, Notice, Spinner } from './ui'

/** What a plugin supplies and how it's asked, in a few words. */
function what(p: Pick<PluginInfo, 'kind' | 'pictures' | 'by'>): string {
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

/** What an update changes, said before it's made. */
function updateSays(plugin: PluginInfo, next: PluginIndexEntry): string {
  const said: string[] = []
  const more = next.hosts.filter((h) => !plugin.hosts.includes(h))
  const fewer = plugin.hosts.filter((h) => !next.hosts.includes(h))
  if (more.length) said.push(`It will also ask ${more.join(', ')}.`)
  if (fewer.length) said.push(`It won’t ask ${fewer.join(', ')} any more.`)
  if (next.key && !plugin.has_key) said.push('It needs a key of your own now, so it’s switched off until you enter one.')
  else if (!next.key && plugin.key) said.push('It doesn’t need a key any more, so yours is deleted.')
  else said.push(plugin.on ? 'It stays on.' : 'It stays off.')
  return said.join(' ')
}

function PluginCard({ plugin, update }: { plugin: PluginInfo; update?: PluginIndexEntry }) {
  const change = useChangePlugin(plugin.id)
  const check = useCheckPlugin(plugin.id)
  const remove = useRemovePlugin(plugin.id)
  const updating = useUpdatePlugin(plugin.id)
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
        {update && (
          <Notice>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>Version {update.version} is in the plugin index.</span>
              <Button
                variant="primary"
                busy={updating.isPending}
                onClick={() =>
                  ask({
                    title: `Update ${plugin.name} to version ${update.version}?`,
                    body: updateSays(plugin, update),
                    yes: 'Update',
                    then: () => updating.mutate(),
                  })
                }
              >
                Update
              </Button>
            </div>
          </Notice>
        )}
        {updating.isError && <Notice tone="error">{errorMessage(updating.error)}</Notice>}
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
                body: plugin.kind === 'picture' ? 'Pictures already chosen from it stay.' : 'What it found is removed too.',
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

/** One plugin the index lists: what it is, and Add (or that it's added). */
function IndexEntry({ entry }: { entry: PluginIndexEntry }) {
  const add = useAddFromIndex()
  return (
    <li className="space-y-1 py-3 first:pt-0 last:pb-0">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 space-y-0.5">
          <p className="font-medium">{entry.name}</p>
          {entry.about && <p className="text-muted">{entry.about}</p>}
          <p className="text-xs text-muted">
            {what(entry)}. Version {entry.version} by {entry.author}. Asks {entry.hosts.join(', ')}.
            {entry.key && ' Needs a key of your own.'}
          </p>
        </div>
        {entry.added ? (
          <Badge tone={entry.update ? 'accent' : 'ok'} className="shrink-0">
            {entry.update ? 'Update ready' : 'Added'}
          </Badge>
        ) : (
          <Button className="shrink-0" busy={add.isPending} onClick={() => add.mutate(entry.id)}>
            Add
          </Button>
        )}
      </div>
      {add.isError && (
        <Notice tone="error">
          <span className="whitespace-pre-line">{errorMessage(add.error)}</span>
        </Notice>
      )}
    </li>
  )
}

function IndexCard() {
  const index = usePluginIndex()
  if (index.isPending) return null
  if (index.isError) return <Notice tone="error">{errorMessage(index.error)}</Notice>
  if (index.data.url == null) return null
  return (
    <Card
      title="From the plugin index"
      help="Plugins listed in the plugin index. Each one is pinned, so what you add is exactly what the index lists, and a new version is offered as an update, never installed automatically."
    >
      {index.data.error ? (
        <Notice tone="warn">Couldn’t read the plugin index: {index.data.error}</Notice>
      ) : index.data.plugins.length === 0 ? (
        <p className="text-sm text-muted">The plugin index lists nothing yet.</p>
      ) : (
        <ul className="divide-y divide-border text-sm">
          {index.data.plugins.map((entry) => (
            <IndexEntry key={entry.id} entry={entry} />
          ))}
        </ul>
      )}
    </Card>
  )
}

function AddPluginCard() {
  const add = useAddPlugin()
  const [url, setUrl] = useState('')
  const file = useRef<HTMLInputElement>(null)
  return (
    <Card
      title="Add a plugin from elsewhere"
      help="Plugins are sources other people describe: gigs, album ratings, lyrics, texts, news, and pictures. Humpback asks only the sites a plugin names, and what it finds stays on this server."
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

/** Settings → Services → Plugins: each added plugin (with an update when the index has one),
 * and adding one from the index or elsewhere. */
export function PluginsPage() {
  const plugins = usePlugins()
  const index = usePluginIndex()
  if (plugins.isPending) return <Spinner />
  const updates = new Map((index.data?.plugins ?? []).filter((e) => e.update).map((e) => [e.id, e]))
  const cards = (plugins.data ?? []).map((p) => <PluginCard key={p.id} plugin={p} update={updates.get(p.id)} />)
  const adding = (
    <>
      <IndexCard />
      <AddPluginCard />
    </>
  )
  return <Columns left={cards.length ? cards : adding} right={cards.length ? adding : null} />
}
