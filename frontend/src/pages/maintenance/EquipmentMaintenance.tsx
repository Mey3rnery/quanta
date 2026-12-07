import { ActionIcon, Anchor, Badge, Button, Card, Group, Menu, Paper, SegmentedControl, SimpleGrid, Stack, Table, Text, Title } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconCheck, IconDots, IconPlus, IconTrendingUp } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type Equipment, type EquipmentMaintenance as EM, type Lab, type MaintPlan, type Sensor } from '../../api'
import SensorChart, { fmtNum, type Reading } from '../../components/SensorChart'
import {
  CompleteModal,
  PlanModal,
  PlanStateBadge,
  planDueText,
  SensorModal,
  SensorStateBadge,
  SeverityBadge,
  TicketStatusBadge,
  TokenModal,
} from './parts'

export function useEquipmentMaintenance(id: number) {
  return useQuery({ queryKey: ['maintenance', id], queryFn: () => api<EM>(`/equipment/${id}/maintenance`) })
}

function SectionTitle({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <Group justify="space-between" mb="xs">
      <Title order={4}>{children}</Title>
      {action}
    </Group>
  )
}

function SensorCard({ sensor, canManage }: { sensor: Sensor; canManage: boolean }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [days, setDays] = useState('7')
  const [table, setTable] = useState(false)
  const [editOpen, edit] = useDisclosure()
  const [token, setToken] = useState<Sensor | null>(null)
  const q = useQuery({
    queryKey: ['readings', sensor.id, days],
    queryFn: () => api<{ sensor: Sensor; readings: Reading[] }>(`/maintenance/sensors/${sensor.id}/readings?days=${days}`),
    refetchInterval: 60_000,
  })
  const s = q.data?.sensor ?? sensor
  const etaDays = s.eta ? Math.max(0, dayjs(s.eta).diff(dayjs(), 'day', true)) : null

  return (
    <Paper withBorder p="md">
      <Group justify="space-between" align="flex-start" mb="xs" wrap="nowrap">
        <div>
          <Group gap="xs">
            <Text fw={600}>{s.name}</Text>
            <SensorStateBadge state={s.state} />
          </Group>
          <Text size="sm">
            <Text span fw={700} size="lg" style={{ fontVariantNumeric: 'tabular-nums' }}>
              {fmtNum(s.last_value)}
            </Text>{' '}
            {s.unit}
            {s.last_at && (
              <Text span size="xs" c="dimmed">
                {' '}
                · {t('maintenance.lastReading', { date: dayjs(s.last_at).format('DD/MM HH:mm') })}
              </Text>
            )}
          </Text>
        </div>
        <Group gap={4} wrap="nowrap">
          <SegmentedControl size="xs" value={days} onChange={setDays} data={['1', '7', '30', '365'].map((d) => ({ value: d, label: t(`maintenance.range.${d}`) }))} />
          <Menu position="bottom-end">
            <Menu.Target>
              <ActionIcon variant="subtle" color="gray" aria-label="menu">
                <IconDots size={16} />
              </ActionIcon>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Item onClick={() => setTable((x) => !x)}>{table ? t('maintenance.showChart') : t('maintenance.showTable')}</Menu.Item>
              {canManage && <Menu.Item onClick={edit.open}>{t('common.edit')}</Menu.Item>}
              {canManage && (
                <Menu.Item onClick={async () => setToken(await api<Sensor>(`/maintenance/sensors/${sensor.id}/token`, { method: 'POST' }))}>
                  {t('maintenance.newToken')}
                </Menu.Item>
              )}
              {canManage && (
                <Menu.Item
                  color="red"
                  onClick={async () => {
                    await api(`/maintenance/sensors/${sensor.id}`, { method: 'DELETE' })
                    qc.invalidateQueries({ queryKey: ['maintenance', sensor.equipment_id] })
                  }}
                >
                  {t('labs.remove')}
                </Menu.Item>
              )}
            </Menu.Dropdown>
          </Menu>
        </Group>
      </Group>

      <SensorChart sensor={s} readings={q.data?.readings ?? []} showTable={table} />

      {s.slope_per_day !== null && (
        <Group gap={6} mt="xs" wrap="nowrap" align="flex-start">
          <IconTrendingUp size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <Text size="sm" c={s.eta ? 'orange' : 'dimmed'}>
            {s.eta && etaDays !== null
              ? t('maintenance.trendEta', {
                  limit: `${fmtNum(s.eta_limit)} ${s.unit}`,
                  days: etaDays < 1 ? etaDays.toFixed(1) : Math.round(etaDays),
                  date: dayjs(s.eta).format('DD/MM HH:mm'),
                })
              : t('maintenance.trendStable')}
          </Text>
        </Group>
      )}
      <SensorModal opened={editOpen} onClose={edit.close} equipmentId={sensor.equipment_id} sensor={sensor} />
      {token && <TokenModal sensor={token} onClose={() => setToken(null)} />}
    </Paper>
  )
}

