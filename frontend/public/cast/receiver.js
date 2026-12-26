// Humpback's Chromecast receiver: Google's receiver library plays what the computer sends
// (each song a signed link, its cover too); this draws it. A message on our namespace opens
// karaoke or sing-along: the song's timed lines (karaoke.js times them as the computer does),
// drawn against the song's time here, so the words fill in step with what the TV plays.
// Others show a game the computer is playing (games.js draws it) and play its music.
;(() => {
  const NS = 'urn:x-cast:com.plekstender.app'
  const $ = (id) => document.getElementById(id)
  const fw = cast.framework
  const ctx = fw.CastReceiverContext.getInstance()
  const pm = ctx.getPlayerManager()
  pm.setMediaElement($('audio'))

  const clock = (s) => { s = Math.max(0, Math.floor(s || 0)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}` }
  // { mode: 'karaoke' | 'sing', itemKey, lines: [{t, e, text, words: [{t, e, text}]}], nudge }
  let karaoke = null
  const K = globalThis.humpbackKaraoke

  function show() {
    const info = pm.getMediaInformation()
    const m = info && info.metadata
    if (!m) return
    $('idle').hidden = true
    document.body.classList.remove('idle')
    $('np').hidden = Boolean(lyricsHere())
    $('ktitle').textContent = m.title || ''
    $('kartist').textContent = m.artist || ''
    $('title').textContent = m.title || ''
    $('artist').textContent = [m.artist, m.albumName].filter(Boolean).join(' · ')
    const img = m.images && m.images[0] && m.images[0].url
    $('cover').src = img || ''
    $('bg').style.backgroundImage = img ? `url("${img}")` : ''
  }
  pm.addEventListener(fw.events.EventType.PLAYER_LOAD_COMPLETE, show)
  pm.addEventListener(fw.events.EventType.MEDIA_FINISHED, () => {})

  /** The track's key: itemKey (ratingKey from apps older than item keys). */
  const keyOf = (o) => (o ? (o.itemKey ?? o.ratingKey ?? null) : null)

  /** The karaoke the computer sent, if it's for the song playing here (the next one's lines
   * come a moment after the song does). */
  function lyricsHere() {
    if (!karaoke) return null
    const info = pm.getMediaInformation()
    return info && keyOf(info.customData) === karaoke.itemKey ? karaoke : null
  }

  let shown = ''
  function view() {
    const k = lyricsHere()
    const mode = k ? k.mode : ''
    if (mode === shown) return
    shown = mode
    document.body.classList.toggle('karaoke', mode === 'karaoke')
    document.body.classList.toggle('sing', mode === 'sing')
    $('karaoke').hidden = mode !== 'karaoke'
    $('sing').hidden = mode !== 'sing'
    $('np').hidden = Boolean(mode) || !pm.getMediaInformation()
    $('k0').dataset.i = ''
    $('k1').dataset.i = ''
    if (mode === 'sing') buildRows(k)
  }

  function words(el, parts) {
    el.textContent = ''
    parts.forEach((p, k) => {
      if (k) el.append(' ')
      const w = document.createElement('span')
      w.className = 'w'
      w.dataset.t = p.text
      w.textContent = p.text
      el.append(w)
    })
  }

  function drawKaraoke(k, t) {
    const at = K.karaokeAt(k.lines, t)
    $('kcard').classList.toggle('gone', !at.title)
    const inst = $('kinst')
    inst.classList.toggle('on', at.done || at.instrumental !== null)
    const say = at.done ? 'Thanks for singing' : at.instrumental !== null ? `Instrumental|${at.instrumental} s to go` : ''
    if (inst.dataset.say !== say) {
      inst.dataset.say = say
      const [big, small] = say.split('|')
      inst.textContent = big || ''
      if (small) {
        const s = document.createElement('small')
        s.textContent = small
        inst.append(s)
      }
    }
    const dots = $('dots').children
    for (let d = 0; d < 3; d++) dots[d].classList.toggle('off', d < 3 - at.dots)
    at.slots.forEach((i, s) => {
      const el = $('k' + s)
      const l = i >= 0 ? k.lines[i] : null
      el.classList.toggle('gone', !l)
      if (!l) return
      el.classList.toggle('waiting', i !== at.sung)
      const parts = l.words && l.words.length ? l.words : [{ t: l.t, e: l.e, text: l.text }]
      if (el.dataset.i !== String(i)) {
        el.dataset.i = String(i)
        words(el, parts)
      }
      const ws = el.querySelectorAll('.w')
      parts.forEach((p, n) => ws[n] && ws[n].style.setProperty('--f', `${K.filled(t, p.t, p.e) * 100}%`))
    })
  }

  let rows = []
  let rowAt = -2
  function buildRows(k) {
    rows = K.singRows(k.lines)
    rowAt = -2
    const box = $('srows')
    box.textContent = ''
    rows.forEach((r) => {
      const row = document.createElement('div')
      row.className = r.gap ? 'srow gap' : 'srow'
      const l = k.lines[r.line]
      if (r.gap) row.textContent = '• • •'
      else
        (l.words.length ? l.words : [{ t: l.t, text: l.text }]).forEach((w, n) => {
          if (n) row.append(' ')
          const s = document.createElement('span')
          s.className = 'sw'
          s.dataset.t = String(w.t)
          s.textContent = w.text
          row.append(s)
        })
      box.append(row)
    })
  }

  function drawSing(k, t) {
    const box = $('srows')
    const cur = K.singRowAt(rows, k.lines, t)
    if (cur !== rowAt) {
      rowAt = cur
      ;[...box.children].forEach((row, n) => {
        row.classList.toggle('cur', n === cur)
        row.classList.toggle('past', n < cur)
      })
      const row = box.children[Math.min(cur, rows.length - 1)]
      if (row) box.style.transform = `translateY(${innerHeight * 0.42 - row.offsetTop - row.offsetHeight / 2}px)`
    }
    const row = box.children[cur]
    if (row) row.querySelectorAll('.sw').forEach((w) => w.classList.toggle('sung', t >= Number(w.dataset.t)))
  }

  function frame() {
    const t = pm.getCurrentTimeSec(), d = pm.getDurationSec()
    if (d > 0) {
      $('fill').style.width = `${Math.min(100, (t / d) * 100)}%`
      $('at').textContent = clock(t)
      $('left').textContent = `-${clock(d - t)}`
    }
    view()
    const k = lyricsHere()
    if (k && k.mode === 'karaoke') drawKaraoke(k, t + k.nudge)
    else if (k && k.mode === 'sing') drawSing(k, t + k.nudge)
    requestAnimationFrame(frame)
  }
  requestAnimationFrame(frame)

  // Games: { type: 'game', view, pictures, sentAt } shows one (view null: it's over), and
  // { type: 'clip', url, start, id } plays its music (url null: stop). With an id, the receiver
  // says { type: 'clip', playing: id } once the music has started (a round's clock starts then).
  // A computer says hello to ask whether games show here: without games.js, they stay there.
  const games = globalThis.humpbackGames
  const clip = $('clip')
  function stopClip() {
    clip.onplaying = null
    clip.pause()
    clip.removeAttribute('src')
  }
  function playClip(url, start, id, senderId) {
    if (!url) return stopClip()
    if (pm.getPlayerState() === fw.messages.PlayerState.PLAYING) pm.pause()
    clip.onplaying = id
      ? () => {
          clip.onplaying = null
          ctx.sendCustomMessage(NS, senderId, { type: 'clip', playing: String(id) })
        }
      : null
    clip.src = start > 0 ? `${url}#t=${Number(start).toFixed(2)}` : url
    clip.play().catch(() => {})
  }
  function showGame(msg) {
    $('game').hidden = !msg.view
    games.show($('game'), msg)
    if (!msg.view) stopClip()
  }

  ctx.addCustomMessageListener(NS, (event) => {
    const msg = event.data || {}
    if (msg.type === 'hello') {
      if (games) ctx.sendCustomMessage(NS, event.senderId, { type: 'hello', games: 1 })
      return
    }
    if (msg.type === 'game') return games && showGame(msg)
    if (msg.type === 'clip') return playClip(msg.url, Number(msg.start) || 0, msg.id, event.senderId)
    if (msg.type !== 'karaoke') return
    const open = (msg.mode === 'karaoke' || msg.mode === 'sing') && Array.isArray(msg.lines) && msg.lines.length > 0
    const same = open && karaoke && karaoke.mode === msg.mode && karaoke.itemKey === keyOf(msg) && karaoke.lines.length === msg.lines.length
    karaoke = open ? { mode: msg.mode, itemKey: keyOf(msg), lines: msg.lines, nudge: Number(msg.nudge) || 0 } : null
    document.body.style.setProperty('--size', String(Number(msg.size) || 1))
    $('kby').textContent = `Karaoke · lyrics ${msg.byWord ? 'by the word' : 'by the line'}`
    if (!same) shown = '-' // (drawn afresh)
    show()
  })

  const options = new fw.CastReceiverOptions()
  options.customNamespaces = { [NS]: fw.system.MessageType.JSON }
  options.maxInactivity = 3600
  ctx.start(options)
})()
