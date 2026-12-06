// The settings window's script: a plain page script (the page can't load modules), as it is.
// `window.plekstenderDesktop.settings` is the preload's: view(), change(change) and onView(listener).
// The app keeps the settings: each change goes to it, and it sends the window what's what.
const settings = window.plekstenderDesktop.settings
const el = (id) => document.getElementById(id)
const SVG = 'http://www.w3.org/2000/svg'

function icon(paths) {
  const svg = document.createElementNS(SVG, 'svg')
  svg.setAttribute('viewBox', '0 0 24 24')
  for (const d of paths) {
    const path = document.createElementNS(SVG, 'path')
    path.setAttribute('d', d)
    svg.append(path)
  }
  return svg
}

const change = (c) => void settings.change(c)

function shortcutRow(row, recording) {
  const line = document.createElement('div')
  line.className = 'row'
  const name = document.createElement('span')
  name.textContent = row.name
  const keys = document.createElement('button')
  keys.className = 'keys'
  const listening = recording === row.action
  keys.classList.toggle('listening', listening)
  keys.classList.toggle('none', !row.keys && !listening)
  keys.classList.toggle('taken', row.taken && !listening)
  keys.textContent = listening ? 'Press the keys…' : (row.keys ?? 'None')
  keys.setAttribute('aria-label', `${row.name}: ${listening ? 'press the keys' : (row.keys ?? 'no shortcut')}`)
  keys.addEventListener('click', () => change(listening ? { kind: 'stop' } : { kind: 'record', action: row.action }))
  line.append(name)
  if (row.taken && !listening) {
    const warn = document.createElement('span')
    warn.className = 'warn tip'
    warn.dataset.tip = 'Another app has these keys: they don’t work here'
    warn.tabIndex = 0
    warn.append(icon(['M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z', 'M12 9v4', 'M12 17h.01']))
    line.append(warn)
  }
  line.append(keys)
  const clear = document.createElement('button')
  clear.className = 'icon tip'
  clear.dataset.tip = 'No shortcut'
  clear.setAttribute('aria-label', `${row.name}: no shortcut`)
  clear.disabled = !row.keys
  clear.append(icon(['M18 6 6 18', 'M6 6l12 12']))
  clear.addEventListener('click', () => change({ kind: 'clear', action: row.action }))
  line.append(clear)
  return line
}

function render(view) {
  if (!view) return
  document.documentElement.classList.toggle('mac', view.mac)
  el('server').textContent = view.server ? view.server.replace(/^https:\/\//, '') : 'None yet'
  el('shortcuts').replaceChildren(...view.shortcuts.map((row) => shortcutRow(row, view.recording)))
  el('defaults').disabled = view.shortcuts.every((row) => row.isDefault)
  el('note').textContent = view.note ?? ''
  el('note').hidden = !view.note
  for (const s of document.querySelectorAll('.switch')) {
    const on =
      s.dataset.setting === 'track' || s.dataset.setting === 'paused' ? view.notifications[s.dataset.setting] : view[s.dataset.setting]
    s.setAttribute('aria-checked', String(on))
  }
  el('version').textContent = `Plekstender for desktop ${view.version}`
  el('update').hidden = !view.update
  el('update').textContent = view.update ?? ''
  el('update').disabled = Boolean(view.update?.startsWith('Downloading'))
}

for (const s of document.querySelectorAll('.switch')) {
  s.setAttribute('aria-label', s.previousElementSibling.textContent)
  s.addEventListener('click', () => change({ kind: 'toggle', setting: s.dataset.setting, on: s.getAttribute('aria-checked') !== 'true' }))
}
el('change-server').addEventListener('click', () => change({ kind: 'change-server' }))
el('defaults').addEventListener('click', () => change({ kind: 'defaults' }))
el('check').addEventListener('click', () => change({ kind: 'check-updates' }))
el('update').addEventListener('click', () => change({ kind: 'update' }))

settings.onView(render)
void settings.view().then(render)
