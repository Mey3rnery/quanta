import { Badge } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useTranslation } from 'react-i18next'
import { api, type BookingStatus, type EquipmentStatus, type Lab, type User } from '../api'

export const BOOKING_COLOR: Record<BookingStatus, string> = {
  pending: 'yellow',
  approved: 'green',
  rejected: 'red',
  cancelled: 'gray',
}

export const EQUIPMENT_COLOR: Record<EquipmentStatus, string> = {
  available: 'green',
  maintenance: 'orange',
  out_of_service: 'red',
}

export function BookingBadge({ status }: { status: BookingStatus }) {
  const { t } = useTranslation()
  return (
    <Badge color={BOOKING_COLOR[status]} variant="light">
      {t(`bookings.statuses.${status}`)}
    </Badge>
  )
}

export function EquipmentBadge({ status }: { status: EquipmentStatus }) {
  const { t } = useTranslation()
  return (
    <Badge color={EQUIPMENT_COLOR[status]} variant="dot">
      {t(`equipment.statuses.${status}`)}
    </Badge>
  )
}

export function useLabs() {
  return useQuery({ queryKey: ['labs'], queryFn: () => api<Lab[]>('/labs') })
}

export function useUsers() {
  return useQuery({ queryKey: ['users'], queryFn: () => api<User[]>('/users') })
}

/** "seg, 08/12 14:00 – 16:00" or across days "08/12 22:00 – 09/12 06:00" */
export function fmtRange(start: string, end: string) {
  const s = dayjs(start)
  const e = dayjs(end)
  const sameDay = s.isSame(e, 'day')
  return `${s.format('ddd, DD/MM HH:mm')} – ${sameDay ? e.format('HH:mm') : e.format('DD/MM HH:mm')}`
}

export function fmtHours(start: string, end: string) {
  const h = dayjs(end).diff(dayjs(start), 'minute') / 60
  return `${Number.isInteger(h) ? h : h.toFixed(1)} h`
}
