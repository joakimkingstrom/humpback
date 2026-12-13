import { errorMessage } from '../api/client'
import { useOpenNetwork, useOpenPictures, useSetOpenPictures } from '../api/federation'
import { formatCount } from '../format'
import { SwitchRow } from './Switch'
import { Card, Notice, Spinner } from './ui'

/**
 * Which of fanart.tv's pictures people chose for artists, over humpback.network: counted for
 * what's popular, which is what a library's headers go by where nobody here chose one. A
 * picture isn't a fact, so nothing is agreed on. Shown while this server takes part.
 */
export function OpenPicturesCard({ className = '' }: { className?: string }) {
  const open = useOpenNetwork()
  const found = useOpenPictures(open.data?.on === true)
  const set = useSetOpenPictures()
  if (!open.data?.on) return null
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <Card
      title="Artists’ pictures"
      help="Servers pass on which of fanart.tv’s header pictures and logos their people chose for an artist, and the part of the picture they showed. Each server is counted once, and the most chosen come first in the header editor. Where nobody here chose a header, the library’s setting picks from them. A choice made here always stays."
      className={className}
    >
      <div className="space-y-3 text-sm">
        <p>
          {now.artists > 0
            ? `${formatCount(now.servers)} ${now.servers === 1 ? 'server has' : 'servers have'} said which pictures they chose for ${formatCount(now.artists)} ${now.artists === 1 ? 'artist' : 'artists'} here.`
            : 'No other server has said which pictures it chose for the artists here yet.'}
        </p>
        <SwitchRow
          className="border-t border-border pt-3"
          label="Count the pictures other servers chose"
          help="Their choices are asked a bucket at a time, which says nothing of what this library holds."
          on={now.take}
          onChange={(on) => set.mutate({ take: on })}
          disabled={set.isPending}
        />
        <SwitchRow
          label="Give the pictures your people chose"
          help="Only choices of fanart.tv’s pictures, by number. Uploads and pictures from the image search stay here, and nothing counted from other servers is passed on."
          note={`${formatCount(now.given)} ${now.given === 1 ? 'artist' : 'artists'} so far`}
          on={now.give}
          onChange={(on) => set.mutate({ give: on })}
          disabled={set.isPending}
        />
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
