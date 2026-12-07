import { Anchor, Table, Text } from '@mantine/core'
import { useElementSize } from '@mantine/hooks'
import dayjs from 'dayjs'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Sensor } from '../api'

export interface Reading {
  id?: number
  at: string
  value: number
  source?: 'auto' | 'manual'
  user?: string | null
  note?: string
}

/** 1.234, 0.0123, 1.2e-6, 4.5e+5 — readable for any physical quantity */
export function fmtNum(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '–'
  const a = Math.abs(v)
  if (a !== 0 && (a < 1e-3 || a >= 1e5)) {
    // 1.00e-5 → 1e-5, 2.50e-6 → 2.5e-6
    const [m, e] = v.toExponential(2).split('e')
    return `${String(Number(m))}e${Number(e)}`
  }
  return String(Number(v.toPrecision(4)))
}

function niceStep(span: number, count: number) {
  const raw = span / Math.max(count, 1)
  const mag = 10 ** Math.floor(Math.log10(raw))
  const f = raw / mag
  return (f >= 5 ? 10 : f >= 2 ? 5 : f >= 1 ? 2 : 1) * mag
}

const H = 220
const PAD = { top: 12, right: 116, bottom: 26, left: 70 }

/**
 * Single-series time chart for a sensor: 2px line, hairline grid, warning/alarm limits as
 * labelled reference lines (status color + text, never color alone), crosshair tooltip,
 * and a table view as the accessible alternative.
 */
