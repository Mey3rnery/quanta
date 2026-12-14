// Handwriting: from the raw pen samples to a smooth, pressure-sensitive shape.
// Only the raw samples are kept; the look (smoothness, width) is computed from them and can change later.
import { getStroke } from 'perfect-freehand'

/** x, y in page pixels; p = pressure 0..1 */
export type Sample = [x: number, y: number, p: number]

const STEP = 2 // px between the points of the curve
const NEAR = 0.3 // px: closer samples add nothing

/** A point of the computed curve; u = which sample it belongs to (2.5 = halfway between the third and the fourth). */
export type Point = [x: number, y: number, p: number, u: number]

/** A curve through all the samples (centripetal Catmull-Rom), cut in equal steps: fast strokes arrive as few, far points. */
function curve(raw: Sample[]): Point[] {
  const pts = raw.filter((q, i) => i === 0 || Math.hypot(q[0] - raw[i - 1][0], q[1] - raw[i - 1][1]) > NEAR)
  if (pts.length < 3) return pts.map(([x, y, p], i) => [x, y, p, i])
  const out: Point[] = [[...pts[0], 0]]
  let px = pts[0][0], py = pts[0][1], pp = pts[0][2], pu = 0, left = STEP
  const reach = (x: number, y: number, p: number, u: number) => {
    let len = Math.hypot(x - px, y - py)
    while (len >= left && len > 0) {
      const f = left / len
      px += (x - px) * f; py += (y - py) * f; pp += (p - pp) * f; pu += (u - pu) * f
      out.push([px, py, pp, pu])
      len -= left
      left = STEP
    }
    left -= len
    px = x; py = y; pp = p; pu = u
  }
  const gap = (u: Sample, v: Sample) => Math.max(Math.sqrt(Math.hypot(u[0] - v[0], u[1] - v[1])), 1e-3)
  for (let i = 0; i < pts.length - 1; i++) {
    const b = pts[i], c = pts[i + 1]
    const a = pts[i - 1] ?? [2 * b[0] - c[0], 2 * b[1] - c[1], b[2]]
    const d = pts[i + 2] ?? [2 * c[0] - b[0], 2 * c[1] - b[1], c[2]]
    const t1 = gap(a, b), t2 = t1 + gap(b, c), t3 = t2 + gap(c, d)
    const n = Math.max(1, Math.ceil(Math.hypot(c[0] - b[0], c[1] - b[1]) / 1.5))
    for (let k = 1; k <= n; k++) {
      const t = t1 + ((t2 - t1) * k) / n
      const at = (j: 0 | 1) => {
        const mix = (u: number, v: number, t0: number, te: number) => u + ((v - u) * (t - t0)) / (te - t0)
        const A = mix(a[j], b[j], 0, t1), B = mix(b[j], c[j], t1, t2), C = mix(c[j], d[j], t2, t3)
        return mix(mix(A, B, 0, t2), mix(B, C, t1, t3), t1, t2)
      }
      reach(at(0), at(1), b[2] + ((c[2] - b[2]) * k) / n, i + k / n)
    }
  }
  out.push([...pts[pts.length - 1], pts.length - 1])
  return out
}

/** Averages each point with the same number of neighbours on both sides. Unlike a filter that only looks back, the line does
 *  not trail behind the pen, and both ends stay exactly where the pen touched and left. */
function soften(pts: Point[], sigma: number, columns: (0 | 1 | 2)[]): Point[] {
  if (sigma <= 0 || pts.length < 3) return pts
  const reach = Math.ceil(sigma * 2.5)
  const w = Array.from({ length: reach + 1 }, (_, k) => Math.exp(-(k * k) / (2 * sigma * sigma)))
  return pts.map((q, i) => {
    const r = Math.min(reach, i, pts.length - 1 - i)
    const out: Point = [...q]
    for (const j of columns) {
      let sum = q[j], total = 1
      for (let k = 1; k <= r; k++) { sum += w[k] * (pts[i - k][j] + pts[i + k][j]); total += 2 * w[k] }
      out[j] = sum / total
    }
    return out
  })
}

export interface Look {
  /** px at normal pressure */
  size: number
  /** 0 = exactly what the hand did; 1 = strong help */
  assist: number
}

/** How far the smoothing looks, in px. Few, far samples (fast stroke, slow browser) need more help than many close ones. */
function strength(raw: Sample[], assist: number): number {
  let length = 0
  for (let i = 1; i < raw.length; i++) length += Math.hypot(raw[i][0] - raw[i - 1][0], raw[i][1] - raw[i - 1][1])
  return 0.8 + 5 * assist ** 1.6 + 0.8 * assist * Math.min(30, length / Math.max(1, raw.length - 1))
}

/** The points of the line after smoothing. */
export function smooth(raw: Sample[], assist: number, px = strength(raw, assist)): Point[] {
  return refine(soften(curve(raw), 5, [2]), px) // pressure sensors are jumpy: always even it out
}

function refine(base: Point[], px: number): Point[] {
  const once = soften(base, px / STEP, [0, 1]), twice = soften(once, px / STEP, [0, 1])
  // averaging shrinks loops; adding back what the second pass took away keeps small letters at their size
  return once.map((q, i) => [2 * q[0] - twice[i][0], 2 * q[1] - twice[i][1], q[2], q[3]])
}

