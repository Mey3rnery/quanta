import { Button, Group, Paper, RangeSlider, SegmentedControl, Slider, Stack, Text } from '@mantine/core'
import { IconWand } from '@tabler/icons-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import DataChart from './DataChart'

// Image viewer: pixels come from /api/data/{id}/image as float32; colour map, contrast, scale bar, line profile.

const MAPS: Record<string, [number, number, number][]> = {
  gray: [[0, 0, 0], [255, 255, 255]],
  viridis: [[68, 1, 84], [59, 82, 139], [33, 145, 140], [94, 201, 98], [253, 231, 37]],
  inferno: [[0, 0, 4], [87, 16, 110], [188, 55, 84], [249, 142, 9], [252, 255, 164]],
  hot: [[0, 0, 0], [230, 0, 0], [255, 210, 0], [255, 255, 255]],
}

function lut(name: string): Uint8Array {
  const a = MAPS[name] ?? MAPS.gray
  const out = new Uint8Array(256 * 3)
  for (let i = 0; i < 256; i++) {
    const t = (i / 255) * (a.length - 1)
    const k = Math.min(a.length - 2, Math.floor(t))
    const f = t - k
    for (let c = 0; c < 3; c++) out[i * 3 + c] = Math.round(a[k][c] + f * (a[k + 1][c] - a[k][c]))
  }
  return out
}

/** Round length for a scale bar about a fifth of the field of view. */
function niceBar(field: number) {
  const target = field / 5
  const p = 10 ** Math.floor(Math.log10(target))
  return [1, 2, 5, 10].map((m) => m * p).reduce((a, b) => (Math.abs(b - target) < Math.abs(a - target) ? b : a))
}

export interface ImageMeta { width: number; height: number; frames: number; pixel_size?: number; pixel_unit?: string; frame_step?: number; frame_unit?: string }

