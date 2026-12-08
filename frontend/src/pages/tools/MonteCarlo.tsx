import { Alert, Badge, Button, Group, NumberInput, Paper, Progress, SegmentedControl, Select, SimpleGrid, Stack, Table, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconDeviceFloppy, IconPlayerPlay, IconPlayerStop } from '@tabler/icons-react'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import DataChart from '../../components/DataChart'
import { LATTICES, type Lattice, type McMsg, type McParams, type McRow, type Model } from './mc.worker'
import { McHeader, RaspaPanel, VampirePanel } from './McExternal'

const KB_MEV = 0.08617333262 // k_B in meV/K
// best known critical temperatures k_B T_c / |J| (ferromagnet, h = 0); XY square: Berezinskii–Kosterlitz–Thouless
const TC_REF: Record<string, number> = {
  'ising-square': 2.269185, 'ising-triangular': 3.640957, 'ising-honeycomb': 1.518651, 'ising-sc': 4.511528,
  'ising-bcc': 6.35435, 'ising-fcc': 9.79712, 'xy-square': 0.8929, 'xy-sc': 2.20184, 'heisenberg-sc': 1.442929, 'heisenberg-bcc': 2.0542,
}

export default function MonteCarlo() {
  const { t } = useTranslation()
  const [mode, setMode] = useState<'quick' | 'vampire' | 'raspa'>('quick')
  return (
    <Stack gap="lg">
      <McHeader title={t(`tools.mcx.title_${mode}`)} subtitle={t(`tools.mcx.sub_${mode}`)} />
      <SegmentedControl value={mode} onChange={(v) => setMode(v as typeof mode)} style={{ alignSelf: 'flex-start' }}
        data={[{ value: 'quick', label: t('tools.mcx.tabQuick') }, { value: 'vampire', label: t('tools.mcx.tabVampire') }, { value: 'raspa', label: t('tools.mcx.tabRaspa') }]} />
      {mode === 'quick' ? <QuickMc /> : mode === 'vampire' ? <VampirePanel /> : <RaspaPanel />}
    </Stack>
  )
}

