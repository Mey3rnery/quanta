import { Alert, Anchor, Badge, Button, Card, Group, SegmentedControl, Stack, Tabs, Text, Title } from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router-dom'
import { api, type Booking } from '../../api'
import { BookingBadge, fmtHours, fmtRange } from '../../components/common'
import BookingActions from './BookingActions'
import { RemoteBookingCard, useRemoteBookings } from './RemoteBookings'

export function useBookingsSummary() {
  return useQuery({
    queryKey: ['bookings-summary'],
    queryFn: () => api<{ my_upcoming: number; to_approve: number }>('/bookings-summary'),
    refetchInterval: 60_000,
  })
}

export function BookingCard({ b, showUser = false }: { b: Booking; showUser?: boolean }) {
  const { t } = useTranslation()
  return (
    <Card withBorder padding="sm">
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <div style={{ minWidth: 0 }}>
          <Group gap={8}>
            <Badge variant="light" size="sm">
              {b.lab_code}
            </Badge>
            <Anchor component={Link} to={`/bookings/${b.id}`} fw={600} c="inherit">
              {b.equipment_name}
            </Anchor>
            <BookingBadge status={b.status} />
            {b.from_partner && (
              <Badge size="sm" color="grape" variant="outline">
                {t('partners.badge')}
              </Badge>
            )}
          </Group>
          <Text size="sm" mt={4}>
            {fmtRange(b.start, b.end)} <Text span c="dimmed">· {fmtHours(b.start, b.end)}</Text>
          </Text>
          {showUser && (
            <Text size="sm" c="dimmed">
              {t('bookings.requestedBy')}: <b>{b.user.name}</b>
            </Text>
          )}
          {b.purpose && (
            <Text size="sm" c="dimmed" lineClamp={2}>
              {b.purpose}
            </Text>
          )}
          {showUser && b.training_missing && b.status === 'pending' && (
            <Text size="xs" c="orange" mt={2}>
              <IconAlertTriangle size={12} /> {t('bookings.notTrained')}
            </Text>
          )}
          {b.checkin_at && !b.checkout_at && (
            <Text size="xs" c="orange" fw={600}>
              {t('bookings.inUse', { time: dayjs(b.checkin_at).format('HH:mm') })}
            </Text>
          )}
          {b.used_hours !== null && (
            <Text size="xs" c="dimmed">
              {t('bookings.used', { hours: b.used_hours.toFixed(2) })}
            </Text>
          )}
        </div>
        <BookingActions booking={b} />
      </Group>
    </Card>
  )
}

interface Wait { id: number; equipment_id: number; equipment_name: string; start: string; end: string }

/** Times I asked to be told about. Nothing is shown when there are none. */
function Waits() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['booking-waits'], queryFn: () => api<Wait[]>('/booking-waits') })
  if (!q.data?.length) return null
  return (
    <Alert variant="light" mb="md" title={t('bookings.waitsTitle')}>
      <Stack gap={6}>
        {q.data.map((w) => (
          <Group key={w.id} justify="space-between" wrap="nowrap">
            <Text size="sm">
              <Anchor component={Link} to={`/equipment/${w.equipment_id}`}>{w.equipment_name}</Anchor> · {fmtRange(w.start, w.end)}
            </Text>
            <Button size="compact-xs" variant="subtle" color="gray" onClick={async () => { await api(`/booking-waits/${w.id}`, { method: 'DELETE' }); qc.invalidateQueries({ queryKey: ['booking-waits'] }) }}>
              {t('bookings.stopWaiting')}
            </Button>
          </Group>
        ))}
      </Stack>
    </Alert>
  )
}

export default function Bookings() {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') ?? 'mine'
  const [when, setWhen] = useState<'upcoming' | 'past'>('upcoming')
  const summary = useBookingsSummary()

  const mine = useQuery({ queryKey: ['bookings', 'mine'], queryFn: () => api<Booking[]>('/bookings?mine=true'), enabled: tab === 'mine' })
  const toApprove = useQuery({ queryKey: ['bookings', 'to_approve'], queryFn: () => api<Booking[]>('/bookings?to_approve=true') })
  const remote = useRemoteBookings()

  const now = dayjs()
  const inRange = (end: string) => (when === 'upcoming' ? dayjs(end).isAfter(now) : !dayjs(end).isAfter(now))
  // local and partner bookings in one timeline
  const myList = [
    ...(mine.data ?? []).filter((b) => inRange(b.end)).map((b) => ({ kind: 'local' as const, start: b.start, b })),
    ...(remote.data ?? []).filter((rb) => inRange(rb.end)).map((rb) => ({ kind: 'remote' as const, start: rb.start, rb })),
  ]
  myList.sort((a, b) => (when === 'upcoming' ? a.start.localeCompare(b.start) : b.start.localeCompare(a.start)))

  return (
    <Stack gap="lg">
      <Title order={2}>{t('bookings.title')}</Title>
      <Tabs value={tab} onChange={(v) => setParams({ tab: v ?? 'mine' }, { replace: true })}>
        <Tabs.List>
          <Tabs.Tab value="mine">{t('bookings.mine')}</Tabs.Tab>
          <Tabs.Tab
            value="approve"
            rightSection={summary.data?.to_approve ? <Badge size="sm" color="red" circle>{summary.data.to_approve}</Badge> : null}
          >
            {t('bookings.toApprove')}
          </Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="mine" pt="md">
          <Waits />
          <SegmentedControl
            mb="md"
            value={when}
            onChange={(v) => setWhen(v as 'upcoming' | 'past')}
            data={[
              { value: 'upcoming', label: t('bookings.upcoming') },
              { value: 'past', label: t('bookings.past') },
            ]}
          />
          <Stack gap="xs">
            {myList.length === 0 && !mine.isPending && (
              <Text c="dimmed" ta="center" py="xl">
                {t('bookings.none')}{' '}
                <Anchor component={Link} to="/equipment">
                  {t('equipment.title')} →
                </Anchor>
              </Text>
            )}
            {myList.map((item) =>
              item.kind === 'local' ? <BookingCard key={`l${item.b.id}`} b={item.b} /> : <RemoteBookingCard key={`r${item.rb.id}`} rb={item.rb} />,
            )}
          </Stack>
        </Tabs.Panel>

        <Tabs.Panel value="approve" pt="md">
          <Stack gap="xs">
            {toApprove.data?.length === 0 && (
              <Alert variant="light" color="green">
                {t('bookings.noneToApprove')}
              </Alert>
            )}
            {toApprove.data?.map((b) => (
              <BookingCard key={b.id} b={b} showUser />
            ))}
          </Stack>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  )
}
