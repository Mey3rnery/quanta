import {
  Alert,
  Badge,
  Button,
  Code,
  CopyButton,
  Group,
  NumberInput,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Slider,
  Stack,
  Switch,
  Table,
  Tabs,
  Text,
  Textarea,
  TextInput,
  Title,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconAtom, IconCopy, IconDownload, IconFileUpload } from '@tabler/icons-react'
import { useEffect, useRef, useState } from 'react'
import { BzViewer, CrystalViewer, type BzView, type CrystalView } from '../../components/Viewer3D'
import { useTranslation } from 'react-i18next'
import { useLocation } from 'react-router-dom'
import { api } from '../../api'
import { Formula } from '../inventory/Inventory'

interface Struct {
  name: string
  formula: string
  natoms: number
  elements: string[]
  abc: number[]
  angles: number[]
  volume: number
  species: string[]
  notes: string[]
  suggest?: { magnetic: string[]; hubbard: Record<string, string>; kgrid: Record<string, number[]>; kgrid_primitive?: Record<string, number[]> }
  symmetry?: Symmetry | null
  view?: { crystal: CrystalView; bz?: BzView }
}
interface Symmetry {
  system: string
  lattice: string
  variant: string
  name: string
  point_group_order: number
  conventional: { abc: number[]; angles: number[] }
  primitive: { natoms: number; volume: number }
  points: Record<string, number[]>
  path: string[][]
  path_text: string
}
interface Generated { structure: Struct; kgrid: number[]; files: Record<string, string>; notes: string[]; run: string }

const EXAMPLE = `data_NiO
_chemical_formula_sum 'Ni O'
_cell_length_a 4.177
_cell_length_b 4.177
_cell_length_c 4.177
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_symmetry_space_group_name_H-M 'F m -3 m'
loop_
_symmetry_equiv_pos_as_xyz
x,y,z
x,y+1/2,z+1/2
x+1/2,y,z+1/2
x+1/2,y+1/2,z
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
Ni1 Ni 0 0 0
O1 O 0.5 0.5 0.5
`

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }))
  const a = Object.assign(document.createElement('a'), { href: url, download: name })
  a.click()
  URL.revokeObjectURL(url)
}

