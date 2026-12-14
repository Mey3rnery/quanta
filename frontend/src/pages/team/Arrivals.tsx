// Someone joins or leaves: the list of what to do, and who keeps what was theirs.
import { ActionIcon, Alert, Badge, Button, Checkbox, Group, Modal, Paper, Progress, SegmentedControl, Select, SimpleGrid, Stack, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconArrowsExchange, IconDoorEnter, IconDoorExit, IconPlus, IconX } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import GivePages from '../../components/GivePages'
import { fmtDate } from '../../i18n'
import { dayText, DayInput, Face } from '../research/bits'
import type { Person } from '../research/model'
import { attempt, useStale } from '../research/usePlan'
import { LabPick, MemberPick, useMyLabs } from './common'

interface Step { text: string; who: 'person' | 'staff' }
export interface Checklist { id: number; lab: { id: number; code: string }; user: Person; kind: 'in' | 'out'; due: string | null; closed_at: string | null; items: (Step & { at: string | null; by: string | null })[]; done: number; staff: boolean; mine: boolean }
interface Holdings { items: { id: number; name: string; code: string }[]; equipment: { id: number; name: string }[]; bookings: { id: number; name: string; start: string }[]; loans: { id: number; name: string; due: string | null }[]; tasks: number }

export function ChecklistCard({ c, onDone }: { c: Checklist; onDone: () => void }) {
  const { t } = useTranslation()
  const tick = async (n: number, on: boolean) => { await attempt(api(`/team/checklists/${c.id}/items/${n}`, { method: 'PUT', json: { on } })); onDone() }
  return (
    <Paper withBorder p="md">
      <Group justify="space-between" wrap="nowrap" mb="xs"><Group gap="sm" wrap="nowrap"><Face p={c.user} size={32} /><div><Text fw={600} size="sm">{c.user.name}</Text><Text size="xs" c="dimmed">{t(c.kind === 'in' ? 'arrive.in' : 'arrive.out')} · {c.lab.code}{c.due && ` · ${t('notice.until', { date: dayText(c.due) })}`}</Text></div></Group><Badge variant="light" color={c.done === c.items.length ? 'teal' : 'gray'}>{c.done}/{c.items.length}</Badge></Group>
      <Progress value={(100 * c.done) / c.items.length} size="sm" mb="sm" color="teal" aria-label={`${c.done}/${c.items.length}`} />
      <Stack gap={8}>{c.items.map((i, n) => <Checkbox key={n} size="sm" checked={!!i.at} disabled={!!c.closed_at || (i.who === 'staff' ? !c.staff : !c.staff && !c.mine)} onChange={(e) => tick(n, e.currentTarget.checked)} label={i.text} description={i.at ? `${i.by ?? ''} · ${fmtDate(i.at, false)}` : i.who === 'staff' ? t('arrive.byStaff') : undefined} />)}</Stack>
      {c.mine && c.kind === 'out' && !c.closed_at && <Group mt="sm"><GivePages size="compact-sm" /></Group>}
      {c.staff && <Group justify="flex-end" mt="sm"><Button size="compact-sm" variant="light" onClick={async () => { await attempt(api(`/team/checklists/${c.id}/close${c.closed_at ? '?undo=true' : ''}`, { method: 'POST' })); onDone() }}>{t(c.closed_at ? 'arrive.reopen' : 'arrive.close')}</Button></Group>}
    </Paper>
  )
}

function Handover({ lab, who, onDone }: { lab: number; who: number; onDone: () => void }) {
  const { t } = useTranslation(), { labs } = useMyLabs()
  const q = useQuery({ queryKey: ['holdings', lab, who], queryFn: () => api<Holdings>(`/team/holdings/${lab}/${who}`) })
  const [to, setTo] = useState<number | null>(null)
  const h = q.data
  if (!h) return null
  const n = h.items.length + h.equipment.length
  const part = (title: string, rows: string[]) => rows.length > 0 && <div><Text size="sm" fw={600}>{title} ({rows.length})</Text><Text size="sm" c="dimmed">{rows.slice(0, 8).join(', ')}{rows.length > 8 && '…'}</Text></div>
  return (
    <Alert color={n + h.loans.length ? 'orange' : 'teal'} title={t('arrive.holds')} icon={<IconArrowsExchange size={18} />}>
      <Stack gap="xs">
        {n + h.loans.length + h.bookings.length + h.tasks === 0 && <Text size="sm">{t('arrive.holdsNothing')}</Text>}
        {part(t('arrive.items'), h.items.map((i) => i.name))}{part(t('arrive.equipment'), h.equipment.map((i) => i.name))}{part(t('arrive.loans'), h.loans.map((i) => i.name))}{part(t('arrive.bookings'), h.bookings.map((b) => `${b.name} (${fmtDate(b.start, false)})`))}
        {h.tasks > 0 && <Text size="sm">{t('arrive.openTasks', { count: h.tasks })}</Text>}
        {n > 0 && <Group align="flex-end"><div style={{ flex: 1 }}><MemberPick label={t('arrive.passTo')} members={(labs.find((l) => l.id === lab)?.members ?? []).filter((m) => m.user_id !== who)} value={to} onChange={setTo} /></div>
          <Button disabled={!to} onClick={async () => { const r = await attempt(api<{ moved: number }>(`/team/holdings/${lab}/${who}/handover`, { json: { to_id: to } })); if (r) { notifications.show({ color: 'teal', message: t('arrive.passed', { count: r.moved }) }); q.refetch(); onDone() } }}>{t('arrive.pass')}</Button></Group>}
        <Text size="xs" c="dimmed">{t('arrive.pagesStay')}</Text>
      </Stack>
    </Alert>
  )
}

