import { ActionIcon, Alert, Badge, Button, Group, Paper, Select, SimpleGrid, Stack, Table, Text, Title } from '@mantine/core'
import { IconFileUpload, IconX } from '@tabler/icons-react'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import DataChart, { type Series } from '../../components/DataChart'

interface Row {
  name: string
  ecut: number
  ecutrho: number | null
  k_points: number
  kmesh: string | null
  kdensity: number
  energy_eV: number
  atoms: number
  pressure_kbar: number | null
  dE_meV_atom: number
  dP_kbar: number | null
}
interface Serie { rows: Row[]; recommended: Row | null; by_energy: Row | null; by_pressure: Row | null; notes: string[] }
interface Result { ecut_unit: string; ecut: Serie | null; k: Serie | null; notes: string[]; tol_meV: number; tol_kbar: number }

export default function Convergence() {
  const { t } = useTranslation()
  const [files, setFiles] = useState<{ filename: string; text: string }[]>([])
  const [tolE, setTolE] = useState('1')
  const [tolP, setTolP] = useState('1')
  const [res, setRes] = useState<Result | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const input = useRef<HTMLInputElement>(null)

  const open = async (list: FileList | null) => {
    if (!list) return
    const read = await Promise.all([...list].map(async (f) => ({ filename: f.name, text: await f.text() })))
    setFiles((old) => [...old.filter((o) => !read.some((r) => r.filename === o.filename)), ...read])
  }
  useEffect(() => {
    if (files.length < 2) { setRes(null); setErr(null); return }
    const h = setTimeout(async () => {
      try {
        setRes(await api<Result>('/tools/convergence', { json: { files, tol_meV: Number(tolE), tol_kbar: Number(tolP) } }))
        setErr(null)
      } catch (e) {
        setRes(null)
        setErr((e as Error).message)
      }
    }, 300)
    return () => clearTimeout(h)
  }, [files, tolE, tolP])

  const kLabel = (r: Row) => r.kmesh ?? `${r.k_points} k`
  const unit = res?.ecut_unit ?? 'Ry'
  const summary = res && [
    res.ecut?.recommended && t('tools.convUseEcut', { v: res.ecut.recommended.ecut, unit }),
    res.k?.recommended && t('tools.convUseK', { v: kLabel(res.k.recommended) }),
  ].filter(Boolean).join(' · ')

  const card = (s: Serie, which: 'ecut' | 'k') => {
    const xs = s.rows.map((r) => (which === 'ecut' ? r.ecut : r.kdensity))
    const series: Series[] = [
      { name: '|ΔE|', xs, ys: s.rows.map((r) => Math.abs(r.dE_meV_atom)) },
      { name: '|ΔE| ', xs, ys: s.rows.map((r) => Math.abs(r.dE_meV_atom)) },
    ]
    const rec = s.recommended
    return (
      <Paper withBorder p="md">
        <Group justify="space-between" mb="xs">
          <Text fw={600}>{which === 'ecut' ? t('tools.convEcut', { unit }) : t('tools.convK')}</Text>
          {rec && <Badge color="teal" variant="light" size="lg" tt="none">{t('tools.convRecommended')}: {which === 'ecut' ? `${rec.ecut} ${unit}` : kLabel(rec)}</Badge>}
        </Group>
        <DataChart series={series} xLabel={which === 'ecut' ? `ecutwfc (${unit})` : t('tools.convKAxis')} yLabel={t('tools.convDeAxis')} logY
          range={null} onRange={() => {}} dots={[1]} colors={['var(--series-1)', 'var(--series-1)']} legend={false}
          rules={[{ y: Number(tolE), label: `${tolE} meV` }]} />
        <Table fz="xs" verticalSpacing={2} mt="xs">
          <Table.Thead><Table.Tr>
            <Table.Th>{which === 'ecut' ? `ecutwfc (${unit})` : t('tools.convMesh')}</Table.Th><Table.Th>{t('tools.convFile')}</Table.Th>
            <Table.Th>{t('tools.convDe')}</Table.Th><Table.Th>ΔP (kbar)</Table.Th>
          </Table.Tr></Table.Thead>
          <Table.Tbody>
            {s.rows.map((r) => {
              const okE = Math.abs(r.dE_meV_atom) < Number(tolE)
              const okP = r.dP_kbar === null || Math.abs(r.dP_kbar) < Number(tolP)
              return (
                <Table.Tr key={r.name} bg={rec && r.name === rec.name ? 'var(--mantine-color-teal-light)' : undefined}>
                  <Table.Td ff="monospace">{which === 'ecut' ? r.ecut : `${kLabel(r)}${r.kmesh ? ` · ${r.k_points} k` : ''}`}</Table.Td>
                  <Table.Td c="dimmed">{r.name}</Table.Td>
                  <Table.Td ff="monospace" c={okE ? undefined : 'orange'}>{r.dE_meV_atom.toFixed(2)}</Table.Td>
                  <Table.Td ff="monospace" c={okP ? undefined : 'orange'}>{r.dP_kbar === null ? '—' : r.dP_kbar.toFixed(2)}</Table.Td>
                </Table.Tr>
              )
            })}
          </Table.Tbody>
        </Table>
        {s.notes.map((n, i) => <Alert key={i} color="orange" variant="light" mt="xs" py={6}>{n}</Alert>)}
      </Paper>
    )
  }

  return (
    <Stack gap="lg">
      <div>
        <Title order={2}>{t('tools.convTitle')}</Title>
        <Text c="dimmed" size="sm">{t('tools.convSubtitle')}</Text>
      </div>
      <Paper withBorder p="md" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); open(e.dataTransfer.files) }}>
        <Group justify="space-between" mb="xs" align="flex-end">
          <Text fw={600}>{t('tools.eosFiles')}</Text>
          <Group gap="sm" align="flex-end">
            <Select size="xs" w={170} label={t('tools.convTolE')} data={['0.5', '1', '2', '5']} value={tolE} onChange={(v) => v && setTolE(v)} allowDeselect={false} />
            <Select size="xs" w={150} label={t('tools.convTolP')} data={['0.5', '1', '2', '5']} value={tolP} onChange={(v) => v && setTolP(v)} allowDeselect={false} />
            <Button size="xs" variant="light" leftSection={<IconFileUpload size={14} />} onClick={() => input.current?.click()}>{t('tools.openFiles')}</Button>
          </Group>
          <input ref={input} type="file" multiple hidden onChange={(e) => { open(e.currentTarget.files); e.currentTarget.value = '' }} />
        </Group>
        <Text size="xs" c="dimmed" mb="xs">{t('tools.convHelp')}</Text>
        {files.length === 0 ? (
          <Text size="sm" c="dimmed" ta="center" py="md" style={{ border: '1px dashed var(--mantine-color-default-border)', borderRadius: 8 }}>{t('tools.dropHere')}</Text>
        ) : (
          <Group gap={6}>
            {files.map((x) => (
              <Badge key={x.filename} variant="light" tt="none" rightSection={
                <ActionIcon size="xs" variant="transparent" aria-label={t('labs.remove')} onClick={() => setFiles((o) => o.filter((y) => y.filename !== x.filename))}><IconX size={12} /></ActionIcon>
              }>{x.filename}</Badge>
            ))}
            <Button size="compact-xs" variant="subtle" onClick={() => setFiles([])}>{t('data.clear')}</Button>
          </Group>
        )}
      </Paper>
      {err && <Alert color="orange" variant="light">{err}</Alert>}
      {summary && <Alert color="teal" variant="light"><Text fw={600}>{summary}</Text><Text size="xs">{t('tools.convSummaryHelp', { e: tolE, p: tolP })}</Text></Alert>}
      {res && [res.ecut, res.k].some((x) => x && !x.recommended) && <Alert color="orange" variant="light">{t('tools.convNotYet')}</Alert>}
      {res?.notes.map((n, i) => <Alert key={i} color="gray" variant="light">{n}</Alert>)}
      {res && (
        <SimpleGrid cols={{ base: 1, lg: res.ecut && res.k ? 2 : 1 }} spacing="lg">
          {res.ecut && card(res.ecut, 'ecut')}
          {res.k && card(res.k, 'k')}
        </SimpleGrid>
      )}
    </Stack>
  )
}
