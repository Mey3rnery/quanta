import { Alert, Anchor, Badge, Breadcrumbs, Button, FileButton, Group, Paper, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconAlertTriangle, IconUpload } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { api, type Booking } from '../../api'
import { BookingBadge, fmtHours, fmtRange } from '../../components/common'
import { fmtDate } from '../../i18n'
import { Backlinks, NewEntryButton } from '../../components/links'
import BookingActions from './BookingActions'

function Item({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Text size="sm">{children}</Text>
    </div>
  )
}

export default function BookingPage() {
  const { t } = useTranslation()
  const id = Number(useParams().bookingId)
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['booking', id], queryFn: () => api<Booking>(`/bookings/${id}`) })
  // data measured in this booking: linked to it (and to its equipment) on upload
  const upload = useMutation({
    mutationFn: (files: File[]) => {
      const fd = new FormData()
      files.forEach((f) => fd.append('files', f))
      return api<unknown[]>(`/data?booking_id=${id}`, { body: fd })
    },
    onSuccess: (out) => {
      notifications.show({ color: 'green', message: t('links.uploaded', { n: out.length }) })
      qc.invalidateQueries({ queryKey: ['backlinks', 'booking', id] })
      qc.invalidateQueries({ queryKey: ['datasets'] })
    },
    onError: (e) => notifications.show({ color: 'red', message: e.message }),
  })
  if (!q.data) return q.isError ? <Text>{t('common.notFound')}</Text> : null
  const b = q.data

  return (
    <Stack gap="lg" maw={760}>
      <Breadcrumbs>
        <Anchor component={Link} to="/bookings" size="sm">
          {t('bookings.title')}
        </Anchor>
        <Text size="sm">#{b.id}</Text>
      </Breadcrumbs>

      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="sm">
            <Badge variant="light">
              {b.lab_code}
            </Badge>
            <Title order={2}>
              <Anchor component={Link} to={`/equipment/${b.equipment_id}`} c="inherit" inherit>
                {b.equipment_name}
              </Anchor>
            </Title>
          </Group>
          <Text mt={4}>
            {fmtRange(b.start, b.end)} · {fmtHours(b.start, b.end)}
          </Text>
        </div>
        <BookingBadge status={b.status} />
      </Group>

      {b.status === 'pending' && b.training_missing && (
        <Alert color="orange" variant="light" icon={<IconAlertTriangle size={16} />}>
          {t('bookings.notTrained')}
        </Alert>
      )}

      <Paper withBorder p="lg">
        <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="md">
          <Item label={t('bookings.requestedBy')}>
            {b.user.name} <Text span c="dimmed">@{b.user.username}</Text>
          </Item>
          {b.decided_by && b.decided_at && (
            <Item label={t(`bookings.statuses.${b.status}`)}>
              {b.decided_by.name} · {fmtDate(b.decided_at)}
            </Item>
          )}
          {b.purpose && <Item label={t('bookings.purpose')}>{b.purpose}</Item>}
          {b.decision_note && <Item label={t('bookings.note')}>{b.decision_note}</Item>}
          {b.checkin_at && (
            <Item label={t('bookings.checkin')}>{dayjs(b.checkin_at).format('DD/MM HH:mm')}</Item>
          )}
          {b.checkout_at && (
            <Item label={t('bookings.checkout')}>
              {dayjs(b.checkout_at).format('DD/MM HH:mm')} · {t('bookings.used', { hours: b.used_hours?.toFixed(2) })}
            </Item>
          )}
        </SimpleGrid>
      </Paper>

      <BookingActions booking={b} size="sm" />

      <Group gap="sm">
        <NewEntryButton projectId={b.project_id} title={`${b.equipment_name} — ${dayjs(b.start).format('DD/MM/YYYY')}`}
          refs={[{ kind: 'booking', id: b.id, label: `${b.equipment_name} · ${dayjs(b.start).format('DD/MM/YYYY HH:mm')}` }, { kind: 'equipment', id: b.equipment_id, label: b.equipment_name }]} />
        <FileButton multiple onChange={(files) => files.length && upload.mutate(files)}>
          {(props) => <Button {...props} variant="default" leftSection={<IconUpload size={16} />} loading={upload.isPending}>{t('links.uploadData')}</Button>}
        </FileButton>
      </Group>
      <Backlinks kind="booking" id={b.id} />
    </Stack>
  )
}
