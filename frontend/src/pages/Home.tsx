import { Badge, Card, Group, SimpleGrid, Stack, Text, ThemeIcon, Title } from '@mantine/core'
import {
  IconAtom,
  IconCalendarEvent,
  IconChartDots,
  IconCpu,
  IconGasStation,
  IconMicroscope,
  IconTool,
  IconCalendarTime,
  IconPackage,
} from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type Booking, type EntrySummary } from '../api'
import { useAuth } from '../auth'
import EntryList from './notebook/EntryList'
import { BookingCard, useBookingsSummary } from './bookings/Bookings'
import { RemoteBookingCard, useRemoteBookings } from './bookings/RemoteBookings'

const MODULES = [
  { key: 'maintenance', icon: IconTool, color: 'orange' },
  { key: 'inventory', icon: IconPackage, color: 'teal' },
  { key: 'gases', icon: IconGasStation, color: 'cyan' },
  { key: 'computing', icon: IconCpu, color: 'grape' },
  { key: 'calendar', icon: IconCalendarEvent, color: 'pink' },
  { key: 'data', icon: IconChartDots, color: 'blue' },
  { key: 'tools', icon: IconAtom, color: 'violet' },
] as const

export default function Home() {
  const { t } = useTranslation()
  const { user } = useAuth()
  const recent = useQuery({ queryKey: ['entries', {}], queryFn: () => api<EntrySummary[]>('/entries') })
  const summary = useBookingsSummary()
  const upcoming = useQuery({
    queryKey: ['bookings', 'mine-upcoming'],
    queryFn: () => api<Booking[]>(`/bookings?mine=true&status=pending,approved&start=${new Date().toISOString()}`),
  })
  const toApprove = summary.data?.to_approve ?? 0
  const remote = useRemoteBookings()
  const now = new Date().toISOString()
  const nextUp = [
    ...(upcoming.data ?? []).map((b) => ({ start: b.start, el: <BookingCard key={`l${b.id}`} b={b} /> })),
    ...(remote.data ?? [])
      .filter((rb) => rb.end > now && (rb.status === 'pending' || rb.status === 'approved'))
      .map((rb) => ({ start: rb.start, el: <RemoteBookingCard key={`r${rb.id}`} rb={rb} /> })),
  ]
    .sort((a, b) => a.start.localeCompare(b.start))
    .slice(0, 4)

  return (
    <Stack gap="xl">
      <Title order={2}>{t('home.greeting', { name: user.full_name.split(' ')[0] || user.username })}</Title>

      <SimpleGrid cols={{ base: 1, sm: 3 }}>
        <Card withBorder component={Link} to="/equipment" className="card-link">
          <Group>
            <ThemeIcon variant="light" color="orange" size="xl">
              <IconMicroscope size={24} />
            </ThemeIcon>
            <div>
              <Text fw={600}>{t('equipment.title')}</Text>
              <Text size="sm" c="dimmed">{t('equipment.book')} →</Text>
            </div>
          </Group>
        </Card>
        <Card withBorder component={Link} to="/bookings" className="card-link">
          <Group>
            <ThemeIcon variant="light" color="indigo" size="xl">
              <IconCalendarTime size={24} />
            </ThemeIcon>
            <div>
              <Text fw={600}>{t('bookings.mine')}</Text>
              <Text size="sm" c="dimmed">{t('bookings.upcoming')}: {summary.data?.my_upcoming ?? '–'}</Text>
            </div>
          </Group>
        </Card>
        {toApprove > 0 && (
          <Card withBorder component={Link} to="/bookings?tab=approve" className="card-link" style={{ borderColor: 'var(--mantine-color-red-filled)' }}>
            <Group>
              <ThemeIcon variant="filled" color="red" size="xl">
                <Text fw={700}>{toApprove}</Text>
              </ThemeIcon>
              <div>
                <Text fw={600}>{t('bookings.toApprove')}</Text>
                <Text size="sm" c="dimmed">{t('bookings.approve')} →</Text>
              </div>
            </Group>
          </Card>
        )}
      </SimpleGrid>

      {nextUp.length > 0 && (
        <section>
          <Title order={4} mb="sm">
            {t('bookings.upcoming')}
          </Title>
          <Stack gap="xs">
            {nextUp.map((x) => x.el)}
          </Stack>
        </section>
      )}

      <section>
        <Group justify="space-between" mb="sm">
          <Title order={4}>{t('home.recent')}</Title>
          <Text component={Link} to="/notebook" size="sm" c="indigo">
            {t('nav.notebook')} →
          </Text>
        </Group>
        <EntryList entries={recent.data?.slice(0, 5)} loading={recent.isPending} />
      </section>

      <section>
        <Title order={4}>{t('home.modulesTitle')}</Title>
        <Text c="dimmed" size="sm" mb="md">
          {t('home.modulesText')}
        </Text>
        <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
          {MODULES.map((m) => (
            <Card key={m.key} withBorder padding="md" component={Link} to={`/soon/${m.key}`} className="card-link">
              <Group justify="space-between" mb="xs">
                <ThemeIcon variant="light" color={m.color} size="lg">
                  <m.icon size={20} />
                </ThemeIcon>
                <Badge size="xs" variant="light" color="gray">
                  {t('nav.soon')}
                </Badge>
              </Group>
              <Text fw={600}>{t(`nav.${m.key}`)}</Text>
              <Text size="sm" c="dimmed">
                {t(`modules.${m.key}`)}
              </Text>
            </Card>
          ))}
        </SimpleGrid>
      </section>
    </Stack>
  )
}
