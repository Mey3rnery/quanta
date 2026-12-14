import {
  Alert,
  Anchor,
  Badge,
  Breadcrumbs,
  Button,
  Checkbox,
  Grid,
  Group,
  Menu,
  Modal,
  NumberInput,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Table,
  Text,
  Textarea,
  TextInput,
  ThemeIcon,
  Title,
  Tooltip,
} from '@mantine/core'
import { DateInput } from '@mantine/dates'
import { useDebouncedValue, useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import {
  IconShoppingCart,
  IconFileSpreadsheet,
  IconAlertTriangle,
  IconBomb,
  IconBottle,
  IconCamera,
  IconCircleDot,
  IconDownload,
  IconDroplet,
  IconExclamationMark,
  IconFileTypePdf,
  IconFlame,
  IconHeartbeat,
  IconMinus,
  IconPencil,
  IconPlus,
  IconScale,
  IconPrinter,
  IconQrcode,
  IconSearch,
  IconSkull,
  IconTree,
  IconUpload,
  IconX,
} from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import QRCode from 'qrcode'
import { scanQr } from '../../components/scan'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Backlinks, NewEntryButton, type RefHit, RefSelect } from '../../components/links'
import { api, qs } from '../../api'
import ImportSheet from './ImportSheet'
import SampleTree from './SampleTree'
import Read from '../instruments/Read'
import { type Bottle, WastePanel } from './Waste'
import { useLabs } from '../../components/common'
import { said } from '../../said'
import i18n, { fmtSize } from '../../i18n'

export interface InvItem {
  id: number
  project_id: number | null
  lab_id: number
  lab_code: string
  code: string
  kind: Kind
  name: string
  cas: string
  formula: string
  molar_mass: number | null
  supplier: string
  catalog_number: string
  lot: string
  purity: string
  quantity: number
  unit: string
  min_quantity: number | null
  expiry_date: string | null
  opened_on: string | null
  location_id: number | null
  location: string
  owner: { id: number; name: string } | null
  hazards: string[]
  hazard_statements: string
  controlled: boolean
  parent: { id: number; code: string; name: string } | null
  also_from: { id: number; code: string; name: string }[]
  notes: string
  status: 'active' | 'empty' | 'disposed'
  alerts: ('low' | 'expiring' | 'expired' | 'leak_test_soon' | 'leak_test_overdue')[]
  files: { id: number; kind: string; filename: string; size: number }[]
  extra: Record<string, string | number | boolean>
  activity: { bq: number; value: number; unit: string; fraction: number; half_life_s: number } | null
}
interface Loc {
  id: number
  lab_id: number
  name: string
  kind: string
  parent_id: number | null
  path: string
}

const GHS_ICON = {
  GHS01: IconBomb, GHS02: IconFlame, GHS03: IconCircleDot, GHS04: IconBottle, GHS05: IconDroplet,
  GHS06: IconSkull, GHS07: IconExclamationMark, GHS08: IconHeartbeat, GHS09: IconTree,
} as const
type Kind = 'chemical' | 'material' | 'radioactive' | 'consumable' | 'sample' | 'part' | 'software' | 'waste'
const KINDS: Kind[] = ['chemical', 'material', 'radioactive', 'consumable', 'sample', 'part', 'software', 'waste']
const ALERT_COLOR: Record<string, string> = { low: 'orange', expiring: 'yellow', expired: 'red', leak_test_soon: 'yellow', leak_test_overdue: 'red' }
const MATERIAL_FORMS = ['powder', 'ingot', 'foil', 'wire', 'pellet', 'target', 'crystal', 'substrate', 'film', 'evaporation']
const ACTIVITY_UNITS = ['Bq', 'kBq', 'MBq', 'GBq', 'µCi', 'mCi', 'Ci']

function fmtHalfLife(s: number) {
  const y = s / (365.25 * 86400)
  if (y >= 1) return `${y >= 1e4 ? y.toExponential(3) : Number(y.toPrecision(5))} a`
  const d = s / 86400
  if (d >= 1) return `${Number(d.toPrecision(5))} d`
  return `${Number((s / 3600).toPrecision(4))} h`
}

/** Radiation trefoil (ISO 361) — shown next to radioactive sources. */
export function Trefoil({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="-12 -12 24 24" role="img" aria-label="radioativo">
      <circle r="11.5" fill="#f5c518" stroke="#000" strokeWidth="1" />
      <circle r="1.6" fill="#000" />
      {[90, 210, 330].map((a) => (
        <path key={a} transform={`rotate(${a})`} d="M 2.4 -1.385 L 8.66 -5 A 10 10 0 0 1 8.66 5 L 2.4 1.385 A 2.77 2.77 0 0 0 2.4 -1.385 Z" fill="#000" />
      ))}
    </svg>
  )
}
const num = (n: number) => n.toLocaleString(i18n.language, { maximumFractionDigits: 6 })

/** Fe(NO3)3·9H2O → Fe(NO₃)₃·9H₂O (digits after an element or bracket become subscripts). */
export function Formula({ f }: { f: string }) {
  const parts = f.split(/(?<=[A-Za-z)\]])(\d+)/)
  return <>{parts.map((p, i) => (i % 2 ? <sub key={i}>{p}</sub> : p))}</>
}

export function useInventorySummary() {
  return useQuery({ queryKey: ['inv-summary'], queryFn: () => api<{ total: number; low: number; expiring: number; expired: number }>('/inventory/summary'), refetchInterval: 300_000 })
}

/** GHS pictogram: red diamond with a symbol, name on hover (never color alone). */
export function Ghs({ code, size = 30 }: { code: string; size?: number }) {
  const { t } = useTranslation()
  const Icon = GHS_ICON[code as keyof typeof GHS_ICON] ?? IconAlertTriangle
  return (
    <Tooltip label={`${code} · ${t(`inventory.ghs.${code}`)}`}>
      <span className="ghs" style={{ width: size, height: size }}>
        <Icon size={size * 0.5} stroke={2} />
      </span>
    </Tooltip>
  )
}

function AlertBadges({ alerts }: { alerts: InvItem['alerts'] }) {
  const { t } = useTranslation()
  return (
    <>
      {alerts.map((a) => (
        <Badge key={a} size="sm" color={ALERT_COLOR[a] ?? 'gray'} variant={a === 'expired' ? 'filled' : 'light'} leftSection={<IconAlertTriangle size={11} />}>
          {t(`inventory.alerts.${a}`)}
        </Badge>
      ))}
    </>
  )
}

// ================================================================ list

