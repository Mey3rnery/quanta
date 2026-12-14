import {
  Alert,
  Anchor,
  Badge,
  Breadcrumbs,
  Button,
  Card,
  Group,
  Modal,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Tabs,
  Text,
  Textarea,
  TextInput,
  Title,
} from '@mantine/core'
import { DateTimePicker } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { IconCalendarPlus, IconCheck, IconFileTypePdf, IconMapPin, IconPresentation, IconUpload, IconVideo, IconX } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, qs } from '../../api'
import { useLabs } from '../../components/common'
import Markdown from '../../components/Markdown'
import { fmtSize } from '../../i18n'

type Kind = 'seminar' | 'journal_club' | 'group_meeting' | 'defense' | 'qualifying' | 'course' | 'colloquium' | 'other'
interface Seminar {
  id: number
  lab_id: number
  lab_code: string
  kind: Kind
  title: string
  speaker: { id: number; name: string } | null
  speaker_name: string
  speaker_affiliation: string
  speaker_label: string
  start: string
  end: string
  location: string
  online_url: string
  abstract: string
  abstract_html: string
  open: boolean
  status: 'scheduled' | 'cancelled'
  can_edit: boolean
  attending: 'yes' | 'no' | null
  attendees: number
  files: { id: number; kind: string; filename: string; size: number }[]
  created_by: string | null
}
const KINDS: Kind[] = ['seminar', 'journal_club', 'group_meeting', 'colloquium', 'defense', 'qualifying', 'course', 'other']
const KIND_COLOR: Record<Kind, string> = { seminar: 'indigo', journal_club: 'teal', group_meeting: 'gray', colloquium: 'grape', defense: 'orange', qualifying: 'yellow', course: 'cyan', other: 'gray' }

function DateBlock({ d }: { d: string }) {
  const x = dayjs(d)
  return (
    <div className="sem-date">
      <Text size="xs" tt="uppercase" fw={700} c="dimmed" lh={1}>{x.format('ddd')}</Text>
      <Text fw={800} size="xl" lh={1.1}>{x.format('DD')}</Text>
      <Text size="xs" tt="uppercase" c="dimmed" lh={1}>{x.format('MMM')}</Text>
    </div>
  )
}

function Rsvp({ s, onDone }: { s: Seminar; onDone: (s: Seminar) => void }) {
  const { t } = useTranslation()
  const set = async (status: 'yes' | 'no') => onDone(await api<Seminar>(`/seminars/${s.id}/rsvp`, { json: { status } }))
  if (s.status === 'cancelled') return null
  return (
    <Group gap={4}>
      <Button size="compact-xs" variant={s.attending === 'yes' ? 'filled' : 'default'} color="green" leftSection={<IconCheck size={12} />} onClick={() => set('yes')}>{t('seminars.going')}</Button>
      <Button size="compact-xs" variant={s.attending === 'no' ? 'filled' : 'default'} color="gray" leftSection={<IconX size={12} />} onClick={() => set('no')}>{t('seminars.notGoing')}</Button>
    </Group>
  )
}

function SeminarCard({ s }: { s: Seminar }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  return (
    <Card withBorder padding="md" style={{ opacity: s.status === 'cancelled' ? 0.6 : 1 }}>
      <Group align="flex-start" wrap="nowrap" gap="md">
        <DateBlock d={s.start} />
        <div style={{ flex: 1, minWidth: 0 }}>
          <Group gap={6}>
            <Badge size="sm" variant="light" color={KIND_COLOR[s.kind]}>{t(`seminars.kinds.${s.kind}`)}</Badge>
            <Badge size="sm" variant="outline">{s.lab_code}</Badge>
            {s.open && <Badge size="sm" variant="light" color="grape">{t('seminars.openTag')}</Badge>}
            {s.status === 'cancelled' && <Badge size="sm" color="red">{t('seminars.cancelled')}</Badge>}
          </Group>
          <Anchor component={Link} to={`/seminars/${s.id}`} fw={700} size="lg" c="var(--mantine-color-text)" style={{ textDecoration: s.status === 'cancelled' ? 'line-through' : undefined }}>{s.title}</Anchor>
          <Text size="sm">{s.speaker_label}</Text>
          <Group gap="md" mt={4}>
            <Text size="sm" c="dimmed">{dayjs(s.start).format('HH:mm')}–{dayjs(s.end).format('HH:mm')}</Text>
            {s.location && <Group gap={4}><IconMapPin size={14} /><Text size="sm" c="dimmed">{s.location}</Text></Group>}
            {s.online_url && <Anchor size="sm" href={s.online_url} target="_blank" rel="noopener"><Group gap={4}><IconVideo size={14} />{t('seminars.online')}</Group></Anchor>}
            {s.files.length > 0 && <Group gap={4}><IconFileTypePdf size={14} /><Text size="sm" c="dimmed">{s.files.length}</Text></Group>}
          </Group>
        </div>
        <Stack gap={4} align="flex-end">
          <Rsvp s={s} onDone={() => qc.invalidateQueries({ queryKey: ['seminars'] })} />
          <Text size="xs" c="dimmed">{t('seminars.attendeesN', { count: s.attendees })}</Text>
        </Stack>
      </Group>
    </Card>
  )
}

