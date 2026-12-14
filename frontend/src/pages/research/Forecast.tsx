// "When will it really be done?": the plan played thousands of times with the optimistic and pessimistic durations.
import { Alert, Loader, Paper, Progress, SimpleGrid, Stack, Text, Title, Tooltip, UnstyledButton } from '@mantine/core'
import dayjs from 'dayjs'
import { useTranslation } from 'react-i18next'
import { dayText, useLang } from './bits'
import { lookOf, short } from './model'
import { type PlanStore, useSimulation } from './usePlan'

export function Tile({ label, value, hint, color }: { label: string; value: React.ReactNode; hint?: React.ReactNode; color?: string }) {
  return <Paper withBorder p="md"><Text size="xs" c="dimmed">{label}</Text><Text size="xl" fw={700} c={color}>{value}</Text>{hint && <Text size="xs" c="dimmed">{hint}</Text>}</Paper>
}

export default function Forecast({ store, onOpen }: { store: PlanStore; onOpen: (id: number) => void }) {
  const { t } = useTranslation(), { lang } = useLang()
  const { plan, id } = store, look = lookOf(plan.settings)
  const q = useSimulation(id)
  if (q.isPending) return <Loader />
  const s = q.data
  if (!s) return <Alert color="orange">{(q.error as Error)?.message}</Alert>
  const guessed = plan.tasks.some((x) => x.kind === 'task' && x.status !== 'done' && x.best !== null)
  // whole weeks when it is long, so weekends don't leave holes
  const days = s.by_day, span = dayjs(days[days.length - 1]?.date).diff(days[0]?.date, 'day') + 1, size = span <= 40 ? 1 : 7 * Math.ceil(span / 420)
  const bars: { from: string; to: string; share: number }[] = []
  if (days.length) for (let d = dayjs(days[0].date), end = dayjs(days[days.length - 1].date); !d.isAfter(end); d = d.add(size, 'day')) {
    const from = d.format('YYYY-MM-DD'), to = d.add(size - 1, 'day').format('YYYY-MM-DD')
    bars.push({ from, to, share: days.filter((x) => x.date >= from && x.date <= to).reduce((a, x) => a + x.share, 0) })
  }
  const top = Math.max(...bars.map((b) => b.share), 1e-9)
  const risky = plan.tasks.filter((x) => x.kind === 'task' && x.status !== 'done' && (s.often[x.id] ?? 0) >= 0.02).sort((a, b) => s.often[b.id] - s.often[a.id]).slice(0, 12)
  const pct = (v: number) => v > 0.99 && v < 1 ? '>99%' : v > 0 && v < 0.01 ? '<1%' : `${Math.round(v * 100)}%`
  return (
    <Stack gap="lg">
      {!guessed && <Alert color="blue">{t('plan.noEstimates')}</Alert>}
      <SimpleGrid cols={{ base: 2, md: 4 }}>
        {s.chance !== undefined && plan.project.due && <Tile label={t('plan.chanceDue', { date: dayText(plan.project.due, true) })} value={pct(s.chance)} color={s.chance >= 0.8 ? 'teal' : s.chance >= 0.5 ? 'orange' : 'red'} hint={t('plan.chanceHint')} />}
        <Tile label={t('plan.p50')} value={dayText(s.p50, true)} hint={t('plan.p50Hint')} />
        <Tile label={t('plan.p80')} value={dayText(s.p80, true)} hint={t('plan.p80Hint')} />
        <Tile label={t('plan.p95')} value={dayText(s.p95, true)} hint={t('plan.p95Hint')} />
      </SimpleGrid>
      {bars.length > 1 && (
        <Paper withBorder p="md">
          <Title order={5} mb="xs">{t('plan.when')}</Title>
          <div className="histo" role="img" aria-label={t('plan.when')}>
            {bars.map((b) => <Tooltip key={b.from} label={`${dayText(b.from, true)}${b.to !== b.from ? ` – ${dayText(b.to, true)}` : ''}: ${short(b.share * 100, lang)}%`}><div className="histo-slot"><div className="histo-bar" data-late={(plan.project.due && b.from > plan.project.due) || undefined} style={{ height: `${(100 * b.share) / top}%` }} /></div></Tooltip>)}
          </div>
          <div className="histo-axis"><span>{dayText(bars[0].from, true)}</span><span>{dayText(bars[Math.floor(bars.length / 2)].from, true)}</span><span>{dayText(bars[bars.length - 1].to, true)}</span></div>
          <Text size="xs" c="dimmed" mt="xs">{t('plan.whenHelp', { n: s.n.toLocaleString(lang) })}{plan.project.due && ` ${t('plan.lateBars')}`}</Text>
        </Paper>
      )}
      {risky.length > 0 && (
        <Paper withBorder p="md">
          <Title order={5}>{t('plan.risky')}</Title>
          <Text size="sm" c="dimmed" mb="sm">{t('plan.riskyHelp')}</Text>
          <Stack gap={8}>
            {risky.map((x) => (
              <UnstyledButton key={x.id} onClick={() => onOpen(x.id)} className="risk-line">
                <Text size="sm" truncate>{x.title}</Text>
                <Progress value={100 * s.often[x.id]} color={look.critical} aria-label={pct(s.often[x.id])} />
                <Text size="sm" ta="right">{pct(s.often[x.id])}</Text>
              </UnstyledButton>
            ))}
          </Stack>
        </Paper>
      )}
    </Stack>
  )
}
