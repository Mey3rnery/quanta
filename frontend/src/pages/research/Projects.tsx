// All the projects you take part in.
import { Anchor, Badge, Button, Card, Group, Loader, Modal, Paper, Progress, Select, SimpleGrid, Stack, Text, Textarea, TextInput, Title } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { IconPlus, IconSitemap } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../../api'
import { useAuth } from '../../auth'
import { useLabs, useUsers } from '../../components/common'
import { useRefreshNotebook, useTitle } from '../notebook/tree'
import { dayText, DayInput, Faces, PeoplePick } from './bits'
import type { Project } from './model'
import { attempt, useStale } from './usePlan'

export const useProjectList = () => useQuery({ queryKey: ['projects-list'], queryFn: () => api<Project[]>('/research/projects') })

export function ProjectCard({ p }: { p: Project }) {
  const { t } = useTranslation(), name = useTitle()
  const tight = p.due && p.end && p.end > p.due
  return (
    <Card withBorder component={Link} to={`/projects/${p.id}`} className="card-link">
      <Group justify="space-between" wrap="nowrap" mb={4}><Text fw={600} truncate>{p.icon && <span className="emoji">{p.icon} </span>}{name(p.name)}</Text>{p.status !== 'active' ? <Badge size="sm" color="gray" variant="light" style={{ flexShrink: 0 }}>{t(`proj.statuses.${p.status}`)}</Badge> : p.lab && <Badge size="sm" variant="light" style={{ flexShrink: 0 }}>{p.lab.code}</Badge>}</Group>
      <Text size="sm" c="dimmed" lineClamp={2} mih={40}>{p.goal}</Text>
      <Progress value={p.progress} size="sm" my="xs" aria-label={`${Math.round(p.progress)}%`} />
      <Group justify="space-between" wrap="nowrap">
        <div><Text size="xs" c={tight ? 'red' : 'dimmed'}>{p.end ? t('proj.endsOn', { date: dayText(p.end, true) }) : t('proj.noPlan')}</Text>{p.late > 0 && <Text size="xs" c="red">{t('proj.nLate', { count: p.late })}</Text>}</div>
        <Faces people={p.team} size={24} />
      </Group>
    </Card>
  )
}

export function NewProject({ onClose, people = [] }: { onClose: () => void; people?: number[] }) {
  const { t } = useTranslation(), { user } = useAuth()
  const labs = useLabs(), users = useUsers(), navigate = useNavigate(), refresh = useRefreshNotebook(), stale = useStale()
  const mine = (labs.data ?? []).filter((l) => l.my_role)
  const [v, setV] = useState({ name: '', goal: '', start: null as string | null, due: null as string | null, lab: null as string | null, team: people })
  const [busy, setBusy] = useState(false)
  const save = async () => {
    setBusy(true)
    const p = await attempt(api<Project>('/research/projects', { json: { name: v.name, goal: v.goal, start: v.start, due: v.due, lab_id: v.lab ? Number(v.lab) : null, team: v.team.map((user_id) => ({ user_id })) } }))
    setBusy(false)
    if (p) { refresh(); stale(); navigate(`/projects/${p.id}?view=pert`) }
  }
  return (
    <Modal opened onClose={onClose} title={t('proj.new')}>
      <Stack>
        <TextInput data-autofocus required label={t('common.name')} value={v.name} onChange={(e) => setV({ ...v, name: e.currentTarget.value })} onKeyDown={(e) => e.key === 'Enter' && v.name.trim() && save()} />
        <Textarea autosize minRows={2} label={t('proj.goal')} placeholder={t('proj.goalHint')} value={v.goal} onChange={(e) => setV({ ...v, goal: e.currentTarget.value })} />
        <PeoplePick label={t('proj.team')} value={v.team} onChange={(team) => setV({ ...v, team })} people={(users.data ?? []).filter((u) => u.active && u.id !== user.id).map((u) => ({ id: u.id, name: u.full_name || u.username, username: u.username }))} />
        <Text size="xs" c="dimmed" mt={-8}>{t('proj.teamHelp')}</Text>
        <Group grow align="flex-start"><DayInput label={t('plan.start')} value={v.start} onChange={(start) => setV({ ...v, start })} /><DayInput label={t('proj.due')} value={v.due} onChange={(due) => setV({ ...v, due })} /></Group>
        {mine.length > 0 && <Select label={t('proj.lab')} clearable value={v.lab} data={mine.map((l) => ({ value: String(l.id), label: `${l.code} · ${l.name}` }))} onChange={(lab) => setV({ ...v, lab })} />}
        <Group justify="flex-end"><Button loading={busy} disabled={!v.name.trim()} onClick={save}>{t('common.create')}</Button></Group>
      </Stack>
    </Modal>
  )
}

export default function Projects() {
  const { t } = useTranslation(), { can } = useAuth()
  const q = useProjectList(), [creating, create] = useDisclosure(), [all, setAll] = useState(false)
  const shown = (q.data ?? []).filter((p) => all || p.status !== 'done'), done = (q.data ?? []).filter((p) => p.status === 'done').length
  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <div><Title order={2}>{t('proj.title')}</Title><Text c="dimmed" size="sm">{t('proj.subtitle')}</Text></div>
        {can('member') && <Button leftSection={<IconPlus size={16} />} onClick={create.open}>{t('proj.new')}</Button>}
      </Group>
      {q.isPending && <Loader />}
      {q.data && shown.length === 0 && <Paper withBorder p="xl" ta="center"><IconSitemap size={34} stroke={1.4} /><Text fw={600}>{t('proj.none')}</Text><Text size="sm" c="dimmed">{t('proj.noneHelp')}</Text></Paper>}
      <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>{shown.map((p) => <ProjectCard key={p.id} p={p} />)}</SimpleGrid>
      {done > 0 && !all && <Anchor component="button" type="button" size="sm" onClick={() => setAll(true)}>{t('proj.showDone', { count: done })}</Anchor>}
      {creating && <NewProject onClose={create.close} />}
    </Stack>
  )
}
