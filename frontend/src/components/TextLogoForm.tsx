import { useEffect, useId, useRef, useState } from 'react'
import { useFonts } from '../api/artwork'
import type { Schemas } from '../api/client'
import { ColorPicker } from './controls'
import { FontPicker } from './FontPicker'
import { fieldClass } from './looks'
import { Segmented, Toggles } from './Segmented'
import { Select } from './Select'
import { Switch } from './Switch'

type Style = 'bold' | 'italic' | 'underline'
type Align = Schemas['TextLogo']['align']

// Lines of text, set to one side or the middle.
const ALIGN_ICONS: Record<Align, string> = {
  left: 'M4 6h16M4 12h10M4 18h14',
  center: 'M4 6h16M7 12h10M5 18h14',
  right: 'M4 6h16M10 12h10M6 18h14',
}
const ALIGN_NAMES: Record<Align, string> = { left: 'Left', center: 'Centre', right: 'Right' }
const STYLE_NAMES: Record<Style, string> = { bold: 'Bold', italic: 'Italic', underline: 'Underline' }

function AlignIcon({ d }: { d: string }) {
  return (
    <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden>
      <path d={d} />
    </svg>
  )
}

/** A text logo: the words, how many lines and how they line up, the case, bold, italic and
 * underline, the colour, an outline, a shadow and a font this server offers (bold and italic only
 * where the font has its own). It's passed on as it starts (once the fonts are known), then at each change (not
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
    shadow: true,
    align: 'center',
    bold: false,
    italic: false,
    underline: false,
    outline: false,
    outline_color: '#000000',
  })
  // Admins choose the fonts: fall back to the first one if the default isn't offered.
  const offered = (fonts.data ?? []).flatMap((g) => g.fonts)
  const font = offered.length === 0 || offered.includes(spec.font) ? spec.font : offered[0]
  // Which of bold and italic the font has (not known: both offered).
  const stylesOf = (name: string) => fonts.data?.find((g) => g.fonts.includes(name))?.styles?.[name]
  const has = stylesOf(font)
  const lacking = (style: 'bold' | 'italic', bold: boolean, italic: boolean): string | null => {
    if (!has) return null
    if (style === 'bold' ? !has.bold : !has.italic) return `${font} has no ${style} style.`
    return bold && italic && !has.bold_italic ? `${font} has no bold italic style.` : null
  }
  const update = (p: Partial<Schemas['TextLogo']>) => {
    const next = { ...spec, font, ...p }
    // (Another font: what it hasn't of bold and italic is let go.)
    const s = p.font ? stylesOf(p.font) : undefined
    if (s) {
      if (next.bold && next.italic && !s.bold_italic) next.italic = false
      if (next.bold && !s.bold) next.bold = false
      if (next.italic && !s.italic) next.italic = false
    }
    setSpec(next)
    if (next.text.trim()) onChange(next)
  }
  const styleTips = Object.fromEntries(
    (['bold', 'italic', 'underline'] as const).map((k) => [
      k,
      (k !== 'underline' && lacking(k, k === 'bold' || spec.bold, k === 'italic' || spec.italic)) || STYLE_NAMES[k],
    ]),
  ) as Record<Style, string>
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
          <Switch labelledBy={`${ids}-shadow`} on={spec.shadow ?? true} onChange={(shadow) => update({ shadow })} />
        </div>
        <div>
          <span className="mb-1 block text-sm font-medium">Alignment</span>
          <Segmented
            label="Alignment"
            value={spec.align ?? 'center'}
            onChange={(align) => update({ align })}
            options={(['left', 'center', 'right'] as const).map((a) => [a, <AlignIcon key={a} d={ALIGN_ICONS[a]} />])}
            tips={ALIGN_NAMES}
          />
        </div>
        <div>
          <span className="mb-1 block text-sm font-medium">Style</span>
          <Toggles
            label="Style"
            on={(['bold', 'italic', 'underline'] as const).filter((k) => spec[k])}
            onToggle={(k, on) => update({ [k]: on })}
            options={[
              [
                'bold',
                <span key="b" className="font-bold">
                  B
                </span>,
              ],
              [
                'italic',
                <span key="i" className="font-serif italic">
                  I
                </span>,
              ],
              [
                'underline',
                <span key="u" className="underline">
                  U
                </span>,
              ],
            ]}
            tips={styleTips}
            disabled={{
              bold: !spec.bold && !!lacking('bold', true, spec.italic),
              italic: !spec.italic && !!lacking('italic', spec.bold, true),
            }}
          />
        </div>
        <div>
          <span id={`${ids}-outline`} className="mb-1 block text-sm font-medium">
            Outline
          </span>
          <div className="flex items-center gap-2">
            <Switch labelledBy={`${ids}-outline`} on={spec.outline ?? false} onChange={(outline) => update({ outline })} />
            {spec.outline && (
              <ColorPicker label="Outline colour" value={spec.outline_color ?? '#000000'} onChange={(c) => update({ outline_color: c })} />
            )}
          </div>
        </div>
      </div>
      {/* (Beside the rest, the fonts fill the height the rest takes, and scroll past that.) */}
      <div className="flex flex-col">
        <span id={`${ids}-font`} className="mb-1 block text-sm font-medium">
          Font
        </span>
        <div className="relative lg:min-h-44 lg:flex-1">
          <FontPicker
            value={font}
            onChange={(f) => update({ font: f })}
            height="max-h-44 content-start lg:absolute lg:inset-0 lg:max-h-none"
            sample={title}
          />
        </div>
      </div>
    </div>
  )
}
