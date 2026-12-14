import { ActionIcon, Alert, Badge, Button, Group, Paper, Select, SimpleGrid, Stack, Table, Text, Textarea, Title } from '@mantine/core'
import { IconFileUpload, IconX } from '@tabler/icons-react'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import DataChart, { type Series } from '../../components/DataChart'
import { fmtNum } from '../../components/SensorChart'

interface EosResult {
  V0_A3: number
  E0_eV: number
  B0_GPa: number
  B0_prime: number
  rms_meV: number
  atoms: number | null
  V0_per_atom_A3: number | null
  points: { label: string; V_A3: number; E_eV: number; residual_meV: number }[]
  curve: [number, number][]
  notes: string[]
  lattice?: { system: string; kind: string; variant: string; a: number; b: number; c: number }
  lattice_note?: string
}

// Si (PBE), 7 scf runs from 5.25 to 5.61 Å: V (Å³) and E (eV) per 2-atom cell
const EXAMPLE = `# V (Å³)   E (eV)
36.1758  -230.050223
37.4303  -230.143350
38.7135  -230.203781
40.0258  -230.234869
41.3673  -230.239675
42.7385  -230.220653
44.1396  -230.180575`

export default function Eos() {
  const { t } = useTranslation()
  const [files, setFiles] = useState<{ filename: string; text: string }[]>([])
  const [table, setTable] = useState('')
  const [vu, setVu] = useState<'A3' | 'bohr3'>('A3')
  const [eu, setEu] = useState<'eV' | 'Ry' | 'meV'>('eV')
  const [res, setRes] = useState<EosResult | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const input = useRef<HTMLInputElement>(null)

  const open = async (list: FileList | null) => {
    if (!list) return
    const read = await Promise.all([...list].map(async (f) => ({ filename: f.name, text: await f.text() })))
    setFiles((old) => [...old.filter((o) => !read.some((r) => r.filename === o.filename)), ...read])
  }

  // fit as soon as there is something to fit (debounced)
  useEffect(() => {
    if (!files.length && !table.trim()) { setRes(null); setErr(null); return }
    const h = setTimeout(async () => {
      try {
        setRes(await api<EosResult>('/tools/eos', { json: { files, table, volume_unit: vu, energy_unit: eu } }))
        setErr(null)
      } catch (e) {
        setRes(null)
        setErr((e as Error).message)
      }
    }, 400)
    return () => clearTimeout(h)
  }, [files, table, vu, eu])

  const series: Series[] = res
    ? [
      { name: t('tools.eosFit'), xs: res.curve.map((p) => p[0]), ys: res.curve.map((p) => p[1] - res.E0_eV) },
      { name: t('tools.eosPoints'), xs: res.points.map((p) => p.V_A3), ys: res.points.map((p) => p.E_eV - res.E0_eV) },
    ]
    : []
  const f = (v: number, d = 4) => v.toFixed(d)

  return (
    <Stack gap="lg">
      <div>
        <Title order={2}>{t('tools.eosTitle')}</Title>
        <Text c="dimmed" size="sm">{t('tools.eosSubtitle')}</Text>
      </div>
      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="lg">
        <Stack>
          <Paper withBorder p="md"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => { e.preventDefault(); open(e.dataTransfer.files) }}>
            <Group justify="space-between" mb="xs">
              <Text fw={600}>{t('tools.eosFiles')}</Text>
              <Button size="xs" variant="light" leftSection={<IconFileUpload size={14} />} onClick={() => input.current?.click()}>{t('tools.openFiles')}</Button>
              <input ref={input} type="file" multiple hidden onChange={(e) => { open(e.currentTarget.files); e.currentTarget.value = '' }} />
            </Group>
            <Text size="xs" c="dimmed" mb="xs">{t('tools.eosFilesHelp')}</Text>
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
          <Paper withBorder p="md">
            <Group justify="space-between" mb="xs">
              <Text fw={600}>{t('tools.eosTable')}</Text>
              <Button size="xs" variant="subtle" onClick={() => { setTable(EXAMPLE); setVu('A3'); setEu('eV') }}>{t('tools.example')}</Button>
            </Group>
            <Group grow mb="xs">
              <Select label={t('tools.volumeUnit')} data={[{ value: 'A3', label: 'Å³' }, { value: 'bohr3', label: 'bohr³ (a.u.)' }]} value={vu} onChange={(v) => v && setVu(v as typeof vu)} allowDeselect={false} />
              <Select label={t('tools.energyUnit')} data={['eV', 'Ry', 'meV']} value={eu} onChange={(v) => v && setEu(v as typeof eu)} allowDeselect={false} />
            </Group>
            <Textarea autosize minRows={6} maxRows={16} ff="monospace" placeholder={t('tools.eosTablePlaceholder')} value={table} onChange={(e) => setTable(e.currentTarget.value)} />
          </Paper>
        </Stack>

        <Stack>
          {err && <Alert color="orange" variant="light">{err}</Alert>}
          {!res && !err && <Alert color="gray" variant="light">{t('tools.eosEmpty')}</Alert>}
          {res && (
            <>
              <Paper withBorder p="md">
                <Text fw={600} mb="xs">{t('tools.eosResult')}</Text>
                <Table fz="sm" verticalSpacing={4}>
                  <Table.Tbody>
                    <Table.Tr><Table.Td>{t('tools.eosV0')}</Table.Td><Table.Td ff="monospace">{f(res.V0_A3)} Å³{res.V0_per_atom_A3 && <Text span c="dimmed" size="xs"> · {f(res.V0_per_atom_A3)} Å³/{t('tools.perAtom')}</Text>}</Table.Td></Table.Tr>
                    {res.lattice && (
                      <Table.Tr>
                        <Table.Td>{t('tools.eosLattice')}</Table.Td>
                        <Table.Td ff="monospace">
                          a = {f(res.lattice.a)} Å
                          {Math.abs(res.lattice.b - res.lattice.a) > 1e-4 && <> · b = {f(res.lattice.b)} Å</>}
                          {Math.abs(res.lattice.c - res.lattice.a) > 1e-4 && <> · c = {f(res.lattice.c)} Å</>}
                          <Text span c="dimmed" size="xs" ff="body"> ({res.lattice.variant}, {t('tools.conventional')})</Text>
                        </Table.Td>
                      </Table.Tr>
                    )}
                    <Table.Tr><Table.Td>{t('tools.eosB0')}</Table.Td><Table.Td ff="monospace"><b>{f(res.B0_GPa, 1)} GPa</b></Table.Td></Table.Tr>
                    <Table.Tr><Table.Td>B₀'</Table.Td><Table.Td ff="monospace">{f(res.B0_prime, 2)}</Table.Td></Table.Tr>
                    <Table.Tr><Table.Td>E₀</Table.Td><Table.Td ff="monospace">{f(res.E0_eV, 6)} eV</Table.Td></Table.Tr>
                    <Table.Tr><Table.Td>{t('tools.eosRms')}</Table.Td><Table.Td ff="monospace">{fmtNum(res.rms_meV)} meV ({res.points.length} {t('data.points')})</Table.Td></Table.Tr>
                  </Table.Tbody>
                </Table>
                {res.lattice_note && <Text size="xs" c="dimmed" mt={4}>{res.lattice_note}</Text>}
                {res.notes.map((n, i) => <Alert key={i} color="orange" variant="light" mt="xs" py={6}>{n}</Alert>)}
              </Paper>
              <Paper withBorder p="md">
                <DataChart series={series} xLabel="V (Å³)" yLabel="E − E₀ (eV)" range={null} onRange={() => {}} dots={[1]}
                  rules={[{ x: res.V0_A3, label: 'V₀' }]} />
                <Text size="xs" c="dimmed" mt={4}>{t('tools.eosHelp')}</Text>
              </Paper>
              <Paper withBorder p="md">
                <Table fz="xs" verticalSpacing={2}>
                  <Table.Thead><Table.Tr><Table.Th>{t('tools.eosSource')}</Table.Th><Table.Th>V (Å³)</Table.Th><Table.Th>E (eV)</Table.Th><Table.Th>{t('tools.eosResidual')}</Table.Th></Table.Tr></Table.Thead>
                  <Table.Tbody>
                    {res.points.map((p, i) => (
                      <Table.Tr key={i}><Table.Td>{p.label}</Table.Td><Table.Td ff="monospace">{f(p.V_A3)}</Table.Td><Table.Td ff="monospace">{f(p.E_eV, 6)}</Table.Td><Table.Td ff="monospace">{p.residual_meV.toFixed(3)} meV</Table.Td></Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </Paper>
            </>
          )}
        </Stack>
      </SimpleGrid>
    </Stack>
  )
}