function NewList({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation(), { staffLabs, lab: mine } = useMyLabs()
  const [lab, setLab] = useState((staffLabs.find((l) => l.id === mine?.id) ?? staffLabs[0])?.id), [kind, setKind] = useState<'in' | 'out'>('in'), [who, setWho] = useState<number | null>(null), [due, setDue] = useState<string | null>(null)
  const [edited, setEdited] = useState<Partial<Record<'in' | 'out', Step[]>>>({}), [text, setText] = useState('')
  const kept = useQuery({ queryKey: ['checklist-templates', lab], queryFn: () => api<Partial<Record<'in' | 'out', Step[]>>>(`/team/checklist-templates/${lab}`), enabled: !!lab })
  const std = t(`arrive.default_${kind}`, { returnObjects: true }) as string[]
  const steps = edited[kind] ?? kept.data?.[kind] ?? std.map((s): Step => (s.startsWith('*') ? { text: s.slice(1), who: 'staff' } : { text: s, who: 'person' }))
  const set = (s: Step[]) => setEdited({ ...edited, [kind]: s })
  const save = async () => {
    if (edited[kind]) await attempt(api(`/team/checklist-templates/${lab}/${kind}`, { method: 'PUT', json: steps }))
    if (await attempt(api('/team/checklists', { json: { lab_id: lab, user_id: who, kind, items: steps, due } }))) onDone()
  }
  return (
    <Modal opened onClose={onClose} size="lg" title={t('arrive.new')}>
      <Stack>
        <SegmentedControl value={kind} onChange={(k) => setKind(k as 'in' | 'out')} data={[{ value: 'in', label: t('arrive.in') }, { value: 'out', label: t('arrive.out') }]} />
        <LabPick labs={staffLabs} value={lab} label={t('proj.lab')} onChange={(l) => { setLab(l); setWho(null) }} />
        <Group grow align="flex-start"><MemberPick label={t('train.person')} members={staffLabs.find((l) => l.id === lab)?.members ?? []} value={who} onChange={setWho} /><DayInput label={t('tasks.due')} value={due} onChange={setDue} /></Group>
        {kind === 'out' && who && lab && <Handover lab={lab} who={who} onDone={() => {}} />}
        <div>
          <Text size="sm" fw={500}>{t('arrive.steps')}</Text><Text size="xs" c="dimmed" mb="xs">{t('arrive.stepsHelp')}</Text>
          <Stack gap={4}>{steps.map((s, i) => <Group key={i} gap={6} wrap="nowrap"><TextInput size="xs" flex={1} value={s.text} aria-label={t('arrive.steps')} onChange={(e) => set(steps.map((x, j) => (j === i ? { ...x, text: e.currentTarget.value } : x)))} /><Select size="xs" w={130} allowDeselect={false} aria-label={t('arrive.whoTicks')} value={s.who} data={[{ value: 'person', label: t('arrive.person') }, { value: 'staff', label: t('arrive.staff') }]} onChange={(v) => set(steps.map((x, j) => (j === i ? { ...x, who: v as Step['who'] } : x)))} /><ActionIcon variant="subtle" color="gray" aria-label={t('tasks.remove')} onClick={() => set(steps.filter((_, j) => j !== i))}><IconX size={14} /></ActionIcon></Group>)}
            <TextInput size="xs" placeholder={t('tasks.addCheck')} value={text} onChange={(e) => setText(e.currentTarget.value)} onKeyDown={(e) => { if (e.key === 'Enter' && text.trim()) { set([...steps, { text: text.trim(), who: 'person' }]); setText('') } }} /></Stack>
        </div>
        <Group justify="flex-end"><Button disabled={!who || !steps.length || steps.some((s) => !s.text.trim())} onClick={save}>{t('arrive.start')}</Button></Group>
      </Stack>
    </Modal>
  )
}

export default function Arrivals() {
  const { t } = useTranslation(), { staffLabs } = useMyLabs(), stale = useStale()
  const [closed, setClosed] = useState('open'), [adding, setAdding] = useState(false)
  const q = useQuery({ queryKey: ['checklists', closed], queryFn: () => api<Checklist[]>(`/team/checklists${closed === 'closed' ? '?closed=true' : ''}`) })
  const done = () => { setAdding(false); q.refetch(); stale() }
  return (
    <Stack gap="lg">
      <Group justify="space-between"><div><Title order={2}>{t('arrive.title')}</Title><Text c="dimmed" size="sm">{t('arrive.subtitle')}</Text></div>{staffLabs.length > 0 && <Button leftSection={<IconPlus size={16} />} onClick={() => setAdding(true)}>{t('arrive.new')}</Button>}</Group>
      <SegmentedControl w="fit-content" value={closed} onChange={setClosed} data={[{ value: 'open', label: t('arrive.openLists') }, { value: 'closed', label: t('arrive.closedLists') }]} />
      {q.data?.length === 0 && <Stack align="center" py="xl" gap={4}><Group gap={4} c="dimmed"><IconDoorEnter size={28} stroke={1.4} /><IconDoorExit size={28} stroke={1.4} /></Group><Text c="dimmed">{t('arrive.none')}</Text></Stack>}
      <SimpleGrid cols={{ base: 1, md: 2 }}>{q.data?.map((c) => <Stack key={c.id} gap="xs"><ChecklistCard c={c} onDone={done} />{c.kind === 'out' && c.staff && !c.closed_at && <Handover lab={c.lab.id} who={c.user.id} onDone={done} />}</Stack>)}</SimpleGrid>
      {adding && <NewList onClose={() => setAdding(false)} onDone={done} />}
    </Stack>
  )
}