export default function ImageView({ id, meta }: { id: number; meta: ImageMeta }) {
  const { t } = useTranslation()
  const [frame, setFrame] = useState(0)
  const [img, setImg] = useState<{ w: number; h: number; scale: number; px: Float32Array; rgb: Uint8Array | null } | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [cmap, setCmap] = useState('gray')
  const [range, setRange] = useState<[number, number] | null>(null)
  const [line, setLine] = useState<[number, number, number, number] | null>(null)
  const drag = useRef<[number, number] | null>(null)
  const [hover, setHover] = useState<[number, number] | null>(null)
  const canvas = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    let live = true
    setErr(null)
    fetch(`/api/data/${id}/image?frame=${frame}&max_side=1024`, { credentials: 'include' }).then(async (r) => {
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText)
      const w = Number(r.headers.get('X-Width')), h = Number(r.headers.get('X-Height')), scale = Number(r.headers.get('X-Scale') || 1)
      const buf = await r.arrayBuffer()
      let px: Float32Array, rgb: Uint8Array | null = null
      if (r.headers.get('X-Channels') === '3') {
        // colour picture: shown as it is; the luminance is what the cursor and the profile read
        rgb = new Uint8Array(buf)
        px = new Float32Array(w * h)
        for (let i = 0; i < w * h; i++) px[i] = 0.299 * rgb[i * 3] + 0.587 * rgb[i * 3 + 1] + 0.114 * rgb[i * 3 + 2]
      } else px = new Float32Array(buf)
      if (live) setImg({ w, h, scale, px, rgb })
    }).catch((e) => live && setErr(String(e.message ?? e)))
    return () => { live = false }
  }, [id, frame])

  // value range and automatic contrast (0.5 % – 99.5 % of the pixels)
  const stats = useMemo(() => {
    if (!img) return null
    const step = Math.max(1, Math.floor(img.px.length / 200000))
    const s: number[] = []
    for (let i = 0; i < img.px.length; i += step) if (Number.isFinite(img.px[i])) s.push(img.px[i])
    s.sort((a, b) => a - b)
    const q = (f: number) => s[Math.min(s.length - 1, Math.max(0, Math.round(f * (s.length - 1))))]
    return { min: s[0], max: s[s.length - 1], auto: [q(0.005), q(0.995)] as [number, number] }
  }, [img])
  useEffect(() => { if (stats) setRange((r) => r ?? stats.auto) }, [stats])

  useEffect(() => {
    const c = canvas.current
    if (!c || !img || !range) return
    c.width = img.w
    c.height = img.h
    const g = c.getContext('2d')!
    const data = g.createImageData(img.w, img.h)
    const L = lut(cmap)
    const [lo, hi] = range
    const k = 255 / ((hi - lo) || 1)
    if (img.rgb) {
      for (let i = 0; i < img.w * img.h; i++) {
        data.data[i * 4] = img.rgb[i * 3]; data.data[i * 4 + 1] = img.rgb[i * 3 + 1]; data.data[i * 4 + 2] = img.rgb[i * 3 + 2]; data.data[i * 4 + 3] = 255
      }
      g.putImageData(data, 0, 0)
      return
    }
    for (let i = 0; i < img.px.length; i++) {
      const v = img.px[i]
      const j = Number.isFinite(v) ? Math.max(0, Math.min(255, Math.round((v - lo) * k))) : 0
      data.data[i * 4] = L[j * 3]; data.data[i * 4 + 1] = L[j * 3 + 1]; data.data[i * 4 + 2] = L[j * 3 + 2]; data.data[i * 4 + 3] = 255
    }
    g.putImageData(data, 0, 0)
  }, [img, range, cmap])

  const px = meta.pixel_size ? meta.pixel_size * (img?.scale ?? 1) : null // physical size of a displayed pixel
  const unit = meta.pixel_unit ?? ''
  const at = (e: React.PointerEvent) => {
    const r = (e.currentTarget as Element).getBoundingClientRect()
    return [((e.clientX - r.left) / r.width) * (img?.w ?? 1), ((e.clientY - r.top) / r.height) * (img?.h ?? 1)] as [number, number]
  }
  const value = (x: number, y: number) => img ? img.px[Math.min(img.h - 1, Math.floor(y)) * img.w + Math.min(img.w - 1, Math.floor(x))] : NaN
  // profile along the line (nearest pixel, one sample per displayed pixel)
  const profile = useMemo(() => {
    if (!line || !img) return null
    const [x0, y0, x1, y1] = line
    const n = Math.max(2, Math.round(Math.hypot(x1 - x0, y1 - y0)))
    const xs: number[] = [], ys: number[] = []
    for (let i = 0; i <= n; i++) {
      const f = i / n
      xs.push((i / n) * Math.hypot(x1 - x0, y1 - y0) * (px ?? 1))
      ys.push(value(x0 + f * (x1 - x0), y0 + f * (y1 - y0)))
    }
    return { xs, ys }
  }, [line, img]) // eslint-disable-line react-hooks/exhaustive-deps
  const fmt = (v: number) => (Math.abs(v) >= 1e4 || (Math.abs(v) < 1e-2 && v !== 0) ? v.toExponential(3) : v.toFixed(3).replace(/\.?0+$/, ''))
  const bar = img && px ? niceBar(img.w * px) : null
  if (err) return <Text c="red" size="sm">{err}</Text>

  return (
    <Paper withBorder p="md">
      <Group mb="sm" gap="md" align="flex-end" display={img?.rgb ? 'none' : undefined}>
        <SegmentedControl size="xs" value={cmap} onChange={setCmap} data={[{ value: 'gray', label: t('data.imgGray') }, { value: 'viridis', label: 'viridis' }, { value: 'inferno', label: 'inferno' }, { value: 'hot', label: t('data.imgHot') }]} />
        {stats && range && (
          <Stack gap={0} style={{ flex: 1, minWidth: 220 }}>
            <Text size="xs" c="dimmed">{t('data.imgContrast')}: {fmt(range[0])} – {fmt(range[1])}</Text>
            <RangeSlider size="xs" min={stats.min} max={stats.max} step={(stats.max - stats.min) / 1000 || 1} value={range} onChange={setRange} label={null} minRange={0} />
          </Stack>
        )}
        <Button size="xs" variant="light" leftSection={<IconWand size={14} />} onClick={() => stats && setRange(stats.auto)}>{t('data.imgAuto')}</Button>
      </Group>
      {meta.frames > 1 && (
        <Group gap="sm" mb="sm">
          <Text size="sm">{t('data.imgFrame')} {frame + 1}/{meta.frames}{meta.frame_step ? ` (${fmt(frame * meta.frame_step)} ${meta.frame_unit ?? ''})` : ''}</Text>
          <Slider style={{ flex: 1 }} min={0} max={meta.frames - 1} value={frame} onChange={setFrame} label={null} />
        </Group>
      )}
      <div style={{ position: 'relative', maxWidth: 760, margin: '0 auto' }}>
        <canvas ref={canvas} style={{ width: '100%', display: 'block', imageRendering: 'pixelated', background: '#111' }} />
        {img && (
          <svg viewBox={`0 0 ${img.w} ${img.h}`} preserveAspectRatio="none" style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', cursor: 'crosshair', touchAction: 'none' }}
            onPointerDown={(e) => { const p = at(e); drag.current = p; setLine([p[0], p[1], p[0], p[1]]); (e.target as Element).setPointerCapture?.(e.pointerId) }}
            onPointerMove={(e) => { const p = at(e); setHover(p); const d0 = drag.current; if (d0) setLine([d0[0], d0[1], p[0], p[1]]) }}
            onPointerUp={() => { drag.current = null; if (line && Math.hypot(line[2] - line[0], line[3] - line[1]) < 2) setLine(null) }}
            onPointerLeave={() => setHover(null)}>
            {line && <line x1={line[0]} y1={line[1]} x2={line[2]} y2={line[3]} stroke="#ffeb3b" strokeWidth={Math.max(1, img.w / 300)} vectorEffect="non-scaling-stroke" />}
            {bar && px && (
              <g>
                <rect x={img.w * 0.025} y={img.h * 0.855} width={bar / px + img.w * 0.03} height={img.h * 0.115} fill="rgba(0,0,0,0.55)" rx={img.w * 0.008} />
                <text x={img.w * 0.04 + bar / px / 2} y={img.h * 0.915} fill="#fff" fontSize={Math.min(img.w, img.h) * 0.045} textAnchor="middle" fontFamily="sans-serif">{fmt(bar)} {unit}</text>
                <rect x={img.w * 0.04} y={img.h * 0.935} width={bar / px} height={Math.max(2, img.h * 0.014)} fill="#fff" />
              </g>
            )}
          </svg>
        )}
      </div>
      <Group justify="space-between" mt={4}>
        <Text size="xs" c="dimmed">{t('data.imgHelp')}</Text>
        {hover && img && (
          <Text size="xs" ff="monospace">
            x = {px ? `${fmt(hover[0] * px)} ${unit}` : Math.floor(hover[0] * (img.scale))}, y = {px ? `${fmt(hover[1] * px)} ${unit}` : Math.floor(hover[1] * img.scale)} · {t('data.imgValue')} {fmt(value(hover[0], hover[1]))}
          </Text>
        )}
      </Group>
      {profile && (
        <div style={{ marginTop: 8 }}>
          <Text size="sm" fw={600}>{t('data.imgProfile')}{px ? ` · ${t('data.imgLength')} ${fmt(profile.xs[profile.xs.length - 1])} ${unit}` : ''}</Text>
          <DataChart series={[{ name: t('data.imgProfile'), xs: profile.xs, ys: profile.ys }]} xLabel={px ? `${t('data.imgDistance')} (${unit})` : `${t('data.imgDistance')} (px)`} yLabel={t('data.imgValue')}
            legend={false} range={null} onRange={() => {}} />
        </div>
      )}
    </Paper>
  )
}
