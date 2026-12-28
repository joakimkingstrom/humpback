import { generateKeyPairSync, sign, type KeyObject } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { createServer, type Server } from 'node:tls'
import { afterEach, describe, expect, it } from 'vitest'
import { AUTH, check, fresh, NotGenuine, question, trusted } from './genuine'
import { field, fields, packed, reader } from './message'
import { CastSession } from './session'

const real = JSON.parse(readFileSync(new URL('./genuine.test.json', import.meta.url), 'utf8')) as {
  chains: Record<string, string[]>
  signature: string
}
const chain = (name: string) => real.chains[name].map((c) => Buffer.from(c, 'base64'))
const NOW = new Date('2026-12-28T12:00:00Z')

describe('real devices’ certificates', () => {
  // (Two of these outlived the certificate over them, in March 2025.)
  it.each(['gen1', 'gen1Reissue', 'gen2', 'audio'])('%s leads back to Google', (name) => {
    expect(trusted(chain(name), NOW).subject).toBeTruthy()
  })
  // (Made for a year or less, as devices that get new ones are.)
  it.each([
    ['fugu', '2016-06-01'],
    ['vizio', '2016-06-01'],
    ['audioRef', '2016-03-01'],
    ['mtk', '2015-01-01'],
  ])('%s did, while it was valid', (name, then) => {
    expect(trusted(chain(name), new Date(then)).subject).toBeTruthy()
    expect(() => trusted(chain(name), NOW)).toThrow(NotGenuine)
  })
  it('not without the ones between, nor more of them than Google’s allows, nor with a weak key', () => {
    for (const name of ['unchained', 'tooDeep', 'weak'])
      for (const then of [NOW, new Date('2016-03-01')]) expect(() => trusted(chain(name), then), name).toThrow(NotGenuine)
    expect(() => trusted(chain('gen2').slice(0, 1), NOW)).toThrow(NotGenuine)
    expect(() => trusted([chain('gen2')[0], chain('gen1')[1]], NOW)).toThrow(NotGenuine)
  })
  it('one of the maker’s own isn’t a device', () => {
    expect(() => trusted(chain('gen2').slice(1), NOW)).toThrow(NotGenuine)
  })
  it('not before they were made, nor long after', () => {
    expect(() => trusted(chain('gen2'), new Date('2010-01-01'))).toThrow(NotGenuine)
    expect(() => trusted(chain('gen2'), new Date('2080-01-01'))).toThrow(NotGenuine)
  })
  it('a real signature is right, and for nothing but what it signed', () => {
    const said = (nonce: string) =>
      field(
        2,
        Buffer.concat([
          field(1, Buffer.from(real.signature, 'base64')),
          field(2, chain('gen1')[0]),
          field(3, chain('gen1')[1]),
          field(5, nonce),
          field(6, 1),
        ]),
      )
    expect(() => check(said('STR'), Buffer.from('STR'), Buffer.from('ING'), NOW)).not.toThrow()
    expect(() => check(said('STR'), Buffer.from('STR'), Buffer.from('INK'), NOW)).toThrow('signature')
  })
})

// --- made-up ones: certificates written here, signed with keys made for the test ---------------

const der = (tag: number, ...parts: Buffer[]) => {
  const body = Buffer.concat(parts)
  const n = body.length
  return Buffer.concat([Buffer.from(n < 128 ? [tag, n] : n < 256 ? [tag, 0x81, n] : [tag, 0x82, n >> 8, n & 255]), body])
}
const oid = (hex: string) => der(6, Buffer.from(hex, 'hex'))
const RSA_SHA256 = der(0x30, oid('2a864886f70d01010b'), der(5))
const called = (name: string) => der(0x30, der(0x31, der(0x30, oid('550403'), der(0x0c, Buffer.from(name)))))
const day = (date: string) => der(0x18, Buffer.from(`${date.replaceAll('-', '')}000000Z`))
const TRUE = der(1, Buffer.from([255]))
const extension = (id: string, value: Buffer, critical = false) => der(0x30, oid(id), ...(critical ? [TRUE] : []), der(4, value))
const isCa = (below?: number) => extension('551d13', der(0x30, TRUE, ...(below === undefined ? [] : [der(2, Buffer.from([below]))])), true)
const usage = (bits: number) => extension('551d0f', der(3, Buffer.from([0, bits])), true)
const SIGNS = usage(0x80)
const ISSUES = usage(0x04)
const FOR_CLIENTS = extension('551d25', der(0x30, oid('2b06010505070302')))
const FOR_SERVERS = extension('551d25', der(0x30, oid('2b06010505070301')))

