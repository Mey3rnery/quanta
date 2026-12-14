// The first screen: what each person has to do today. Someone may be a student, an advisor and a technician at once.
import { Alert, Anchor, Badge, Button, Card, Group, Paper, SimpleGrid, Stack, Table, Text, ThemeIcon, Title } from '@mantine/core'
import { IconAlertTriangle, IconCalendarTime, IconCertificate, IconFileCertificate, IconFlask, IconMicroscope, IconNotebook, IconPackage, IconSchool, IconShoppingCart, IconSitemap, IconTool, IconTruckDelivery, IconArrowsExchange, IconDoorEnter, IconGasStation, type Icon } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type Booking, type EntrySummary } from '../api'
import { useAuth } from '../auth'
import { fmtRange } from '../components/common'
import { BookingCard } from './bookings/Bookings'
import { RemoteBookingCard, useRemoteBookings } from './bookings/RemoteBookings'
import EntryList from './notebook/EntryList'
import { useNotebookActions } from './notebook/tree'
import { type Deadline, DeadlineLine } from './research/Advising'
import { dayText, Face, TaskLine, useLang } from './research/bits'
import type { Person, Task } from './research/model'
import { ProjectCard, useProjectList } from './research/Projects'
import { type Review, ReviewCard } from './research/Reviews'
import { QuickTask, TaskDrawer } from './research/TaskDrawer'
import { useStale } from './research/usePlan'
import { type Checklist, ChecklistCard } from './team/Arrivals'
import type { Loan } from './team/Loans'
import { type Notice, NoticeCard } from './team/Notices'
import type { Doc } from './team/Safety'

interface HomeData { tasks: Task[]; more_tasks: number; deadlines: Deadline[]; to_review: Review[]; returned: Review[]; notices: Notice[]; trainings: { name: string; key: string; expires: string; state: string }[]; checklists: Checklist[]; loans: Loan[]; documents: Doc[]; advises: boolean; staff: boolean; coordinates: boolean }
interface StaffLab { lab: { id: number; code: string; name: string }; waiting: Record<string, number>; today: { id: number; equipment: string; user: string; start: string; end: string }[]; stopped: { id: number; name: string; status: string }[] }
interface Overview { id: number; code: string; name: string; people: number; students: number; equipment: number; stopped: number; hours: number; tickets: number; spent: number; funds_left: number; funds: number }
interface Student { id: number; student: Person; status: string; i_advise: boolean; open?: number; late?: number; to_review?: number; deadline?: Deadline | null; next_meeting?: string | null }

const WAITING: [string, string, Icon][] = [
  ['bookings', '/bookings?tab=approve', IconCalendarTime], ['trainings', '/trainings', IconCertificate], ['orders', '/inventory/orders', IconShoppingCart], ['receive', '/inventory/orders', IconTruckDelivery], ['cryo', '/gases', IconGasStation],
  ['tickets', '/maintenance', IconTool], ['maintenance', '/maintenance', IconTool], ['incidents', '/safety', IconAlertTriangle], ['low', '/inventory', IconPackage], ['expired', '/inventory', IconFlask],
  ['documents', '/safety?tab=documents', IconFileCertificate], ['loans', '/loans', IconArrowsExchange], ['checklists', '/arrivals', IconDoorEnter],
]

