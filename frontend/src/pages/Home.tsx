import { Badge, Card, Group, SimpleGrid, Stack, Text, ThemeIcon, Title } from '@mantine/core'
import {
  IconAtom,
  IconCalendarEvent,
  IconChartDots,
  IconCpu,
  IconGasStation,
  IconMicroscope,
  IconPackage,
} from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type EntrySummary } from '../api'
import { useAuth } from '../auth'
import EntryList from './notebook/EntryList'

const MODULES = [
  { key: 'equipment', icon: IconMicroscope, color: 'orange' },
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

  return (
    <Stack gap="xl">
      <Title order={2}>{t('home.greeting', { name: user.full_name.split(' ')[0] || user.username })}</Title>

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
