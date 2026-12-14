import { Alert, Anchor, Badge, Button, Code, Collapse, FileButton, Group, List, NumberInput, Paper, Progress, SegmentedControl, Select, SimpleGrid, Stack, Text, Textarea, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconDownload, IconFileUpload, IconPlayerPlay, IconPlayerStop } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../../api'

// Monte Carlo with specialised programs (RASPA3, VAMPIRE): generate the input, run here or on the cluster, read the result.

export interface McStatus { raspa: boolean; raspa_problem?: string; vampire: boolean; gases: Record<string, string> }
interface Job { id: string; kind: string; title: string; status: 'running' | 'done' | 'error' | 'cancelled'; error: string; datasets: number[]; done: number; total: number; elapsed: number; log: string }

export const useMcStatus = () => useQuery({ queryKey: ['mc-status'], queryFn: () => api<McStatus>('/tools/mc/status') })

async function download(path: string, body: unknown, name: string) {
  const r = await fetch('/api' + path, { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!r.ok) { notifications.show({ color: 'red', message: (await r.json().catch(() => ({}))).detail ?? r.statusText }); return }
  const url = URL.createObjectURL(await r.blob())
  Object.assign(document.createElement('a'), { href: url, download: name }).click()
  URL.revokeObjectURL(url)
}

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

function Jobs({ kind }: { kind: string }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({
    queryKey: ['jobs'],
    queryFn: () => api<Job[]>('/tools/jobs'),
    refetchInterval: (query) => ((query.state.data ?? []).some((j) => j.status === 'running') ? 2000 : false),
  })
  const [open, setOpen] = useState<string | null>(null)
  const list = (q.data ?? []).filter((j) => j.kind === kind)
  if (!list.length) return null
  return (
    <Paper withBorder p="md">
      <Text fw={600} mb="xs">{t('tools.mcx.jobs')}</Text>
      <Stack gap="sm">
        {list.map((j) => (
          <div key={j.id}>
            <Group justify="space-between" gap="xs">
              <Group gap="xs">
                <Badge color={{ running: 'blue', done: 'green', error: 'red', cancelled: 'gray' }[j.status]} variant="light">{t(`tools.mcx.st_${j.status}`)}</Badge>
                <Text size="sm">{j.title}</Text>
                <Text size="xs" c="dimmed">{j.done}/{j.total} · {mmss(j.elapsed)}</Text>
              </Group>
              <Group gap="xs">
                {j.datasets.map((d) => <Anchor key={d} component={Link} to={`/data/${d}`} size="sm">{t('tools.mcx.openResult')}</Anchor>)}
                <Anchor size="xs" c="dimmed" onClick={() => setOpen(open === j.id ? null : j.id)}>{t('tools.mcx.log')}</Anchor>
                {j.status === 'running' && (
                  <Button size="compact-xs" color="red" variant="light" leftSection={<IconPlayerStop size={12} />}
                    onClick={async () => { await api(`/tools/jobs/${j.id}/cancel`, { method: 'POST' }); qc.invalidateQueries({ queryKey: ['jobs'] }) }}>{t('tools.mcStop')}</Button>
                )}
              </Group>
            </Group>
            {j.status === 'running' && <Progress mt={4} value={(100 * j.done) / Math.max(j.total, 1)} animated />}
            {j.error && <Text size="xs" c="red" mt={2}>{j.error}</Text>}
            <Collapse expanded={open === j.id}><Code block mt={4} style={{ maxHeight: 220, overflow: 'auto', fontSize: 11 }}>{j.log || '—'}</Code></Collapse>
          </div>
        ))}
      </Stack>
    </Paper>
  )
}

function useRun(path: string) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const run = async (body: unknown) => {
    setBusy(true)
    try {
      await api(path, { json: body })
      qc.invalidateQueries({ queryKey: ['jobs'] })
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }
  return { run, busy }
}

// ---------------------------------------------------------------- RASPA3

interface RaspaPlan { formula: string; cells: number[]; atoms: number; charges: 'none' | 'cif' | 'qeq' | 'pseudo'; zeolite: boolean; notes: string[]; pressures: number[] }

export function RaspaPanel() {
  const { t } = useTranslation()
  const status = useMcStatus()
  const [text, setText] = useState('')
  const [filename, setFilename] = useState('')
  const [gas, setGas] = useState('methane')
  const [temperature, setTemperature] = useState(298)
  const [pressText, setPressText] = useState('0.1 0.5 1 2 5 10')
  const [quality, setQuality] = useState<'quick' | 'normal' | 'precise'>('normal')
  const [plan, setPlan] = useState<RaspaPlan | null>(null)
  const [err, setErr] = useState('')
  const pressures = pressText.split(/[\s;]+/).map((v) => Number(v.replace(',', '.'))).filter((v) => v > 0)
  const body = { text, filename, gas, temperature, pressures, quality }
  const { run, busy } = useRun('/tools/mc/raspa/run')
  useEffect(() => {
    if (text.trim().length < 10) { setPlan(null); setErr(''); return }
    const h = setTimeout(async () => {
      try { setPlan(await api<RaspaPlan>('/tools/mc/raspa/plan', { json: body })); setErr('') } catch (e) { setPlan(null); setErr((e as Error).message) }
    }, 400)
    return () => clearTimeout(h)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text, gas, temperature, pressText, quality])
  return (
    <Stack gap="lg">
      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="lg">
        <Paper withBorder p="md">
          <Stack gap="sm">
            <Group justify="space-between">
              <Text fw={600}>1. {t('tools.mcx.framework')}</Text>
              <FileButton onChange={async (f) => { if (f) { setText(await f.text()); setFilename(f.name) } }} accept=".cif">
                {(props) => <Button {...props} size="xs" variant="light" leftSection={<IconFileUpload size={14} />}>{t('tools.mcx.openCif')}</Button>}
              </FileButton>
            </Group>
            <Textarea autosize minRows={6} maxRows={10} placeholder={t('tools.mcx.cifPlaceholder')} value={text}
              onChange={(e) => { setText(e.currentTarget.value); setFilename('') }} styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)', fontSize: 11 } }} />
            {err && <Alert color="orange" py="xs">{err}</Alert>}
            {plan && (
              <Stack gap={4}>
                <Group gap="xs">
                  <Badge variant="light">{plan.formula}</Badge>
                  <Text size="sm">{t('tools.mcx.cells', { cells: plan.cells.join(' × '), atoms: plan.atoms })}</Text>
                </Group>
                <Text size="xs" c="dimmed">{plan.zeolite ? t('tools.mcx.ffZeolite') : t('tools.mcx.ffMof')} · {t(`tools.mcx.charges_${plan.charges}`)}</Text>
                {plan.notes.map((n, i) => <Alert key={i} color="yellow" variant="light" py={4}><Text size="xs">{n}</Text></Alert>)}
              </Stack>
            )}
          </Stack>
        </Paper>
        <Paper withBorder p="md">
          <Stack gap="sm">
            <Text fw={600}>2. {t('tools.mcx.conditions')}</Text>
            <SimpleGrid cols={2} spacing="xs">
              <Select label={t('tools.mcx.gas')} data={Object.entries(status.data?.gases ?? { methane: 'CH₄' }).map(([value, label]) => ({ value, label }))}
                value={gas} onChange={(v) => v && setGas(v)} allowDeselect={false} />
              <NumberInput label={t('tools.mcx.temperature')} suffix=" K" value={temperature} min={1} max={2000} onChange={(v) => setTemperature(Number(v) || 298)} />
            </SimpleGrid>
            <TextInput label={t('tools.mcx.pressures')} description={t('tools.mcx.pressuresHelp')} value={pressText} onChange={(e) => setPressText(e.currentTarget.value)} />
            <div>
              <Text size="sm" fw={500} mb={4}>{t('tools.mcx.quality')}</Text>
              <SegmentedControl fullWidth value={quality} onChange={(v) => setQuality(v as typeof quality)}
                data={[{ value: 'quick', label: t('tools.mcx.q_quick') }, { value: 'normal', label: t('tools.mcx.q_normal') }, { value: 'precise', label: t('tools.mcx.q_precise') }]} />
            </div>
            <Group grow>
              <Button variant="light" leftSection={<IconDownload size={16} />} disabled={!plan}
                onClick={() => download('/tools/mc/raspa/zip', body, `raspa_${gas}_${temperature}K.zip`)}>{t('tools.downloadZip')}</Button>
              <Button leftSection={<IconPlayerPlay size={16} />} disabled={!plan || !status.data?.raspa} loading={busy} onClick={() => run(body)}>{t('tools.mcx.runHere')}</Button>
            </Group>
            <Text size="xs" c="dimmed">{status.data?.raspa === false ? t(status.data.raspa_problem === 'opencl' ? 'tools.mcx.raspaOpencl' : 'tools.mcx.raspaMissing') : t('tools.mcx.raspaHelp')}</Text>
          </Stack>
        </Paper>
      </SimpleGrid>
      <Jobs kind="raspa" />
    </Stack>
  )
}