// ================================================================ list

export default function Seminars() {
  const { t } = useTranslation()
  const labs = useLabs()
  const [tab, setTab] = useState<string | null>('upcoming')
  const [lab, setLab] = useState<string | null>(null)
  const [newOpen, setNewOpen] = useState(false)
  const list = useQuery({ queryKey: ['seminars', tab, lab], queryFn: () => api<Seminar[]>('/seminars' + qs({ past: tab === 'past' ? 'true' : null, lab_id: lab })) })
  const mine = (labs.data ?? []).filter((l) => l.my_role)
  // group by week for the upcoming list
  const groups: [string, Seminar[]][] = []
  for (const s of list.data ?? []) {
    const key = tab === 'past' ? dayjs(s.start).format('MMMM YYYY') : weekLabel(t, s.start)
    const g = groups.find(([k]) => k === key)
    if (g) g[1].push(s)
    else groups.push([key, [s]])
  }
  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <div>
          <Title order={2}>{t('seminars.title')}</Title>
          <Text c="dimmed" size="sm">{t('seminars.subtitle')}</Text>
        </div>
        {mine.length > 0 && <Button leftSection={<IconCalendarPlus size={16} />} onClick={() => setNewOpen(true)}>{t('seminars.new')}</Button>}
      </Group>
      <Group justify="space-between">
        <Tabs value={tab} onChange={setTab}>
          <Tabs.List>
            <Tabs.Tab value="upcoming">{t('seminars.upcoming')}</Tabs.Tab>
            <Tabs.Tab value="past">{t('seminars.past')}</Tabs.Tab>
            <Tabs.Tab value="rotation">{t('seminars.rotation')}</Tabs.Tab>
          </Tabs.List>
        </Tabs>
        {tab !== 'rotation' && <Select placeholder={t('equipment.allLabs')} clearable data={(labs.data ?? []).map((l) => ({ value: String(l.id), label: l.code }))} value={lab} onChange={setLab} w={180} />}
      </Group>
      {tab === 'rotation' ? (
        <Rotation />
      ) : (
        <>
          {list.data?.length === 0 && <Text c="dimmed" ta="center" py="lg">{tab === 'past' ? t('seminars.noPast') : t('seminars.noUpcoming')}</Text>}
          {groups.map(([label, items]) => (
            <section key={label}>
              <Text size="xs" tt="uppercase" fw={700} c="dimmed" mb={6}>{label}</Text>
              <Stack gap="xs">{items.map((s) => <SeminarCard key={s.id} s={s} />)}</Stack>
            </section>
          ))}
        </>
      )}
      <SeminarForm opened={newOpen} onClose={() => setNewOpen(false)} />
    </Stack>
  )
}

function weekLabel(t: (k: string) => string, d: string) {
  const x = dayjs(d)
  const today = dayjs().startOf('day')
  if (x.isSame(today, 'day')) return t('seminars.today')
  if (x.isSame(today.add(1, 'day'), 'day')) return t('seminars.tomorrow')
  if (x.isBefore(today.add(7, 'day'))) return t('seminars.thisWeek')
  if (x.isBefore(today.add(14, 'day'))) return t('seminars.nextWeek')
  return x.format('MMMM YYYY')
}

