// Screenshots of the app with made-up music (mocks.tsx), for the website and the README:
//   npm run screenshots [-- out-dir]
// Starts Vite, opens each page in headless Chrome (CHROME=… for another browser path), takes
// the shots at 1440×900 into out-dir (default: screenshots-out/), each in both themes
// (<name>-dark.png and <name>-light.png), and stops.
import { spawn } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const here = path.dirname(fileURLToPath(import.meta.url))
const out = path.resolve(process.argv[2] ?? 'screenshots-out')
const CHROME =
  process.env.CHROME ?? (process.platform === 'darwin' ? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' : 'google-chrome')
const PORT = 9333

// Something playing first (an album), so the player bar shows.
const PLAY = "import('/src/player/engine.ts').then((e) => e.start(1, { kind: 'album', key: 200 }, 'Grate Slowly and See'))"
const SHOTS = [
  { name: 'play-home', at: '/play' },
  { name: 'tracks', at: '/play/tracks' },
  { name: 'album', at: '/library/albums/200' },
  { name: 'station', at: '/play/radios/1' },
  {
    name: 'now-playing',
    at: '/play',
    then: ["import('/src/player/nowPlaying.ts').then((n) => { n.openNowPlaying(); n.setPanel('lyrics') })"],
  },
  {
    name: 'mixtape',
    at: '/play/mixtape/new?kind=tape',
    then: [
      "(() => { const t = document.querySelector('input[placeholder=\"To William\"]'); const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; set.call(t, 'For the long drive'); t.dispatchEvent(new Event('input', { bubbles: true })) })()",
    ],
  },
]

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const vite = await createServer({ root: path.resolve(here, '../..'), server: { port: 5199, strictPort: true }, logLevel: 'silent' })
await vite.listen()
fs.mkdirSync(out, { recursive: true })
const profile = fs.mkdtempSync(path.join(out, '.chrome-'))
const chrome = spawn(
  CHROME,
  [
    '--headless=new',
    '--disable-gpu',
    '--hide-scrollbars',
    '--window-size=1440,900',
    `--remote-debugging-port=${PORT}`,
    `--user-data-dir=${profile}`,
    'about:blank',
  ],
  { stdio: 'ignore' },
)

try {
  let tabs
  for (let k = 0; k < 50 && !tabs; k++) {
    try {
      tabs = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json()
    } catch {
      await sleep(200)
    }
  }
  const ws = new WebSocket(tabs.find((t) => t.type === 'page').webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener('open', r))
  let id = 0
  const waiting = new Map()
  ws.addEventListener('message', (m) => {
    const d = JSON.parse(m.data)
    if (d.id && waiting.has(d.id)) {
      waiting.get(d.id)(d)
      waiting.delete(d.id)
    }
  })
  const send = (method, params = {}) =>
    new Promise((r) => {
      const n = ++id
      waiting.set(n, r)
      ws.send(JSON.stringify({ id: n, method, params }))
    })
  const run = (expression) => send('Runtime.evaluate', { expression, awaitPromise: true })
  await send('Page.enable')
  await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false })
  // The theme is the app's own choice, kept in this browser's storage: set before each page loads.
  let theme
  for (const mode of ['dark', 'light']) {
    if (theme) await send('Page.removeScriptToEvaluateOnNewDocument', { identifier: theme })
    theme = (await send('Page.addScriptToEvaluateOnNewDocument', { source: `localStorage.setItem('theme', '${mode}')` })).result.identifier
    for (const shot of SHOTS) {
      await send('Page.navigate', { url: `http://localhost:5199/scripts/screenshots/index.html?at=${encodeURIComponent(shot.at)}` })
      await sleep(5000)
      await run(PLAY)
      await sleep(2000)
      for (const step of shot.then ?? []) {
        await run(step)
        await sleep(2000)
      }
      const png = await send('Page.captureScreenshot', { format: 'png' })
      fs.writeFileSync(path.join(out, `${shot.name}-${mode}.png`), Buffer.from(png.result.data, 'base64'))
      console.log(`${shot.name}-${mode}.png`)
    }
  }
  ws.close()
} finally {
  chrome.kill()
  await vite.close()
  fs.rmSync(profile, { recursive: true, force: true })
}
