/**
 * Whether what answers is a real Chromecast (or a TV or speaker Google lets take casts), asked
 * before it's sent anything else. A device signs its own certificate for the line, so that says
 * nothing. But each has a key of its own from the factory, with a certificate that leads back to
 * Google's (roots.ts). So it's sent a few random bytes, and signs those together with the line's
 * certificate: only a real one can, and only for its own line, so nothing in between can pass a
 * real one's answer on.
 *
 * As Chrome checks it (Chromium's cast_auth_util.cc and cast_cert_validator.cc), but stricter in
 * one thing: Chrome takes an answer without the random bytes, so one that was copied from
 * elsewhere works there. Here it doesn't.
 */
import { randomBytes, verify, X509Certificate } from 'node:crypto'
import { field, fields } from './message'
import { ROOTS } from './roots'

export const AUTH = 'urn:x-cast:com.google.cast.tp.deviceauth'

export class NotGenuine extends Error {}
const no = (why: string): never => {
  throw new NotGenuine(why)
}

const PKCS1 = 1
const SHA256 = 1

/** The random bytes for one question (never used twice). */
export const fresh = () => randomBytes(16)

/** The question, with its random bytes. */
export const question = (nonce: Buffer): Buffer => field(1, Buffer.concat([field(1, PKCS1), field(2, nonce), field(3, SHA256)]))

/** Throws unless the answer is a real device's, to this question, on the line with this
 * certificate. */
export function check(answer: Buffer, nonce: Buffer, line: Buffer, now = new Date(), roots = ROOTS): void {
  if (!line.length) no('The line has no certificate')
  const said = fields(answer).find((f) => f.number === 2)?.value
  if (!Buffer.isBuffer(said)) return no('It wouldn’t say')
  const all = fields(said)
  const bytes = (number: number) => all.flatMap((f) => (f.number === number && Buffer.isBuffer(f.value) ? [f.value] : []))
  const [signature, own, its] = [bytes(1)[0], bytes(2)[0], bytes(5)[0]]
  if (!signature || !own) return no('Something’s missing from its answer')
  if (!its?.equals(nonce)) no('Its answer isn’t to this question')
  if (all.find((f) => f.number === 6)?.value !== SHA256) no('It signed another way than asked')
  const device = trusted([own, ...bytes(3)], now, roots)
  if (!verify('sha256', Buffer.concat([nonce, line]), device.publicKey, signature)) no('Its signature is wrong')
}

// --- the certificates ------------------------------------------------------------------------

const DAY = 24 * 3600 * 1000
const YEAR = 365 * DAY
/** The most certificates between a device's and Google's (three at most in what's been made). */
const DEEPEST = 4
const MANY = 10

type Cert = { x: X509Certificate; from: number; to: number; can: Can }
/** What a certificate says it's for. */
type Can = { ca: boolean; below: number; signs: boolean; issues: boolean; client: boolean }

function parsed(data: Buffer): Cert {
  try {
    const x = new X509Certificate(data)
    const [from, to] = [Date.parse(x.validFrom), Date.parse(x.validTo)]
    if (!Number.isFinite(from) || !Number.isFinite(to)) throw new Error('No dates')
    return { x, from, to, can: uses(data) }
  } catch {
    return no('A certificate that can’t be read')
  }
}

/** The device's certificate, the first of these, once it's found to lead back to one of Google's. */
export function trusted(chain: Buffer[], now: Date, roots = ROOTS): X509Certificate {
  if (chain.length > MANY) no('Too many certificates')
  const [device, ...between] = chain.map(parsed)
  const tops = roots.map(parsed)
  const at = dateFor([device, ...between], now.getTime())
  const strong = ({ x }: Cert) => x.publicKey.asymmetricKeyType === 'rsa' && (x.publicKey.asymmetricKeyDetails?.modulusLength ?? 0) >= 2048
  const good = (c: Cert) => strong(c) && c.from <= at && at <= c.to
  // (`below`: how many certificates are between the device's and this one.)
  const by = (c: Cert, issuer: Cert, below: number) =>
    good(issuer) &&
    issuer.can.ca &&
    issuer.can.issues &&
    below <= issuer.can.below &&
    c.x.checkIssued(issuer.x) &&
    c.x.verify(issuer.x.publicKey)
  const leads = (c: Cert, below: number): boolean =>
    tops.some((top) => by(c, top, below)) ||
    (below < DEEPEST && between.some((next) => next !== c && by(c, next, below) && leads(next, below + 1)))
  if (!good(device) || !device.can.signs || !device.can.client || !leads(device, 0)) no('Its certificate isn’t from Google')
  return device.x
}

/** The day to check the certificates for: today, or for a device that's outlived one of its
 * maker's, a week before that ran out (as Chrome does since March 2025, when the certificate over
 * the second Chromecasts did). Only for those made for more than five years, and for 15 years
 * after the device's own. */
function dateFor(certs: Cert[], now: number): number {
  const first = Math.min(...certs.map((c) => c.to))
  const shortest = Math.min(...certs.map((c) => c.to - c.from))
  return first <= now && now <= certs[0].to + 15 * YEAR && shortest > 5 * YEAR ? first - 7 * DAY : now
}

// --- reading what a certificate is for (Node doesn't say all of it) ----------------------------

type Piece = { tag: number; value: Buffer }

/** The pieces of a piece of DER, in order. */
function pieces(data: Buffer): Piece[] {
  const out: Piece[] = []
  let at = 0
  while (at < data.length) {
    const tag = data[at++]
    let length = data[at++]
    if (length > 0x82 || length === 0x80) throw new Error('Not DER')
    if (length > 0x80) {
      const more = length - 0x80
      length = data.readUIntBE(at, more)
      at += more
    }
    if (!(at + length <= data.length)) throw new Error('Cut short')
    out.push({ tag, value: data.subarray(at, at + length) })
    at += length
  }
  return out
}

const KEY_USAGE = '551d0f'
const BASIC = '551d13'
const POLICIES = '551d20'
const EXTENDED = '551d25'
const CLIENT = '2b06010505070302'

function uses(der: Buffer): Can {
  const can: Can = { ca: false, below: Infinity, signs: false, issues: true, client: true }
  const body = pieces(pieces(pieces(der)[0].value)[0].value)
  const extensions = body.find((p) => p.tag === 0xa3)
  for (const { value } of extensions ? pieces(pieces(extensions.value)[0].value) : []) {
    const parts = pieces(value)
    const id = parts[0].value.toString('hex')
    const critical = parts.length > 2 && parts[1].value[0] !== 0
    const inside = pieces(parts[parts.length - 1].value)[0]
    if (id === KEY_USAGE) {
      const bits = inside.value[1] ?? 0
      can.signs = Boolean(bits & 0x80)
      can.issues = Boolean(bits & 0x04)
    } else if (id === BASIC) {
      const [ca, below] = pieces(inside.value)
      can.ca = ca?.tag === 1 && ca.value[0] !== 0
      if (below) can.below = below.value.readUIntBE(0, below.value.length)
    } else if (id === EXTENDED) can.client = pieces(inside.value).some((p) => p.value.toString('hex') === CLIENT)
    else if (critical && id !== POLICIES) throw new Error('Something it says must be understood, and isn’t')
  }
  return can
}
