import { Fragment } from 'react'
import { Link } from 'react-router'
import type { Schemas } from '../api/client'
import { menuProps } from '../player/quickMenu'

/**
 * Who a track is by, each artist in the library a link to their page: "Eminem and Dr. Dre feat.
 * Snoop Dogg" is three. The server says which words are whose (`parts`); without them, the whole
 * name goes to `itemKey`, if there's one.
 */
export function ArtistNames({
  libraryId,
  name,
  itemKey,
  parts,
  className = 'hover:text-text hover:underline',
  onOpen,
}: {
  libraryId: number | null
  name: string | null | undefined
  itemKey?: number | null
  parts?: Schemas['CreditPart'][]
  className?: string
  /** For a window that closes as it goes to the page: buttons, told whose. */
  onOpen?: (itemKey: number) => void
}) {
  const shown = parts?.length ? parts : name ? [{ text: name, item_key: itemKey ?? null }] : []
  return (
    <>
      {shown.map(({ text, item_key: key }, i) => {
        if (key === null) return <Fragment key={i}>{text}</Fragment>
        const menu = libraryId === null ? {} : menuProps({ kind: 'artist', libraryId, key, title: text })
        return onOpen ? (
          <button key={i} type="button" data-click="open" onClick={() => onOpen(key)} className={className} {...menu}>
            {text}
          </button>
        ) : (
          <Link key={i} to={`/library/artists/${key}`} onClick={(e) => e.stopPropagation()} className={className} {...menu}>
            {text}
          </Link>
        )
      })}
    </>
  )
}
