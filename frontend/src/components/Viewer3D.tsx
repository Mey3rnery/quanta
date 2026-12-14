import { useEffect, useRef, useState } from 'react'
import { ActionIcon, Group, Slider, Stack, Switch, Text, Tooltip, useComputedColorScheme } from '@mantine/core'
import { IconMaximize, IconMinimize } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'

// 3D views with libraries, loaded only when a view is opened:
// - 3Dmol.js (BSD-3) for crystals and isosurfaces of charge densities;
// - Three.js (MIT) for the Brillouin zone and the Fermi surface (our own geometry, drawn by WebGL).
// Drag to rotate, wheel to zoom, right button (or two fingers) to pan.

type V3 = number[]
export interface CrystalView { cell: V3[]; atoms: { el: string; xyz: V3 }[]; bonds: [number, number][] }
export interface BzView { vertices: V3[]; faces: number[][]; rec: V3[]; points: Record<string, V3>; path: string[][] }
export interface FermiData { level: number; bz: { vertices: V3[]; faces: number[][]; points: Record<string, V3> }; surfaces: Record<string, V3[][]> }
export const FERMI_COLORS = ['#3b82f6', '#f97316', '#10b981', '#a855f7', '#ef4444', '#eab308']

const COLORS: Record<string, string> = {
  H: '#e8e8e8', C: '#555555', N: '#3050f8', O: '#ff0d0d', F: '#90e050', Na: '#ab5cf2', Mg: '#8aff00', Al: '#bfa6a6',
  Si: '#f0c8a0', P: '#ff8000', S: '#e6c619', Cl: '#1ff01f', K: '#8f40d4', Ca: '#3dff00', Ti: '#bfc2c7', V: '#a6a6ab',
  Cr: '#8a99c7', Mn: '#9c7ac7', Fe: '#e06633', Co: '#f090a0', Ni: '#50d050', Cu: '#c88033', Zn: '#7d80b0', Ga: '#c28f8f',
  Ge: '#668f8f', As: '#bd80e3', Se: '#ffa100', Sr: '#00ff00', Y: '#94ffff', Zr: '#94e0e0', Nb: '#73c2c9', Mo: '#54b5b5',
  Ag: '#c0c0c0', Sn: '#668080', Te: '#d47a00', I: '#940094', Ba: '#00c900', La: '#70d4ff', Bi: '#9e4fb5', Pb: '#575961',
  Au: '#ffd123', Pt: '#d0d0e0', W: '#2194d6', Gd: '#45ffc7', Nd: '#c7ffc7', Ce: '#ffffc7', Eu: '#61ffc7', Er: '#00e675',
}
const color = (el: string) => COLORS[el] ?? '#9aa5b1'

/** A theme colour (CSS variable, possibly light-dark()) resolved to rgb(), which WebGL libraries understand. */
function cssColor(el: Element, name: string, fallback: string) {
  const s = document.createElement('span')
  s.style.color = `var(${name}, ${fallback})`
  el.appendChild(s)
  const c = getComputedStyle(s).color
  s.remove()
  return c || fallback
}

/** The background actually painted behind el (first ancestor with an opaque one), so the canvas can match it. */
function backdrop(el: Element) {
  for (let e: Element | null = el; e; e = e.parentElement) {
    const c = getComputedStyle(e).backgroundColor
    if (c && c !== 'transparent' && !/rgba\(.*,\s*0\)$/.test(c)) return c
  }
  return cssColor(el, '--mantine-color-body', '#ffffff')
}

// the box is square in the page and fills the screen in full-screen mode (styles.css: .v3d-frame)
const box = (size: number) => ({ className: 'v3d-box', style: { '--v3d-max': `${size}px` } as React.CSSProperties })