export default function EquipmentMaintenance({ equipment, lab, onReport }: { equipment: Equipment; lab?: Lab; onReport: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const m = useEquipmentMaintenance(equipment.id)
  const [planOpen, planModal] = useDisclosure()
  const [editing, setEditing] = useState<MaintPlan | null>(null)
  const [completing, setCompleting] = useState<MaintPlan | null>(null)
  const [sensorOpen, sensorModal] = useDisclosure()

  if (!m.data) return null
  const { plans, tickets, records, sensors, can_manage } = m.data
  const openTickets = tickets.filter((tk) => ['open', 'in_progress', 'waiting_parts'].includes(tk.status))

  return (
    <Stack gap="xl">
      {/* tickets first: an open problem is the most urgent thing */}
      <section>
        <SectionTitle
          action={
            <Button size="xs" color="orange" variant="light" onClick={onReport}>
              {t('maintenance.report')}
            </Button>
          }
        >
          {t('maintenance.tickets')}
        </SectionTitle>
        {tickets.length === 0 && (
          <Text c="dimmed" size="sm">
            {t('maintenance.noTickets')}
          </Text>
        )}
        <Stack gap="xs">
          {[...openTickets, ...tickets.filter((tk) => !openTickets.includes(tk)).slice(0, 5)].map((tk) => (
            <Card key={tk.id} withBorder padding="sm" component={Link} to={`/maintenance/tickets/${tk.id}`} className="card-link">
              <Group justify="space-between" wrap="nowrap">
                <div style={{ minWidth: 0 }}>
                  <Group gap={8}>
                    <Text fw={600} truncate>
                      {tk.title}
                    </Text>
                    <SeverityBadge severity={tk.severity} />
                    <TicketStatusBadge status={tk.status} />
                    {tk.took_offline && tk.status !== 'resolved' && tk.status !== 'closed' && (
                      <Badge color="red" variant="outline" size="sm">
                        {t('maintenance.offline')}
                      </Badge>
                    )}
                  </Group>
                  <Text size="xs" c="dimmed">
                    {dayjs(tk.opened_at).format('DD/MM/YYYY HH:mm')} ·{' '}
                    {tk.from_sensor ? t('maintenance.autoSensor') : t('maintenance.reportedBy', { name: tk.reported_by?.name ?? '—' })}
                  </Text>
                </div>
              </Group>
            </Card>
          ))}
        </Stack>
      </section>

      <section>
        <SectionTitle
          action={
            can_manage && (
              <Button size="xs" leftSection={<IconPlus size={14} />} onClick={() => { setEditing(null); planModal.open() }}>
                {t('maintenance.newPlan')}
              </Button>
            )
          }
        >
          {t('maintenance.plans')}
        </SectionTitle>
        {plans.length === 0 && (
          <Text c="dimmed" size="sm">
            {t('maintenance.noPlans')}
          </Text>
        )}
        <SimpleGrid cols={{ base: 1, md: 2 }}>
          {plans.map((p) => (
            <Paper key={p.id} withBorder p="md" style={p.state === 'overdue' ? { borderColor: 'var(--mantine-color-red-filled)' } : undefined}>
              <Group justify="space-between" align="flex-start" wrap="nowrap">
                <div style={{ minWidth: 0 }}>
                  <Group gap={6}>
                    <Badge size="sm" variant="outline" color={p.kind === 'calibration' ? 'grape' : 'gray'}>
                      {t(`maintenance.kinds.${p.kind}`)}
                    </Badge>
                    <PlanStateBadge state={p.state} />
                  </Group>
                  <Text fw={600} mt={4}>
                    {p.title}
                  </Text>
                  <Text size="sm">{planDueText(t, p)}</Text>
                  <Text size="xs" c="dimmed">
                    {[p.interval_days && t('maintenance.everyDays', { n: p.interval_days }), p.interval_hours && t('maintenance.everyHours', { n: p.interval_hours })]
                      .filter(Boolean)
                      .join(' · ')}{' '}
                    · {p.last_done_at ? t('maintenance.lastDoneAt', { date: dayjs(p.last_done_at).format('DD/MM/YYYY') }) : t('maintenance.neverDone')}
                    {p.assigned_to && ` · ${p.assigned_to.name}`}
                  </Text>
                </div>
                {can_manage && (
                  <Menu position="bottom-end">
                    <Menu.Target>
                      <ActionIcon variant="subtle" color="gray" aria-label="menu">
                        <IconDots size={16} />
                      </ActionIcon>
                    </Menu.Target>
                    <Menu.Dropdown>
                      <Menu.Item onClick={() => { setEditing(p); planModal.open() }}>{t('common.edit')}</Menu.Item>
                      <Menu.Item
                        color="red"
                        onClick={async () => {
                          await api(`/maintenance/plans/${p.id}`, { method: 'DELETE' })
                          qc.invalidateQueries({ queryKey: ['maintenance', equipment.id] })
                          notifications.show({ message: t('common.saved') })
                        }}
                      >
                        {t('labs.remove')}
                      </Menu.Item>
                    </Menu.Dropdown>
                  </Menu>
                )}
              </Group>
              {can_manage && (
                <Button mt="sm" size="xs" variant={p.state === 'ok' ? 'default' : 'filled'} color={p.state === 'ok' ? undefined : 'green'} leftSection={<IconCheck size={14} />} onClick={() => setCompleting(p)}>
                  {t('maintenance.complete')}
                </Button>
              )}
            </Paper>
          ))}
        </SimpleGrid>
      </section>

      <section>
        <SectionTitle
          action={
            can_manage && (
              <Button size="xs" variant="light" leftSection={<IconPlus size={14} />} onClick={sensorModal.open}>
                {t('maintenance.newSensor')}
              </Button>
            )
          }
        >
          {t('maintenance.sensors')}
        </SectionTitle>
        {sensors.length === 0 && (
          <Text c="dimmed" size="sm">
            {t('maintenance.noSensors')}
          </Text>
        )}
        <Stack>
          {sensors.map((s) => (
            <SensorCard key={s.id} sensor={s} canManage={can_manage} />
          ))}
        </Stack>
      </section>

      <section>
        <SectionTitle>{t('maintenance.history')}</SectionTitle>
        {records.length === 0 ? (
          <Text c="dimmed" size="sm">
            {t('maintenance.noHistory')}
          </Text>
        ) : (
          <Table.ScrollContainer minWidth={640}>
            <Table verticalSpacing="xs" fz="sm">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('maintenance.performedAt')}</Table.Th>
                  <Table.Th>{t('maintenance.kind')}</Table.Th>
                  <Table.Th>{t('maintenance.planTitle')}</Table.Th>
                  <Table.Th ta="right">{t('maintenance.downtime')}</Table.Th>
                  <Table.Th ta="right">{t('maintenance.cost')}</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {records.map((r) => (
                  <Table.Tr key={r.id}>
                    <Table.Td style={{ whiteSpace: 'nowrap' }}>
                      {dayjs(r.performed_at).format('DD/MM/YYYY')}
                      <Text size="xs" c="dimmed">
                        {r.performed_by?.name}
                      </Text>
                    </Table.Td>
                    <Table.Td>{t(`maintenance.kinds.${r.kind}`)}</Table.Td>
                    <Table.Td>
                      {r.ticket_id ? (
                        <Anchor component={Link} to={`/maintenance/tickets/${r.ticket_id}`} size="sm">
                          {r.title}
                        </Anchor>
                      ) : (
                        r.title
                      )}
                      {(r.notes || r.certificate || r.provider) && (
                        <Text size="xs" c="dimmed" lineClamp={2}>
                          {[r.provider, r.certificate && `${t('maintenance.certificate')} ${r.certificate}`, r.notes].filter(Boolean).join(' · ')}
                        </Text>
                      )}
                    </Table.Td>
                    <Table.Td ta="right">{r.downtime_hours ?? '–'}</Table.Td>
                    <Table.Td ta="right">{r.cost !== null ? r.cost.toLocaleString(undefined, { minimumFractionDigits: 2 }) : '–'}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
      </section>

      <PlanModal key={editing?.id ?? 'new'} opened={planOpen} onClose={planModal.close} equipmentId={equipment.id} lab={lab} plan={editing ?? undefined} />
      <CompleteModal plan={completing} onClose={() => setCompleting(null)} />
      <SensorModal opened={sensorOpen} onClose={sensorModal.close} equipmentId={equipment.id} />
    </Stack>
  )
}