function QuickMc() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [model, setModel] = useState<Model>('ising')
  const [lattice, setLattice] = useState<Lattice>('square')
  const [algo, setAlgo] = useState<'metropolis' | 'wolff'>('wolff')
  const dim = LATTICES[lattice].dim
  const [sign, setSign] = useState<'fm' | 'afm'>('fm')
  const [L, setL] = useState(24)
  const [h, setH] = useState(0)
  const [tMin, setTMin] = useState(1.5)
  const [tMax, setTMax] = useState(3.5)
  const [nT, setNT] = useState(21)
  const [therm, setTherm] = useState(500)
  const [meas, setMeas] = useState(1000)
  const [jmev, setJmev] = useState<number | ''>('')
  const [rows, setRows] = useState<McRow[]>([])
  const [snap, setSnap] = useState<Int8Array | null>(null)
  const [progress, setProgress] = useState<number | null>(null)
  const worker = useRef<Worker | null>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const ref = sign === 'fm' ? TC_REF[`${model}-${lattice}`] : LATTICES[lattice].bipartite ? TC_REF[`${model}-${lattice}`] : undefined
  const nSites = LATTICES[lattice].basis * L ** dim
  const snapshot = lattice === 'square' || lattice === 'triangular'

  // sensible temperature window when the model changes
  useEffect(() => {
    const tc = TC_REF[`${model}-${lattice}`] ?? LATTICES[lattice].z / 2
    setTMin(+(tc * 0.6).toFixed(2))
    setTMax(+(tc * 1.5).toFixed(2))
    setL(dim === 2 ? 24 : model === 'ising' ? 10 : 8)
  }, [model, lattice, dim])

  useEffect(() => () => worker.current?.terminate(), [])

  useEffect(() => {
    const c = canvas.current
    if (!c || !snap) return
    const g = c.getContext('2d')!
    const n = Math.round(Math.sqrt(snap.length))
    const img = g.createImageData(n, n)
    for (let i = 0; i < snap.length; i++) {
      const v = Math.max(-1, Math.min(1, snap[i] / 100))
      // up = blue, down = orange, in between (Heisenberg) fades to white
      const [r, gg, b] = v >= 0 ? [255 - 196 * v, 255 - 125 * v, 255 - 9 * v] : [255 + 6 * v, 255 + 140 * v, 255 + 233 * v]
      img.data.set([r, gg, b, 255], i * 4)
    }
    c.width = n
    c.height = n
    g.putImageData(img, 0, 0)
  }, [snap, model])

  const run = () => {
    worker.current?.terminate()
    const w = new Worker(new URL('./mc.worker.ts', import.meta.url), { type: 'module' })
    worker.current = w
    setRows([])
    setSnap(null)
    setProgress(0)
    w.onmessage = (ev: MessageEvent<McMsg>) => {
      const m = ev.data
      if (m.type === 'row') {
        setRows((r) => [...r, m.row])
        if (m.snap) setSnap(m.snap)
        setProgress(m.done)
      } else {
        setProgress(null)
        w.terminate()
      }
    }
    const p: McParams = { model, lattice, algo, L, J: sign === 'fm' ? 1 : -1, h, tMin, tMax, nT, therm, meas, seed: (Math.random() * 2 ** 31) | 0 }
    w.postMessage(p)
  }
  const stop = () => { worker.current?.terminate(); setProgress(null) }

  const sorted = [...rows].sort((a, b) => a.T - b.T)
  const peak = (f: (r: McRow) => number) => sorted.length > 2 ? sorted.reduce((a, r) => (f(r) > f(a) ? r : a)).T : null
  const tcC = peak((r) => r.C)
  const tcChi = peak((r) => r.chi)
  const toK = (x: number) => (typeof jmev === 'number' && jmev > 0 ? ` = ${((x * jmev) / KB_MEV).toFixed(1)} K` : '')
  const chart = (k: keyof McRow, label: string) => (
    <Paper withBorder p="xs">
      <Text size="sm" fw={600} mb={2}>{label}</Text>
      <DataChart series={[{ name: label, xs: sorted.map((r) => r.T), ys: sorted.map((r) => r[k]) }]} xLabel={t('tools.mcT')} yLabel="" legend={false}
        dots={[0]} rules={ref && h === 0 ? [{ x: ref, label: 'T_c' }] : []} range={null} onRange={() => {}} />
    </Paper>
  )
  const save = async () => {
    const head = 'T (|J|/kB),E/N (|J|),M,chi,C (kB),U4,aceitacao'
    const csv = [head, ...sorted.map((r) => [r.T, r.E, r.M, r.chi, r.C, r.U4, r.acc].map((v) => +v.toPrecision(6)).join(','))].join('\n')
    const name = `mc_${model}_${lattice}_L${L}_${sign}_${algo}.csv`
    const fd = new FormData()
    fd.append('files', new File([csv], name, { type: 'text/csv' }))
    const r = await fetch('/api/data', { method: 'POST', credentials: 'include', body: fd })
    if (!r.ok) { notifications.show({ color: 'red', message: r.statusText }); return }
    const out = await r.json()
    notifications.show({ color: 'green', message: t('tools.mcSaved') })
    navigate(`/data/${out[0].id}`)
  }

  return (
    <Stack gap="lg">
      <SimpleGrid cols={{ base: 1, lg: 3 }} spacing="lg">
        <Paper withBorder p="md">
          <Stack gap="sm">
            <SegmentedControl value={model} onChange={(v) => setModel(v as Model)}
              data={[{ value: 'ising', label: 'Ising' }, { value: 'xy', label: 'XY' }, { value: 'heisenberg', label: 'Heisenberg' }]} />
            <Select label={t('tools.mcx.lattice')} value={lattice} onChange={(v) => v && setLattice(v as Lattice)} allowDeselect={false}
              data={(Object.keys(LATTICES) as Lattice[]).map((k) => ({ value: k, label: t(`tools.mcx.lat_${k}`) }))} />
            <SegmentedControl value={algo} onChange={(v) => setAlgo(v as typeof algo)}
              data={[{ value: 'wolff', label: t('tools.mcx.wolff') }, { value: 'metropolis', label: 'Metropolis' }]} />
            {algo === 'wolff' && h !== 0 && <Text size="xs" c="orange">{t('tools.mcx.wolffField')}</Text>}
            <SegmentedControl value={sign} onChange={(v) => setSign(v as typeof sign)}
              data={[{ value: 'fm', label: t('tools.mcFm') }, { value: 'afm', label: t('tools.mcAfm') }]} />
            <SimpleGrid cols={2} spacing="xs">
              <NumberInput size="xs" label={t('tools.mcL')} description={`N = ${nSites}`} value={L} min={4} max={dim === 2 ? 128 : 32} onChange={(v) => setL(Number(v) || 4)} />
              <NumberInput size="xs" label={t('tools.mcField')} description="h / |J|" value={h} step={0.1} decimalScale={3} onChange={(v) => setH(Number(v) || 0)} />
              <NumberInput size="xs" label={t('tools.mcTmin')} value={tMin} step={0.1} decimalScale={3} min={0.01} onChange={(v) => setTMin(Number(v) || 0.01)} />
              <NumberInput size="xs" label={t('tools.mcTmax')} value={tMax} step={0.1} decimalScale={3} min={0.02} onChange={(v) => setTMax(Number(v) || 1)} />
              <NumberInput size="xs" label={t('tools.mcNT')} value={nT} min={2} max={101} onChange={(v) => setNT(Number(v) || 2)} />
              <NumberInput size="xs" label={t('tools.mcJ')} description={t('tools.mcJHelp')} value={jmev} min={0} step={0.5} decimalScale={3} onChange={(v) => setJmev(v === '' ? '' : Number(v))} />
              <NumberInput size="xs" label={t('tools.mcTherm')} value={therm} min={10} max={100000} step={100} onChange={(v) => setTherm(Number(v) || 10)} />
              <NumberInput size="xs" label={t('tools.mcMeas')} value={meas} min={10} max={100000} step={100} onChange={(v) => setMeas(Number(v) || 10)} />
            </SimpleGrid>
            <Group grow>
              {progress === null
                ? <Button leftSection={<IconPlayerPlay size={16} />} onClick={run} disabled={!(tMax > tMin)}>{t('tools.mcRun')}</Button>
                : <Button color="red" variant="light" leftSection={<IconPlayerStop size={16} />} onClick={stop}>{t('tools.mcStop')}</Button>}
              <Button variant="light" leftSection={<IconDeviceFloppy size={16} />} disabled={!rows.length || progress !== null} onClick={save}>{t('tools.mcSave')}</Button>
            </Group>
            {progress !== null && <Progress value={progress * 100} animated />}
            <Text size="xs" c="dimmed">{t('tools.mcHelp')}</Text>
          </Stack>
        </Paper>
        <Paper withBorder p="md" style={{ gridColumn: 'span 2' }}>
          <Group align="flex-start" gap="lg" wrap="nowrap">
            <Stack gap={4} style={{ flex: 1 }}>
              <Text fw={600}>{t('tools.mcResult')}</Text>
              {sorted.length > 2 ? (
                <Table fz="sm" verticalSpacing={2}>
                  <Table.Tbody>
                    <Table.Tr><Table.Td>{t('tools.mcPeakC')}</Table.Td><Table.Td ff="monospace">{tcC?.toFixed(3)}{tcC !== null && toK(tcC)}</Table.Td></Table.Tr>
                    <Table.Tr><Table.Td>{t('tools.mcPeakChi')}</Table.Td><Table.Td ff="monospace">{tcChi?.toFixed(3)}{tcChi !== null && toK(tcChi)}</Table.Td></Table.Tr>
                    {ref && <Table.Tr><Table.Td>{t('tools.mcRef')}</Table.Td><Table.Td ff="monospace">{ref.toFixed(3)}{toK(ref)} <Badge size="xs" variant="light">L → ∞</Badge></Table.Td></Table.Tr>}
                  </Table.Tbody>
                </Table>
              ) : <Text size="sm" c="dimmed">{t('tools.mcEmpty')}</Text>}
              {sorted.length > 2 && <Text size="xs" c="dimmed">{t('tools.mcFinite')}</Text>}
              {sign === 'afm' && <Alert variant="light" py={4}><Text size="xs">{LATTICES[lattice].bipartite ? t('tools.mcAfmNote') : t('tools.mcx.frustrated')}</Text></Alert>}
              {model === 'xy' && dim === 2 && <Text size="xs" c="dimmed">{t('tools.mcx.bkt')}</Text>}
              {model === 'heisenberg' && dim === 2 && <Text size="xs" c="dimmed">{t('tools.mcx.merminWagner')}</Text>}
            </Stack>
            {snapshot && (
              <Stack gap={2} align="center">
                <canvas ref={canvas} style={{ width: 180, height: 180, imageRendering: 'pixelated', border: '1px solid var(--mantine-color-default-border)', background: 'var(--mantine-color-default-hover)' }} />
                <Text size="xs" c="dimmed">{rows.length ? `${t('tools.mcSnap')} T = ${rows[rows.length - 1].T.toFixed(2)}` : t('tools.mcSnap')}</Text>
              </Stack>
            )}
          </Group>
        </Paper>
      </SimpleGrid>
      {sorted.length > 0 && (
        <SimpleGrid cols={{ base: 1, md: 2 }}>
          {chart('M', sign === 'afm' ? t('tools.mcMs') : t('tools.mcM'))}
          {chart('chi', t('tools.mcChi'))}
          {chart('C', t('tools.mcC'))}
          {chart('E', t('tools.mcE'))}
        </SimpleGrid>
      )}
    </Stack>
  )
}
