import { Alert, Button, Checkbox, Group, Modal, Select, Stack, Text, Textarea } from '@mantine/core'
import { DateInput, DateTimePicker } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { IconAlertTriangle, IconCheck } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useDebouncedValue } from '@mantine/hooks'
import dayjs, { type Dayjs } from 'dayjs'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Booking, type RemoteBooking } from '../api'
import { useProjects } from '../pages/notebook/EntryList'

type Every = 'day' | 'weekday' | 'week' | 'fortnight'
interface SeriesAnswer { created: number; taken: string[]; free: number; status: Booking['status'] | null }

const FMT = 'YYYY-MM-DD HH:mm:ss'

/** What the modal needs to know; works for local and partner equipment. */
export interface Bookable {
  id: number
  name: string
  max_booking_hours: number | null
  requires_training: boolean
  approval_policy?: 'none' | 'technician'
  i_am_trained?: boolean
  can_manage?: boolean
  status?: string
}

export default function BookingModal({
  equipment,
  opened,
  onClose,
  initialStart,
  peerId,
}: {
  equipment: Bookable
  opened: boolean
  onClose: () => void
  initialStart?: Dayjs | null
  /** set when booking equipment on a partner server */
  peerId?: number
}) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const projects = useProjects()
  const [start, setStart] = useState<string | null>(null)
  const [end, setEnd] = useState<string | null>(null)
  const [purpose, setPurpose] = useState('')
  const [projectId, setProjectId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [taken, setTaken] = useState(false)
  const [repeat, setRepeat] = useState(false), [every, setEvery] = useState<Every>('week'), [until, setUntil] = useState<string | null>(null)
  const [clash, setClash] = useState<SeriesAnswer | null>(null)

  useEffect(() => {
    if (!opened) return
    const s = initialStart ?? dayjs().add(1, 'hour').startOf('hour')
    const len = Math.min(equipment.max_booking_hours ?? 2, 2)
    setStart(s.format(FMT))
    setEnd(s.add(len * 60, 'minute').format(FMT))
    setPurpose('')
    setProjectId(null)
    setError(null)
    setRepeat(false)
    setUntil(s.add(4, 'week').format('YYYY-MM-DD'))
  }, [opened, initialStart, equipment.max_booking_hours])

  const remote = peerId !== undefined
  const needsApproval =
    remote ||
    (!equipment.can_manage &&
      (equipment.approval_policy === 'technician' || (equipment.requires_training && !equipment.i_am_trained)))

  // what was said about the old time doesn't count for the new one
  useEffect(() => {
    setTaken(false)
    setClash(null)
    setError(null)
  }, [start, end, repeat, every, until, opened])

  const submit = async (skip = false) => {
    if (!start || !end) return
    setSaving(true)
    setError(null)
    setTaken(false)
    try {
      const body = {
        equipment_id: equipment.id,
        // the picker gives local wall-clock time; send an absolute instant
        start: dayjs(start).toISOString(),
        end: dayjs(end).toISOString(),
        purpose,
      }
      if (repeat && !remote) {
        const r = await api<SeriesAnswer>('/bookings/series', { json: { ...body, project_id: projectId ? Number(projectId) : null, every, until: dayjs(until).endOf('day').toISOString(), skip_taken: skip } })
        if (!r.created) {
          setClash(r)
          return
        }
        qc.invalidateQueries({ queryKey: ['bookings'] })
        notifications.show({ color: r.status === 'approved' ? 'green' : 'yellow', icon: <IconCheck size={16} />, message: t(r.status === 'approved' ? 'bookings.seriesCreated' : 'bookings.seriesPending', { count: r.created }) })
        onClose()
        return
      }
      const b = remote
        ? await api<RemoteBooking>(`/peers/${peerId}/bookings`, { json: body })
        : await api<Booking>('/bookings', { json: { ...body, project_id: projectId ? Number(projectId) : null } })
      qc.invalidateQueries({ queryKey: ['bookings'] })
      qc.invalidateQueries({ queryKey: ['remote-bookings'] })
      qc.invalidateQueries({ queryKey: ['peer-busy'] })
      notifications.show({
        color: b.status === 'approved' ? 'green' : 'yellow',
        icon: <IconCheck size={16} />,
        message: b.status === 'approved' ? t('bookings.created') : t('bookings.createdPending'),
      })
      onClose()
    } catch (e) {
      setError((e as Error).message)
      setTaken(!remote && !repeat && (e as { status?: number }).status === 409 && (equipment.status ?? 'available') === 'available')
    } finally {
      setSaving(false)
    }
  }

  const wait = async () => {
    try {
      await api('/booking-waits', { json: { equipment_id: equipment.id, start: dayjs(start).toISOString(), end: dayjs(end).toISOString() } })
      qc.invalidateQueries({ queryKey: ['booking-waits'] })
      notifications.show({ color: 'green', message: t('bookings.waiting') })
      onClose()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const duration = start && end ? dayjs(end).diff(dayjs(start), 'minute') / 60 : 0
  // my own commitments (from connected calendars) at that time
  const [debounced] = useDebouncedValue([start, end].join('|'), 300)
  const busy = useQuery({
    queryKey: ['busy', debounced],
    queryFn: () => api<{ title: string; start: string; end: string }[]>(`/calsync/busy?start=${encodeURIComponent(dayjs(start).toISOString())}&end=${encodeURIComponent(dayjs(end).toISOString())}`),
    enabled: opened && !!start && !!end && duration > 0,
  })

  return (
    <Modal opened={opened} onClose={onClose} title={`${t('equipment.book')}: ${equipment.name}`} size="lg">
      <Stack>
        {needsApproval && (
          <Alert color="yellow" variant="light" icon={<IconAlertTriangle size={16} />}>
            {remote
              ? t('partners.requestHelp')
              : equipment.requires_training && !equipment.i_am_trained
                ? t('equipment.youNeedTraining')
                : t('equipment.policyHelp.technician')}
          </Alert>
        )}
        <Group grow align="flex-start">
          <DateTimePicker label={t('bookings.start')} value={start} onChange={setStart} valueFormat="DD/MM/YYYY HH:mm" minDate={dayjs().format('YYYY-MM-DD')} />
          <DateTimePicker label={t('bookings.end')} value={end} onChange={setEnd} valueFormat="DD/MM/YYYY HH:mm" minDate={start ? dayjs(start).format('YYYY-MM-DD') : undefined} />
        </Group>
        <Text size="sm" c={duration > 0 ? 'dimmed' : 'red'}>
          {t('bookings.duration')}: {duration > 0 ? `${+duration.toFixed(2)} h` : '—'}
          {equipment.max_booking_hours ? ` · ${t('equipment.maxHours')}: ${equipment.max_booking_hours}` : ''}
        </Text>
        {!remote && (
          <Stack gap="xs">
            <Checkbox label={t('bookings.repeat')} checked={repeat} onChange={(e) => setRepeat(e.currentTarget.checked)} />
            {repeat && (
              <Group grow align="flex-start">
                <Select label={t('bookings.every')} allowDeselect={false} value={every} onChange={(v) => setEvery(v as Every)}
                  data={(['day', 'weekday', 'week', 'fortnight'] as const).map((v) => ({ value: v, label: t(`bookings.everys.${v}`) }))} />
                <DateInput label={t('bookings.until')} value={until} onChange={setUntil} valueFormat="DD/MM/YYYY" minDate={start ? dayjs(start).format('YYYY-MM-DD') : undefined} />
              </Group>
            )}
          </Stack>
        )}
        {busy.data && busy.data.length > 0 && (
          <Alert color="orange" variant="light" icon={<IconAlertTriangle size={16} />} title={t('agenda.conflict')}>
            {busy.data.map((b) => (
              <Text key={b.title + b.start} size="sm">
                {b.title} · {dayjs(b.start).format('HH:mm')}–{dayjs(b.end).format('HH:mm')}
              </Text>
            ))}
          </Alert>
        )}
        <Textarea label={t('bookings.purpose')} placeholder={t('bookings.purposePlaceholder')} value={purpose} onChange={(e) => setPurpose(e.currentTarget.value)} autosize minRows={2} />
        {!remote && (
        <Select
          label={t('bookings.project')}
          data={(projects.data ?? []).map((p) => ({ value: String(p.id), label: p.name }))}
          value={projectId}
          onChange={setProjectId}
          clearable
          searchable
        />
        )}
        {error && (
          <Alert color="red">
            {error}
            {taken && (
              <Group mt="xs" gap="sm">
                <Button size="xs" variant="light" onClick={wait}>{t('bookings.wait')}</Button>
                <Text size="xs" c="dimmed">{t('bookings.waitHelp')}</Text>
              </Group>
            )}
          </Alert>
        )}
        {clash && (
          <Alert color="orange" title={t('bookings.someTaken')} icon={<IconAlertTriangle size={16} />}>
            <Text size="sm">{clash.taken.slice(0, 12).map((s) => dayjs(s).format('DD/MM HH:mm')).join(', ')}{clash.taken.length > 12 && '…'}</Text>
            <Button mt="xs" size="xs" variant="light" loading={saving} onClick={() => submit(true)}>{t('bookings.bookFree', { count: clash.free })}</Button>
          </Alert>
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button onClick={() => submit()} loading={saving} disabled={duration <= 0 || (repeat && !until) || !!clash}>
            {t('equipment.book')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}
