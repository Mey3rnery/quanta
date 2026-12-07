import {
  ActionIcon,
  Anchor,
  Badge,
  Button,
  Checkbox,
  CloseButton,
  Group,
  Menu,
  Modal,
  Paper,
  Progress,
  SegmentedControl,
  Slider,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
  Tooltip,
  UnstyledButton,
} from '@mantine/core'
import { DateTimePicker } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import {
  IconBrandGoogle,
  IconBrandWindows,
  IconCalendarPlus,
  IconChartBar,
  IconCheck,
  IconFileDownload,
  IconLink,
  IconLock,
  IconMapPin,
  IconMicrophone,
  IconPlayerPause,
  IconPlayerPlay,
  IconPlayerStop,
  IconPlus,
  IconSend,
  IconTrash,
} from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type ChatMessage } from '../../api'
import { useAuth } from '../../auth'

export interface PollView {
  question: string
  options: { id: number; text: string; votes: number; voters: string[] }[]
  multiple: boolean
  anonymous: boolean
  closes_at: string | null
  closed: boolean
  total_voters: number
  my_votes: number[]
}

export interface EventView {
  title: string
  start: string
  end: string
  location: string
  description: string
  url: string
  rsvp: { yes: string[]; maybe: string[]; no: string[] }
  my_rsvp: 'yes' | 'maybe' | 'no' | null
  links: { google: string; outlook: string; map: string }
}

const fmtClock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

function useReplace(m: ChatMessage) {
  const qc = useQueryClient()
  return (out: ChatMessage) => qc.setQueryData<ChatMessage[]>(['chat-messages', m.conversation_id], (old) => old?.map((x) => (x.id === out.id ? out : x)))
}

// ================================================================ voice

export function VoicePlayer({ src, duration }: { src: string; duration: number }) {
  const audio = useRef<HTMLAudioElement>(null)
  const [playing, setPlaying] = useState(false)
  const [pos, setPos] = useState(0)
  const [total, setTotal] = useState(duration)
  return (
    <Paper withBorder radius="xl" px="sm" py={6} mt={4} maw={340}>
      <Group gap="sm" wrap="nowrap">
        <ActionIcon radius="xl" size="lg" onClick={() => (playing ? audio.current?.pause() : audio.current?.play())} aria-label={playing ? 'pause' : 'play'}>
          {playing ? <IconPlayerPause size={18} /> : <IconPlayerPlay size={18} />}
        </ActionIcon>
        <Slider
          style={{ flex: 1 }}
          size="sm"
          min={0}
          max={total || 1}
          step={0.1}
          value={pos}
          label={null}
          onChange={(v) => {
            if (audio.current) audio.current.currentTime = v
            setPos(v)
          }}
        />
        <Text size="xs" c="dimmed" ff="monospace" ta="right" style={{ whiteSpace: 'nowrap', flexShrink: 0 }}>
          {fmtClock(pos)} / {fmtClock(total)}
        </Text>
      </Group>
      <audio
        ref={audio}
        src={src}
        preload="metadata"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => {
          setPlaying(false)
          setPos(0)
        }}
        onTimeUpdate={(e) => setPos(e.currentTarget.currentTime)}
        onLoadedMetadata={(e) => Number.isFinite(e.currentTarget.duration) && setTotal(e.currentTarget.duration)}
      />
    </Paper>
  )
}

