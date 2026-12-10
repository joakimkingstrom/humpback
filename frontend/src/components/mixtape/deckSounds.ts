/**
 * A cassette deck's sounds, made here with Web Audio (no files), as in the Play mockup: a key
 * going down, the case's plastic click, the tape winding (fast forward and rewind), the strain
 * when it reaches the end, and the key popping up.
 */

let ctx: AudioContext | null = null
let noise: AudioBuffer | null = null

/** The deck's own audio context (made on the first sound, which is always from a click). */
function audio(): AudioContext | null {
  if (typeof window === 'undefined' || !('AudioContext' in window)) return null
  if (!ctx) {
    ctx = new AudioContext()
    const length = ctx.sampleRate * 2
    noise = ctx.createBuffer(1, length, ctx.sampleRate)
    const d = noise.getChannelData(0)
    for (let k = 0; k < length; k++) d[k] = Math.random() * 2 - 1
  }
  if (ctx.state === 'suspended') void ctx.resume()
  return ctx
}

function burst(a: AudioContext, t0: number, freq: number, q: number, gain: number, dur: number) {
  const n = a.createBufferSource()
  n.buffer = noise
  const f = a.createBiquadFilter()
  f.type = 'bandpass'
  f.frequency.value = freq
  f.Q.value = q
  const g = a.createGain()
  g.gain.setValueAtTime(gain, t0)
  g.gain.exponentialRampToValueAtTime(0.0008, t0 + dur)
  n.connect(f).connect(g).connect(a.destination)
  n.start(t0, Math.random())
  n.stop(t0 + dur + 0.02)
}

function thud(a: AudioContext, t0: number, from: number, to: number, gain: number, dur: number) {
  const o = a.createOscillator()
  o.frequency.setValueAtTime(from, t0)
  o.frequency.exponentialRampToValueAtTime(to, t0 + dur)
  const g = a.createGain()
  g.gain.setValueAtTime(gain, t0)
  g.gain.exponentialRampToValueAtTime(0.0008, t0 + dur)
  o.connect(g).connect(a.destination)
  o.start(t0)
  o.stop(t0 + dur + 0.02)
}

/** A key going down: a short, bright double click. */
export function keyClunk(k = 1) {
  const a = audio()
  if (!a) return
  const t0 = a.currentTime + 0.005
  burst(a, t0, 4200, 2, 0.3 * k, 0.02)
  burst(a, t0, 1600, 1.5, 0.2 * k, 0.03)
  thud(a, t0, 400, 200, 0.15 * k, 0.05)
  burst(a, t0 + 0.015, 2600, 2, 0.28 * k, 0.03)
  thud(a, t0 + 0.015, 300, 120, 0.15 * k, 0.06)
}

/** The case opening, or the cassette put down. */
export function plasticClick() {
  const a = audio()
  if (!a) return
  const t0 = a.currentTime + 0.005
  burst(a, t0, 3400, 5, 0.22, 0.025)
  burst(a, t0 + 0.03, 2600, 6, 0.12, 0.03)
}

/** The key popping up at the end of the tape. */
export function endClunk() {
  const a = audio()
  if (!a) return
  const t0 = a.currentTime + 0.005
  thud(a, t0, 140, 50, 0.45, 0.16)
  burst(a, t0, 2300, 2, 0.35, 0.03)
  burst(a, t0 + 0.015, 4200, 3, 0.22, 0.025)
  thud(a, t0 + 0.015, 260, 90, 0.25, 0.08)
  burst(a, t0 + 0.05, 900, 3, 0.12, 0.05)
}

type Wind = {
  a: AudioContext
  out: GainNode
  motor: OscillatorNode
  body: BiquadFilterNode
  chatter: GainNode
  hiss: GainNode
  r1: GainNode
  r2: GainNode
  nodes: AudioScheduledSourceNode[]
  dir: 'ff' | 'rew'
}
let wind: Wind | null = null

/**
 * Winding, as a cassette player rewinds: a quiet, steady motor hum (about 165 Hz, with
 * overtones near 520, 990 and 1750 Hz), the gears chattering (34 Hz) and the reels wobbling
 * (6 Hz), a little hiss and rumble. It spins up a touch louder, then settles.
 */
