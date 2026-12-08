import { Group, Text, UnstyledButton } from '@mantine/core'
import { useElementSize } from '@mantine/hooks'
import { useMemo, useState } from 'react'
import { fmtNum } from './SensorChart'

export interface Series {
  name: string
  xs: (number | null)[]
  ys: (number | null)[]
}
export interface Marker {
  x: number
  y: number
  label: string
}
export interface Rule {
  x?: number
  y?: number
  label?: string
}

/** Fixed categorical order (validated palette); series keep their slot, never re-ordered by rank. */
export const SERIES_VARS = Array.from({ length: 8 }, (_, i) => `var(--series-${i + 1})`)

function niceTicks(a: number, b: number, count = 5): number[] {
  const span = b - a
  if (!(span > 0)) return [a]
  const raw = span / count
  const mag = 10 ** Math.floor(Math.log10(raw))
  const f = raw / mag
  const step = (f >= 5 ? 10 : f >= 2 ? 5 : f >= 1 ? 2 : 1) * mag
  const out: number[] = []
  for (let v = Math.ceil(a / step) * step; v <= b + step * 1e-9; v += step) out.push(Number(v.toPrecision(12)))
  return out
}

export const H = 380
export const PAD = { top: 14, right: 16, bottom: 44, left: 72 }

/**
 * Line chart for measured data: several series, linear/log axes, drag to zoom on x (double-click resets),
 * crosshair with every series' value, optional peak markers and a fitted line.
 */
