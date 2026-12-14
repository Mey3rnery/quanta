// The steps as cards, one column for each state.
import { Badge, Group, Paper, Progress, SimpleGrid, Stack, Text } from '@mantine/core'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { dayText, Faces, StatusPick } from './bits'
import { colorOf, lookOf, STATUS_COLOR, STATUSES, type Status } from './model'
import type { PlanStore } from './usePlan'

export default function Board({ store, onOpen }: { store: PlanStore; onOpen: (id: number) => void }) {
  const { t } = useTranslation()
  const { plan, patch } = store, look = lookOf(plan.settings), edit = plan.project.can_edit
  const [over, setOver] = useState<Status | null>(null)
  const acts = plan.tasks.filter((x) => x.kind !== 'phase')
  return (
    <SimpleGrid cols={{ base: 1, xs: 2, md: 4 }} spacing="sm">
      {STATUSES.map((s) => {
        const list = acts.filter((x) => x.status === s).sort((a, b) => (a.calc?.start ?? '').localeCompare(b.calc?.start ?? ''))
        return (
          <div key={s} className="board-col" data-over={over === s || undefined} onDragOver={(e) => { if (edit) { e.preventDefault(); setOver(s) } }} onDragLeave={() => setOver(null)}
            onDrop={(e) => { e.preventDefault(); setOver(null); const id = Number(e.dataTransfer.getData('text/plain')); if (id && acts.find((x) => x.id === id)?.status !== s) patch(id, { status: s }) }}>
            <Group justify="space-between" mb="xs"><Text size="sm" fw={600}>{t(`tasks.status.${s}`)}</Text><Badge size="sm" variant="light" color={STATUS_COLOR[s]} circle>{list.length}</Badge></Group>
            <Stack gap="xs">
              {list.map((x) => (
                <Paper key={x.id} withBorder p="xs" draggable={edit} onDragStart={(e) => e.dataTransfer.setData('text/plain', String(x.id))} onClick={() => onOpen(x.id)} className="board-card" style={{ borderLeft: `4px solid ${x.calc?.critical ? look.critical : colorOf(x, look, plan.tasks) ?? 'transparent'}` }}>
                  <Text size="sm" fw={500}>{x.priority === 2 && '❗ '}{x.title}</Text>
                  <Group justify="space-between" mt={6} wrap="nowrap">
                    <Text size="xs" c={x.status !== 'done' && x.calc?.end && x.calc.end < plan.today ? 'red' : 'dimmed'}>{dayText(x.calc?.end)}</Text>
                    <Group gap={6} wrap="nowrap"><Faces people={x.people} size={20} /><StatusPick size="xs" value={x.status} onChange={edit ? (status) => patch(x.id, { status }) : undefined} /></Group>
                  </Group>
                  {x.status === 'doing' && <Progress value={x.progress} size={4} mt={6} aria-label={`${x.progress}%`} />}
                </Paper>
              ))}
            </Stack>
          </div>
        )
      })}
    </SimpleGrid>
  )
}
