import { ActionIcon, Button, Group, Paper, Text, Tooltip } from '@mantine/core'
import { IconChevronLeft, IconChevronRight } from '@tabler/icons-react'
import dayjs, { type Dayjs } from 'dayjs'
import { useTranslation } from 'react-i18next'
import type { BookingStatus } from '../api'
import { BOOKING_COLOR } from './common'

const FIRST_HOUR = 6
const LAST_HOUR = 23
const ROW = 36 // px per hour

/** Anything that can be drawn: local bookings and partner busy slots. */
export interface CalendarEvent {
  id: number | string
  start: string
  end: string
  status: BookingStatus
  user: { name: string }
  purpose?: string
  color?: string // Mantine color name; overrides the status color
}

export function startOfWeek(d: Dayjs) {
  // weeks start on Monday
  return d.subtract((d.day() + 6) % 7, 'day').startOf('day')
}

/**
 * Week view of bookings for one instrument. Clicking an empty slot calls onPick(start).
 */
export default function WeekCalendar<T extends CalendarEvent>({
  weekStart,
  onWeekChange,
  bookings,
  onPick,
  onOpen,
}: {
  weekStart: Dayjs
  onWeekChange: (d: Dayjs) => void
  bookings: T[]
  onPick?: (start: Dayjs) => void
  onOpen?: (b: T) => void
}) {
  const { t, i18n } = useTranslation()
  const ws = weekStart.locale(i18n.language === 'pt-BR' ? 'pt-br' : 'en')
  const days = Array.from({ length: 7 }, (_, i) => ws.add(i, 'day'))
  const hours = Array.from({ length: LAST_HOUR - FIRST_HOUR }, (_, i) => FIRST_HOUR + i)
  const now = dayjs()
  const visible = bookings.filter((b) => b.status === 'pending' || b.status === 'approved')

  return (
    <Paper withBorder p="sm">
      <Group justify="space-between" mb="xs">
        <Group gap={4}>
          <ActionIcon variant="default" onClick={() => onWeekChange(weekStart.subtract(1, 'week'))} aria-label="previous week">
            <IconChevronLeft size={16} />
          </ActionIcon>
          <ActionIcon variant="default" onClick={() => onWeekChange(weekStart.add(1, 'week'))} aria-label="next week">
            <IconChevronRight size={16} />
          </ActionIcon>
          <Button variant="default" size="xs" onClick={() => onWeekChange(startOfWeek(dayjs()))}>
            {t('equipment.today')}
          </Button>
        </Group>
        <Text fw={600} size="sm">
          {ws.format('DD MMM')} – {ws.add(6, 'day').format('DD MMM YYYY')}
        </Text>
      </Group>
      {onPick && (
        <Text size="xs" c="dimmed" mb={6}>
          {t('equipment.clickToBook')}
        </Text>
      )}

      <div className="week">
        <div className="week-head">
          <div />
          {days.map((d) => (
            <div key={d.toString()} className={d.isSame(now, 'day') ? 'today' : undefined}>
              <span>{d.format('ddd')}</span> <b>{d.format('DD')}</b>
            </div>
          ))}
        </div>
        <div className="week-body" style={{ height: hours.length * ROW }}>
          <div className="week-hours">
            {hours.map((h) => (
              <div key={h} style={{ height: ROW }}>
                {String(h).padStart(2, '0')}:00
              </div>
            ))}
          </div>
          {days.map((day) => {
            const dayStart = day.hour(FIRST_HOUR)
            const dayEnd = day.hour(LAST_HOUR)
            return (
              <div key={day.toString()} className="week-day">
                {hours.map((h) => {
                  const slot = day.hour(h)
                  const past = slot.add(1, 'hour').isBefore(now)
                  return (
                    <div
                      key={h}
                      className={`week-slot${past ? ' past' : ''}${onPick && !past ? ' pickable' : ''}`}
                      style={{ height: ROW }}
                      onClick={() => !past && onPick?.(slot.isBefore(now) ? now.add(5 - (now.minute() % 5), 'minute').second(0) : slot)}
                    />
                  )
                })}
                {(() => {
                  const today = visible
                    .filter((b) => dayjs(b.end).isAfter(dayStart) && dayjs(b.start).isBefore(dayEnd))
                    .sort((a, b) => Date.parse(a.start) - Date.parse(b.start) || Date.parse(b.end) - Date.parse(a.end))
                  return layoutLanes(today).map(({ ev: b, lane, lanes }) => {
                  const s = dayjs(b.start)
                  const e = dayjs(b.end)
                  const top = (Math.max(s.diff(dayStart, 'minute'), 0) / 60) * ROW
                  const bottom = (Math.min(e.diff(dayStart, 'minute'), (LAST_HOUR - FIRST_HOUR) * 60) / 60) * ROW
                  return (
                    <Tooltip key={b.id} label={`${s.format('HH:mm')}–${e.format('HH:mm')} · ${b.user.name}${b.purpose ? ' · ' + b.purpose : ''}`} withArrow multiline maw={260}>
                      <div
                        className="week-event"
                        data-color={BOOKING_COLOR[b.status]}
                        data-pending={b.status === 'pending' || undefined}
                        style={{
                          top,
                          height: Math.max(bottom - top, 16),
                          left: `calc(${(100 * lane) / lanes}% + 2px)`,
                          width: `calc(${100 / lanes}% - 4px)`,
                          right: 'auto',
                          ...(b.color
                            ? { background: `var(--mantine-color-${b.color}-light)`, color: `var(--mantine-color-${b.color}-light-color)`, borderLeftColor: `var(--mantine-color-${b.color}-filled)` }
                            : {}),
                        }}
                        onClick={() => onOpen?.(b)}
                      >
                        <b>{s.format('HH:mm')}</b> {b.user.name}
                      </div>
                    </Tooltip>
                  )
                  })
                })()}
                {day.isSame(now, 'day') && now.hour() >= FIRST_HOUR && now.hour() < LAST_HOUR && (
                  <div className="week-now" style={{ top: (now.diff(dayStart, 'minute') / 60) * ROW }} />
                )}
              </div>
            )
          })}
        </div>
      </div>
    </Paper>
  )
}

/** Give overlapping events separate lanes (columns) within a day. Input sorted by start.
 *  Times are compared as numbers: the strings may use different offsets (Z, +00:00, -03:00). */
function layoutLanes<T extends { start: string; end: string }>(events: T[]) {
  const out: { ev: T; lane: number; lanes: number }[] = []
  let cluster: { ev: T; lane: number; lanes: number }[] = []
  let laneEnds: number[] = []
  let clusterEnd = -Infinity
  const flush = () => {
    for (const c of cluster) c.lanes = laneEnds.length
    out.push(...cluster)
    cluster = []
    laneEnds = []
  }
  for (const ev of events) {
    const s = Date.parse(ev.start)
    const e = Date.parse(ev.end)
    if (cluster.length && s >= clusterEnd) flush()
    let lane = laneEnds.findIndex((end) => end <= s)
    if (lane < 0) {
      lane = laneEnds.length
      laneEnds.push(e)
    } else laneEnds[lane] = e
    cluster.push({ ev, lane, lanes: 1 })
    clusterEnd = cluster.length === 1 ? e : Math.max(clusterEnd, e)
  }
  flush()
  return out
}
