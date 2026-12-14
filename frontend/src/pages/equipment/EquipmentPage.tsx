import {
  ActionIcon,
  Alert,
  Anchor,
  Badge,
  Breadcrumbs,
  Button,
  Grid,
  Group,
  Paper,
  Select,
  Stack,
  Table,
  Tabs,
  Text,
  Title,
  Tooltip,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconAlertTriangle, IconCalendarPlus, IconCalendarTime, IconPencil, IconQrcode, IconShieldCheck, IconTool, IconX } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs, { type Dayjs } from 'dayjs'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Backlinks, NewEntryButton } from '../../components/links'
import { api, qs, type Booking, type Equipment, type UsageRow } from '../../api'
import { useAuth } from '../../auth'
import { AskTraining } from '../team/Trainings'
import BookingModal from '../../components/BookingModal'
import QrLabel from '../../components/QrLabel'
import { EquipmentBadge, useLabs, useUsers } from '../../components/common'
import EquipmentMaintenance, { useEquipmentMaintenance } from '../maintenance/EquipmentMaintenance'
import { ReportModal } from '../maintenance/parts'
import WeekCalendar, { startOfWeek } from '../../components/WeekCalendar'

function Field({ label, value }: { label: string; value?: string | number | null }) {
  if (value === '' || value === null || value === undefined) return null
  return (
    <div>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text size="sm">{value}</Text>
    </div>
  )
}

