// A sheet to write on with the pen: drawing, erasing, undo. No React here: each sample must cost as little as possible.
// Two layers: `ink` has the finished strokes, `wet` the one being written. The graphics chip takes the whole of a canvas again
// whenever it changes, so while the pen is down only `wet` does, and it is made of small tiles: just the one under the pen changes.
// With one big canvas, a tall sheet made every frame of the writing up to 3 times slower.
// Nor is one canvas ever copied to another while writing: the ink would show up only after the pen stops (that time does not
// appear in performance.now(), only on the screen).
import { drawRun, LiveStroke, touches, trace, type Look, type Point, type Sample } from './ink'
import { fingerPan, penSeen, scrollerOf } from './pan'

export const WIDTH = 800 // a sheet is always this wide on the inside and is shown at whatever width there is, like a picture
export const PAPERS = ['ruled', 'grid', 'dots', 'plain'] as const
export type Paper = (typeof PAPERS)[number]
export interface Tool { kind: 'pen' | 'marker' | 'eraser' | 'lasso'; color: string; size: number; assist: number; finger: boolean }
export interface Stroke { pts: Sample[]; look: Look; color: string; marker: boolean } // each stroke keeps the look it was written with

const GAP = 34, EDGE = 70, GROW = 240, MAX_HEIGHT = 3200, ERASER = 12

// ---------------------------------------------------------------- saving: only the samples, as small whole numbers

const texts = new WeakMap<Stroke, string>()
function encodeStroke(s: Stroke): string {
  let text = texts.get(s)
  if (text === undefined) {
    let x = 0, y = 0, p = 0
    const d = s.pts.map((q) => {
      const a = Math.round(q[0] * 10), b = Math.round(q[1] * 10), c = Math.round(q[2] * 100)
      const t = `${a - x} ${b - y} ${c - p}`
      x = a; y = b; p = c
      return t
    }).join(' ')
    text = JSON.stringify({ c: s.color, s: s.look.size, a: s.look.assist, ...(s.marker ? { m: 1 } : {}), d })
    texts.set(s, text)
  }
  return text
}
export const encode = (strokes: Stroke[]) => (strokes.length ? `[${strokes.map(encodeStroke).join(',')}]` : '')

export function decode(text: string): Stroke[] {
  if (!text) return []
  try {
    return (JSON.parse(text) as { c: string; s: number; a: number; m?: 1; d: string }[]).map((s) => {
      const n = s.d.split(' ').map(Number), pts: Sample[] = []
      let x = 0, y = 0, p = 0
      for (let i = 0; i + 2 < n.length; i += 3) { x += n[i]; y += n[i + 1]; p += n[i + 2]; pts.push([x / 10, y / 10, p / 100]) }
      const stroke: Stroke = { pts, look: { size: s.s, assist: s.a }, color: s.c, marker: !!s.m }
      texts.set(stroke, JSON.stringify(s)) // already written once: saving again costs nothing
      return stroke
    }).filter((s) => s.pts.length)
  } catch { return [] }
}

/** Samples closer than this say nothing new and only make the page bigger. Rounded here, so what is seen is what is saved. */
function thin(pts: Sample[]): Sample[] {
  const out: Sample[] = []
  pts.forEach((q, i) => {
    const last = out[out.length - 1]
    if (!last || i === pts.length - 1 || Math.hypot(q[0] - last[0], q[1] - last[1]) >= 0.9) out.push([Math.round(q[0] * 10) / 10, Math.round(q[1] * 10) / 10, Math.round(q[2] * 100) / 100])
  })
  return out
}

// ---------------------------------------------------------------- what is on a sheet, with its undo

