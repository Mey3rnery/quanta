// Grants and other funds: how much there is, where it went and until when it can be spent.
import { Alert, Anchor, Badge, Button, Card, Checkbox, Group, Loader, Modal, NumberInput, Paper, Progress, Select, SimpleGrid, Stack, Table, Text, Textarea, TextInput, Title } from '@mantine/core'
import { IconPlus, IconTrash } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../../api'
import { dayText, DayInput, SureButton, useLang } from '../research/bits'
import type { Person } from '../research/model'
import { useProjectList } from '../research/Projects'
import { attempt, useStale } from '../research/usePlan'
import { FilePick, LabPick, MemberPick, useMyLabs } from './common'

export const CATEGORIES = ['material', 'equipment', 'service', 'travel', 'daily', 'scholarship', 'other'] as const
export interface Grant {
  id: number; lab_id: number; lab_code: string; name: string; agency: string; number: string; holder: Person | null; project: { id: number; name: string } | null; project_id: number | null; currency: string; budgets: Record<string, number>; start: string | null; end: string | null; notes: string; closed: boolean
  total: number; spent: number; promised: number; left: number; days_left: number | null; lines: { category: string; budget: number; spent: number; promised: number; left: number }[]; not_counted: number
  rows?: { kind: 'expense' | 'order'; id: number; date: string; description: string; category: string; value: number | null; currency?: string; reference: string; filename: string; status: string }[]
}
const useMoney = () => { const { lang } = useLang(); return (v: number, currency: string) => v.toLocaleString(lang, { style: 'currency', currency }) }
export const useGrants = (on = true) => useQuery({ queryKey: ['grants'], queryFn: () => api<Grant[]>('/team/grants'), enabled: on })

/** Spent, promised and left in one bar. */
function Bar({ g, size = 'md' }: { g: { total: number; spent: number; promised: number }; size?: string }) {
  const { t } = useTranslation(), all = Math.max(g.total, g.spent + g.promised, 1e-9)
  return <Progress.Root size={size}><Progress.Section value={(100 * g.spent) / all} color={g.spent + g.promised > g.total ? 'red' : 'indigo'} aria-label={t('fund.spent')} /><Progress.Section value={(100 * g.promised) / all} color="orange" aria-label={t('fund.promised')} /></Progress.Root>
}

function Form({ g, onClose, onDone }: { g: Grant | null; onClose: () => void; onDone: (g: Grant) => void }) {
  const { t } = useTranslation(), { staffLabs, labs } = useMyLabs(), projects = useProjectList()
  const [v, setV] = useState({ lab_id: g?.lab_id ?? staffLabs[0]?.id, name: g?.name ?? '', agency: g?.agency ?? '', number: g?.number ?? '', holder_id: g?.holder?.id ?? null as number | null, project_id: g?.project_id ?? null as number | null, currency: g?.currency ?? 'BRL', budgets: g?.budgets ?? {} as Record<string, number>, start: g?.start ?? null, end: g?.end ?? null, notes: g?.notes ?? '', closed: g?.closed ?? false })
  const save = async () => { const r = await attempt(api<Grant>(g ? `/team/grants/${g.id}` : '/team/grants', { method: g ? 'PUT' : 'POST', json: v })); if (r) onDone(r) }
  return (
    <Modal opened onClose={onClose} size="lg" title={t(g ? 'fund.edit' : 'fund.new')}><Stack>
      {!g && <LabPick labs={staffLabs} value={v.lab_id} label={t('proj.lab')} onChange={(lab_id) => setV({ ...v, lab_id })} />}
      <TextInput data-autofocus label={t('common.name')} placeholder={t('fund.nameHint')} value={v.name} onChange={(e) => setV({ ...v, name: e.currentTarget.value })} />
      <Group grow><TextInput label={t('fund.agency')} placeholder="CNPq, CAPES, FAPES…" value={v.agency} onChange={(e) => setV({ ...v, agency: e.currentTarget.value })} /><TextInput label={t('fund.number')} value={v.number} onChange={(e) => setV({ ...v, number: e.currentTarget.value })} /><Select label={t('fund.currency')} allowDeselect={false} value={v.currency} data={['BRL', 'USD', 'EUR']} onChange={(c) => setV({ ...v, currency: c! })} /></Group>
      <Group grow><MemberPick label={t('fund.holder')} clearable members={labs.find((l) => l.id === v.lab_id)?.members ?? []} value={v.holder_id} onChange={(holder_id) => setV({ ...v, holder_id })} /><Select label={t('fund.project')} clearable value={v.project_id ? String(v.project_id) : null} data={(projects.data ?? []).map((p) => ({ value: String(p.id), label: p.name }))} onChange={(p) => setV({ ...v, project_id: p ? Number(p) : null })} /></Group>
      <Group grow><DayInput label={t('plan.start')} value={v.start} onChange={(start) => setV({ ...v, start })} /><DayInput label={t('fund.end')} value={v.end} onChange={(end) => setV({ ...v, end })} /></Group>
      <div><Text size="sm" fw={500} mb={4}>{t('fund.budgets')}</Text><SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs">{CATEGORIES.map((c) => <NumberInput key={c} size="xs" min={0} decimalScale={2} thousandSeparator="." decimalSeparator="," label={t(`fund.categories.${c}`)} value={v.budgets[c] ?? ''} onChange={(x) => setV((old) => { const b = { ...old.budgets }; if (typeof x === 'number' && x > 0) b[c] = x; else delete b[c]; return { ...old, budgets: b } })} />)}</SimpleGrid></div>
      <Textarea autosize label={t('tasks.notes')} value={v.notes} onChange={(e) => setV({ ...v, notes: e.currentTarget.value })} />
      {g && <Checkbox label={t('fund.closed')} checked={v.closed} onChange={(e) => setV({ ...v, closed: e.currentTarget.checked })} />}
      <Group justify="flex-end"><Button disabled={!v.name.trim() || !v.lab_id} onClick={save}>{t('common.save')}</Button></Group>
    </Stack></Modal>
  )
}

