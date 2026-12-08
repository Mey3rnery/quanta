import { useEffect, useRef, useState } from 'react'

// 3D views drawn in plain SVG (orthographic projection, drag to rotate, wheel to zoom): no 3D library.

type V3 = number[]
export interface CrystalView { cell: V3[]; atoms: { el: string; xyz: V3 }[]; bonds: [number, number][] }
export interface BzView { vertices: V3[]; faces: number[][]; rec: V3[]; points: Record<string, V3>; path: string[][] }

const COLORS: Record<string, string> = {
  H: '#e8e8e8', C: '#555555', N: '#3050f8', O: '#ff0d0d', F: '#90e050', Na: '#ab5cf2', Mg: '#8aff00', Al: '#bfa6a6',
  Si: '#f0c8a0', P: '#ff8000', S: '#e6c619', Cl: '#1ff01f', K: '#8f40d4', Ca: '#3dff00', Ti: '#bfc2c7', V: '#a6a6ab',
  Cr: '#8a99c7', Mn: '#9c7ac7', Fe: '#e06633', Co: '#f090a0', Ni: '#50d050', Cu: '#c88033', Zn: '#7d80b0', Ga: '#c28f8f',
  Ge: '#668f8f', As: '#bd80e3', Se: '#ffa100', Sr: '#00ff00', Y: '#94ffff', Zr: '#94e0e0', Nb: '#73c2c9', Mo: '#54b5b5',
  Ag: '#c0c0c0', Sn: '#668080', Te: '#d47a00', I: '#940094', Ba: '#00c900', La: '#70d4ff', Bi: '#9e4fb5', Pb: '#575961',
  Au: '#ffd123', Pt: '#d0d0e0', W: '#2194d6', Gd: '#45ffc7', Nd: '#c7ffc7', Ce: '#ffffc7', Eu: '#61ffc7', Er: '#00e675',
}
const color = (el: string) => COLORS[el] ?? '#9aa5b1'

function useRotation() {
  const [rot, setRot] = useState({ yaw: -0.6, pitch: 0.35, zoom: 1 })
  const drag = useRef<{ x: number; y: number } | null>(null)
  const handlers = {
    onPointerDown: (e: React.PointerEvent) => { drag.current = { x: e.clientX, y: e.clientY }; (e.target as Element).setPointerCapture?.(e.pointerId) },
    onPointerMove: (e: React.PointerEvent) => {
      if (!drag.current) return
      const dx = e.clientX - drag.current.x
      const dy = e.clientY - drag.current.y
      drag.current = { x: e.clientX, y: e.clientY }
      setRot((r) => ({ ...r, yaw: r.yaw + dx * 0.01, pitch: Math.max(-1.55, Math.min(1.55, r.pitch + dy * 0.01)) }))
    },
    onPointerUp: () => { drag.current = null },
    onWheel: (e: React.WheelEvent) => setRot((r) => ({ ...r, zoom: Math.max(0.3, Math.min(5, r.zoom * (e.deltaY > 0 ? 0.9 : 1.1))) })),
  }
  return { rot, handlers }
}

/** Projector: centre, rotate (yaw about z, then pitch), scale to the box. Returns [x, y, depth]. */
function projector(points: V3[], rot: { yaw: number; pitch: number; zoom: number }, size: number) {
  const c = [0, 1, 2].map((j) => points.reduce((a, p) => a + p[j], 0) / Math.max(points.length, 1))
  const r = Math.max(...points.map((p) => Math.hypot(p[0] - c[0], p[1] - c[1], p[2] - c[2])), 1e-9)
  const s = (size * 0.42 * rot.zoom) / r
  const [cy, sy, cp, sp] = [Math.cos(rot.yaw), Math.sin(rot.yaw), Math.cos(rot.pitch), Math.sin(rot.pitch)]
  return (p: V3): [number, number, number] => {
    const x = p[0] - c[0], y = p[1] - c[1], z = p[2] - c[2]
    const x1 = cy * x - sy * y, y1 = sy * x + cy * y // about z
    const y2 = cp * y1 - sp * z, z2 = sp * y1 + cp * z // tilt
    return [size / 2 + s * x1, size / 2 - s * z2, s * y2]
  }
}

const SIZE = 360