/** Lives longer than its picture on the screen: a notebook only draws the sheets in sight. */
export class Ink {
  strokes: Stroke[]
  height: number
  paper: Paper
  /** address of the picture under the writing */
  bg: string
  /** the text of the PDF page under the writing */
  words: string
  past: Stroke[][] = []
  future: Stroke[][] = []
  /** the picture on the screen, if any */
  shown: (() => void) | null = null
  /** after each change by the person; never while the pen is down */
  changed: (kind: 'ink' | 'undo' | 'redo' | 'paper') => void = () => {}
  constructor(strokes: Stroke[] = [], height = 340, paper: Paper = 'ruled', bg = '', words = '') { this.words = words; this.strokes = strokes; this.height = height; this.paper = paper; this.bg = bg }

  did(before: Stroke[]) { this.past.push(before); this.future = []; this.changed('ink') }
  replace(strokes: Stroke[]) { const before = this.strokes; this.strokes = strokes; this.shown?.(); this.did(before) }
  private swap(from: Stroke[][], to: Stroke[][], kind: 'undo' | 'redo') {
    const next = from.pop()
    if (!next) return
    to.push(this.strokes)
    this.strokes = next
    this.shown?.()
    this.changed(kind)
  }
  undo() { this.swap(this.past, this.future, 'undo') }
  redo() { this.swap(this.future, this.past, 'redo') }
  setUnder(bg: string, height = this.height, words = '') { this.bg = bg; this.words = words; this.height = height; this.shown?.(); this.changed('paper') }
  setPaper(paper: Paper) { this.paper = paper; this.shown?.(); this.changed('paper') }
}

// ---------------------------------------------------------------- the picture

export type Box = [x0: number, y0: number, x1: number, y1: number]
const around = (pts: ArrayLike<number>[], pad: number): Box | null => {
  let b: Box | null = null
  for (const q of pts) b = b ? [Math.min(b[0], q[0] - pad), Math.min(b[1], q[1] - pad), Math.max(b[2], q[0] + pad), Math.max(b[3], q[1] + pad)] : [q[0] - pad, q[1] - pad, q[0] + pad, q[1] + pad]
  return b
}
const join = (a: Box | null, b: Box | null): Box | null => (a && b ? [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[2], b[2]), Math.max(a[3], b[3])] : a ?? b)
const meet = (a: Box, b: Box) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3]

const boxes = new WeakMap<Stroke, Box>()
export function boxOf(s: Stroke): Box {
  let b = boxes.get(s)
  if (!b) boxes.set(s, b = around(s.pts, s.look.size * 1.3 + 2)!)
  return b
}
export const boxAll = (list: Stroke[]) => list.reduce<Box | null>((b, s) => join(b, boxOf(s)), null)
export const shift = (s: Stroke, dx: number, dy: number): Stroke => ({ ...s, pts: s.pts.map(([x, y, p]): Sample => [Math.round((x + dx) * 10) / 10, Math.round((y + dy) * 10) / 10, p]) })

const paths = new WeakMap<Stroke, Path2D>()
function pathOf(s: Stroke): Path2D {
  let path = paths.get(s)
  if (!path) { path = new Path2D(); trace(path, s.pts, s.look); paths.set(s, path) }
  return path
}

/** Is most of the stroke inside the loop? */
function caught(s: Stroke, loop: Sample[]): boolean {
  let inside = 0
  for (const [x, y] of s.pts) {
    let odd = false
    for (let i = 0, j = loop.length - 1; i < loop.length; j = i++) {
      const [ax, ay] = loop[i], [bx, by] = loop[j]
      if (ay > y !== by > y && x < ((bx - ax) * (y - ay)) / (by - ay) + ax) odd = !odd
    }
    if (odd) inside++
  }
  return inside > s.pts.length * 0.6
}

interface Current {
  id: number; type: string; does: 'write' | 'erase' | 'lasso' | 'drag'; line: LiveStroke; before: Stroke[]
  x: number; y: number; x0: number; y0: number
}

