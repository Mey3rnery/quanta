// What is mine to do, from every project and every advisor, in one list.
import { Loader, Paper, SegmentedControl, Stack, Text, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { api } from '../../api'
import { useAuth } from '../../auth'
import { TaskLine } from './bits'
import type { Task } from './model'
import { QuickTask, TaskDrawer } from './TaskDrawer'

export default function Tasks() {
  const { t } = useTranslation(), { can } = useAuth()
  const [params, setParams] = useSearchParams()
  const scope = params.get('scope') ?? 'mine', open = Number(params.get('task')) || null
  const q = useQuery({ queryKey: ['tasks', scope], queryFn: () => api<Task[]>(`/research/tasks?scope=${scope}`) })
  const one = useQuery({ queryKey: ['tasks', 'one', open], queryFn: () => api<Task>(`/research/tasks/${open}`), enabled: !!open && !q.data?.some((x) => x.id === open) })
  const week = dayjs().add(7, 'day').format('YYYY-MM-DD')
  const groups = [
    ['late', (x: Task) => !!x.late], ['week', (x: Task) => !x.late && !!x.until && x.until <= week], ['later', (x: Task) => !x.late && !!x.until && x.until > week], ['undated', (x: Task) => !x.until],
  ] as const
  const list = (rows: Task[]) => <Paper withBorder px="md" py="xs">{rows.map((x) => <TaskLine key={x.id} task={x} showPeople={scope === 'given'} onOpen={() => setParams({ scope, task: String(x.id) }, { replace: true })} />)}</Paper>
  return (
    <Stack gap="lg" maw={860} mx="auto">
      <div><Title order={2}>{t('tasks.mine')}</Title><Text c="dimmed" size="sm">{t('tasks.mineHelp')}</Text></div>
      {can('member') && <QuickTask />}
      <SegmentedControl w="fit-content" value={scope} onChange={(s) => setParams({ scope: s })} data={(['mine', 'given', 'done'] as const).map((s) => ({ value: s, label: t(`tasks.scopes.${s}`) }))} />
      {q.isPending && <Loader />}
      {q.data?.length === 0 && <Text c="dimmed" ta="center" py="xl">{t(`tasks.none_${scope}`)}</Text>}
      {scope === 'done' ? !!q.data?.length && list(q.data) : groups.map(([k, test]) => {
        const rows = (q.data ?? []).filter(test)
        return rows.length > 0 && <section key={k}><Text size="sm" fw={600} c={k === 'late' ? 'red' : 'dimmed'} mb={6}>{t(`tasks.groups.${k}`)} ({rows.length})</Text>{list(rows)}</section>
      })}
      <TaskDrawer task={q.data?.find((x) => x.id === open) ?? (open ? one.data ?? null : null)} onClose={() => setParams({ scope }, { replace: true })} />
    </Stack>
  )
}
