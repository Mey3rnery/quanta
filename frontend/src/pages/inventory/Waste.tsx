// Chemical waste: the bottles being filled, what was poured into each, and the warning before mixing what must not be mixed.
import { ActionIcon, Alert, Anchor, Badge, Button, Checkbox, Group, Modal, NumberInput, Paper, Progress, SegmentedControl, Select, SimpleGrid, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconAlertTriangle, IconDownload, IconPlus, IconTrash } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router-dom'
import { api, qs } from '../../api'
import { show } from '../../components/base/formula'
import { useLabs } from '../../components/common'
import { type RefHit, RefSelect } from '../../components/links'
import i18n from '../../i18n'
import { Ghs, type InvItem } from './Inventory'

interface Content { id: number; item_id: number | null; name: string; amount: number; unit: string; warnings: string[]; user: string; user_id: number; created_at: string }
export type Bottle = InvItem & { contents: Content[] }
const num = (v: number) => show(v, i18n.language)
const GHS = ['GHS01', 'GHS02', 'GHS03', 'GHS05', 'GHS06', 'GHS07', 'GHS08', 'GHS09']

function Level({ b }: { b: InvItem }) {
  const { t } = useTranslation()
  const cap = Number(b.extra.capacity ?? 0), p = cap ? (100 * b.quantity) / cap : 0
  return (
    <div>
      <Text size="sm">{t('waste.level', { v: num(b.quantity), cap: num(cap), u: b.unit })}</Text>
      <Progress value={Math.min(100, p)} color={p > 95 ? 'red' : p > 80 ? 'orange' : 'teal'} mt={4} aria-label={t('waste.level', { v: num(b.quantity), cap: num(cap), u: b.unit })} />
      {p > 80 && !b.extra.closed && <Text size="xs" c="orange" mt={2}>{t('waste.almost')}</Text>}
    </div>
  )
}

export default function WastePage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const labs = useLabs()
  const [lab, setLab] = useState<string | null>(null)
  const [done, setDone] = useState('open')
  const [creating, create] = useDisclosure()
  const params = qs({ lab_id: lab, collected: done === 'done' ? 'true' : undefined })
  const q = useQuery({ queryKey: ['inv-waste', lab, done], queryFn: () => api<Bottle[]>(`/inventory/waste${params}`) })
  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <div>
          <Title order={2}>{t('waste.title')}</Title>
          <Text c="dimmed" size="sm">{t('waste.subtitle')}</Text>
        </div>
        <Group>
          <Button variant="default" component="a" href={`/api/inventory/waste.csv${params}`} leftSection={<IconDownload size={16} />}>{t('waste.report')}</Button>
          {labs.data?.some((l) => l.my_role) && <Button leftSection={<IconPlus size={16} />} onClick={create.open}>{t('waste.new')}</Button>}
        </Group>
      </Group>
      <Group>
        <SegmentedControl value={done} onChange={setDone} data={[{ value: 'open', label: t('waste.open') }, { value: 'done', label: t('waste.collected') }]} />
        <Select placeholder={t('equipment.allLabs')} clearable data={(labs.data ?? []).map((l) => ({ value: String(l.id), label: l.code }))} value={lab} onChange={setLab} />
      </Group>
      {q.data?.length === 0 && <Text c="dimmed" ta="center" py="lg">{t(done === 'done' ? 'waste.noneDone' : 'waste.none')}</Text>}
      <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
        {q.data?.map((b) => (
          <Paper key={b.id} withBorder p="md" component={Link} to={`/inventory/${b.id}`} style={{ color: 'inherit', textDecoration: 'none' }}>
            <Group justify="space-between" wrap="nowrap"><Text fw={600} truncate>{b.name}</Text>{!!b.extra.closed && <Badge color="gray">{t('waste.closed')}</Badge>}</Group>
            <Text size="xs" c="dimmed" ff="monospace" mb="xs">{[b.code, b.location].filter(Boolean).join(' · ')}</Text>
            <Level b={b} />
            <Group gap={4} mt="xs">{b.hazards.map((h) => <Ghs key={h} code={h} size={24} />)}</Group>
            <Text size="sm" c="dimmed" mt="xs" lineClamp={2}>{[...new Set(b.contents.map((c) => c.name))].join(', ') || t('waste.empty')}</Text>
          </Paper>
        ))}
      </SimpleGrid>
      {creating && <NewBottle onClose={create.close} onDone={(b) => navigate(`/inventory/${b.id}`)} />}
    </Stack>
  )
}