const TILE = 384 // dots
const snap = ([x0, y0, x1, y1]: Box, k: number): Box => [Math.floor(x0 * k) / k, Math.floor(y0 * k) / k, Math.ceil(x1 * k) / k, Math.ceil(y1 * k) / k]
/** Draws only inside a box; use `snap` first, so that no seam shows. */
function within(g: CanvasRenderingContext2D, b: Box, draw: () => void) {
  g.save()
  g.beginPath()
  g.rect(b[0], b[1], b[2] - b[0], b[3] - b[1])
  g.clip()
  draw()
  g.restore()
}

/** The layer of what is moving, over the part of the sheet that is on the screen. */
class Wet {
  readonly el = document.createElement('div')
  private tiles: { g: CanvasRenderingContext2D; box: Box; used: boolean }[] = []
  private scale = 0
  private top = -1
  private size = ''
  constructor() { this.el.className = 'ink-wet' }

  /** css = px of the window per sheet unit */
  place(scale: number, css: number, y: number, tall: number) {
    const cols = Math.ceil((WIDTH * scale) / TILE), rows = Math.ceil((tall * scale) / TILE) + 1
    const top = Math.floor((y * scale) / TILE), size = `${cols} ${rows} ${scale} ${css}`
    if (size === this.size && top === this.top) return
    if (size !== this.size) {
      this.free()
      const px = (TILE * css) / scale
      this.tiles = Array.from({ length: cols * rows }, (_, i) => {
        const c = document.createElement('canvas')
        c.width = c.height = TILE
        c.style.cssText = `left:${(i % cols) * px}px;top:${Math.floor(i / cols) * px}px;width:${px}px;height:${px}px;display:none`
        this.el.append(c)
        return { g: c.getContext('2d')!, box: [0, 0, 0, 0], used: false }
      })
    } else this.wipe()
    Object.assign(this, { size, scale, top })
    this.el.style.top = `${(top * TILE * css) / scale}px`
    this.tiles.forEach((t, i) => {
      const x = (i % cols) * TILE, yy = (Math.floor(i / cols) + top) * TILE
      t.box = [x / scale, yy / scale, (x + TILE) / scale, (yy + TILE) / scale]
      t.g.setTransform(scale, 0, 0, scale, -x, -yy)
    })
  }
  /** Draws a piece of the layer again. */
  draw(box: Box, draw: (g: CanvasRenderingContext2D, b: Box) => void) {
    const b = snap(box, this.scale)
    for (const t of this.tiles) {
      if (!meet(t.box, b)) continue
      if (!t.used) { t.used = true; t.g.canvas.style.display = '' } // the browser takes every visible canvas again, even the clean ones
      within(t.g, b, () => { t.g.clearRect(b[0], b[1], b[2] - b[0], b[3] - b[1]); draw(t.g, b) })
    }
  }
  wipe() {
    for (const t of this.tiles) if (t.used) { t.g.clearRect(t.box[0], t.box[1], t.box[2] - t.box[0], t.box[3] - t.box[1]); t.used = false; t.g.canvas.style.display = 'none' }
  }
  free() { for (const { g: { canvas: c } } of this.tiles) { c.width = c.height = 0; c.remove() } this.tiles = []; this.size = '' }
}

export class Sheet {
  tool: Tool | null = null
  selection: Stroke[] = []
  readonly data: Ink
  private host: HTMLElement
  private view = document.createElement('canvas')
  private wet = new Wet()
  private ink = this.view.getContext('2d', { alpha: false })!
  private scale = 0 // canvas dots per sheet unit
  private current: Current | null = null
  private dirty: Box | null = null // what is drawn on the top layer and changes in the next frame
  private drawn = 0
  private frame = 0
  private pumping = 0
  private fitting = 0
  private off = new AbortController()
  private watch: ResizeObserver
  private unpan: () => void = () => {}
  private selected: (box: Box | null) => void
  private grows: boolean

