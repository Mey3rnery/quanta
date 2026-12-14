import {
  Alert,
  Anchor,
  Badge,
  Breadcrumbs,
  Button,
  Card,
  Checkbox,
  Group,
  Menu,
  Modal,
  NumberInput,
  Paper,
  Progress,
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
} from '@mantine/core'
import { DateInput, DateTimePicker } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { IconAlertTriangle, IconBottle, IconBuildingFactory, IconChevronDown, IconDroplet, IconPencil, IconPlus, IconSnowflake, IconTrendingDown } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, qs, type Sensor } from '../../api'
import { useLabs } from '../../components/common'
import SensorCard, { SensorModal } from '../../components/SensorCard'
import { fmtNum } from '../../components/SensorChart'
import { Formula, Ghs } from '../inventory/Inventory'

interface Container {
  id: number
  lab_id: number
  lab_code: string
  code: string
  kind: 'cylinder' | 'dewar' | 'tank' | 'line' | 'generator'
  gas: string
  purity: string
  supplier: string
  serial_number: string
  capacity: number | null
  capacity_unit: string
  rented: boolean
  return_by: string | null
  test_due: string | null
  location_id: number | null
  location: string
  equipment: { id: number; name: string } | null
  hazards: string[]
  status: 'in_use' | 'full' | 'empty' | 'ordered' | 'returned'
  notes: string
  channels: Sensor[]
  alerts: string[]
  events?: { id: number; kind: string; amount: number | null; unit: string; cost: number | null; note: string; supplier: string; order_number: string; user: string | null; at: string }[]
  open_order?: { supplier: string; order_number: string; at: string }
}
interface CryoReq {
  id: number
  lab_id: number
  lab_code: string
  gas: string
  amount: number
  unit: string
  needed_by: string | null
  purpose: string
  status: 'requested' | 'delivered' | 'cancelled'
  requested_by: { id: number; name: string } | null
  handled_by: string | null
  delivered_amount: number | null
  source: { id: number; code: string } | null
  created_at: string
}

const KIND_ICON = { cylinder: IconBottle, dewar: IconSnowflake, tank: IconSnowflake, line: IconDroplet, generator: IconBuildingFactory }
const ALERT_COLOR: Record<string, string> = { level_alarm: 'red', level_warn: 'yellow', reading_late: 'orange', return_overdue: 'red', return_soon: 'yellow', test_overdue: 'red', test_soon: 'yellow' }
const STATUS_COLOR = { in_use: 'blue', full: 'green', empty: 'gray', ordered: 'violet', returned: 'gray' }

export function useGasSummary() {
  return useQuery({ queryKey: ['gas-summary'], queryFn: () => api<{ containers: number; attention: number; open_requests: number }>('/gases/summary'), refetchInterval: 120_000 })
}

function useStaffLabs() {
  const labs = useLabs()
  return {
    labs: labs.data ?? [],
    staff: (labs.data ?? []).filter((l) => l.my_role === 'head' || l.my_role === 'technician'),
    member: (labs.data ?? []).filter((l) => l.my_role),
  }
}

/** Where the level sits between the axis limits (or 0 and the capacity). */
function fillPercent(c: Container, ch: Sensor): number | null {
  if (ch.last_value === null) return null
  const lo = ch.y_min ?? 0
  const hi = ch.y_max ?? (ch.unit === '%' ? 100 : ch.unit === c.capacity_unit ? c.capacity : null)
  if (hi === null || hi <= lo) return null
  return Math.max(0, Math.min(100, ((ch.last_value - lo) / (hi - lo)) * 100))
}

// ================================================================ list

export default function Gases() {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') ?? 'containers'
  const summary = useGasSummary()
  return (
    <Stack gap="lg">
      <div>
        <Title order={2}>{t('gases.title')}</Title>
        <Text c="dimmed" size="sm">{t('gases.subtitle')}</Text>
      </div>
      <Tabs value={tab} onChange={(v) => setParams(v === 'containers' ? {} : { tab: v ?? '' }, { replace: true })}>
        <Tabs.List>
          <Tabs.Tab value="containers">{t('gases.containers')}</Tabs.Tab>
          <Tabs.Tab value="requests" rightSection={summary.data?.open_requests ? <Badge size="xs" circle>{summary.data.open_requests}</Badge> : undefined}>
            {t('gases.requests')}
          </Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="containers" pt="md"><ContainerList /></Tabs.Panel>
        <Tabs.Panel value="requests" pt="md"><Requests /></Tabs.Panel>
      </Tabs>
    </Stack>
  )
}