function Rotation() {
  const { t } = useTranslation()
  const labs = useLabs()
  const mine = (labs.data ?? []).filter((l) => l.my_role)
  const [lab, setLab] = useState<string | null>(null)
  const [kind, setKind] = useState<Kind>('journal_club')
  const labId = lab ?? (mine[0] ? String(mine[0].id) : null)
  const rot = useQuery({
    queryKey: ['seminar-rotation', labId, kind],
    queryFn: () => api<{ user: { id: number; name: string }; last: string | null; times: number }[]>(`/seminars/rotation?lab_id=${labId}&kind=${kind}`),
    enabled: !!labId,
  })
  return (
    <Paper withBorder p="md">
      <Text size="sm" c="dimmed" mb="sm">{t('seminars.rotationHelp')}</Text>
      <Group mb="md">
        <Select data={mine.map((l) => ({ value: String(l.id), label: `${l.code} · ${l.name}` }))} value={labId} onChange={setLab} allowDeselect={false} w={280} />
        <SegmentedControl value={kind} onChange={(k) => setKind(k as Kind)} data={(['journal_club', 'group_meeting', 'seminar'] as const).map((k) => ({ value: k, label: t(`seminars.kinds.${k}`) }))} />
      </Group>
      <Stack gap={6}>
        {rot.data?.map((r, i) => (
          <Group key={r.user.id} justify="space-between" p={6} style={{ borderRadius: 8, background: i === 0 ? 'var(--mantine-primary-color-light)' : undefined }}>
            <Group gap="sm">
              <Text fw={700} w={24} ta="right" c="dimmed">{i + 1}</Text>
              <Text fw={i === 0 ? 700 : 400}>{r.user.name}</Text>
              {i === 0 && <Badge size="sm">{t('seminars.nextUp')}</Badge>}
            </Group>
            <Text size="sm" c="dimmed">{r.last ? t('seminars.lastPresented', { date: dayjs(r.last).format('DD/MM/YYYY'), count: r.times }) : t('seminars.neverPresented')}</Text>
          </Group>
        ))}
      </Stack>
    </Paper>
  )
}

// ================================================================ one seminar