// ---------------------------------------------------------------- VAMPIRE

const PRESETS: Record<string, { crystal: string; a: number; J: number; moment: number }> = {
  // exchange per bond from the VAMPIRE tutorials (7.05e-21 J for Fe, 2.757e-21 J for Ni)
  Fe: { crystal: 'bcc', a: 2.87, J: 44.0, moment: 2.22 },
  Ni: { crystal: 'fcc', a: 3.524, J: 17.21, moment: 0.606 },
}

export function VampirePanel() {
  const { t } = useTranslation()
  const status = useMcStatus()
  const [o, setO] = useState({ name: 'Fe', crystal: 'bcc', a: 2.87, size: 3, J: 44.0, moment: 2.22, Ku: 0, tmin: 0, tmax: 1500, tstep: 50, equilibration: 2000, loops: 5000 })
  const set = (k: keyof typeof o) => (v: string | number) => setO((x) => ({ ...x, [k]: typeof x[k] === 'number' ? Number(v) || 0 : v }))
  const { run, busy } = useRun('/tools/mc/vampire/run')
  const num = (k: keyof typeof o, label: string, extra: object = {}) => <NumberInput size="xs" label={label} value={o[k] as number} onChange={set(k)} {...extra} />
  return (
    <Stack gap="lg">
      <Paper withBorder p="md">
        <Stack gap="sm">
          <Group justify="space-between">
            <Text fw={600}>{t('tools.mcx.material')}</Text>
            <Group gap={4}>
              <Text size="xs" c="dimmed">{t('tools.mcx.presets')}</Text>
              {Object.entries(PRESETS).map(([k, p]) => <Button key={k} size="compact-xs" variant="light" onClick={() => setO((x) => ({ ...x, name: k, ...p }))}>{k}</Button>)}
            </Group>
          </Group>
          <SimpleGrid cols={{ base: 2, sm: 4, lg: 6 }} spacing="xs">
            <TextInput size="xs" label={t('tools.mcx.name')} value={o.name} onChange={(e) => set('name')(e.currentTarget.value)} />
            <Select size="xs" label={t('tools.mcx.crystal')} data={['sc', 'bcc', 'fcc', 'hcp']} value={o.crystal} onChange={(v) => v && set('crystal')(v)} allowDeselect={false} />
            {num('a', t('tools.mcx.a'), { suffix: ' Å', decimalScale: 4, step: 0.01 })}
            {num('size', t('tools.mcx.size'), { suffix: ' nm', decimalScale: 2, step: 0.5, min: 0.5 })}
            {num('J', t('tools.mcx.J'), { suffix: ' meV', decimalScale: 3, step: 1 })}
            {num('moment', t('tools.mcx.moment'), { suffix: ' μB', decimalScale: 3, step: 0.1 })}
            {num('Ku', t('tools.mcx.Ku'), { suffix: ' meV', decimalScale: 4, step: 0.01 })}
            {num('tmin', t('tools.mcTmin'), { suffix: ' K', min: 0 })}
            {num('tmax', t('tools.mcTmax'), { suffix: ' K', min: 1 })}
            {num('tstep', t('tools.mcx.tstep'), { suffix: ' K', min: 1 })}
            {num('equilibration', t('tools.mcTherm'), { min: 10, step: 1000 })}
            {num('loops', t('tools.mcMeas'), { min: 10, step: 1000 })}
          </SimpleGrid>
          <Text size="xs" c="dimmed">{t('tools.mcx.jHelp')}</Text>
          <Group>
            <Button variant="light" leftSection={<IconDownload size={16} />} onClick={() => download('/tools/mc/vampire/zip', o, `vampire_${o.name}.zip`)}>{t('tools.downloadZip')}</Button>
            <Button leftSection={<IconPlayerPlay size={16} />} disabled={!status.data?.vampire} loading={busy} onClick={() => run(o)}>{t('tools.mcx.runHere')}</Button>
          </Group>
          {status.data?.vampire === false && (
            <Alert variant="light" py="xs">
              <Text size="xs">{t('tools.mcx.vampireMissing')}</Text>
              <List size="xs" mt={4}>
                <List.Item>{t('tools.mcx.vampireStep1')}</List.Item>
                <List.Item>{t('tools.mcx.vampireStep2')}</List.Item>
              </List>
            </Alert>
          )}
        </Stack>
      </Paper>
      <Jobs kind="vampire" />
    </Stack>
  )
}

export function McHeader({ title, subtitle }: { title: string; subtitle: string }) {
  return (
    <div>
      <Title order={2}>{title}</Title>
      <Text c="dimmed" size="sm">{subtitle}</Text>
    </div>
  )
}
