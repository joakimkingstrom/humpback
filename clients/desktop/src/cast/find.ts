/**
 * Finding the Chromecasts on the network: a question over multicast DNS ("who has
 * _googlecast._tcp?"), which each answers with its name, its address, and its port. Asked from a
 * port of its own, so the answers come straight back and nothing else that uses mDNS (the
 * system's) is in the way.
 */
import { createSocket, type Socket } from 'node:dgram'
import { isIPv4 } from 'node:net'
import { networkInterfaces } from 'node:os'

const SERVICE = '_googlecast._tcp.local'
const GROUP = '224.0.0.251'
const PORT = 5353

const [A, PTR, TXT, SRV] = [1, 12, 16, 33]

/** A Chromecast (or a TV or speaker with Cast in it, or a group of speakers). */
export type CastDevice = {
  /** Its own, the same from day to day. */
  id: string
  /** As it's named in Google Home. */
  name: string
  model: string | null
  address: string
  port: number
  /** Whether it has a screen (a speaker hasn't, nor has a group). */
  screen: boolean
}

/** The question. */
export function question(): Buffer {
  const head = Buffer.alloc(12)
  head.writeUInt16BE(1, 4) // (one question)
  const name = SERVICE.split('.').map((part) => Buffer.concat([Buffer.from([part.length]), Buffer.from(part)]))
  const tail = Buffer.alloc(5) // (the name's end, the type, the class)
  tail.writeUInt16BE(PTR, 1)
  tail.writeUInt16BE(1, 3)
  return Buffer.concat([head, ...name, tail])
}

/** A name at `at`: its text, and where what's after it starts. (Names point back into the packet
 * to save room; a pointer only ever goes back, so a crafted one can't go round for ever.) */
function nameAt(packet: Buffer, at: number): [string, number] {
  const parts: string[] = []
  let end = -1
  let first = at
  for (;;) {
    const length = packet.readUInt8(at)
    if (length === 0) return [parts.join('.'), end < 0 ? at + 1 : end]
    if ((length & 0xc0) === 0xc0) {
      const to = packet.readUInt16BE(at) & 0x3fff
      if (to >= first) throw new Error('A name that points ahead')
      if (end < 0) end = at + 2
      at = first = to
      continue
    }
    if (length > 63 || at + 1 + length > packet.length) throw new Error('Not a name')
    parts.push(packet.toString('utf8', at + 1, at + 1 + length))
    at += 1 + length
  }
}

/** The devices an answer names (none if it's about something else, or isn't an answer). */
export function devicesIn(packet: Buffer): CastDevice[] {
  try {
    if (packet.length < 12 || !(packet.readUInt16BE(2) & 0x8000)) return []
    let at = 12
    for (let n = packet.readUInt16BE(4); n > 0; n--) at = nameAt(packet, at)[1] + 4
    const services = new Set<string>()
    const texts = new Map<string, Map<string, string>>()
    const places = new Map<string, { host: string; port: number }>()
    const addresses = new Map<string, string>()
    for (let n = packet.readUInt16BE(6) + packet.readUInt16BE(8) + packet.readUInt16BE(10); n > 0; n--) {
      const [name, after] = nameAt(packet, at)
      const type = packet.readUInt16BE(after)
      const from = after + 10
      const to = from + packet.readUInt16BE(after + 8)
      if (to > packet.length) return []
      if (type === PTR && name.toLowerCase() === SERVICE) services.add(nameAt(packet, from)[0])
      else if (type === TXT) texts.set(name, pairs(packet.subarray(from, to)))
      else if (type === SRV) places.set(name, { port: packet.readUInt16BE(from + 4), host: nameAt(packet, from + 6)[0] })
      else if (type === A && to - from === 4) addresses.set(name, [...packet.subarray(from, to)].join('.'))
      at = to
    }
    return [...services].flatMap((service) => {
      const [text, place] = [texts.get(service), places.get(service)]
      const address = place && addresses.get(place.host)
      const id = text?.get('id')
      const name = text?.get('fn')
      if (!place || !address || !id || !name) return []
      const can = Number(text?.get('ca') ?? 0) // (its abilities; the first bit: video out)
      return [{ id, name, model: text?.get('md') || null, address, port: place.port, screen: (can & 1) === 1 }]
    })
  } catch {
    return [] // (Cut short, or not DNS.)
  }
}

/** The key=value texts of a TXT record. */
function pairs(data: Buffer): Map<string, string> {
  const out = new Map<string, string>()
  for (let at = 0; at < data.length; at += 1 + data[at]) {
    const text = data.toString('utf8', at + 1, at + 1 + data[at])
    const eq = text.indexOf('=')
    if (eq > 0) out.set(text.slice(0, eq).toLowerCase(), text.slice(eq + 1))
  }
  return out
}

/** Only a device on the local network is one: an answer that names an address out on the internet
 * isn't believed. */
export function isLocal(address: string): boolean {
  if (!isIPv4(address)) return false
  const [a, b] = address.split('.').map(Number)
  return a === 10 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168) || (a === 169 && b === 254)
}

/** Look for them, asking again now and then, until it's stopped. `found` hears the whole list
 * each time there's something new in it. */
export function look(found: (devices: CastDevice[]) => void): () => void {
  const known = new Map<string, CastDevice>()
  const ours = Object.values(networkInterfaces())
    .flat()
    .filter((i) => i && i.family === 'IPv4' && !i.internal)
  const sockets: Socket[] = []
  for (const from of ours) {
    const socket = createSocket('udp4')
    // (A network that won't be asked: the others are.)
    socket.on('error', () => undefined)
    socket.on('message', (packet) => {
      let news = false
      for (const device of devicesIn(packet)) {
        if (!isLocal(device.address) || JSON.stringify(known.get(device.id)) === JSON.stringify(device)) continue
        known.set(device.id, device)
        news = true
      }
      if (news) found([...known.values()].sort((a, b) => a.name.localeCompare(b.name)))
    })
    socket.bind(0, from!.address)
    sockets.push(socket)
  }
  const ask = () => {
    for (const socket of sockets) socket.send(question(), PORT, GROUP, () => undefined)
  }
  ask()
  const soon = setTimeout(ask, 1000)
  const again = setInterval(ask, 10_000)
  return () => {
    clearTimeout(soon)
    clearInterval(again)
    for (const socket of sockets) socket.close()
  }
}