export function SeminarPage() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const id = Number(useParams().seminarId)
  const q = useQuery({ queryKey: ['seminar', id], queryFn: () => api<Seminar>(`/seminars/${id}`) })
  const [editOpen, setEditOpen] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  if (q.isError) return <Alert color="orange">{t('seminars.notFound')}</Alert>
  if (!q.data) return null
  const s = q.data
  const set = (x: Seminar) => {
    qc.setQueryData(['seminar', id], x)
    qc.invalidateQueries({ queryKey: ['seminars'] })
  }
  return (
    <Stack gap="lg" maw={900}>
      <Breadcrumbs>
        <Anchor component={Link} to="/seminars" size="sm">{t('seminars.title')}</Anchor>
        <Text size="sm">{dayjs(s.start).format('DD/MM/YYYY')}</Text>
      </Breadcrumbs>
      <Group align="flex-start" wrap="nowrap" gap="lg">
        <DateBlock d={s.start} />
        <div style={{ flex: 1 }}>
          <Group gap={6}>
            <Badge variant="light" color={KIND_COLOR[s.kind]}>{t(`seminars.kinds.${s.kind}`)}</Badge>
            <Badge variant="outline">{s.lab_code}</Badge>
            {s.open && <Badge variant="light" color="grape">{t('seminars.openTag')}</Badge>}
            {s.status === 'cancelled' && <Badge color="red">{t('seminars.cancelled')}</Badge>}
          </Group>
          <Title order={2} mt={4}>{s.title}</Title>
          <Text size="lg">{s.speaker_label}</Text>
          <Group gap="lg" mt="xs">
            <Text c="dimmed">{dayjs(s.start).format('dddd, DD/MM/YYYY · HH:mm')}–{dayjs(s.end).format('HH:mm')}</Text>
            {s.location && <Group gap={4}><IconMapPin size={16} /><Text c="dimmed">{s.location}</Text></Group>}
            {s.online_url && <Anchor href={s.online_url} target="_blank" rel="noopener"><Group gap={4}><IconVideo size={16} />{t('seminars.joinOnline')}</Group></Anchor>}
          </Group>
        </div>
      </Group>
      <Group justify="space-between">
        <Group>
          <Rsvp s={s} onDone={set} />
          <Text size="sm" c="dimmed">{t('seminars.attendeesN', { count: s.attendees })}</Text>
        </Group>
        {s.can_edit && s.status === 'scheduled' && (
          <Group>
            <Button variant="default" onClick={() => setEditOpen(true)}>{t('common.edit')}</Button>
            <Button variant="subtle" color="red" onClick={async () => {
              if (!confirm(t('seminars.confirmCancel'))) return
              set(await api<Seminar>(`/seminars/${s.id}/cancel`, { method: 'POST' }))
            }}>{t('seminars.cancel')}</Button>
          </Group>
        )}
        {s.can_edit && s.status === 'cancelled' && (
          <Button variant="subtle" color="red" onClick={async () => { await api(`/seminars/${s.id}`, { method: 'DELETE' }); navigate('/seminars') }}>{t('labs.remove')}</Button>
        )}
      </Group>
      {s.abstract_html ? (
        <Paper withBorder p="lg"><Text size="xs" tt="uppercase" fw={600} c="dimmed" mb="xs">{t('seminars.abstract')}</Text><Markdown html={s.abstract_html} /></Paper>
      ) : null}
      <Paper withBorder p="lg">
        <Group justify="space-between" mb="xs">
          <Text size="xs" tt="uppercase" fw={600} c="dimmed">{t('seminars.files')}</Text>
          {s.can_edit && <Button size="compact-sm" variant="subtle" leftSection={<IconUpload size={14} />} onClick={() => input.current?.click()}>{t('seminars.upload')}</Button>}
        </Group>
        {s.files.length === 0 && <Text size="sm" c="dimmed">{t('seminars.noFiles')}</Text>}
        <Stack gap={4}>
          {s.files.map((f) => (
            <Group key={f.id} gap="xs">
              <IconFileTypePdf size={16} />
              <Anchor href={`/api/seminars/files/${f.id}`} target="_blank" size="sm">{f.filename}</Anchor>
              <Text size="xs" c="dimmed">{t(`seminars.fileKinds.${f.kind}`)} · {fmtSize(f.size)}</Text>
            </Group>
          ))}
        </Stack>
        <input ref={input} type="file" hidden accept=".pdf,.pptx,.odp,.key,image/*" onChange={async (e) => {
          const f = e.currentTarget.files?.[0]
          if (!f) return
          const form = new FormData()
          form.append('file', f)
          set(await api<Seminar>(`/seminars/${s.id}/files?kind=${/\.pdf$/i.test(f.name) || /\.(pptx|odp|key)$/i.test(f.name) ? 'slides' : 'other'}`, { body: form }))
          e.currentTarget.value = ''
        }} />
      </Paper>
      <SeminarForm opened={editOpen} existing={s} onClose={() => setEditOpen(false)} />
    </Stack>
  )
}

// ================================================================ schedule / edit

