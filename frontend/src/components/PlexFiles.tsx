import { useQueryClient } from '@tanstack/react-query'
import { useId, useState } from 'react'
import { useFolderSettings, useSetFolderSettings } from '../api/artwork'
import { errorMessage } from '../api/client'
import { useFilesSummary, useSetTagEditing, useStartScan } from '../api/files'
import { formatCount } from '../format'
import { fieldFrame } from './looks'
import { ScanProgress } from './MusicFiles'
import { Switch } from './Switch'
import { Button, Notice, Spinner } from './ui'

/**
 * What writing Plex's tags into the files needs of a Plex library (its owner): where its
 * music folder is here, its files read once, and changing files allowed. Only the worker
 * touches music files, so the worker checks the folder.
 */
export function PlexFiles({ libraryId }: { libraryId: number }) {
  const qc = useQueryClient()
  const folder = useFolderSettings(libraryId)
  const save = useSetFolderSettings(libraryId)
  const summary = useFilesSummary(libraryId)
  const scan = useStartScan(libraryId)
  const allow = useSetTagEditing(libraryId)
  const id = useId()
  const [form, setForm] = useState<{ plex: string; local: string } | null>(null)
  if (folder.isPending || summary.isPending) return <Spinner />
  if (folder.isError) return <Notice tone="error">{errorMessage(folder.error)}</Notice>
  if (summary.isError) return <Notice tone="error">{errorMessage(summary.error)}</Notice>
  const data = folder.data
  const s = summary.data
  const plex = form?.plex ?? data.plex_prefix ?? data.plex_root ?? ''
  const local = form?.local ?? data.local_prefix ?? ''
  const mapped = Boolean(data.plex_prefix && data.local_prefix)
  const field = `w-full ${fieldFrame} px-3 py-2 font-mono text-sm`
  return (
    <div className="space-y-4 text-sm">
      <div className="space-y-3">
        <p className="text-muted">
          Where Plex&rsquo;s music folder is here: the music is at <code>/music</code> in the <strong>worker</strong> container (
          <code>MUSIC_MOUNT</code> in <code>.env</code>).
        </p>
        <label className="block">
          <span className="mb-1 block font-medium">The music folder as Plex sees it</span>
          <input value={plex} onChange={(e) => setForm({ plex: e.target.value, local })} className={field} placeholder="/music" />
        </label>
        <label className="block">
          <span className="mb-1 block font-medium">The same folder here</span>
          <input value={local} onChange={(e) => setForm({ plex, local: e.target.value })} className={field} placeholder="/music" />
        </label>
        <Button
          size="sm"
          variant="primary"
          disabled={!form && mapped}
          busy={save.isPending}
          onClick={() =>
            save.mutate(
              { enabled: data.enabled, plex_prefix: plex.trim() || null, local_prefix: local.trim() || null },
              {
                onSuccess: () => {
                  setForm(null)
                  void qc.invalidateQueries({ queryKey: ['servers', libraryId, 'files'] })
                },
              },
            )
          }
        >
          Save
        </Button>
        {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
        {mapped && data.checking && (
          <p className="flex items-center gap-2 text-xs text-muted" role="status">
            <Spinner small /> The worker is checking the folder…
          </p>
        )}
        {mapped && !data.checking && data.problem && <Notice tone="error">{data.problem}</Notice>}
        {mapped && !data.checking && data.example && (
          <p className={`text-xs ${data.example.problem ? 'text-danger' : 'text-muted'}`}>
            Checked with {data.example.artist}: {data.example.problem ?? `${data.example.local_folder} ✓`}
          </p>
        )}
      </div>
      {s.mapped && (
        <div className="space-y-2 border-t border-border pt-3">
          {s.active ? (
            <ScanProgress active={s.active} />
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="text-muted">
                {s.files > 0
                  ? `${formatCount(s.files)} files read, ${formatCount(s.matched)} of them tracks in the Plex library.`
                  : 'The files are read once, to compare their tags with Plex. Nothing is changed by it.'}
              </span>
              <Button size="sm" busy={scan.isPending} onClick={() => scan.mutate()}>
                {s.files > 0 ? 'Read them again' : 'Read the files'}
              </Button>
            </div>
          )}
          {s.last?.status === 'failed' && !s.last.stop_requested && <Notice tone="error">Reading stopped: {s.last.error}</Notice>}
          {scan.isError && <Notice tone="error">{errorMessage(scan.error)}</Notice>}
        </div>
      )}
      {s.mapped && (
        <div className="space-y-1 border-t border-border pt-3">
          <div className="flex items-center justify-between gap-3">
            <span id={id} className="font-medium">
              Allow changing these files
            </span>
            <Switch on={s.tag_editing} labelledBy={id} disabled={allow.isPending} onChange={(on) => allow.mutate(on)} />
          </div>
          <p className="text-xs text-muted">
            The worker writes the tags you choose below; every change is recorded and can be undone, and nothing changed elsewhere is
            overwritten.
          </p>
          {allow.isError && <Notice tone="error">{errorMessage(allow.error)}</Notice>}
        </div>
      )}
    </div>
  )
}