export default function DftInput() {
  const { t } = useTranslation()
  // a structure handed over by another page (e.g. the relaxed one from a vc-relax output)
  const handed = useLocation().state as { text?: string; filename?: string } | null
  const [text, setText] = useState(handed?.text ?? '')
  const [filename, setFilename] = useState(handed?.filename ?? '')
  const [st, setSt] = useState<Struct | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [o, setO] = useState({
    code: 'qe', calculation: 'scf', functional: 'PBE', ecutwfc: 50 as number | '', k_spacing: 0.25, metal: false, spin: false,
    magmom: {} as Record<string, number>, hubbard_u: {} as Record<string, number>, prefix: 'calc', pseudo_dir: './pseudo',
    pseudo: {} as Record<string, string>, vdw: 'none', soc: false, primitive: true, nbnd: '' as number | '', path_points: 100,
  })
  const [out, setOut] = useState<Generated | null>(null)
  const [series, setSeries] = useState<'none' | 'ecut' | 'kpoints'>('none')
  const [seriesText, setSeriesText] = useState('')
  const [useSlurm, setUseSlurm] = useState(false)
  const [slurm, setSlurm] = useState({ partition: '', account: '', nodes: 1, ntasks_per_node: 16, time: '24:00:00', modules: '', binary: '' })
  const input = useRef<HTMLInputElement>(null)
  const set = (k: keyof typeof o, v: unknown) => setO((x) => ({ ...x, [k]: v }))

  // read the structure whenever the text changes (debounced)
  useEffect(() => {
    if (text.trim().length < 10) { setSt(null); return }
    const h = setTimeout(async () => {
      try {
        const s = await api<Struct>('/tools/structure', { json: { text, filename } })
        setSt(s)
        setErr(null)
        setO((x) => ({ ...x, prefix: s.formula.replace(/[^A-Za-z0-9]/g, '') || 'calc', spin: x.spin || (s.suggest?.magnetic.length ?? 0) > 0 }))
      } catch (e) {
        setSt(null)
        setErr((e as Error).message)
      }
    }, 400)
    return () => clearTimeout(h)
  }, [text, filename])

  const body = () => ({
    text, filename, ...o, ecutwfc: o.ecutwfc || 50, nbnd: o.nbnd === '' ? null : o.nbnd,
    series: o.calculation === 'scf' ? series : 'none',
    series_values: seriesText.split(/[\s;]+/).map((v) => Number(v.replace(',', '.'))).filter((v) => v > 0),
    slurm: useSlurm ? slurm : null,
  })
  const zip = async () => {
    const r = await fetch('/api/tools/generate/zip', { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body()) })
    if (!r.ok) { notifications.show({ color: 'red', message: (await r.json().catch(() => ({}))).detail ?? r.statusText }); return }
    const url = URL.createObjectURL(await r.blob())
    Object.assign(document.createElement('a'), { href: url, download: `${o.prefix}.zip` }).click()
    URL.revokeObjectURL(url)
  }
  const generate = async () => {
    try {
      setOut(await api<Generated>('/tools/generate', { json: body() }))
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  const sym = st?.symmetry
  const usePrim = o.primitive && !!sym && sym.primitive.natoms < (st?.natoms ?? 0)
  const kg = usePrim ? st?.suggest?.kgrid_primitive : st?.suggest?.kgrid
  const grid = out?.kgrid ?? (kg ? kg[String(o.k_spacing)] : null)

  return (
    <Stack gap="lg">
      <div>
        <Title order={2}>{t('tools.dftTitle')}</Title>
        <Text c="dimmed" size="sm">{t('tools.dftSubtitle')}</Text>
      </div>
      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="lg">
        <Stack>
          <Paper withBorder p="md">
            <Group justify="space-between" mb="xs">
              <Text fw={600}>1. {t('tools.structure')}</Text>
              <Group gap="xs">
                <Button size="xs" variant="subtle" onClick={() => { setText(EXAMPLE); setFilename('Fe3O4.cif') }}>{t('tools.example')}</Button>
                <Button size="xs" variant="light" leftSection={<IconFileUpload size={14} />} onClick={() => input.current?.click()}>{t('tools.openFile')}</Button>
              </Group>
            </Group>
            <Textarea autosize minRows={8} maxRows={16} styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)', fontSize: 12 } }}
              placeholder={t('tools.pastePlaceholder')} value={text} onChange={(e) => { setText(e.currentTarget.value); setFilename('') }} />
            <input ref={input} type="file" hidden accept=".cif,.vasp,.xyz,POSCAR,CONTCAR,.poscar,.txt" onChange={async (e) => {
              const f = e.currentTarget.files?.[0]
              if (f) { setFilename(f.name); setText(await f.text()) }
              e.currentTarget.value = ''
            }} />
            {err && <Alert color="orange" mt="xs">{err}</Alert>}
            {st && (
              <Stack gap={4} mt="sm">
                <Group gap="xs">
                  <Badge size="lg" variant="light"><Formula f={st.formula} /></Badge>
                  <Text size="sm">{t('tools.atoms', { count: st.natoms })} · V = {st.volume.toFixed(2)} Å³</Text>
                </Group>
                <Text size="xs" c="dimmed" ff="monospace">
                  a, b, c = {st.abc.map((x) => x.toFixed(4)).join(', ')} Å · α, β, γ = {st.angles.map((x) => x.toFixed(2)).join(', ')}°
                </Text>
                {st.notes.map((n) => <Text key={n} size="xs" c="orange">{n}</Text>)}
                {st.view && (
                  <SimpleGrid cols={st.view.bz ? 2 : 1} spacing="xs" mt={4}>
                    <Stack gap={0} align="center"><CrystalViewer v={st.view.crystal} /><Text size="xs" c="dimmed">{t('tools.viewCell')}</Text></Stack>
                    {st.view.bz && <Stack gap={0} align="center"><BzViewer v={st.view.bz} /><Text size="xs" c="dimmed">{t('tools.viewBz')}</Text></Stack>}
                  </SimpleGrid>
                )}
                {st.view && <Text size="xs" c="dimmed" ta="center">{t('tools.viewHelp')}</Text>}
                {sym && (
                  <Paper bg="var(--mantine-color-default-hover)" p="xs" mt={4}>
                    <Group gap="xs">
                      <Text size="sm" fw={600}>{t('tools.lattice')}:</Text>
                      <Text size="sm">{sym.name}</Text>
                      <Badge variant="outline" size="sm">{sym.variant}</Badge>
                      <Text size="xs" c="dimmed">{sym.point_group_order} {t('tools.pointGroup')} · {t('tools.atoms', { count: sym.primitive.natoms })} {t('tools.inPrimitive')}</Text>
                    </Group>
                    <Text size="xs" mt={2}><b>{t('tools.path')}:</b> <Text span ff="monospace" size="xs">{sym.path_text}</Text></Text>
                  </Paper>
                )}
              </Stack>
            )}
          </Paper>

          <Paper withBorder p="md">
            <Text fw={600} mb="sm">2. {t('tools.calculation')}</Text>
            <Stack gap="sm">
              <SegmentedControl value={o.code} onChange={(v) => set('code', v)} data={[{ value: 'qe', label: 'Quantum ESPRESSO' }, { value: 'vasp', label: 'VASP' }]} />
              <SimpleGrid cols={{ base: 1, sm: 3 }}>
                <Select label={t('tools.type')} data={['scf', 'relax', 'vc-relax', 'nscf', 'bands'].map((v) => ({ value: v, label: t(`tools.calc.${v}`) }))} value={o.calculation} onChange={(v) => set('calculation', v)} allowDeselect={false} />
                <Select label={t('tools.functional')} data={['PBE', 'PBEsol', 'LDA']} value={o.functional} onChange={(v) => set('functional', v)} allowDeselect={false} />
                <NumberInput label={t('tools.ecut')} description={o.code === 'vasp' ? t('tools.ecutVasp') : undefined} value={o.ecutwfc} onChange={(v) => set('ecutwfc', v === '' ? '' : Number(v))} min={10} max={300} suffix=" Ry" />
              </SimpleGrid>
              <div>
                <Group justify="space-between">
                  <Text size="sm" fw={500}>{t('tools.kspacing')}</Text>
                  <Text size="sm" ff="monospace">{o.k_spacing} Å⁻¹ {grid && `→ ${grid.join(' × ')}`}</Text>
                </Group>
                <Slider min={0.1} max={0.5} step={0.05} value={o.k_spacing} onChange={(v) => set('k_spacing', Math.round(v * 100) / 100)}
                  marks={[{ value: 0.15, label: t('tools.fine') }, { value: 0.3, label: t('tools.medium') }, { value: 0.45, label: t('tools.coarse') }]} mb="lg" />
              </div>
              <Group>
                <Switch label={t('tools.metal')} checked={o.metal} onChange={(e) => set('metal', e.currentTarget.checked)} />
                <Switch label={t('tools.spin')} checked={o.spin} onChange={(e) => set('spin', e.currentTarget.checked)} />
                <Switch label={t('tools.soc')} checked={o.soc} onChange={(e) => set('soc', e.currentTarget.checked)} />
                <Switch label="vdW (D3)" checked={o.vdw === 'd3'} onChange={(e) => set('vdw', e.currentTarget.checked ? 'd3' : 'none')} />
              </Group>
              {sym && sym.primitive.natoms < (st?.natoms ?? 0) && (
                <Switch label={t('tools.primitive')} description={t('tools.primitiveHelp')} checked={o.primitive} onChange={(e) => set('primitive', e.currentTarget.checked)} />
              )}
              {(o.calculation === 'bands' || o.calculation === 'nscf') && (
                <SimpleGrid cols={2}>
                  {o.calculation === 'bands' && <NumberInput label={t('tools.pathPoints')} value={o.path_points} onChange={(v) => set('path_points', Number(v) || 100)} min={10} max={2000} step={20} />}
                  {o.code === 'qe' && <NumberInput label={t('tools.nbnd')} description={t('tools.nbndHelp')} value={o.nbnd} onChange={(v) => set('nbnd', v === '' ? '' : Number(v))} min={1} max={10000} />}
                </SimpleGrid>
              )}
              {st && (o.spin || Object.keys(st.suggest?.hubbard ?? {}).length > 0) && (
                <Table fz="sm" verticalSpacing={4}>
                  <Table.Thead><Table.Tr><Table.Th>{t('tools.element')}</Table.Th>{o.spin && <Table.Th>{o.code === 'qe' ? t('tools.startMag') : 'MAGMOM (µB)'}</Table.Th>}<Table.Th>U (eV)</Table.Th>{o.code === 'qe' && <Table.Th>{t('tools.pseudo')}</Table.Th>}</Table.Tr></Table.Thead>
                  <Table.Tbody>
                    {st.elements.map((el) => (
                      <Table.Tr key={el}>
                        <Table.Td fw={600}>{el}{st.suggest?.hubbard[el] && <Text span size="xs" c="dimmed"> ({st.suggest.hubbard[el]})</Text>}</Table.Td>
                        {o.spin && <Table.Td><NumberInput size="xs" w={90} step={0.1} value={o.magmom[el] ?? (st.suggest?.magnetic.includes(el) ? 0.5 : 0)} onChange={(v) => set('magmom', { ...o.magmom, [el]: Number(v) || 0 })} /></Table.Td>}
                        <Table.Td>{st.suggest?.hubbard[el] ? <NumberInput size="xs" w={90} step={0.5} min={0} value={o.hubbard_u[el] ?? 0} onChange={(v) => set('hubbard_u', { ...o.hubbard_u, [el]: Number(v) || 0 })} /> : <Text size="xs" c="dimmed">—</Text>}</Table.Td>
                        {o.code === 'qe' && <Table.Td><TextInput size="xs" placeholder={`${el}.pbe-…UPF`} value={o.pseudo[el] ?? ''} onChange={(e) => set('pseudo', { ...o.pseudo, [el]: e.currentTarget.value.trim() })} /></Table.Td>}
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              )}
              {o.code === 'qe' && (
                <SimpleGrid cols={2}>
                  <TextInput label="prefix" value={o.prefix} onChange={(e) => set('prefix', e.currentTarget.value.replace(/[^A-Za-z0-9_.-]/g, ''))} />
                  <TextInput label="pseudo_dir" value={o.pseudo_dir} onChange={(e) => set('pseudo_dir', e.currentTarget.value)} />
                </SimpleGrid>
              )}
              {o.calculation === 'scf' && (
                <Stack gap={4}>
                  <SegmentedControl size="xs" value={series} onChange={(v) => { setSeries(v as typeof series); setSeriesText('') }} data={[
                    { value: 'none', label: t('tools.seriesNone') }, { value: 'ecut', label: t('tools.seriesEcut') }, { value: 'kpoints', label: t('tools.seriesK') }]} />
                  {series !== 'none' && (
                    <TextInput size="xs" label={series === 'ecut' ? t('tools.seriesEcutValues', { unit: o.code === 'qe' ? 'Ry' : 'eV' }) : t('tools.seriesKValues')}
                      placeholder={series === 'ecut' ? (o.code === 'qe' ? '25 30 35 40 50 60 70 80' : '300 350 400 450 500 550 600 700') : '0.5 0.4 0.3 0.25 0.2 0.15 0.12'}
                      description={t('tools.seriesHelp')} value={seriesText} onChange={(e) => setSeriesText(e.currentTarget.value)} />
                  )}
                </Stack>
              )}
              <Switch label={t('tools.slurm')} description={t('tools.slurmHelp')} checked={useSlurm} onChange={(e) => setUseSlurm(e.currentTarget.checked)} />
              {useSlurm && (
                <SimpleGrid cols={{ base: 2, sm: 3 }} spacing="xs">
                  <TextInput size="xs" label={t('tools.partition')} placeholder="cpu" value={slurm.partition} onChange={(e) => setSlurm({ ...slurm, partition: e.currentTarget.value.replace(/[^A-Za-z0-9_,.-]/g, '') })} />
                  <TextInput size="xs" label={t('tools.account')} value={slurm.account} onChange={(e) => setSlurm({ ...slurm, account: e.currentTarget.value.replace(/[^A-Za-z0-9_.-]/g, '') })} />
                  <TextInput size="xs" label={t('tools.walltime')} value={slurm.time} onChange={(e) => setSlurm({ ...slurm, time: e.currentTarget.value })} />
                  <NumberInput size="xs" label={t('tools.nodes')} value={slurm.nodes} min={1} max={1000} onChange={(v) => setSlurm({ ...slurm, nodes: Number(v) || 1 })} />
                  <NumberInput size="xs" label={t('tools.tasks')} value={slurm.ntasks_per_node} min={1} max={1024} onChange={(v) => setSlurm({ ...slurm, ntasks_per_node: Number(v) || 1 })} />
                  <TextInput size="xs" label={t('tools.binary')} placeholder={o.code === 'qe' ? 'pw.x' : 'vasp_std'} value={slurm.binary} onChange={(e) => setSlurm({ ...slurm, binary: e.currentTarget.value })} />
                  <Textarea size="xs" label={t('tools.modules')} placeholder={'quantum-espresso/7.2\nsource /opt/intel/oneapi/setvars.sh'} autosize minRows={2} style={{ gridColumn: '1 / -1' }}
                    value={slurm.modules} onChange={(e) => setSlurm({ ...slurm, modules: e.currentTarget.value })} />
                </SimpleGrid>
              )}
              <Group grow>
                <Button leftSection={<IconAtom size={16} />} onClick={generate} disabled={!st}>{t('tools.generate')}</Button>
                <Button variant="light" leftSection={<IconDownload size={16} />} onClick={zip} disabled={!st}>{t('tools.downloadZip')}</Button>
              </Group>
            </Stack>
          </Paper>
        </Stack>

        <Paper withBorder p="md">
          <Text fw={600} mb="xs">3. {t('tools.files')}</Text>
          {!out && <Text size="sm" c="dimmed">{t('tools.filesHelp')}</Text>}
          {out && (
            <Stack>
              <Tabs defaultValue={Object.keys(out.files)[0]} key={Object.keys(out.files).join()}>
                <Tabs.List>{Object.keys(out.files).map((n) => <Tabs.Tab key={n} value={n} ff="monospace">{n}</Tabs.Tab>)}</Tabs.List>
                {Object.entries(out.files).map(([n, body]) => (
                  <Tabs.Panel key={n} value={n} pt="sm">
                    <Group justify="flex-end" gap="xs" mb={4}>
                      <CopyButton value={body}>{({ copied, copy }) => <Button size="compact-xs" variant="default" leftSection={<IconCopy size={12} />} onClick={copy}>{copied ? t('tools.copied') : t('tools.copy')}</Button>}</CopyButton>
                      <Button size="compact-xs" variant="default" leftSection={<IconDownload size={12} />} onClick={() => download(n, body)}>{t('tools.download')}</Button>
                    </Group>
                    <Code block style={{ maxHeight: 520, overflow: 'auto', fontSize: 12 }}>{body}</Code>
                  </Tabs.Panel>
                ))}
              </Tabs>
              <div>
                <Text size="sm" fw={500}>{t('tools.howToRun')}</Text>
                <Code block>{out.run}</Code>
              </div>
              {out.notes.map((n) => <Alert key={n} color="blue" variant="light" styles={{ message: { whiteSpace: 'pre-wrap', fontFamily: n.startsWith('#') ? 'var(--mantine-font-family-monospace)' : undefined, fontSize: 13 } }}>{n}</Alert>)}
              <Text size="xs" c="dimmed">{t('tools.disclaimer')}</Text>
            </Stack>
          )}
        </Paper>
      </SimpleGrid>
    </Stack>
  )
}
