import {
  ActionIcon,
  Alert,
  Anchor,
  Badge,
  Breadcrumbs,
  Button,
  Checkbox,
  Group,
  MultiSelect,
  Loader,
  NumberInput,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Table,
  Tabs,
  Text,
  Textarea,
  TextInput,
  Title,
  UnstyledButton,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconChartLine, IconDownload, IconFileUpload, IconFolderSearch, IconSearch, IconTrash, IconZoomReset } from '@tabler/icons-react'
import { useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useEffect, useRef, useState } from 'react'
import { DensityViewer, FERMI_COLORS, FermiViewer, type DensityMeta, type FermiData } from '../../components/Viewer3D'
import ImageView, { type ImageMeta } from '../../components/ImageView'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, qs } from '../../api'
import { useLabs } from '../../components/common'
import DataChart, { type Marker, type Series, SERIES_VARS, SideProfile } from '../../components/DataChart'
import { fmtNum } from '../../components/SensorChart'
import { fmtSize } from '../../i18n'
import { said } from '../../said'
import { Backlinks, RefSelect, type RefHit } from '../../components/links'

interface Col { name: string; unit: string; n: number }
interface Dataset {
  id: number
  title: string
  filename: string
  size: number
  reader: string
  kind: 'xrd' | 'magnetometry' | 'transport' | 'spectrum' | 'dft' | 'bands' | 'dos' | 'relax' | 'phonons' | 'phonon_dos' | 'optics' | 'fermi_surface' | 'image' | 'electrochem' | 'density' | 'montecarlo' | 'isotherm' | 'table'
  lab_id: number | null
  lab_code: string | null
  owner: { id: number; name: string } | null
  columns: Col[]
  meta: Record<string, string | number | boolean | [number, string][]>
  plot: { x: number; y: number[]; log_x: boolean; log_y: boolean; reverse_x?: boolean }
  error: string
  notes: string
  tags: string[]
  created_at: string
  can_edit: boolean
  data?: (number | null)[][]
  links?: Partial<Record<'item' | 'equipment' | 'booking' | 'entry', RefHit>>
}

/** Sample, equipment, booking and notebook entry of a dataset, plus the entries that cite it. */
function DataLinks({ d, onChange }: { d: Dataset; onChange: (patch: Record<string, number | null>) => void }) {
  const { t } = useTranslation()
  const L = d.links ?? {}
  const field = (kind: 'item' | 'equipment' | 'booking' | 'entry', label: string) => (
    <RefSelect kind={kind} label={label} disabled={!d.can_edit} value={L[kind] ? { ...L[kind]!, kind } : null}
      onChange={(v) => onChange({ [`${kind}_id`]: v?.id ?? null })} />
  )
  return (
    <SimpleGrid cols={{ base: 1, md: 2 }}>
      <Paper withBorder p="md">
        <Text fw={600}>{t('links.linksOf')}</Text>
        <Text size="xs" c="dimmed" mb="xs">{t('links.linksHelp')}</Text>
        <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="xs">
          {field('item', t('links.sample'))}
          {field('equipment', t('links.equipment'))}
          {field('booking', t('links.booking'))}
          {field('entry', t('links.entry'))}
        </SimpleGrid>
      </Paper>
      <Backlinks kind="dataset" id={d.id} showData={false} />
    </SimpleGrid>
  )
}
const KIND_COLOR = { xrd: 'violet', magnetometry: 'indigo', transport: 'teal', spectrum: 'pink', dft: 'orange', bands: 'grape', dos: 'yellow', relax: 'cyan', phonons: 'lime', phonon_dos: 'green', optics: 'red', fermi_surface: 'blue', image: 'dark', electrochem: 'teal', density: 'orange', montecarlo: 'grape', isotherm: 'cyan', table: 'gray' }
const label = (c?: Col) => (c ? (c.unit ? `${said(c.name)} (${said(c.unit)})` : said(c.name)) : '')

// ================================================================ list + upload

