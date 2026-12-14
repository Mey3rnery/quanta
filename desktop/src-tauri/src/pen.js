// The pen, given to the page point by point. WebKitGTK shows a pen as a mouse: no pressure, few points and sometimes no
// release. The window (pen.rs) reads it from the system and calls __quantaPen; here it becomes the pointer events that every
// other browser gives, but only over a sheet that is being written on. Everywhere else the pen goes on being a mouse.
(() => {
  let near = false, target = null
  const sheet = (x, y) => {
    const under = document.elementFromPoint(x, y)
    if (!under || under.closest('button, .ink-chip')) return null
    for (let n = under; n; n = n.parentElement) if (n.style && n.style.touchAction === 'none') return under
    return null
  }
  const fire = (type, x, y, pressure, buttons) => target.dispatchEvent(new PointerEvent(type, {
    bubbles: true, cancelable: true, composed: true, pointerId: 9001, pointerType: 'pen', isPrimary: true,
    clientX: x, clientY: y, pressure, buttons, button: type === 'pointermove' ? -1 : buttons & 32 ? 5 : 0,
  }))
  window.__quantaPen = (points) => {
    for (const [kind, x, y, pressure, buttons] of points) {
      if (kind === 'mouse') near = false
      else near = true
      if (kind === 'down') {
        if (target) fire('pointerup', x, y, 0, 0)
        target = sheet(x, y)
        if (target) fire('pointerdown', x, y, pressure, buttons)
      } else if (!target) continue
      else if (kind === 'move') { if (pressure > 0) fire('pointermove', x, y, pressure, buttons) }
      else { fire('pointerup', x, y, 0, 0); target = null }
    }
  }
  const swallow = (e) => { // the false mouse of the same pen
    if (!e.isTrusted || e.pointerType !== 'mouse' || !near || !(target || sheet(e.clientX, e.clientY))) return
    e.preventDefault()
    e.stopImmediatePropagation()
  }
  for (const type of ['pointerdown', 'pointermove', 'pointerup', 'pointercancel']) window.addEventListener(type, swallow, true)
})()