export default function DataChart({
  series, xLabel, yLabel, logX, logY, markers = [], fit, range, onRange, hidden = [], onToggle,
  xTicks, rules = [], colors, yDomain, legend = true, dots = [], dashed = [], curve, fat = [], reverseX = false,
}: {
  series: Series[]
  xLabel: string
  yLabel: string
  logX?: boolean
  logY?: boolean
  markers?: Marker[]
  fit?: { slope: number; intercept: number; xmin: number; xmax: number; transform?: (x: number) => number }
  range: [number, number] | null
  onRange: (r: [number, number] | null) => void
  hidden?: number[]
  onToggle?: (i: number) => void
  /** labelled x positions (k-path: Γ, X, L…) drawn as vertical lines instead of numeric ticks */
  xTicks?: { x: number; label: string }[]
  /** dashed reference lines (E_F, zero…) */
  rules?: Rule[]
  /** colour per series (default: the categorical palette) */
  colors?: string[]
  yDomain?: [number, number]
  legend?: boolean
  /** series drawn as points (measured or computed values) instead of a line */
  dots?: number[]
  /** series drawn dashed (a second calculation over the first) */
  dashed?: number[]
  /** a fitted curve (any shape), drawn dashed over the data */
  curve?: [number, number][]
  /** fat bands: per group a colour and, per series, the weight (0–1) of each point, drawn as circles */
  fat?: { color: string; w: ((number | null)[] | undefined)[] }[]
  /** x grows to the left (XPS binding energy, IR wavenumber) */
  reverseX?: boolean
}) {
  const { ref, width } = useElementSize()
  const [drag, setDrag] = useState<[number, number] | null>(null)
  const [hoverX, setHoverX] = useState<number | null>(null)
  const [hoverY, setHoverY] = useState(0)
  const color = (i: number) => colors?.[i] ?? SERIES_VARS[i % 8]
  const many = series.length > 10
  const w = Math.max(width, 320)
  const iw = w - PAD.left - PAD.right
  const ih = H - PAD.top - PAD.bottom
  const tx = (v: number, log?: boolean) => (log ? Math.log10(v) : v)

  // points per series (finite, positive on log axes), sorted by x, limited to the zoom range
  const pts = useMemo(
    () =>
      series.map((s) => {
        const p: [number, number][] = []
        for (let i = 0; i < s.xs.length; i++) {
          const x = s.xs[i]
          const y = s.ys[i]
          if (x === null || y === null || !Number.isFinite(x) || !Number.isFinite(y)) continue
          if ((logX && x <= 0) || (logY && y <= 0)) continue
          p.push([x, y])
        }
        return p
      }),
    [series, logX, logY],
  )
  const visible = pts.map((p, i) => (hidden.includes(i) ? [] : range ? p.filter(([x]) => x >= range[0] && x <= range[1]) : p))
  const all = visible.flat()
  if (!all.length) return <div ref={ref}><Text c="dimmed" ta="center" py="xl">Sem pontos para mostrar.</Text></div>

  let x0 = range ? tx(range[0], logX) : Math.min(...all.map((p) => tx(p[0], logX)))
  let x1 = range ? tx(range[1], logX) : Math.max(...all.map((p) => tx(p[0], logX)))
  let y0 = yDomain ? tx(yDomain[0], logY) : Math.min(...all.map((p) => tx(p[1], logY)))
  let y1 = yDomain ? tx(yDomain[1], logY) : Math.max(...all.map((p) => tx(p[1], logY)))
  if (x0 === x1) { x0 -= 1; x1 += 1 }
  if (dots.length && !range) { // room for the whole marker at the ends
    const px = (x1 - x0) * 0.03
    x0 -= px
    x1 += px
  }
  if (y0 === y1) { y0 -= 1; y1 += 1 }
  const py = yDomain ? 0 : (y1 - y0) * 0.06
  y0 -= py
  y1 += py
  // room above the highest peak for its label (~26 px), so marker labels are never cut off
  const visMarkers = markers.filter((m) => !range || (m.x >= range[0] && m.x <= range[1]))
  if (visMarkers.length && !yDomain) {
    const top = Math.max(...visMarkers.map((m) => tx(m.y, logY)))
    const need = 26 / ih // fraction of the plot height
    const frac = (y1 - top) / (y1 - y0)
    if (frac < need) y1 = (top - y0 * need) / (1 - need) + (y1 - y0) * 0.01
  }
  const X = (v: number) => PAD.left + (reverseX ? 1 - (tx(v, logX) - x0) / (x1 - x0) : (tx(v, logX) - x0) / (x1 - x0)) * iw
  const Y = (v: number) => PAD.top + (1 - (tx(v, logY) - y0) / (y1 - y0)) * ih
  const invX = (px: number) => {
    const f = (px - PAD.left) / iw
    const t = x0 + (reverseX ? 1 - f : f) * (x1 - x0)
    return logX ? 10 ** t : t
  }
  const ticks = (a: number, b: number, log?: boolean) => {
    if (!log) return niceTicks(a, b)
    const out: number[] = []
    for (let d = Math.ceil(a); d <= Math.floor(b); d++) out.push(10 ** d)
    return out.length >= 2 ? out : niceTicks(10 ** a, 10 ** b).filter((v) => v > 0)
  }

  // min/max decimation per pixel column keeps big files (thousands of points) fast and faithful
  const path = (p: [number, number][]) => {
    // two consecutive points at the same x are a jump in a k-path (H|P): lift the pen instead of drawing a vertical line
    if (p.length <= iw * 2) return p.map(([x, y], i) => `${i && !(xTicks && x === p[i - 1][0]) ? 'L' : 'M'}${X(x).toFixed(1)},${Y(y).toFixed(1)}`).join('')
    const cols = new Map<number, [number, number, number, number]>()
    for (const [x, y] of p) {
      const c = Math.round(X(x))
      const yy = Y(y)
      const e = cols.get(c)
      if (!e) cols.set(c, [yy, yy, yy, yy])
      else { e[0] = Math.min(e[0], yy); e[1] = Math.max(e[1], yy); e[3] = yy }
    }
    let d = ''
    for (const [c, [mn, mx, first, last]] of cols) d += `${d ? 'L' : 'M'}${c},${first.toFixed(1)}L${c},${mn.toFixed(1)}L${c},${mx.toFixed(1)}L${c},${last.toFixed(1)}`
    return d
  }
  const nearest = (p: [number, number][], x: number) => {
    let lo = 0
    let hi = p.length - 1
    if (hi < 0) return null
    while (hi - lo > 1) {
      const m = (lo + hi) >> 1
      if (p[m][0] < x) lo = m
      else hi = m
    }
    return Math.abs(p[lo][0] - x) <= Math.abs(p[hi][0] - x) ? p[lo] : p[hi]
  }
  const sorted = visible.map((p) => [...p].sort((a, b) => a[0] - b[0]))
  const localX = (e: React.PointerEvent<SVGSVGElement>) => e.clientX - e.currentTarget.getBoundingClientRect().left
  // values under the cursor; with many series (bands) only the one closest to the pointer
  const shown = (hx: number) => {
    const all = sorted.map((p, i) => [i, nearest(p, invX(hx))] as const).filter((v): v is readonly [number, [number, number]] => v[1] !== null)
    if (!many || !all.length) return all
    return [all.reduce((a, b) => (Math.abs(Y(b[1][1]) - hoverY) < Math.abs(Y(a[1][1]) - hoverY) ? b : a))]
  }

  return (
    <div ref={ref} style={{ position: 'relative' }} className="data-chart">
      {legend && series.length > 1 && (
        <Group gap="md" mb={6}>
          {series.map((s, i) => (
            <UnstyledButton key={i} onClick={() => onToggle?.(i)} style={{ opacity: hidden.includes(i) ? 0.35 : 1 }}>
              <Group gap={6} wrap="nowrap">
                <span style={{ width: 14, height: 3, borderRadius: 2, background: color(i), display: 'inline-block' }} />
                <Text size="xs">{s.name}</Text>
              </Group>
            </UnstyledButton>
          ))}
        </Group>
      )}
      <svg width={w} height={H} style={{ display: 'block', touchAction: 'none', cursor: 'crosshair' }} role="img" aria-label={`${yLabel} × ${xLabel}`}
        onPointerDown={(e) => { const x = localX(e); if (x > PAD.left) { e.currentTarget.setPointerCapture(e.pointerId); setDrag([x, x]) } }}
        onPointerMove={(e) => { const x = localX(e); setHoverX(x >= PAD.left && x <= PAD.left + iw ? x : null); setHoverY(e.clientY - e.currentTarget.getBoundingClientRect().top); if (drag) setDrag([drag[0], x]) }}
        onPointerUp={() => {
          if (drag && Math.abs(drag[1] - drag[0]) > 6) {
            const p = invX(drag[0])
            const q = invX(drag[1])
            const a = Math.min(p, q)
            const b = Math.max(p, q)
            onRange([a, b])
          }
          setDrag(null)
        }}
        onPointerLeave={() => setHoverX(null)}
        onDoubleClick={() => onRange(null)}
      >
        {ticks(y0, y1, logY).map((v) => (
          <g key={`y${v}`}>
            <line className="chart-grid" x1={PAD.left} x2={PAD.left + iw} y1={Y(v)} y2={Y(v)} />
            <text className="chart-tick" x={PAD.left - 6} y={Y(v)} dy="0.32em" textAnchor="end">{fmtNum(v)}</text>
          </g>
        ))}
        {xTicks
          ? xTicks.filter((k) => X(k.x) >= PAD.left - 1 && X(k.x) <= PAD.left + iw + 1).map((k) => (
            <g key={`k${k.x}`}>
              <line className="chart-grid" x1={X(k.x)} x2={X(k.x)} y1={PAD.top} y2={PAD.top + ih} />
              <text className="chart-tick" x={X(k.x)} y={PAD.top + ih + 16} textAnchor="middle" fontWeight={600}>{k.label}</text>
            </g>
          ))
          : ticks(x0, x1, logX).map((v) => (
            <text key={`x${v}`} className="chart-tick" x={X(v)} y={PAD.top + ih + 16} textAnchor="middle">{fmtNum(v)}</text>
          ))}
        <line className="chart-axis" x1={PAD.left} x2={PAD.left + iw} y1={PAD.top + ih} y2={PAD.top + ih} />
        <text className="chart-tick" x={PAD.left + iw / 2} y={H - 6} textAnchor="middle" fontWeight={600}>{xLabel}</text>
        <text className="chart-tick" transform={`translate(14, ${PAD.top + ih / 2}) rotate(-90)`} textAnchor="middle" fontWeight={600}>{yLabel}</text>
        <defs><clipPath id="plot-area"><rect x={PAD.left} y={PAD.top} width={iw} height={ih} /></clipPath></defs>
        <g clipPath="url(#plot-area)">
          {sorted.map((p, i) => p.length > 0 && (dots.includes(i)
            ? <g key={i}>{p.map(([x, y], k) => <circle key={k} cx={X(x)} cy={Y(y)} r={4} fill={color(i)} stroke="var(--chart-surface)" strokeWidth={1.5} />)}</g>
            : <path key={i} d={path(p)} fill="none" stroke={color(i)} strokeWidth={series.length > 1 ? 1.5 : 2} strokeLinejoin="round" strokeDasharray={dashed.includes(i) ? '6 4' : undefined} />))}
          {rules.map((r, i) => (
            <g key={`r${i}`}>
              {r.y !== undefined && <line x1={PAD.left} x2={PAD.left + iw} y1={Y(r.y)} y2={Y(r.y)} stroke="var(--mantine-color-text)" strokeWidth={1} strokeDasharray="5 4" opacity={0.6} />}
              {r.x !== undefined && <line x1={X(r.x)} x2={X(r.x)} y1={PAD.top} y2={PAD.top + ih} stroke="var(--mantine-color-text)" strokeWidth={1} strokeDasharray="5 4" opacity={0.6} />}
              {r.label && <text className="chart-tick" x={r.x !== undefined ? X(r.x) + 4 : PAD.left + iw - 4} y={r.y !== undefined ? Y(r.y) - 4 : PAD.top + 12} textAnchor={r.x !== undefined ? 'start' : 'end'}>{r.label}</text>}
            </g>
          ))}
          {fat.map((g, gi) => (
            <g key={`fat${gi}`} fill={g.color} fillOpacity={0.4}>
              {series.map((s, i) => hidden.includes(i) || !g.w[i] ? null : s.xs.map((x, j) => {
                const y = s.ys[j]
                const w = g.w[i]![j]
                if (x === null || y === null || w === null || w < 0.03 || (range && (x < range[0] || x > range[1]))) return null
                return <circle key={`${i}-${j}`} cx={X(x)} cy={Y(y)} r={0.5 + 4.5 * w} />
              }))}
            </g>
          ))}
          {curve && curve.length > 1 && (
            <path d={curve.filter(([x, y]) => Number.isFinite(y) && (!logY || y > 0) && (!logX || x > 0)).map(([x, y], k) => `${k ? 'L' : 'M'}${X(x).toFixed(1)},${Y(y).toFixed(1)}`).join('')}
              fill="none" stroke="var(--mantine-color-text)" strokeWidth={1.5} strokeDasharray="6 4" />
          )}
          {fit && (() => {
            const n = 60
            const d = Array.from({ length: n + 1 }, (_, k) => fit.xmin + ((fit.xmax - fit.xmin) * k) / n)
              .map((x) => [x, fit.transform ? fit.transform(fit.slope * x + fit.intercept) : fit.slope * x + fit.intercept])
              .filter(([x, y]) => Number.isFinite(y) && (!logY || y > 0) && (!logX || x > 0))
              .map(([x, y], k) => `${k ? 'L' : 'M'}${X(x).toFixed(1)},${Y(y).toFixed(1)}`).join('')
            return <path d={d} fill="none" stroke="var(--mantine-color-text)" strokeWidth={1.5} strokeDasharray="6 4" />
          })()}
        </g>
        {visMarkers.filter((m) => Y(m.y) >= PAD.top - 1 && Y(m.y) <= PAD.top + ih + 1).map((m, i) => (
          <g key={i}>
            <line x1={X(m.x)} x2={X(m.x)} y1={Y(m.y) - 6} y2={Y(m.y) - 18} stroke="var(--mantine-color-text)" strokeWidth={1} />
            <text className="chart-tick" x={Math.min(Math.max(X(m.x), PAD.left + 16), PAD.left + iw - 16)} y={Math.max(Y(m.y) - 21, 10)} textAnchor="middle">{m.label}</text>
          </g>
        ))}
        {drag && <rect x={Math.min(...drag)} y={PAD.top} width={Math.abs(drag[1] - drag[0])} height={ih} fill="var(--mantine-primary-color-filled)" opacity={0.12} />}
        {hoverX !== null && !drag && <line className="chart-crosshair" x1={hoverX} x2={hoverX} y1={PAD.top} y2={PAD.top + ih} />}
        {hoverX !== null && !drag && shown(hoverX).map(([i, n]) => <circle key={i} cx={X(n[0])} cy={Y(n[1])} r={4} fill={color(i)} stroke="var(--chart-surface)" strokeWidth={2} />)}
      </svg>
      {hoverX !== null && !drag && (
        <div className="chart-tooltip" style={{ left: Math.min(hoverX + 12, w - 190), top: 30 }}>
          <div className="chart-tooltip-time">{xLabel}: {fmtNum(invX(hoverX))}</div>
          {shown(hoverX).map(([i, n]) => (
            <div key={i}><span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: 4, background: color(i), marginRight: 6 }} />{series.length > 1 ? `${series[i].name}: ` : ''}<b>{fmtNum(n[1])}</b></div>
          ))}
        </div>
      )}
    </div>
  )
}