function StaffDay() {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['home', 'staff'], queryFn: () => api<StaffLab[]>('/home/staff') })
  return <>{q.data?.map((l) => {
    const waiting = WAITING.filter(([k]) => l.waiting[k] > 0)
    return (
      <section key={l.lab.id}>
        <Title order={4} mb="sm">{t('home.labToday', { lab: l.lab.name })}</Title>
        {waiting.length === 0 ? <Text size="sm" c="dimmed">{t('home.nothingWaiting')}</Text> : (
          <SimpleGrid cols={{ base: 2, sm: 3, lg: 4 }} spacing="sm">{waiting.map(([k, to, I]) => <Card key={k} withBorder p="sm" component={Link} to={k === 'trainings' ? `${to}?lab=${l.lab.id}` : to} className="card-link"><Group gap="sm" wrap="nowrap"><ThemeIcon variant="light" color={['incidents', 'maintenance', 'expired', 'tickets'].includes(k) ? 'red' : 'indigo'} size="lg"><I size={18} /></ThemeIcon><div><Text fw={700} lh={1.1}>{l.waiting[k]}</Text><Text size="xs" c="dimmed">{t(`home.waiting.${k}`, { count: l.waiting[k] })}</Text></div></Group></Card>)}</SimpleGrid>
        )}
        <SimpleGrid cols={{ base: 1, md: 2 }} mt="sm" spacing="sm">
          <Paper withBorder p="md"><Text size="sm" fw={600} mb={6}>{t('home.useToday')}</Text>{l.today.length === 0 && <Text size="sm" c="dimmed">{t('home.noUse')}</Text>}{l.today.map((b) => <Anchor key={b.id} component={Link} to={`/bookings/${b.id}`} display="block" size="sm" c="inherit" py={2}>{fmtRange(b.start, b.end)} · <b>{b.equipment}</b> · {b.user}</Anchor>)}</Paper>
          <Paper withBorder p="md"><Text size="sm" fw={600} mb={6}>{t('home.stopped')}</Text>{l.stopped.length === 0 && <Text size="sm" c="dimmed">{t('home.noneStopped')}</Text>}{l.stopped.map((e) => <Group key={e.id} gap="xs" py={2}><Anchor component={Link} to={`/equipment/${e.id}`} size="sm">{e.name}</Anchor><Badge size="xs" color={e.status === 'maintenance' ? 'orange' : 'red'} variant="light">{t(`equipment.statuses.${e.status}`)}</Badge></Group>)}</Paper>
        </SimpleGrid>
      </section>
    )
  })}</>
}

function Students() {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['mentorships'], queryFn: () => api<Student[]>('/research/mentorships') })
  const rows = (q.data ?? []).filter((m) => m.i_advise && m.status === 'active').sort((a, b) => (b.to_review! + b.late!) - (a.to_review! + a.late!))
  if (!rows.length) return null
  return (
    <section>
      <Group justify="space-between" mb="sm"><Title order={4}>{t('home.students')}</Title><Anchor component={Link} to="/advising" size="sm">{t('adv.title')} →</Anchor></Group>
      <Paper withBorder px="md" py="xs">{rows.map((m) => (
        <Link key={m.id} to={`/advising?open=${m.id}`} className="student-line"><Face p={m.student} size={30} /><Text size="sm" fw={500} style={{ flex: 1, minWidth: 120 }} truncate>{m.student.name}</Text>
          {!!m.to_review && <Badge color="violet" variant="light">{t('adv.nReview', { count: m.to_review })}</Badge>}{!!m.late && <Badge color="red" variant="light">{t('adv.nLate', { count: m.late })}</Badge>}
          {m.deadline && <Text size="xs" c={m.deadline.days_left < 30 ? 'orange' : 'dimmed'}>{t(`adv.kinds.${m.deadline.kind}`)} {dayText(m.deadline.date, true)}</Text>}</Link>
      ))}</Paper>
    </section>
  )
}