/** Wraps a view (and its controls) with a button that puts it in full screen. */
function Frame({ children, size }: { children: React.ReactNode; size: number }) {
  const { t } = useTranslation()
  const ref = useRef<HTMLDivElement>(null)
  const [full, setFull] = useState(false)
  useEffect(() => {
    const on = () => setFull(document.fullscreenElement === ref.current)
    document.addEventListener('fullscreenchange', on)
    return () => document.removeEventListener('fullscreenchange', on)
  }, [])
  const toggle = () => (full ? document.exitFullscreen() : ref.current?.requestFullscreen())?.catch(() => {})
  return (
    <div ref={ref} className="v3d-frame" style={{ maxWidth: full ? undefined : size }}>
      {children}
      <Tooltip label={t(full ? 'data.exitFullscreen' : 'data.fullscreen')}>
        <ActionIcon className="v3d-full" variant="default" size="md" onClick={toggle} aria-label={t(full ? 'data.exitFullscreen' : 'data.fullscreen')}>
          {full ? <IconMinimize size={16} /> : <IconMaximize size={16} />}
        </ActionIcon>
      </Tooltip>
    </div>
  )
}

function Legend({ els }: { els: string[] }) {
  return (
    <Group gap="sm" justify="center">
      {els.map((el) => <Group key={el} gap={4}><span style={{ width: 11, height: 11, borderRadius: 6, background: color(el), display: 'inline-block' }} /><Text size="sm">{el}</Text></Group>)}
    </Group>
  )
}

// ---------------------------------------------------------------- 3Dmol.js

type Mol = typeof import('3dmol')
type MolViewer = ReturnType<Mol['createViewer']>
type Pt = { x: number; y: number; z: number }
const pt = (p: V3): Pt => ({ x: p[0], y: p[1], z: p[2] })

function useMol(ref: React.RefObject<HTMLDivElement | null>, draw: (m: Mol, v: MolViewer, axis: string, text: string) => void | Promise<void>, deps: unknown[]) {
  const scheme = useComputedColorScheme('light')
  useEffect(() => {
    let v: MolViewer | null = null
    let ro: ResizeObserver | null = null
    let live = true
    import('3dmol').then(async (m) => {
      const el = ref.current
      if (!live || !el) return
      // opaque background in the page's own colour (a transparent canvas shows white on some GPUs)
      v = m.createViewer(el, { backgroundColor: backdrop(el), backgroundAlpha: 1 } as never)
      await draw(m, v, cssColor(el, '--chart-axis', '#888888'), cssColor(el, '--mantine-color-text', '#222222'))
      if (!live) return
      v.zoomTo()
      v.render()
      ro = new ResizeObserver(() => { v?.resize(); v?.render() })
      ro.observe(el)
    })
    return () => { live = false; ro?.disconnect(); v?.clear(); if (ref.current) ref.current.innerHTML = '' }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, scheme])
}

function cellEdges(v: MolViewer, a: V3[], o: V3, c: string, text: string) {
  const corner = (i: number, j: number, k: number) => [0, 1, 2].map((d) => o[d] + i * a[0][d] + j * a[1][d] + k * a[2][d])
  const pairs: [number[], number[]][] = [
    [[0, 0, 0], [1, 0, 0]], [[0, 0, 0], [0, 1, 0]], [[0, 0, 0], [0, 0, 1]], [[1, 0, 0], [1, 1, 0]], [[1, 0, 0], [1, 0, 1]],
    [[0, 1, 0], [1, 1, 0]], [[0, 1, 0], [0, 1, 1]], [[0, 0, 1], [1, 0, 1]], [[0, 0, 1], [0, 1, 1]], [[1, 1, 0], [1, 1, 1]],
    [[1, 0, 1], [1, 1, 1]], [[0, 1, 1], [1, 1, 1]],
  ]
  for (const [p, q] of pairs) v.addLine({ start: pt(corner(p[0], p[1], p[2])), end: pt(corner(q[0], q[1], q[2])), color: c } as never)
  ;['a', 'b', 'c'].forEach((n, d) => {
    const e = [0, 1, 2].map((i) => (i === d ? 1.06 : 0))
    v.addLabel(n, { position: pt(corner(e[0], e[1], e[2])), fontColor: text, backgroundOpacity: 0, fontSize: 13, inFront: true } as never)
  })
}

