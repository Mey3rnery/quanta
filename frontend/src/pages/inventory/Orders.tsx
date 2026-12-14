// Purchase orders: ask → technician approves (choosing a quote) → bought → received (goes into the inventory).
import {
  ActionIcon, Anchor, Badge, Button, Divider, Drawer, FileInput, Group, Modal, NumberInput, Paper, SegmentedControl,
  Select, SimpleGrid, Stack, Table, Text, Textarea, TextInput, Title, Tooltip,
} from '@mantine/core'
import { DateInput } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { IconCheck, IconDownload, IconPackageImport, IconPaperclip, IconPlus, IconShoppingCart, IconTrash, IconX } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import i18n from 'i18next'
import { Link, useSearchParams } from 'react-router-dom'
import { api, qs } from '../../api'
import { useLabs } from '../../components/common'
import { fmtDate } from '../../i18n'
import { attempt } from '../research/usePlan'
import { CATEGORIES, useGrants } from '../team/Funds'
import { useProjects } from '../notebook/EntryList'

export interface Quote { id: number; supplier: string; price: number; notes: string; chosen: boolean; filename: string; created_at: string }
export interface Order {
  id: number; lab_id: number; lab_code: string; item_id: number | null; item: { id: number; code: string; name: string } | null
  kind: string; name: string; cas: string; quantity: number; unit: string; packages: number; supplier: string; catalog_number: string
  price: number | null; currency: string; project_id: number | null; grant_id: number | null; grant_category: string; reason: string; reference: string; status: string; status_note: string
  requested_by: string; decided_by: string | null; created_at: string; approved_at: string | null; ordered_at: string | null; received_at: string | null
  quotes: Quote[]; can_edit: boolean; can_decide: boolean; can_receive: boolean; can_cancel: boolean
}

export const ORDER_COLOR: Record<string, string> = { requested: 'yellow', approved: 'blue', ordered: 'indigo', received: 'green', cancelled: 'gray' }
const KINDS = ['chemical', 'material', 'consumable', 'part', 'sample', 'radioactive', 'software']
export const money = (v: number | null | undefined, cur = 'BRL') =>
  v == null ? '—' : v.toLocaleString(i18n.language, { style: 'currency', currency: cur, maximumFractionDigits: 2 })

