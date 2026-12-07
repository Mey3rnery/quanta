import { Alert, Button, Group, Modal, Select, Stack, Text, Textarea } from '@mantine/core'
import { DateTimePicker } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { IconAlertTriangle, IconCheck } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useDebouncedValue } from '@mantine/hooks'
import dayjs, { type Dayjs } from 'dayjs'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Booking, type RemoteBooking } from '../api'
import { useProjects } from '../pages/notebook/EntryList'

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

  useEffect(() => {
    if (!opened) return
    const s = initialStart ?? dayjs().add(1, 'hour').startOf('hour')
    const len = Math.min(equipment.max_booking_hours ?? 2, 2)
    setStart(s.format(FMT))
    setEnd(s.add(len * 60, 'minute').format(FMT))
    setPurpose('')
    setProjectId(null)
    setError(null)
  }, [opened, initialStart, equipment.max_booking_hours])

  const remote = peerId !== undefined
  const needsApproval =
    remote ||
    (!equipment.can_manage &&
      (equipment.approval_policy === 'technician' || (equipment.requires_training && !equipment.i_am_trained)))

  const submit = async () => {
    if (!start || !end) return
    setSaving(true)
    setError(null)
    try {
      const body = {
        equipment_id: equipment.id,
        // the picker gives local wall-clock time; send an absolute instant
        start: dayjs(start).toISOString(),
        end: dayjs(end).toISOString(),
        purpose,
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
    } finally {
      setSaving(false)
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
        {error && <Alert color="red">{error}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button onClick={submit} loading={saving} disabled={duration <= 0}>
            {t('equipment.book')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}
