import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Card,
  Group,
  Modal,
  Paper,
  PasswordInput,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  TextInput,
  Title,
  Tooltip,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconBrandGoogle, IconBrandWindows, IconCalendarShare, IconPlugConnected, IconRefresh, IconServer, IconTrash } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, qs } from '../../api'
import CalendarLinkCard from '../../components/CalendarLinkCard'
import WeekCalendar, { startOfWeek } from '../../components/WeekCalendar'

interface Link {
  id: number
  provider: 'caldav' | 'google' | 'microsoft'
  name: string
  calendar_id: string
  calendar_name: string
  push: boolean
  pull: boolean
  color: string
  last_sync_at: string | null
  last_error: string
  items: number
}
interface AgendaItem {
  id: string
  source: string
  kind: 'booking' | 'event' | 'seminar' | 'external' | 'task' | 'project' | 'deadline' | 'meeting'
  title: string
  start: string
  end: string
  all_day?: boolean
  location?: string
  url?: string
  calendar?: string
  color?: string
}

const COLOR: Record<string, string> = { booking: 'indigo', event: 'pink', seminar: 'teal', task: 'blue', project: 'grape', deadline: 'red', meeting: 'orange' }
const ICON = { caldav: IconServer, google: IconBrandGoogle, microsoft: IconBrandWindows }

