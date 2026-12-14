// One project: summary, PERT diagram, schedule, table, board and forecast, always over the same plan.
import { ActionIcon, Anchor, Badge, Button, Group, Loader, Menu, Modal, Paper, Progress, Select, SimpleGrid, Stack, Tabs, Text, Title } from '@mantine/core'
import { useDisclosure, useLocalStorage } from '@mantine/hooks'
import { IconAdjustments, IconCalendarStats, IconChartHistogram, IconCheck, IconDots, IconFilePlus, IconFileTypePdf, IconFlag, IconLayoutKanban, IconListDetails, IconPhoto, IconPlus, IconSitemap, IconTable, IconTableExport, IconTemplate, IconTrash, IconClipboardList, IconVectorTriangle } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { lazy, Suspense, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../../api'
import { useLabs, useUsers } from '../../components/common'
import { fmtDate } from '../../i18n'
import { PageIcon, useNotebookActions, useTitle } from '../notebook/tree'
import { dayText, DayInput, Faces, Face, TaskLine, useLang } from './bits'
import Board from './Board'
import Customize from './Customize'
import Forecast, { Tile } from './Forecast'
import Gantt, { type GanttHandle } from './Gantt'
import { type Member, type Plan, type Project, short } from './model'
import type { NetworkHandle } from './Network'
import { saveImage } from './picture'
import Start, { ImportModal, TemplateCards } from './Start'
import Report from './Report'
import Table from './Table'
import { PlanTaskDrawer, Saved } from './TaskDrawer'
import { attempt, type PlanStore, usePlanQuery, usePlanStore, useStale } from './usePlan'
import { useAuth } from '../../auth'

const Network = lazy(() => import('./Network'))
type View = 'summary' | 'pert' | 'gantt' | 'table' | 'board' | 'forecast'
const VIEWS: [View, typeof IconSitemap][] = [['summary', IconListDetails], ['pert', IconSitemap], ['gantt', IconCalendarStats], ['table', IconTable], ['board', IconLayoutKanban], ['forecast', IconChartHistogram]]

export function TeamEditor({ project, onSave }: { project: Project; onSave: (team: { user_id: number; role: Member['role'] }[]) => void }) {
  const { t } = useTranslation()
  const users = useUsers(), can = project.can_lead
  const save = (team: Member[]) => onSave(team.map((m) => ({ user_id: m.id, role: m.role })))
  const roles = (['lead', 'member', 'viewer'] as const).map((r) => ({ value: r, label: t(`proj.roles.${r}`) }))
  return (
    <Stack gap="xs">
      <Text size="xs" c="dimmed">{t('proj.teamHelp')}</Text>
      {project.team.map((m) => (
        <Group key={m.id} gap="sm" wrap="nowrap">
          <Face p={m} size={28} /><Text size="sm" truncate style={{ flex: 1 }}>{m.name}</Text>
          {can ? <Select size="xs" w={170} allowDeselect={false} data={roles} value={m.role} aria-label={t('proj.role')} onChange={(r) => save(project.team.map((x) => (x.id === m.id ? { ...x, role: r as Member['role'] } : x)))} /> : <Text size="xs" c="dimmed">{t(`proj.roles.${m.role}`)}</Text>}
          {can && <ActionIcon variant="subtle" color="gray" aria-label={t('tasks.remove')} onClick={() => save(project.team.filter((x) => x.id !== m.id))}><IconTrash size={15} /></ActionIcon>}
        </Group>
      ))}
      {can && <Select size="xs" searchable placeholder={t('proj.addPerson')} value={null} nothingFoundMessage={t('common.none')} onChange={(v) => v && onSave([...project.team.map((m) => ({ user_id: m.id, role: m.role })), { user_id: Number(v), role: 'member' }])}
        data={(users.data ?? []).filter((u) => u.active && !project.team.some((m) => m.id === u.id)).map((u) => ({ value: String(u.id), label: u.full_name ? `${u.full_name} (@${u.username})` : `@${u.username}` }))} />}
    </Stack>
  )
}

function Summary({ store, onOpen }: { store: PlanStore; onOpen: (id: number) => void }) {
  const { t } = useTranslation(), { lang } = useLang(), { user } = useAuth()
  const { plan, id } = store, p = plan.project
  const labs = useLabs(), stale = useStale(), name = useTitle(), { create } = useNotebookActions()
  const full = useQuery({ queryKey: ['project', id], queryFn: () => api<Project>(`/research/projects/${id}`) })
  const change = async (json: unknown, path = '', method = 'PATCH') => { if (await attempt(api(`/research/projects/${id}${path}`, { method, json }))) stale(); await store.send(`/research/projects/${id}/plan`, {}) }
  const mine = plan.tasks.filter((x) => x.kind !== 'phase' && x.status !== 'done' && x.people.some((y) => y.id === user.id)).sort((a, b) => (a.calc?.start ?? '').localeCompare(b.calc?.start ?? ''))
  const line = (x: Plan['tasks'][number]) => ({ ...x, until: x.due ?? x.calc?.end, late: !!(x.due ?? x.calc?.end) && (x.due ?? x.calc!.end!) < plan.today })
  const miles = plan.tasks.filter((x) => x.kind === 'milestone').sort((a, b) => (a.calc?.end ?? '').localeCompare(b.calc?.end ?? ''))
  const tight = p.due && p.end && p.end > p.due
  return (
    <Stack gap="lg">
      <SimpleGrid cols={{ base: 2, md: 4 }}>
        <Paper withBorder p="md"><Text size="xs" c="dimmed">{t('proj.progress')}</Text><Text size="xl" fw={700}>{Math.round(p.progress)}%</Text><Progress value={p.progress} size="sm" mt={4} aria-label={t('proj.progress')} /></Paper>
        <Tile label={t('proj.forecast')} value={p.end ? dayText(p.end, true) : '–'} color={tight ? 'red' : undefined} hint={p.due ? t(tight ? 'proj.afterDue' : 'proj.dueOn', { date: dayText(p.due, true) }) : t('proj.noDue')} />
        <Tile label={t('proj.steps')} value={`${p.done}/${p.total}`} hint={p.late ? <Text span size="xs" c="red">{t('proj.nLate', { count: p.late })}</Text> : t('proj.onTime')} />
        <Tile label={t('proj.length')} value={t('plan.nDays', { n: short(plan.length, lang) })} hint={plan.cost > 0 ? t('proj.cost', { v: plan.cost.toLocaleString(lang, { style: 'currency', currency: 'BRL' }) }) : plan.baseline ? t('proj.against', { date: dayText(plan.baseline.end, true) }) : undefined} />
      </SimpleGrid>
      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="lg">
        <Stack gap="lg">
          <Paper withBorder p="md">
            <Title order={5} mb="xs">{t('proj.about')}</Title>
            <Stack gap="sm">
              <Saved area label={t('proj.goal')} disabled={!p.can_lead} placeholder={t('proj.goalHint')} value={p.goal} onSave={(goal) => change({ goal })} />
              <Group grow>
                <DayInput label={t('plan.start')} clearable={false} disabled={!p.can_lead} value={p.start} onChange={(start) => start && change({ start })} />
                <DayInput label={t('proj.due')} disabled={!p.can_lead} value={p.due} onChange={(due) => change({ due })} />
              </Group>
              <Group grow>
                <Select label={t('proj.status')} allowDeselect={false} disabled={!p.can_lead} value={p.status} data={(['active', 'paused', 'done'] as const).map((s) => ({ value: s, label: t(`proj.statuses.${s}`) }))} onChange={(status) => change({ status })} />
                <Select label={t('proj.lab')} clearable disabled={!p.can_lead} value={p.lab ? String(p.lab.id) : null} data={(labs.data ?? []).filter((l) => l.my_role || l.id === p.lab?.id).map((l) => ({ value: String(l.id), label: l.code }))} onChange={(v) => change({ lab_id: v ? Number(v) : null })} />
              </Group>
            </Stack>
          </Paper>
          <Paper withBorder p="md"><Title order={5} mb="xs">{t('proj.team')}</Title><TeamEditor project={p} onSave={(team) => change(team, '/team', 'PUT')} /></Paper>
        </Stack>
        <Stack gap="lg">
          {mine.length > 0 && <Paper withBorder p="md"><Title order={5} mb="xs">{t('proj.mySteps')}</Title>{mine.slice(0, 6).map((x) => <TaskLine key={x.id} task={line(x)} showProject={false} onOpen={() => onOpen(x.id)} />)}</Paper>}
          {miles.length > 0 && (
            <Paper withBorder p="md">
              <Title order={5} mb="xs">{t('proj.milestones')}</Title>
              {miles.map((m) => <Group key={m.id} gap="sm" wrap="nowrap" py={4}>{m.status === 'done' ? <IconCheck size={16} color="var(--mantine-color-teal-6)" /> : <IconFlag size={16} />}<Anchor component="button" type="button" c="inherit" size="sm" style={{ flex: 1, textAlign: 'left' }} onClick={() => onOpen(m.id)}>{m.title}</Anchor><Text size="sm" c={m.status !== 'done' && m.calc?.end && m.calc.end < plan.today ? 'red' : 'dimmed'}>{dayText(m.calc?.end, true)}</Text></Group>)}
            </Paper>
          )}
          <Paper withBorder p="md">
            <Group justify="space-between" mb="xs"><Title order={5}>{t('proj.pages')}</Title>{p.can_edit && <Button size="compact-sm" variant="light" leftSection={<IconFilePlus size={14} />} onClick={() => create({ parent_id: p.page_id })}>{t('tasks.newPage')}</Button>}</Group>
            <Text size="xs" c="dimmed" mb="xs">{t('proj.pagesHelp')}</Text>
            <Group gap={6} wrap="nowrap" py={3}><PageIcon icon={p.icon} /><Anchor component={Link} to={`/notebook/entries/${p.page_id}`} size="sm" fw={600}>{name(p.name)}</Anchor></Group>
            {full.data?.pages?.slice(0, 12).map((e) => <Group key={e.id} gap={6} wrap="nowrap" py={3} pl={16}><PageIcon icon={e.icon} /><Anchor component={Link} to={`/notebook/entries/${e.id}`} size="sm" truncate style={{ flex: 1 }}>{name(e.title)}</Anchor><Text size="xs" c="dimmed" style={{ whiteSpace: 'nowrap' }}>{e.author} · {fmtDate(e.updated_at, false)}</Text></Group>)}
          </Paper>
        </Stack>
      </SimpleGrid>
    </Stack>
  )
}

function Loaded({ plan }: { plan: Plan }) {
  const { t } = useTranslation()
  const store = usePlanStore(plan), p = plan.project, id = p.id, name = useTitle()
  const [params, setParams] = useSearchParams()
  const [last, setLast] = useLocalStorage<View>({ key: 'quanta.plan-view', defaultValue: 'summary' })
  const asked = params.get('view') as View | null
  const view: View = asked && VIEWS.some((v) => v[0] === asked) ? asked : params.get('task') ? (last === 'summary' ? 'table' : last) : 'summary'
  const open = Number(params.get('task')) || null
  const to = (change: Record<string, string | null>) => setParams((old) => { const n = new URLSearchParams(old); for (const [k, v] of Object.entries(change)) if (v) n.set(k, v); else n.delete(k); return n }, { replace: true })
  const onOpen = (n: number) => to({ task: String(n) })
  const [custom, customize] = useDisclosure(), [modal, setModal] = useState<'paste' | 'template' | 'report' | null>(null)
  const pert = useRef<NetworkHandle>(null), gantt = useRef<GanttHandle>(null)
  const picture = async (kind: 'png' | 'svg') => { const s = (view === 'pert' ? pert : gantt).current?.shot(); if (s) await saveImage(s, name(p.name), kind) }
  const empty = plan.tasks.length === 0, planView = view !== 'summary' && view !== 'forecast'
  const addStep = async () => { const out = await store.add({ title: t('plan.newStep'), days: 5 }); if (out?.task_id) onOpen(out.task_id) }
  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-start">
        <div style={{ minWidth: 0 }}>
          <Anchor component={Link} to="/projects" size="sm">{t('proj.title')}</Anchor>
          <Group gap="sm"><Title order={2}>{p.icon && `${p.icon} `}{name(p.name)}</Title>{p.status !== 'active' && <Badge color="gray">{t(`proj.statuses.${p.status}`)}</Badge>}</Group>
        </div>
        <Group gap="sm"><Button size="xs" variant="default" leftSection={<IconFileTypePdf size={16} />} onClick={() => setModal('report')}>{t('proj.report.button')}</Button><Faces people={p.team} size={30} max={6} /></Group>
      </Group>
      <Tabs value={view} onChange={(v) => { setLast(v as View); to({ view: v, task: null }) }} keepMounted={false}>
        <Tabs.List>{VIEWS.map(([v, Icon]) => <Tabs.Tab key={v} value={v} leftSection={<Icon size={16} />}>{t(`proj.views.${v}`)}</Tabs.Tab>)}</Tabs.List>
      </Tabs>
      {planView && !empty && (
        <Group gap="xs">
          {p.can_edit && <Button size="xs" leftSection={<IconPlus size={15} />} onClick={addStep}>{t('plan.newStep')}</Button>}
          {p.can_edit && <Button size="xs" variant="default" leftSection={<IconAdjustments size={15} />} onClick={customize.open}>{t('plan.customize')}</Button>}
          <Menu withinPortal shadow="md">
            <Menu.Target><Button size="xs" variant="default" leftSection={<IconDots size={15} />}>{t('plan.options')}</Button></Menu.Target>
            <Menu.Dropdown>
              {p.can_edit && (
                <>
                  <Menu.Item leftSection={<IconTemplate size={15} />} onClick={() => setModal('template')}>{t('plan.addTemplate')}</Menu.Item>
                  <Menu.Item leftSection={<IconClipboardList size={15} />} onClick={() => setModal('paste')}>{t('plan.paste')}</Menu.Item>
                  <Menu.Item leftSection={<IconCheck size={15} />} onClick={() => store.send(`/research/projects/${id}/baseline`, { method: 'PUT' })}>{t(plan.baseline ? 'plan.baselineAgain' : 'plan.saveBaseline')}</Menu.Item>
                  {plan.baseline && <Menu.Item leftSection={<IconTrash size={15} />} onClick={() => store.send(`/research/projects/${id}/baseline`, { method: 'DELETE' })}>{t('plan.dropBaseline')}</Menu.Item>}
                  <Menu.Divider />
                </>
              )}
              {(view === 'pert' || view === 'gantt') && (
                <>
                  <Menu.Item leftSection={<IconPhoto size={15} />} onClick={() => picture('png')}>{t('plan.savePng')}</Menu.Item>
                  <Menu.Item leftSection={<IconVectorTriangle size={15} />} onClick={() => picture('svg')}>{t('plan.saveSvg')}</Menu.Item>
                </>
              )}
              <Menu.Item component="a" href={`/api/research/projects/${id}/plan.csv`} leftSection={<IconTableExport size={15} />}>{t('plan.saveCsv')}</Menu.Item>
            </Menu.Dropdown>
          </Menu>
          {plan.baseline && <Text size="xs" c="dimmed">{t('plan.baselineAt', { date: dayText(plan.baseline.at.slice(0, 10), true), end: dayText(plan.baseline.end, true) })}</Text>}
        </Group>
      )}
      {view === 'summary' ? <Summary store={store} onOpen={onOpen} />
        : empty ? <Start store={store} />
          : view === 'pert' ? <Suspense fallback={<Loader />}><Network store={store} onOpen={onOpen} handle={pert} /></Suspense>
            : view === 'gantt' ? <Gantt store={store} onOpen={onOpen} handle={gantt} />
              : view === 'table' ? <Table store={store} onOpen={onOpen} />
                : view === 'board' ? <Board store={store} onOpen={onOpen} />
                  : <Forecast store={store} onOpen={onOpen} />}
      <PlanTaskDrawer store={store} id={open} onClose={() => to({ task: null })} />
      <Customize store={store} opened={custom} onClose={customize.close} />
      {modal === 'report' && <Report id={id} onClose={() => setModal(null)} />}
      {modal === 'paste' && <ImportModal store={store} onClose={() => setModal(null)} />}
      {modal === 'template' && <Modal opened onClose={() => setModal(null)} size="lg" title={t('plan.addTemplate')}><TemplateCards store={store} onDone={() => setModal(null)} /></Modal>}
    </Stack>
  )
}

export default function ProjectPage() {
  const { t } = useTranslation()
  const id = Number(useParams().projectId), q = usePlanQuery(id)
  if (q.isPending) return <Loader />
  if (!q.data) return <Stack align="flex-start"><Title order={3}>{t('proj.gone')}</Title><Text c="dimmed">{(q.error as Error)?.message}</Text><Button component={Link} to="/projects" variant="light">{t('proj.title')}</Button></Stack>
  return <Loaded key={id} plan={q.data} />
}
