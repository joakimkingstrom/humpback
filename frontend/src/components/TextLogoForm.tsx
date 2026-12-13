import { useEffect, useId, useRef, useState } from 'react'
import { useFonts } from '../api/artwork'
import type { Schemas } from '../api/client'
import { ColorPicker } from './controls'
import { FontPicker } from './FontPicker'
import { fieldClass } from './looks'
import { Select } from './Select'
import { Switch } from './Switch'

/** A text logo: the words, how many lines, the case, the colour, a shadow and a font this server
 * offers. It's passed on as it starts (once the fonts are known), then at each change (not
 * while the text is empty). */
export function TextLogoForm({ title, onChange }: { title: string; onChange: (text: Schemas['TextLogo']) => void }) {
  const fonts = useFonts()
  const ids = useId()
  const [spec, setSpec] = useState<Schemas['TextLogo']>({
    text: title,
    font: 'Anton',
    rows: 1,
    color: '#ffffff',
    case: 'none',
    shadow: false,
  })
  // Admins choose the fonts: fall back to the first one if the default isn't offered.
  const offered = (fonts.data ?? []).flatMap((g) => g.fonts)
  const font = offered.length === 0 || offered.includes(spec.font) ? spec.font : offered[0]
  const update = (p: Partial<Schemas['TextLogo']>) => {
    const next = { ...spec, font, ...p }
    setSpec(next)
    if (next.text.trim()) onChange(next)
  }
  // (Shown at once, as it starts: there's no button to preview it.)
  const started = useRef(false)
  useEffect(() => {
    if (started.current || !fonts.isSuccess || !spec.text.trim()) return
    started.current = true
    onChange({ ...spec, font })
  }, [fonts.isSuccess, font, spec, onChange])
  const field = `w-full ${fieldClass}`
  // (The settings beside the fonts on a wide window, so the row needn't scroll.)
  return (
    <div className="grid gap-x-5 gap-y-3 lg:grid-cols-[minmax(0,24rem)_minmax(0,1fr)]">
      <div className="grid content-start gap-3 sm:grid-cols-3">
        <label className="sm:col-span-3">
          <span className="mb-1 block text-sm font-medium">Text</span>
          <input value={spec.text} maxLength={120} onChange={(e) => update({ text: e.target.value })} className={field} />
        </label>
        <div>
          <span id={`${ids}-rows`} className="mb-1 block text-sm font-medium">
            Lines
          </span>
          <Select
            labelledBy={`${ids}-rows`}
            className="w-full"
            value={spec.rows ?? 1}
            onChange={(rows) => update({ rows })}
            options={[1, 2, 3, 4].map((n) => ({ value: n, label: String(n) }))}
          />
        </div>
        <div>
          <span id={`${ids}-case`} className="mb-1 block text-sm font-medium">
            Case
          </span>
          <Select
            labelledBy={`${ids}-case`}
            className="w-full"
            value={spec.case ?? 'none'}
            onChange={(c) => update({ case: c })}
            options={[
              { value: 'none' as const, label: 'As written' },
              { value: 'upper' as const, label: 'UPPER CASE' },
              { value: 'lower' as const, label: 'lower case' },
            ]}
          />
        </div>
        <div>
          <span className="mb-1 block text-sm font-medium">Colour</span>
          <ColorPicker label="Text colour" value={spec.color ?? '#ffffff'} onChange={(color) => update({ color })} />
        </div>
        <div>
          <span id={`${ids}-shadow`} className="mb-1 block text-sm font-medium">
            Shadow
          </span>
          <Switch labelledBy={`${ids}-shadow`} on={spec.shadow ?? false} onChange={(shadow) => update({ shadow })} />
        </div>
      </div>
      <div>
        <span id={`${ids}-font`} className="mb-1 block text-sm font-medium">
          Font
        </span>
        <FontPicker value={font} onChange={(f) => update({ font: f })} height="max-h-44" />
      </div>
    </div>
  )
}
