import type { MixLook } from './mixtape'

/**
 * How a mix tape sounds (tape-sound.html in the mockups is the lab it was tuned in): the music
 * runs through a cassette between the stream and the speakers. The chain (Web Audio): warmth (a
 * soft, slightly lopsided curve) → the head bump (a low shelf near 85 Hz) → the top rolling off
 * → wow and flutter (a delay whose length wobbles: the pitch drifts) → a narrower stereo, the
 * channels bleeding into each other → hiss under it, and now and then a dropout. Whoever listens
 * can switch it off: then it's the clean file.
 */

type Preset = {
  drive: number
  lopside: number
  bump: number
  top: number
  wow: number
  flutter: number
  hiss: number
  width: number
  bleed: number
  drops: number
}

export const TAPE_PRESETS: Record<MixLook['sound'], Preset> = {
  chrome: { drive: 1.6, lopside: 0.04, bump: 1, top: 15500, wow: 0.05, flutter: 0.03, hiss: -68, width: 92, bleed: 3, drops: 0 },
  played: { drive: 2.6, lopside: 0.08, bump: 1.6, top: 12500, wow: 0.12, flutter: 0.07, hiss: -60, width: 85, bleed: 6, drops: 0 },
  loved: { drive: 3.5, lopside: 0.09, bump: 2, top: 9100, wow: 0.24, flutter: 0.1, hiss: -56, width: 76, bleed: 10, drops: 2 },
}

/** The warmth's curve: tanh, pushed a little off centre for even harmonics. */
export function warmth(drive: number, lop: number, n = 2048): Float32Array<ArrayBuffer> {
  const c = new Float32Array(n)
  const norm = Math.tanh(drive * (1 + lop))
  const off = Math.tanh(drive * lop)
  for (let k = 0; k < n; k++) {
    const x = (k / (n - 1)) * 2 - 1
    c[k] = (Math.tanh(drive * (x + lop)) - off) / norm
  }
  return c
}

export type TapeSound = {
  /** On (the tape) or off (the clean file). */
  set: (on: boolean) => void
  /** Whether the music is playing (the hiss and dropouts only then). */
  playing: (on: boolean) => void
  close: () => void
}

