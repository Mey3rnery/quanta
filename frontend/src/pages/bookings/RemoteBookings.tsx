import { Alert, Anchor, Badge, Breadcrumbs, Button, Card, Group, Modal, Paper, SimpleGrid, Stack, Text, Textarea, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconWorld } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { api, type RemoteBooking } from '../../api'
import { BookingBadge, fmtHours, fmtRange } from '../../components/common'

export function useRemoteBookings() {
  return useQuery({ queryKey: ['remote-bookings'], queryFn: () => api<RemoteBooking[]>('/remote-bookings') })
}

function CancelRemote({ rb }: { rb: RemoteBooking }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  if (!rb.can_cancel) return null
  return (
    <>
      <Button size="xs" variant="subtle" color="gray" onClick={() => setOpen(true)}>
        {t('bookings.cancel')}
      </Button>
      <Modal opened={open} onClose={() => setOpen(false)} title={t('bookings.cancel')}>
        <Stack>
          <Textarea label={t('bookings.note')} value={note} onChange={(e) => setNote(e.currentTarget.value)} autosize minRows={2} data-autofocus />
          <Button
            color="red"
            loading={busy}
            onClick={async () => {
              setBusy(true)
              try {
                const out = await api<RemoteBooking>(`/remote-bookings/${rb.id}/cancel`, { json: { note } })
                qc.setQueryData(['remote-booking', rb.id], out)
                qc.invalidateQueries({ queryKey: ['remote-bookings'] })
                qc.invalidateQueries({ queryKey: ['peer-busy'] })
                setOpen(false)
              } catch (e) {
                notifications.show({ color: 'red', message: (e as Error).message })
              } finally {
                setBusy(false)
              }
            }}
          >
            {t('bookings.cancel')}
          </Button>
        </Stack>
      </Modal>
    </>
  )
}

export function RemoteBookingCard({ rb }: { rb: RemoteBooking }) {
  return (
    <Card withBorder padding="sm">
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <div style={{ minWidth: 0 }}>
          <Group gap={8}>
            <Badge variant="light" color="grape" size="sm" leftSection={<IconWorld size={11} />}>
              {rb.peer_name} · {rb.lab_code}
            </Badge>
            <Anchor component={Link} to={`/bookings/remote/${rb.id}`} fw={600} c="inherit">
              {rb.equipment_name}
            </Anchor>
            <BookingBadge status={rb.status} />
          </Group>
          <Text size="sm" mt={4}>
            {fmtRange(rb.start, rb.end)} <Text span c="dimmed">· {fmtHours(rb.start, rb.end)}</Text>
          </Text>
          {rb.purpose && (
            <Text size="sm" c="dimmed" lineClamp={2}>
              {rb.purpose}
            </Text>
          )}
        </div>
        <CancelRemote rb={rb} />
      </Group>
    </Card>
  )
}

export function RemoteBookingPage() {
  const { t } = useTranslation()
  const id = Number(useParams().bookingId)
  const q = useQuery({ queryKey: ['remote-booking', id], queryFn: () => api<RemoteBooking>(`/remote-bookings/${id}`) })
  if (q.isError) return <Alert color="red">{t('common.notFound')}</Alert>
  if (!q.data) return null
  const rb = q.data
  return (
    <Stack gap="lg" maw={760}>
      <Breadcrumbs>
        <Anchor component={Link} to="/bookings" size="sm">
          {t('bookings.title')}
        </Anchor>
        <Text size="sm">{t('partners.remoteBooking')}</Text>
      </Breadcrumbs>
      <Group justify="space-between" align="flex-start">
        <div>
          <Badge variant="light" color="grape" leftSection={<IconWorld size={12} />}>
            {rb.peer_name} · {rb.lab_code}
          </Badge>
          <Title order={2} mt={6}>
            <Anchor component={Link} to={`/partners/${rb.peer_id}/equipment/${rb.equipment_remote_id}`} c="inherit" inherit>
              {rb.equipment_name}
            </Anchor>
          </Title>
          <Text mt={4}>
            {fmtRange(rb.start, rb.end)} · {fmtHours(rb.start, rb.end)}
          </Text>
        </div>
        <BookingBadge status={rb.status} />
      </Group>
      {rb.status === 'pending' && (
        <Alert color="yellow" variant="light">
          {t('partners.requestHelp')}
        </Alert>
      )}
      <Paper withBorder p="lg">
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          {rb.purpose && (
            <div>
              <Text size="xs" c="dimmed">{t('bookings.purpose')}</Text>
              <Text size="sm">{rb.purpose}</Text>
            </div>
          )}
          {rb.decided_by_name && (
            <div>
              <Text size="xs" c="dimmed">{t(`bookings.statuses.${rb.status}`)}</Text>
              <Text size="sm">{rb.decided_by_name}</Text>
            </div>
          )}
          {rb.decision_note && (
            <div>
              <Text size="xs" c="dimmed">{t('bookings.note')}</Text>
              <Text size="sm">{rb.decision_note}</Text>
            </div>
          )}
        </SimpleGrid>
      </Paper>
      <CancelRemote rb={rb} />
    </Stack>
  )
}
