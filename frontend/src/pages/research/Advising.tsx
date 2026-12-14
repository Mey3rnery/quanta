// Advisor and student: deadlines, meetings, tasks and pages sent for review. It never opens the private notebook.
import { ActionIcon, Alert, Anchor, Badge, Button, Card, Checkbox, Group, Loader, Menu, Modal, Paper, SegmentedControl, Select, SimpleGrid, Stack, Text, TextInput, Title } from '@mantine/core'
import { DateTimePicker } from '@mantine/dates'
import { useDisclosure } from '@mantine/hooks'
import { IconCalendarPlus, IconDots, IconFileText, IconLock, IconPlus, IconSitemap, IconTrash } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../../api'
import { useAuth } from '../../auth'
import { useUsers } from '../../components/common'
import { fmtDate } from '../../i18n'
import { PageIcon, useTitle } from '../notebook/tree'
import { dayText, DayInput, Face, SureButton, TaskLine } from './bits'
import type { Person, Task } from './model'
import { NewProject } from './Projects'
import { type Review, ReviewCard } from './Reviews'
import { QuickTask, Saved, TaskDrawer } from './TaskDrawer'
import { attempt, useStale } from './usePlan'

const LEVELS = ['undergrad', 'masters', 'phd', 'postdoc', 'staff', 'other'] as const
const KINDS = ['qualifying', 'defense', 'report', 'scholarship', 'credits', 'paper', 'other'] as const
export interface Deadline { id: number; student_id: number; student: string; kind: string; title: string; date: string; done: boolean; days_left: number }
interface Mentorship {
  id: number; advisor: Person; student: Person; role: 'advisor' | 'coadvisor'; level: string; topic: string; scholarship: string; start: string | null; end: string | null; status: 'pending' | 'active' | 'ended'; i_advise: boolean; can_accept: boolean
  open?: number; late?: number; to_review?: number; deadline?: Deadline | null; last_meeting?: string | null; next_meeting?: string | null; last_page?: string | null
}
interface Full extends Mentorship {
  tasks: Task[]; projects: { id: number; name: string; status: string }[]; deadlines: Deadline[]; meetings: { id: number; at: string; notes: string }[]; reviews: Review[]; pages: { id: number; title: string; icon: string; updated_at: string }[]
}

export function DeadlineLine({ d, name, onChange }: { d: Deadline; name?: boolean; onChange?: () => void }) {
  const { t } = useTranslation(), stale = useStale()
  const put = async (done: boolean) => { await attempt(api(`/research/deadlines/${d.id}`, { method: 'PUT', json: { kind: d.kind, title: d.title, date: d.date, done } })); stale(); onChange?.() }
  return (
    <Group gap="sm" wrap="nowrap" className="task-line">
      <Checkbox radius="xl" checked={d.done} onChange={() => put(!d.done)} aria-label={t('tasks.tick', { title: t(`adv.kinds.${d.kind}`) })} />
      <div style={{ flex: 1, minWidth: 0 }}><Text size="sm" truncate td={d.done ? 'line-through' : undefined}>{t(`adv.kinds.${d.kind}`)}{d.title && ` · ${d.title}`}</Text>{name && <Text size="xs" c="dimmed">{d.student}</Text>}</div>
      <Text size="xs" ta="right" c={d.done ? 'dimmed' : d.days_left < 0 ? 'red' : d.days_left <= 30 ? 'orange' : 'dimmed'}>{dayText(d.date, true)}{!d.done && <><br />{d.days_left < 0 ? t('adv.daysLate', { count: -d.days_left }) : t('adv.daysLeft', { count: d.days_left })}</>}</Text>
      {onChange && <SureButton size="compact-xs" variant="subtle" onSure={async () => { await attempt(api(`/research/deadlines/${d.id}`, { method: 'DELETE' })); stale(); onChange() }}><IconTrash size={14} aria-label={t('tasks.remove')} /></SureButton>}
    </Group>
  )
}