const key = () => generateKeyPairSync('rsa', { modulusLength: 2048 })
const keys = { root: key(), maker: key(), device: key(), line: key(), other: key() }
let serial = 0

type Made = {
  name: string
  by: string
  key: { publicKey: KeyObject }
  signer: { privateKey: KeyObject }
  uses?: Buffer[]
  from?: string
  to?: string
}
function certificate({ name, by, key, signer, uses = [], from = '2020-01-01', to = '2040-01-01' }: Made): Buffer {
  const body = der(
    0x30,
    der(0xa0, der(2, Buffer.from([2]))),
    der(2, Buffer.from([++serial])),
    RSA_SHA256,
    called(by),
    der(0x30, day(from), day(to)),
    called(name),
    key.publicKey.export({ type: 'spki', format: 'der' }),
    ...(uses.length ? [der(0xa3, der(0x30, ...uses))] : []),
  )
  return der(0x30, body, RSA_SHA256, der(3, Buffer.from([0]), sign('sha256', body, signer.privateKey)))
}

const ROOT = certificate({ name: 'Root', by: 'Root', key: keys.root, signer: keys.root, uses: [isCa(1), ISSUES] })
const maker = (more: Partial<Made> = {}) =>
  certificate({ name: 'Maker', by: 'Root', key: keys.maker, signer: keys.root, uses: [isCa(0), ISSUES], ...more })
const device = (more: Partial<Made> = {}) =>
  certificate({ name: 'Device', by: 'Maker', key: keys.device, signer: keys.maker, uses: [SIGNS, FOR_CLIENTS], ...more })
const LINE = certificate({ name: 'Line', by: 'Line', key: keys.line, signer: keys.line })
const leads = (...certs: Buffer[]) => trusted(certs, NOW, [ROOT])

describe('made-up certificates', () => {
  it('a right one is right', () => {
    expect(() => leads(device(), maker())).not.toThrow()
  })
  it.each<[string, () => Buffer[]]>([
    ['another’s root', () => [device(), maker({ signer: keys.other })]],
    ['a maker’s name without its key', () => [device({ signer: keys.other }), maker()]],
    ['a maker that isn’t one', () => [device(), maker({ uses: [ISSUES] })]],
    ['a maker that may not sign certificates', () => [device(), maker({ uses: [isCa(0), SIGNS] })]],
    ['a device used as a maker', () => [device({ name: 'Mine', by: 'Device', key: keys.other, signer: keys.device }), device(), maker()]],
    [
      'a maker under one that may have none',
      () => [
        device({ by: 'Under', signer: keys.other }),
        maker({ name: 'Under', by: 'Maker', key: keys.other, signer: keys.maker }),
        maker(),
      ],
    ],
    ['a device that may not sign', () => [device({ uses: [usage(0x20), FOR_CLIENTS] }), maker()]],
    ['a device that says nothing of what it may', () => [device({ uses: [] }), maker()]],
    ['a certificate for websites', () => [device({ uses: [SIGNS, FOR_SERVERS] }), maker()]],
    ['a critical part that isn’t known', () => [device({ uses: [SIGNS, extension('551d1e', der(0x30), true)] }), maker()]],
    ['one that’s run out, made for a short time', () => [device({ from: '2024-01-01', to: '2025-01-01' }), maker()]],
    ['one that isn’t valid yet', () => [device({ from: '2030-01-01' }), maker()]],
    ['nonsense', () => [Buffer.from('certificate')]],
  ])('refuses %s', (_, certs) => {
    expect(() => leads(...certs())).toThrow(NotGenuine)
  })
  it('takes a device that’s outlived its maker’s certificate, made for long', () => {
    expect(() => leads(device({ from: '2015-01-01', to: '2035-01-01' }), maker({ from: '2014-01-01', to: '2025-01-01' }))).not.toThrow()
  })
})

const answered = (nonce: Buffer | null, line = LINE, by = keys.device, signed = nonce ?? Buffer.alloc(0), hash = 1) =>
  field(
    2,
    Buffer.concat([
      field(1, sign('sha256', Buffer.concat([signed, line]), by.privateKey)),
      field(2, device()),
      field(3, maker()),
      field(4, 1),
      ...(nonce ? [field(5, nonce)] : []),
      field(6, hash),
    ]),
  )