function ContainerList() {
  const { t } = useTranslation()
  const { staff } = useStaffLabs()
  const [lab, setLab] = useState<string | null>(null)
  const [showReturned, setShowReturned] = useState(false)
  const [newOpen, setNewOpen] = useState(false)
  const list = useQuery({ queryKey: ['gas-containers', lab, showReturned], queryFn: () => api<Container[]>('/gases/containers' + qs({ lab_id: lab, include_returned: showReturned ? 'true' : null })) })
  const labs = useLabs()
  return (
    <Stack>
      <Group justify="space-between">
        <Group>
          <Select placeholder={t('equipment.allLabs')} clearable data={(labs.data ?? []).map((l) => ({ value: String(l.id), label: l.code }))} value={lab} onChange={setLab} w={180} />
          <Switch label={t('gases.showReturned')} checked={showReturned} onChange={(e) => setShowReturned(e.currentTarget.checked)} />
        </Group>
        {staff.length > 0 && <Button leftSection={<IconPlus size={16} />} onClick={() => setNewOpen(true)}>{t('gases.new')}</Button>}
      </Group>
      {list.data?.length === 0 && <Text c="dimmed" ta="center" py="lg">{t('gases.empty')}</Text>}
      <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
        {list.data?.map((c) => <ContainerCard key={c.id} c={c} />)}
      </SimpleGrid>
      <ContainerForm opened={newOpen} onClose={() => setNewOpen(false)} />
    </Stack>
  )
}

function ContainerCard({ c }: { c: Container }) {
  const { t } = useTranslation()
  const Icon = KIND_ICON[c.kind]
  const ch = c.channels[0]
  const pct = ch ? fillPercent(c, ch) : null
  const etaDays = ch?.eta ? dayjs(ch.eta).diff(dayjs(), 'day', true) : null
  return (
    <Card withBorder padding="md" component={Link} to={`/gases/${c.id}`} className="card-link">
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <Group gap="sm" wrap="nowrap">
          <Icon size={28} stroke={1.5} />
          <div>
            <Text fw={700} size="lg" lh={1.1}><Formula f={c.gas} /> {c.purity && <Text span size="sm" c="dimmed" fw={400}>{c.purity}</Text>}</Text>
            <Text size="xs" c="dimmed" ff="monospace">{c.code} · {t(`gases.kinds.${c.kind}`)}{c.capacity ? ` · ${fmtNum(c.capacity)} ${c.capacity_unit}` : ''}</Text>
          </div>
        </Group>
        <Badge color={STATUS_COLOR[c.status]} variant="light">{t(`gases.status.${c.status}`)}</Badge>
      </Group>
      {ch ? (
        <Stack gap={4} mt="md">
          <Group justify="space-between">
            <Text size="sm" c="dimmed">{ch.name}</Text>
            <Text fw={700} style={{ fontVariantNumeric: 'tabular-nums' }}>{fmtNum(ch.last_value)} {ch.unit}</Text>
          </Group>
          {pct !== null && <Progress value={pct} color={ch.state === 'alarm' ? 'red' : ch.state === 'warn' ? 'yellow' : 'blue'} size="lg" radius="sm" aria-label={`${ch.name} ${Math.round(pct)}%`} />}
          <Text size="xs" c={etaDays !== null ? 'orange' : 'dimmed'}>
            {etaDays !== null ? (
              <><IconTrendingDown size={12} /> {t('gases.eta', { days: etaDays < 1 ? etaDays.toFixed(1) : Math.round(etaDays), date: dayjs(ch.eta).format('DD/MM') })}</>
            ) : ch.last_at ? t('maintenance.lastReading', { date: dayjs(ch.last_at).format('DD/MM HH:mm') }) : t('maintenance.noReadings')}
          </Text>
        </Stack>
      ) : (
        <Text size="xs" c="dimmed" mt="md">{t('gases.noGauge')}</Text>
      )}
      <Group gap={4} mt="sm">
        {c.hazards.map((h) => <Ghs key={h} code={h} size={22} />)}
        {c.alerts.map((a) => <Badge key={a} size="sm" color={ALERT_COLOR[a] ?? 'gray'} variant="light" leftSection={<IconAlertTriangle size={11} />}>{t(`gases.alerts.${a}`)}</Badge>)}
      </Group>
      <Text size="xs" c="dimmed" mt={4}>{[c.lab_code, c.location, c.equipment?.name].filter(Boolean).join(' · ')}</Text>
    </Card>
  )
}

