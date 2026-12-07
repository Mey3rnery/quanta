import { Alert, Badge, Card, Group, Paper, Select, SimpleGrid, Stack, Text, ThemeIcon, Title } from '@mantine/core'
import { IconAlertTriangle, IconCircleCheck, IconClock, IconGauge, IconTool } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, qs, type MaintOverview } from '../../api'
import { useLabs } from '../../components/common'
import { fmtNum } from '../../components/SensorChart'
import { PlanStateBadge, planDueText, SensorStateBadge, SeverityBadge, TicketStatusBadge } from './parts'

export function useMaintenanceOverview(labId?: string | null) {
  return useQuery({
    queryKey: ['maintenance-overview', labId ?? null],
    queryFn: () => api<MaintOverview>('/maintenance/overview' + qs({ lab_id: labId })),
    refetchInterval: 60_000,
  })
}

function Stat({ label, value, color, icon: Icon }: { label: string; value: number; color: string; icon: typeof IconClock }) {
  return (
    <Paper withBorder p="md">
      <Group>
        <ThemeIcon variant={value ? 'filled' : 'light'} color={value ? color : 'gray'} size="lg">
          <Icon size={20} />
        </ThemeIcon>
        <div>
          <Text fw={700} size="xl" lh={1}>
            {value}
          </Text>
          <Text size="sm" c="dimmed">
            {label}
          </Text>
        </div>
      </Group>
    </Paper>
  )
}

export default function MaintenanceOverview() {
  const { t } = useTranslation()
  const labs = useLabs()
  const [labId, setLabId] = useState<string | null>(null)
  const q = useMaintenanceOverview(labId)
  const d = q.data

  return (
    <Stack gap="lg">
      <Group justify="space-between" align="flex-end">
        <div>
          <Title order={2}>{t('maintenance.title')}</Title>
          <Text c="dimmed" size="sm">
            {t('maintenance.subtitle')}
          </Text>
        </div>
        <Select
          placeholder={t('equipment.allLabs')}
          data={(labs.data ?? []).map((l) => ({ value: String(l.id), label: `${l.code} · ${l.name}` }))}
          value={labId}
          onChange={setLabId}
          clearable
          w={260}
        />
      </Group>

      {d && (
        <SimpleGrid cols={{ base: 2, md: 4 }}>
          <Stat label={t('maintenance.overdue')} value={d.counts.overdue} color="red" icon={IconAlertTriangle} />
          <Stat label={t('maintenance.dueSoon')} value={d.counts.due_soon} color="yellow" icon={IconClock} />
          <Stat label={t('maintenance.openTickets')} value={d.counts.open_tickets} color="orange" icon={IconTool} />
          <Stat label={t('maintenance.sensorAlerts')} value={d.counts.sensor_alerts} color="red" icon={IconGauge} />
        </SimpleGrid>
      )}

      {d && !d.plans.length && !d.tickets.length && !d.sensors.length && (
        <Alert color="green" variant="light" icon={<IconCircleCheck size={18} />}>
          {t('maintenance.allGood')}
        </Alert>
      )}

      {d && d.sensors.length > 0 && (
        <section>
          <Title order={4} mb="xs">
            {t('maintenance.sensorAlerts')}
          </Title>
          <Stack gap="xs">
            {d.sensors.map((s) => (
              <Card key={s.id} withBorder padding="sm" component={Link} to={s.owner.link} className="card-link">
                <Group justify="space-between">
                  <div>
                    <Group gap={8}>
                      <Badge variant="light">{s.owner.lab_code}</Badge>
                      <Text fw={600}>
                        {s.owner.name} · {s.name}
                      </Text>
                      <SensorStateBadge state={s.state} />
                      {s.late && <Badge color="orange" variant="light">{t('maintenance.lateReading')}</Badge>}
                    </Group>
                    <Text size="sm">
                      <b>{fmtNum(s.last_value)}</b> {s.unit}{' '}
                      {s.last_at && (
                        <Text span c="dimmed" size="xs">
                          · {dayjs(s.last_at).format('DD/MM HH:mm')}
                        </Text>
                      )}
                    </Text>
                  </div>
                </Group>
              </Card>
            ))}
          </Stack>
        </section>
      )}

      {d && d.tickets.length > 0 && (
        <section>
          <Title order={4} mb="xs">
            {t('maintenance.openTickets')}
          </Title>
          <Stack gap="xs">
            {d.tickets.map((tk) => (
              <Card key={tk.id} withBorder padding="sm" component={Link} to={`/maintenance/tickets/${tk.id}`} className="card-link">
                <Group gap={8}>
                  <Badge variant="light">{tk.equipment.lab_code}</Badge>
                  <Text fw={600}>{tk.title}</Text>
                  <SeverityBadge severity={tk.severity} />
                  <TicketStatusBadge status={tk.status} />
                </Group>
                <Text size="xs" c="dimmed" mt={2}>
                  {tk.equipment.name} · {dayjs(tk.opened_at).format('DD/MM/YYYY')} ·{' '}
                  {tk.from_sensor ? t('maintenance.autoSensor') : t('maintenance.reportedBy', { name: tk.reported_by?.name ?? '—' })}
                  {tk.downtime_hours !== null && ` · ${t('maintenance.downtimeSoFar', { n: tk.downtime_hours })}`}
                </Text>
              </Card>
            ))}
          </Stack>
        </section>
      )}

      {d && d.plans.length > 0 && (
        <section>
          <Title order={4} mb="xs">
            {t('maintenance.plans')}
          </Title>
          <Stack gap="xs">
            {d.plans.map((p) => (
              <Card key={p.id} withBorder padding="sm" component={Link} to={`/equipment/${p.equipment.id}?tab=maintenance`} className="card-link">
                <Group gap={8}>
                  <Badge variant="light">{p.equipment.lab_code}</Badge>
                  <Text fw={600}>
                    {p.equipment.name} · {p.title}
                  </Text>
                  <PlanStateBadge state={p.state} />
                </Group>
                <Text size="sm" mt={2}>
                  {planDueText(t, p)}
                </Text>
              </Card>
            ))}
          </Stack>
        </section>
      )}
    </Stack>
  )
}