function NewDeadline({ student, onDone }: { student: number; onDone: () => void }) {
  const { t } = useTranslation(), stale = useStale()
  const [kind, setKind] = useState('qualifying'), [date, setDate] = useState<string | null>(null), [title, setTitle] = useState('')
  return (
    <Group gap="xs" align="flex-end" mt="sm">
      <Select size="xs" w={170} allowDeselect={false} aria-label={t('adv.deadlineKind')} value={kind} onChange={(v) => setKind(v!)} data={KINDS.map((k) => ({ value: k, label: t(`adv.kinds.${k}`) }))} />
      <TextInput size="xs" flex={1} miw={100} placeholder={t('adv.detail')} aria-label={t('adv.detail')} value={title} onChange={(e) => setTitle(e.currentTarget.value)} />
      <DayInput size="xs" w={130} value={date} onChange={setDate} />
      <Button size="xs" variant="light" disabled={!date} onClick={async () => { if (await attempt(api('/research/deadlines', { json: { student_id: student, kind, title, date } }))) { setDate(null); setTitle(''); stale(); onDone() } }}>{t('tasks.add')}</Button>
    </Group>
  )
}

function Meetings({ m, refresh }: { m: Full; refresh: () => void }) {
  const { t } = useTranslation()
  const [at, setAt] = useState<string | null>(null)
  const add = async (when: string) => { if (await attempt(api(`/research/mentorships/${m.id}/meetings`, { json: { at: dayjs(when).toISOString() } }))) { setAt(null); refresh() } }
  return (
    <Paper withBorder p="md">
      <Title order={5} mb="xs">{t('adv.meetings')}</Title>
      {m.status === 'active' && (
        <Group gap="xs" mb="md">
          <DateTimePicker size="xs" flex={1} miw={160} valueFormat={t('adv.dateTime')} placeholder={t('adv.when')} value={at} onChange={setAt} aria-label={t('adv.when')} />
          <Button size="xs" variant="light" leftSection={<IconCalendarPlus size={14} />} disabled={!at} onClick={() => at && add(at)}>{t('adv.schedule')}</Button>
          <Button size="xs" variant="subtle" onClick={() => add(new Date().toISOString())}>{t('adv.now')}</Button>
        </Group>
      )}
      <Stack gap="md">
        {m.meetings.length === 0 && <Text size="sm" c="dimmed">{t('adv.noMeetings')}</Text>}
        {m.meetings.map((x) => (
          <div key={x.id} className="meeting">
            <Group justify="space-between"><Text size="sm" fw={600}>{fmtDate(x.at)}{dayjs(x.at).isAfter(dayjs()) && <Badge ml="xs" size="xs" variant="light">{t('adv.upcoming')}</Badge>}</Text>
              {m.status === 'active' && <SureButton size="compact-xs" onSure={async () => { await attempt(api(`/research/meetings/${x.id}`, { method: 'DELETE' })); refresh() }}><IconTrash size={14} aria-label={t('tasks.remove')} /></SureButton>}</Group>
            <Saved area size="sm" disabled={m.status !== 'active'} aria-label={t('adv.notes')} placeholder={t('adv.notesHint')} value={x.notes} onSave={async (notes) => { await attempt(api(`/research/meetings/${x.id}`, { method: 'PUT', json: { at: x.at, notes } })); refresh() }} />
            {m.tasks.filter((k) => k.meeting_id === x.id).map((k) => <Text key={k.id} size="xs" c="dimmed">{k.status === 'done' ? '✓' : '○'} {k.title}</Text>)}
            {m.status === 'active' && <div style={{ marginTop: 6 }}><QuickTask placeholder={t('adv.agreed')} extra={{ mentorship_id: m.id, meeting_id: x.id, people: [m.student.id] }} onDone={refresh} /></div>}
          </div>
        ))}
      </Stack>
    </Paper>
  )
}

