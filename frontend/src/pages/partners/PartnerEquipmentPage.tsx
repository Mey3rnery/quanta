import { Alert, Anchor, Badge, Breadcrumbs, Button, Grid, Group, Paper, Stack, Text, Title } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { IconCalendarPlus, IconWorld } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import dayjs, { type Dayjs } from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, qs, type BusySlot, type PartnerEquipment } from '../../api'
import { useAuth } from '../../auth'
import BookingModal from '../../components/BookingModal'
import { EquipmentBadge } from '../../components/common'
import WeekCalendar, { startOfWeek } from '../../components/WeekCalendar'

export default function PartnerEquipmentPage() {
  const { t } = useTranslation()
  const { can } = useAuth()
  const navigate = useNavigate()
  const params = useParams()
  const peerId = Number(params.peerId)
  const eqId = Number(params.equipmentId)
  const [week, setWeek] = useState(() => startOfWeek(dayjs()))
  const [opened, modal] = useDisclosure()
  const [picked, setPicked] = useState<Dayjs | null>(null)

  const eq = useQuery({
    queryKey: ['peer-equipment', peerId, eqId],
    queryFn: () => api<PartnerEquipment>(`/peers/${peerId}/equipment/${eqId}`),
    retry: false,
  })
  const busy = useQuery({
    queryKey: ['peer-busy', peerId, eqId, week.toISOString()],
    queryFn: () =>
      api<BusySlot[]>(`/peers/${peerId}/equipment/${eqId}/busy` + qs({ start: week.toISOString(), end: week.add(7, 'day').toISOString() })),
    retry: false,
  })

  if (eq.isError) return <Alert color="orange">{(eq.error as Error).message}</Alert>
  if (!eq.data) return null
  const e = eq.data
  const bookable = e.status === 'available' && can('member')
  const events = (busy.data ?? []).map((s, i) => ({
    ...s,
    id: s.remote_booking_id ?? `slot-${i}`,
    user: { name: s.user_name ?? t('partners.reserved') },
  }))

  return (
    <Stack gap="lg">
      <Breadcrumbs>
        <Anchor component={Link} to="/equipment?tab=partners" size="sm">
          {t('partners.tab')}
        </Anchor>
        <Text size="sm">{e.peer_name}</Text>
      </Breadcrumbs>

      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="sm">
            <Title order={2}>{e.name}</Title>
            <EquipmentBadge status={e.status} />
          </Group>
          <Group gap="xs" mt={4}>
            <Badge variant="light" color="grape" leftSection={<IconWorld size={12} />}>
              {e.peer_name}
            </Badge>
            <Text c="dimmed" size="sm">
              {[e.lab_name, e.category, e.manufacturer && `${e.manufacturer} ${e.model}`.trim(), e.location].filter(Boolean).join(' · ')}
            </Text>
          </Group>
        </div>
        {bookable && (
          <Button
            leftSection={<IconCalendarPlus size={16} />}
            onClick={() => {
              setPicked(null)
              modal.open()
            }}
          >
            {t('equipment.book')}
          </Button>
        )}
      </Group>

      {e.status !== 'available' && (
        <Alert color="orange" title={t(`equipment.statuses.${e.status}`)}>
          {e.status_note}
        </Alert>
      )}

      <Grid gap="xl">
        <Grid.Col span={{ base: 12, lg: 8.5 }}>
          {busy.isError && <Alert color="orange" mb="sm">{(busy.error as Error).message}</Alert>}
          <WeekCalendar
            weekStart={week}
            onWeekChange={setWeek}
            bookings={events}
            onPick={
              bookable
                ? (s) => {
                    setPicked(s)
                    modal.open()
                  }
                : undefined
            }
            onOpen={(ev) => ev.mine && navigate(`/bookings/remote/${ev.remote_booking_id}`)}
          />
        </Grid.Col>
        <Grid.Col span={{ base: 12, lg: 3.5 }}>
          <Paper withBorder p="md">
            <Stack gap="xs">
              <Text size="xs" tt="uppercase" fw={600} c="dimmed">
                {t('equipment.rules')}
              </Text>
              <Text size="sm">{t('partners.requestHelp')}</Text>
              <Text size="xs" c="dimmed">
                {t('equipment.maxHours')}
              </Text>
              <Text size="sm">{e.max_booking_hours ?? t('equipment.noLimit')}</Text>
              {e.min_notice_hours > 0 && (
                <>
                  <Text size="xs" c="dimmed">
                    {t('equipment.minNotice')}
                  </Text>
                  <Text size="sm">{e.min_notice_hours}</Text>
                </>
              )}
              {e.description && <Text size="sm">{e.description}</Text>}
            </Stack>
          </Paper>
        </Grid.Col>
      </Grid>

      <BookingModal equipment={e} opened={opened} onClose={modal.close} initialStart={picked} peerId={peerId} />
    </Stack>
  )
}
