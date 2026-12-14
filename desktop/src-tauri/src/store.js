// The bar over a store (store.rs). Its inside is closed to the site, and only a real click counts.
(() => {
  if (window.top !== window || !/^https?:$/.test(location.protocol)) return
  const word = '__WORD__', host = document.createElement('quanta-barra'), root = host.attachShadow({ mode: 'closed' })
  // only after a click: going to an address, even one of ours, cancels where the site itself was going
  const ask = (what, d) => { location.href = `quanta-loja:${word}/${what}${d ? `?d=${encodeURIComponent(d)}` : ''}` }
  const make = (tag, css, parent = box) => { const e = document.createElement(tag); e.style.cssText = css; parent?.append(e); return e }
  host.style.cssText = 'all:initial!important;position:fixed!important;left:50%!important;bottom:20px!important;transform:translateX(-50%)!important;z-index:2147483647!important;display:block!important'
  const box = make('div', 'display:flex;flex-direction:column;gap:8px;padding:10px 12px;border-radius:14px;background:#1b1d2a;color:#fff;font:15px system-ui,sans-serif;box-shadow:0 6px 28px #0007;max-width:min(640px,92vw);user-select:none;-webkit-user-select:none', root)
  const said = make('div', 'display:none;line-height:1.35;overflow-wrap:anywhere')
  const typing = make('form', 'display:none;gap:8px;align-items:center'), row = make('div', 'display:flex;gap:8px;align-items:center')
  const button = (css, to) => make('button', `all:unset;box-sizing:border-box;cursor:pointer;padding:9px 14px;border-radius:9px;white-space:nowrap;font:600 15px system-ui,sans-serif;${css}`, to)
  const grip = make('div', 'cursor:move;opacity:.5;padding:6px 2px;touch-action:none', row), back = button('background:#ffffff1c', row), add = button('background:#4c6ef5', row), quanta = button('background:#ffffff1c', row)
  const field = make('input', 'all:unset;background:#fff;color:#111;border-radius:8px;padding:8px 10px;width:130px;font:15px system-ui,sans-serif;user-select:text;-webkit-user-select:text', typing), use = button('background:#4c6ef5', typing)
  grip.textContent = '⠿'; back.textContent = '←'; field.inputMode = 'decimal'; field.placeholder = 'R$ 0,00'
  let texts = {}, busy = 0
  const wait = (on) => { clearTimeout(busy); busy = on ? setTimeout(() => wait(false), 30000) : 0; add.textContent = on ? texts.reading : texts.add; add.style.opacity = on ? 0.6 : 1 }
  const real = (f) => (e) => { e.preventDefault(); e.stopPropagation(); if (e.isTrusted) f() }
  const send = (price) => { if (busy) return; wait(true); said.style.display = 'none'; ask('adicionar', price) }
  back.onclick = real(() => history.back())
  add.onclick = real(() => send())
  quanta.onclick = real(() => ask('quanta'))
  use.onclick = real(() => field.value.trim() && send(field.value.trim()))
  typing.onsubmit = (e) => e.preventDefault()
  // the shortcuts of the site stay out of what is typed here
  for (const k of ['keydown', 'keyup', 'keypress']) box.addEventListener(k, (e) => { e.stopPropagation(); if (k === 'keydown' && e.key === 'Enter' && e.isTrusted && root.activeElement === field) { e.preventDefault(); use.style.opacity = 1; if (field.value.trim()) send(field.value.trim()) } })
  // out of the way of a cookie notice
  grip.onpointerdown = (e) => {
    grip.setPointerCapture(e.pointerId)
    const r = host.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top
    const put = (k, v) => host.style.setProperty(k, v, 'important')
    grip.onpointermove = (m) => { put('transform', 'none'); put('bottom', 'auto'); put('left', `${Math.max(0, Math.min(innerWidth - r.width, m.clientX - x))}px`); put('top', `${Math.max(0, Math.min(innerHeight - r.height, m.clientY - y))}px`) }
    grip.onpointerup = () => { grip.onpointermove = null }
  }
  // notices floating over the product ("log in with Google", cookies) leave the picture; what is hidden comes back after it
  let hidden = [], from = 0
  const restore = () => { for (const [e, v, p] of hidden) e.style.setProperty('visibility', v, p); hidden = []; scrollTo({ top: from, behavior: 'instant' }) }
  const clear = async () => {
    from = scrollY
    for (const y of [700, 1400, 2100, 0]) { scrollTo({ top: y, behavior: 'instant' }); await new Promise((r) => setTimeout(r, 300)) }
    for (const e of document.querySelectorAll('body *, body ~ *')) {
      if (e === host || e.matches('h1') || getComputedStyle(e).position !== 'fixed' || e.querySelector('h1')) continue
      hidden.push([e, e.style.getPropertyValue('visibility'), e.style.getPropertyPriority('visibility')])
      e.style.setProperty('visibility', 'hidden', 'important')
    }
  }
  const quiet = new CSSStyleSheet()
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, quiet]
  document.addEventListener(word, (e) => {
    const d = e.detail
    if ('hide' in d) {
      // the picture goes to other people: no bar, and no words at the top of the store, where the name and address of who logged in are
      host.style.setProperty('visibility', d.hide ? 'hidden' : 'visible', 'important')
      if (d.hide) clear(); else restore()
      quiet.replaceSync(d.hide ? `:is(header,nav,[role=banner],#navbar):not(:has(h1)), :is(header,nav,[role=banner],#navbar):not(:has(h1)) * { color: transparent !important; text-shadow: none !important; transition: none !important }` : '')
      return
    }
    if (d.texts) {
      texts = d.texts
      back.title = texts.back; use.textContent = texts.use; quanta.textContent = texts.quanta; grip.title = texts.move
      if (!busy) wait(false)
      show()
      return
    }
    wait(false)
    said.textContent = d.text; said.style.display = 'block'; said.style.color = d.ok ? '#8ce99a' : '#ffd08a'
    typing.style.display = d.ask ? 'flex' : 'none'
    if (d.ask) field.focus(); else field.value = ''
  })
  const show = () => { if (texts.add && !host.isConnected) document.documentElement?.append(host) }
  const fresh = () => { said.style.display = typing.style.display = 'none'; field.value = ''; wait(false) }
  let at = location.href
  // some sites redraw everything and take the bar with them, or change of product without loading another page
  const ready = () => { setInterval(() => { show(); if (at !== location.href) { at = location.href; fresh() } }, 1000) }
  addEventListener('pageshow', (e) => { if (e.persisted) fresh() })
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ready); else ready()
})()
