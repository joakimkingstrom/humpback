import { PageName } from '../pageName'
import { NewButton } from '../components/NewButton'
import { ShareLinksList } from '../components/SharingSettings'
import { useLibrary } from '../components/useLibrary'
import { YourMixes } from '../components/YourMixes'
import { Help } from '../components/ui'

/** Play → Mixes → Share: mix tapes and CDs to give someone (recorded here, saved to carry on
 * with), and the links made, an album's, a track's or a mix's, that play without logging in. */
export function ShareMixesPage() {
  const { active, blocker } = useLibrary()
  if (blocker) return blocker
  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="font-display text-3xl font-bold tracking-tight">
          <Help text="Create a mix tape or CD for someone, with a note and a picture. They play it from its link, without signing in. Links you’ve shared are listed here too.">
            Share
          </Help>
        </h1>
        <PageName name="Share" />
        <div className="flex flex-wrap gap-2">
          <NewButton to="/play/mixtape/new?kind=tape" label="Record a mix tape" />
          <NewButton to="/play/mixtape/new?kind=cd" label="Burn a CD" />
        </div>
      </div>
      <YourMixes libraryId={active!.id} />
      {/* (Its own card, titled "Your public links".) */}
      <section aria-label="Your links">
        <ShareLinksList all={false} />
      </section>
    </div>
  )
}