/**
 * DOS turned sideways, to sit at the right of a band structure: energy on the vertical axis with the same height,
 * margins and energy window as the band chart, so both read on one energy scale.
 */
export function SideProfile({ series, yDomain, xLabel, colors, rules = [], hidden = [] }: {
  series: Series[] // xs = energies, ys = DOS values
  yDomain: [number, number]
  xLabel: string
  colors?: string[]
  rules?: Rule[]
  hidden?: number[]
}) {
  const { ref, width } = useElementSize()
  const [hoverY, setHoverY] = useState<number | null>(null)
  const color = (i: number) => colors?.[i] ?? SERIES_VARS[i % 8]
  const w = Math.max(width, 120)
  const pad = { left: 6, right: 10 }
  const iw = w - pad.left - pad.right
  const ih = H - PAD.top - PAD.bottom
  const [e0, e1] = yDomain
  const pts = useMemo(() => series.map((s) => {
    const p: [number, number][] = []
    for (let i = 0; i < s.xs.length; i++) {
      const e = s.xs[i]
      const v = s.ys[i]
      if (e !== null && v !== null && Number.isFinite(e) && Number.isFinite(v)) p.push([e, v])
    }
    return p.sort((a, b) => a[0] - b[0])
  }), [series])
  const inWin = pts.map((p, i) => (hidden.includes(i) ? [] : p.filter(([e]) => e >= e0 && e <= e1)))
  const vals = inWin.flat().map(([, v]) => v)
  let v0 = Math.min(0, ...vals)
  let v1 = Math.max(0, ...vals)
  if (v0 === v1) v1 = 1
  const span = v1 - v0
  v0 -= v0 < 0 ? span * 0.04 : 0
  v1 += span * 0.04
  const X = (v: number) => pad.left + ((v - v0) / (v1 - v0)) * iw
  const Y = (e: number) => PAD.top + (1 - (e - e0) / (e1 - e0)) * ih
  const invY = (py: number) => e0 + (1 - (py - PAD.top) / ih) * (e1 - e0)
  const near = (p: [number, number][], e: number) => {
    if (!p.length) return null
    let lo = 0
    let hi = p.length - 1
    while (hi - lo > 1) {
      const m = (lo + hi) >> 1
      if (p[m][0] < e) lo = m
      else hi = m
    }
    return Math.abs(p[lo][0] - e) <= Math.abs(p[hi][0] - e) ? p[lo] : p[hi]
  }
  return (
    <div ref={ref} style={{ position: 'relative' }} className="data-chart">
      <svg width={w} height={H} style={{ display: 'block', cursor: 'crosshair' }} role="img" aria-label={xLabel}
        onPointerMove={(e) => { const y = e.clientY - e.currentTarget.getBoundingClientRect().top; setHoverY(y >= PAD.top && y <= PAD.top + ih ? y : null) }}
        onPointerLeave={() => setHoverY(null)}>
        <defs><clipPath id="side-area"><rect x={pad.left} y={PAD.top} width={iw} height={ih} /></clipPath></defs>
        <rect x={pad.left} y={PAD.top} width={iw} height={ih} fill="none" className="chart-grid" />
        {v0 < 0 && <line className="chart-grid" x1={X(0)} x2={X(0)} y1={PAD.top} y2={PAD.top + ih} />}
        <g clipPath="url(#side-area)">
          {inWin.map((p, i) => p.length > 0 && (
            <path key={i} d={p.map(([e, v], k) => `${k ? 'L' : 'M'}${X(v).toFixed(1)},${Y(e).toFixed(1)}`).join('')} fill="none" stroke={color(i)} strokeWidth={1.5} strokeLinejoin="round" />
          ))}
          {rules.filter((r) => r.y !== undefined).map((r, i) => (
            <line key={i} x1={pad.left} x2={pad.left + iw} y1={Y(r.y!)} y2={Y(r.y!)} stroke="var(--mantine-color-text)" strokeWidth={1} strokeDasharray="5 4" opacity={0.6} />
          ))}
        </g>
        <text className="chart-tick" x={pad.left + iw / 2} y={H - 6} textAnchor="middle" fontWeight={600}>{xLabel}</text>
        {hoverY !== null && <line className="chart-crosshair" x1={pad.left} x2={pad.left + iw} y1={hoverY} y2={hoverY} />}
      </svg>
      {hoverY !== null && (
        <div className="chart-tooltip" style={{ right: 4, top: Math.min(hoverY + 12, H - 120) }}>
          <div className="chart-tooltip-time">E: {fmtNum(invY(hoverY))} eV</div>
          {inWin.map((p, i) => [i, near(p, invY(hoverY))] as const).filter(([, n]) => n).map(([i, n]) => (
            <div key={i}><span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: 4, background: color(i), marginRight: 6 }} />{series[i].name}: <b>{fmtNum(n![1])}</b></div>
          ))}
        </div>
      )}
    </div>
  )
}