describe('the answer', () => {
  const nonce = fresh()
  const checked = (answer: Buffer) => () => check(answer, nonce, LINE, NOW, [ROOT])
  it('is right when it’s to this question, on this line', () => {
    expect(checked(answered(nonce))).not.toThrow()
  })
  it.each<[string, Buffer]>([
    ['one without the random bytes, as a copied one has', answered(null)],
    ['one with others', answered(fresh())],
    ['one with ours that signed others', answered(nonce, LINE, keys.device, fresh())],
    ['one for another line', answered(nonce, certificate({ name: 'Line', by: 'Line', key: keys.other, signer: keys.other }))],
    ['one signed with another key', answered(nonce, LINE, keys.other)],
    ['one that says it signed as SHA-1', answered(nonce, LINE, keys.device, nonce, 0)],
    ['an error', field(3, field(1, 1))],
    ['nothing', Buffer.alloc(0)],
  ])('refuses %s', (_, answer) => {
    expect(checked(answer)).toThrow(NotGenuine)
  })
  it('refuses a line without a certificate', () => {
    expect(() => check(answered(nonce, Buffer.alloc(0)), nonce, Buffer.alloc(0), NOW, [ROOT])).toThrow(NotGenuine)
  })
  it('isn’t what Google’s own roots allow', () => {
    expect(() => check(answered(nonce), nonce, LINE, NOW)).toThrow(NotGenuine)
  })
})

describe('over a real line', () => {
  let server: Server | null = null
  afterEach(() => void server?.close())
  /** A device that signs its answer for this certificate. What it was sent, by namespace. */
  async function standIn(signsFor: Buffer) {
    const sent: string[] = []
    const pem = `-----BEGIN CERTIFICATE-----\n${LINE.toString('base64')}\n-----END CERTIFICATE-----`
    server = createServer({ key: keys.line.privateKey.export({ type: 'pkcs8', format: 'pem' }), cert: pem }, (line) => {
      line.on('error', () => undefined)
      const reply = (namespace: string, body: { bytes: Buffer } | { text: string }) =>
        line.write(packed({ from: 'receiver-0', to: 'sender-0', namespace, ...body }))
      line.on(
        'data',
        reader(({ namespace, bytes, text }) => {
          sent.push(namespace === AUTH ? 'question' : (JSON.parse(text!) as { type: string }).type)
          if (namespace === AUTH) {
            const asked = fields(fields(bytes!)[0].value as Buffer)
            reply(AUTH, { bytes: answered(asked.find((f) => f.number === 2)!.value as Buffer, signsFor) })
          }
          const m = text ? (JSON.parse(text) as { type: string; requestId: number }) : null
          if (m?.type === 'LAUNCH') {
            const applications = [{ appId: '31F5A9DE', sessionId: 's', transportId: 't' }]
            const status = { type: 'RECEIVER_STATUS', requestId: m.requestId, status: { applications } }
            reply('urn:x-cast:com.google.cast.receiver', { text: JSON.stringify(status) })
          }
        }),
      )
    })
    await new Promise<void>((up) => server!.listen(0, '127.0.0.1', up))
    const { port } = server.address() as { port: number }
    const tv = { id: 'x', name: 'TV', model: null, screen: true, host: '127.0.0.1', port }
    const session = new CastSession(
      tv,
      () => undefined,
      undefined,
      (answer, nonce, line) => check(answer, nonce, line, NOW, [ROOT]),
    )
    return { session, sent }
  }

  it('starts on one that proves itself', async () => {
    const { session, sent } = await standIn(LINE)
    await session.start('31F5A9DE')
    expect(sent.slice(0, 3)).toEqual(['question', 'CONNECT', 'LAUNCH'])
    await session.stop()
  })
  it('tells one that passes on a real one’s answer nothing', async () => {
    const { session, sent } = await standIn(certificate({ name: 'Real', by: 'Real', key: keys.other, signer: keys.other }))
    await expect(session.start('31F5A9DE')).rejects.toThrow(NotGenuine)
    expect(sent).toEqual(['question'])
  })
})

it('asks for SHA-256, with 16 random bytes', () => {
  const nonce = fresh()
  expect(nonce).toHaveLength(16)
  expect(fields(fields(question(nonce))[0].value as Buffer)).toEqual([
    { number: 1, value: 1 },
    { number: 2, value: nonce },
    { number: 3, value: 1 },
  ])
})