export function CrystalViewer({ v, size = 360 }: { v: CrystalView; size?: number }) {
  const ref = useRef<HTMLDivElement>(null)
  useMol(ref, (_m, w, axis, text) => {
    cellEdges(w, v.cell, [0, 0, 0], axis, text)
    for (const [i, j] of v.bonds) w.addCylinder({ start: pt(v.atoms[i].xyz), end: pt(v.atoms[j].xyz), radius: 0.12, color: '#9aa0a6', fromCap: 1, toCap: 1 } as never)
    for (const a of v.atoms) w.addSphere({ center: pt(a.xyz), radius: 0.45, color: color(a.el) } as never)
  }, [v])
  return (
    <Frame size={size}>
      <div ref={ref} {...box(size)} />
      <Legend els={[...new Set(v.atoms.map((a) => a.el))]} />
    </Frame>
  )
}

const ELEMENTS = 'X H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr'.split(' ')

export interface DensityMeta { min: number; max: number; unit_rho?: string; potential?: boolean; cell?: V3[]; origin?: V3 }

/** Isosurface of a charge density (or potential) with the atoms; level picked on a log slider. */
export function DensityViewer({ id, meta, size = 520 }: { id: number; meta: DensityMeta; size?: number }) {
  const { t } = useTranslation()
  const ref = useRef<HTMLDivElement>(null)
  const [cube, setCube] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const top = Math.max(Math.abs(meta.max), Math.abs(meta.min)) || 1
  const signed = meta.min < 0 && meta.max > 0 && !meta.potential
  // slider 0..100 → 0.1 %…100 % of the largest value
  const [pos, setPos] = useState(80) // ≈ 25 % of the maximum
  const [atoms, setAtoms] = useState(true)
  const iso = top * 10 ** (-3 + (3 * pos) / 100)
  useEffect(() => {
    let live = true
    fetch(`/api/data/${id}/volume`, { credentials: 'same-origin' })
      .then(async (r) => { if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText); return r.text() })
      .then((s) => live && setCube(s))
      .catch((e) => live && setErr(String(e.message ?? e)))
    return () => { live = false }
  }, [id])
  const els = cube ? [...new Set(cube.split('\n').slice(6, 6 + Math.abs(parseInt(cube.split('\n')[2]))).map((l) => ELEMENTS[parseInt(l)] ?? 'X'))] : []
  useMol(ref, (m, w, axis, text) => {
    if (!cube) return
    const vol = new m.VolumeData(cube, 'cube')
    if (atoms) {
      const mol = w.addModel(cube, 'cube')
      const colorfunc = (a: { elem: string }) => color(a.elem)
      mol.setStyle({}, { sphere: { scale: 0.22, colorfunc }, stick: { radius: 0.1, colorfunc } } as never)
    }
    w.addIsosurface(vol, { isoval: iso, color: '#3b82f6', opacity: 0.8, smoothness: 2 } as never)
    if (signed) w.addIsosurface(vol, { isoval: -iso, color: '#ef4444', opacity: 0.8, smoothness: 2 } as never)
    if (meta.cell) cellEdges(w, meta.cell, meta.origin ?? [0, 0, 0], axis, text)
  }, [cube, iso, atoms])
  if (err) return <Text c="orange" size="sm">{err}</Text>
  return (
    <Frame size={size}>
      <Group gap="lg" w="100%" align="flex-end" pr={40}>
        <Stack gap={2} style={{ flex: 1 }}>
          <Text size="sm">{t('data.isoLevel')}: <b>{iso.toPrecision(3)}</b> {meta.unit_rho ?? ''}{signed ? ` (± — ${t('data.isoSigned')})` : ''}</Text>
          <Slider value={pos} onChange={setPos} min={0} max={100} label={null} />
        </Stack>
        <Switch label={t('data.showAtoms')} checked={atoms} onChange={(e) => setAtoms(e.currentTarget.checked)} />
      </Group>
      <div ref={ref} {...box(size)} />
      {atoms && <Legend els={els} />}
    </Frame>
  )
}

// ---------------------------------------------------------------- Three.js

type Three = typeof import('three')
type Ctx = { T: Three; scene: import('three').Scene; label: (s: string, p: V3, bold?: boolean) => void; axis: string; text: string; accent: string; path: string }

