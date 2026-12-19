import { vi } from 'vitest'

/** jsdom draws nothing: a canvas that takes every call, and a ResizeObserver that never calls. */
export function fakeCanvas() {
  const gradient = { addColorStop: () => undefined }
  const ctx = new Proxy({} as Record<string | symbol, unknown>, {
    get(target, key) {
      if (key in target) return target[key]
      if (key === 'createRadialGradient') return () => gradient
      if (key === 'createImageData') return (w: number, h: number) => ({ data: new Uint8ClampedArray(w * h * 4), width: w, height: h })
      if (key === 'measureText') return (t: string) => ({ width: t.length * 6 })
      return () => undefined
    },
    set(target, key, value) {
      target[key] = value
      return true
    },
  })
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(ctx as unknown as CanvasRenderingContext2D)
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect() {}
    },
  )
}