  constructor(host: HTMLElement, data: Ink, o: { grows?: boolean; pans?: boolean; selected?: (box: Box | null) => void } = {}) {
    this.host = host
    this.data = data
    this.grows = !!o.grows
    this.selected = o.selected ?? (() => {})
    host.append(this.view, this.wet.el)
    data.shown = () => { this.select([]); this.fetchUnder(); this.fit(); this.redraw() }
    const on = <K extends keyof HTMLElementEventMap>(type: K, f: (e: HTMLElementEventMap[K]) => void, passive = true) => host.addEventListener(type, f, { signal: this.off.signal, passive })
    on('pointerdown', this.down, false)
    on('pointermove', this.move)
    on('pointerup', this.up)
    on('pointercancel', this.up)
    on('contextmenu', (e) => { if (this.tool) e.preventDefault() }, false)
    if (o.pans) this.unpan = fingerPan(host, { scroller: () => (this.tool ? scrollerOf(host) : null), alone: () => !this.tool?.finger })
    this.watch = new ResizeObserver(() => { window.clearTimeout(this.fitting); if (this.scale) this.fitting = window.setTimeout(() => this.fit(), 150); else this.fit() })
    this.watch.observe(host)
    this.fetchUnder()
    this.fit()
  }

  destroy() {
    this.off.abort()
    this.unpan()
    this.watch.disconnect()
    window.clearTimeout(this.fitting)
    cancelAnimationFrame(this.frame)
    cancelAnimationFrame(this.pumping)
    this.data.shown = null
    this.view.width = this.view.height = 0 // tablets run out of canvas memory otherwise
    this.view.remove()
    this.wet.free()
    this.wet.el.remove()
  }

  setTool(tool: Tool | null) {
    if (tool?.kind !== 'lasso') this.select([])
    this.tool = tool
    this.host.style.touchAction = tool ? 'none' : '' // see pan.ts
  }

  // ------------------------------------------------ drawing

  private fit() {
    const w = this.host.clientWidth
    if (!w) return
    if (this.current) { window.clearTimeout(this.fitting); this.fitting = window.setTimeout(() => this.fit(), 300); return } // never under the pen
    const { height } = this.data
    if (this.grows) this.host.style.height = `${(height * w) / WIDTH}px`
    // sharper than 2 is not visible, only slower; very big sheets give up some sharpness instead of memory
    const dots = Math.min(devicePixelRatio, 2, Math.sqrt(12e6 / (w * w * height / WIDTH)))
    const cw = Math.round(w * dots), ch = Math.round((height * w * dots) / WIDTH)
    if (cw === this.view.width && ch === this.view.height) return
    const taller = cw === this.view.width && ch > this.view.height && this.drawn >= this.data.strokes.length
    const old = taller ? this.view : null
    if (old) { // only the new part needs drawing: the writing doesn't blink
      this.view = document.createElement('canvas')
      this.ink = this.view.getContext('2d', { alpha: false })!
    }
    this.view.width = cw
    this.view.height = ch
    this.scale = cw / WIDTH
    this.dirty = null
    this.ink.setTransform(this.scale, 0, 0, this.scale, 0, 0)
    if (old) {
      this.ink.save()
      this.ink.resetTransform()
      this.ink.drawImage(old, 0, 0)
      this.ink.restore()
      this.repair([0, old.height / this.scale - 2, WIDTH, height])
      old.replaceWith(this.view)
      old.width = old.height = 0
    } else this.redraw()
  }

  private place() {
    const r = this.host.getBoundingClientRect(), css = r.width / WIDTH
    const tall = Math.min(this.data.height, innerHeight / css)
    this.wet.place(this.scale, css, Math.max(0, Math.min(this.data.height - tall, -r.top / css)), tall)
  }

