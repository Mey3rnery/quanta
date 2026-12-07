import { Alert, Anchor, Badge, Breadcrumbs, Group, Paper, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { api, type Booking } from '../../api'
import { BookingBadge, fmtHours, fmtRange } from '../../components/common'
import { fmtDate } from '../../i18n'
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
  const q = useQuery({ queryKey: ['booking', id], queryFn: () => api<Booking>(`/bookings/${id}`) })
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
    </Stack>
  )
}