function Coordination() {
  const { t } = useTranslation(), { lang } = useLang()
  const q = useQuery({ queryKey: ['home', 'overview'], queryFn: () => api<Overview[]>('/home/overview') })
  if (!q.data?.length) return null
  const money = (v: number) => v.toLocaleString(lang, { style: 'currency', currency: 'BRL', maximumFractionDigits: 0 })
  return (
    <section><Title order={4} mb="sm">{t('home.overview')}</Title><Paper withBorder><Table.ScrollContainer minWidth={760}><Table>
      <Table.Thead><Table.Tr>{(['lab', 'people', 'equipmentCol', 'hours', 'tickets', 'spent', 'funds'] as const).map((k) => <Table.Th key={k}>{t(`home.cols.${k}`)}</Table.Th>)}</Table.Tr></Table.Thead>
      <Table.Tbody>{q.data.map((l) => <Table.Tr key={l.id}><Table.Td><Anchor component={Link} to={`/labs/${l.id}`} size="sm">{l.name}</Anchor></Table.Td><Table.Td>{l.people}{l.students > 0 && <Text span size="xs" c="dimmed"> · {t('home.nStudents', { count: l.students })}</Text>}</Table.Td><Table.Td>{l.equipment}{l.stopped > 0 && <Text span size="xs" c="red"> · {t('home.nStopped', { count: l.stopped })}</Text>}</Table.Td><Table.Td>{Math.round(l.hours)} h</Table.Td><Table.Td>{l.tickets}</Table.Td><Table.Td>{money(l.spent)}</Table.Td><Table.Td>{l.funds ? money(l.funds_left) : '–'}</Table.Td></Table.Tr>)}</Table.Tbody>
    </Table></Table.ScrollContainer></Paper></section>
  )
}

/** Only who looks after the server can do anything about it. Closed, it comes back with the version after this one. */
function NewVersion() {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['updates'], queryFn: () => api<{ now: string; new: { version: string; url: string } | null }>('/updates'), staleTime: 3600_000, refetchInterval: (x) => (x.state.dataUpdateCount < 2 ? 15_000 : 6 * 3600_000) })
  const [hidden, setHidden] = useState(localStorage.getItem('quanta.version-seen'))
  const v = q.data?.new
  if (!v || hidden === v.version) return null
  return (
    <Alert variant="light" withCloseButton closeButtonLabel={t('home.versionLater')} onClose={() => { localStorage.setItem('quanta.version-seen', v.version); setHidden(v.version) }} title={t('home.version', { v: v.version })}>
      <Group gap="sm"><Text size="sm">{t('home.versionHelp', { now: q.data!.now })}</Text><Button size="compact-sm" component="a" href={v.url} target="_blank" rel="noreferrer">{t('home.versionGet')}</Button></Group>
    </Alert>
  )
}