  private paperOn(g: CanvasRenderingContext2D, [x0, y0, x1, y1]: Box) {
    const { paper } = this.data
    g.globalCompositeOperation = 'source-over'
    g.fillStyle = '#fff'
    g.fillRect(x0, y0, x1 - x0, y1 - y0)
    const im = this.under
    if (im?.complete && im.naturalWidth) { // the same rule as in export/ink.py
      const k = Math.min(WIDTH / im.naturalWidth, this.data.height / im.naturalHeight)
      g.drawImage(im, (WIDTH - im.naturalWidth * k) / 2, 0, im.naturalWidth * k, im.naturalHeight * k)
    }
    if (paper === 'plain' || im) return
    g.fillStyle = paper === 'dots' ? '#b9c2dd' : '#e1e6f5'
    for (let y = Math.max(1, Math.floor(y0 / GAP)) * GAP; y < y1 + 1; y += GAP) {
      if (paper === 'dots') for (let x = GAP / 2; x < WIDTH; x += GAP) g.fillRect(x - 0.9, y - 0.9, 1.8, 1.8)
      else g.fillRect(0, y - 0.5, WIDTH, 1)
    }
    if (paper === 'grid') for (let x = GAP / 2; x < WIDTH; x += GAP) g.fillRect(x - 0.5, y0, 1, y1 - y0)
  }

  private stroke(g: CanvasRenderingContext2D, s: Stroke) {
    // "darken" lets the writing show through the marker, and passing twice doesn't get darker
    g.globalCompositeOperation = s.marker ? 'darken' : 'source-over'
    g.fillStyle = s.color
    g.fill(pathOf(s))
  }

  private redraw() {
    if (!this.scale) return
    this.paperOn(this.ink, [0, 0, WIDTH, this.data.height])
    this.drawn = 0
    this.pump()
  }

  /** Draws the strokes that are missing, a little per frame: opening a page full of writing doesn't freeze it. */
  private pump = () => {
    cancelAnimationFrame(this.pumping)
    const t0 = performance.now(), { strokes } = this.data
    while (this.drawn < strokes.length && performance.now() - t0 < 12) {
      const s = strokes[this.drawn++]
      if (!this.hidden.includes(s)) this.stroke(this.ink, s)
    }
    if (this.drawn < strokes.length) this.pumping = requestAnimationFrame(this.pump)
  }
  private under: HTMLImageElement | null = null
  /** Gets the picture under the writing, if it changed. */
  private async fetchUnder() {
    const { bg } = this.data
    if (!bg) { this.under = null; return }
    if (this.under?.getAttribute('src') === bg) return
    const im = this.under = new Image()
    im.src = bg
    try { await im.decode() } catch { return }
    if (this.under === im && !this.off.signal.aborted) this.redraw()
  }
  private hidden: Stroke[] = [] // being dragged: they are on the top layer

  /** Draws again only a piece of the sheet. */
  private repair(box: Box | null) {
    if (!box) return
    if (this.drawn < this.data.strokes.length) { this.redraw(); return }
    const b = snap(box, this.scale)
    within(this.ink, b, () => {
      this.paperOn(this.ink, b)
      for (const s of this.data.strokes) if (meet(boxOf(s), b) && !this.hidden.includes(s)) this.stroke(this.ink, s)
    })
    this.drawn = this.data.strokes.length
  }

  private wipe() { this.wet.wipe(); this.dirty = null }

  private ask() { if (!this.frame) this.frame = requestAnimationFrame(this.paint) }
  /** Once per screen frame, whatever the number of samples that arrived. */
  private paint = () => {
    this.frame = 0
    const c = this.current
    if (!c) return
    if (c.does === 'write') { this.paintLine(c.line); return }
    this.wipe()
    if (c.does === 'erase') {
      this.wet.draw(around([[c.x, c.y]], ERASER + 2)!, (g) => { g.strokeStyle = '#868e96'; g.lineWidth = 1.2; g.beginPath(); g.arc(c.x, c.y, ERASER, 0, 7); g.stroke() })
    } else if (c.does === 'lasso') {
      this.wet.draw(around(c.line.pts, 3)!, (g) => {
        g.strokeStyle = '#4c6ef5'; g.lineWidth = 1.6; g.setLineDash([6, 5]); g.beginPath()
        for (const [x, y] of c.line.pts) g.lineTo(x, y)
        g.stroke(); g.setLineDash([])
      })
    } else {
      const b = boxAll(this.selection)!, dx = c.x - c.x0, dy = c.y - c.y0
      this.wet.draw([b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy], (g) => { g.translate(dx, dy); for (const s of this.selection) this.stroke(g, s) })
    }
  }

