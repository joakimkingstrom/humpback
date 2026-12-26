import { useChooseArtist } from '../api/myLibrary'
import { iconButton } from '../components/looks'
import { Tooltip } from '../components/Tooltip'
import { Icon } from './parts'

/** A + that adds an artist who's outside My library to it. */
export function AddToMine({ libraryId, artist, name }: { libraryId: number; artist: number; name: string }) {
  const add = useChooseArtist(libraryId)
  return (
    <Tooltip content={`Add ${name} to my library`}>
      <button
        type="button"
        aria-label={`Add ${name} to my library`}
        disabled={add.isPending}
        onPointerDown={(e) => e.stopPropagation()}
        onClick={(e) => {
          e.stopPropagation()
          add.mutate({ key: artist, choice: 'added' })
        }}
        className={iconButton}
      >
        <Icon name="plus" className="size-4" />
      </button>
    </Tooltip>
  )
}
