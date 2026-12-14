// The finger scrolls, the pen writes. Over a sheet the browser is never allowed to scroll by itself (touch-action: none):
// when it is, now and then it takes the pen for a finger, cuts the stroke after a few pixels and scrolls the page instead.

/** Until when the hand resting on the screen is ignored; every sign of the pen pushes it ahead. */
let penUntil = 0
export const penSeen = () => { penUntil = performance.now() + 400 }
const penNear = () => performance.now() < penUntil

interface Touch { x: number; y: number }

/** Scrolls `scroller()` with the fingers that touch `el`, with momentum. `alone`: may a single finger scroll? (no, if it draws) */
export function fingerPan(el: HTMLElement, o: { scroller: () => HTMLElement | null; alone: () => boolean; zoom?: (factor: number, x: number, y: number) => void }): () => void {
  const off = new AbortController()
  const on = (type: string, f: (e: PointerEvent) => void, capture = false) => el.addEventListener(type, f as EventListener, { signal: off.signal, passive: true, capture })
  const fingers = new Map<number, Touch>()
  let vx = 0, vy = 0, time = 0, frame = 0, restX = 0, restY = 0, moved = 0

  const scroll = (dx: number, dy: number) => {
    const s = o.scroller()
    if (!s) return
    // the browser rounds the position: keep the fraction for the next step
    restX += dx; restY += dy
    const x = Math.trunc(restX), y = Math.trunc(restY)
    restX -= x; restY -= y
    s.scrollBy({ left: x, top: y, behavior: 'instant' })
  }
  const stop = () => { cancelAnimationFrame(frame); vx = vy = 0 }
  const glide = () => {
    let last = performance.now()
    const step = (now: number) => {
      const dt = Math.min(40, now - last)
      last = now
      scroll(vx * dt, vy * dt)
      const keep = Math.exp(-dt / 325)
      vx *= keep; vy *= keep
      if (Math.hypot(vx, vy) > 0.02 && !penNear()) frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
  }

  on('pointerdown', (e) => {
    stop()
    if (e.pointerType === 'pen') { penSeen(); fingers.clear(); return }
    if (e.pointerType !== 'touch' || penNear() || (e.target as Element).closest('.ink-chip')) return // the chip is dragged by itself
    if (!fingers.size) moved = 0
    fingers.set(e.pointerId, { x: e.clientX, y: e.clientY })
    time = e.timeStamp
  }, true)
  on('pointermove', (e) => {
    if (e.pointerType === 'pen') { penSeen(); return }
    const f = fingers.get(e.pointerId)
    if (!f) return
    if (penNear()) { fingers.clear(); stop(); return } // it was the palm
    const dx = f.x - e.clientX, dy = f.y - e.clientY
    const other = [...fingers].find(([id]) => id !== e.pointerId)?.[1]
    if (other && o.zoom) {
      const was = Math.hypot(f.x - other.x, f.y - other.y), now = Math.hypot(e.clientX - other.x, e.clientY - other.y)
      if (was > 20 && now > 20) o.zoom(now / was, (e.clientX + other.x) / 2, (e.clientY + other.y) / 2)
    }
    f.x = e.clientX; f.y = e.clientY
    if (!other && !o.alone()) return
    moved += Math.hypot(dx, dy)
    const share = 1 / fingers.size
    scroll(dx * share, dy * share)
    const dt = Math.max(1, e.timeStamp - time)
    time = e.timeStamp
    vx += (dx * share / dt - vx) * 0.4; vy += (dy * share / dt - vy) * 0.4
  }, true)
  const end = (e: PointerEvent) => {
    if (!fingers.delete(e.pointerId) || fingers.size) return
    if (e.type === 'pointerup' && e.timeStamp - time < 60 && Math.hypot(vx, vy) > 0.1) glide(); else stop()
  }
  on('pointerup', end, true)
  on('pointercancel', end, true)
  // a drag that ends over a link is not a tap
  el.addEventListener('click', (e) => { if (moved > 10) { e.preventDefault(); e.stopPropagation(); moved = 0 } }, { signal: off.signal, capture: true })
  return () => { stop(); off.abort() }
}

/** What scrolls around an element. */
export function scrollerOf(el: HTMLElement): HTMLElement | null {
  for (let p = el.parentElement; p; p = p.parentElement) if (/auto|scroll/.test(getComputedStyle(p).overflowY) && p.scrollHeight > p.clientHeight) return p
  return document.scrollingElement as HTMLElement | null
}