export function windStart(dir: 'ff' | 'rew') {
  windStop(true)
  const a = audio()
  if (!a || !noise) return
  const t0 = a.currentTime
  const g = (v: number) => {
    const x = a.createGain()
    x.gain.value = v
    return x
  }
  const f = (type: BiquadFilterType, freq: number, q?: number) => {
    const x = a.createBiquadFilter()
    x.type = type
    x.frequency.value = freq
    if (q) x.Q.value = q
    return x
  }
  const out = g(0)
  out.gain.setValueAtTime(0, t0)
  out.gain.linearRampToValueAtTime(0.34, t0 + 0.08)
  out.gain.setTargetAtTime(0.17, t0 + 0.3, 0.45)
  out.connect(a.destination)
  const am = g(1) // (pulsed by the chatter and the wobble)
  am.connect(out)
  const motor = a.createOscillator()
  motor.type = 'sawtooth'
  motor.frequency.setValueAtTime(110, t0)
  motor.frequency.exponentialRampToValueAtTime(165, t0 + 0.3)
  const body = f('bandpass', 520, 0.8)
  motor.connect(body).connect(g(0.55)).connect(am)
  const r1 = g(0.5)
  motor
    .connect(f('bandpass', 990, 4))
    .connect(r1)
    .connect(am)
  const r2 = g(0.45)
  motor
    .connect(f('bandpass', 1750, 8))
    .connect(r2)
    .connect(am)
  const n = a.createBufferSource()
  n.buffer = noise
  n.loop = true
  const hiss = g(0.05)
  n.connect(f('bandpass', 2300, 0.9))
    .connect(hiss)
    .connect(am)
  n.connect(f('lowpass', 110)).connect(g(0.35)).connect(am)
  const ch = a.createOscillator()
  ch.frequency.value = 34
  const chatter = g(0.22)
  ch.connect(chatter).connect(am.gain)
  const wb = a.createOscillator()
  wb.frequency.value = 6.2
  wb.connect(g(0.12)).connect(am.gain)
  for (const x of [motor, n, ch, wb]) x.start()
  wind = { a, out, motor, body, chatter, hiss, r1, r2, nodes: [motor, n, ch, wb], dir }
}

/** As the tape winds on (0 to 1 through the side): the pitch barely changes. */
export function windPitch(f: number) {
  if (wind) wind.motor.frequency.setTargetAtTime(162 + 6 * (wind.dir === 'ff' ? f : 1 - f), wind.a.currentTime, 0.6)
}

export function windStop(quick = false) {
  if (!wind) return
  const w = wind
  const t0 = w.a.currentTime
  wind = null
  w.out.gain.cancelScheduledValues(t0)
  w.out.gain.setValueAtTime(w.out.gain.value, t0)
  w.out.gain.linearRampToValueAtTime(0, t0 + (quick ? 0.04 : 0.25))
  w.motor.frequency.setTargetAtTime(60, t0, 0.1)
  for (const x of w.nodes) x.stop(t0 + (quick ? 0.06 : 0.3))
}

/** The end of the tape: it pulls tight, and the motor groans against it, lower and louder. */
export function windStrain() {
  if (!wind) return
  const w = wind
  const t0 = w.a.currentTime
  w.out.gain.cancelScheduledValues(t0)
  w.out.gain.setValueAtTime(w.out.gain.value, t0)
  w.out.gain.linearRampToValueAtTime(0.42, t0 + 0.12)
  w.motor.frequency.cancelScheduledValues(t0)
  w.motor.frequency.setTargetAtTime(78, t0, 0.08)
  w.body.frequency.setTargetAtTime(400, t0, 0.1)
  w.body.Q.setTargetAtTime(2.2, t0, 0.1)
  for (const x of [w.chatter, w.hiss, w.r2]) x.gain.setTargetAtTime(0, t0, 0.06)
  w.r1.gain.setTargetAtTime(0.15, t0, 0.1)
}
