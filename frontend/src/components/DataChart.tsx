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

const H = 380
const PAD = { top: 14, right: 16, bottom: 44, left: 72 }

/**
 * Line chart for measured data: several series, linear/log axes, drag to zoom on x (double-click resets),
 * crosshair with every series' value, optional peak markers and a fitted line.
 */
export default function DataChart({
  series, xLabel, yLabel, logX, logY, markers = [], fit, range, onRange, hidden = [], onToggle,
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
}) {
  const { ref, width } = useElementSize()
  const [drag, setDrag] = useState<[number, number] | null>(null)
  const [hoverX, setHoverX] = useState<number | null>(null)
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
  let y0 = Math.min(...all.map((p) => tx(p[1], logY)))
  let y1 = Math.max(...all.map((p) => tx(p[1], logY)))
  if (x0 === x1) { x0 -= 1; x1 += 1 }
  if (y0 === y1) { y0 -= 1; y1 += 1 }
  const py = (y1 - y0) * 0.06
  y0 -= py
  y1 += py
  const X = (v: number) => PAD.left + ((tx(v, logX) - x0) / (x1 - x0)) * iw
  const Y = (v: number) => PAD.top + (1 - (tx(v, logY) - y0) / (y1 - y0)) * ih
  const invX = (px: number) => {
    const t = x0 + ((px - PAD.left) / iw) * (x1 - x0)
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
    if (p.length <= iw * 2) return p.map(([x, y], i) => `${i ? 'L' : 'M'}${X(x).toFixed(1)},${Y(y).toFixed(1)}`).join('')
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

  return (
    <div ref={ref} style={{ position: 'relative' }} className="data-chart">
      {series.length > 1 && (
        <Group gap="md" mb={6}>
          {series.map((s, i) => (
            <UnstyledButton key={i} onClick={() => onToggle?.(i)} style={{ opacity: hidden.includes(i) ? 0.35 : 1 }}>
              <Group gap={6} wrap="nowrap">
                <span style={{ width: 14, height: 3, borderRadius: 2, background: SERIES_VARS[i % 8], display: 'inline-block' }} />
                <Text size="xs">{s.name}</Text>
              </Group>
            </UnstyledButton>
          ))}
        </Group>
      )}
      <svg width={w} height={H} style={{ display: 'block', touchAction: 'none', cursor: 'crosshair' }} role="img" aria-label={`${yLabel} × ${xLabel}`}
        onPointerDown={(e) => { const x = localX(e); if (x > PAD.left) { e.currentTarget.setPointerCapture(e.pointerId); setDrag([x, x]) } }}
        onPointerMove={(e) => { const x = localX(e); setHoverX(x >= PAD.left && x <= PAD.left + iw ? x : null); if (drag) setDrag([drag[0], x]) }}
        onPointerUp={() => {
          if (drag && Math.abs(drag[1] - drag[0]) > 6) {
            const a = invX(Math.min(drag[0], drag[1]))
            const b = invX(Math.max(drag[0], drag[1]))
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
        {ticks(x0, x1, logX).map((v) => (
          <text key={`x${v}`} className="chart-tick" x={X(v)} y={PAD.top + ih + 16} textAnchor="middle">{fmtNum(v)}</text>
        ))}
        <line className="chart-axis" x1={PAD.left} x2={PAD.left + iw} y1={PAD.top + ih} y2={PAD.top + ih} />
        <text className="chart-tick" x={PAD.left + iw / 2} y={H - 6} textAnchor="middle" fontWeight={600}>{xLabel}</text>
        <text className="chart-tick" transform={`translate(14, ${PAD.top + ih / 2}) rotate(-90)`} textAnchor="middle" fontWeight={600}>{yLabel}</text>
        <defs><clipPath id="plot-area"><rect x={PAD.left} y={PAD.top} width={iw} height={ih} /></clipPath></defs>
        <g clipPath="url(#plot-area)">
          {sorted.map((p, i) => p.length > 0 && <path key={i} d={path(p)} fill="none" stroke={SERIES_VARS[i % 8]} strokeWidth={series.length > 1 ? 1.5 : 2} strokeLinejoin="round" />)}
          {fit && (() => {
            const n = 60
            const d = Array.from({ length: n + 1 }, (_, k) => fit.xmin + ((fit.xmax - fit.xmin) * k) / n)
              .map((x) => [x, fit.transform ? fit.transform(fit.slope * x + fit.intercept) : fit.slope * x + fit.intercept])
              .filter(([x, y]) => Number.isFinite(y) && (!logY || y > 0) && (!logX || x > 0))
              .map(([x, y], k) => `${k ? 'L' : 'M'}${X(x).toFixed(1)},${Y(y).toFixed(1)}`).join('')
            return <path d={d} fill="none" stroke="var(--mantine-color-text)" strokeWidth={1.5} strokeDasharray="6 4" />
          })()}
          {markers.map((m, i) => (
            <g key={i}>
              <line x1={X(m.x)} x2={X(m.x)} y1={Y(m.y) - 6} y2={Y(m.y) - 18} stroke="var(--mantine-color-text)" strokeWidth={1} />
              <text className="chart-tick" x={X(m.x)} y={Y(m.y) - 21} textAnchor="middle">{m.label}</text>
            </g>
          ))}
        </g>
        {drag && <rect x={Math.min(...drag)} y={PAD.top} width={Math.abs(drag[1] - drag[0])} height={ih} fill="var(--mantine-primary-color-filled)" opacity={0.12} />}
        {hoverX !== null && !drag && <line className="chart-crosshair" x1={hoverX} x2={hoverX} y1={PAD.top} y2={PAD.top + ih} />}
        {hoverX !== null && !drag && sorted.map((p, i) => {
          const n = nearest(p, invX(hoverX))
          return n && <circle key={i} cx={X(n[0])} cy={Y(n[1])} r={4} fill={SERIES_VARS[i % 8]} stroke="var(--chart-surface)" strokeWidth={2} />
        })}
      </svg>
      {hoverX !== null && !drag && (
        <div className="chart-tooltip" style={{ left: Math.min(hoverX + 12, w - 190), top: 30 }}>
          <div className="chart-tooltip-time">{xLabel}: {fmtNum(invX(hoverX))}</div>
          {sorted.map((p, i) => {
            const n = nearest(p, invX(hoverX))
            return n && <div key={i}><span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: 4, background: SERIES_VARS[i % 8], marginRight: 6 }} />{series.length > 1 ? `${series[i].name}: ` : ''}<b>{fmtNum(n[1])}</b></div>
          })}
        </div>
      )}
    </div>
  )
}
