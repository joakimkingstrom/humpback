/**
 * The messages a Chromecast takes: each is a length and a protocol buffer with who it's from, who
 * it's for, what it's about (a namespace), and a text, always JSON here. Only what's needed of
 * protocol buffers is written out, as the message has just these few fields.
 */

export type CastMessage = { from: string; to: string; namespace: string; text: string }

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

const text = (field: number, value: string) => {
  const data = Buffer.from(value)
  return Buffer.concat([varint((field << 3) | 2), varint(data.length), data])
}

/** A message as it's sent. */
export function packed({ from, to, namespace, text: body }: CastMessage): Buffer {
  const message = Buffer.concat([
    Buffer.from([0x08, 0x00]), // (the protocol's version: 2.1.0)
    text(2, from),
    text(3, to),
    text(4, namespace),
    Buffer.from([0x28, 0x00]), // (what's in it: text)
    text(6, body),
  ])
  if (message.length > MOST) throw new Error('Too long for the Chromecast.')
  const length = Buffer.alloc(4)
  length.writeUInt32BE(message.length)
  return Buffer.concat([length, message])
}

/** One message, without its length (null: one with something else than text in it). */
export function unpacked(data: Buffer): CastMessage | null {
  const fields = new Map<number, string>()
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
    if ((key & 7) === 0) number()
    else if ((key & 7) === 2) {
      const length = number()
      if (at + length > data.length) throw new Error('Cut short')
      fields.set(key >>> 3, data.toString('utf8', at, at + length))
      at += length
    } else throw new Error('Not a message')
  }
  const [from, to, namespace, body] = [2, 3, 4, 6].map((field) => fields.get(field))
  return from !== undefined && to !== undefined && namespace !== undefined && body !== undefined
    ? { from, to, namespace, text: body }
    : null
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