export default function MyCalendar() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const [week, setWeek] = useState(() => startOfWeek(dayjs()))
  const [caldavOpen, caldav] = useDisclosure()
  const providers = useQuery({ queryKey: ['calsync-providers'], queryFn: () => api<Record<string, boolean>>('/calsync/providers') })
  const links = useQuery({ queryKey: ['calsync-links'], queryFn: () => api<Link[]>('/calsync/links') })
  const agenda = useQuery({
    queryKey: ['agenda', week.toISOString()],
    queryFn: () => api<AgendaItem[]>('/calsync/agenda' + qs({ start: week.toISOString(), end: week.add(7, 'day').toISOString() })),
  })

  // back from Google/Microsoft: sync right away
  useEffect(() => {
    const connected = params.get('connected')
    const error = params.get('error')
    if (connected) notifications.show({ color: 'green', message: t('agenda.connected', { provider: connected }) })
    if (error) notifications.show({ color: 'red', message: `${t('agenda.oauthError')}: ${error}` })
    if (connected || error) setParams({}, { replace: true })
    if (connected && links.data?.length) syncAll()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params, links.data])

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['calsync-links'] })
    qc.invalidateQueries({ queryKey: ['agenda'] })
  }
  const sync = async (l: Link) => {
    try {
      const r = await api<{ stats: Record<string, number> }>(`/calsync/links/${l.id}/sync`, { method: 'POST' })
      notifications.show({ color: 'green', message: t('agenda.synced', r.stats) })
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
    refresh()
  }
  const syncAll = async () => {
    for (const l of links.data ?? []) await sync(l)
  }
  const oauth = async (provider: string) => {
    const { url } = await api<{ url: string }>(`/calsync/oauth/${provider}/start`)
    window.location.href = url
  }

  const events = (agenda.data ?? []).filter((i) => !i.all_day).map((i) => ({
    id: i.id,
    start: i.start,
    end: i.end,
    status: 'approved' as const,
    user: { name: i.title },
    purpose: [i.location, i.calendar].filter(Boolean).join(' · '),
    color: i.kind === 'external' ? i.color : COLOR[i.kind],
    url: i.url,
  }))

  const go = (url?: string) => {
    if (url?.startsWith('http') && !url.includes(location.host)) window.open(url, '_blank', 'noopener')
    else if (url) { const u = new URL(url, location.origin); navigate(u.pathname + u.search) }
  }
  // steps, deadlines and other things of whole days: their dates come as midnights in UTC, the end being the day after
  const whole = (agenda.data ?? []).filter((i) => i.all_day).map((i) => {
    const first = dayjs(i.start.slice(0, 10)), last = dayjs(i.end.slice(0, 10)).subtract(1, 'day'), zero = week.startOf('day')
    return { ...i, from: Math.max(0, first.diff(zero, 'day')), to: Math.min(6, last.diff(zero, 'day')), more: [first.isBefore(zero), last.isAfter(zero.add(6, 'day'))] }
  }).filter((i) => i.to >= 0 && i.from <= 6 && i.to >= i.from).sort((a, b) => a.from - b.from || b.to - a.to)

  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <div>
          <Title order={2}>{t('agenda.title')}</Title>
          <Text c="dimmed" size="sm">
            {t('agenda.subtitle')}
          </Text>
        </div>
        <Group gap={6}>
          <Badge color="indigo" variant="light">{t('agenda.legendBookings')}</Badge>
          <Badge color="pink" variant="light">{t('agenda.legendEvents')}</Badge>
          <Badge color="teal" variant="light">{t('agenda.legendSeminars')}</Badge>
          <Badge color="blue" variant="light">{t('agenda.legendTasks')}</Badge>
          <Badge color="red" variant="light">{t('agenda.legendDeadlines')}</Badge>
          <Badge color="orange" variant="light">{t('agenda.legendMeetings')}</Badge>
          {links.data?.map((l) => (
            <Badge key={l.id} color={l.color} variant="light">{l.calendar_name || l.name}</Badge>
          ))}
        </Group>
      </Group>

      {whole.length > 0 && (
        <Paper withBorder p="sm">
          <Text size="xs" c="dimmed" mb={6}>{t('agenda.allDay')}</Text>
          <div className="all-day">
            {Array.from({ length: 7 }, (_, d) => <Text key={d} size="xs" c="dimmed" style={{ gridColumn: d + 1, gridRow: 1 }}>{week.add(d, 'day').format('ddd D')}</Text>)}
            {whole.map((i) => (
              <button key={i.id} type="button" title={i.title} onClick={() => go(i.url)} className="all-day-item" data-before={i.more[0] || undefined} data-after={i.more[1] || undefined}
                style={{ gridColumn: `${i.from + 1} / ${i.to + 2}`, '--c': `var(--mantine-color-${i.kind === 'external' ? i.color ?? 'gray' : COLOR[i.kind]}-filled)` } as React.CSSProperties}>{i.title}</button>
            ))}
          </div>
        </Paper>
      )}
      <WeekCalendar weekStart={week} onWeekChange={setWeek} bookings={events} onOpen={(e) => go(e.url)} />

      <Paper withBorder p="lg">
        <Group justify="space-between" mb="sm">
          <div>
            <Title order={4}>{t('agenda.connections')}</Title>
            <Text size="sm" c="dimmed">
              {t('agenda.connectionsHelp')}
            </Text>
          </div>
          {!!links.data?.length && (
            <Button variant="light" leftSection={<IconRefresh size={16} />} onClick={syncAll}>
              {t('agenda.syncNow')}
            </Button>
          )}
        </Group>
        <Stack gap="xs">
          {links.data?.map((l) => {
            const Icon = ICON[l.provider]
            return (
              <Card key={l.id} withBorder padding="sm">
                <Group justify="space-between" wrap="nowrap">
                  <Group gap="sm" wrap="nowrap" style={{ minWidth: 0 }}>
                    <Icon size={22} />
                    <div style={{ minWidth: 0 }}>
                      <Text fw={600} truncate>
                        {l.calendar_name || l.name} <Text span c="dimmed" size="sm">· {l.name}</Text>
                      </Text>
                      <Text size="xs" c={l.last_error ? 'red' : 'dimmed'}>
                        {l.last_error || (l.last_sync_at ? t('agenda.lastSync', { date: dayjs(l.last_sync_at).format('DD/MM HH:mm'), n: l.items }) : t('agenda.neverSynced'))}
                      </Text>
                    </div>
                  </Group>
                  <Group gap="md" wrap="nowrap">
                    <Tooltip label={t('agenda.pushHelp')}>
                      <Switch size="xs" label={t('agenda.push')} checked={l.push} onChange={(e) => api(`/calsync/links/${l.id}`, { method: 'PATCH', json: { push: e.currentTarget.checked } }).then(refresh)} />
                    </Tooltip>
                    <Tooltip label={t('agenda.pullHelp')}>
                      <Switch size="xs" label={t('agenda.pull')} checked={l.pull} onChange={(e) => api(`/calsync/links/${l.id}`, { method: 'PATCH', json: { pull: e.currentTarget.checked } }).then(refresh)} />
                    </Tooltip>
                    <ActionIcon variant="subtle" onClick={() => sync(l)} aria-label={t('agenda.syncNow')}>
                      <IconRefresh size={16} />
                    </ActionIcon>
                    <ActionIcon variant="subtle" color="red" onClick={() => api(`/calsync/links/${l.id}`, { method: 'DELETE' }).then(refresh)} aria-label={t('agenda.disconnect')}>
                      <IconTrash size={16} />
                    </ActionIcon>
                  </Group>
                </Group>
              </Card>
            )
          })}
        </Stack>
        <SimpleGrid cols={{ base: 1, sm: 3 }} mt="md">
          <Button variant="default" leftSection={<IconBrandGoogle size={18} />} disabled={!providers.data?.google} onClick={() => oauth('google')}>
            Google Agenda
          </Button>
          <Button variant="default" leftSection={<IconBrandWindows size={18} />} disabled={!providers.data?.microsoft} onClick={() => oauth('microsoft')}>
            Outlook / Microsoft 365
          </Button>
          <Button variant="default" leftSection={<IconServer size={18} />} onClick={caldav.open}>
            {t('agenda.caldav')}
          </Button>
        </SimpleGrid>
        {providers.data && (!providers.data.google || !providers.data.microsoft) && (
          <Text size="xs" c="dimmed" mt="xs">
            {t('agenda.oauthNotConfigured')}
          </Text>
        )}
      </Paper>

      <Group gap="xs">
        <IconCalendarShare size={18} />
        <Text size="sm" c="dimmed">{t('agenda.icalAlternative')}</Text>
      </Group>
      <CalendarLinkCard />
      <CalDavModal opened={caldavOpen} onClose={caldav.close} onDone={() => { refresh(); qc.invalidateQueries({ queryKey: ['calsync-links'] }) }} />
    </Stack>
  )
}