function SeminarForm({ opened, existing, onClose }: { opened: boolean; existing?: Seminar; onClose: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const labs = useLabs()
  const mine = (labs.data ?? []).filter((l) => l.my_role)
  const users = useQuery({ queryKey: ['users'], queryFn: () => api<{ id: number; username: string; full_name: string }[]>('/users') })
  const blank = { lab_id: null as number | null, kind: 'seminar' as Kind, title: '', speaker_id: null as number | null, speaker_name: '', speaker_affiliation: '', start: null as string | null, minutes: 60, location: '', online_url: '', abstract: '', open: false }
  const [v, setV] = useState(blank)
  const [guest, setGuest] = useState(false)
  useEffect(() => {
    if (!opened) return
    if (existing) {
      setV({ ...blank, ...existing, speaker_id: existing.speaker?.id ?? null, start: dayjs(existing.start).format('YYYY-MM-DD HH:mm:ss'), minutes: dayjs(existing.end).diff(existing.start, 'minute') })
      setGuest(!existing.speaker)
    } else {
      setV({ ...blank, lab_id: mine[0]?.id ?? null })
      setGuest(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened])
  const set = (k: keyof typeof blank, x: unknown) => setV((o) => ({ ...o, [k]: x }))
  const save = async () => {
    const start = dayjs(v.start)
    const body = {
      lab_id: v.lab_id, kind: v.kind, title: v.title, location: v.location, online_url: v.online_url.trim(), abstract: v.abstract, open: v.open,
      speaker_id: guest ? null : v.speaker_id, speaker_name: guest ? v.speaker_name : '', speaker_affiliation: guest ? v.speaker_affiliation : '',
      start: start.toISOString(), end: start.add(v.minutes, 'minute').toISOString(),
    }
    try {
      const out = existing ? await api<Seminar>(`/seminars/${existing.id}`, { method: 'PUT', json: body }) : await api<Seminar>('/seminars', { json: body })
      qc.invalidateQueries({ queryKey: ['seminars'] })
      qc.setQueryData(['seminar', out.id], out)
      notifications.show({ color: 'green', message: existing ? t('common.saved') : t('seminars.scheduled') })
      onClose()
      if (!existing) navigate(`/seminars/${out.id}`)
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  return (
    <Modal opened={opened} onClose={onClose} title={existing ? t('common.edit') : t('seminars.new')} size="lg">
      <Stack>
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <Select label={t('equipment.lab')} data={mine.map((l) => ({ value: String(l.id), label: `${l.code} · ${l.name}` }))} value={v.lab_id ? String(v.lab_id) : null} onChange={(x) => set('lab_id', Number(x))} disabled={!!existing} allowDeselect={false} />
          <Select label={t('seminars.kind')} data={KINDS.map((k) => ({ value: k, label: t(`seminars.kinds.${k}`) }))} value={v.kind} onChange={(x) => setV((o) => ({ ...o, kind: x as Kind, open: x === 'colloquium' || x === 'defense' ? true : o.open }))} allowDeselect={false} />
        </SimpleGrid>
        <TextInput label={t('seminars.titleLabel')} required value={v.title} onChange={(e) => set('title', e.currentTarget.value)} data-autofocus />
        <div>
          <Group justify="space-between" mb={4}>
            <Text size="sm" fw={500}>{t('seminars.speaker')}</Text>
            <SegmentedControl size="xs" value={guest ? 'guest' : 'member'} onChange={(x) => setGuest(x === 'guest')} data={[{ value: 'member', label: t('seminars.fromHere') }, { value: 'guest', label: t('seminars.guest') }]} />
          </Group>
          {guest ? (
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <TextInput placeholder={t('seminars.guestName')} value={v.speaker_name} onChange={(e) => set('speaker_name', e.currentTarget.value)} />
              <TextInput placeholder={t('seminars.affiliation')} value={v.speaker_affiliation} onChange={(e) => set('speaker_affiliation', e.currentTarget.value)} />
            </SimpleGrid>
          ) : (
            <Select searchable placeholder={t('seminars.pickSpeaker')} data={(users.data ?? []).map((u) => ({ value: String(u.id), label: u.full_name || u.username }))} value={v.speaker_id ? String(v.speaker_id) : null} onChange={(x) => set('speaker_id', x ? Number(x) : null)} />
          )}
        </div>
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <DateTimePicker label={t('seminars.when')} required value={v.start} onChange={(x) => set('start', x)} valueFormat="DD/MM/YYYY HH:mm" minDate={existing ? undefined : new Date()} />
          <Select label={t('seminars.duration')} data={[30, 45, 60, 90, 120, 180, 240].map((m) => ({ value: String(m), label: m < 60 ? `${m} min` : `${m / 60} h` }))} value={String(v.minutes)} onChange={(x) => set('minutes', Number(x))} allowDeselect={false} />
          <TextInput label={t('seminars.location')} placeholder="Sala 210, Auditório do IF" value={v.location} onChange={(e) => set('location', e.currentTarget.value)} leftSection={<IconMapPin size={14} />} />
          <TextInput label={t('seminars.onlineLink')} placeholder="https://meet.google.com/…" value={v.online_url} onChange={(e) => set('online_url', e.currentTarget.value)} leftSection={<IconVideo size={14} />} />
        </SimpleGrid>
        <Textarea label={t('seminars.abstract')} description={t('seminars.abstractHelp')} autosize minRows={4} maxRows={14} value={v.abstract} onChange={(e) => set('abstract', e.currentTarget.value)} />
        <Switch label={t('seminars.openLabel')} description={t('seminars.openHelp')} checked={v.open} onChange={(e) => set('open', e.currentTarget.checked)} />
        <Button onClick={save} leftSection={<IconPresentation size={16} />} disabled={!v.title || !v.start || !v.lab_id || (guest ? !v.speaker_name : !v.speaker_id)}>
          {existing ? t('common.save') : t('seminars.schedule')}
        </Button>
      </Stack>
    </Modal>
  )
}