/** Put the tape between an audio element and the speakers (null where Web Audio can't). */
export function tapeSound(el: HTMLMediaElement, sound: MixLook['sound'], on: boolean): TapeSound | null {
  if (typeof window === 'undefined' || !('AudioContext' in window)) return null
  const P = TAPE_PRESETS[sound]
  const ctx = new AudioContext()
  const g = (v = 1) => {
    const n = ctx.createGain()
    n.gain.value = v
    return n
  }
  const filter = (type: BiquadFilterType, freq: number, q: number) => {
    const f = ctx.createBiquadFilter()
    f.type = type
    f.frequency.value = freq
    f.Q.value = q
    return f
  }
  const input = ctx.createMediaElementSource(el)
  const dry = g(on ? 0 : 1)
  const wet = g(on ? 1 : 0)
  const out = g(1)
  const pre = g(1)
  const shaper = ctx.createWaveShaper()
  shaper.oversample = '4x'
  shaper.curve = warmth(P.drive, P.lopside)
  const post = g(1 / (1 + (P.drive - 1) * 0.12)) // (about as loud as the clean file)
  const bump = filter('lowshelf', 85, 1)
  bump.gain.value = P.bump
  const dip = filter('peaking', 7000, 0.7)
  dip.gain.value = (-(20000 - P.top) / 14000) * 2.5
  const top = filter('lowpass', P.top, 0.6)
  const topHigh = Math.min(20000, P.top * 1.4)
  const top2 = filter('lowpass', topHigh, 0.5)
  // Wow and flutter: the delay's length wobbles. A pitch drift p (a fraction) at f Hz is a delay
  // swinging ± p / (2πf) seconds.
  const delay = ctx.createDelay(0.1)
  delay.delayTime.value = 0.012
  const oscillators: OscillatorNode[] = []
  const lfo = (f: number, pct: number, type: OscillatorType = 'sine') => {
    const o = ctx.createOscillator()
    o.type = type
    o.frequency.value = f
    o.connect(g(pct / 100 / (2 * Math.PI * f))).connect(delay.delayTime)
    o.start()
    oscillators.push(o)
  }
  lfo(0.55, P.wow * 0.7)
  lfo(0.17, P.wow * 0.5)
  lfo(7.3, P.flutter * 0.8)
  lfo(11.9, P.flutter * 0.35, 'triangle')
  // Stereo: narrower, and bleeding.
  const split = ctx.createChannelSplitter(2)
  const merge = ctx.createChannelMerger(2)
  const w = P.width / 100
  const b = P.bleed / 100
  const same = ((1 + w) / 2) * (1 - b) + b * 0.5
  const other = ((1 - w) / 2) * (1 - b) + b * 0.5
  const LL = g(same)
  const LR = g(other)
  const RL = g(other)
  const RR = g(same)
  split.connect(LL, 0)
  split.connect(LR, 0)
  split.connect(RL, 1)
  split.connect(RR, 1)
  LL.connect(merge, 0, 0)
  RL.connect(merge, 0, 0)
  LR.connect(merge, 0, 1)
  RR.connect(merge, 0, 1)
  const drop = g(1)
  // Hiss: noise shaped like tape's (most of it up high), in stereo.
  const length = ctx.sampleRate * 3
  const buffer = ctx.createBuffer(2, length, ctx.sampleRate)
  for (let c = 0; c < 2; c++) {
    const d = buffer.getChannelData(c)
    for (let k = 0; k < length; k++) d[k] = Math.random() * 2 - 1
  }
  const noise = ctx.createBufferSource()
  noise.buffer = buffer
  noise.loop = true
  const shape = filter('peaking', 5000, 0.5)
  shape.gain.value = 4
  const hissLevel = P.hiss <= -90 ? 0 : 10 ** (P.hiss / 20)
  const hiss = g(0)
  noise
    .connect(filter('highpass', 900, 0.7))
    .connect(shape)
    .connect(hiss)
    .connect(top2)
  noise.start()

  input.connect(dry).connect(out)
  input.connect(pre).connect(shaper).connect(post).connect(bump).connect(dip).connect(top).connect(delay).connect(split)
  merge.connect(top2).connect(drop).connect(wet).connect(out)
  out.connect(ctx.destination)

  let isOn = on
  let isPlaying = false
  const level = () => {
    const t = ctx.currentTime
    wet.gain.setTargetAtTime(isOn ? 1 : 0, t, 0.015)
    dry.gain.setTargetAtTime(isOn ? 0 : 1, t, 0.015)
    hiss.gain.setTargetAtTime(isOn && isPlaying ? hissLevel : 0, t, 0.015)
  }
  // Now and then, for a moment, the top and the level dip.
  let timer = 0
  const dropouts = () => {
    if (!P.drops) return
    timer = window.setTimeout(
      () => {
        if (isOn && isPlaying) {
          const t = ctx.currentTime
          const d = 0.05 + Math.random() * 0.12
          const deep = 0.35 + Math.random() * 0.4
          drop.gain.setTargetAtTime(1 - deep, t, 0.008)
          drop.gain.setTargetAtTime(1, t + d, 0.03)
          top2.frequency.setTargetAtTime(2500, t, 0.008)
          top2.frequency.setTargetAtTime(topHigh, t + d, 0.05)
        }
        dropouts()
      },
      (60 / P.drops) * (0.4 + Math.random() * 1.2) * 1000,
    )
  }
  dropouts()
  return {
    set: (v) => {
      isOn = v
      level()
    },
    playing: (v) => {
      isPlaying = v
      if (v && ctx.state === 'suspended') void ctx.resume()
      level()
    },
    close: () => {
      window.clearTimeout(timer)
      for (const o of oscillators) o.stop()
      noise.stop()
      void ctx.close()
    },
  }
}