  private paintLine(live: LiveStroke) {
    const { size } = live.look, { line } = live, { color } = this.tool!
    const known = line.length
    const { tail } = live.step()
    const fresh: Point[] = line.slice(Math.max(0, known - 1))
    const pad = size * 2 + 3
    const next = around(tail, pad)
    const box = join(join(this.dirty, next), fresh.length > 1 ? around(fresh, pad) : null)
    this.dirty = next
    if (!box) return
    this.wet.draw(box, (g, b) => {
      g.strokeStyle = g.fillStyle = color
      // the older parts that cross this piece come back too (the loop of an "e")
      let from = -1
      for (let i = 0; i < line.length; i++) {
        const q = line[i], near = q[0] > b[0] - pad && q[0] < b[2] + pad && q[1] > b[1] - pad && q[1] < b[3] + pad
        if (near && from < 0) from = Math.max(0, i - 1)
        if (from >= 0 && (!near || i === line.length - 1)) { drawRun(g, line, size, from, i); from = -1 }
      }
      drawRun(g, tail, size)
    })
  }

  // ------------------------------------------------ the pen

  private sample(e: PointerEvent, c: Current, r: DOMRect): Sample {
    c.x = ((e.clientX - r.left) * WIDTH) / r.width
    c.y = ((e.clientY - r.top) * WIDTH) / r.width
    return [c.x, c.y, e.pointerType === 'pen' && this.tool?.kind !== 'marker' ? e.pressure : 0.5]
  }

  private down = (e: PointerEvent) => {
    const { tool } = this
    if (e.pointerType === 'pen') penSeen()
    if (!tool || !this.scale || (e.pointerType === 'mouse' && e.button !== 0)) return
    e.preventDefault() // no text selection, no dragging of the block
    if (this.current) {
      // the pen wins over a palm that touched a moment before; a second finger means scrolling, not drawing
      if (this.current.type !== 'touch' || e.pointerType === 'mouse') return
      this.drop()
      if (e.pointerType === 'touch') return
    }
    if (e.pointerType === 'touch' && !tool.finger) return
    if (e.isTrusted) this.host.setPointerCapture(e.pointerId) // not the points the desktop window gives (desktop/…/pen.js)
    this.place()
    const c: Current = {
      id: e.pointerId, type: e.pointerType, before: this.data.strokes, line: new LiveStroke({ size: tool.size, assist: tool.assist }), x: 0, y: 0, x0: 0, y0: 0,
      does: tool.kind === 'eraser' || e.buttons & 34 ? 'erase' : tool.kind === 'lasso' ? 'lasso' : 'write', // 32 = eraser end of the pen, 2 = its side button
    }
    const q = this.sample(e, c, this.host.getBoundingClientRect())
    c.x0 = c.x; c.y0 = c.y
    if (c.does === 'lasso') {
      const b = boxAll(this.selection)
      if (b && c.x > b[0] - 8 && c.x < b[2] + 8 && c.y > b[1] - 8 && c.y < b[3] + 8) {
        c.does = 'drag'
        this.hidden = this.selection
        this.selected(null)
        this.repair(b)
      } else this.select([])
    }
    this.current = c
    this.wipe()
    this.wet.el.style.mixBlendMode = c.does === 'write' && tool.kind === 'marker' ? 'darken' : ''
    c.line.add(q)
    if (c.does === 'erase') this.erase(c.x, c.y)
    this.ask()
  }

  private move = (e: PointerEvent) => {
    if (e.pointerType === 'pen') penSeen()
    const c = this.current
    if (!c || e.pointerId !== c.id) return
    const r = this.host.getBoundingClientRect() // again each time: the page may have moved under the pen
    const many = e.getCoalescedEvents?.() ?? []
    for (const p of many.length ? many : [e]) {
      const q = this.sample(p, c, r)
      if (c.does === 'erase') this.erase(q[0], q[1]); else if (c.does !== 'drag') c.line.add(q)
    }
    this.ask()
  }