/** Mic button → records with MediaRecorder → onSend(blob, seconds). */
export function VoiceRecorder({
  onSend,
  disabled,
  onRecordingChange,
}: {
  onSend: (blob: Blob, seconds: number) => Promise<void>
  disabled?: boolean
  onRecordingChange?: (on: boolean) => void
}) {
  const { t } = useTranslation()
  const [rec, setRec] = useState<MediaRecorder | null>(null)
  const [elapsed, setElapsed] = useState(0)
  const chunks = useRef<Blob[]>([])
  const started = useRef(0)
  const discard = useRef(false)

  useEffect(() => onRecordingChange?.(rec !== null), [rec, onRecordingChange])
  useEffect(() => {
    if (!rec) return
    const id = setInterval(() => {
      const s = (Date.now() - started.current) / 1000
      setElapsed(s)
      if (s >= 600) rec.stop() // 10 min cap
    }, 200)
    return () => clearInterval(id)
  }, [rec])

  const start = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const type = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4'].find((m) => MediaRecorder.isTypeSupported(m))
      const r = new MediaRecorder(stream, type ? { mimeType: type } : undefined)
      chunks.current = []
      discard.current = false
      r.ondataavailable = (e) => e.data.size && chunks.current.push(e.data)
      r.onstop = async () => {
        stream.getTracks().forEach((tr) => tr.stop())
        const seconds = (Date.now() - started.current) / 1000
        setRec(null)
        setElapsed(0)
        if (!discard.current && seconds >= 0.5) await onSend(new Blob(chunks.current, { type: r.mimeType }), seconds)
      }
      started.current = Date.now()
      r.start(250)
      setRec(r)
    } catch {
      notifications.show({ color: 'red', message: t('chat.micDenied') })
    }
  }

  if (!rec)
    return (
      <Tooltip label={t('chat.record')}>
        <ActionIcon variant="subtle" color="gray" size="lg" onClick={start} disabled={disabled} aria-label={t('chat.record')}>
          <IconMicrophone size={20} />
        </ActionIcon>
      </Tooltip>
    )
  return (
    <Group gap="xs" wrap="nowrap" style={{ flex: 1 }}>
      <Tooltip label={t('chat.cancelRecording')}>
        <ActionIcon color="gray" variant="subtle" size="lg" onClick={() => { discard.current = true; rec.stop() }} aria-label={t('chat.cancelRecording')}>
          <IconTrash size={18} />
        </ActionIcon>
      </Tooltip>
      <span className="rec-dot" />
      <Text size="sm" ff="monospace">
        {fmtClock(elapsed)}
      </Text>
      <Text size="sm" c="dimmed" style={{ flex: 1 }}>
        {t('chat.recording')}
      </Text>
      <Tooltip label={t('chat.sendVoice')}>
        <ActionIcon size="lg" color="red" onClick={() => rec.stop()} aria-label={t('chat.sendVoice')}>
          <IconPlayerStop size={18} />
        </ActionIcon>
      </Tooltip>
    </Group>
  )
}

// ================================================================ poll