export function CrystalViewer({ v }: { v: CrystalView }) {
  const { rot, handlers } = useRotation()
  const a = v.cell
  const corners = [0, 1].flatMap((i) => [0, 1].flatMap((j) => [0, 1].map((k) => [0, 1, 2].map((d) => i * a[0][d] + j * a[1][d] + k * a[2][d]))))
  const P = projector(corners, rot, SIZE)
  const edges: [number, number][] = [[0, 1], [0, 2], [0, 4], [1, 3], [1, 5], [2, 3], [2, 6], [3, 7], [4, 5], [4, 6], [5, 7], [6, 7]]
  const pa = v.atoms.map((at) => P(at.xyz))
  const scale = Math.hypot(P([1, 0, 0])[0] - P([0, 0, 0])[0], P([1, 0, 0])[1] - P([0, 0, 0])[1], P([1, 0, 0])[2] - P([0, 0, 0])[2])
  const order = pa.map((_, i) => i).sort((i, j) => pa[i][2] - pa[j][2])
  const els = [...new Set(v.atoms.map((x) => x.el))]
  return (
    <svg viewBox={`0 0 ${SIZE} ${SIZE}`} style={{ width: '100%', maxWidth: SIZE, touchAction: 'none', cursor: 'grab', userSelect: 'none' }} {...handlers}>
      <defs>
        {els.map((el) => (
          <radialGradient key={el} id={`atom-${el}`} cx="35%" cy="35%" r="65%">
            <stop offset="0%" stopColor="#fff" stopOpacity={0.9} /><stop offset="35%" stopColor={color(el)} /><stop offset="100%" stopColor={color(el)} stopOpacity={0.75} />
          </radialGradient>
        ))}
      </defs>
      {edges.map(([i, j]) => { const p = P(corners[i]), q = P(corners[j]); return <line key={`${i}${j}`} x1={p[0]} y1={p[1]} x2={q[0]} y2={q[1]} stroke="var(--chart-axis)" strokeWidth={1} /> })}
      {v.bonds.map(([i, j]) => <line key={`b${i}-${j}`} x1={pa[i][0]} y1={pa[i][1]} x2={pa[j][0]} y2={pa[j][1]} stroke="var(--mantine-color-dimmed)" strokeWidth={3} strokeLinecap="round" />)}
      {order.map((i) => <circle key={i} cx={pa[i][0]} cy={pa[i][1]} r={Math.max(3, 0.45 * scale)} fill={`url(#atom-${v.atoms[i].el})`} stroke="rgba(0,0,0,0.35)" strokeWidth={0.6} />)}
      {[0, 1, 2].map((d) => { const o = P([0, 0, 0]), q = P(a[d]); return <text key={d} x={q[0] + (q[0] - o[0]) * 0.06} y={q[1] + (q[1] - o[1]) * 0.06} fontSize={12} fill="var(--chart-axis)" textAnchor="middle">{'abc'[d]}</text> })}
      <g fontSize={14}>{els.map((el, i) => <g key={el} transform={`translate(${8 + i * 52}, ${SIZE - 10})`}><circle r={6} cx={6} cy={-5} fill={color(el)} /><text x={16} y={0} fill="var(--chart-axis)">{el}</text></g>)}</g>
    </svg>
  )
}

export function BzViewer({ v }: { v: BzView }) {
  const { rot, handlers } = useRotation()
  const P = projector(v.vertices, rot, SIZE)
  const pv = v.vertices.map(P)
  const faces = v.faces.map((f) => ({ f, z: f.reduce((a, i) => a + pv[i][2], 0) / f.length })).sort((a, b) => a.z - b.z)
  const pts = Object.fromEntries(Object.entries(v.points).map(([k, p]) => [k, P(p)]))
  const o = P([0, 0, 0])
  return (
    <svg viewBox={`0 0 ${SIZE} ${SIZE}`} style={{ width: '100%', maxWidth: SIZE, touchAction: 'none', cursor: 'grab', userSelect: 'none' }} {...handlers}>
      {faces.map(({ f }, i) => (
        <polygon key={i} points={f.map((j) => `${pv[j][0]},${pv[j][1]}`).join(' ')} fill="var(--series-1)" fillOpacity={0.07} stroke="var(--chart-axis)" strokeOpacity={0.7} strokeWidth={1} strokeLinejoin="round" />
      ))}
      {v.rec.map((b, d) => { const q = P(b.map((x) => x * 0.5)); return (
        <g key={d}><line x1={o[0]} y1={o[1]} x2={q[0]} y2={q[1]} stroke="var(--mantine-color-dimmed)" strokeDasharray="3 3" /><text x={q[0]} y={q[1] - 4} fontSize={11} fill="var(--mantine-color-dimmed)">b{d + 1}</text></g>
      ) })}
      {v.path.map((seg, si) => (
        <polyline key={si} points={seg.filter((l) => pts[l]).map((l) => `${pts[l][0]},${pts[l][1]}`).join(' ')} fill="none" stroke="var(--series-2)" strokeWidth={2.5} strokeLinejoin="round" />
      ))}
      {Object.entries(pts).map(([k, p]) => (
        <g key={k}><circle cx={p[0]} cy={p[1]} r={3.5} fill="var(--series-2)" /><text x={p[0] + 6} y={p[1] - 6} fontSize={13} fontWeight={600} fill="var(--mantine-color-text)">{k}</text></g>
      ))}
    </svg>
  )
}