function ExpenseForm({ g, onClose, onDone }: { g: Grant; onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation()
  const [v, setV] = useState({ date: dayjs().format('YYYY-MM-DD'), description: '', value: '' as number | string, category: 'material', reference: '' }), [file, setFile] = useState<File | null>(null)
  const save = async () => { const body = new FormData(); for (const [k, x] of Object.entries(v)) body.append(k, String(x)); if (file) body.append('file', file); if (await attempt(api(`/team/grants/${g.id}/expenses`, { body }))) onDone() }
  return <Modal opened onClose={onClose} title={t('fund.addExpense')}><Stack><TextInput data-autofocus label={t('common.description')} value={v.description} onChange={(e) => setV({ ...v, description: e.currentTarget.value })} /><Group grow><NumberInput label={t('fund.value')} min={0} decimalScale={2} thousandSeparator="." decimalSeparator="," value={v.value} onChange={(value) => setV({ ...v, value })} /><DayInput label={t('train.date')} clearable={false} value={v.date} onChange={(d) => d && setV({ ...v, date: d })} /></Group><Group grow><Select label={t('fund.category')} allowDeselect={false} value={v.category} onChange={(c) => setV({ ...v, category: c! })} data={CATEGORIES.map((c) => ({ value: c, label: t(`fund.categories.${c}`) }))} /><TextInput label={t('fund.reference')} value={v.reference} onChange={(e) => setV({ ...v, reference: e.currentTarget.value })} /></Group><FilePick file={file} onPick={setFile} have={t('fund.receipt')} /><Group justify="flex-end"><Button disabled={!v.description.trim() || typeof v.value !== 'number' || v.value <= 0} onClick={save}>{t('common.save')}</Button></Group></Stack></Modal>
}

function Detail({ id, back }: { id: number; back: () => void }) {
  const { t } = useTranslation(), money = useMoney(), stale = useStale()
  const q = useQuery({ queryKey: ['grants', id], queryFn: () => api<Grant>(`/team/grants/${id}`) })
  const [form, setForm] = useState<'edit' | 'expense' | null>(null)
  const g = q.data
  if (!g) return q.isPending ? <Loader /> : <Alert color="orange">{(q.error as Error)?.message}</Alert>
  const done = () => { setForm(null); q.refetch(); stale() }, m = (v: number) => money(v, g.currency)
  return (
    <Stack gap="lg">
      <Group justify="space-between"><div><Anchor component="button" type="button" size="sm" onClick={back}>{t('fund.title')}</Anchor><Title order={2}>{g.name}</Title><Text size="sm" c="dimmed">{[g.agency, g.number, g.lab_code, g.holder?.name].filter(Boolean).join(' · ')}</Text></div><Group><Button leftSection={<IconPlus size={16} />} disabled={g.closed} onClick={() => setForm('expense')}>{t('fund.addExpense')}</Button><Button variant="default" onClick={() => setForm('edit')}>{t('common.edit')}</Button></Group></Group>
      {g.days_left !== null && !g.closed && g.days_left <= 60 && <Alert color={g.days_left < 0 ? 'red' : 'orange'}>{g.days_left < 0 ? t('fund.ended', { date: dayText(g.end, true) }) : t('fund.endsIn', { count: g.days_left, left: m(g.left) })}</Alert>}
      {g.not_counted > 0 && <Alert color="yellow">{t('fund.notCounted', { count: g.not_counted })}</Alert>}
      <SimpleGrid cols={{ base: 2, md: 4 }}>{([['total', g.total], ['spent', g.spent], ['promised', g.promised], ['left', g.left]] as const).map(([k, v]) => <Paper key={k} withBorder p="md"><Text size="xs" c="dimmed">{t(`fund.${k}`)}</Text><Text size="lg" fw={700} c={k === 'left' && v < 0 ? 'red' : undefined}>{m(v)}</Text></Paper>)}</SimpleGrid>
      <Bar g={g} size="lg" />
      {g.lines.length > 0 && <Paper withBorder><Table.ScrollContainer minWidth={560}><Table><Table.Thead><Table.Tr><Table.Th>{t('fund.category')}</Table.Th>{(['total', 'spent', 'promised', 'left'] as const).map((k) => <Table.Th key={k} ta="right">{t(`fund.${k}`)}</Table.Th>)}</Table.Tr></Table.Thead><Table.Tbody>{g.lines.map((l) => <Table.Tr key={l.category}><Table.Td>{t(`fund.categories.${l.category}`)}</Table.Td><Table.Td ta="right">{m(l.budget)}</Table.Td><Table.Td ta="right">{m(l.spent)}</Table.Td><Table.Td ta="right">{m(l.promised)}</Table.Td><Table.Td ta="right" c={l.left < 0 ? 'red' : undefined}>{m(l.left)}</Table.Td></Table.Tr>)}</Table.Tbody></Table></Table.ScrollContainer></Paper>}
      <section><Title order={4} mb="xs">{t('fund.movements')}</Title><Text size="sm" c="dimmed" mb="sm">{t('fund.movementsHelp')} <Anchor component={Link} to="/inventory/orders" size="sm">{t('fund.toOrders')}</Anchor></Text>
        {g.rows?.length === 0 ? <Text c="dimmed">{t('common.none')}</Text> : <Table.ScrollContainer minWidth={600}><Table><Table.Tbody>{g.rows?.map((r) => <Table.Tr key={`${r.kind}${r.id}`}><Table.Td>{dayText(r.date, true)}</Table.Td><Table.Td>{r.description}{r.reference && <Text span size="xs" c="dimmed"> · {r.reference}</Text>}{r.kind === 'order' && r.status !== 'received' && <Badge ml="xs" size="xs" variant="light" color="orange">{t(r.status === 'requested' ? 'fund.onlyAsked' : 'fund.promised')}</Badge>}</Table.Td><Table.Td>{t(`fund.categories.${r.category}`)}</Table.Td><Table.Td ta="right">{r.value === null ? '–' : money(r.value, r.currency ?? g.currency)}</Table.Td><Table.Td w={90}><Group gap={4} wrap="nowrap">{r.filename && <a href={`/api/team/expenses/${r.id}/file`} title={r.filename}>📎</a>}{r.kind === 'expense' && <SureButton size="compact-xs" onSure={async () => { await attempt(api(`/team/expenses/${r.id}`, { method: 'DELETE' })); done() }}><IconTrash size={14} aria-label={t('tasks.remove')} /></SureButton>}</Group></Table.Td></Table.Tr>)}</Table.Tbody></Table></Table.ScrollContainer>}</section>
      {form === 'edit' && <Form g={g} onClose={() => setForm(null)} onDone={done} />}{form === 'expense' && <ExpenseForm g={g} onClose={() => setForm(null)} onDone={done} />}
    </Stack>
  )
}

export default function Funds() {
  const { t } = useTranslation(), money = useMoney(), { staffLabs } = useMyLabs()
  const [params, setParams] = useSearchParams(), open = Number(params.get('open')) || null, [adding, setAdding] = useState(false)
  const q = useGrants()
  if (open) return <Detail id={open} back={() => setParams({})} />
  return (
    <Stack gap="lg">
      <Group justify="space-between"><div><Title order={2}>{t('fund.title')}</Title><Text c="dimmed" size="sm">{t('fund.subtitle')}</Text></div>{staffLabs.length > 0 && <Button leftSection={<IconPlus size={16} />} onClick={() => setAdding(true)}>{t('fund.new')}</Button>}</Group>
      {q.data?.length === 0 && <Text c="dimmed" ta="center" py="xl">{t('fund.none')}</Text>}
      <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>{q.data?.map((g) => (
        <Card key={g.id} withBorder component="button" type="button" ta="left" className="card-link" style={{ cursor: 'pointer', opacity: g.closed ? 0.6 : 1 }} onClick={() => setParams({ open: String(g.id) })}>
          <Group justify="space-between" wrap="nowrap"><Text fw={600} truncate>{g.name}</Text><Badge size="sm" variant="light">{g.lab_code}</Badge></Group><Text size="xs" c="dimmed" mb="sm">{[g.agency, g.number].filter(Boolean).join(' · ')}</Text>
          <Bar g={g} /><Group justify="space-between" mt="xs"><Text size="sm" fw={600} c={g.left < 0 ? 'red' : undefined}>{t('fund.leftN', { v: money(g.left, g.currency) })}</Text>{g.end && <Text size="xs" c={g.days_left !== null && g.days_left < 60 && !g.closed ? 'orange' : 'dimmed'}>{t('train.until', { date: dayText(g.end, true) })}</Text>}</Group>
        </Card>
      ))}</SimpleGrid>
      {adding && <Form g={null} onClose={() => setAdding(false)} onDone={(g) => { setAdding(false); q.refetch(); setParams({ open: String(g.id) }) }} />}
    </Stack>
  )
}