export function PollCard({ m }: { m: ChatMessage & { poll?: PollView } }) {
  const { t } = useTranslation()
  const { user } = useAuth()
  const replace = useReplace(m)
  const p = m.poll!
  const [busy, setBusy] = useState(false)
  const voted = p.my_votes.length > 0
  const showResults = voted || p.closed
  const max = Math.max(1, ...p.options.map((o) => o.votes))

  const vote = async (ids: number[]) => {
    setBusy(true)
    try {
      replace(await api<ChatMessage>(`/chat/messages/${m.id}/vote`, { json: { option_ids: ids } }))
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }
  const toggle = (id: number) => {
    if (p.closed || busy) return
    if (!p.multiple) return vote(p.my_votes.includes(id) ? [] : [id])
    vote(p.my_votes.includes(id) ? p.my_votes.filter((x) => x !== id) : [...p.my_votes, id])
  }

  return (
    <Paper withBorder radius="md" p="sm" mt={4} maw={520}>
      <Group justify="space-between" align="flex-start" wrap="nowrap" mb={6}>
        <Group gap={6} wrap="nowrap">
          <IconChartBar size={18} style={{ flexShrink: 0 }} />
          <Text fw={600}>{p.question}</Text>
        </Group>
        <Group gap={4} wrap="nowrap">
          {p.anonymous && <Badge size="xs" variant="light" leftSection={<IconLock size={10} />}>{t('chat.anonymousTag')}</Badge>}
          {p.multiple && <Badge size="xs" variant="light" color="grape">{t('chat.multipleTag')}</Badge>}
        </Group>
      </Group>
      <Stack gap={6}>
        {p.options.map((o) => {
          const mine = p.my_votes.includes(o.id)
          const pct = p.total_voters ? Math.round((100 * o.votes) / p.total_voters) : 0
          const row = (
            <UnstyledButton key={o.id} onClick={() => toggle(o.id)} disabled={p.closed} className="poll-option" data-mine={mine || undefined}>
              <Group justify="space-between" wrap="nowrap" gap="xs">
                <Group gap={8} wrap="nowrap">
                  <Checkbox checked={mine} readOnly radius={p.multiple ? 'sm' : 'xl'} size="xs" tabIndex={-1} disabled={p.closed} />
                  <Text size="sm">{o.text}</Text>
                </Group>
                {showResults && (
                  <Text size="xs" c="dimmed" style={{ flexShrink: 0 }}>
                    {o.votes} · {pct}%
                  </Text>
                )}
              </Group>
              {showResults && <Progress value={(100 * o.votes) / max} size={4} mt={4} color={mine ? 'indigo' : 'gray'} />}
            </UnstyledButton>
          )
          return !p.anonymous && o.voters.length ? (
            <Tooltip key={o.id} label={o.voters.join(', ')} multiline maw={260} withArrow position="right">
              {row}
            </Tooltip>
          ) : (
            row
          )
        })}
      </Stack>
      <Group justify="space-between" mt={8}>
        <Text size="xs" c="dimmed">
          {t('chat.voters', { count: p.total_voters })}
          {p.closed ? ` · ${t('chat.pollClosed')}` : p.closes_at ? ` · ${t('chat.closesAt', { date: dayjs(p.closes_at).format('DD/MM HH:mm') })}` : ''}
        </Text>
        {!p.closed && m.author?.id === user.id && (
          <Button size="compact-xs" variant="subtle" color="gray" onClick={async () => replace(await api<ChatMessage>(`/chat/messages/${m.id}/close`, { method: 'POST' }))}>
            {t('chat.closePoll')}
          </Button>
        )}
      </Group>
    </Paper>
  )
}

export function PollModal({ opened, onClose, onSend, busy }: { opened: boolean; onClose: () => void; onSend: (meta: object) => void; busy: boolean }) {
  const { t } = useTranslation()
  const [question, setQuestion] = useState('')
  const [options, setOptions] = useState(['', ''])
  const [multiple, setMultiple] = useState(false)
  const [anonymous, setAnonymous] = useState(false)
  const [deadline, setDeadline] = useState<string | null>(null)
  useEffect(() => {
    if (opened) {
      setQuestion('')
      setOptions(['', ''])
      setMultiple(false)
      setAnonymous(false)
      setDeadline(null)
    }
  }, [opened])
  const filled = options.filter((o) => o.trim())
  return (
    <Modal opened={opened} onClose={onClose} title={t('chat.pollTitle')}>
      <Stack>
        <TextInput label={t('chat.question')} placeholder={t('chat.questionPlaceholder')} value={question} onChange={(e) => setQuestion(e.currentTarget.value)} data-autofocus />
        <Stack gap={6}>
          <Text size="sm" fw={500}>
            {t('chat.options')}
          </Text>
          {options.map((o, i) => (
            <TextInput
              key={i}
              placeholder={t('chat.option', { n: i + 1 })}
              value={o}
              onChange={(e) => setOptions(options.map((x, j) => (j === i ? e.currentTarget.value : x)))}
              rightSection={options.length > 2 ? <CloseButton size="sm" onClick={() => setOptions(options.filter((_, j) => j !== i))} /> : null}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && i === options.length - 1 && options.length < 20) setOptions([...options, ''])
              }}
            />
          ))}
          {options.length < 20 && (
            <Button size="xs" variant="subtle" leftSection={<IconPlus size={14} />} onClick={() => setOptions([...options, ''])} w="fit-content">
              {t('chat.addOption')}
            </Button>
          )}
        </Stack>
        <Switch label={t('chat.multiple')} checked={multiple} onChange={(e) => setMultiple(e.currentTarget.checked)} />
        <Switch label={t('chat.anonymous')} checked={anonymous} onChange={(e) => setAnonymous(e.currentTarget.checked)} />
        <DateTimePicker label={t('chat.deadline')} value={deadline} onChange={setDeadline} clearable minDate={dayjs().format('YYYY-MM-DD')} valueFormat="DD/MM/YYYY HH:mm" />
        <Button
          leftSection={<IconSend size={16} />}
          loading={busy}
          disabled={!question.trim() || filled.length < 2}
          onClick={() => onSend({ question, options: filled, multiple, anonymous, closes_at: deadline ? dayjs(deadline).toISOString() : null })}
        >
          {t('chat.send')}
        </Button>
      </Stack>
    </Modal>
  )
}