export default function Home() {
  const { t } = useTranslation(), { user, can } = useAuth(), stale = useStale(), { create } = useNotebookActions()
  const q = useQuery({ queryKey: ['home'], queryFn: () => api<HomeData>('/home') }), h = q.data
  const recent = useQuery({ queryKey: ['entries', {}], queryFn: () => api<EntrySummary[]>('/entries') })
  const upcoming = useQuery({ queryKey: ['bookings', 'mine-upcoming'], queryFn: () => api<Booking[]>(`/bookings?mine=true&status=pending,approved&start=${new Date().toISOString()}`) })
  const remote = useRemoteBookings(), projects = useProjectList()
  const [task, setTask] = useState<Task | null>(null)
  const now = new Date().toISOString(), done = () => stale()
  const nextUp = [
    ...(upcoming.data ?? []).map((b) => ({ start: b.start, el: <BookingCard key={`l${b.id}`} b={b} /> })),
    ...(remote.data ?? []).filter((rb) => rb.end > now && (rb.status === 'pending' || rb.status === 'approved')).map((rb) => ({ start: rb.start, el: <RemoteBookingCard key={`r${rb.id}`} rb={rb} /> })),
  ].sort((a, b) => a.start.localeCompare(b.start)).slice(0, 4)
  const active = (projects.data ?? []).filter((p) => p.status === 'active' && p.team.some((m) => m.id === user.id)).slice(0, 3)
  const asks = h ? [
    ...h.trainings.map((x) => ({ key: x.key, icon: IconCertificate, to: '/trainings', red: x.state === 'expired', text: t(x.state === 'expired' ? 'home.trainingLate' : 'home.trainingSoon', { name: x.name, date: dayText(x.expires, true) }) })),
    ...h.documents.map((x) => ({ key: `d${x.id}`, icon: IconFileCertificate, to: '/safety?tab=documents', red: false, text: t('home.mustRead', { title: x.title }) })),
    ...h.loans.map((x) => ({ key: `l${x.id}`, icon: IconArrowsExchange, to: '/loans', red: x.late, text: x.due ? t('home.loanDue', { what: x.what, date: dayText(x.due, true) }) : t('home.loan', { what: x.what }) })),
  ] : []
  return (
    <Stack gap="xl">
      <Group justify="space-between">
        <Title order={2}>{t('home.greeting', { name: user.full_name.split(' ')[0] || user.username })}</Title>
        <Group gap="xs">{can('member') && <Button variant="light" leftSection={<IconNotebook size={16} />} onClick={() => create()}>{t('home.newPage')}</Button>}<Button variant="light" color="orange" leftSection={<IconMicroscope size={16} />} component={Link} to="/equipment">{t('equipment.book')}</Button><Button variant="light" color="grape" leftSection={<IconSitemap size={16} />} component={Link} to="/projects">{t('proj.title')}</Button></Group>
      </Group>
      {can('admin') && <NewVersion />}
      {!!h?.notices.length && <Stack gap="sm">{h.notices.map((n) => <NoticeCard key={n.id} n={n} onDone={done} />)}</Stack>}
      {asks.length > 0 && <Stack gap={6}>{asks.map((x) => <Link key={x.key} to={x.to} className="ask-line" data-red={x.red || undefined}><x.icon size={17} />{x.text}</Link>)}</Stack>}
      {h?.checklists.map((c) => <ChecklistCard key={c.id} c={c} onDone={done} />)}
      {h?.staff && <StaffDay />}
      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="lg">
        <Stack gap="lg">
          <section>
            <Group justify="space-between" mb="sm"><Title order={4}>{t('tasks.mine')}</Title><Anchor component={Link} to="/tasks" size="sm">{h && h.more_tasks > 0 ? t('home.moreTasks', { count: h.more_tasks }) : t('home.allTasks')} →</Anchor></Group>
            <Paper withBorder px="md" py="xs">{h?.tasks.length === 0 && <Text size="sm" c="dimmed" py="xs">{t('tasks.none_mine')}</Text>}{h?.tasks.map((x) => <TaskLine key={x.id} task={x} onOpen={setTask} />)}{can('member') && <div style={{ padding: '8px 0' }}><QuickTask /></div>}</Paper>
          </section>
          {nextUp.length > 0 && <section><Title order={4} mb="sm">{t('bookings.upcoming')}</Title><Stack gap="xs">{nextUp.map((x) => x.el)}</Stack></section>}
        </Stack>
        <Stack gap="lg">
          {!!h?.to_review.length && <section><Title order={4} mb="sm">{t('home.toReview')}</Title><Paper withBorder p="md"><Stack gap="md">{h.to_review.map((r) => <ReviewCard key={r.id} r={r} />)}</Stack></Paper></section>}
          {!!h?.returned.length && <section><Title order={4} mb="sm">{t('home.returned')}</Title><Paper withBorder p="md"><Stack gap="md">{h.returned.map((r) => <ReviewCard key={r.id} r={r} />)}</Stack></Paper></section>}
          {h?.advises && <Students />}
          {!!h?.deadlines.length && <section><Group justify="space-between" mb="sm"><Title order={4}>{t('home.deadlines')}</Title><IconSchool size={18} /></Group><Paper withBorder px="md" py="xs">{h.deadlines.map((d) => <DeadlineLine key={d.id} d={d} />)}</Paper></section>}
          <section><Group justify="space-between" mb="sm"><Title order={4}>{t('home.recent')}</Title><Anchor component={Link} to="/notebook" size="sm">{t('nav.notebook')} →</Anchor></Group><EntryList entries={recent.data?.slice(0, 4)} loading={recent.isPending} /></section>
        </Stack>
      </SimpleGrid>
      {active.length > 0 && <section><Title order={4} mb="sm">{t('home.projects')}</Title><SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>{active.map((p) => <ProjectCard key={p.id} p={p} />)}</SimpleGrid></section>}
      {h?.coordinates && <Coordination />}
      <TaskDrawer task={task} onClose={() => setTask(null)} />
    </Stack>
  )
}
