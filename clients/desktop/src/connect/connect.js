// The connect screen's script: a plain page script (the page can't load modules), as it is.
// `window.plekstenderDesktop` is the preload's: connect(address) and info().
const desktop = window.plekstenderDesktop
const el = (id) => document.getElementById(id)

void desktop.info().then(({ server, problem, app }) => {
  if (server) el('address').value = server.replace(/^https:\/\//, '')
  if (problem) {
    el('problem').textContent = problem
    el('problem').hidden = false
  }
  el('version').textContent = `Plekstender for desktop ${app}`
})

el('form').addEventListener('submit', (e) => {
  e.preventDefault()
  const go = el('go')
  const error = el('error')
  go.disabled = true
  go.textContent = 'Connecting…'
  error.hidden = true
  void desktop.connect(el('address').value).then((problem) => {
    if (!problem) return
    go.disabled = false
    go.textContent = 'Connect'
    error.textContent = problem
    error.hidden = false
  })
})