function NewBottle({ onClose, onDone }: { onClose: () => void; onDone: (b: Bottle) => void }) {
  const { t } = useTranslation()
  const labs = useLabs()
  const mine = (labs.data ?? []).filter((l) => l.my_role)
  const locs = useQuery({ queryKey: ['inv-locs'], queryFn: () => api<{ id: number; lab_id: number; path: string }[]>('/inventory/locations') })
  const [v, setV] = useState({ lab: mine[0]?.id, name: '', capacity: 5 as number | '', unit: 'L', location: null as string | null })
  const lab = v.lab ?? mine[0]?.id
  const save = () => api<Bottle>('/inventory/waste', { json: { lab_id: lab, name: v.name, capacity: v.capacity, unit: v.unit, location_id: v.location ? Number(v.location) : null } }).then(onDone, (e) => notifications.show({ color: 'red', message: (e as Error).message }))
  return (
    <Modal opened onClose={onClose} title={t('waste.new')}>
      <Stack>
        <TextInput data-autofocus label={t('common.name')} placeholder={t('waste.nameHint')} value={v.name} onChange={(e) => setV({ ...v, name: e.currentTarget.value })} />
        <Group grow>
          <NumberInput label={t('waste.capacity')} value={v.capacity} min={0} onChange={(x) => setV({ ...v, capacity: x === '' ? '' : Number(x) })} />
          <Select label={t('inventory.unit')} data={['L', 'mL', 'kg', 'g']} value={v.unit} allowDeselect={false} onChange={(x) => setV({ ...v, unit: x! })} />
        </Group>
        {mine.length > 1 && <Select label={t('equipment.lab')} allowDeselect={false} data={mine.map((l) => ({ value: String(l.id), label: l.name }))} value={String(lab)} onChange={(x) => setV({ ...v, lab: Number(x), location: null })} />}
        <Select label={t('inventory.location')} clearable data={(locs.data ?? []).filter((l) => l.lab_id === lab).map((l) => ({ value: String(l.id), label: l.path }))} value={v.location} onChange={(x) => setV({ ...v, location: x })} />
        <Button onClick={save} disabled={!v.name.trim() || !v.capacity}>{t('common.create')}</Button>
      </Stack>
    </Modal>
  )
}