export default function SensorChart({ sensor, readings, showTable, onDelete }: { sensor: Sensor; readings: Reading[]; showTable: boolean; onDelete?: (r: Reading) => void }) {
  const { t } = useTranslation()
  const { ref, width } = useElementSize()
  const [hover, setHover] = useState<number | null>(null)
  const log = sensor.log_scale

  const pts = useMemo(
    () =>
      readings
        .filter((r) => !log || r.value > 0)
        .map((r) => ({ t: dayjs(r.at).valueOf(), v: r.value, manual: r.source === 'manual', r })),
    [readings, log],
  )

  const limits = [
    { v: sensor.alarm_high, kind: 'alarm' as const },
    { v: sensor.warn_high, kind: 'warn' as const },
    { v: sensor.warn_low, kind: 'warn' as const },
    { v: sensor.alarm_low, kind: 'alarm' as const },
  ].filter((l): l is { v: number; kind: 'alarm' | 'warn' } => l.v !== null && (!log || l.v > 0))

  if (showTable) {
    return (
      <Table.ScrollContainer minWidth={260} mah={260}>
        <Table striped fz="sm" verticalSpacing={2}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('maintenance.time')}</Table.Th>
              <Table.Th ta="right">
                {t('maintenance.value')} {sensor.unit && `(${sensor.unit})`}
              </Table.Th>
              <Table.Th>{t('maintenance.source')}</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {[...readings].reverse().slice(0, 500).map((r) => (
              <Table.Tr key={r.id ?? r.at}>
                <Table.Td>{dayjs(r.at).format('DD/MM HH:mm:ss')}</Table.Td>
                <Table.Td ta="right" ff="monospace">
                  {fmtNum(r.value)}
                </Table.Td>
                <Table.Td>
                  <Text size="xs" c="dimmed">
                    {r.source === 'manual' ? `${t('maintenance.manual')} · ${r.user ?? ''}` : t('maintenance.automatic')}
                    {r.note && ` · ${r.note}`}
                  </Text>
                </Table.Td>
                <Table.Td>
                  {onDelete && r.source === 'manual' && (
                    <Anchor size="xs" c="red" onClick={() => onDelete(r)}>
                      {t('labs.remove')}
                    </Anchor>
                  )}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    )
  }

  if (pts.length === 0) {
    return (
      <Text c="dimmed" size="sm" py="lg" ta="center">
        {t('maintenance.noReadings')}
      </Text>
    )
  }

  // ----- scales
  const tx = (v: number) => (log ? Math.log10(v) : v)
  const ys = [...pts.map((p) => tx(p.v)), ...limits.map((l) => tx(l.v))]
  let y0 = Math.min(...ys)
  let y1 = Math.max(...ys)
  if (y0 === y1) {
    y0 -= log ? 0.5 : Math.abs(y0) * 0.1 || 1
    y1 += log ? 0.5 : Math.abs(y1) * 0.1 || 1
  }
  const padY = (y1 - y0) * 0.08
  y0 -= padY
  y1 += padY
  // axis range fixed by the technician (e.g. 0–100 %), when given
  if (sensor.y_min !== null && (!log || sensor.y_min > 0)) y0 = tx(sensor.y_min)
  if (sensor.y_max !== null && (!log || sensor.y_max > 0)) y1 = tx(sensor.y_max)
  if (y1 <= y0) y1 = y0 + 1
  const t0 = pts[0].t
  const t1 = pts.length > 1 ? pts[pts.length - 1].t : t0 + 60_000
  const w = Math.max(width, 280)
  const iw = w - PAD.left - PAD.right
  const ih = H - PAD.top - PAD.bottom
  const X = (tt: number) => PAD.left + ((tt - t0) / (t1 - t0 || 1)) * iw
  const Y = (v: number) => PAD.top + (1 - (tx(v) - y0) / (y1 - y0)) * ih

  // ----- ticks
  let yTicks: number[]
  if (log) {
    yTicks = []
    for (let d = Math.ceil(y0); d <= Math.floor(y1); d++) yTicks.push(10 ** d)
  } else {
    const step = niceStep(y1 - y0, 4)
    yTicks = []
    for (let v = Math.ceil(y0 / step) * step; v <= y1 + 1e-12; v += step) yTicks.push(Number(v.toPrecision(12)))
  }
  const spanDays = (t1 - t0) / 86_400_000
  const xFmt = spanDays > 2 ? 'DD/MM' : 'HH:mm'
  const xTicks = Array.from({ length: 5 }, (_, i) => t0 + ((t1 - t0) * i) / 4)

  const path = pts.map((p, i) => `${i ? 'L' : 'M'}${X(p.t).toFixed(1)},${Y(p.v).toFixed(1)}`).join('')
  const last = pts[pts.length - 1]

  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect()
    const tt = t0 + ((e.clientX - box.left - PAD.left) / iw) * (t1 - t0)
    // nearest reading in time (binary search; points are sorted)
    let lo = 0
    let hi = pts.length - 1
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1
      if (pts[mid].t < tt) lo = mid
      else hi = mid
    }
    setHover(Math.abs(pts[lo].t - tt) <= Math.abs(pts[hi].t - tt) ? lo : hi)
  }
  const hp = hover !== null ? pts[hover] : null

  return (
    <div ref={ref} className="sensor-chart" style={{ position: 'relative' }}>
      <svg
        width={w}
        height={H}
        role="img"
        aria-label={`${sensor.name}: ${pts.length} leituras, última ${fmtNum(last.v)} ${sensor.unit}`}
        onPointerMove={onMove}
        onPointerLeave={() => setHover(null)}
        style={{ display: 'block', touchAction: 'none' }}
      >
        {yTicks.map((v) => (
          <g key={v}>
            <line className="chart-grid" x1={PAD.left} x2={PAD.left + iw} y1={Y(v)} y2={Y(v)} />
            <text className="chart-tick" x={PAD.left - 6} y={Y(v)} dy="0.32em" textAnchor="end">
              {fmtNum(v)}
            </text>
          </g>
        ))}
        <line className="chart-axis" x1={PAD.left} x2={PAD.left + iw} y1={PAD.top + ih} y2={PAD.top + ih} />
        {xTicks.map((tt, i) => (
          <text key={i} className="chart-tick" x={X(tt)} y={H - 6} textAnchor={i === 0 ? 'start' : i === 4 ? 'end' : 'middle'}>
            {dayjs(tt).format(xFmt)}
          </text>
        ))}

        {limits.map((l) => (
          <g key={`${l.kind}-${l.v}`}>
            <line className={`chart-limit ${l.kind}`} x1={PAD.left} x2={PAD.left + iw} y1={Y(l.v)} y2={Y(l.v)} />
            <rect className={`chart-limit-key ${l.kind}`} x={PAD.left + iw + 6} y={Y(l.v) - 1.5} width={10} height={3} rx={1.5} />
            <text className="chart-tick" x={PAD.left + iw + 20} y={Y(l.v)} dy="0.32em">
              {l.kind === 'alarm' ? t('maintenance.sensorStates.alarm') : t('maintenance.sensorStates.warn')} {fmtNum(l.v)}
            </text>
          </g>
        ))}

        {(sensor.axis_label || sensor.unit) && (
          <text className="chart-tick" transform={`translate(12, ${PAD.top + ih / 2}) rotate(-90)`} textAnchor="middle">
            {sensor.axis_label || sensor.name}{sensor.unit && ` (${sensor.unit})`}
          </text>
        )}
        <path d={path} className="chart-line" />
        {/* hand-typed readings get a visible marker (they are sparse) */}
        {pts.map((p, i) => p.manual && <circle key={i} className="chart-dot manual" cx={X(p.t)} cy={Y(p.v)} r={4} />)}
        <circle className="chart-dot" cx={X(last.t)} cy={Y(last.v)} r={4} />

        {hp && (
          <g pointerEvents="none">
            <line className="chart-crosshair" x1={X(hp.t)} x2={X(hp.t)} y1={PAD.top} y2={PAD.top + ih} />
            <circle className="chart-dot" cx={X(hp.t)} cy={Y(hp.v)} r={4} />
          </g>
        )}
      </svg>
      {hp && (
        <div
          className="chart-tooltip"
          style={{ left: Math.min(X(hp.t) + 10, w - 170), top: Math.max(Y(hp.v) - 46, 0) }}
        >
          <div className="chart-tooltip-time">{dayjs(hp.t).format('DD/MM/YYYY HH:mm:ss')}</div>
          <div>
            <b>{fmtNum(hp.v)}</b> {sensor.unit}
          </div>
          {hp.manual && (
            <div className="chart-tooltip-time">
              {t('maintenance.manual')} · {hp.r.user}
              {hp.r.note && ` · ${hp.r.note}`}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