function useThree(ref: React.RefObject<HTMLDivElement | null>, build: (c: Ctx) => V3[], deps: unknown[]) {
  const scheme = useComputedColorScheme('light')
  useEffect(() => {
    let live = true
    let cleanup = () => {}
    ;(async () => {
      const T = await import('three')
      const { OrbitControls } = await import('three/examples/jsm/controls/OrbitControls.js')
      const { CSS2DRenderer, CSS2DObject } = await import('three/examples/jsm/renderers/CSS2DRenderer.js')
      const el = ref.current
      if (!live || !el) return
      const w = el.clientWidth || 360, h = el.clientHeight || w
      const renderer = new T.WebGLRenderer({ antialias: true })
      renderer.setPixelRatio(window.devicePixelRatio || 1)
      renderer.setClearColor(new T.Color(backdrop(el)), 1)
      renderer.setSize(w, h)
      el.appendChild(renderer.domElement)
      const labels = new CSS2DRenderer()
      labels.setSize(w, h)
      Object.assign(labels.domElement.style, { position: 'absolute', top: '0', left: '0', pointerEvents: 'none' })
      el.appendChild(labels.domElement)
      const scene = new T.Scene()
      const text = cssColor(el, '--mantine-color-text', '#222222')
      const ctx: Ctx = {
        T, scene, text,
        axis: cssColor(el, '--chart-axis', '#888888'),
        accent: cssColor(el, '--series-1', '#3b82f6'),
        path: cssColor(el, '--series-2', '#f97316'),
        label: (s, p, bold) => {
          // CSS2DRenderer owns the outer element's transform: the offset goes on an inner one
          const d = document.createElement('div')
          const inner = document.createElement('div')
          inner.textContent = s
          Object.assign(inner.style, { color: text, fontSize: '13px', fontWeight: bold ? '600' : '400', transform: 'translate(10px, -10px)', fontFamily: 'sans-serif' })
          d.appendChild(inner)
          const o = new CSS2DObject(d)
          o.position.set(p[0], p[1], p[2])
          scene.add(o)
        },
      }
      const pts = build(ctx)
      const r = Math.max(...pts.map((p) => Math.hypot(p[0], p[1], p[2])), 1e-6) * 1.15
      const cam = new T.OrthographicCamera(-r * w / h, r * w / h, r, -r, -100 * r, 100 * r)
      cam.up.set(0, 0, 1)
      cam.position.set(Math.cos(-0.6) * 3 * r, Math.sin(-0.6) * 3 * r, 1.2 * r)
      cam.lookAt(0, 0, 0)
      scene.add(cam)
      scene.add(new T.AmbientLight(0xffffff, 0.55))
      const sun = new T.DirectionalLight(0xffffff, 1.6)
      sun.position.set(1, 1, 3)
      cam.add(sun)
      const controls = new OrbitControls(cam, renderer.domElement)
      const draw = () => { renderer.render(scene, cam); labels.render(scene, cam) }
      controls.addEventListener('change', draw)
      const ro = new ResizeObserver(() => {
        const sw = el.clientWidth, sh = el.clientHeight
        if (!sw || !sh) return
        renderer.setSize(sw, sh)
        labels.setSize(sw, sh)
        cam.left = -r * sw / sh
        cam.right = r * sw / sh
        cam.updateProjectionMatrix()
        draw()
      })
      ro.observe(el)
      draw()
      cleanup = () => {
        ro.disconnect()
        controls.dispose()
        scene.traverse((o) => {
          const m = o as import('three').Mesh
          m.geometry?.dispose()
          ;(Array.isArray(m.material) ? m.material : m.material ? [m.material] : []).forEach((x) => x.dispose())
        })
        renderer.dispose()
        el.innerHTML = ''
      }
    })()
    return () => { live = false; cleanup() }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, scheme])
}