/** What the shape is drawn on: a canvas Path2D, or anything with the same four moves (an SVG path). */
export interface Pen { moveTo(x: number, y: number): void; quadraticCurveTo(cx: number, cy: number, x: number, y: number): void; ellipse(x: number, y: number, rx: number, ry: number, rot: number, a0: number, a1: number): void; closePath(): void }

/** A dot (the one on an "i", a full stop): the pen touched and left almost in the same place. */
function dot(raw: Sample[], size: number): Sample | null {
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity, p = 0
  for (const q of raw) { x0 = Math.min(x0, q[0]); x1 = Math.max(x1, q[0]); y0 = Math.min(y0, q[1]); y1 = Math.max(y1, q[1]); p = Math.max(p, q[2]) }
  // a quick tap hardly registers any pressure, so a dot never gets thinner than the line
  return Math.hypot(x1 - x0, y1 - y0) < Math.max(3, size * 0.8) ? [(x0 + x1) / 2, (y0 + y1) / 2, size * (0.72 + 0.35 * p)] : null
}

/** Light strokes stay visible: the first samples of a fast stroke come with almost no pressure. */
const press = (p: number) => 0.2 + 0.8 * Math.min(1, p) ** 0.7

/** Draws the filled shape of a stroke on `to`. */
export function trace(to: Pen, raw: Sample[], { size, assist }: Look): void {
  const d = dot(raw, size)
  if (d) return to.ellipse(d[0], d[1], d[2], d[2], 0, 0, 2 * Math.PI)
  const line = smooth(raw, assist).map(([x, y, p]): Sample => [x, y, press(p)])
  const o = getStroke(line, { size: size * 1.2, thinning: 0.6, smoothing: 0.6, streamline: 0, simulatePressure: false, last: true, start: { cap: true }, end: { cap: true } })
  // curves through the midpoints, so the border has no corners either
  to.moveTo((o[0][0] + o[1][0]) / 2, (o[0][1] + o[1][1]) / 2)
  for (let i = 1; i <= o.length; i++) {
    const a = o[i % o.length], b = o[(i + 1) % o.length]
    to.quadraticCurveTo(a[0], a[1], (a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
  }
  to.closePath()
}

/** Line width at a pressure: the same rule getStroke applies in trace(). */
const width = (size: number, p: number) => size * 1.2 * (0.4 + 1.2 * press(p))

/** Draws a run of points as a line of changing width: much cheaper than the final shape, and looks the same while writing. */
export function drawRun(g: CanvasRenderingContext2D, pts: Point[], size: number, from = 0, to = pts.length - 1): void {
  if (to < from) return
  g.lineCap = g.lineJoin = 'round'
  if (to === from) { g.beginPath(); g.arc(pts[from][0], pts[from][1], width(size, pts[from][2]) / 2, 0, 7); g.fill(); return }
  let i = from
  while (i < to) {
    const w = width(size, pts[i][2])
    g.lineWidth = w
    g.beginPath()
    g.moveTo(pts[i][0], pts[i][1])
    do { i++; g.lineTo(pts[i][0], pts[i][1]) } while (i < to && Math.abs(width(size, pts[i][2]) - w) < 0.15)
    g.stroke()
  }
}

/** The stroke being written. Ink that is on the screen must stay where it is: if it is smoothed again behind the pen, or drawn
 *  ahead of it by guessing, writing feels like pulling chewing gum. So here the line goes through the samples, ends at the pen
 *  and gets only a touch of smoothing (its last few pixels, `tail`). The smoothness the person chose comes when the pen lifts. */
export class LiveStroke {
  readonly pts: Sample[] = []
  readonly look: Look
  /** what no longer changes */
  readonly line: Point[] = []
  private even: Sample[] = [] // the samples with steadier pressure
  private done = 0
  constructor(look: Look) { this.look = look }

  add(q: Sample): void {
    const end = this.pts[this.pts.length - 1]
    if (end && Math.hypot(q[0] - end[0], q[1] - end[1]) <= NEAR) { end[2] = Math.max(end[2], q[2]); return }
    const before = this.even[this.even.length - 1]
    this.pts.push(q)
    this.even.push([q[0], q[1], before ? before[2] + (q[2] - before[2]) * 0.3 : q[2]])
  }

  step(): { tail: Point[] } {
    const pts = this.even, { line } = this
    if (pts.length < 3) return { tail: curve(pts) }
    const px = Math.min(1.4, strength(pts.slice(-24), this.look.assist)), reach = 5 * px
    // walking back from the pen: the last sample far enough not to change any more
    const back = (from: number) => { let i = from, d = 0; while (i > 0 && d < reach) { d += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]); i-- } return i }
    const safe = Math.max(this.done, back(pts.length - 1) - 1)
    const from = Math.max(0, back(this.done) - 1) // what is before, so that the new stretch continues it
    const tail: Point[] = []
    for (const q of refine(soften(curve(pts.slice(from)), 1, [2]), px)) {
      const u = q[3] + from
      if (u <= this.done && line.length) continue
      if (u <= safe) line.push(q); else tail.push(q)
    }
    this.done = safe
    if (line.length) tail.unshift(line[line.length - 1])
    return { tail }
  }
}

/** Does the eraser at x, y touch this stroke? */
export function touches(raw: Sample[], x: number, y: number, r: number): boolean {
  return raw.some(([bx, by], i) => {
    const [ax, ay] = raw[Math.max(0, i - 1)]
    const dx = bx - ax, dy = by - ay
    const t = Math.min(1, Math.max(0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1)))
    return Math.hypot(x - ax - t * dx, y - ay - t * dy) < r
  })
}