// ================================================================ event

export function EventCard({ m }: { m: ChatMessage & { event?: EventView } }) {
  const { t } = useTranslation()
  const replace = useReplace(m)
  const e = m.event!
  const s = dayjs(e.start)
  const en = dayjs(e.end)
  const past = en.isBefore(dayjs())
  const answer = async (status: string) => {
    replace(await api<ChatMessage>(`/chat/messages/${m.id}/rsvp`, { json: { status: status === e.my_rsvp ? null : status } }))
  }
  const names = (list: string[]) => (list.length ? list.join(', ') : t('chat.nobody'))

  return (
    <Paper withBorder radius="md" p="sm" mt={4} maw={560} opacity={past ? 0.75 : 1}>
      <Group align="flex-start" wrap="nowrap" gap="md">
        <div className="event-date">
          <div className="month">{s.format('MMM')}</div>
          <div className="day">{s.format('DD')}</div>
          <div className="dow">{s.format('ddd')}</div>
        </div>
        <Stack gap={4} style={{ flex: 1, minWidth: 0 }}>
          <Text fw={700}>{e.title}</Text>
          <Text size="sm">
            {s.format('dddd, DD/MM/YYYY · HH:mm')} – {en.isSame(s, 'day') ? en.format('HH:mm') : en.format('DD/MM HH:mm')}
          </Text>
          {e.location && (
            <Group gap={4} wrap="nowrap">
              <IconMapPin size={14} style={{ flexShrink: 0 }} />
              <Anchor href={e.links.map} target="_blank" rel="noopener" size="sm">
                {e.location}
              </Anchor>
            </Group>
          )}
          {e.url && (
            <Group gap={4} wrap="nowrap">
              <IconLink size={14} style={{ flexShrink: 0 }} />
              <Anchor href={e.url} target="_blank" rel="noopener noreferrer" size="sm" truncate>
                {e.url}
              </Anchor>
            </Group>
          )}
          {e.description && (
            <Text size="sm" c="dimmed" style={{ whiteSpace: 'pre-wrap' }}>
              {e.description}
            </Text>
          )}
          <Group justify="space-between" mt={6} gap="xs">
            <SegmentedControl
              size="xs"
              value={e.my_rsvp ?? ''}
              onChange={answer}
              data={[
                { value: 'yes', label: `✓ ${t('chat.going')} (${e.rsvp.yes.length})` },
                { value: 'maybe', label: `? ${t('chat.maybe')} (${e.rsvp.maybe.length})` },
                { value: 'no', label: `✗ ${t('chat.notGoing')} (${e.rsvp.no.length})` },
              ]}
            />
            <Menu position="bottom-end" withinPortal>
              <Menu.Target>
                <Button size="xs" variant="light" leftSection={<IconCalendarPlus size={14} />}>
                  {t('chat.addToCalendar')}
                </Button>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Item component="a" href={e.links.google} target="_blank" rel="noopener" leftSection={<IconBrandGoogle size={14} />}>
                  {t('chat.googleCalendar')}
                </Menu.Item>
                <Menu.Item component="a" href={e.links.outlook} target="_blank" rel="noopener" leftSection={<IconBrandWindows size={14} />}>
                  {t('chat.outlook')}
                </Menu.Item>
                <Menu.Item component="a" href={`/api/chat/messages/${m.id}/event.ics`} leftSection={<IconFileDownload size={14} />}>
                  {t('chat.icsFile')}
                </Menu.Item>
                <Menu.Divider />
                <Menu.Label>
                  <IconCheck size={10} /> {t('chat.inYourCalendar')}
                </Menu.Label>
              </Menu.Dropdown>
            </Menu>
          </Group>
          <Text size="xs" c="dimmed">
            {t('chat.going')}: {names(e.rsvp.yes)}
            {e.rsvp.maybe.length > 0 && ` · ${t('chat.maybe')}: ${names(e.rsvp.maybe)}`}
          </Text>
        </Stack>
      </Group>
    </Paper>
  )
}

