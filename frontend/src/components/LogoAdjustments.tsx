import { ColorPicker, Slider } from './controls'

/** What a logo's adjustments change: its colours (every logo), and for an artist poster,
 * how it sits on its square and the square's colour. */
type Adjust = {
  contrast?: number
  invert?: boolean
  greyscale?: boolean
  white?: boolean
  tint?: string | null
  fit?: boolean
  zoom?: number
  background?: string
}

/**
 * A logo's adjustments: contrast, invert, greyscale, all white, and a tint. With `poster`
 * (an artist poster made from a logo), also fitting it with a margin, its zoom, and the
 * background colour. The same for the artist logo tool and the artist header editor.
 */
export function LogoAdjustments<T extends Adjust>({
  value,
  onChange,
  onReset,
  poster = false,
}: {
  value: T
  onChange: (p: Partial<T>) => void
  onReset: () => void
  poster?: boolean
}) {
  const change = (p: Adjust) => onChange(p as Partial<T>)
  return (
    <div>
      <div className="mb-3 flex items-center justify-between gap-3">
        <h3 className="text-sm font-semibold">Adjust</h3>
        <button type="button" className="text-xs text-muted hover:text-text" onClick={onReset}>
          Reset
        </button>
      </div>
      <div className="space-y-3">
        {poster && (
          <>
            <Toggle label="Fit with a margin (looks right on phones)" checked={value.fit ?? true} onChange={(fit) => change({ fit })} />
            <Slider
              label="Zoom"
              value={value.zoom ?? 1}
              min={0.25}
              max={4}
              step={0.05}
              disabled={value.fit ?? true}
              onChange={(zoom) => change({ zoom })}
            />
          </>
        )}
        <Slider label="Contrast" value={value.contrast ?? 1} min={0} max={3} step={0.1} onChange={(contrast) => change({ contrast })} />
        <div className="grid grid-cols-2 gap-2">
          <Toggle label="Invert" checked={value.invert ?? false} onChange={(invert) => change({ invert })} />
          <Toggle label="Greyscale" checked={value.greyscale ?? false} onChange={(greyscale) => change({ greyscale })} />
          <Toggle label="All white" checked={value.white ?? false} onChange={(white) => change({ white })} />
          <Toggle label="Tint" checked={Boolean(value.tint)} onChange={(on) => change({ tint: on ? '#d9821a' : null })} />
        </div>
        {(value.tint || poster) && (
          <div className="flex flex-wrap items-center gap-4 text-sm">
            {value.tint && (
              <span className="flex items-center gap-2">
                Tint
                <ColorPicker label="Tint colour" value={value.tint} onChange={(tint) => change({ tint })} />
              </span>
            )}
            {poster && (
              <span className="flex items-center gap-2">
                Background
                <ColorPicker
                  label="Background colour"
                  value={value.background ?? '#000000'}
                  onChange={(background) => change({ background })}
                />
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

function Toggle({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex items-center gap-2 text-sm">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  )
}