function zone(c: Ctx, vertices: V3[], faces: number[][], fill: boolean) {
  const { T, scene } = c
  const seen = new Set<string>()
  const seg: number[] = []
  for (const f of faces) f.forEach((i, n) => {
    const j = f[(n + 1) % f.length]
    const k = i < j ? `${i}-${j}` : `${j}-${i}`
    if (!seen.has(k)) { seen.add(k); seg.push(...vertices[i], ...vertices[j]) }
  })
  const g = new T.BufferGeometry()
  g.setAttribute('position', new T.Float32BufferAttribute(seg, 3))
  scene.add(new T.LineSegments(g, new T.LineBasicMaterial({ color: c.axis })))
  if (fill) {
    const tri: number[] = []
    for (const f of faces) for (let n = 1; n + 1 < f.length; n++) tri.push(...vertices[f[0]], ...vertices[f[n]], ...vertices[f[n + 1]])
    const fg = new T.BufferGeometry()
    fg.setAttribute('position', new T.Float32BufferAttribute(tri, 3))
    scene.add(new T.Mesh(fg, new T.MeshBasicMaterial({ color: c.accent, transparent: true, opacity: 0.08, side: T.DoubleSide, depthWrite: false })))
  }
}

function dot(c: Ctx, p: V3, r: number, col: string) {
  const m = new c.T.Mesh(new c.T.SphereGeometry(r, 16, 12), new c.T.MeshBasicMaterial({ color: col }))
  m.position.set(p[0], p[1], p[2])
  c.scene.add(m)
}

function tube(c: Ctx, a: V3, b: V3, r: number, col: string) {
  const { T } = c
  const A = new T.Vector3(...a), B = new T.Vector3(...b)
  const len = A.distanceTo(B)
  if (len < 1e-9) return
  const m = new T.Mesh(new T.CylinderGeometry(r, r, len, 10), new T.MeshBasicMaterial({ color: col }))
  m.position.copy(A).add(B).multiplyScalar(0.5)
  m.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), B.clone().sub(A).normalize())
  c.scene.add(m)
}

export function BzViewer({ v, size = 360 }: { v: BzView; size?: number }) {
  const ref = useRef<HTMLDivElement>(null)
  useThree(ref, (c) => {
    zone(c, v.vertices, v.faces, true)
    const r = Math.max(...v.vertices.map((p) => Math.hypot(p[0], p[1], p[2])))
    v.rec.forEach((b, d) => {
      const e = b.map((x) => x * 0.5)
      const g = new c.T.BufferGeometry().setFromPoints([new c.T.Vector3(0, 0, 0), new c.T.Vector3(e[0], e[1], e[2])])
      const line = new c.T.Line(g, new c.T.LineDashedMaterial({ color: c.axis, dashSize: r * 0.04, gapSize: r * 0.03 }))
      line.computeLineDistances()
      c.scene.add(line)
      c.label(`b${d + 1}`, e)
    })
    for (const seg of v.path) for (let i = 0; i + 1 < seg.length; i++) {
      const a = v.points[seg[i]], b = v.points[seg[i + 1]]
      if (a && b) tube(c, a, b, r * 0.012, c.path)
    }
    for (const [k, p] of Object.entries(v.points)) { dot(c, p, r * 0.025, c.path); c.label(k, p, true) }
    return v.vertices
  }, [v])
  return <Frame size={size}><div ref={ref} {...box(size)} /></Frame>
}

export function FermiViewer({ data, shown, size = 520 }: { data: FermiData; shown: string[]; size?: number }) {
  const ref = useRef<HTMLDivElement>(null)
  useThree(ref, (c) => {
    zone(c, data.bz.vertices, data.bz.faces, false)
    const r = Math.max(...data.bz.vertices.map((p) => Math.hypot(p[0], p[1], p[2])))
    Object.keys(data.surfaces).forEach((b, bi) => {
      if (!shown.includes(b)) return
      const pos = new Float32Array(data.surfaces[b].length * 9)
      data.surfaces[b].forEach((t, i) => t.forEach((p, j) => pos.set(p, i * 9 + j * 3)))
      const g = new c.T.BufferGeometry()
      g.setAttribute('position', new c.T.BufferAttribute(pos, 3))
      g.computeVertexNormals()
      c.scene.add(new c.T.Mesh(g, new c.T.MeshPhongMaterial({ color: FERMI_COLORS[bi % FERMI_COLORS.length], side: c.T.DoubleSide, shininess: 40 })))
    })
    for (const [k, p] of Object.entries(data.bz.points)) { dot(c, p, r * 0.015, c.text); c.label(k, p, true) }
    return data.bz.vertices
  }, [data, shown.join(',')])
  return <Frame size={size}><div ref={ref} {...box(size)} /></Frame>
}