export default function DataList() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const labs = useLabs()
  const mine = (labs.data ?? []).filter((l) => l.my_role)
  const [q, setQ] = useState('')
  const [kind, setKind] = useState<string | null>(null)
  const [shareLab, setShareLab] = useState<string | null>(null)
  const [picked, setPicked] = useState<number[]>([])
  const [busy, setBusy] = useState(false)
  const [over, setOver] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const list = useQuery({ queryKey: ['datasets', q, kind], queryFn: () => api<Dataset[]>('/data' + qs({ q, kind })), refetchInterval: 30_000 })
  const formats = useQuery({ queryKey: ['data-formats'], queryFn: () => api<{ reader: string; extensions: string[]; description: string }[]>('/data/formats'), staleTime: Infinity })
  useEffect(() => { if (!shareLab && mine[0]) setShareLab(String(mine[0].id)) }, [mine, shareLab])

  const upload = async (files: FileList | File[]) => {
    if (!files.length) return
    setBusy(true)
    try {
      const form = new FormData()
      for (const f of Array.from(files)) form.append('files', f)
      const out = await api<Dataset[]>('/data' + qs({ lab_id: shareLab }), { body: form })
      qc.invalidateQueries({ queryKey: ['datasets'] })
      const bad = out.filter((d) => d.error)
      if (bad.length) notifications.show({ color: 'orange', message: t('data.notRecognized', { files: bad.map((d) => d.filename).join(', ') }) })
      if (out.length === 1 && !out[0].error) navigate(`/data/${out[0].id}`)
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <div>
          <Title order={2}>{t('data.title')}</Title>
          <Text c="dimmed" size="sm">{t('data.subtitle')}</Text>
        </div>
        <Group>
          <Button variant="default" leftSection={<IconFolderSearch size={16} />} component={Link} to="/data/folders">{t('watch.title')}</Button>
          {picked.length >= 2 && <Button leftSection={<IconChartLine size={16} />} component={Link} to={`/data/compare?ids=${picked.join(',')}`}>{t('data.compareN', { count: picked.length })}</Button>}
        </Group>
      </Group>

      <Paper withBorder p="lg" className={over ? 'drop-zone over' : 'drop-zone'}
        onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files) }}>
        <Group justify="space-between" wrap="wrap">
          <Group gap="sm">
            <IconFileUpload size={32} stroke={1.4} />
            <div>
              <Text fw={600}>{t('data.drop')}</Text>
              <Text size="xs" c="dimmed">{formats.data?.map((f) => f.description).join(' · ')}</Text>
            </div>
          </Group>
          <Group>
            <Select size="sm" w={220} placeholder={t('data.private')} clearable data={mine.map((l) => ({ value: String(l.id), label: t('data.shareWith', { lab: l.code }) }))} value={shareLab} onChange={setShareLab} />
            <Button loading={busy} onClick={() => input.current?.click()}>{t('data.choose')}</Button>
          </Group>
        </Group>
        <input ref={input} type="file" multiple hidden onChange={(e) => { if (e.currentTarget.files) upload(e.currentTarget.files); e.currentTarget.value = '' }} />
      </Paper>

      <Group grow preventGrowOverflow={false}>
        <TextInput leftSection={<IconSearch size={16} />} placeholder={t('data.search')} value={q} onChange={(e) => setQ(e.currentTarget.value)} style={{ flex: 3 }} />
        <Select placeholder={t('data.allKinds')} clearable data={Object.keys(KIND_COLOR).map((k) => ({ value: k, label: t(`data.kinds.${k}`) }))} value={kind} onChange={setKind} style={{ flex: 1 }} />
      </Group>

      <Table.ScrollContainer minWidth={720}>
        <Table highlightOnHover verticalSpacing="xs">
          <Table.Tbody>
            {list.data?.map((d) => (
              <Table.Tr key={d.id}>
                <Table.Td w={36}><Checkbox aria-label={t('data.pick')} disabled={!!d.error} checked={picked.includes(d.id)} onChange={(e) => setPicked((p) => (e.currentTarget.checked ? [...p, d.id] : p.filter((x) => x !== d.id)))} /></Table.Td>
                <Table.Td>
                  <Anchor component={Link} to={`/data/${d.id}`} fw={600} c="var(--mantine-color-text)">{d.title}</Anchor>
                  <Text size="xs" c="dimmed" ff="monospace">{d.filename} · {fmtSize(d.size)}{d.columns.length > 0 && ` · ${d.columns[0].n} ${t('data.points')}`}</Text>
                </Table.Td>
                <Table.Td>{d.error ? <Badge color="gray" variant="outline">{t('data.fileOnly')}</Badge> : <Badge color={KIND_COLOR[d.kind]} variant="light">{t(`data.kinds.${d.kind}`)}</Badge>}</Table.Td>
                <Table.Td><Text size="sm">{d.owner?.name}</Text><Text size="xs" c="dimmed">{d.lab_code ?? t('data.privateShort')}</Text></Table.Td>
                <Table.Td><Text size="sm" c="dimmed">{dayjs(d.created_at).format('DD/MM/YY HH:mm')}</Text></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {list.data?.length === 0 && <Text c="dimmed" ta="center">{t('data.empty')}</Text>}
    </Stack>
  )
}

// ================================================================ one dataset: chart + analysis

interface NlFit {
  model: string
  formula: string
  params: { name: string; value: number; error: number | null }[]
  r2: number | null
  n: number
  curve: [number, number][]
  fwhm?: number
  mu_eff_muB?: number | null
}

export function DatasetPage() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const id = Number(useParams().datasetId)
  const q = useQuery({ queryKey: ['dataset', id], queryFn: () => api<Dataset>(`/data/${id}`) })
  const [range, setRange] = useState<[number, number] | null>(null)
  const [hidden, setHidden] = useState<number[]>([])
  const [markers, setMarkers] = useState<Marker[]>([])
  const [peaks, setPeaks] = useState<{ x: number; y: number; fwhm: number | null; d_spacing_A?: number | null; scherrer_nm?: number | null }[] | null>(null)
  const [fit, setFit] = useState<Record<string, number | null> | null>(null)
  const [transform, setTransform] = useState<'none' | 'curie' | 'arrhenius'>('none')
  const [model, setModel] = useState('linear')
  const [formula, setFormula] = useState('a*exp(-x/b) + c')
  const [nl, setNl] = useState<NlFit | null>(null)
  const models = useQuery({ queryKey: ['fit-models'], queryFn: () => api<{ id: string; formula: string; params: string[] }[]>('/data/fit-models'), staleTime: Infinity })
  const [notes, setNotes] = useState<string | null>(null)
  if (q.isError) return <Alert color="orange">{t('data.notFound')}</Alert>
  if (!q.data) return null
  const d = q.data
  const cols = d.columns
  const plot = d.plot
  const save = async (patch: Partial<Dataset> & { plot?: Dataset['plot'] }) => {
    try {
      qc.setQueryData(['dataset', id], await api<Dataset>(`/data/${id}`, { method: 'PATCH', json: patch }))
      qc.invalidateQueries({ queryKey: ['datasets'] })
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  const series: Series[] = d.data ? plot.y.map((yi) => ({ name: label(cols[yi]), xs: d.data![plot.x], ys: d.data![yi] })) : []
  const colOpts = cols.map((c, i) => ({ value: String(i), label: label(c) }))
  const y0 = plot.y[0]
  const runNl = async () => {
    try {
      setNl(await api<NlFit>(`/data/${id}/fit-nonlinear`, { json: { x: plot.x, y: y0, model, formula, xmin: range?.[0] ?? null, xmax: range?.[1] ?? null } }))
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  const runFit = async () => {
    const tr = transform === 'curie' ? { transform_y: 'inverse' } : transform === 'arrhenius' ? { transform_y: 'ln', transform_x: 'inverse' } : {}
    try {
      setFit(await api(`/data/${id}/fit`, { json: { x: plot.x, y: y0, xmin: range?.[0] ?? null, xmax: range?.[1] ?? null, ...tr } }))
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  const runPeaks = async () => {
    const out = await api<NonNullable<typeof peaks>>(`/data/${id}/peaks`, { json: { x: plot.x, y: y0 } })
    setPeaks(out)
    setMarkers(out.map((p) => ({ x: p.x, y: p.y, label: fmtNum(p.x) })))
  }
  // only a straight-line fit in the plotted coordinates can be drawn over the data
  const fitLine = fit && transform === 'none' && fit.slope !== null && fit.intercept !== null
    ? { slope: fit.slope, intercept: fit.intercept, xmin: range?.[0] ?? Math.min(...(d.data?.[plot.x].filter((v): v is number => v !== null) ?? [0])), xmax: range?.[1] ?? Math.max(...(d.data?.[plot.x].filter((v): v is number => v !== null) ?? [1])) }
    : undefined
  const pm = (v: number | null | undefined, e: number | null | undefined) => (v === null || v === undefined ? '—' : `${fmtNum(v)} ± ${fmtNum(e ?? 0)}`)

  return (
    <Stack gap="md">
      <Breadcrumbs>
        <Anchor component={Link} to="/data" size="sm">{t('data.title')}</Anchor>
        <Text size="sm">{d.filename}</Text>
      </Breadcrumbs>
      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="xs">
            <Title order={2}>{d.title}</Title>
            {!d.error && <Badge color={KIND_COLOR[d.kind]} variant="light">{t(`data.kinds.${d.kind}`)}</Badge>}
          </Group>
          <Text size="sm" c="dimmed">{[d.owner?.name, d.lab_code ?? t('data.privateShort'), dayjs(d.created_at).format('DD/MM/YYYY HH:mm'), d.reader && t('data.readBy', { reader: d.reader })].filter(Boolean).join(' · ')}</Text>
        </div>
        <Group>
          <Button variant="default" component="a" href={`/api/data/${id}/file`} leftSection={<IconDownload size={16} />}>{t('data.original')}</Button>
          {!d.error && <Button variant="default" component="a" href={`/api/data/${id}/export.csv`} leftSection={<IconDownload size={16} />}>CSV</Button>}
          {d.can_edit && <ActionIcon size="lg" variant="subtle" color="red" aria-label={t('labs.remove')} onClick={async () => { if (confirm(t('data.confirmDelete'))) { await api(`/data/${id}`, { method: 'DELETE' }); navigate('/data') } }}><IconTrash size={18} /></ActionIcon>}
        </Group>
      </Group>

      {Array.isArray(d.meta.read_notes) && d.meta.read_notes.length > 0 && (
        <Alert color="blue" variant="light" py="xs">{(d.meta.read_notes as unknown as string[]).map((n, i) => <Text key={i} size="sm">{n}</Text>)}</Alert>
      )}
      {!!d.meta.final_structure && <FinalStructure d={d} />}
      {Array.isArray(d.meta.site_moments) && <SiteMoments sites={d.meta.site_moments as unknown as SiteMoment[]} />}
      {d.error ? (
        <Alert color="gray">{t('data.unreadable')}</Alert>
      ) : d.kind === 'image' ? (
        <ImageView id={d.id} meta={d.meta as unknown as ImageMeta} />
      ) : d.kind === 'fermi_surface' ? (
        <FermiView d={d} />
      ) : d.kind === 'phonons' && d.data ? (
        <PhononView d={d} />
      ) : d.kind === 'bands' && d.data ? (
        <BandsView d={d} onRef={(v) => save({ e_ref_eV: v } as Partial<Dataset>)} canEdit={d.can_edit} />
      ) : (
        <>
          {d.kind === 'density' && (
            <Paper withBorder p="md">
              <DensityViewer id={d.id} meta={d.meta as unknown as DensityMeta} />
              <Text size="xs" c="dimmed" ta="center" mt={4}>{t('tools.viewHelp')} {t('data.densityHelp')}</Text>
            </Paper>
          )}
          <Paper withBorder p="md">
            <Group mb="sm" gap="sm" align="flex-end">
              <Select label={t('data.xAxis')} data={colOpts} value={String(plot.x)} onChange={(v) => { setRange(null); setFit(null); setPeaks(null); setMarkers([]); save({ plot: { ...plot, x: Number(v), y: plot.y.filter((i) => i !== Number(v)).length ? plot.y.filter((i) => i !== Number(v)) : [Number(v) === 0 ? 1 : 0] } }) }} allowDeselect={false} w={220} />
              <MultiSelect label={t('data.yAxis')} data={colOpts.filter((o) => o.value !== String(plot.x))} value={plot.y.map(String)} onChange={(v) => v.length && save({ plot: { ...plot, y: v.map(Number) } })} w={320} maxValues={8} />
              <Switch label="log x" checked={plot.log_x} onChange={(e) => save({ plot: { ...plot, log_x: e.currentTarget.checked } })} />
              <Switch label={t('data.reverseX')} checked={!!plot.reverse_x} onChange={(e) => save({ plot: { ...plot, reverse_x: e.currentTarget.checked } })} />
              <Switch label="log y" checked={plot.log_y} onChange={(e) => save({ plot: { ...plot, log_y: e.currentTarget.checked } })} />
              {range && <Button size="xs" variant="subtle" leftSection={<IconZoomReset size={14} />} onClick={() => setRange(null)}>{t('data.resetZoom')}</Button>}
            </Group>
            <DataChart series={series} xLabel={label(cols[plot.x])} yLabel={plot.y.length === 1 ? label(cols[y0]) : cols[y0]?.unit || ''} logX={plot.log_x} logY={plot.log_y} reverseX={!!plot.reverse_x}
              range={range} onRange={setRange} markers={markers} fit={fitLine} curve={nl?.curve} hidden={hidden} onToggle={(i) => setHidden((h) => (h.includes(i) ? h.filter((x) => x !== i) : [...h, i]))}
              rules={cols[plot.x]?.name === 'E − E_F' ? [{ x: 0, label: 'E_F' }] : []} />
            <Text size="xs" c="dimmed" mt={4}>{t('data.zoomHelp')}</Text>
          </Paper>

          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <Paper withBorder p="md">
              <Text fw={600} mb={4}>{t('data.fitTitle')}</Text>
              <Text size="xs" c="dimmed" mb="sm">{t('data.fitHelp2', { col: label(cols[y0]) })}</Text>
              <Group align="flex-end" gap="xs">
                <Select size="xs" w={260} label={t('data.fitModel')} allowDeselect={false} value={model}
                  onChange={(v) => { setModel(v ?? 'linear'); setFit(null); setNl(null) }}
                  data={[
                    { group: t('data.fitLinearGroup'), items: [{ value: 'linear', label: t('data.fitLinear') }] },
                    { group: t('data.fitNonlinearGroup'), items: [...(models.data ?? []).map((m) => ({ value: m.id, label: `${t(`data.models.${m.id}`)} · ${m.formula}` })), { value: 'custom', label: t('data.models.custom') }] },
                  ]} />
                {model === 'linear' && (
                  <SegmentedControl size="xs" value={transform} onChange={(v) => { setTransform(v as typeof transform); setFit(null) }}
                    data={[{ value: 'none', label: 'y = a·x + b' }, { value: 'curie', label: 'Curie-Weiss (1/y)' }, { value: 'arrhenius', label: 'Arrhenius (ln y × 1/x)' }]} />
                )}
                {model === 'custom' && <TextInput size="xs" w={240} label={t('data.formula')} description={t('data.formulaHelp')} value={formula} onChange={(e) => setFormula(e.currentTarget.value)} ff="monospace" />}
                <Button size="xs" onClick={model === 'linear' ? runFit : runNl}>{t('data.fit')}</Button>
                {nl && <Button size="xs" variant="subtle" onClick={() => setNl(null)}>{t('data.clear')}</Button>}
              </Group>
              {nl && model !== 'linear' && (
                <Table mt="sm" fz="sm" verticalSpacing={2}>
                  <Table.Tbody>
                    {nl.params.map((p) => <Table.Tr key={p.name}><Table.Td ff="monospace">{p.name}</Table.Td><Table.Td ff="monospace">{pm(p.value, p.error)}</Table.Td></Table.Tr>)}
                    {nl.fwhm !== undefined && <Table.Tr><Table.Td>FWHM</Table.Td><Table.Td ff="monospace">{fmtNum(nl.fwhm)}</Table.Td></Table.Tr>}
                    {nl.mu_eff_muB !== undefined && nl.mu_eff_muB !== null && <Table.Tr><Table.Td>μ_eff = √(8C)</Table.Td><Table.Td ff="monospace">{nl.mu_eff_muB.toFixed(3)} μB <Text span size="xs" c="dimmed">({t('data.cgsMolar')})</Text></Table.Td></Table.Tr>}
                    <Table.Tr><Table.Td>R²</Table.Td><Table.Td ff="monospace">{nl.r2?.toFixed(6)} ({nl.n} {t('data.points')})</Table.Td></Table.Tr>
                  </Table.Tbody>
                </Table>
              )}
              {fit && (
                <Table mt="sm" fz="sm" verticalSpacing={2}>
                  <Table.Tbody>
                    <Table.Tr><Table.Td>{t('data.slope')}</Table.Td><Table.Td ff="monospace">{pm(fit.slope, fit.slope_err)}</Table.Td></Table.Tr>
                    <Table.Tr><Table.Td>{t('data.intercept')}</Table.Td><Table.Td ff="monospace">{pm(fit.intercept, fit.intercept_err)}</Table.Td></Table.Tr>
                    <Table.Tr><Table.Td>R²</Table.Td><Table.Td ff="monospace">{fit.r2?.toFixed(6)} ({fit.n} {t('data.points')})</Table.Td></Table.Tr>
                    {fit.theta !== undefined && <Table.Tr><Table.Td>θ (Curie-Weiss)</Table.Td><Table.Td ff="monospace">{pm(fit.theta, fit.theta_err)} {cols[plot.x]?.unit}</Table.Td></Table.Tr>}
                    {fit.curie_constant !== undefined && <Table.Tr><Table.Td>C</Table.Td><Table.Td ff="monospace">{pm(fit.curie_constant, fit.curie_constant_err)}</Table.Td></Table.Tr>}
                    {fit.activation_energy_eV !== undefined && <Table.Tr><Table.Td>Eₐ</Table.Td><Table.Td ff="monospace">{pm(fit.activation_energy_eV, fit.activation_energy_err_eV)} eV</Table.Td></Table.Tr>}
                  </Table.Tbody>
                </Table>
              )}
            </Paper>
            <Paper withBorder p="md">
              <Group justify="space-between" mb={4}>
                <Text fw={600}>{t('data.peaksTitle')}</Text>
                <Group gap={4}>
                  {peaks && <Button size="xs" variant="subtle" onClick={() => { setPeaks(null); setMarkers([]) }}>{t('data.clear')}</Button>}
                  <Button size="xs" onClick={runPeaks}>{t('data.findPeaks')}</Button>
                </Group>
              </Group>
              <Text size="xs" c="dimmed" mb="sm">{d.kind === 'xrd' ? t('data.peaksHelpXrd') : t('data.peaksHelp')}</Text>
              {peaks && (
                <Table fz="sm" verticalSpacing={2}>
                  <Table.Thead><Table.Tr><Table.Th>x</Table.Th><Table.Th>{t('data.height')}</Table.Th><Table.Th>FWHM</Table.Th>{d.kind === 'xrd' && <><Table.Th>d (Å)</Table.Th><Table.Th>D (nm)</Table.Th></>}</Table.Tr></Table.Thead>
                  <Table.Tbody>
                    {peaks.map((p) => (
                      <Table.Tr key={p.x}>
                        <Table.Td ff="monospace">{fmtNum(p.x)}</Table.Td><Table.Td ff="monospace">{fmtNum(p.y)}</Table.Td><Table.Td ff="monospace">{p.fwhm ? fmtNum(p.fwhm) : '—'}</Table.Td>
                        {d.kind === 'xrd' && <><Table.Td ff="monospace">{p.d_spacing_A ? p.d_spacing_A.toFixed(4) : '—'}</Table.Td><Table.Td ff="monospace">{p.scherrer_nm ? p.scherrer_nm.toFixed(1) : '—'}</Table.Td></>}
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              )}
              {peaks?.length === 0 && <Text size="sm" c="dimmed">{t('data.noPeaks')}</Text>}
            </Paper>
          </SimpleGrid>
        </>
      )}

      <SimpleGrid cols={{ base: 1, md: 2 }}>
        <Paper withBorder p="md">
          <Text fw={600} mb="xs">{t('data.metadata')}</Text>
          {Object.keys(d.meta).length === 0 && <Text size="sm" c="dimmed">—</Text>}
          <Table fz="sm" verticalSpacing={2}>
            <Table.Tbody>
              {Object.entries(d.meta).filter(([k]) => !['kpath_labels', 'read_notes', 'final_structure', 'site_moments', 'title'].includes(k)).map(([k, v]) => <Table.Tr key={k}><Table.Td c="dimmed" w="40%">{k}</Table.Td><Table.Td style={{ wordBreak: 'break-word' }}>{String(v)}</Table.Td></Table.Tr>)}
            </Table.Tbody>
          </Table>
        </Paper>
        <Paper withBorder p="md">
          <Tabs defaultValue="notes">
            <Tabs.List><Tabs.Tab value="notes">{t('data.notes')}</Tabs.Tab><Tabs.Tab value="cols">{t('data.columns')}</Tabs.Tab></Tabs.List>
            <Tabs.Panel value="notes" pt="sm">
              <Textarea autosize minRows={4} placeholder={t('data.notesPlaceholder')} value={notes ?? d.notes} readOnly={!d.can_edit}
                onChange={(e) => setNotes(e.currentTarget.value)} onBlur={() => notes !== null && notes !== d.notes && save({ notes })} />
            </Tabs.Panel>
            <Tabs.Panel value="cols" pt="sm">
              {cols.map((c, i) => <Text key={i} size="sm">{label(c)} <Text span c="dimmed" size="xs">· {c.n} {t('data.points')}</Text></Text>)}
            </Tabs.Panel>
          </Tabs>
        </Paper>
      </SimpleGrid>
      <DataLinks d={d} onChange={async (patch) => { await save(patch as never); qc.invalidateQueries({ queryKey: ['backlinks'] }) }} />
    </Stack>
  )
}

// ================================================================ band structure

const FAT_COLORS = ['var(--series-2)', 'var(--series-3)', 'var(--series-7)']

/** Number of band columns (after the k column); further columns are orbital weights (fat bands). */
const bandCols = (d: Dataset) => (typeof d.meta.bands === 'number' ? d.meta.bands * (typeof d.meta.spins === 'number' ? d.meta.spins : 1) : d.columns.length - 1)

/**
 * Energy window that shows every band with a margin; only very deep (semicore) or very high states are left out,
 * and only when the energies are already relative to E_F / the valence top.
 */
export function autoWindow(values: (number | null)[], relative: boolean): [number, number] {
  const v = values.filter((x): x is number => x !== null && Number.isFinite(x))
  if (!v.length) return [-1, 1]
  let a = Math.min(...v)
  let b = Math.max(...v)
  if (relative) {
    if (a < -20) a = -15
    if (b > 15) b = 10
  }
  const pad = (b - a) * 0.04 || 1
  return [a - pad, b + pad]
}

function BandsView({ d, onRef, canEdit }: { d: Dataset; onRef: (v: number | null) => void; canEdit: boolean }) {
  const { t } = useTranslation()
  const m = d.meta
  const saved = typeof m.e_ref_eV === 'number' ? m.e_ref_eV : null
  const [ref, setRef] = useState<number | ''>(saved ?? '')
  const [lo, setLo] = useState<number | ''>('')
  const [hi, setHi] = useState<number | ''>('')
  const [range, setRange] = useState<[number, number] | null>(null)
  const [dosId, setDosId] = useState<string | null>(null)
  const [dosHidden, setDosHidden] = useState<number[]>([])
  const doses = useQuery({ queryKey: ['datasets', '', 'dos'], queryFn: () => api<Dataset[]>('/data' + qs({ kind: 'dos' })) })
  const dos = useQuery({ queryKey: ['dataset', Number(dosId)], queryFn: () => api<Dataset>(`/data/${dosId}`), enabled: !!dosId })
  const has = typeof ref === 'number'
  const shift = has ? ref : 0
  const xs = d.data![0]
  const nbc = bandCols(d)
  const series: Series[] = d.columns.slice(1, 1 + nbc).map((c, i) => ({ name: c.name, xs, ys: d.data![i + 1].map((v) => (v === null ? null : v - shift)) }))
  const groups = Array.isArray(m.proj_groups) ? (m.proj_groups as unknown as string[]) : []
  const [proj, setProj] = useState<string[]>([])
  const fat = proj.map((g, k) => ({
    color: FAT_COLORS[k % FAT_COLORS.length],
    w: series.map((s) => {
      const i = d.columns.findIndex((c) => c.name === `peso ${g} · ${s.name}`)
      return i >= 0 ? d.data![i] : undefined
    }),
  }))
  const colors = series.map((s) => (proj.length ? 'var(--chart-axis)' : s.name.includes('↓') ? 'var(--series-2)' : 'var(--series-1)'))
  const ticks = (Array.isArray(m.kpath_labels) ? m.kpath_labels : []).map(([x, label]) => ({ x, label }))
  const num = (v: unknown) => (typeof v === 'number' ? v.toFixed(3) : String(v))
  // one energy window for bands and DOS, so the two charts share the vertical scale
  const auto = autoWindow(series.flatMap((s) => s.ys), has)
  const yDomain: [number, number] = [typeof lo === 'number' ? lo : auto[0], typeof hi === 'number' ? hi : auto[1]]
  if (!(yDomain[1] > yDomain[0])) [yDomain[0], yDomain[1]] = auto
  const dd = dos.data?.data ? dos.data : null
  const eCol = dd ? dd.columns.findIndex((c) => c.name === 'E') : -1
  const side: Series[] = dd && eCol >= 0
    ? dd.plot.y.filter((i) => i !== eCol && dd.columns[i].name !== 'E − E_F').map((i) => ({
      name: dd.columns[i].name, xs: dd.data![eCol].map((e) => (e === null ? null : e - shift)), ys: dd.data![i],
    }))
    : []
  return (
    <Paper withBorder p="md">
      <Group mb="sm" gap="sm" align="flex-end">
        <NumberInput label={t('data.eRef')} description={t('data.eRefHelp')} value={ref} onChange={(v) => setRef(v === '' ? '' : Number(v))} decimalScale={4} step={0.1} w={240} suffix=" eV" />
        {canEdit && ref !== (saved ?? '') && <Button size="xs" variant="light" onClick={() => onRef(has ? ref : null)}>{t('data.saveRef')}</Button>}
        <NumberInput label={t('data.eMin')} placeholder={`auto (${auto[0].toFixed(1)})`} value={lo} onChange={(v) => setLo(v === '' ? '' : Number(v))} w={130} step={1} />
        <NumberInput label={t('data.eMax')} placeholder={`auto (${auto[1].toFixed(1)})`} value={hi} onChange={(v) => setHi(v === '' ? '' : Number(v))} w={130} step={1} />
        {groups.length > 0 && (
          <MultiSelect label={t('data.fatBands')} placeholder={proj.length ? undefined : t('data.fatBandsPick')} data={groups} value={proj} onChange={setProj} maxValues={3} w={260} clearable />
        )}
        <Select label={t('data.dosSide')} placeholder={doses.data?.length ? t('data.dosSidePick') : t('data.dosSideNone')} disabled={!doses.data?.length} clearable w={260}
          data={(doses.data ?? []).filter((x) => !x.error).map((x) => ({ value: String(x.id), label: x.title }))} value={dosId} onChange={(v) => { setDosId(v); setDosHidden([]) }} />
        {range && <Button size="xs" variant="subtle" leftSection={<IconZoomReset size={14} />} onClick={() => setRange(null)}>{t('data.resetZoom')}</Button>}
      </Group>
      <div style={{ display: 'flex', gap: 4 }}>
        <div style={{ flex: 3, minWidth: 0 }}>
          <DataChart series={series} xLabel={t('data.kpath')} yLabel={has ? 'E − E_F (eV)' : 'E (eV)'} xTicks={ticks.length ? ticks : undefined}
            rules={has ? [{ y: 0, label: 'E_F' }] : []} colors={colors} legend={false} range={range} onRange={setRange} yDomain={yDomain} fat={fat} />
        </div>
        {side.length > 0 && (
          <div style={{ flex: 1, minWidth: 110 }}>
            <SideProfile series={side} yDomain={yDomain} xLabel={t('data.dosAxis')} rules={has ? [{ y: 0 }] : []} hidden={dosHidden} />
          </div>
        )}
      </div>
      {side.length > 1 && (
        <Group gap="md" mt={4} justify="flex-end">
          {side.map((s, i) => (
            <UnstyledButton key={i} onClick={() => setDosHidden((h) => (h.includes(i) ? h.filter((x) => x !== i) : [...h, i]))} style={{ opacity: dosHidden.includes(i) ? 0.35 : 1 }}>
              <Group gap={6} wrap="nowrap"><span style={{ width: 14, height: 3, borderRadius: 2, background: SERIES_VARS[i % 8], display: 'inline-block' }} /><Text size="xs">{s.name}</Text></Group>
            </UnstyledButton>
          ))}
        </Group>
      )}
      <Group gap="lg" mt="xs">
        {m.spins === 2 && !proj.length && <Text size="xs"><span style={{ color: 'var(--series-1)' }}>━</span> spin ↑ · <span style={{ color: 'var(--series-2)' }}>━</span> spin ↓</Text>}
        {proj.map((g, k) => <Text key={g} size="xs"><span style={{ color: FAT_COLORS[k % FAT_COLORS.length], fontSize: 16 }}>●</span> {g}</Text>)}
        {m.gap_eV !== undefined && <Text size="sm">{t('data.gap')}: <b>{num(m.gap_eV)} eV</b> ({said(String(m.gap_type))})</Text>}
        <Text size="xs" c="dimmed">{side.length ? t('data.dosSideHelp') : t('data.bandsHelp')}</Text>
      </Group>
      {m.spins === 1 && typeof m.gap_eV === 'number' && <EffectiveMass id={d.id} />}
    </Paper>
  )
}

interface MassRow { k: string; direction: string; mass: number; points: number; dk_max: number; bands: number[] }

/** Effective masses at the band edges, computed as soon as the page opens (semiconductors only). */
function EffectiveMass({ id }: { id: number }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['effective-mass', id], queryFn: () => api<{ holes: MassRow[]; electrons: MassRow[]; notes: string[] }>(`/data/${id}/effective-mass`) })
  if (!q.data) return null
  const { holes, electrons, notes } = q.data
  // several hole bands along the same direction: the lightest is the light hole, the others heavy
  const kind = (r: MassRow) => {
    const same = holes.filter((h) => h.k === r.k && h.direction === r.direction)
    if (same.length < 2) return t('data.hole')
    return r.mass === Math.min(...same.map((h) => h.mass)) ? t('data.lightHole') : t('data.heavyHole')
  }
  const rows = [...electrons.map((r) => ({ r, who: t('data.electron') })), ...holes.map((r) => ({ r, who: kind(r) }))]
  return (
    <div style={{ marginTop: 16 }}>
      <Text fw={600} mb={4}>{t('data.effMass')}</Text>
      {rows.length === 0 ? <Text size="sm" c="dimmed">{t('data.effMassNone')}</Text> : (
        <Table fz="sm" verticalSpacing={2} maw={720}>
          <Table.Thead><Table.Tr><Table.Th>{t('data.carrier')}</Table.Th><Table.Th>{t('data.extremum')}</Table.Th><Table.Th>{t('data.direction')}</Table.Th><Table.Th>m*/mₑ</Table.Th><Table.Th>{t('data.bandsCol')}</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {rows.map(({ r, who }, i) => (
              <Table.Tr key={i}>
                <Table.Td>{who}</Table.Td><Table.Td>{r.k}</Table.Td><Table.Td>{r.direction}</Table.Td>
                <Table.Td ff="monospace"><b>{r.mass.toFixed(3)}</b></Table.Td><Table.Td c="dimmed">{r.bands.join(', ')}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      {notes.map((n, i) => <Text key={i} size="xs" c="dimmed" mt={4}>• {n}</Text>)}
      <Text size="xs" c="dimmed" mt={4}>{t('data.effMassHelp')}</Text>
    </div>
  )
}

// ================================================================ overlay several datasets

export function Compare() {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  const ids = (params.get('ids') ?? '').split(',').map(Number).filter(Boolean)
  const results = useQueries({ queries: ids.map((id) => ({ queryKey: ['dataset', id], queryFn: () => api<Dataset>(`/data/${id}`) })) })
  const [range, setRange] = useState<[number, number] | null>(null)
  const [normalize, setNormalize] = useState(false)
  const [offset, setOffset] = useState<number | ''>(0)
  const [logY, setLogY] = useState(false)
  const [hidden, setHidden] = useState<number[]>([])
  const ds = results.map((r) => r.data).filter((d): d is Dataset => !!d && !!d.data)
  if (ds.length < ids.length) return null
  if (ds.every((d) => d.kind === 'bands')) return <BandsCompare ds={ds} />
  const series: Series[] = ds.map((d, k) => {
    const xs = d.data![d.plot.x]
    let ys = d.data![d.plot.y[0]]
    if (normalize) {
      const max = Math.max(...ys.filter((v): v is number => v !== null).map(Math.abs))
      ys = ys.map((v) => (v === null || !max ? v : v / max))
    }
    if (offset) ys = ys.map((v) => (v === null ? v : v + k * Number(offset)))
    return { name: d.title, xs, ys }
  })
  const first = ds[0]
  const xcol = first.columns[first.plot.x]
  const ycol = first.columns[first.plot.y[0]]
  const mixed = ds.some((d) => d.columns[d.plot.x]?.unit !== xcol?.unit)
  return (
    <Stack gap="md">
      <Breadcrumbs>
        <Anchor component={Link} to="/data" size="sm">{t('data.title')}</Anchor>
        <Text size="sm">{t('data.compare')}</Text>
      </Breadcrumbs>
      <Title order={2}>{t('data.compare')}</Title>
      {mixed && <Alert color="orange" variant="light">{t('data.mixedUnits')}</Alert>}
      <Paper withBorder p="md">
        <Group mb="sm" align="flex-end">
          <Switch label={t('data.normalize')} checked={normalize} onChange={(e) => setNormalize(e.currentTarget.checked)} />
          <NumberInput label={t('data.offset')} w={140} value={offset} onChange={(v) => setOffset(v === '' ? '' : Number(v))} step={normalize ? 0.5 : 100} />
          <Switch label="log y" checked={logY} onChange={(e) => setLogY(e.currentTarget.checked)} />
          {range && <Button size="xs" variant="subtle" onClick={() => setRange(null)}>{t('data.resetZoom')}</Button>}
        </Group>
        <DataChart series={series} xLabel={label(xcol)} yLabel={normalize ? t('data.normalized') : label(ycol)} logY={logY} range={range} onRange={setRange}
          hidden={hidden} onToggle={(i) => setHidden((h) => (h.includes(i) ? h.filter((x) => x !== i) : [...h, i]))} />
      </Paper>
    </Stack>
  )
}

// ================================================================ several band structures on one chart

type Tick = { x: number; label: string }
const kTicks = (d: Dataset): Tick[] => (Array.isArray(d.meta.kpath_labels) ? d.meta.kpath_labels : []).map(([x, label]) => ({ x, label }))

/** Map the k distance of one path onto another: piecewise between matching labels, otherwise a plain rescale. */
function alignK(xs: (number | null)[], own: Tick[], ref: Tick[]): { xs: (number | null)[]; matched: boolean } {
  const same = own.length === ref.length && own.length >= 2 && own.every((t, i) => t.label === ref[i].label)
  if (same) {
    return {
      matched: true,
      xs: xs.map((x) => {
        if (x === null) return null
        let i = own.findIndex((_, k) => k < own.length - 1 && x <= own[k + 1].x + 1e-9)
        if (i < 0) i = own.length - 2
        const span = own[i + 1].x - own[i].x
        return span > 0 ? ref[i].x + ((x - own[i].x) / span) * (ref[i + 1].x - ref[i].x) : ref[i].x
      }),
    }
  }
  const vals = xs.filter((v): v is number => v !== null)
  const a = Math.min(...vals)
  const b = Math.max(...vals)
  const ra = ref.length ? ref[0].x : a
  const rb = ref.length ? ref[ref.length - 1].x : b
  return { matched: false, xs: xs.map((x) => (x === null || b === a ? x : ra + ((x - a) / (b - a)) * (rb - ra))) }
}

function BandsCompare({ ds }: { ds: Dataset[] }) {
  const { t } = useTranslation()
  const [lo, setLo] = useState<number | ''>('')
  const [hi, setHi] = useState<number | ''>('')
  const [range, setRange] = useState<[number, number] | null>(null)
  const [off, setOff] = useState<number[]>([])
  const ref = kTicks(ds[0])
  const series: Series[] = []
  const colors: string[] = []
  const owner: number[] = []
  const mismatched: string[] = []
  const noRef: string[] = []
  ds.forEach((d, k) => {
    const e0 = typeof d.meta.e_ref_eV === 'number' ? d.meta.e_ref_eV : 0
    if (typeof d.meta.e_ref_eV !== 'number') noRef.push(d.title)
    const { xs, matched } = k === 0 ? { xs: d.data![0], matched: true } : alignK(d.data![0], kTicks(d), ref)
    if (!matched) mismatched.push(d.title)
    if (off.includes(k)) return
    d.columns.slice(1, 1 + bandCols(d)).forEach((c, i) => {
      series.push({ name: `${d.title} · ${c.name}`, xs, ys: d.data![i + 1].map((v) => (v === null ? null : v - e0)) })
      colors.push(SERIES_VARS[k % 8])
      owner.push(k)
    })
  })
  const auto = autoWindow(series.flatMap((s) => s.ys), noRef.length === 0)
  const yDomain: [number, number] = [typeof lo === 'number' ? lo : auto[0], typeof hi === 'number' ? hi : auto[1]]
  if (!(yDomain[1] > yDomain[0])) [yDomain[0], yDomain[1]] = auto
  const gap = (d: Dataset) => (typeof d.meta.gap_eV === 'number' ? `${d.meta.gap_eV.toFixed(3)} eV` : t('data.metal'))
  return (
    <Stack gap="md">
      <Breadcrumbs>
        <Anchor component={Link} to="/data" size="sm">{t('data.title')}</Anchor>
        <Text size="sm">{t('data.compareBands')}</Text>
      </Breadcrumbs>
      <Title order={2}>{t('data.compareBands')}</Title>
      {mismatched.length > 0 && <Alert color="orange" variant="light">{t('data.pathMismatch', { names: mismatched.join(', ') })}</Alert>}
      {noRef.length > 0 && <Alert color="orange" variant="light">{t('data.noEnergyRef', { names: noRef.join(', ') })}</Alert>}
      <Paper withBorder p="md">
        <Group mb="sm" gap="sm" align="flex-end">
          <NumberInput label={t('data.eMin')} placeholder={`auto (${auto[0].toFixed(1)})`} value={lo} onChange={(v) => setLo(v === '' ? '' : Number(v))} w={130} step={1} />
          <NumberInput label={t('data.eMax')} placeholder={`auto (${auto[1].toFixed(1)})`} value={hi} onChange={(v) => setHi(v === '' ? '' : Number(v))} w={130} step={1} />
          {range && <Button size="xs" variant="subtle" leftSection={<IconZoomReset size={14} />} onClick={() => setRange(null)}>{t('data.resetZoom')}</Button>}
        </Group>
        <Group gap="md" mb={6}>
          {ds.map((d, k) => (
            <UnstyledButton key={d.id} onClick={() => setOff((o) => (o.includes(k) ? o.filter((x) => x !== k) : [...o, k]))} style={{ opacity: off.includes(k) ? 0.35 : 1 }}>
              <Group gap={6} wrap="nowrap">
                <span style={{ width: 18, height: 0, borderTop: `3px ${k % 2 ? 'dashed' : 'solid'} ${SERIES_VARS[k % 8]}`, display: 'inline-block' }} />
                <Text size="sm">{d.title}</Text>
                <Text size="xs" c="dimmed">({t('data.gap')}: {gap(d)})</Text>
              </Group>
            </UnstyledButton>
          ))}
        </Group>
        <DataChart series={series} xLabel={t('data.kpath')} yLabel={noRef.length ? 'E (eV)' : 'E − E_F (eV)'} xTicks={ref.length ? ref : undefined}
          rules={noRef.length ? [] : [{ y: 0, label: 'E_F' }]} colors={colors} legend={false} range={range} onRange={setRange} yDomain={yDomain}
          dashed={owner.flatMap((k, i) => (k % 2 ? [i] : []))} />
        <Text size="xs" c="dimmed" mt={4}>{t('data.compareBandsHelp')}</Text>
      </Paper>
    </Stack>
  )
}

// ================================================================ relaxed structure → next calculation

function FinalStructure({ d }: { d: Dataset }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const m = d.meta
  const open = async () => {
    const r = await fetch(`/api/data/${d.id}/structure?fmt=poscar&download=false`, { credentials: 'include' })
    navigate('/tools', { state: { text: await r.text(), filename: 'POSCAR' } })
  }
  return (
    <Paper withBorder p="md">
      <Group justify="space-between" align="center">
        <div>
          <Group gap="xs">
            <Text fw={600}>{t('data.finalStructure')}</Text>
            <Badge color={m.converged ? 'teal' : 'orange'} variant="light">{m.converged ? t('data.relaxDone') : t('data.relaxNotDone')}</Badge>
          </Group>
          <Text size="sm" c="dimmed">
            {[t('data.steps', { count: Number(m.ionic_steps) }),
              typeof m.final_force_eV_A === 'number' && `${t('data.force')} ${m.final_force_eV_A} eV/Å`,
              typeof m.final_pressure_kbar === 'number' && `${t('data.pressure')} ${m.final_pressure_kbar} kbar`,
              typeof m.volume_change_pct === 'number' && m.volume_change_pct !== 0 && `${t('data.volumeChange')} ${m.volume_change_pct > 0 ? '+' : ''}${m.volume_change_pct}%`,
            ].filter(Boolean).join(' · ')}
          </Text>
        </div>
        <Group gap="xs">
          {(['poscar', 'cif', 'xyz'] as const).map((f) => (
            <Button key={f} size="xs" variant="default" component="a" href={`/api/data/${d.id}/structure?fmt=${f}`} leftSection={<IconDownload size={14} />}>{f === 'poscar' ? 'POSCAR' : f.toUpperCase()}</Button>
          ))}
          <Button size="xs" onClick={open}>{t('data.openInDft')}</Button>
        </Group>
      </Group>
    </Paper>
  )
}

// ================================================================ magnetic moment of each atom

interface SiteMoment { atom: number; label: string; moment: number; charge?: number; orbitals?: Record<string, number> }

function SiteMoments({ sites }: { sites: SiteMoment[] }) {
  const { t } = useTranslation()
  const max = Math.max(...sites.map((s) => Math.abs(s.moment)), 1e-9)
  const total = sites.reduce((a, s) => a + s.moment, 0)
  const orbs = sites[0]?.orbitals ? Object.keys(sites[0].orbitals) : []
  const order = total === 0 ? '' : Math.abs(total) < 0.1 * sites.reduce((a, s) => a + Math.abs(s.moment), 0) ? t('data.orderAfm') : sites.some((s) => s.moment * total < -0.05) ? t('data.orderFerri') : t('data.orderFm')
  return (
    <Paper withBorder p="md">
      <Group justify="space-between" mb="xs">
        <Text fw={600}>{t('data.siteMoments')}</Text>
        <Text size="sm" c="dimmed">{t('data.sumMoments')}: <b>{total.toFixed(3)} µB</b>{order && ` · ${order}`}</Text>
      </Group>
      <Table fz="sm" verticalSpacing={2}>
        <Table.Thead><Table.Tr>
          <Table.Th w={60}>#</Table.Th><Table.Th w={90}>{t('data.atom')}</Table.Th><Table.Th w={110}>m (µB)</Table.Th>
          {orbs.map((o) => <Table.Th key={o} w={70}>{o}</Table.Th>)}
          <Table.Th />
        </Table.Tr></Table.Thead>
        <Table.Tbody>
          {sites.map((s) => (
            <Table.Tr key={s.atom}>
              <Table.Td c="dimmed">{s.atom}</Table.Td><Table.Td>{s.label}</Table.Td>
              <Table.Td ff="monospace"><b>{s.moment > 0 ? '+' : ''}{s.moment.toFixed(3)}</b></Table.Td>
              {orbs.map((o) => <Table.Td key={o} ff="monospace" c="dimmed">{s.orbitals?.[o]?.toFixed(3)}</Table.Td>)}
              <Table.Td>
                <div style={{ position: 'relative', height: 10, background: 'var(--mantine-color-default-border)', borderRadius: 4, maxWidth: 260 }}>
                  <div style={{ position: 'absolute', top: 0, bottom: 0, left: s.moment >= 0 ? '50%' : `${50 - (Math.abs(s.moment) / max) * 50}%`,
                    width: `${(Math.abs(s.moment) / max) * 50}%`, background: s.moment >= 0 ? 'var(--series-1)' : 'var(--series-2)', borderRadius: 4 }} />
                </div>
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Paper>
  )
}

// ================================================================ phonon dispersion

const PH_UNITS: Record<string, number> = { 'cm⁻¹': 1, THz: 1 / 33.35640951981521, meV: 0.1239841984 }

function PhononView({ d }: { d: Dataset }) {
  const { t } = useTranslation()
  const [unit, setUnit] = useState('cm⁻¹')
  const [range, setRange] = useState<[number, number] | null>(null)
  const [dosId, setDosId] = useState<string | null>(null)
  const doses = useQuery({ queryKey: ['datasets', '', 'phonon_dos'], queryFn: () => api<Dataset[]>('/data' + qs({ kind: 'phonon_dos' })) })
  const dos = useQuery({ queryKey: ['dataset', Number(dosId)], queryFn: () => api<Dataset>(`/data/${dosId}`), enabled: !!dosId })
  const f = PH_UNITS[unit]
  const xs = d.data![0]
  const series: Series[] = d.columns.slice(1).map((c, i) => ({ name: c.name, xs, ys: d.data![i + 1].map((v) => (v === null ? null : v * f)) }))
  const all = series.flatMap((s) => s.ys).filter((v): v is number => v !== null)
  const lo = Math.min(0, ...all)
  const hi = Math.max(...all)
  const yDomain: [number, number] = [lo < -1e-9 ? lo - 0.05 * (hi - lo) : 0, hi + 0.06 * (hi - lo)]
  const dd = dos.data?.data ? dos.data : null
  const side: Series[] = dd ? [{ name: dd.columns[1].name, xs: dd.data![0].map((v) => (v === null ? null : v * f)), ys: dd.data![1] }] : []
  const m = d.meta
  return (
    <Paper withBorder p="md">
      <Group mb="sm" gap="sm" align="flex-end">
        <SegmentedControl data={Object.keys(PH_UNITS)} value={unit} onChange={setUnit} />
        <Select label={t('data.phDosSide')} placeholder={doses.data?.length ? t('data.dosSidePick') : t('data.phDosNone')} disabled={!doses.data?.length} clearable w={260}
          data={(doses.data ?? []).filter((x) => !x.error).map((x) => ({ value: String(x.id), label: x.title }))} value={dosId} onChange={setDosId} />
        {range && <Button size="xs" variant="subtle" leftSection={<IconZoomReset size={14} />} onClick={() => setRange(null)}>{t('data.resetZoom')}</Button>}
      </Group>
      <div style={{ display: 'flex', gap: 4 }}>
        <div style={{ flex: 3, minWidth: 0 }}>
          <DataChart series={series} xLabel={t('data.qpath')} yLabel={`ω (${unit})`} xTicks={kTicks(d).length ? kTicks(d) : undefined}
            rules={lo < -1e-9 ? [{ y: 0 }] : []} colors={series.map(() => 'var(--series-1)')} legend={false} range={range} onRange={setRange} yDomain={yDomain} />
        </div>
        {side.length > 0 && (
          <div style={{ flex: 1, minWidth: 110 }}>
            <SideProfile series={side} yDomain={yDomain} xLabel={t('data.dosAxis')} rules={[]} hidden={[]} />
          </div>
        )}
      </div>
      <Group gap="lg" mt="xs">
        <Text size="sm">{t('data.modes')}: <b>{String(m.modes)}</b></Text>
        {typeof m.max_freq_cm === 'number' && <Text size="sm">{t('data.maxFreq')}: <b>{(m.max_freq_cm * f).toFixed(unit === 'cm⁻¹' ? 1 : 2)} {unit}</b></Text>}
        {typeof m.min_freq_cm === 'number' && <Badge color="red" variant="light">{t('data.imaginary')}: {(m.min_freq_cm * f).toFixed(unit === 'cm⁻¹' ? 1 : 2)} {unit}</Badge>}
      </Group>
    </Paper>
  )
}

// ================================================================ Fermi surface

function FermiView({ d }: { d: Dataset }) {
  const { t } = useTranslation()
  const [level, setLevel] = useState<number | ''>('')
  const [applied, setApplied] = useState<number | null>(null)
  const q = useQuery({
    queryKey: ['fermi', d.id, applied],
    queryFn: () => api<FermiData>(`/data/${d.id}/fermi-surface` + (applied === null ? '' : qs({ level: String(applied) }))),
  })
  const bands = q.data ? Object.keys(q.data.surfaces) : []
  const [hidden, setHidden] = useState<string[]>([])
  const ef = typeof d.meta.fermi_eV === 'number' ? d.meta.fermi_eV : null
  return (
    <Paper withBorder p="md">
      <Group mb="sm" gap="sm" align="flex-end">
        <NumberInput label={t('data.fsLevel')} description={t('data.fsLevelHelp')} placeholder={ef === null ? '' : `E_F = ${ef.toFixed(4)}`}
          value={level} onChange={(v) => setLevel(v === '' ? '' : Number(v))} decimalScale={4} step={0.1} w={220} suffix=" eV" />
        <Button size="xs" variant="light" onClick={() => setApplied(level === '' ? null : level)}>{t('data.fsApply')}</Button>
        {bands.map((b, i) => (
          <Checkbox key={b} label={<Group gap={4}><span style={{ width: 12, height: 12, borderRadius: 3, background: FERMI_COLORS[i % FERMI_COLORS.length], display: 'inline-block' }} />{t('data.band')} {b}</Group>}
            checked={!hidden.includes(b)} onChange={() => setHidden((h) => (h.includes(b) ? h.filter((x) => x !== b) : [...h, b]))} />
        ))}
      </Group>
      {q.isLoading && <Loader size="sm" />}
      {q.error && <Alert color="orange">{(q.error as Error).message}</Alert>}
      {q.data && (bands.length ? (
        <Stack align="center" gap={4}>
          <FermiViewer data={q.data} shown={bands.filter((b) => !hidden.includes(b))} />
          <Text size="xs" c="dimmed">{t('tools.viewHelp')} {t('data.fsUnits')}</Text>
        </Stack>
      ) : <Alert color="gray">{t('data.fsNone')}</Alert>)}
    </Paper>
  )
}