// ---------------------------------------------------------------- Fermi surface (canvas: thousands of triangles)

export interface FermiData { level: number; bz: { vertices: V3[]; faces: number[][]; points: Record<string, V3> }; surfaces: Record<string, V3[][]> }
export const FERMI_COLORS = ['#3b82f6', '#f97316', '#10b981', '#a855f7', '#ef4444', '#eab308']

export function FermiViewer({ data, shown, size = 520 }: { data: FermiData; shown: string[]; size?: number }) {
  const { rot, handlers } = useRotation()
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const cv = ref.current
    if (!cv) return
    const dpr = window.devicePixelRatio || 1
    cv.width = size * dpr
    cv.height = size * dpr
    const g = cv.getContext('2d')!
    g.setTransform(dpr, 0, 0, dpr, 0, 0)
    g.clearRect(0, 0, size, size)
    const P = projector(data.bz.vertices, rot, size)
    const css = getComputedStyle(cv)
    const axis = css.getPropertyValue('--chart-axis').trim() || '#888'
    const text = css.getPropertyValue('--mantine-color-text').trim() || '#222'
    const pv = data.bz.vertices.map(P)
    const edges = (f: number[]) => { g.beginPath(); f.forEach((j, n) => (n ? g.lineTo(pv[j][0], pv[j][1]) : g.moveTo(pv[j][0], pv[j][1]))); g.closePath() }
    // back faces of the zone first, faint
    g.strokeStyle = axis
    g.globalAlpha = 0.25
    data.bz.faces.forEach((f) => { edges(f); g.stroke() })
    const tris: { p: [number, number, number][]; z: number; c: string }[] = []
    Object.keys(data.surfaces).forEach((b, bi) => {
      if (!shown.includes(b)) return
      const c = FERMI_COLORS[bi % FERMI_COLORS.length]
      for (const t of data.surfaces[b]) {
        const p = t.map(P)
        tris.push({ p, z: (p[0][2] + p[1][2] + p[2][2]) / 3, c })
      }
    })
    tris.sort((a, b) => a.z - b.z)
    g.globalAlpha = 1
    for (const { p, c } of tris) {
      const u = [p[1][0] - p[0][0], p[1][1] - p[0][1], p[1][2] - p[0][2]]
      const v = [p[2][0] - p[0][0], p[2][1] - p[0][1], p[2][2] - p[0][2]]
      const n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
      const len = Math.hypot(n[0], n[1], n[2]) || 1
      // light from the viewer: brightness from how much the triangle faces the screen
      const light = 0.35 + 0.65 * Math.abs(n[2]) / len
      g.fillStyle = shade(c, light)
      g.beginPath(); g.moveTo(p[0][0], p[0][1]); g.lineTo(p[1][0], p[1][1]); g.lineTo(p[2][0], p[2][1]); g.closePath()
      g.fill()
      g.strokeStyle = g.fillStyle
      g.lineWidth = 0.6
      g.stroke()
    }
    g.lineWidth = 1
    g.strokeStyle = axis
    g.globalAlpha = 0.8
    data.bz.faces.forEach((f) => { edges(f); g.stroke() })
    g.globalAlpha = 1
    g.font = '600 13px sans-serif'
    g.fillStyle = text
    for (const [k, p] of Object.entries(data.bz.points)) {
      const q = P(p)
      g.beginPath(); g.arc(q[0], q[1], 2.5, 0, 2 * Math.PI); g.fill()
      g.fillText(k, q[0] + 5, q[1] - 5)
    }
  }, [data, shown, rot, size])
  return <canvas ref={ref} style={{ width: '100%', maxWidth: size, aspectRatio: '1', touchAction: 'none', cursor: 'grab' }} {...handlers} />
}

function shade(hex: string, f: number) {
  const n = parseInt(hex.slice(1), 16)
  const ch = (s: number) => Math.round(((n >> s) & 255) * f)
  return `rgb(${ch(16)}, ${ch(8)}, ${ch(0)})`
}