export default function Inventory() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const labs = useLabs()
  const [params, setParams] = useSearchParams()
  const [q, setQ] = useState(params.get('q') ?? '')
  const [debouncedQ] = useDebouncedValue(q, 250)
  const labId = params.get('lab')
  const kind = params.get('kind')
  const alert = params.get('alert')
  const [scanOpen, scan] = useDisclosure()
  const [locOpen, locs] = useDisclosure()
  const [importing, setImporting] = useState(false)
  const summary = useInventorySummary()
  const items = useQuery({
    queryKey: ['inv-items', debouncedQ, labId, kind, alert],
    queryFn: () => api<InvItem[]>('/inventory/items' + qs({ q: debouncedQ, lab_id: labId, kind, alert })),
  })
  const set = (k: string, v: string | null) => {
    const n = new URLSearchParams(params)
    if (v) n.set(k, v)
    else n.delete(k)
    setParams(n, { replace: true })
  }
  const canManage = labs.data?.some((l) => l.my_role)

  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <div>
          <Title order={2}>{t('inventory.title')}</Title>
          <Text c="dimmed" size="sm">{t('inventory.subtitle')}</Text>
        </div>
        <Group>
          <Button variant="default" leftSection={<IconCamera size={16} />} onClick={scan.open}>{t('inventory.scan')}</Button>
          <Menu>
            <Menu.Target>
              <Button variant="default" leftSection={<IconDownload size={16} />}>{t('inventory.reports')}</Button>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Item component="a" href={`/api/inventory/export.csv${labId ? `?lab_id=${labId}` : ''}`}>{t('inventory.reportAll')}</Menu.Item>
              <Menu.Item component="a" href={`/api/inventory/radioactive.csv${labId ? `?lab_id=${labId}` : ''}`}>{t('inventory.reportRadioactive')}</Menu.Item>
              <Menu.Item component="a" href={`/api/inventory/controlled.csv?start=${dayjs().startOf('year').format('YYYY-MM-DD')}&end=${dayjs().format('YYYY-MM-DD')}${labId ? `&lab_id=${labId}` : ''}`}>{t('inventory.reportControlled')}</Menu.Item>
            </Menu.Dropdown>
          </Menu>
          {canManage && <Button variant="default" onClick={locs.open}>{t('inventory.locations')}</Button>}
          {canManage && <Button variant="default" leftSection={<IconFileSpreadsheet size={16} />} onClick={() => setImporting(true)}>{t('inventory.import.button')}</Button>}
          {canManage && <Button component={Link} to="/inventory/new" leftSection={<IconPlus size={16} />}>{t('inventory.new')}</Button>}
        </Group>
      </Group>

      {summary.data && (
        <SimpleGrid cols={{ base: 2, md: 4 }}>
          {([['', 'total', 'indigo'], ['low', 'low', 'orange'], ['expiring', 'expiring', 'yellow'], ['expired', 'expired', 'red']] as const).map(([f, key, color]) => (
            <Paper key={key} withBorder p="sm" style={{ cursor: 'pointer', outline: (alert ?? '') === f && f ? `2px solid var(--mantine-color-${color}-filled)` : undefined }} onClick={() => set('alert', f && alert !== f ? f : null)}>
              <Group gap="sm">
                <ThemeIcon variant={key !== 'total' && summary.data[key] ? 'filled' : 'light'} color={key === 'total' || summary.data[key] ? color : 'gray'} size="lg">
                  {key === 'total' ? <IconQrcode size={18} /> : <IconAlertTriangle size={18} />}
                </ThemeIcon>
                <div>
                  <Text fw={700} size="xl" lh={1}>{summary.data[key]}</Text>
                  <Text size="sm" c="dimmed">{t(`inventory.cards.${key}`)}</Text>
                </div>
              </Group>
            </Paper>
          ))}
        </SimpleGrid>
      )}

      <StorageConflicts labId={labId} />
      <ImportSheet opened={importing} onClose={() => setImporting(false)} />

      <Group grow preventGrowOverflow={false} wrap="wrap">
        <TextInput leftSection={<IconSearch size={16} />} placeholder={t('inventory.search')} value={q} onChange={(e) => { setQ(e.currentTarget.value); set('q', e.currentTarget.value) }} style={{ flex: 3, minWidth: 240 }} />
        <Select placeholder={t('equipment.allLabs')} clearable data={(labs.data ?? []).map((l) => ({ value: String(l.id), label: l.code }))} value={labId} onChange={(v) => set('lab', v)} style={{ flex: 1, minWidth: 130 }} />
        <Select placeholder={t('inventory.allKinds')} clearable data={KINDS.map((k) => ({ value: k, label: t(`inventory.kinds.${k}`) }))} value={kind} onChange={(v) => set('kind', v)} style={{ flex: 1, minWidth: 150 }} />
      </Group>

      <Table.ScrollContainer minWidth={760}>
        <Table highlightOnHover verticalSpacing="xs">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('inventory.item')}</Table.Th>
              <Table.Th>{t('inventory.hazards')}</Table.Th>
              <Table.Th ta="right">{t('inventory.quantity')}</Table.Th>
              <Table.Th>{t('inventory.location')}</Table.Th>
              <Table.Th>{t('inventory.expiry')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {items.data?.map((i) => (
              <Table.Tr key={i.id} style={{ cursor: 'pointer' }} onClick={() => navigate(`/inventory/${i.id}`)}>
                <Table.Td>
                  <Group gap={6}>
                    <Text fw={600}>{i.name}</Text>
                    {i.kind === 'radioactive' && <Trefoil size={18} />}
                    {i.controlled && <Badge size="xs" color="dark">{t('inventory.controlledTag')}</Badge>}
                    <AlertBadges alerts={i.alerts} />
                  </Group>
                  <Text size="xs" c="dimmed" ff="monospace">
                    {i.code} · {t(`inventory.kinds.${i.kind}`)}{i.cas && ` · CAS ${i.cas}`}{i.formula && <> · <Formula f={i.formula} /></>}
                    {i.kind === 'radioactive' && i.extra.isotope && ` · ${i.extra.isotope}`}{i.kind === 'material' && i.extra.composition && <> · <Formula f={String(i.extra.composition)} /></>}
                    {i.kind === 'software' && i.extra.version && ` · v${i.extra.version}`}
                  </Text>
                </Table.Td>
                <Table.Td><Group gap={4}>{i.hazards.map((h) => <Ghs key={h} code={h} size={24} />)}</Group></Table.Td>
                <Table.Td ta="right" style={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>
                  <Text fw={600} c={i.alerts.includes('low') ? 'orange' : undefined}>{num(i.quantity)} {i.unit}</Text>
                  {i.activity && <Text size="xs" c="dimmed">{Number(i.activity.value.toPrecision(3)).toLocaleString(i18n.language)} {i.activity.unit} {t('inventory.today')}</Text>}
                </Table.Td>
                <Table.Td><Text size="sm">{i.location || '—'}</Text></Table.Td>
                <Table.Td><Text size="sm" c={i.alerts.includes('expired') ? 'red' : undefined}>{i.expiry_date ? dayjs(i.expiry_date).format('DD/MM/YYYY') : '—'}</Text></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {items.data?.length === 0 && <Text c="dimmed" ta="center" py="lg">{t('inventory.empty')}</Text>}
      <ScanModal opened={scanOpen} onClose={scan.close} />
      <LocationsModal opened={locOpen} onClose={locs.close} />
    </Stack>
  )
}

// ================================================================ scan a QR label

function ScanModal({ opened, onClose }: { opened: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const video = useRef<HTMLVideoElement>(null)
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const supported = !!navigator.mediaDevices // only over https or on this computer

  const open = async (value: string) => {
    // the label of an equipment, from its page
    const page = /^https?:\/\/[^/]+(\/equipment\/\d+)$/.exec(value.trim())
    if (page) { onClose(); navigate(page[1]); return }
    const c = value.trim().split('/').pop()!.toUpperCase()
    try {
      const it = await api<InvItem>(`/inventory/items/by-code/${encodeURIComponent(c)}`)
      onClose()
      navigate(`/inventory/${it.id}`)
    } catch {
      setError(t('inventory.notFoundCode', { code: c }))
    }
  }

  useEffect(() => {
    if (!opened || !supported) return
    let off = () => {}
    // the modal draws the video a moment after it opens
    const id = setTimeout(() => { if (video.current) off = scanQr(video.current, open, () => setError(t('inventory.cameraDenied'))) }, 50)
    return () => { clearTimeout(id); off() }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened])

  return (
    <Modal opened={opened} onClose={onClose} title={t('inventory.scan')}>
      <Stack>
        {supported ? <video ref={video} muted playsInline style={{ width: '100%', borderRadius: 8, background: '#000' }} /> : <Alert color="gray">{t('inventory.noCameraScan')}</Alert>}
        {error && <Alert color="orange">{error}</Alert>}
        <Group align="flex-end">
          <TextInput label={t('inventory.typeCode')} placeholder="LMM-000042" value={code} onChange={(e) => setCode(e.currentTarget.value)} style={{ flex: 1 }}
            onKeyDown={(e) => e.key === 'Enter' && open(code)} />
          <Button onClick={() => open(code)} disabled={!code.trim()}>{t('inventory.open')}</Button>
        </Group>
      </Stack>
    </Modal>
  )
}

// ================================================================ storage locations

function LocationsModal({ opened, onClose }: { opened: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const labs = useLabs()
  const mine = (labs.data ?? []).filter((l) => l.my_role === 'head' || l.my_role === 'technician')
  const [lab, setLab] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [parent, setParent] = useState<string | null>(null)
  const locs = useQuery({ queryKey: ['inv-locs'], queryFn: () => api<Loc[]>('/inventory/locations') })
  const labId = lab ?? (mine[0] ? String(mine[0].id) : null)
  const list = (locs.data ?? []).filter((l) => String(l.lab_id) === labId)
  return (
    <Modal opened={opened} onClose={onClose} title={t('inventory.locations')} size="lg">
      <Stack>
        {mine.length === 0 && <Alert color="gray">{t('inventory.locationsStaff')}</Alert>}
        <Select data={mine.map((l) => ({ value: String(l.id), label: `${l.code} · ${l.name}` }))} value={labId} onChange={setLab} allowDeselect={false} />
        <Stack gap={4}>
          {list.map((l) => (
            <Group key={l.id} justify="space-between">
              <Text size="sm">{l.path}</Text>
              <Anchor size="xs" c="red" onClick={() => api(`/inventory/locations/${l.id}`, { method: 'DELETE' }).then(() => qc.invalidateQueries({ queryKey: ['inv-locs'] })).catch((e) => notifications.show({ color: 'red', message: (e as Error).message }))}>
                {t('labs.remove')}
              </Anchor>
            </Group>
          ))}
        </Stack>
        <Group align="flex-end">
          <TextInput label={t('common.name')} placeholder={t('inventory.locationPlaceholder')} value={name} onChange={(e) => setName(e.currentTarget.value)} style={{ flex: 1 }} />
          <Select label={t('inventory.inside')} clearable data={list.map((l) => ({ value: String(l.id), label: l.path }))} value={parent} onChange={setParent} style={{ flex: 1 }} />
          <Button disabled={!name.trim() || !labId} onClick={async () => {
            await api('/inventory/locations', { json: { lab_id: Number(labId), name, parent_id: parent ? Number(parent) : null } })
            setName('')
            qc.invalidateQueries({ queryKey: ['inv-locs'] })
          }}>{t('common.create')}</Button>
        </Group>
      </Stack>
    </Modal>
  )
}

// ================================================================ item page

export function ItemPage() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const id = Number(useParams().itemId)
  const item = useQuery({ queryKey: ['inv-item', id], queryFn: () => api<InvItem>(`/inventory/items/${id}`) })
  const moves = useQuery({ queryKey: ['inv-moves', id], queryFn: () => api<{ id: number; kind: string; delta: number; quantity_after: number; note: string; user: string; created_at: string; entry_id: number | null }[]>(`/inventory/items/${id}/movements`) })
  const [action, setAction] = useState<'use' | 'in' | 'adjust' | 'dispose' | null>(null)
  const [labelOpen, label] = useDisclosure()
  if (!item.data) return null
  const i = item.data
  const refresh = (out: InvItem) => {
    qc.setQueryData(['inv-item', id], out)
    qc.invalidateQueries({ queryKey: ['inv-moves', id] })
    qc.invalidateQueries({ queryKey: ['inv-items'] })
    qc.invalidateQueries({ queryKey: ['inv-summary'] })
  }
  const Field = ({ label: l, value }: { label: string; value?: string | number | null }) =>
    value || value === 0 ? (<div><Text size="xs" c="dimmed">{l}</Text><Text size="sm">{value}</Text></div>) : null

  return (
    <Stack gap="lg">
      <Breadcrumbs>
        <Anchor component={Link} to="/inventory" size="sm">{t('inventory.title')}</Anchor>
        <Text size="sm" ff="monospace">{i.code}</Text>
      </Breadcrumbs>
      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="sm">
            <Title order={2}>{i.name}</Title>
            {i.kind === 'radioactive' && <Trefoil size={28} />}
            <Badge variant="light">{t(`inventory.kinds.${i.kind}`)}</Badge>
            {i.status !== 'active' && <Badge color="gray">{t(`inventory.status.${i.status}`)}</Badge>}
            {i.controlled && <Badge color="dark">{t('inventory.controlledTag')}</Badge>}
            <AlertBadges alerts={i.alerts} />
          </Group>
          <Text c="dimmed" size="sm" ff="monospace">{[i.code, i.cas && `CAS ${i.cas}`].filter(Boolean).join(' · ')}{i.formula && <> · <Formula f={i.formula} /></>}{i.molar_mass && ` · ${num(i.molar_mass)} g/mol`}</Text>
        </div>
        <Group>
          {i.kind !== 'waste' && <Button variant="default" leftSection={<IconShoppingCart size={16} />} component={Link} to={`/inventory/orders?new=${i.id}`}>{t('orders.buyMoreShort')}</Button>}
          <Button variant="default" leftSection={<IconPrinter size={16} />} onClick={label.open}>{t('inventory.label')}</Button>
          <Button variant="default" leftSection={<IconPencil size={16} />} component={Link} to={`/inventory/${i.id}/edit`}>{t('common.edit')}</Button>
        </Group>
      </Group>

      <StorageConflicts itemId={i.id} />

      <Grid gap="lg">
        <Grid.Col span={{ base: 12, md: 4 }}>
          <Paper withBorder p="lg">
            <Text size="xs" tt="uppercase" fw={600} c="dimmed">{t('inventory.quantity')}</Text>
            <Text fw={700} style={{ fontSize: 34, fontVariantNumeric: 'tabular-nums' }} c={i.alerts.includes('low') ? 'orange' : undefined}>
              {num(i.quantity)} <Text span size="lg" c="dimmed">{i.unit}</Text>
            </Text>
            {i.min_quantity !== null && <Text size="xs" c="dimmed">{t('inventory.minimum')}: {num(i.min_quantity)} {i.unit}</Text>}
            {i.status !== 'disposed' && (
              <Group mt="md" gap="xs">
                {i.kind !== 'waste' && <Button size="xs" leftSection={<IconMinus size={14} />} onClick={() => setAction('use')}>{t('inventory.use')}</Button>}
                {i.kind !== 'waste' && <Button size="xs" variant="light" leftSection={<IconPlus size={14} />} onClick={() => setAction('in')}>{t('inventory.restock')}</Button>}
                <Button size="xs" variant="subtle" onClick={() => setAction('adjust')}>{t('inventory.adjust')}</Button>
                <Button size="xs" variant="subtle" color="red" onClick={() => setAction('dispose')}>{t(i.kind === 'waste' ? 'waste.collect' : 'inventory.dispose')}</Button>
              </Group>
            )}
          </Paper>
          <PhysicsPanel i={i} />
          {i.hazards.length > 0 && (
            <Paper withBorder p="lg" mt="md">
              <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb="xs">{t('inventory.hazards')}</Text>
              <Group gap="sm">
                {i.hazards.map((h) => (
                  <Stack key={h} gap={2} align="center"><Ghs code={h} size={44} /><Text size="10px">{t(`inventory.ghs.${h}`)}</Text></Stack>
                ))}
              </Group>
              {i.hazard_statements && <Text size="xs" mt="xs" ff="monospace">{i.hazard_statements}</Text>}
            </Paper>
          )}
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 8 }}>
          {i.kind === 'waste' && <div style={{ marginBottom: 'var(--mantine-spacing-md)' }}><WastePanel item={i} onChange={() => { item.refetch(); moves.refetch(); qc.invalidateQueries({ queryKey: ['inv-waste'] }) }} /></div>}
          <Paper withBorder p="lg">
            <SimpleGrid cols={{ base: 2, sm: 3 }}>
              <Field label={t('inventory.location')} value={i.location} />
              <Field label={t('inventory.owner')} value={i.owner?.name} />
              <Field label={t('equipment.lab')} value={i.lab_code} />
              <Field label={t('inventory.supplier')} value={[i.supplier, i.catalog_number].filter(Boolean).join(' · ')} />
              <Field label={t('inventory.lot')} value={i.lot} />
              <Field label={t('inventory.purity')} value={i.purity} />
              <Field label={t('inventory.expiry')} value={i.expiry_date && dayjs(i.expiry_date).format('DD/MM/YYYY')} />
              <Field label={t('inventory.opened')} value={i.opened_on && dayjs(i.opened_on).format('DD/MM/YYYY')} />
              {i.parent && <div><Text size="xs" c="dimmed">{t('inventory.origin')}</Text><Anchor component={Link} to={`/inventory/${i.parent.id}`} size="sm">{i.parent.name} ({i.parent.code})</Anchor></div>}
            </SimpleGrid>
            {i.notes && <Text size="sm" mt="md" style={{ whiteSpace: 'pre-wrap' }}>{i.notes}</Text>}
            <Group mt="md" gap="xs">
              {i.files.map((f) => (
                <Button key={f.id} size="compact-sm" variant="default" component="a" href={`/api/inventory/files/${f.id}`} target="_blank" leftSection={<IconFileTypePdf size={14} />}>
                  {t(`inventory.fileKinds.${f.kind}`)}: {f.filename} <Text span size="xs" c="dimmed" ml={4}>{fmtSize(f.size)}</Text>
                </Button>
              ))}
              <UploadFile itemId={i.id} onDone={refresh} />
            </Group>
          </Paper>
          {(i.kind === 'sample' || i.kind === 'material' || i.kind === 'chemical') && <SampleTree item={i} />}
          <Paper withBorder p="lg" mt="md">
            <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb="xs">{t('inventory.history')}</Text>
            <Table fz="sm" verticalSpacing={4}>
              <Table.Tbody>
                {moves.data?.map((m) => (
                  <Table.Tr key={m.id}>
                    <Table.Td style={{ whiteSpace: 'nowrap' }}>{dayjs(m.created_at).format('DD/MM/YY HH:mm')}</Table.Td>
                    <Table.Td>{t(`inventory.moves.${m.kind}`)}</Table.Td>
                    <Table.Td ta="right" c={m.delta < 0 ? 'red' : 'green'} style={{ fontVariantNumeric: 'tabular-nums' }}>{m.delta > 0 ? '+' : ''}{num(m.delta)} {i.unit}</Table.Td>
                    <Table.Td ta="right" c="dimmed" style={{ fontVariantNumeric: 'tabular-nums' }}>{num(m.quantity_after)}</Table.Td>
                    <Table.Td>{m.user}</Table.Td>
                    <Table.Td c="dimmed">{m.entry_id ? <Anchor component={Link} to={`/notebook/entries/${m.entry_id}`} size="sm">{m.note}</Anchor> : said(m.note)}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Paper>
          <Stack mt="md" gap="xs">
            <Backlinks kind="item" id={i.id} />
          </Stack>
          <Group mt="xs" justify="flex-end">
            <NewEntryButton refs={[{ kind: 'item', id: i.id, label: i.name }]} title={i.name} projectId={i.project_id} />
          </Group>
        </Grid.Col>
      </Grid>
      <MoveModal item={i} action={action} onClose={() => setAction(null)} onDone={refresh} />
      <LabelModal item={i} opened={labelOpen} onClose={label.close} />
    </Stack>
  )
}

function UploadFile({ itemId, onDone }: { itemId: number; onDone: (i: InvItem) => void }) {
  const { t } = useTranslation()
  const input = useRef<HTMLInputElement>(null)
  return (
    <>
      <Button size="compact-sm" variant="subtle" leftSection={<IconUpload size={14} />} onClick={() => input.current?.click()}>{t('inventory.attachSds')}</Button>
      <input ref={input} type="file" hidden accept=".pdf,image/*" onChange={async (e) => {
        const f = e.currentTarget.files?.[0]
        if (!f) return
        const form = new FormData()
        form.append('file', f)
        onDone(await api<InvItem>(`/inventory/items/${itemId}/files?kind=sds`, { body: form }))
        e.currentTarget.value = ''
      }} />
    </>
  )
}

function MoveModal({ item, action, onClose, onDone }: { item: InvItem; action: 'use' | 'in' | 'adjust' | 'dispose' | null; onClose: () => void; onDone: (i: InvItem) => void }) {
  const { t } = useTranslation()
  const [amount, setAmount] = useState<number | ''>('')
  const [note, setNote] = useState(''), [weighing, setWeighing] = useState(false)
  const K: Record<string, number> = { ug: 1e-6, 'µg': 1e-6, mg: 1e-3, g: 1, kg: 1e3 }
  useEffect(() => { setAmount(action === 'adjust' ? item.quantity : ''); setNote('') }, [action, item.quantity])
  const submit = async () => {
    try {
      onDone(await api<InvItem>(`/inventory/items/${item.id}/movements`, { json: { kind: action, amount: action === 'dispose' ? 0 : amount, note } }))
      onClose()
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  return (
    <Modal opened={!!action} onClose={onClose} title={action ? `${t(`inventory.moves.${action}`)} · ${item.name}` : ''}>
      <Stack>
        {action !== 'dispose' && (
          <NumberInput label={action === 'adjust' ? t('inventory.newTotal') : t('inventory.amount')} value={amount} onChange={(v) => setAmount(v === '' ? '' : Number(v))} min={0}
            max={action === 'use' ? item.quantity : undefined} rightSection={<Text size="sm" c="dimmed" pr="xs">{item.unit}</Text>} data-autofocus decimalScale={6} />
        )}
        {action !== 'dispose' && item.unit in K && <Button variant="light" size="xs" leftSection={<IconScale size={15} />} onClick={() => setWeighing(true)} style={{ alignSelf: 'flex-start' }}>{t('inst.fromBalance')}</Button>}
        {weighing && <Read balances use={t('inst.use')} onClose={() => setWeighing(false)} onDone={(ms) => {
          const m = ms[ms.length - 1]
          setWeighing(false)
          if (m.unit in K && m.value >= 0) { setAmount(Number((m.value * K[m.unit] / K[item.unit]).toPrecision(9))); setNote((n) => n || `${m.instrument}: ${m.text} ${m.unit} (#${m.id})`) }
          else notifications.show({ color: 'orange', message: t('inst.wrongUnit') })
        }} />}
        {action === 'dispose' && <Alert color="red" variant="light">{t('inventory.disposeHelp')}</Alert>}
        <Textarea label={t('inventory.note')} placeholder={t('inventory.notePlaceholder')} value={note} onChange={(e) => setNote(e.currentTarget.value)} autosize />
        <Button onClick={submit} color={action === 'dispose' ? 'red' : undefined} disabled={action !== 'dispose' && amount === ''}>{t('common.save')}</Button>
      </Stack>
    </Modal>
  )
}

/** Printable label: QR code pointing to the item + name, code, CAS, hazards. */
function LabelModal({ item, opened, onClose }: { item: InvItem; opened: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  const [svg, setSvg] = useState('')
  const waste = useQuery({ queryKey: ['inv-waste', item.id], queryFn: () => api<Bottle>(`/inventory/items/${item.id}/waste`), enabled: opened && item.kind === 'waste' })
  useEffect(() => {
    if (opened) QRCode.toString(`${location.origin}/inventory/code/${item.code}`, { type: 'svg', margin: 0, errorCorrectionLevel: 'M' }).then(setSvg)
  }, [opened, item.code])
  return (
    <Modal opened={opened} onClose={onClose} title={t('inventory.label')} size="auto">
      <Stack align="center">
        <div className="inv-label" id="inv-label">
          <div className="qr" dangerouslySetInnerHTML={{ __html: svg }} />
          <div className="txt">
            <div className="name">{item.name}</div>
            <div className="code">{item.code}</div>
            {item.cas && <div>CAS {item.cas}{item.formula && <> · <Formula f={item.formula} /></>}</div>}
            <div>{item.lab_code}{item.location && ` · ${item.location}`}</div>
            {item.expiry_date && <div>{t('inventory.expiry')}: {dayjs(item.expiry_date).format('DD/MM/YYYY')}</div>}
            {item.kind === 'waste' && <>
              <div><b>{t('waste.label')}</b></div>
              <div>{[...new Set(waste.data?.contents.map((c) => c.name))].join(', ')}</div>
              <div>{t('waste.since')}: {dayjs(item.opened_on).format('DD/MM/YYYY')} · {item.owner?.name}</div>
              {item.hazard_statements && <div>{item.hazard_statements}</div>}
            </>}
            <div className="haz">{item.hazards.map((h) => <Ghs key={h} code={h} size={22} />)}</div>
          </div>
        </div>
        <Button leftSection={<IconPrinter size={16} />} onClick={() => window.print()}>{t('inventory.print')}</Button>
      </Stack>
    </Modal>
  )
}

// ================================================================ storage compatibility

interface Conflict { location_id: number; location: string; a: { id: number; name: string; code: string }; b: { id: number; name: string; code: string }; reason: string }

/** Incompatible chemicals in the same cabinet/shelf (inventory/storage.py). */
export function StorageConflicts({ labId, itemId }: { labId?: string | null; itemId?: number }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['inv-storage', labId ?? '', itemId ?? 0], queryFn: () => api<Conflict[]>('/inventory/storage-check' + qs({ lab_id: labId ?? undefined, item_id: itemId })) })
  const list = q.data ?? []
  if (!list.length) return null
  return (
    <Alert color="red" variant="light" icon={<IconAlertTriangle size={18} />} title={t('inventory.storage.title', { n: list.length })}>
      <Stack gap={4}>
        {list.slice(0, 12).map((c, i) => (
          <Text key={i} size="sm">
            <b>{c.location}</b>: <Anchor component={Link} to={`/inventory/${c.a.id}`} size="sm">{c.a.name}</Anchor> × <Anchor component={Link} to={`/inventory/${c.b.id}`} size="sm">{c.b.name}</Anchor> — {c.reason}
          </Text>
        ))}
        {list.length > 12 && <Text size="xs" c="dimmed">{t('inventory.storage.more', { n: list.length - 12 })}</Text>}
        <Text size="xs" c="dimmed">{t('inventory.storage.help')}</Text>
      </Stack>
    </Alert>
  )
}

// ================================================================ create / edit

export function ItemForm() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const id = useParams().itemId ? Number(useParams().itemId) : null
  const labs = useLabs()
  const mine = (labs.data ?? []).filter((l) => l.my_role)
  const existing = useQuery({ queryKey: ['inv-item', id], queryFn: () => api<InvItem>(`/inventory/items/${id}`), enabled: id !== null })
  const locs = useQuery({ queryKey: ['inv-locs'], queryFn: () => api<Loc[]>('/inventory/locations') })
  const [v, setV] = useState<Record<string, unknown>>({ kind: 'chemical', unit: 'g', quantity: 0, hazards: [], controlled: false })
  const [others, setOthers] = useState<RefHit[]>([])
  const [origin, setOrigin] = useState<RefHit | null>(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    const from = existing.data?.parent
    if (from) setOrigin({ kind: 'item', id: from.id, label: from.name, sub: from.code })
    if (existing.data) setOthers(existing.data.also_from.map((o) => ({ kind: 'item', id: o.id, label: o.name, sub: o.code })))
    if (existing.data) setV({ ...existing.data, location_id: existing.data.location_id, owner_id: existing.data.owner?.id ?? null, parent_id: existing.data.parent?.id ?? null })
    else if (!id && mine[0] && !v.lab_id) setV((o) => ({ ...o, lab_id: mine[0].id }))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [existing.data, labs.data])
  const set = (k: string, val: unknown) => setV((o) => ({ ...o, [k]: val }))

  const lookup = async () => {
    try {
      const r = await api<{ name: string; formula: string; molar_mass: number | null; hazards: string[]; hazard_statements: string; ghs_source: string }>(`/inventory/pubchem?q=${encodeURIComponent(String(v.cas || v.name || ''))}`)
      // GHS label too, unless the item already has one (what is on the bottle wins)
      setV((o) => ({ ...o, name: o.name || r.name, formula: r.formula, molar_mass: r.molar_mass,
        ...((o.hazards as string[] | undefined)?.length || o.hazard_statements ? {} : { hazards: r.hazards, hazard_statements: r.hazard_statements }) }))
      notifications.show({ color: 'green', message: `PubChem: ${r.name} · ${r.formula}${r.hazards.length ? ` · ${r.hazards.join(' ')} ${r.hazard_statements}` : ''}` })
    } catch (e) {
      notifications.show({ color: 'orange', message: (e as Error).message })
    }
  }
  const save = async () => {
    setBusy(true)
    try {
      const body = { ...v, also_from_ids: v.kind === 'sample' ? others.map((o) => o.id) : undefined, expiry_date: v.expiry_date || null, opened_on: v.opened_on || null }
      const out = id ? await api<InvItem>(`/inventory/items/${id}`, { method: 'PUT', json: body }) : await api<InvItem>('/inventory/items', { json: body })
      qc.invalidateQueries({ queryKey: ['inv-items'] })
      qc.invalidateQueries({ queryKey: ['inv-summary'] })
      qc.setQueryData(['inv-item', out.id], out)
      navigate(`/inventory/${out.id}`)
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }
  const str = (k: string) => (v[k] as string) ?? ''
  const chemical = v.kind === 'chemical'
  const extra = (v.extra as Record<string, unknown>) ?? {}
  const setX = (k: string, x: unknown) => setV((o) => ({ ...o, extra: { ...((o.extra as object) ?? {}), [k]: x } }))
  return (
    <Stack maw={900}>
      <Group justify="space-between">
        <Title order={2}>{id ? t('common.edit') : t('inventory.new')}</Title>
        <Group>
          <Button variant="default" component={Link} to={id ? `/inventory/${id}` : '/inventory'}>{t('common.cancel')}</Button>
          <Button onClick={save} loading={busy} disabled={!str('name') || !v.lab_id}>{t('common.save')}</Button>
        </Group>
      </Group>
      <Paper withBorder p="lg">
        <Stack>
          <SegmentedControl value={String(v.kind)} disabled={!!id} onChange={(k) => setV((o) => ({ ...o, kind: k, extra: {}, unit: k === 'radioactive' || k === 'software' ? 'un' : o.unit, quantity: (k === 'radioactive' || k === 'software') && !o.quantity ? 1 : o.quantity }))}
            data={KINDS.filter((k) => k !== 'waste' || v.kind === 'waste').map((k) => ({ value: k, label: t(`inventory.kinds.${k}`) }))} />
          <Text size="xs" c="dimmed" mt={-8}>{t(`inventory.kindHelp.${v.kind}`)}</Text>
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <TextInput label={t('common.name')} required value={str('name')} onChange={(e) => set('name', e.currentTarget.value)} />
            <Select label={t('equipment.lab')} data={mine.map((l) => ({ value: String(l.id), label: `${l.code} · ${l.name}` }))} value={v.lab_id ? String(v.lab_id) : null} onChange={(x) => set('lab_id', Number(x))} disabled={!!id} allowDeselect={false} />
            {chemical && (
              <Group align="flex-end" gap="xs" wrap="nowrap">
                <TextInput label="CAS" placeholder="67-64-1" value={str('cas')} onChange={(e) => set('cas', e.currentTarget.value.trim())} style={{ flex: 1 }} />
                <Button variant="light" onClick={lookup} disabled={!str('cas') && !str('name')}>PubChem</Button>
              </Group>
            )}
            {chemical && <TextInput label={t('inventory.formula')} value={str('formula')} onChange={(e) => set('formula', e.currentTarget.value)} />}
            <TextInput label={t('inventory.supplier')} value={str('supplier')} onChange={(e) => set('supplier', e.currentTarget.value)} />
            <TextInput label={t('inventory.lot')} value={str('lot')} onChange={(e) => set('lot', e.currentTarget.value)} />
          </SimpleGrid>
          <SimpleGrid cols={{ base: 2, sm: 4 }}>
            <NumberInput label={t('inventory.quantity')} value={Number(v.quantity ?? 0)} onChange={(x) => set('quantity', Number(x) || 0)} min={0} decimalScale={6} disabled={!!id} description={id ? t('inventory.useMoves') : undefined} />
            <Select label={t('inventory.unit')} data={['g', 'mg', 'kg', 'mL', 'L', 'µL', 'un', 'm', 'cm²', 'cx']} value={str('unit')} onChange={(x) => set('unit', x)} searchable allowDeselect={false} />
            <NumberInput label={t('inventory.minimum')} value={(v.min_quantity as number) ?? ''} onChange={(x) => set('min_quantity', x === '' ? null : Number(x))} min={0} />
            <DateInput label={v.kind === 'software' ? t('inventory.licenseUntil') : t('inventory.expiry')} value={(v.expiry_date as string) ?? null} onChange={(x) => set('expiry_date', x)} clearable valueFormat="DD/MM/YYYY" />
          </SimpleGrid>
          <Select label={t('inventory.location')} clearable data={(locs.data ?? []).filter((l) => l.lab_id === v.lab_id).map((l) => ({ value: String(l.id), label: l.path }))} value={v.location_id ? String(v.location_id) : null} onChange={(x) => set('location_id', x ? Number(x) : null)} />
          {v.kind === 'sample' && (
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <RefSelect kind="item" label={t('inventory.origin')} value={origin} onChange={(h) => { setOrigin(h); set('parent_id', h?.id ?? null) }} />
              <div>
                <RefSelect key={others.length} kind="item" label={t('samples.others')} value={null} onChange={(h) => h && h.id !== id && h.id !== origin?.id && !others.some((o) => o.id === h.id) && setOthers([...others, h])} />
                <Group gap={6} mt={4}>{others.map((o) => <Button key={o.id} size="compact-xs" variant="light" color="gray" rightSection={<IconX size={12} />} aria-label={`${t('samples.without')} ${o.label}`} onClick={() => setOthers(others.filter((x) => x.id !== o.id))}>{o.label}</Button>)}</Group>
              </div>
              <TextInput label={t('samples.step')} placeholder={t('samples.stepHint')} value={String(extra.step ?? '')} onChange={(e) => setX('step', e.currentTarget.value)} />
              <TextInput label={t('samples.details')} placeholder={t('samples.detailsHint')} value={String(extra.step_details ?? '')} onChange={(e) => setX('step_details', e.currentTarget.value)} />
              <DateInput label={t('samples.date')} clearable value={(extra.step_date as string) ?? null} onChange={(x) => setX('step_date', x)} valueFormat="DD/MM/YYYY" />
            </SimpleGrid>
          )}
          {v.kind === 'radioactive' && <RadioactiveFields extra={extra} setX={setX} />}
          {v.kind === 'material' && (
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <TextInput label={t('inventory.composition')} placeholder="Gd, Nd2Fe14B, SrTiO3, Ni80Fe20…" value={String(extra.composition ?? '')} onChange={(e) => setX('composition', e.currentTarget.value)} />
              <Select label={t('inventory.form')} clearable data={MATERIAL_FORMS.map((f) => ({ value: f, label: t(`inventory.forms.${f}`) }))} value={(extra.form as string) ?? null} onChange={(x) => setX('form', x)} />
              <TextInput label={t('inventory.dimensions')} placeholder="Ø 2″ × 3 mm, 10×10×0,5 mm" value={String(extra.dimensions ?? '')} onChange={(e) => setX('dimensions', e.currentTarget.value)} />
              <TextInput label={t('inventory.orientation')} placeholder="(100), (0001), policristalino" value={String(extra.orientation ?? '')} onChange={(e) => setX('orientation', e.currentTarget.value)} />
              <TextInput label={t('inventory.purity')} placeholder="99,99 % (4N), REO" value={str('purity')} onChange={(e) => set('purity', e.currentTarget.value)} />
            </SimpleGrid>
          )}
          {v.kind === 'software' && (
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <TextInput label={t('inventory.version')} value={String(extra.version ?? '')} onChange={(e) => setX('version', e.currentTarget.value)} />
              <NumberInput label={t('inventory.seats')} value={(extra.seats as number) ?? ''} onChange={(x) => setX('seats', x === '' ? null : Math.round(Number(x)))} min={1} />
              <TextInput label={t('inventory.licenseServer')} placeholder="27000@licencas.fis.ufx.br" value={String(extra.license_server ?? '')} onChange={(e) => setX('license_server', e.currentTarget.value)} />
              <TextInput label={t('inventory.holders')} placeholder={t('inventory.holdersPlaceholder')} value={String(extra.holders ?? '')} onChange={(e) => setX('holders', e.currentTarget.value)} />
              <TextInput label="URL" placeholder="https://www.vasp.at/" value={String(extra.url ?? '')} onChange={(e) => setX('url', e.currentTarget.value)} />
            </SimpleGrid>
          )}
          {chemical && (
            <>
              <Text size="sm" fw={500}>{t('inventory.hazards')}</Text>
              <Group gap="md">
                {Object.keys(GHS_ICON).map((h) => (
                  <Checkbox key={h} label={<Group gap={4}><Ghs code={h} size={22} /><Text size="xs">{t(`inventory.ghs.${h}`)}</Text></Group>}
                    checked={(v.hazards as string[]).includes(h)} onChange={(e) => set('hazards', e.currentTarget.checked ? [...(v.hazards as string[]), h] : (v.hazards as string[]).filter((x) => x !== h))} />
                ))}
              </Group>
              <TextInput label={t('inventory.hStatements')} placeholder="H225 H319 H336" value={str('hazard_statements')} onChange={(e) => set('hazard_statements', e.currentTarget.value)} />
              <Switch label={t('inventory.controlled')} checked={!!v.controlled} onChange={(e) => set('controlled', e.currentTarget.checked)} />
            </>
          )}
          <Textarea label={t('inventory.notesLabel')} value={str('notes')} onChange={(e) => set('notes', e.currentTarget.value)} autosize minRows={2} />
        </Stack>
      </Paper>
    </Stack>
  )
}

/** /inventory/code/LMM-000042 — what the QR label opens. */
export function ByCode() {
  const code = useParams().code ?? ''
  const navigate = useNavigate()
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['inv-code', code], queryFn: () => api<InvItem>(`/inventory/items/by-code/${encodeURIComponent(code)}`), retry: false })
  useEffect(() => { if (q.data) navigate(`/inventory/${q.data.id}`, { replace: true }) }, [q.data, navigate])
  return q.isError ? <Alert color="orange">{t('inventory.notFoundCode', { code })}</Alert> : null
}

// ================================================================ physics bits

function RadioactiveFields({ extra, setX }: { extra: Record<string, unknown>; setX: (k: string, v: unknown) => void }) {
  const { t } = useTranslation()
  const iso = useQuery({ queryKey: ['isotopes'], queryFn: () => api<{ isotope: string; half_life: number; unit: string }[]>('/inventory/isotopes'), staleTime: Infinity })
  const known = iso.data?.find((x) => x.isotope === extra.isotope)
  return (
    <Paper withBorder p="md" radius="md">
      <Group gap="xs" mb="sm"><Trefoil /><Text fw={600}>{t('inventory.sourceData')}</Text></Group>
      <SimpleGrid cols={{ base: 1, sm: 3 }}>
        <Select label={t('inventory.isotope')} searchable data={(iso.data ?? []).map((x) => x.isotope)} value={(extra.isotope as string) ?? null}
          onChange={(x) => setX('isotope', x)} description={known ? `T½ = ${known.half_life} ${known.unit}` : undefined} />
        <Group grow gap="xs" align="flex-end">
          <NumberInput label={t('inventory.refActivity')} value={(extra.activity as number) ?? ''} onChange={(x) => setX('activity', x === '' ? null : Number(x))} min={0} decimalScale={6} />
          <Select label=" " data={ACTIVITY_UNITS} value={(extra.activity_unit as string) ?? 'kBq'} onChange={(x) => setX('activity_unit', x)} allowDeselect={false} />
        </Group>
        <DateInput label={t('inventory.refDate')} value={(extra.activity_date as string) ?? null} onChange={(x) => setX('activity_date', x)} valueFormat="DD/MM/YYYY" maxDate={new Date()} />
        {!known && (
          <Group grow gap="xs" align="flex-end">
            <NumberInput label={t('inventory.halfLife')} value={(extra.half_life as number) ?? ''} onChange={(x) => setX('half_life', x === '' ? null : Number(x))} min={0} />
            <Select label=" " data={['s', 'min', 'h', 'd', 'y']} value={(extra.half_life_unit as string) ?? 'y'} onChange={(x) => setX('half_life_unit', x)} allowDeselect={false} />
          </Group>
        )}
        <TextInput label={t('inventory.sourceSerial')} value={String(extra.serial ?? '')} onChange={(e) => setX('serial', e.currentTarget.value)} />
        <TextInput label={t('inventory.license')} placeholder="CNEN / autorização" value={String(extra.license ?? '')} onChange={(e) => setX('license', e.currentTarget.value)} />
        <DateInput label={t('inventory.leakTest')} value={(extra.leak_test_due as string) ?? null} onChange={(x) => setX('leak_test_due', x)} clearable valueFormat="DD/MM/YYYY" />
        <Switch mt="lg" label={t('inventory.sealed')} checked={!!extra.sealed} onChange={(e) => setX('sealed', e.currentTarget.checked)} />
      </SimpleGrid>
    </Paper>
  )
}

function PhysicsPanel({ i }: { i: InvItem }) {
  const { t } = useTranslation()
  const e = i.extra ?? {}
  if (i.kind === 'radioactive') {
    const a = i.activity
    return (
      <Paper withBorder p="lg" mt="md">
        <Group gap="xs" mb={4}><Trefoil size={18} /><Text size="xs" tt="uppercase" fw={600} c="dimmed">{t('inventory.activityToday')}</Text></Group>
        {a ? (
          <>
            <Text fw={700} style={{ fontSize: 28, fontVariantNumeric: 'tabular-nums' }}>
              {Number(a.value.toPrecision(4)).toLocaleString(i18n.language)} <Text span size="lg" c="dimmed">{a.unit}</Text>
            </Text>
            <Text size="xs" c="dimmed">≈ {a.bq.toExponential(3)} Bq · {Math.round(a.fraction * 1000) / 10}% {t('inventory.ofReference')}</Text>
            <Text size="xs" c="dimmed">{String(e.isotope ?? '')} · T½ = {fmtHalfLife(a.half_life_s)} · {t('inventory.refShort')} {String(e.activity)} {String(e.activity_unit)} {t('inventory.on')} {dayjs(String(e.activity_date)).format('DD/MM/YYYY')}</Text>
          </>
        ) : (
          <Text size="sm" c="dimmed">{t('inventory.noActivity')}</Text>
        )}
        <SimpleGrid cols={2} mt="sm">
          {e.serial && <div><Text size="xs" c="dimmed">{t('inventory.sourceSerial')}</Text><Text size="sm">{String(e.serial)}</Text></div>}
          <div><Text size="xs" c="dimmed">{t('inventory.sealed')}</Text><Text size="sm">{e.sealed ? t('common.yes') : t('common.no')}</Text></div>
          {e.license && <div><Text size="xs" c="dimmed">{t('inventory.license')}</Text><Text size="sm">{String(e.license)}</Text></div>}
          {e.leak_test_due && <div><Text size="xs" c="dimmed">{t('inventory.leakTest')}</Text><Text size="sm">{dayjs(String(e.leak_test_due)).format('DD/MM/YYYY')}</Text></div>}
        </SimpleGrid>
      </Paper>
    )
  }
  const rows: [string, React.ReactNode][] =
    i.kind === 'material'
      ? [[t('inventory.composition'), e.composition && <Formula f={String(e.composition)} />], [t('inventory.form'), e.form && t(`inventory.forms.${e.form}`)], [t('inventory.dimensions'), e.dimensions as string], [t('inventory.orientation'), e.orientation as string]]
      : i.kind === 'software'
        ? [[t('inventory.version'), e.version as string], [t('inventory.seats'), e.seats as number], [t('inventory.licenseServer'), e.license_server as string], [t('inventory.holders'), e.holders as string], ['URL', e.url && <Anchor href={String(e.url)} target="_blank" rel="noopener">{String(e.url)}</Anchor>]]
        : []
  const shown = rows.filter(([, v]) => v)
  if (!shown.length) return null
  return (
    <Paper withBorder p="lg" mt="md">
      <SimpleGrid cols={2}>
        {shown.map(([l, v]) => <div key={l}><Text size="xs" c="dimmed">{l}</Text><Text size="sm">{v}</Text></div>)}
      </SimpleGrid>
    </Paper>
  )
}
