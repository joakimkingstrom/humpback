// Plekstender's Chromecast receiver: Google's receiver library plays what the computer sends
// (each song a signed link, its cover too); this draws it. A message on our namespace opens
// karaoke: the lines (start and end, each word's), drawn against the song's time here.
;(() => {
  const NS = 'urn:x-cast:com.plekstender.app'
  const $ = (id) => document.getElementById(id)
  const fw = cast.framework
  const ctx = fw.CastReceiverContext.getInstance()
  const pm = ctx.getPlayerManager()
  pm.setMediaElement($('audio'))

  const clock = (s) => { s = Math.max(0, Math.floor(s || 0)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}` }
  let karaoke = null // { lines: [{t, e, text, words: [{t, e, text}]}], nudge }

  function show() {
    const info = pm.getMediaInformation()
    const m = info && info.metadata
    if (!m) return
    $('idle').hidden = true
    $('np').hidden = Boolean(karaoke)
    $('title').textContent = m.title || ''
    $('artist').textContent = [m.artist, m.albumName].filter(Boolean).join(' · ')
    const img = m.images && m.images[0] && m.images[0].url
    $('cover').src = img || ''
    $('bg').style.backgroundImage = img ? `url("${img}")` : ''
  }
  pm.addEventListener(fw.events.EventType.PLAYER_LOAD_COMPLETE, show)
  pm.addEventListener(fw.events.EventType.MEDIA_FINISHED, () => {})

  const filled = (t, a, b) => Math.max(0, Math.min(1, (t - a) / Math.max(0.05, b - a)))
  function drawKaraoke(t) {
    const lines = karaoke.lines
    const cur = lines.findIndex((l) => t < l.e)
    const dots = $('dots').children
    if (cur < 0) { $('k0').innerHTML = ''; $('k1').innerHTML = ''; return }
    const line = lines[cur], gap = line.t - (cur ? lines[cur - 1].e : 0), waiting = t < line.t
    const count = waiting && gap > 6 && line.t - t <= 3 ? Math.ceil(line.t - t) : 0
    for (let k = 0; k < 3; k++) dots[k].classList.toggle('off', k < 3 - count)
    const away = waiting && gap > 6 && line.t - t > 5
    const slots = away ? [-1, -1] : cur % 2 === 0 ? [cur, cur + 1] : [cur + 1, cur]
    slots.forEach((i, s) => {
      const el = $('k' + s), l = lines[i]
      if (!l) { el.innerHTML = ''; el.dataset.i = ''; return }
      el.classList.toggle('waiting', i !== cur)
      const parts = l.words && l.words.length ? l.words : [{ t: l.t, e: l.e, text: l.text }]
      if (el.dataset.i !== String(i)) {
        el.dataset.i = String(i)
        el.innerHTML = ''
        parts.forEach((p, k) => {
          if (k) el.append(' ')
          const w = document.createElement('span')
          w.className = 'w'
          w.dataset.t = p.text
          w.textContent = p.text
          el.append(w)
        })
      }
      const ws = el.querySelectorAll('.w')
      parts.forEach((p, k) => ws[k] && ws[k].style.setProperty('--f', `${filled(t, p.t, p.e) * 100}%`))
    })
  }

  function frame() {
    const t = pm.getCurrentTimeSec(), d = pm.getDurationSec()
    if (d > 0) {
      $('fill').style.width = `${Math.min(100, (t / d) * 100)}%`
      $('at').textContent = clock(t)
      $('left').textContent = `-${clock(d - t)}`
    }
    if (karaoke) drawKaraoke(t + (karaoke.nudge || 0))
    requestAnimationFrame(frame)
  }
  requestAnimationFrame(frame)

  ctx.addCustomMessageListener(NS, (event) => {
    const msg = event.data || {}
    if (msg.type !== 'karaoke') return
    karaoke = msg.lines && msg.lines.length ? { lines: msg.lines, nudge: msg.nudge || 0 } : null
    document.body.classList.toggle('karaoke', Boolean(karaoke))
    $('karaoke').hidden = !karaoke
    $('k0').dataset.i = ''
    $('k1').dataset.i = ''
    show()
  })

  const options = new fw.CastReceiverOptions()
  options.customNamespaces = { [NS]: fw.system.MessageType.JSON }
  options.maxInactivity = 3600
  ctx.start(options)
})()