  /** Forgets what was being done. */
  private drop() {
    const c = this.current
    this.current = null
    this.wipe()
    if (c?.does === 'erase' && this.data.strokes !== c.before) { this.data.strokes = c.before; this.redraw() }
    if (c?.does === 'drag') this.release()
  }
  private release() { const was = this.hidden; this.hidden = []; this.repair(boxAll(was)) }

  private up = (e: PointerEvent) => {
    const c = this.current, { data } = this
    if (!c || e.pointerId !== c.id) return
    if (e.type === 'pointercancel' && e.pointerType !== 'pen') { this.drop(); return }
    if (e.type === 'pointerup' && c.does !== 'erase') { // the last point may not have come as a move
      const last = c.line.pts[c.line.pts.length - 1]
      const q = this.sample(e, c, this.host.getBoundingClientRect())
      c.line.add([q[0], q[1], last[2]])
    }
    this.current = null
    if (c.does === 'erase') {
      this.wipe()
      if (data.strokes !== c.before) data.did(c.before)
      return
    }
    if (c.does === 'lasso') {
      this.wipe()
      this.select(c.line.pts.length > 4 ? data.strokes.filter((s) => caught(s, c.line.pts)) : [])
      return
    }
    if (c.does === 'drag') {
      const moved = this.selection.map((s) => shift(s, c.x - c.x0, c.y - c.y0)), old = this.selection
      const still = Math.hypot(c.x - c.x0, c.y - c.y0) < 2
      this.hidden = []
      if (!still) data.strokes = data.strokes.map((s) => moved[old.indexOf(s)] ?? s)
      this.repair(join(boxAll(old), boxAll(moved)))
      this.wipe()
      if (!still) data.did(c.before)
      this.select(still ? old : moved)
      return
    }
    const { color, kind } = this.tool!
    const s: Stroke = { pts: thin(c.line.pts), look: c.line.look, color, marker: kind === 'marker' }
    data.strokes = [...data.strokes, s]
    this.pump()
    this.wipe()
    const low = boxOf(s)[3]
    if (this.grows && low > data.height - EDGE && data.height < MAX_HEIGHT) { data.height = Math.min(MAX_HEIGHT, data.height + GROW); this.fit() }
    data.did(c.before)
  }

  private erase(x: number, y: number) {
    const hit = this.data.strokes.filter((s) => touches(s.pts, x, y, ERASER + s.look.size / 2))
    if (!hit.length) return
    const whole = this.drawn >= this.data.strokes.length
    this.data.strokes = this.data.strokes.filter((s) => !hit.includes(s))
    if (!whole) { this.redraw(); return }
    this.drawn = this.data.strokes.length
    this.repair(boxAll(hit))
  }

  // ------------------------------------------------ the selection

  select(list: Stroke[]) {
    if (!list.length && !this.selection.length) return
    this.selection = list
    this.selected(boxAll(list))
  }
  removeSelected() { this.data.replace(this.data.strokes.filter((s) => !this.selection.includes(s))) }
  /** Puts strokes in the part of the sheet that is on the screen and selects them. */
  paste(list: Stroke[]) {
    const b = boxAll(list)
    if (!b) return
    const r = this.host.getBoundingClientRect(), k = WIDTH / r.width
    const y = Math.max(20, Math.min(this.data.height - (b[3] - b[1]) - 10, (Math.max(0, -r.top) + 90) * k))
    const x = Math.max(10, Math.min(WIDTH - (b[2] - b[0]) - 10, b[0] + 20))
    const fresh = list.map((s) => shift(s, x - b[0], y - b[1]))
    this.data.replace([...this.data.strokes, ...fresh])
    this.select(fresh)
  }
  get writing() { return !!this.current }
}