// ================================================================ one container

export function GasPage() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const id = Number(useParams().containerId)
  const { staff, member } = useStaffLabs()
  const q = useQuery({ queryKey: ['gas', id], queryFn: () => api<Container>(`/gases/containers/${id}`) })
  const [editOpen, setEditOpen] = useState(false)
  const [sensorOpen, setSensorOpen] = useState(false)
  const [event, setEvent] = useState<string | null>(null)
  if (!q.data) return null
  const c = q.data
  const isStaff = staff.some((l) => l.id === c.lab_id)
  const isMember = member.some((l) => l.id === c.lab_id)
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['gas', id] })
    qc.invalidateQueries({ queryKey: ['gas-containers'] })
    qc.invalidateQueries({ queryKey: ['gas-summary'] })
  }
  const Icon = KIND_ICON[c.kind]
  const Field = ({ label, value }: { label: string; value?: React.ReactNode }) =>
    value ? (<div><Text size="xs" c="dimmed">{label}</Text><Text size="sm">{value}</Text></div>) : null

  return (
    <Stack gap="lg">
      <Breadcrumbs>
        <Anchor component={Link} to="/gases" size="sm">{t('gases.title')}</Anchor>
        <Text size="sm" ff="monospace">{c.code}</Text>
      </Breadcrumbs>
      <Group justify="space-between" align="flex-start">
        <Group gap="sm">
          <Icon size={34} stroke={1.5} />
          <div>
            <Group gap="xs">
              <Title order={2}><Formula f={c.gas} /></Title>
              <Badge color={STATUS_COLOR[c.status]} variant="light">{t(`gases.status.${c.status}`)}</Badge>
              {c.alerts.map((a) => <Badge key={a} color={ALERT_COLOR[a] ?? 'gray'} variant="light">{t(`gases.alerts.${a}`)}</Badge>)}
            </Group>
            <Text size="sm" c="dimmed" ff="monospace">{c.code} · {t(`gases.kinds.${c.kind}`)}{c.purity && ` · ${c.purity}`}</Text>
          </div>
        </Group>
        <Group>
          {isMember && (
            <Menu>
              <Menu.Target>
                <Button variant="light" rightSection={<IconChevronDown size={14} />}>{t('gases.logEvent')}</Button>
              </Menu.Target>
              <Menu.Dropdown>
                {['exchange', 'refill', 'connected', 'delivered', 'ordered', 'returned', 'note'].map((k) => (
                  <Menu.Item key={k} onClick={() => setEvent(k)}>{t(`gases.events.${k}`)}</Menu.Item>
                ))}
              </Menu.Dropdown>
            </Menu>
          )}
          {isStaff && <Button variant="default" leftSection={<IconPencil size={16} />} onClick={() => setEditOpen(true)}>{t('common.edit')}</Button>}
        </Group>
      </Group>

      {c.open_order && (
        <Alert color="violet" variant="light" title={t('gases.openOrder')}>
          {c.open_order.supplier || '—'}{c.open_order.order_number && ` · ${t('gases.orderNo')} ${c.open_order.order_number}`} · {dayjs(c.open_order.at).format('DD/MM/YYYY')}
          <Text size="xs" c="dimmed">{t('gases.openOrderHelp')}</Text>
        </Alert>
      )}
      <Paper withBorder p="lg">
        <SimpleGrid cols={{ base: 2, sm: 4 }}>
          <Field label={t('equipment.lab')} value={c.lab_code} />
          <Field label={t('inventory.location')} value={c.location} />
          <Field label={t('gases.connectedTo')} value={c.equipment && <Anchor component={Link} to={`/equipment/${c.equipment.id}`}>{c.equipment.name}</Anchor>} />
          <Field label={t('gases.capacity')} value={c.capacity && `${fmtNum(c.capacity)} ${c.capacity_unit}`} />
          <Field label={t('inventory.supplier')} value={c.supplier} />
          <Field label={t('gases.serial')} value={c.serial_number} />
          <Field label={t('gases.returnBy')} value={c.rented && c.return_by ? dayjs(c.return_by).format('DD/MM/YYYY') : c.rented ? t('gases.rented') : null} />
          <Field label={t('gases.testDue')} value={c.test_due && dayjs(c.test_due).format('DD/MM/YYYY')} />
        </SimpleGrid>
        {c.hazards.length > 0 && <Group gap="sm" mt="md">{c.hazards.map((h) => <Ghs key={h} code={h} size={36} />)}</Group>}
        {c.notes && <Text size="sm" mt="md" style={{ whiteSpace: 'pre-wrap' }}>{c.notes}</Text>}
      </Paper>

      <section>
        <Group justify="space-between" mb="xs">
          <Title order={4}>{t('gases.gauges')}</Title>
          {isStaff && <Button size="xs" variant="light" leftSection={<IconPlus size={14} />} onClick={() => setSensorOpen(true)}>{t('gases.addGauge')}</Button>}
        </Group>
        {c.channels.length === 0 && <Alert color="gray" variant="light">{t('gases.gaugeHelp')}</Alert>}
        <Stack>
          {c.channels.map((ch) => <SensorCard key={ch.id} sensor={ch} canManage={isStaff} canRecord={isMember} onChanged={refresh} />)}
        </Stack>
      </section>

      <section>
        <Title order={4} mb="xs">{t('inventory.history')}</Title>
        <Table fz="sm" verticalSpacing={4}>
          <Table.Tbody>
            {c.events?.map((e) => (
              <Table.Tr key={e.id}>
                <Table.Td style={{ whiteSpace: 'nowrap' }}>{dayjs(e.at).format('DD/MM/YY HH:mm')}</Table.Td>
                <Table.Td>{t(`gases.events.${e.kind}`)}</Table.Td>
                <Table.Td ta="right" style={{ fontVariantNumeric: 'tabular-nums' }}>{e.amount !== null && `${fmtNum(e.amount)} ${e.unit}`}</Table.Td>
                <Table.Td ta="right">{e.cost !== null && `R$ ${e.cost.toFixed(2)}`}</Table.Td>
                <Table.Td>{e.user}</Table.Td>
                <Table.Td c="dimmed">
                  {(e.supplier || e.order_number) && (
                    <Text span size="sm" c="dark" mr={6}>{e.supplier}{e.order_number && ` · ${t('gases.orderNo')} ${e.order_number}`}</Text>
                  )}
                  {e.note}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </section>

      <ContainerForm opened={editOpen} onClose={() => setEditOpen(false)} existing={c} onDeleted={() => navigate('/gases')} />
      <SensorModal opened={sensorOpen} onClose={() => setSensorOpen(false)} createUrl={`/gases/containers/${c.id}/sensors`} onSaved={refresh} />
      <EventModal c={c} kind={event} onClose={() => setEvent(null)} onDone={refresh} />
    </Stack>
  )
}

function EventModal({ c, kind, onClose, onDone }: { c: Container; kind: string | null; onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation()
  const [amount, setAmount] = useState<number | ''>('')
  const [unit, setUnit] = useState(c.capacity_unit)
  const [cost, setCost] = useState<number | ''>('')
  const [note, setNote] = useState('')
  const [at, setAt] = useState<string | null>(null)
  const [supplier, setSupplier] = useState('')
  const [orderNo, setOrderNo] = useState('')
  const withOrder = kind === 'ordered' || kind === 'delivered' || kind === 'refill' || kind === 'exchange'
  useEffect(() => {
    setAmount(''); setCost(''); setNote(''); setAt(null); setUnit(c.capacity_unit)
    // delivery of an open order: same company and order number, so nobody has to type them again
    const open = kind !== 'ordered' ? c.open_order : undefined
    setSupplier(open?.supplier || c.supplier)
    setOrderNo(open?.order_number ?? '')
  }, [kind, c.capacity_unit, c.supplier, c.open_order])
  const save = async () => {
    try {
      await api(`/gases/containers/${c.id}/events`, { json: { kind, amount: amount === '' ? null : amount, unit, cost: cost === '' ? null : cost, note, supplier: withOrder ? supplier : '', order_number: withOrder ? orderNo : '', at: at ? dayjs(at).toISOString() : null } })
      onDone()
      onClose()
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  return (
    <Modal opened={!!kind} onClose={onClose} title={kind ? `${t(`gases.events.${kind}`)} · ${c.code}` : ''}>
      <Stack>
        {kind && <Text size="sm" c="dimmed">{t(`gases.eventHelp.${kind}`)}</Text>}
        {withOrder && (
          <Group grow>
            <TextInput label={t('gases.company')} placeholder={t('gases.companyHint')} value={supplier} onChange={(e) => setSupplier(e.currentTarget.value)} />
            <TextInput label={t('gases.orderNumber')} placeholder={t('gases.optional')} value={orderNo} onChange={(e) => setOrderNo(e.currentTarget.value)} />
          </Group>
        )}
        {kind !== 'note' && (
          <Group grow>
            <NumberInput label={t('inventory.amount')} value={amount} onChange={(v) => setAmount(v === '' ? '' : Number(v))} min={0} decimalScale={3} />
            <TextInput label={t('inventory.unit')} value={unit} onChange={(e) => setUnit(e.currentTarget.value)} />
            <NumberInput label={t('maintenance.cost')} value={cost} onChange={(v) => setCost(v === '' ? '' : Number(v))} min={0} decimalScale={2} prefix="R$ " />
          </Group>
        )}
        <DateTimePicker label={t('gases.when')} placeholder={t('maintenance.now')} value={at} onChange={setAt} clearable maxDate={new Date()} valueFormat="DD/MM/YYYY HH:mm" />
        <Textarea label={t('inventory.note')} value={note} onChange={(e) => setNote(e.currentTarget.value)} autosize />
        <Button onClick={save}>{t('common.save')}</Button>
      </Stack>
    </Modal>
  )
}

const GASES = ['N2', 'LN2', 'He', 'LHe', 'Ar', 'O2', 'H2', 'CO2', 'Ar/H2 5%', 'N2/H2 5%', 'Ar/O2', 'CH4', 'C2H2', 'NH3', 'SF6', 'Ne', 'Kr', 'Xe', 'Ar com 10% CH4 (P-10)', 'Ar líquido']
const GAS_HAZARDS: Record<string, string[]> = { H2: ['GHS02', 'GHS04'], CH4: ['GHS02', 'GHS04'], C2H2: ['GHS02', 'GHS04'], O2: ['GHS03', 'GHS04'], NH3: ['GHS02', 'GHS04', 'GHS05', 'GHS06', 'GHS09'], 'Ar/H2 5%': ['GHS04'] }

function ContainerForm({ opened, onClose, existing, onDeleted }: { opened: boolean; onClose: () => void; existing?: Container; onDeleted?: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const { staff } = useStaffLabs()
  const locs = useQuery({ queryKey: ['inv-locs'], queryFn: () => api<{ id: number; lab_id: number; path: string }[]>('/inventory/locations') })
  const eqs = useQuery({ queryKey: ['equipment-list-all'], queryFn: () => api<{ id: number; name: string; lab: { id: number } }[]>('/equipment') })
  const blank = { lab_id: staff[0]?.id ?? null, kind: 'cylinder', gas: '', purity: '', supplier: '', serial_number: '', capacity: null as number | null, capacity_unit: 'L', rented: false, return_by: null as string | null, test_due: null as string | null, location_id: null as number | null, equipment_id: null as number | null, hazards: ['GHS04'] as string[], status: 'in_use', notes: '' }
  const [v, setV] = useState(blank)
  useEffect(() => {
    if (!opened) return
    if (existing) setV({ ...blank, ...existing, equipment_id: existing.equipment?.id ?? null } as typeof blank)
    else setV({ ...blank, lab_id: staff[0]?.id ?? null })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened])
  const set = (k: keyof typeof blank, x: unknown) => setV((o) => ({ ...o, [k]: x }))
  const cryo = v.kind === 'dewar' || v.kind === 'tank'
  const save = async () => {
    try {
      const out = existing
        ? await api<Container>(`/gases/containers/${existing.id}`, { method: 'PUT', json: v })
        : await api<Container>('/gases/containers', { json: v })
      qc.invalidateQueries({ queryKey: ['gas-containers'] })
      qc.invalidateQueries({ queryKey: ['gas-summary'] })
      qc.setQueryData(['gas', out.id], out)
      onClose()
      if (!existing) navigate(`/gases/${out.id}`)
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  return (
    <Modal opened={opened} onClose={onClose} title={existing ? t('common.edit') : t('gases.new')} size="lg">
      <Stack>
        <SegmentedControl value={v.kind} onChange={(k) => setV((o) => ({ ...o, kind: k, hazards: k === 'dewar' || k === 'tank' ? [] : o.hazards }))} data={(['cylinder', 'dewar', 'tank', 'line', 'generator'] as const).map((k) => ({ value: k, label: t(`gases.kinds.${k}`) }))} />
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <Select label={t('gases.gas')} data={GASES} value={v.gas || null} searchable
            onChange={(g) => setV((o) => ({ ...o, gas: g ?? '', hazards: g && GAS_HAZARDS[g] ? GAS_HAZARDS[g] : o.hazards, capacity_unit: g?.startsWith('L') ? 'L' : o.capacity_unit }))}
            onSearchChange={(s) => s && !GASES.includes(s) && set('gas', s)} required />
          <Select label={t('equipment.lab')} data={staff.map((l) => ({ value: String(l.id), label: `${l.code} · ${l.name}` }))} value={v.lab_id ? String(v.lab_id) : null} onChange={(x) => set('lab_id', Number(x))} disabled={!!existing} allowDeselect={false} />
          <TextInput label={t('inventory.purity')} placeholder="5.0 / 99,999 %" value={v.purity} onChange={(e) => set('purity', e.currentTarget.value)} />
          <TextInput label={t('inventory.supplier')} placeholder="White Martins, Air Liquide, Linde…" value={v.supplier} onChange={(e) => set('supplier', e.currentTarget.value)} />
          <TextInput label={t('gases.serial')} value={v.serial_number} onChange={(e) => set('serial_number', e.currentTarget.value)} />
          <Group grow>
            <NumberInput label={t('gases.capacity')} value={v.capacity ?? ''} onChange={(x) => set('capacity', x === '' ? null : Number(x))} min={0} />
            <Select label={t('inventory.unit')} data={['L', 'm³', 'kg', 'bar']} value={v.capacity_unit} onChange={(x) => set('capacity_unit', x)} allowDeselect={false} />
          </Group>
          <Select label={t('inventory.location')} clearable data={(locs.data ?? []).filter((l) => l.lab_id === v.lab_id).map((l) => ({ value: String(l.id), label: l.path }))} value={v.location_id ? String(v.location_id) : null} onChange={(x) => set('location_id', x ? Number(x) : null)} />
          <Select label={t('gases.connectedTo')} clearable searchable data={(eqs.data ?? []).map((e) => ({ value: String(e.id), label: e.name }))} value={v.equipment_id ? String(v.equipment_id) : null} onChange={(x) => set('equipment_id', x ? Number(x) : null)} />
          <Select label={t('gases.statusLabel')} data={(['in_use', 'full', 'empty', 'ordered', 'returned'] as const).map((s) => ({ value: s, label: t(`gases.status.${s}`) }))} value={v.status} onChange={(x) => set('status', x)} allowDeselect={false} />
          {!cryo && <DateInput label={t('gases.testDue')} value={v.test_due} onChange={(x) => set('test_due', x)} clearable valueFormat="DD/MM/YYYY" />}
        </SimpleGrid>
        <Group>
          <Switch label={t('gases.rented')} checked={v.rented} onChange={(e) => set('rented', e.currentTarget.checked)} />
          {v.rented && <DateInput label={t('gases.returnBy')} value={v.return_by} onChange={(x) => set('return_by', x)} clearable valueFormat="DD/MM/YYYY" />}
        </Group>
        <Group gap="md">
          {['GHS02', 'GHS03', 'GHS04', 'GHS05', 'GHS06'].map((h) => (
            <Checkbox key={h} label={<Group gap={4}><Ghs code={h} size={22} /><Text size="xs">{t(`inventory.ghs.${h}`)}</Text></Group>}
              checked={v.hazards.includes(h)} onChange={(e) => set('hazards', e.currentTarget.checked ? [...v.hazards, h] : v.hazards.filter((x) => x !== h))} />
          ))}
        </Group>
        {cryo && <Alert color="blue" variant="light">{t('gases.cryoSafety')}</Alert>}
        <Textarea label={t('inventory.notesLabel')} value={v.notes} onChange={(e) => set('notes', e.currentTarget.value)} autosize />
        <Group justify="space-between">
          {existing ? (
            <Anchor c="red" size="sm" onClick={async () => {
              if (!confirm(t('gases.confirmDelete', { code: existing.code }))) return
              await api(`/gases/containers/${existing.id}`, { method: 'DELETE' })
              qc.invalidateQueries({ queryKey: ['gas-containers'] })
              onClose()
              onDeleted?.()
            }}>{t('labs.remove')}</Anchor>
          ) : <span />}
          <Button onClick={save} disabled={!v.gas || !v.lab_id}>{t('common.save')}</Button>
        </Group>
      </Stack>
    </Modal>
  )
}

// ================================================================ LN2 / LHe requests

function Requests() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const { staff, member } = useStaffLabs()
  const [newOpen, setNewOpen] = useState(false)
  const [delivering, setDelivering] = useState<CryoReq | null>(null)
  const reqs = useQuery({ queryKey: ['cryo-requests'], queryFn: () => api<CryoReq[]>('/gases/requests') })
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['cryo-requests'] })
    qc.invalidateQueries({ queryKey: ['gas-summary'] })
    qc.invalidateQueries({ queryKey: ['gas'] })
  }
  const color = { requested: 'blue', delivered: 'green', cancelled: 'gray' }
  return (
    <Stack>
      <Group justify="space-between">
        <Text size="sm" c="dimmed">{t('gases.requestsHelp')}</Text>
        {member.length > 0 && <Button leftSection={<IconSnowflake size={16} />} onClick={() => setNewOpen(true)}>{t('gases.newRequest')}</Button>}
      </Group>
      <Table.ScrollContainer minWidth={700}>
        <Table verticalSpacing="xs">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('gases.gas')}</Table.Th>
              <Table.Th>{t('gases.neededBy')}</Table.Th>
              <Table.Th>{t('gases.requestedBy')}</Table.Th>
              <Table.Th>{t('gases.purpose')}</Table.Th>
              <Table.Th>{t('gases.statusLabel')}</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {reqs.data?.map((r) => (
              <Table.Tr key={r.id}>
                <Table.Td><Text fw={600}>{fmtNum(r.amount)} {r.unit} <Formula f={r.gas} /></Text><Text size="xs" c="dimmed">{r.lab_code}</Text></Table.Td>
                <Table.Td>{r.needed_by ? dayjs(r.needed_by).format('ddd DD/MM HH:mm') : '—'}</Table.Td>
                <Table.Td>{r.requested_by?.name}</Table.Td>
                <Table.Td><Text size="sm">{r.purpose}</Text></Table.Td>
                <Table.Td>
                  <Badge color={color[r.status]} variant="light">{t(`gases.reqStatus.${r.status}`)}</Badge>
                  {r.status === 'delivered' && <Text size="xs" c="dimmed">{fmtNum(r.delivered_amount)} {r.unit} · {r.handled_by}{r.source && ` · ${r.source.code}`}</Text>}
                </Table.Td>
                <Table.Td>
                  {r.status === 'requested' && (
                    <Group gap={4} wrap="nowrap">
                      {staff.some((l) => l.id === r.lab_id) && <Button size="compact-xs" color="green" onClick={() => setDelivering(r)}>{t('gases.deliver')}</Button>}
                      <Button size="compact-xs" variant="subtle" color="gray" onClick={() => api(`/gases/requests/${r.id}/cancel`, { method: 'POST' }).then(refresh).catch((e) => notifications.show({ color: 'red', message: (e as Error).message }))}>{t('common.cancel')}</Button>
                    </Group>
                  )}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {reqs.data?.length === 0 && <Text c="dimmed" ta="center">{t('gases.noRequests')}</Text>}
      <RequestModal opened={newOpen} onClose={() => setNewOpen(false)} onDone={refresh} />
      <DeliverModal r={delivering} onClose={() => setDelivering(null)} onDone={refresh} />
    </Stack>
  )
}

function RequestModal({ opened, onClose, onDone }: { opened: boolean; onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation()
  const { member } = useStaffLabs()
  const [v, setV] = useState({ lab_id: null as number | null, gas: 'LN2', amount: 10 as number | '', unit: 'L', needed_by: null as string | null, purpose: '' })
  useEffect(() => { if (opened) setV((o) => ({ ...o, lab_id: o.lab_id ?? member[0]?.id ?? null, purpose: '', needed_by: null })) }, [opened, member])
  const save = async () => {
    try {
      await api('/gases/requests', { json: { ...v, needed_by: v.needed_by ? dayjs(v.needed_by).toISOString() : null } })
      onDone()
      onClose()
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  return (
    <Modal opened={opened} onClose={onClose} title={t('gases.newRequest')}>
      <Stack>
        <Select label={t('equipment.lab')} data={member.map((l) => ({ value: String(l.id), label: `${l.code} · ${l.name}` }))} value={v.lab_id ? String(v.lab_id) : null} onChange={(x) => setV({ ...v, lab_id: Number(x) })} allowDeselect={false} />
        <SegmentedControl value={v.gas} onChange={(g) => setV({ ...v, gas: g })} data={[{ value: 'LN2', label: t('gases.ln2') }, { value: 'LHe', label: t('gases.lhe') }, { value: 'LAr', label: t('gases.lar') }]} />
        <Group grow>
          <NumberInput label={t('inventory.amount')} value={v.amount} onChange={(x) => setV({ ...v, amount: x === '' ? '' : Number(x) })} min={0.1} decimalScale={1} data-autofocus />
          <Select label={t('inventory.unit')} data={['L', 'kg']} value={v.unit} onChange={(x) => setV({ ...v, unit: x ?? 'L' })} allowDeselect={false} />
        </Group>
        <DateTimePicker label={t('gases.neededBy')} value={v.needed_by} onChange={(x) => setV({ ...v, needed_by: x })} minDate={new Date()} clearable valueFormat="DD/MM/YYYY HH:mm" />
        <TextInput label={t('gases.purpose')} placeholder={t('gases.purposePlaceholder')} value={v.purpose} onChange={(e) => setV({ ...v, purpose: e.currentTarget.value })} />
        <Button onClick={save} disabled={!v.amount || !v.lab_id}>{t('gases.send')}</Button>
      </Stack>
    </Modal>
  )
}

function DeliverModal({ r, onClose, onDone }: { r: CryoReq | null; onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation()
  const tanks = useQuery({ queryKey: ['gas-containers', r?.lab_id], queryFn: () => api<Container[]>(`/gases/containers?lab_id=${r!.lab_id}`), enabled: !!r })
  const [amount, setAmount] = useState<number | ''>('')
  const [src, setSrc] = useState<string | null>(null)
  useEffect(() => { if (r) { setAmount(r.amount); setSrc(null) } }, [r])
  const sources = (tanks.data ?? []).filter((c) => c.kind === 'tank' || c.kind === 'dewar' || c.kind === 'generator')
  return (
    <Modal opened={!!r} onClose={onClose} title={t('gases.deliver')}>
      <Stack>
        <NumberInput label={`${t('gases.delivered')} (${r?.unit})`} value={amount} onChange={(x) => setAmount(x === '' ? '' : Number(x))} min={0} decimalScale={1} />
        <Select label={t('gases.fromTank')} clearable data={sources.map((c) => ({ value: String(c.id), label: `${c.code} · ${c.gas}` }))} value={src} onChange={setSrc} />
        <Button color="green" onClick={async () => {
          try {
            await api(`/gases/requests/${r!.id}/deliver`, { json: { delivered_amount: amount === '' ? null : amount, source_id: src ? Number(src) : null } })
            onDone()
            onClose()
          } catch (e) {
            notifications.show({ color: 'red', message: (e as Error).message })
          }
        }}>{t('gases.markDelivered')}</Button>
      </Stack>
    </Modal>
  )
}