/** In the page of a bottle: how full it is, what is in it, and pouring. */
export function WastePanel({ item, onChange }: { item: InvItem; onChange: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['inv-waste', item.id], queryFn: () => api<Bottle>(`/inventory/items/${item.id}/waste`) })
  const [pouring, pour] = useDisclosure()
  const b = q.data
  if (!b) return null
  const open = b.status !== 'disposed'
  const got = (out: Bottle) => { qc.setQueryData(['inv-waste', item.id], out); onChange() }
  const run = (p: Promise<Bottle>) => p.then(got, (e) => notifications.show({ color: 'red', message: (e as Error).message }))
  return (
    <Paper withBorder p="lg">
      <Group justify="space-between" mb="sm">
        <Text size="xs" tt="uppercase" fw={600} c="dimmed">{t('waste.contents')}</Text>
        {open && <Group gap="xs">
          {!b.extra.closed && <Button size="xs" leftSection={<IconPlus size={14} />} onClick={pour.open}>{t('waste.pour')}</Button>}
          <Button size="xs" variant="light" onClick={() => run(api<Bottle>(`/inventory/items/${item.id}/waste/closed`, { method: 'PUT', json: { closed: !b.extra.closed } }))}>{t(b.extra.closed ? 'waste.reopen' : 'waste.close')}</Button>
        </Group>}
      </Group>
      <Level b={b} />
      {!!b.extra.closed && open && <Text size="sm" mt="xs" c="dimmed">{t('waste.closedHelp')}</Text>}
      {b.contents.length === 0 ? <Text size="sm" c="dimmed" mt="md">{t('waste.empty')}</Text> : (
        <Table fz="sm" verticalSpacing={4} mt="sm">
          <Table.Tbody>
            {b.contents.map((c) => (
              <Table.Tr key={c.id}>
                <Table.Td>{c.item_id ? <Anchor component={Link} to={`/inventory/${c.item_id}`} size="sm">{c.name}</Anchor> : c.name}
                  {c.warnings.map((w) => <Text key={w} size="xs" c="orange">{t('waste.accepted')} {w}</Text>)}</Table.Td>
                <Table.Td ta="right" style={{ whiteSpace: 'nowrap' }}>{num(c.amount)} {c.unit}</Table.Td>
                <Table.Td c="dimmed">{c.user} · {dayjs(c.created_at).format('DD/MM/YY')}</Table.Td>
                <Table.Td w={30}>{open && <ActionIcon size="sm" variant="subtle" color="gray" aria-label={`${t('waste.undo')} ${c.name}`} onClick={() => run(api<Bottle>(`/inventory/waste/${c.id}`, { method: 'DELETE' }))}><IconTrash size={14} /></ActionIcon>}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      {pouring && <Pour bottle={b} onClose={pour.close} onDone={got} />}
    </Paper>
  )
}

function Pour({ bottle, onClose, onDone }: { bottle: Bottle; onClose: () => void; onDone: (b: Bottle) => void }) {
  const { t } = useTranslation()
  const [ref, setRef] = useState<RefHit | null>(null)
  const [v, setV] = useState({ name: '', hazards: [] as string[], amount: '' as number | '', unit: 'mL' })
  const [warnings, setWarnings] = useState<string[]>([])
  const set = (p: Partial<typeof v>) => { setV({ ...v, ...p }); setWarnings([]) }
  const save = async () => {
    try {
      const r = await api<{ added: boolean; warnings: string[]; bottle: Bottle }>(`/inventory/items/${bottle.id}/waste`, { json: { ...v, item_id: ref?.id ?? null, confirm: warnings.length > 0 } })
      if (!r.added) { setWarnings(r.warnings); return }
      onDone(r.bottle)
      onClose()
    } catch (e) { notifications.show({ color: 'red', message: (e as Error).message }) }
  }
  return (
    <Modal opened onClose={onClose} title={`${t('waste.pour')} · ${bottle.name}`}>
      <Stack>
        <RefSelect kind="item" label={t('waste.fromStock')} value={ref} onChange={(r) => { setRef(r); setWarnings([]) }} />
        {!ref && <>
          <TextInput label={t('waste.orName')} placeholder={t('waste.orNameHint')} value={v.name} onChange={(e) => set({ name: e.currentTarget.value })} />
          <div><Text size="sm" fw={500} mb={4}>{t('inventory.hazards')}</Text><Group gap="sm">{GHS.map((h) => <Checkbox key={h} size="xs" label={<Group gap={4}><Ghs code={h} size={20} /><Text size="xs">{t(`inventory.ghs.${h}`)}</Text></Group>} checked={v.hazards.includes(h)} onChange={(e) => set({ hazards: e.currentTarget.checked ? [...v.hazards, h] : v.hazards.filter((x) => x !== h) })} />)}</Group></div>
        </>}
        <Group grow>
          <NumberInput label={t('inventory.quantity')} min={0} decimalScale={6} value={v.amount} onChange={(x) => set({ amount: x === '' ? '' : Number(x) })} />
          <Select label={t('inventory.unit')} data={['mL', 'L', 'g', 'kg', 'mg']} value={v.unit} allowDeselect={false} onChange={(x) => set({ unit: x! })} />
        </Group>
        {warnings.length > 0 && <Alert color="red" icon={<IconAlertTriangle size={18} />} title={t('waste.dont')}>{warnings.map((w) => <Text key={w} size="sm">{w}</Text>)}<Text size="xs" mt="xs">{t('waste.dontHelp')}</Text></Alert>}
        <Button onClick={save} color={warnings.length ? 'red' : undefined} variant={warnings.length ? 'outline' : 'filled'} disabled={!v.amount || (!ref && !v.name.trim())}>{t(warnings.length ? 'waste.anyway' : 'waste.add')}</Button>
      </Stack>
    </Modal>
  )
}
