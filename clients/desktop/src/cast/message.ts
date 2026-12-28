/**
 * The messages a Chromecast takes: each is a length and a protocol buffer with who it's from, who
 * it's for, what it's about (a namespace), and what it says: a text, always JSON here, or bytes
 * (only to prove what it is: genuine.ts). Only what's needed of protocol buffers is written out,
 * as the message has just these few fields.
 */

export type CastMessage = { from: string; to: string; namespace: string } & (
  { text: string; bytes?: undefined } | { bytes: Buffer; text?: undefined }
)

/** The most a message may be, as Chromecasts have it. */
export const MOST = 64 * 1024

function varint(n: number): Buffer {
  const out: number[] = []
  while (n > 0x7f) {
    out.push((n & 0x7f) | 0x80)
    n >>>= 7
  }
  return Buffer.from([...out, n])
}

/** A field of a protocol buffer: a number, a text, or bytes. */
export function field(number: number, value: number | string | Buffer): Buffer {
  if (typeof value === 'number') return Buffer.concat([varint(number << 3), varint(value)])
  const data = Buffer.from(value)
  return Buffer.concat([varint((number << 3) | 2), varint(data.length), data])
}

/** What's in a protocol buffer, field by field (numbers and bytes: all a Chromecast's have). */
export function fields(data: Buffer): { number: number; value: number | Buffer }[] {
  const out: { number: number; value: number | Buffer }[] = []
  let at = 0
  const number = () => {
    let [n, shift] = [0, 0]
    for (;;) {
      if (at >= data.length || shift > 28) throw new Error('Cut short')
      const byte = data[at++]
      n |= (byte & 0x7f) << shift
      if (!(byte & 0x80)) return n >>> 0
      shift += 7
    }
  }
  while (at < data.length) {
    const key = number()
    if ((key & 7) === 0) out.push({ number: key >>> 3, value: number() })
    else if ((key & 7) === 2) {
      const length = number()
      if (at + length > data.length) throw new Error('Cut short')
      out.push({ number: key >>> 3, value: data.subarray(at, at + length) })
      at += length
    } else throw new Error('Not a message')
  }
  return out
}

/** A message as it's sent. */
export function packed({ from, to, namespace, text, bytes }: CastMessage): Buffer {
  const message = Buffer.concat([
    field(1, 0), // (the protocol's version: 2.1.0)
    field(2, from),
    field(3, to),
    field(4, namespace),
    field(5, bytes ? 1 : 0), // (what's in it: bytes, or text)
    bytes ? field(7, bytes) : field(6, text),
  ])
  if (message.length > MOST) throw new Error('Too long for the Chromecast.')
  const length = Buffer.alloc(4)
  length.writeUInt32BE(message.length)
  return Buffer.concat([length, message])
}

/** One message, without its length (null: one that isn't whole). */
export function unpacked(data: Buffer): CastMessage | null {
  const found = new Map(fields(data).map((f) => [f.number, f.value]))
  const text = (number: number) => {
    const value = found.get(number)
    return Buffer.isBuffer(value) ? value.toString('utf8') : undefined
  }
  const [from, to, namespace, body, bytes] = [text(2), text(3), text(4), text(6), found.get(7)]
  if (from === undefined || to === undefined || namespace === undefined) return null
  if (found.get(5) === 1) return Buffer.isBuffer(bytes) ? { from, to, namespace, bytes } : null
  return body !== undefined ? { from, to, namespace, text: body } : null
}

/** Takes what comes over the line, however it's cut up, and gives the messages in it. */
export function reader(heard: (message: CastMessage) => void): (data: Buffer) => void {
  let left: Buffer = Buffer.alloc(0)
  return (data) => {
    left = Buffer.concat([left, data])
    while (left.length >= 4) {
      const length = left.readUInt32BE(0)
      if (length > MOST) throw new Error('Too long to be from a Chromecast')
      if (left.length < 4 + length) return
      const message = unpacked(left.subarray(4, 4 + length))
      left = left.subarray(4 + length)
      if (message) heard(message)
    }
  }
}