function Detail({ id, onBack }: { id: number; onBack: () => void }) {
  const { t } = useTranslation(), name = useTitle(), stale = useStale()
  const q = useQuery({ queryKey: ['mentorship', id], queryFn: () => api<Full>(`/research/mentorships/${id}`) })
  const [task, setTask] = useState<Task | null>(null), [project, newProject] = useDisclosure()
  const m = q.data
  if (!m) return q.isPending ? <Loader /> : <Alert color="orange">{(q.error as Error)?.message}</Alert>
  const refresh = () => { q.refetch(); stale() }
  const other = m.i_advise ? m.student : m.advisor, active = m.status === 'active'
  const put = async (c: Partial<Mentorship>) => { const now = { ...m, ...c }; await attempt(api(`/research/mentorships/${id}`, { method: 'PUT', json: { level: now.level, role: now.role, topic: now.topic, scholarship: now.scholarship, start: now.start, end: now.end } })); refresh() }
  const open = (m.tasks ?? []).filter((x) => x.status !== 'done'), done = (m.tasks ?? []).filter((x) => x.status === 'done')
  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <Group><Face p={other} size={48} /><div><Anchor component="button" type="button" size="sm" onClick={onBack}>{t('adv.title')}</Anchor><Title order={2}>{other.name}</Title><Text size="sm" c="dimmed">{t(m.i_advise ? `adv.level.${m.level}` : `adv.${m.role}`)}{m.topic && ` · ${m.topic}`}</Text></div></Group>
        {active && (
          <Menu withinPortal><Menu.Target><ActionIcon variant="default" size="lg" aria-label={t('plan.options')}><IconDots size={18} /></ActionIcon></Menu.Target>
            <Menu.Dropdown><Menu.Item color="red" onClick={async () => { await attempt(api(`/research/mentorships/${id}/end`, { method: 'POST' })); refresh() }}>{t('adv.endIt')}</Menu.Item></Menu.Dropdown></Menu>
        )}
      </Group>
      {m.status === 'pending' ? <Alert color="yellow">{t(m.can_accept ? 'adv.waitingYou' : 'adv.waitingOther')}</Alert> : (
        <SimpleGrid cols={{ base: 1, md: 2 }} spacing="lg">
          <Stack gap="lg">
            <Paper withBorder p="md">
              <Title order={5} mb="xs">{t('adv.tasks')}</Title>
              {active && <QuickTask extra={{ mentorship_id: m.id, people: [m.student.id] }} onDone={refresh} />}
              <div style={{ marginTop: 8 }}>{open.length === 0 && <Text size="sm" c="dimmed">{t('tasks.none_mine')}</Text>}{open.map((x) => <TaskLine key={x.id} task={x} onOpen={setTask} />)}{done.slice(0, 5).map((x) => <TaskLine key={x.id} task={x} onOpen={setTask} />)}</div>
            </Paper>
            <Meetings m={m} refresh={refresh} />
          </Stack>
          <Stack gap="lg">
            <Paper withBorder p="md"><Title order={5} mb="xs">{t('adv.deadlines')}</Title>{m.deadlines.length === 0 && <Text size="sm" c="dimmed">{t('adv.noDeadlines')}</Text>}{m.deadlines.map((d) => <DeadlineLine key={d.id} d={d} onChange={refresh} />)}{active && <NewDeadline student={m.student.id} onDone={refresh} />}</Paper>
            {m.reviews.length > 0 && <Paper withBorder p="md"><Title order={5} mb="xs">{t('review.title')}</Title><Stack gap="sm">{m.reviews.slice(0, 6).map((r) => <ReviewCard key={r.id} r={r} onDone={refresh} />)}</Stack></Paper>}
            <Paper withBorder p="md">
              <Group justify="space-between" mb="xs"><Title order={5}>{t('adv.projects')}</Title>{active && <Button size="compact-sm" variant="light" leftSection={<IconPlus size={14} />} onClick={newProject.open}>{t('proj.new')}</Button>}</Group>
              {m.projects.length === 0 && <Text size="sm" c="dimmed">{t('adv.noProjects')}</Text>}
              {m.projects.map((p) => <Group key={p.id} gap={6} py={3}><IconSitemap size={15} /><Anchor component={Link} to={`/projects/${p.id}`} size="sm">{name(p.name)}</Anchor></Group>)}
            </Paper>
            <Paper withBorder p="md">
              <Title order={5}>{t('adv.pages')}</Title>
              <Group gap={4} mb="xs"><IconLock size={12} /><Text size="xs" c="dimmed">{t(m.i_advise ? 'adv.pagesAdvisor' : 'adv.pagesStudent')}</Text></Group>
              {m.pages.length === 0 && <Text size="sm" c="dimmed">{t('common.none')}</Text>}
              {m.pages.map((p) => <Group key={p.id} gap={6} wrap="nowrap" py={3}><PageIcon icon={p.icon} /><Anchor component={Link} to={`/notebook/entries/${p.id}`} size="sm" truncate style={{ flex: 1 }}>{name(p.title)}</Anchor><Text size="xs" c="dimmed">{fmtDate(p.updated_at, false)}</Text></Group>)}
            </Paper>
            <Paper withBorder p="md">
              <Title order={5} mb="xs">{t('adv.record')}</Title>
              <Stack gap="sm">
                <Group grow><Select label={t('adv.levelLabel')} disabled={!active} allowDeselect={false} value={m.level} onChange={(level) => put({ level: level! })} data={LEVELS.map((l) => ({ value: l, label: t(`adv.level.${l}`) }))} /><Select label={t('adv.roleLabel')} disabled={!active} allowDeselect={false} value={m.role} onChange={(r) => put({ role: r as Mentorship['role'] })} data={(['advisor', 'coadvisor'] as const).map((r) => ({ value: r, label: t(`adv.${r}`) }))} /></Group>
                <Saved label={t('adv.topic')} disabled={!active} value={m.topic} onSave={(topic) => put({ topic })} />
                <Saved label={t('adv.scholarship')} placeholder={t('adv.scholarshipHint')} disabled={!active} value={m.scholarship} onSave={(scholarship) => put({ scholarship })} />
                <Group grow><DayInput label={t('plan.start')} disabled={!active} value={m.start} onChange={(start) => put({ start })} /><DayInput label={t('adv.expectedEnd')} disabled={!active} value={m.end} onChange={(end) => put({ end })} /></Group>
              </Stack>
            </Paper>
          </Stack>
        </SimpleGrid>
      )}
      <TaskDrawer task={task} onClose={() => { setTask(null); refresh() }} />
      {project && <NewProject onClose={newProject.close} people={[other.id]} />}
    </Stack>
  )
}

