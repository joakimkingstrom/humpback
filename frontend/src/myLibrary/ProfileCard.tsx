import { Link } from 'react-router'
import { useActiveLibrary } from '../api/library'
import { useMyLibrary, useRadioDegrees, useSaveMyLibrary, type MyLibrary } from '../api/myLibrary'
import { SwitchRow } from '../components/Switch'
import { Card } from '../components/ui'
import { formatCount } from '../format'
import { Degrees } from './parts'
import { isBuilt, ruleOf } from './rule'

/** You → Profile: how far My library strays, and how far radios go outside it. */
export function MyLibraryCard() {
  const { active } = useActiveLibrary()
  const mine = useMyLibrary(active?.id ?? null).data
  if (!active || !mine) return null
  return (
    <Card title="My library and radios">
      {mine.made ? (
        <Strays libraryId={active.id} mine={mine} />
      ) : (
        <p className="text-sm text-muted">
          Choose which of the server’s artists are yours, and your lists, search, and radios keep to them.{' '}
          <Link to="/library/mine" className="text-accent hover:underline">
            Create a library of my own
          </Link>
        </p>
      )}
    </Card>
  )
}

function Strays({ libraryId, mine }: { libraryId: number; mine: MyLibrary }) {
  const save = useSaveMyLibrary(libraryId)
  const radios = useRadioDegrees(libraryId)
  const rule = ruleOf(mine.rule)
  // (What's being saved shows at once.)
  const degrees = save.isPending ? save.variables.rule.degrees! : rule.degrees
  const radio = radios.isPending ? radios.variables : mine.radio_degrees
  return (
    <div className="space-y-5 text-sm">
      <p className="text-muted">
        {`${formatCount(mine.artists)} ${mine.artists === 1 ? 'artist' : 'artists'} · ${formatCount(mine.tracks)} tracks. `}
        <Link to="/library/mine" className="text-accent hover:underline">
          Change what’s in it
        </Link>
      </p>
      {rule.way === 'chosen' && isBuilt(rule) && (
        <Degrees
          label="How far my library strays"
          help="Zero is only what you chose. Each degree goes on to the artists those sound like."
          value={degrees}
          onChange={(to) => save.mutate({ rule: { ...rule, degrees: to }, radio_degrees: mine.radio_degrees })}
        />
      )}
      {/* (With everything in but those left out, there's nowhere further to go.) */}
      {rule.way === 'chosen' && (
        <>
          <SwitchRow label="Radios stray as far as my library" on={radio === null} onChange={(same) => radios.mutate(same ? null : 0)} />
          {radio !== null && (
            <Degrees
              label="How far radios stray"
              help="Counted from your library: zero keeps radios inside it."
              none="Only my library"
              value={radio}
              onChange={(to) => radios.mutate(to)}
            />
          )}
        </>
      )}
    </div>
  )
}
