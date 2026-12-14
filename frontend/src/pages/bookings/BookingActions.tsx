import { Button, Checkbox, Group, Modal, Stack, Textarea } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconCheck, IconPlayerPlay, IconPlayerStop, IconX } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Booking } from '../../api'

type Action = 'approve' | 'reject' | 'cancel' | 'checkin' | 'checkout'

/** Buttons for whatever the current user may do with a booking. */
export default function BookingActions({ booking, size = 'xs' }: { booking: Booking; size?: 'xs' | 'sm' }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [asking, setAsking] = useState<Action | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState<Action | null>(null)
  const [series, setSeries] = useState(true)
  const left = booking.series_left ?? 0

  const run = async (action: Action, withNote = false) => {
    setBusy(action)
    try {
      await api(`/bookings/${booking.id}/${action}`, withNote ? { json: { note, series: left > 0 && series } } : { method: 'POST' })
      qc.invalidateQueries({ queryKey: ['bookings'] })
      qc.invalidateQueries({ queryKey: ['booking', booking.id] })
      qc.invalidateQueries({ queryKey: ['bookings-summary'] })
      qc.invalidateQueries({ queryKey: ['usage', booking.equipment_id] })
      qc.invalidateQueries({ queryKey: ['equipment', booking.equipment_id] })
      setAsking(null)
      setNote('')
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    } finally {
      setBusy(null)
    }
  }

  const now = dayjs()
  const checkinOpen = now.isAfter(dayjs(booking.start).subtract(30, 'minute')) && now.isBefore(dayjs(booking.end))

  const all = left > 0 && <Checkbox size={size} checked={series} onChange={(e) => setSeries(e.currentTarget.checked)} label={t('bookings.wholeSeries', { count: left })} />

  return (
    <>
      {booking.can_decide && all && <div style={{ marginBottom: 8 }}>{all}</div>}
      <Group gap="xs">
        {booking.can_decide && (
          <>
            <Button size={size} color="green" leftSection={<IconCheck size={14} />} loading={busy === 'approve'} onClick={() => run('approve', true)}>
              {t('bookings.approve')}
            </Button>
            <Button size={size} color="red" variant="light" leftSection={<IconX size={14} />} onClick={() => setAsking('reject')}>
              {t('bookings.reject')}
            </Button>
          </>
        )}
        {booking.can_check && !booking.checkin_at && checkinOpen && (
          <Button size={size} leftSection={<IconPlayerPlay size={14} />} loading={busy === 'checkin'} onClick={() => run('checkin')}>
            {t('bookings.checkin')}
          </Button>
        )}
        {booking.can_check && booking.checkin_at && (
          <Button size={size} color="orange" leftSection={<IconPlayerStop size={14} />} loading={busy === 'checkout'} onClick={() => run('checkout')}>
            {t('bookings.checkout')}
          </Button>
        )}
        {booking.can_cancel && !booking.can_decide && !booking.checkin_at && (
          <Button size={size} variant="subtle" color="gray" onClick={() => setAsking('cancel')}>
            {t('bookings.cancel')}
          </Button>
        )}
      </Group>

      <Modal opened={asking !== null} onClose={() => setAsking(null)} title={asking === 'reject' ? t('bookings.reject') : t('bookings.cancel')}>
        <Stack>
          {all}
          <Textarea label={t('bookings.note')} placeholder={t('bookings.notePlaceholder')} value={note} onChange={(e) => setNote(e.currentTarget.value)} autosize minRows={2} data-autofocus />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setAsking(null)}>
              {t('common.back')}
            </Button>
            <Button color="red" loading={busy !== null} onClick={() => asking && run(asking, true)}>
              {asking === 'reject' ? t('bookings.reject') : t('bookings.cancel')}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  )
}