export function EventModal({ opened, onClose, onSend, busy }: { opened: boolean; onClose: () => void; onSend: (meta: object) => void; busy: boolean }) {
  const { t } = useTranslation()
  const FMT = 'YYYY-MM-DD HH:mm:ss'
  const [title, setTitle] = useState('')
  const [start, setStart] = useState<string | null>(null)
  const [end, setEnd] = useState<string | null>(null)
  const [location, setLocation] = useState('')
  const [url, setUrl] = useState('')
  const [description, setDescription] = useState('')
  useEffect(() => {
    if (opened) {
      const s = dayjs().add(1, 'day').hour(10).minute(0).second(0)
      setTitle('')
      setStart(s.format(FMT))
      setEnd(s.add(1, 'hour').format(FMT))
      setLocation('')
      setUrl('')
      setDescription('')
    }
  }, [opened])
  const invalid = !title.trim() || !start || (end !== null && dayjs(end).isBefore(dayjs(start))) || (url !== '' && !/^https?:\/\//.test(url))
  return (
    <Modal opened={opened} onClose={onClose} title={t('chat.eventTitle')} size="lg">
      <Stack>
        <TextInput label={t('chat.eventName')} placeholder={t('chat.eventNamePlaceholder')} value={title} onChange={(e) => setTitle(e.currentTarget.value)} data-autofocus />
        <Group grow>
          <DateTimePicker
            label={t('chat.eventStart')}
            value={start}
            onChange={(v) => {
              // keep the duration when moving the start
              if (v && start && end) setEnd(dayjs(v).add(dayjs(end).diff(dayjs(start)), 'ms').format(FMT))
              setStart(v)
            }}
            valueFormat="DD/MM/YYYY HH:mm"
          />
          <DateTimePicker label={t('chat.eventEnd')} value={end} onChange={setEnd} valueFormat="DD/MM/YYYY HH:mm" clearable />
        </Group>
        <TextInput label={t('chat.location')} placeholder={t('chat.locationPlaceholder')} leftSection={<IconMapPin size={16} />} value={location} onChange={(e) => setLocation(e.currentTarget.value)} />
        <TextInput label={t('chat.link')} placeholder="https://meet.google.com/…" leftSection={<IconLink size={16} />} value={url} onChange={(e) => setUrl(e.currentTarget.value.trim())} error={url && !/^https?:\/\//.test(url) ? 'https://…' : undefined} />
        <Textarea label={t('chat.description')} autosize minRows={2} value={description} onChange={(e) => setDescription(e.currentTarget.value)} />
        <Button
          leftSection={<IconSend size={16} />}
          loading={busy}
          disabled={invalid}
          onClick={() =>
            onSend({ title, start: dayjs(start).toISOString(), end: end ? dayjs(end).toISOString() : null, location, url, description })
          }
        >
          {t('chat.send')}
        </Button>
      </Stack>
    </Modal>
  )
}