export default function EquipmentPage() {
  const { t } = useTranslation()
  const { can } = useAuth()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const id = Number(useParams().equipmentId)
  const [week, setWeek] = useState(() => startOfWeek(dayjs()))
  const [bookOpen, book] = useDisclosure()
  const [pickedStart, setPickedStart] = useState<Dayjs | null>(null)
  const [label, setLabel] = useState(false)
  const [asking, setAsking] = useState(false)
  const [trainee, setTrainee] = useState<string | null>(null)
  const users = useUsers()
  const labs = useLabs()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') ?? 'agenda'
  const asked = params.get('book') // from the notice that a time is free again
  useEffect(() => {
    if (!asked) return
    const s = dayjs(asked)
    if (s.isValid()) {
      setWeek(startOfWeek(s))
      setPickedStart(s)
      book.open()
    }
    setParams((p) => { p.delete('book'); return p }, { replace: true })
  }, [asked]) // eslint-disable-line react-hooks/exhaustive-deps
  const [reportOpen, report] = useDisclosure()
  const maint = useEquipmentMaintenance(id)
  const attention =
    (maint.data?.tickets.filter((x) => ['open', 'in_progress', 'waiting_parts'].includes(x.status)).length ?? 0) +
    (maint.data?.plans.filter((p) => p.state !== 'ok').length ?? 0) +
    (maint.data?.sensors.filter((x) => x.state === 'warn' || x.state === 'alarm').length ?? 0)

  const eq = useQuery({ queryKey: ['equipment', id], queryFn: () => api<Equipment>(`/equipment/${id}`) })
  const bookings = useQuery({
    queryKey: ['bookings', { equipment_id: id, week: week.toISOString() }],
    queryFn: () =>
      api<Booking[]>('/bookings' + qs({ equipment_id: id, start: week.toISOString(), end: week.add(7, 'day').toISOString() })),
  })
  const usage = useQuery({ queryKey: ['usage', id], queryFn: () => api<UsageRow[]>(`/equipment/${id}/usage`) })

  if (!eq.data) return null
  const e = eq.data
  const bookable = e.status === 'available' && can('member')

  const setTraining = async (userId: number, on: boolean) => {
    try {
      const updated = await api<Equipment>(`/equipment/${id}/training/${userId}`, { method: on ? 'PUT' : 'DELETE' })
      qc.setQueryData(['equipment', id], updated)
    } catch (err) {
      notifications.show({ color: 'red', message: (err as Error).message })
    }
  }

  return (
    <Stack gap="lg">
      <Breadcrumbs>
        <Anchor component={Link} to="/equipment" size="sm">
          {t('equipment.title')}
        </Anchor>
        <Anchor component={Link} to={`/labs/${e.lab_id}`} size="sm">
          {e.lab_code}
        </Anchor>
      </Breadcrumbs>

      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="sm">
            <Title order={2}>{e.name}</Title>
            <EquipmentBadge status={e.status} />
          </Group>
          <Text c="dimmed" size="sm">
            {[e.lab_name, e.category, e.manufacturer && `${e.manufacturer} ${e.model}`.trim(), e.location].filter(Boolean).join(' · ')}
          </Text>
        </div>
        <Group>
          <Button variant="default" leftSection={<IconQrcode size={16} />} onClick={() => setLabel(true)}>{t('inventory.label')}</Button>
          {can('member') && (
            <Button variant="subtle" color="orange" leftSection={<IconAlertTriangle size={16} />} onClick={report.open}>
              {t('maintenance.report')}
            </Button>
          )}
          {e.can_manage && (
            <Button variant="default" leftSection={<IconPencil size={16} />} component={Link} to={`/equipment/${id}/edit`}>
              {t('common.edit')}
            </Button>
          )}
          {bookable && (
            <Button
              leftSection={<IconCalendarPlus size={16} />}
              onClick={() => {
                setPickedStart(null)
                book.open()
              }}
            >
              {t('equipment.book')}
            </Button>
          )}
        </Group>
      </Group>

      {e.status !== 'available' && (
        <Alert color={e.status === 'maintenance' ? 'orange' : 'red'} title={t(`equipment.statuses.${e.status}`)}>
          {e.status_note}
        </Alert>
      )}

      <Tabs value={tab} onChange={(v) => setParams(v === 'agenda' ? {} : { tab: v ?? 'agenda' }, { replace: true })}>
        <Tabs.List>
          <Tabs.Tab value="agenda" leftSection={<IconCalendarTime size={16} />}>
            {t('maintenance.agenda')}
          </Tabs.Tab>
          <Tabs.Tab
            value="maintenance"
            leftSection={<IconTool size={16} />}
            rightSection={attention ? <Badge size="sm" color="red" circle>{attention}</Badge> : null}
          >
            {t('maintenance.title')}
          </Tabs.Tab>
        </Tabs.List>
      </Tabs>

      {tab === 'maintenance' ? (
        <EquipmentMaintenance equipment={e} lab={labs.data?.find((l) => l.id === e.lab_id)} onReport={report.open} />
      ) : (
      <Grid gap="xl">
        <Grid.Col span={{ base: 12, lg: 8.5 }}>
          <WeekCalendar
            weekStart={week}
            onWeekChange={setWeek}
            bookings={bookings.data ?? []}
            onPick={
              bookable
                ? (s) => {
                    setPickedStart(s)
                    book.open()
                  }
                : undefined
            }
            onOpen={(b) => navigate(`/bookings/${b.id}`)}
          />
        </Grid.Col>

        <Grid.Col span={{ base: 12, lg: 3.5 }}>
          <Stack gap="md">
            <Paper withBorder p="md">
              <Stack gap="xs">
                <Text size="xs" tt="uppercase" fw={600} c="dimmed">
                  {t('equipment.rules')}
                </Text>
                <Group gap={6}>
                  <Badge variant="light" color={e.approval_policy === 'none' ? 'teal' : 'indigo'}>
                    {t(`equipment.policies.${e.approval_policy}`)}
                  </Badge>
                  {e.requires_training && (
                    <Badge variant="light" color={e.i_am_trained ? 'green' : 'orange'} leftSection={<IconShieldCheck size={12} />}>
                      {e.i_am_trained ? t('equipment.youAreTrained') : t('equipment.requiresTraining')}
                    </Badge>
                  )}
                </Group>
                {e.requires_training && !e.i_am_trained && !e.can_manage && can('member') && <Button size="xs" variant="light" onClick={() => setAsking(true)}>{t('train.ask')}</Button>}
                {asking && <AskTraining target={`e${e.id}`} name={e.name} onClose={() => setAsking(false)} onDone={() => { setAsking(false); notifications.show({ color: 'teal', message: t('train.asked') }) }} />}
                <Field label={t('equipment.maxHours')} value={e.max_booking_hours ?? t('equipment.noLimit')} />
                {e.min_notice_hours > 0 && <Field label={t('equipment.minNotice')} value={e.min_notice_hours} />}
                <Field label={t('equipment.responsible')} value={e.responsible?.name ?? t('equipment.noResponsible')} />
              </Stack>
            </Paper>

            <Paper withBorder p="md">
              <Stack gap="xs">
                <Text size="xs" tt="uppercase" fw={600} c="dimmed">
                  {t('equipment.details')}
                </Text>
                <Field label={t('equipment.serial')} value={e.serial_number} />
                <Field label={t('equipment.assetTag')} value={e.asset_tag} />
                {e.description && <Text size="sm">{e.description}</Text>}
              </Stack>
            </Paper>

            {(e.requires_training || e.trained.length > 0 || e.can_manage) && (
              <Paper withBorder p="md">
                <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb="xs">
                  {t('equipment.trained')}
                </Text>
                <Stack gap={4}>
                  {e.trained.length === 0 && (
                    <Text size="sm" c="dimmed">
                      {t('equipment.noTrained')}
                    </Text>
                  )}
                  {e.trained.map((p) => (
                    <Group key={p.id} justify="space-between" gap={4}>
                      <Text size="sm">{p.name}</Text>
                      {e.can_manage && (
                        <ActionIcon size="sm" variant="subtle" color="gray" onClick={() => setTraining(p.id, false)}>
                          <IconX size={14} />
                        </ActionIcon>
                      )}
                    </Group>
                  ))}
                  {e.can_manage && (
                    <Select
                      mt="xs"
                      size="xs"
                      placeholder={t('equipment.addTrained')}
                      searchable
                      value={trainee}
                      data={(users.data ?? [])
                        .filter((u) => u.active && !e.trained.some((p) => p.id === u.id))
                        .map((u) => ({ value: String(u.id), label: u.full_name || u.username }))}
                      onChange={(v) => {
                        if (v) setTraining(Number(v), true)
                        setTrainee(null)
                      }}
                    />
                  )}
                </Stack>
              </Paper>
            )}

            <Paper withBorder p="md">
              <Text size="xs" tt="uppercase" fw={600} c="dimmed">
                {t('equipment.usage')}
              </Text>
              <Text size="sm" mb="xs">
                {t('equipment.usageTotal', { hours: e.usage_hours.toFixed(1) })}
              </Text>
              {usage.data && usage.data.length > 0 && (
                <Table fz="sm" verticalSpacing={4}>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th />
                      <Table.Th ta="right">{t('equipment.sessions')}</Table.Th>
                      <Table.Th ta="right">{t('equipment.hours')}</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {usage.data.map((r) => (
                      <Table.Tr key={r.user.id}>
                        <Table.Td>
                          <Tooltip label={`@${r.user.username}`}>
                            <span>{r.user.name}</span>
                          </Tooltip>
                        </Table.Td>
                        <Table.Td ta="right">{r.bookings}</Table.Td>
                        <Table.Td ta="right">{r.hours.toFixed(1)}</Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              )}
            </Paper>
            <Backlinks kind="equipment" id={e.id} />
            <NewEntryButton refs={[{ kind: 'equipment', id: e.id, label: e.name }]} title={e.name} />
          </Stack>
        </Grid.Col>
      </Grid>

      )}

      <QrLabel opened={label} onClose={() => setLabel(false)} path={`/equipment/${e.id}`} title={e.name}
        lines={[[e.lab_code, e.location].filter(Boolean).join(' · '), e.responsible ? `${t('equipment.responsible')}: ${e.responsible.name}` : '']} />
      <BookingModal equipment={e} opened={bookOpen} onClose={book.close} initialStart={pickedStart} />
      <ReportModal
        opened={reportOpen}
        onClose={report.close}
        equipmentId={e.id}
        equipmentName={e.name}
        canTakeOffline={e.can_manage}
        onDone={(tid) => navigate(`/maintenance/tickets/${tid}`)}
      />
    </Stack>
  )
}