function CalDavModal({ opened, onClose, onDone }: { opened: boolean; onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation()
  const [v, setV] = useState({ url: '', username: '', password: '' })
  const [cals, setCals] = useState<{ id: string; name: string }[] | null>(null)
  const [cal, setCal] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (opened) {
      setCals(null)
      setError(null)
    }
  }, [opened])

  const discover = async () => {
    setBusy(true)
    setError(null)
    try {
      const found = await api<{ id: string; name: string }[]>('/calsync/caldav/discover', { json: v })
      setCals(found)
      setCal(found[0]?.id ?? null)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const connect = async () => {
    setBusy(true)
    try {
      const link = await api<Link>('/calsync/caldav', { json: { ...v, calendar_id: cal } })
      await api(`/calsync/links/${link.id}/sync`, { method: 'POST' }).catch(() => undefined)
      onDone()
      onClose()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal opened={opened} onClose={onClose} title={t('agenda.caldav')}>
      <Stack>
        <Text size="sm" c="dimmed">{t('agenda.caldavHelp')}</Text>
        <TextInput label={t('agenda.caldavUrl')} placeholder="https://nuvem.universidade.br/remote.php/dav/" value={v.url} onChange={(e) => setV({ ...v, url: e.currentTarget.value.trim() })} />
        <TextInput label={t('mail.username')} value={v.username} onChange={(e) => setV({ ...v, username: e.currentTarget.value.trim() })} />
        <PasswordInput label={t('agenda.appPassword')} value={v.password} onChange={(e) => setV({ ...v, password: e.currentTarget.value })} />
        {error && <Alert color="red">{error}</Alert>}
        {cals === null ? (
          <Button onClick={discover} loading={busy} disabled={!v.url || !v.username || !v.password} leftSection={<IconPlugConnected size={16} />}>
            {t('agenda.findCalendars')}
          </Button>
        ) : (
          <>
            <Select label={t('agenda.whichCalendar')} data={cals.map((c) => ({ value: c.id, label: c.name }))} value={cal} onChange={setCal} allowDeselect={false} />
            <Button onClick={connect} loading={busy} disabled={!cal}>
              {t('mail.connect')}
            </Button>
          </>
        )}
      </Stack>
    </Modal>
  )
}