export default function Orders() {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()
  const filter = params.get('f') ?? 'open'
  const labs = useLabs()
  const [labId, setLabId] = useState<string | null>(null)
  const q = useQuery({
    queryKey: ['orders', filter, labId],
    queryFn: () => api<Order[]>('/inventory/orders' + qs({ lab_id: labId ?? undefined, status: filter === 'open' ? 'open' : undefined, mine: filter === 'mine' ? 'true' : undefined })),
  })
  const openId = Number(params.get('open')) || null
  const newFor = params.get('new')
  const setP = (k: string, v: string | null) => { const n = new URLSearchParams(params); if (v) n.set(k, v); else n.delete(k); setParams(n, { replace: true }) }

  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <div>
          <Title order={2}>{t('orders.title')}</Title>
          <Text c="dimmed" size="sm">{t('orders.subtitle')}</Text>
        </div>
        <Group>
          <Button leftSection={<IconPlus size={16} />} onClick={() => setP('new', 'blank')}>{t('orders.new')}</Button>
        </Group>
      </Group>
      <Group>
        <SegmentedControl value={filter} onChange={(v) => setP('f', v === 'open' ? null : v)}
          data={[{ value: 'open', label: t('orders.filter.open') }, { value: 'mine', label: t('orders.filter.mine') }, { value: 'all', label: t('orders.filter.all') }]} />
        {(labs.data ?? []).length > 1 && <Select placeholder={t('equipment.allLabs')} clearable w={160} data={(labs.data ?? []).map((l) => ({ value: String(l.id), label: l.code }))} value={labId} onChange={setLabId} />}
      </Group>
      <Table.ScrollContainer minWidth={760}>
        <Table highlightOnHover verticalSpacing="xs">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>#</Table.Th><Table.Th>{t('orders.item')}</Table.Th><Table.Th>{t('inventory.quantity')}</Table.Th>
              <Table.Th>{t('inventory.supplier')}</Table.Th><Table.Th>{t('orders.price')}</Table.Th><Table.Th>{t('orders.status')}</Table.Th>
              <Table.Th>{t('orders.requestedBy')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {(q.data ?? []).map((o) => (
              <Table.Tr key={o.id} style={{ cursor: 'pointer' }} onClick={() => setP('open', String(o.id))}>
                <Table.Td c="dimmed">{o.id}</Table.Td>
                <Table.Td><Text size="sm" fw={500}>{o.name}</Text>{o.cas && <Text size="xs" c="dimmed">CAS {o.cas}</Text>}</Table.Td>
                <Table.Td>{o.packages > 1 ? `${o.packages} × ` : ''}{o.quantity} {o.unit}</Table.Td>
                <Table.Td>{o.supplier || <Text span c="dimmed" size="sm">{o.quotes.length ? t('orders.nQuotes', { n: o.quotes.length }) : '—'}</Text>}</Table.Td>
                <Table.Td>{money(o.price, o.currency)}</Table.Td>
                <Table.Td><Badge color={ORDER_COLOR[o.status]} variant="light">{t(`orders.statuses.${o.status}`)}</Badge></Table.Td>
                <Table.Td><Text size="sm">{o.requested_by}</Text><Text size="xs" c="dimmed">{fmtDate(o.created_at, false)}</Text></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {q.data?.length === 0 && <Text c="dimmed" ta="center">{t('orders.none')}</Text>}
      {openId && <OrderDrawer id={openId} onClose={() => setP('open', null)} />}
      {newFor && <OrderForm itemId={newFor === 'blank' ? null : Number(newFor)} onClose={(id) => { const n = new URLSearchParams(params); n.delete('new'); if (id) n.set('open', String(id)); setParams(n, { replace: true }) }} />}
    </Stack>
  )
}

/** New order (optionally "buy more of" an inventory item) or edit of an open one. */
function OrderForm({ itemId, order, onClose }: { itemId?: number | null; order?: Order; onClose: (id?: number) => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const labs = useLabs()
  const projects = useProjects()
  const mine = (labs.data ?? []).filter((l) => l.my_role)
  const base = useQuery({
    queryKey: ['inv-item', String(itemId)], enabled: !!itemId,
    queryFn: () => api<{ id: number; lab_id: number; kind: string; name: string; cas: string; unit: string; supplier: string; catalog_number: string; project_id: number | null }>(`/inventory/items/${itemId}`),
  })
  const b = base.data
  const [v, setV] = useState<Record<string, unknown>>(order ? { ...order } : {})
  const val = (k: string, dflt: unknown = '') => (k in v ? v[k] : (b as Record<string, unknown> | undefined)?.[k] ?? dflt)
  const set = (k: string, x: unknown) => setV((o) => ({ ...o, [k]: x }))
  const labId = val('lab_id', mine.length === 1 ? mine[0].id : null)
  const [busy, setBusy] = useState(false)
  if (itemId && !b) return null

  const save = async () => {
    const body = {
      lab_id: Number(labId), item_id: order ? order.item_id : itemId ?? null, kind: val('kind', 'chemical'), name: val('name'), cas: val('cas'),
      quantity: Number(val('quantity', 1)), unit: val('unit', 'g'), packages: Number(val('packages', 1)), supplier: val('supplier'),
      catalog_number: val('catalog_number'), price: v.price === '' ? null : (val('price', null) as number | null), currency: 'BRL',
      project_id: val('project_id', null), reason: val('reason'), reference: val('reference'),
    }
    setBusy(true)
    try {
      const o = await api<Order>(order ? `/inventory/orders/${order.id}` : '/inventory/orders', { method: order ? 'PUT' : 'POST', json: body })
      qc.invalidateQueries({ queryKey: ['orders'] })
      qc.invalidateQueries({ queryKey: ['order', o.id] })
      if (!order) notifications.show({ color: 'green', message: t('orders.sent') })
      onClose(o.id)
    } catch (e) { notifications.show({ color: 'red', message: (e as Error).message }) } finally { setBusy(false) }
  }

  return (
    <Modal opened onClose={() => onClose()} title={order ? t('orders.edit') : itemId ? t('orders.buyMore', { name: b?.name }) : t('orders.new')} size="lg">
      <Stack>
        {!order && !itemId && mine.length > 1 && <Select label={t('equipment.lab')} data={mine.map((l) => ({ value: String(l.id), label: l.code }))} value={labId ? String(labId) : null} onChange={(x) => set('lab_id', Number(x))} />}
        <Group grow>
          <TextInput label={t('orders.item')} required value={String(val('name'))} onChange={(e) => set('name', e.currentTarget.value)} />
          <Select label={t('orders.kind')} data={KINDS.map((k) => ({ value: k, label: t(`inventory.kinds.${k}`) }))} value={String(val('kind', 'chemical'))} onChange={(x) => set('kind', x)} />
        </Group>
        <Group grow>
          <TextInput label="CAS" value={String(val('cas'))} onChange={(e) => set('cas', e.currentTarget.value)} />
          <TextInput label={t('inventory.supplier')} value={String(val('supplier'))} onChange={(e) => set('supplier', e.currentTarget.value)} />
          <TextInput label={t('orders.catalog')} value={String(val('catalog_number'))} onChange={(e) => set('catalog_number', e.currentTarget.value)} />
        </Group>
        <Group grow>
          <NumberInput label={t('orders.perPackage')} min={0} decimalSeparator="," value={val('quantity', 1) as number} onChange={(x) => set('quantity', x)} />
          <TextInput label={t('inventory.unit')} value={String(val('unit', 'g'))} onChange={(e) => set('unit', e.currentTarget.value)} />
          <NumberInput label={t('orders.packages')} min={1} value={val('packages', 1) as number} onChange={(x) => set('packages', x)} />
          <NumberInput label={t('orders.estimate')} min={0} decimalScale={2} decimalSeparator="," prefix="R$ " value={(val('price', '') as number) ?? ''} onChange={(x) => set('price', x)} />
        </Group>
        <Select label={t('orders.project')} clearable data={(projects.data ?? []).map((p) => ({ value: String(p.id), label: p.name }))} value={val('project_id', null) ? String(val('project_id')) : null} onChange={(x) => set('project_id', x ? Number(x) : null)} />
        <Textarea label={t('orders.reason')} autosize minRows={2} value={String(val('reason'))} onChange={(e) => set('reason', e.currentTarget.value)} />
        <Group justify="flex-end">
          <Button variant="default" onClick={() => onClose()}>{t('common.cancel')}</Button>
          <Button loading={busy} disabled={!val('name') || !labId} onClick={save}>{order ? t('common.save') : t('orders.send')}</Button>
        </Group>
      </Stack>
    </Modal>
  )
}

function OrderDrawer({ id, onClose }: { id: number; onClose: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['order', id], queryFn: () => api<Order>(`/inventory/orders/${id}`) })
  const [editing, setEditing] = useState(false)
  const [action, setAction] = useState<string | null>(null)
  const [quote, setQuote] = useState<{ supplier: string; price: number | string; notes: string; file: File | null }>({ supplier: '', price: '', notes: '', file: null })
  const o = q.data
  const grants = useGrants(!!o?.can_decide || !!o?.grant_id)
  const funds = (grants.data ?? []).filter((g) => g.lab_id === o?.lab_id && (!g.closed || g.id === o.grant_id))
  const charge = async (grant_id: number | null, category: string) => { await attempt(api(`/team/orders/${id}/grant`, { method: 'PUT', json: { grant_id, category } })); refresh(); qc.invalidateQueries({ queryKey: ['grants'] }) }
  const refresh = () => { qc.invalidateQueries({ queryKey: ['order', id] }); qc.invalidateQueries({ queryKey: ['orders'] }) }
  const addQuote = async () => {
    const fd = new FormData()
    fd.append('supplier', quote.supplier)
    fd.append('price', String(quote.price))
    fd.append('notes', quote.notes)
    if (quote.file) fd.append('file', quote.file)
    try {
      await api(`/inventory/orders/${id}/quotes`, { method: 'POST', body: fd })
      setQuote({ supplier: '', price: '', notes: '', file: null })
      refresh()
    } catch (e) { notifications.show({ color: 'red', message: (e as Error).message }) }
  }
  const delQuote = (qid: number) => api(`/inventory/orders/${id}/quotes/${qid}`, { method: 'DELETE' }).then(refresh)

  return (
    <Drawer opened onClose={onClose} position="right" size="lg" title={o ? `#${o.id} · ${o.name}` : ''}>
      {o && (
        <Stack>
          <Group gap="xs">
            <Badge color={ORDER_COLOR[o.status]} size="lg" variant="light">{t(`orders.statuses.${o.status}`)}</Badge>
            <Text size="sm" c="dimmed">{o.lab_code}</Text>
            {o.item && <Anchor component={Link} to={`/inventory/${o.item.id}`} size="sm">{o.item.code}</Anchor>}
          </Group>
          <SimpleGrid cols={2} spacing="xs">
            <Info label={t('inventory.quantity')} value={`${o.packages > 1 ? `${o.packages} × ` : ''}${o.quantity} ${o.unit}`} />
            <Info label="CAS" value={o.cas || '—'} />
            <Info label={t('inventory.supplier')} value={[o.supplier, o.catalog_number].filter(Boolean).join(' · ') || '—'} />
            <Info label={t('orders.price')} value={money(o.price, o.currency)} />
            <Info label={t('orders.requestedBy')} value={`${o.requested_by} · ${fmtDate(o.created_at)}`} />
            {o.reference && <Info label={t('orders.reference')} value={o.reference} />}
          </SimpleGrid>
          {o.reason && <Paper withBorder p="xs"><Text size="xs" c="dimmed">{t('orders.reason')}</Text><Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>{o.reason}</Text></Paper>}
          {o.status_note && <Text size="sm" fs="italic">“{o.status_note}”{o.decided_by && ` — ${o.decided_by}`}</Text>}
          <Text size="xs" c="dimmed">
            {[o.approved_at && `${t('orders.statuses.approved')} ${fmtDate(o.approved_at)}`, o.ordered_at && `${t('orders.statuses.ordered')} ${fmtDate(o.ordered_at)}`,
              o.received_at && `${t('orders.statuses.received')} ${fmtDate(o.received_at)}`].filter(Boolean).join(' · ')}
          </Text>

          {funds.length > 0 && (
            <Group grow>
              <Select size="xs" label={t('fund.charge')} clearable value={o.grant_id ? String(o.grant_id) : null} data={funds.map((g) => ({ value: String(g.id), label: `${g.name} (${money(g.left, g.currency)})` }))} onChange={(v) => charge(v ? Number(v) : null, o.grant_category)} />
              <Select size="xs" label={t('fund.category')} allowDeselect={false} disabled={!o.grant_id} value={o.grant_category} data={CATEGORIES.map((c) => ({ value: c, label: t(`fund.categories.${c}`) }))} onChange={(v) => charge(o.grant_id, v!)} />
            </Group>
          )}

          <Divider label={t('orders.quotes', { n: o.quotes.length })} labelPosition="left" />
          {o.quotes.length === 0 && <Text size="sm" c="dimmed">{t('orders.noQuotes')}</Text>}
          {o.quotes.map((x) => (
            <Group key={x.id} justify="space-between" wrap="nowrap">
              <div>
                <Group gap={6}>
                  <Text size="sm" fw={600}>{x.supplier}</Text>
                  <Text size="sm">{money(x.price, o.currency)}</Text>
                  {x.chosen && <Badge size="xs" color="green">{t('orders.chosen')}</Badge>}
                  {x.price === Math.min(...o.quotes.map((y) => y.price)) && o.quotes.length > 1 && <Badge size="xs" variant="outline">{t('orders.cheapest')}</Badge>}
                </Group>
                {x.notes && <Text size="xs" c="dimmed">{x.notes}</Text>}
              </div>
              <Group gap={4} wrap="nowrap">
                {x.filename && <Tooltip label={x.filename}><ActionIcon variant="subtle" component="a" href={`/api/inventory/orders/${o.id}/quotes/${x.id}/file`} target="_blank"><IconPaperclip size={16} /></ActionIcon></Tooltip>}
                {o.can_edit && !(x.chosen && o.status !== 'requested') && <ActionIcon variant="subtle" color="gray" onClick={() => delQuote(x.id)}><IconTrash size={14} /></ActionIcon>}
              </Group>
            </Group>
          ))}
          {o.can_edit && (
            <Paper withBorder p="xs">
              <Group grow align="flex-end" gap="xs">
                <TextInput size="xs" label={t('inventory.supplier')} value={quote.supplier} onChange={(e) => setQuote({ ...quote, supplier: e.currentTarget.value })} />
                <NumberInput size="xs" label={t('orders.price')} min={0} decimalScale={2} decimalSeparator="," prefix="R$ " value={quote.price} onChange={(x) => setQuote({ ...quote, price: x })} />
              </Group>
              <Group grow align="flex-end" gap="xs" mt={4}>
                <TextInput size="xs" label={t('orders.quoteNotes')} value={quote.notes} onChange={(e) => setQuote({ ...quote, notes: e.currentTarget.value })} />
                <FileInput size="xs" label={t('orders.quoteFile')} clearable value={quote.file} onChange={(f) => setQuote({ ...quote, file: f })} />
              </Group>
              <Group justify="flex-end" mt="xs">
                <Button size="xs" variant="light" leftSection={<IconPlus size={14} />} disabled={!quote.supplier || quote.price === ''} onClick={addQuote}>{t('orders.addQuote')}</Button>
              </Group>
            </Paper>
          )}

          <Divider />
          <Group>
            {o.can_decide && o.status === 'requested' && <Button color="blue" leftSection={<IconCheck size={16} />} onClick={() => setAction('approve')}>{t('orders.approve')}</Button>}
            {o.can_decide && ['requested', 'approved'].includes(o.status) && <Button variant="light" leftSection={<IconShoppingCart size={16} />} onClick={() => setAction('ordered')}>{t('orders.markOrdered')}</Button>}
            {o.can_receive && <Button color="green" leftSection={<IconPackageImport size={16} />} onClick={() => setAction('receive')}>{t('orders.receive')}</Button>}
            {o.can_edit && <Button variant="default" onClick={() => setEditing(true)}>{t('common.edit')}</Button>}
            {o.can_cancel && <Button variant="subtle" color="red" leftSection={<IconX size={16} />} onClick={() => setAction('cancel')}>{t('orders.cancel')}</Button>}
          </Group>
          {editing && <OrderForm order={o} onClose={() => { setEditing(false); refresh() }} />}
          {action && <StepModal order={o} action={action} onClose={() => { setAction(null); refresh() }} />}
        </Stack>
      )}
    </Drawer>
  )
}

function Info({ label, value }: { label: string; value: string }) {
  return <div><Text size="xs" c="dimmed">{label}</Text><Text size="sm">{value}</Text></div>
}

function StepModal({ order: o, action, onClose }: { order: Order; action: string; onClose: () => void }) {
  const { t } = useTranslation()
  const locs = useQuery({ queryKey: ['inv-locs'], queryFn: () => api<{ id: number; lab_id: number; path: string }[]>('/inventory/locations') })
  const cheapest = [...o.quotes].sort((a, b) => a.price - b.price)[0]
  const [v, setV] = useState<Record<string, unknown>>({ quote_id: cheapest?.id ?? null, price: o.price ?? '' })
  const set = (k: string, x: unknown) => setV((s) => ({ ...s, [k]: x }))
  const [busy, setBusy] = useState(false)
  const go = async () => {
    setBusy(true)
    try {
      await api(`/inventory/orders/${o.id}/step`, { json: { action, ...v, price: v.price === '' || action === 'approve' || action === 'cancel' ? null : v.price, expiry_date: v.expiry_date || null } })
      onClose()
    } catch (e) { notifications.show({ color: 'red', message: (e as Error).message }) } finally { setBusy(false) }
  }
  return (
    <Modal opened onClose={onClose} title={t(`orders.steps.${action}`)}>
      <Stack>
        {action === 'approve' && o.quotes.length > 0 && (
          <Select label={t('orders.pickQuote')} data={o.quotes.map((x) => ({ value: String(x.id), label: `${x.supplier} — ${money(x.price, o.currency)}` }))}
            value={v.quote_id ? String(v.quote_id) : null} onChange={(x) => set('quote_id', x ? Number(x) : null)} />
        )}
        {action === 'ordered' && <TextInput label={t('orders.reference')} placeholder={t('orders.referenceHint')} value={String(v.reference ?? '')} onChange={(e) => set('reference', e.currentTarget.value)} />}
        {(action === 'ordered' || action === 'receive') && <NumberInput label={t('orders.finalPrice')} min={0} decimalScale={2} decimalSeparator="," prefix="R$ " value={v.price as number} onChange={(x) => set('price', x)} />}
        {action === 'receive' && (
          <>
            <Text size="sm" c="dimmed">{o.item ? t('orders.receiveInto', { code: o.item.code }) : t('orders.receiveNew')}</Text>
            <Select label={t('inventory.location')} clearable data={(locs.data ?? []).filter((l) => l.lab_id === o.lab_id).map((l) => ({ value: String(l.id), label: l.path }))}
              value={v.location_id ? String(v.location_id) : null} onChange={(x) => set('location_id', x ? Number(x) : null)} />
            <Group grow>
              <TextInput label={t('inventory.lot')} value={String(v.lot ?? '')} onChange={(e) => set('lot', e.currentTarget.value)} />
              <DateInput label={t('inventory.expiry')} valueFormat="DD/MM/YYYY" clearable value={(v.expiry_date as string) ?? null} onChange={(x) => set('expiry_date', x)} />
            </Group>
          </>
        )}
        <Textarea label={t('orders.note')} autosize minRows={2} value={String(v.note ?? '')} onChange={(e) => set('note', e.currentTarget.value)} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>{t('common.cancel')}</Button>
          <Button loading={busy} color={action === 'cancel' ? 'red' : action === 'receive' ? 'green' : 'blue'} onClick={go}>{t(`orders.steps.${action}`)}</Button>
        </Group>
      </Stack>
    </Modal>
  )
}

export function OrdersCsvLink({ start, end, labId }: { start: string; end: string; labId?: string | null }) {
  const { t } = useTranslation()
  return <Button variant="default" leftSection={<IconDownload size={16} />} component="a" href={`/api/inventory/orders.csv${qs({ start, end, lab_id: labId ?? undefined })}`}>{t('orders.csv')}</Button>
}
