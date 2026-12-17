import { useId, useState } from 'react'
import { errorMessage } from '../api/client'
import { useGigSharing, useSetGigSharing } from '../api/live'
import { OwnGigDialog } from './OwnGigDialog'
import { Switch } from './Switch'
import { Button, Card, Help, Notice, Spinner } from './ui'

const NAMES: Record<string, string> = {
  own: 'Gigs you add yourself',
  calendar: 'Gigs from your calendar links',
  jambase: 'Gigs from JamBase',
  ticketmaster: 'Gigs from Ticketmaster',
  datathistle: 'Gigs from Data Thistle',
}

/**
 * Your own gigs and what you share, folded until opened: add a gig, choose which sources' gigs
 * go to other servers (any of them: a gig service's terms are told, and it's your call; a gig's
 * own share button still wins), and whether you see what theirs shared.
 */
export function GigSharingCard() {
  const sharing = useGigSharing()
  const set = useSetGigSharing()
  const [adding, setAdding] = useState(false)
  const label = useId()
  const now = sharing.data
  const chosen = (now?.sources ?? []).filter((s) => s.shared).map((s) => s.source)
  // Your own and your calendars' always; a gig service's once it has found you something.
  const may = (now?.sources ?? []).filter((s) => s.may_share && (!s.caution || s.gigs > 0 || s.shared))
  const add = (
    <Button size="sm" onClick={() => setAdding(true)}>
      Add a gig
    </Button>
  )
  // Folded away until opened (remembered); Add a gig stays in its title row either way.
  return (
    <>
      <Card
        help="Know of a gig that isn’t listed? Add it, and share it with other servers if you like."
        title="Your gigs and sharing"
        collapsible="gig-sharing"
        action={add}
        summary={add}
      >
        <div className="space-y-3 text-sm">
          {sharing.isPending ? (
            <Spinner small />
          ) : sharing.isError ? (
            <Notice tone="error">{errorMessage(sharing.error)}</Notice>
          ) : (
            now && (
              <div className="space-y-3">
                <p className="font-medium">Share with other servers</p>
                {may.map((source) => (
                  <div key={source.source} className="flex items-start gap-3">
                    <Switch
                      on={source.shared}
                      onChange={(on) =>
                        set.mutate({
                          sources: on ? [...chosen, source.source] : chosen.filter((name) => name !== source.source),
                          from_network: now.from_network,
                        })
                      }
                      labelledBy={`${label}-${source.source}`}
                      disabled={set.isPending}
                    />
                    <span>
                      <span id={`${label}-${source.source}`} className="block font-medium">
                        {source.caution ? (
                          (NAMES[source.source] ?? source.source)
                        ) : (
                          <Help text={source.why}>{NAMES[source.source] ?? source.source}</Help>
                        )}
                      </span>
                      <span className={`block text-xs ${source.caution ? 'text-warn' : 'text-muted'}`}>
                        {source.caution && `${source.why} `}
                        {source.gigs === 1 ? '1 upcoming.' : `${source.gigs} upcoming.`}
                      </span>
                    </span>
                  </div>
                ))}
                <p className="text-xs text-muted">
                  The share button on a gig overrides this for that gig. Only who’s playing, when, and where is shared: nothing about you.
                </p>
                {!now.server_on && <Notice tone="warn">An admin has turned off gig sharing, so nothing is shared for now.</Notice>}
                {now.server_on && !now.network_on && (
                  <p className="text-xs text-muted">
                    {now.friends_on
                      ? 'This server isn’t part of humpback.network, so gigs are only shared with paired servers.'
                      : 'This server isn’t part of humpback.network, so no gigs are shared yet.'}
                  </p>
                )}
                <div className="flex items-start gap-3 border-t border-border pt-3">
                  <Switch
                    on={now.from_network}
                    onChange={(on) => set.mutate({ sources: chosen, from_network: on })}
                    labelledBy={`${label}-network`}
                    disabled={set.isPending}
                  />
                  <span>
                    <span id={`${label}-network`} className="block font-medium">
                      <Help text="Gigs near you by artists you listen to. Your artists are worked out on this server and never sent anywhere.">
                        Show gigs other servers shared
                      </Help>
                    </span>
                  </span>
                </div>
                {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
              </div>
            )
          )}
        </div>
      </Card>
      {adding && <OwnGigDialog onClose={() => setAdding(false)} />}
    </>
  )
}
