import { fontPreviewUrl, useFonts } from '../api/artwork'
import type { ArtStyle } from '../api/playlistArt'
import { BACKGROUNDS, coloursUsed } from '../artStyles'
import { Segmented } from './Segmented'
import { ColorPicker } from './controls'

const PATTERNS: [ArtStyle['pattern'], string][] = [
  ['stripes', 'Stripes'],
  ['dots', 'Dots'],
  ['grid', 'Grid'],
  ['rings', 'Rings'],
]
const SIZES: [ArtStyle['text_size'], string][] = [
  ['smaller', 'Smaller'],
  ['normal', 'Normal'],
  ['larger', 'Larger'],
]
const CASES: [ArtStyle['text_case'], string][] = [
  ['none', 'As typed'],
  ['upper', 'UPPER'],
  ['lower', 'lower'],
]
const POSITIONS: [ArtStyle['position'], string][] = [
  ['center', 'Middle'],
  ['bottomleft', 'Bottom left'],
  ['topleft', 'Top left'],
]

/** The colours of a style: three pickers (as many as its background uses). */
export function ColourPickers({ style, onChange }: { style: ArtStyle; onChange: (colors: string[]) => void }) {
  const colours = style.colors ?? ['#f2ad45', '#d95926', '#3a1c4a']
  const used = coloursUsed(style)
  return (
    <div className="flex flex-wrap gap-4">
      {colours.slice(0, Math.max(used, 1)).map((c, i) => (
        <ColorPicker key={i} value={c} label={`Colour ${i + 1}`} onChange={(hex) => onChange(colours.map((x, j) => (j === i ? hex : x)))} />
      ))}
    </div>
  )
}

function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <div className="space-y-1.5">
      <span className="block text-sm font-medium">{label}</span>
      {children}
      {hint && <span className="block text-xs text-muted">{hint}</span>}
    </div>
  )
}

/** Everything about a style: background, colours, font, and how the name looks. */
export function ArtStyleEditor({ style, onChange }: { style: ArtStyle; onChange: (style: ArtStyle) => void }) {
  const fonts = useFonts()
  const set = (patch: Partial<ArtStyle>) => onChange({ ...style, ...patch })
  const families = (fonts.data ?? []).flatMap((g) => g.fonts)
  const used = coloursUsed(style)
  return (
    <div className="space-y-5">
      <Field label="Background">
        <Segmented
          label="Background"
          value={style.background}
          options={BACKGROUNDS}
          onChange={(background) => set({ background })}
          className="grid! w-full grid-cols-[repeat(auto-fit,minmax(7.5rem,1fr))]"
        />
        {style.background === 'pattern' && (
          <div className="pt-1">
            <Segmented label="Pattern" value={style.pattern} options={PATTERNS} onChange={(pattern) => set({ pattern })} />
          </div>
        )}
      </Field>
      {used > 0 ? (
        <Field
          label="Colours"
          hint={
            used === 1
              ? 'A solid background uses the first colour.'
              : used === 2
                ? 'A pattern uses the first two; "New background" may swap them with the third.'
                : 'All three, in an order and angle each image picks.'
          }
        >
          <ColourPickers style={style} onChange={(colors) => set({ colors })} />
        </Field>
      ) : (
        <p className="text-xs text-muted">
          {style.background === 'covers'
            ? 'The album covers of the playlist’s tracks, nine of them, darkened a little.'
            : 'A photo of the playlist’s artist from fanart.tv, picked at random (or chosen for a playlist). Without one, a gradient.'}
        </p>
      )}
      <Field label="Font">
        <div className="grid max-h-56 grid-cols-2 gap-1.5 overflow-y-auto pr-1 sm:grid-cols-3" role="group" aria-label="Font">
          {families.map((f) => {
            const on = style.font === f
            return (
              <button
                key={f}
                type="button"
                aria-pressed={on}
                aria-label={f}
                title={f}
                onClick={() => set({ font: f })}
                className={`flex h-12 items-center justify-center rounded-lg border px-2 ${on ? 'border-accent bg-surface-2' : 'border-border hover:bg-surface-2'}`}
              >
                <img src={fontPreviewUrl(f, f)} alt="" loading="lazy" className="font-preview max-h-6 max-w-full object-contain" />
              </button>
            )
          })}
        </div>
      </Field>
      <div className="flex flex-wrap gap-5">
        <Field label="Text">
          <div className="flex flex-wrap items-center gap-2">
            <ColorPicker value={style.text_color} label="Text colour" onChange={(text_color) => set({ text_color })} />
            <Segmented label="Text size" value={style.text_size} options={SIZES} onChange={(text_size) => set({ text_size })} />
            <Segmented label="Letters" value={style.text_case} options={CASES} onChange={(text_case) => set({ text_case })} />
          </div>
        </Field>
        <Field label="Where">
          <Segmented label="Where" value={style.position} options={POSITIONS} onChange={(position) => set({ position })} />
        </Field>
      </div>
      <div className="flex flex-wrap gap-5 text-sm">
        <label className="inline-flex items-center gap-2">
          <input type="checkbox" checked={style.shadow} onChange={(e) => set({ shadow: e.target.checked })} />A shadow behind the letters
        </label>
        <label className="inline-flex items-center gap-2">
          <input type="checkbox" checked={style.panel} onChange={(e) => set({ panel: e.target.checked })} />A panel behind the name
        </label>
      </div>
      <label className="block space-y-1.5">
        <span className="block text-sm font-medium">Small line above the name</span>
        <input
          type="text"
          value={style.tag}
          maxLength={40}
          placeholder="None"
          onChange={(e) => set({ tag: e.target.value })}
          className="w-full rounded-lg border border-border bg-surface-2 px-3 py-2 text-sm"
        />
      </label>
    </div>
  )
}
