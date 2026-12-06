import { fontPreviewUrl, useFonts } from '../api/artwork'

/** The fonts the admins offer, each shown in itself, to pick one: playlist images' and artist
 * pictures' text. `height`: how tall before it scrolls (a max-h class). */
export function FontPicker({ value, onChange, height = 'max-h-56' }: { value: string; onChange: (font: string) => void; height?: string }) {
  const fonts = useFonts()
  const families = (fonts.data ?? []).flatMap((g) => g.fonts)
  return (
    <div className={`grid ${height} grid-cols-2 gap-1.5 overflow-y-auto pr-1 sm:grid-cols-3`} role="group" aria-label="Font">
      {families.map((f) => {
        const on = value === f
        return (
          <button
            key={f}
            type="button"
            aria-pressed={on}
            aria-label={f}
            title={f}
            onClick={() => onChange(f)}
            className={`pop-pick flex h-12 items-center justify-center rounded-lg border px-2 ${on ? 'border-accent bg-surface-2' : 'border-border hover:bg-surface-2'}`}
          >
            <img src={fontPreviewUrl(f, f)} alt="" loading="lazy" className="font-preview max-h-6 max-w-full object-contain" />
          </button>
        )
      })}
    </div>
  )
}
