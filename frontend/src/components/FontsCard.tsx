import { useState } from 'react'
import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import { useMe, useSetPreferences } from '../api/hooks'
import { FONT_ROLES, type FontRole } from '../fonts'
import { FontPicker } from './FontPicker'
import { pillClass } from './looks'
import { Segmented } from './Segmented'
import { Card, Notice } from './ui'

/** Settings → You → Appearance: fonts of your own for the app's headings, its
 * names and numbers, and its text, from the fonts offered here. Kept on the account. */
export function FontsCard() {
  const me = useMe()
  const save = useSetPreferences()
  const [role, setRole] = useState<FontRole>('heading')
  const fonts = me.data?.preferences?.fonts
  const part = FONT_ROLES.find((r) => r.role === role)!
  const chosen = fonts?.[role] ?? null
  const set = (family: string | null) => save.mutate({ fonts: { heading: null, display: null, text: null, ...fonts, [role]: family } })
  return (
    <Card title="Fonts">
      <div className="space-y-4 text-sm">
        <p className="text-muted">
          Your own fonts for Humpback, saved to your account so they follow you to other devices. They come from this server, not from
          anyone else&rsquo;s.
        </p>
        <Segmented label="Which text" value={role} options={FONT_ROLES.map((r) => [r.role, r.label])} onChange={setRole} />
        <p className="text-muted">{part.about}</p>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            aria-pressed={chosen === null}
            onClick={() => set(null)}
            className={pillClass(chosen ? 'plain' : 'accent', 'md')}
          >
            Humpback&rsquo;s own ({part.own})
          </button>
          {chosen && <span className="text-muted">Now: {chosen}</span>}
        </div>
        <FontPicker value={chosen ?? ''} onChange={set} />
        {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
        <div className="space-y-1 border-t border-border pt-4" aria-label="What it looks like">
          <h2 className="text-xl">A heading like this one</h2>
          <p className="font-display text-2xl font-bold tabular-nums">Paramore · 1,234 plays</p>
          <p className="text-muted">And the text everything else is written in, like this line.</p>
        </div>
        {me.data?.is_admin && (
          <p className="text-xs text-muted">
            Which fonts are offered is an admin&rsquo;s choice:{' '}
            <Link to="/settings/explore/fonts/installed" className="text-accent underline">
              Text logo fonts
            </Link>
            .
          </p>
        )}
      </div>
    </Card>
  )
}
