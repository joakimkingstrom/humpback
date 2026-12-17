import { useMusicFolders } from '../api/playlists'
import { Select } from './Select'

/** Leaving out a music folder: one of the library's, picked from a list (not typed as a
 * path). Nothing to pick when the library has only one folder, or every other one is out. */
export function FolderPick({
  libraryId,
  chosen,
  onPick,
  label = 'Leave out a folder',
}: {
  libraryId: number
  chosen: number[]
  onPick: (folder: { id: number; name: string }) => void
  label?: string
}) {
  const folders = useMusicFolders(libraryId).data ?? []
  const left = folders.filter((f) => !chosen.includes(f.id))
  // (Leaving out every folder would leave nothing.)
  if (folders.length < 2 || left.length < 2) return null
  return (
    <Select
      label={label}
      value={0}
      options={[{ value: 0, label: `${label}…` }, ...left.map((f) => ({ value: f.id, label: f.name }))]}
      onChange={(id) => {
        const folder = left.find((f) => f.id === id)
        if (folder) onPick(folder)
      }}
    />
  )
}