function NewMentorship({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation(), { user } = useAuth(), users = useUsers()
  const [who, setWho] = useState<string | null>(null), [side, setSide] = useState('advise'), [level, setLevel] = useState('masters'), [topic, setTopic] = useState('')
  const save = async () => { if (await attempt(api('/research/mentorships', { json: { person_id: Number(who), i_advise: side === 'advise', level, topic } }))) onDone() }
  return (
    <Modal opened onClose={onClose} title={t('adv.new')}>
      <Stack>
        <SegmentedControl value={side} onChange={setSide} data={[{ value: 'advise', label: t('adv.iAdvise') }, { value: 'advised', label: t('adv.iAmAdvised') }]} />
        <Select searchable label={t(side === 'advise' ? 'adv.student' : 'adv.advisor')} value={who} onChange={setWho} nothingFoundMessage={t('common.none')} data={(users.data ?? []).filter((u) => u.active && u.id !== user.id).map((u) => ({ value: String(u.id), label: u.full_name ? `${u.full_name} (@${u.username})` : `@${u.username}` }))} />
        <Select label={t('adv.levelLabel')} allowDeselect={false} value={level} onChange={(v) => setLevel(v!)} data={LEVELS.map((l) => ({ value: l, label: t(`adv.level.${l}`) }))} />
        <TextInput label={t('adv.topic')} value={topic} onChange={(e) => setTopic(e.currentTarget.value)} />
        <Alert color="blue" icon={<IconLock size={18} />}>{t('adv.privacy')}</Alert>
        <Group justify="flex-end"><Button disabled={!who} onClick={save}>{t('common.save')}</Button></Group>
      </Stack>
    </Modal>
  )
}

export default function Advising() {
  const { t } = useTranslation(), { can } = useAuth(), stale = useStale()
  const [params, setParams] = useSearchParams(), open = Number(params.get('open')) || null
  const q = useQuery({ queryKey: ['mentorships'], queryFn: () => api<Mentorship[]>('/research/mentorships') })
  const [adding, add] = useDisclosure()
  if (open) return <Detail key={open} id={open} onBack={() => setParams({})} />
  const go = (id: number) => setParams({ open: String(id) })
  const list = q.data ?? [], students = list.filter((m) => m.i_advise && m.status === 'active'), advisors = list.filter((m) => !m.i_advise && m.status === 'active'), waiting = list.filter((m) => m.status === 'pending'), past = list.filter((m) => m.status === 'ended')
  const tag = (m: Mentorship) => (
    <Card key={m.id} withBorder component="button" type="button" ta="left" className="card-link" style={{ cursor: 'pointer' }} onClick={() => go(m.id)}>
      <Group wrap="nowrap"><Face p={m.i_advise ? m.student : m.advisor} size={40} /><div style={{ minWidth: 0 }}><Text fw={600} truncate>{(m.i_advise ? m.student : m.advisor).name}</Text><Text size="xs" c="dimmed" truncate>{t(m.i_advise ? `adv.level.${m.level}` : `adv.${m.role}`)}{m.topic && ` · ${m.topic}`}</Text></div></Group>
      {m.i_advise && m.status === 'active' && (
        <Stack gap={4} mt="sm">
          <Group gap={6}>{!!m.late && <Badge color="red" variant="light">{t('adv.nLate', { count: m.late })}</Badge>}{!!m.to_review && <Badge color="violet" variant="light">{t('adv.nReview', { count: m.to_review })}</Badge>}<Badge color="gray" variant="light">{t('adv.nOpen', { count: m.open })}</Badge></Group>
          {m.deadline && <Text size="xs" c={m.deadline.days_left < 0 ? 'red' : m.deadline.days_left < 30 ? 'orange' : 'dimmed'}>{t(`adv.kinds.${m.deadline.kind}`)}: {dayText(m.deadline.date, true)}</Text>}
          <Text size="xs" c="dimmed">{m.next_meeting ? t('adv.next', { date: fmtDate(m.next_meeting) }) : m.last_meeting ? t('adv.last', { date: fmtDate(m.last_meeting, false) }) : t('adv.noMeetings')}</Text>
          <Text size="xs" c="dimmed">{m.last_page ? t('adv.wrote', { date: fmtDate(m.last_page, false) }) : t('adv.noPages')}</Text>
        </Stack>
      )}
    </Card>
  )
  const section = (title: string, rows: Mentorship[]) => rows.length > 0 && <section><Title order={4} mb="sm">{title}</Title><SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>{rows.map(tag)}</SimpleGrid></section>
  return (
    <Stack gap="xl">
      <Group justify="space-between"><div><Title order={2}>{t('adv.title')}</Title><Text c="dimmed" size="sm">{t('adv.subtitle')}</Text></div>{can('member') && <Button leftSection={<IconPlus size={16} />} onClick={add.open}>{t('adv.new')}</Button>}</Group>
      {q.isPending && <Loader />}
      {waiting.map((m) => (
        <Alert key={m.id} color="yellow" title={(m.i_advise ? m.student : m.advisor).name}>
          <Group justify="space-between"><Text size="sm">{t(m.can_accept ? 'adv.waitingYou' : 'adv.waitingOther')}</Text>
            <Group gap="xs">{m.can_accept && <Button size="xs" onClick={async () => { await attempt(api(`/research/mentorships/${m.id}/accept`, { method: 'POST' })); stale() }}>{t('adv.accept')}</Button>}<Button size="xs" variant="default" onClick={async () => { await attempt(api(`/research/mentorships/${m.id}/end`, { method: 'POST' })); stale() }}>{t(m.can_accept ? 'adv.refuse' : 'common.cancel')}</Button></Group></Group>
        </Alert>
      ))}
      {section(t('adv.students'), students)}{section(t('adv.myAdvisors'), advisors)}{section(t('adv.past'), past)}
      {q.data && list.length === 0 && <Paper withBorder p="xl" ta="center"><IconFileText size={32} stroke={1.4} /><Text fw={600}>{t('adv.none')}</Text><Text size="sm" c="dimmed">{t('adv.noneHelp')}</Text></Paper>}
      {adding && <NewMentorship onClose={add.close} onDone={() => { add.close(); stale() }} />}
    </Stack>
  )
}
