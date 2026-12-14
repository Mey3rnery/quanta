// The schedule as bars over a calendar. Drag a bar to say when it can start, or its right edge to change how long it takes.
import { ActionIcon, Group, HoverCard, SegmentedControl, Stack, Text, UnstyledButton } from '@mantine/core'
import { IconChevronDown, IconChevronRight } from '@tabler/icons-react'
import dayjs from 'dayjs'
import { useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { dayText, Faces, useLang } from './bits'
import { colorOf, estimate, lookOf, numbers, outline, short, type Task } from './model'
import type { Shot } from './picture'
import type { PlanStore } from './usePlan'

const ROW = 34, HEAD = 46, SIDE = window.matchMedia('(max-width: 48em)').matches ? 140 : 260
const ZOOM = { day: 30, week: 11, month: 3.6, year: 1.1 }
type Zoom = keyof typeof ZOOM
export interface GanttHandle { shot: () => Shot | null }

export default function Gantt({ store, onOpen, handle }: { store: PlanStore; onOpen: (id: number) => void; handle: React.Ref<GanttHandle> }) {
  const { t } = useTranslation(), { lang } = useLang()
  const { plan } = store, look = lookOf(plan.settings), edit = plan.project.can_edit
  const [folded, setFolded] = useState<Set<number>>(new Set())
  const rows = useMemo(() => outline(plan.tasks, folded), [plan.tasks, folded]), nums = useMemo(() => numbers(plan.tasks), [plan.tasks])
  const [first, last] = useMemo(() => {
    const days = [plan.today, plan.project.start, plan.project.due, plan.baseline?.end, ...plan.tasks.flatMap((x) => [x.calc?.start, x.calc?.end, x.due, x.base?.[0]])].filter((d): d is string => !!d).sort()
    return [dayjs(days[0]).subtract(4, 'day').startOf('week'), dayjs(days[days.length - 1]).add(21, 'day')]
  }, [plan])
  const total = last.diff(first, 'day') + 1
  const [zoom, setZoom] = useState<Zoom>(total > 900 ? 'year' : total > 200 ? 'month' : total > 45 ? 'week' : 'day')
  const px = ZOOM[zoom], x = (d: string | dayjs.Dayjs) => dayjs(d).diff(first, 'day') * px
  const off = useMemo(() => new Set(plan.settings.holidays), [plan.settings.holidays])
  const works = (d: dayjs.Dayjs) => plan.settings.weekdays.includes((d.day() + 6) % 7) && !off.has(d.format('YYYY-MM-DD'))
  const forward = (d: string, n: number) => { let c = dayjs(d); for (let left = Math.floor(n + 1e-6), i = 0; left > 0 && i < 4000; i++) { c = c.add(1, 'day'); if (works(c)) left-- } return c }
  const full = useRef<HTMLDivElement>(null), scroller = useRef<HTMLDivElement>(null)
  const [drag, setDrag] = useState<{ id: number; mode: 'move' | 'size'; from: number; by: number } | null>(null)

  useEffect(() => { if (scroller.current) scroller.current.scrollLeft = Math.max(0, x(plan.today) - 200) }, [zoom]) // eslint-disable-line react-hooks/exhaustive-deps
  useImperativeHandle(handle, () => ({ shot: () => (full.current ? { el: full.current, width: full.current.scrollWidth, height: full.current.scrollHeight } : null) }), [])

  const span = (task: Task) => {
    const c = task.calc
    if (!c?.start || !c.end) return null
    const move = drag?.id === task.id ? drag.by : 0
    if (task.kind === 'milestone') return { a: x(c.end) + px / 2, b: x(c.end) + px / 2 }
    return { a: x(c.start) + (drag?.mode === 'move' ? move * px : 0), b: Math.max(x(c.end) + px + move * px, x(c.start) + px) }
  }
  const at = new Map(rows.map((r, i) => [r.task.id, i]))
  const months: { at: number; label: string; w: number }[] = [], ticks: { at: number; label: string }[] = []
  for (let d = first; d.isBefore(last); d = d.add(1, zoom === 'year' ? 'year' : 'month').startOf(zoom === 'year' ? 'year' : 'month')) {
    const end = d.endOf(zoom === 'year' ? 'year' : 'month')
    months.push({ at: x(d), w: (Math.min(end.diff(first, 'day'), total - 1) - d.diff(first, 'day') + 1) * px, label: d.format(zoom === 'year' ? 'YYYY' : 'MMMM YYYY') })
  }
  if (zoom === 'day') for (let i = 0; i < total; i++) ticks.push({ at: i * px, label: first.add(i, 'day').format('D') })
  if (zoom === 'week') for (let i = 0; i < total; i += 7) ticks.push({ at: i * px, label: first.add(i, 'day').format(lang === 'pt-BR' ? 'DD/MM' : 'MMM D') })
  if (zoom === 'month') for (let d = first.startOf('month'); d.isBefore(last); d = d.add(1, 'month')) if (!d.isBefore(first)) ticks.push({ at: x(d), label: d.format('D') })
  const rests = zoom === 'day' || zoom === 'week' ? Array.from({ length: total }, (_, i) => i).filter((i) => !works(first.add(i, 'day'))) : []

  const down = (e: React.PointerEvent, task: Task, mode: 'move' | 'size') => {
    if (!edit || task.status === 'done' || (mode === 'move' && task.started)) return
    e.stopPropagation(); e.preventDefault()
    e.currentTarget.setPointerCapture(e.pointerId)
    setDrag({ id: task.id, mode, from: e.clientX, by: 0 })
  }
  const move = (e: React.PointerEvent) => drag && setDrag({ ...drag, by: Math.round((e.clientX - drag.from) / px) })
  const up = async (task: Task) => {
    const d = drag
    if (!d) return
    if (!d.by) { setDrag(null); if (d.mode === 'move') onOpen(task.id); return }
    if (d.mode === 'move') await store.patch(task.id, { not_before: dayjs(task.calc!.start).add(d.by, 'day').format('YYYY-MM-DD') })
    else {
      const end = dayjs(task.calc!.end).add(d.by, 'day')
      let n = 0
      for (let c = dayjs(task.calc!.start); !c.isAfter(end) && n < 5000; c = c.add(1, 'day')) if (works(c)) n++
      const days = Math.max(n, 1)
      // the estimates keep their distance from the most likely value
      await store.patch(task.id, { days, ...(task.best !== null && task.worst !== null ? { best: Math.max(0, Math.round((task.best * days) / (task.days || 1))), worst: Math.round((task.worst * days) / (task.days || 1)) } : {}) })
    }
    setDrag(null)
  }
  const height = HEAD + rows.length * ROW + 8, width = total * px

  return (
    <Stack gap="xs">
      <Group justify="space-between">
        <SegmentedControl size="xs" value={zoom} onChange={(v) => setZoom(v as Zoom)} data={(['day', 'week', 'month', 'year'] as const).map((z) => ({ value: z, label: t(`plan.zoom.${z}`) }))} />
        {edit && <Text size="xs" c="dimmed">{t('plan.ganttHint')}</Text>}
      </Group>
      <div className="gantt" ref={scroller}>
        <div className="gantt-full" ref={full} style={{ width: SIDE + width, height }}>
          <div className="gantt-side" style={{ width: SIDE }}>
            <div style={{ height: HEAD }} className="gantt-corner" />
            {rows.map(({ task, depth }) => (
              <Group key={task.id} gap={4} wrap="nowrap" className="gantt-name" style={{ height: ROW, paddingLeft: 8 + depth * 14 }}>
                {task.kind === 'phase' && <ActionIcon size="xs" variant="subtle" color="gray" aria-label={t('plan.fold')} onClick={() => setFolded((f) => { const n = new Set(f); if (!n.delete(task.id)) n.add(task.id); return n })}>{folded.has(task.id) ? <IconChevronRight size={13} /> : <IconChevronDown size={13} />}</ActionIcon>}
                <Text span size="xs" c="dimmed">{nums.get(task.id)}</Text>
                <UnstyledButton onClick={() => onOpen(task.id)} style={{ flex: 1, minWidth: 0 }}><Text size="sm" truncate fw={task.kind === 'phase' ? 700 : 400} td={task.status === 'done' && task.kind !== 'phase' ? 'line-through' : undefined}>{task.title}</Text></UnstyledButton>
                {look.shows.includes('people') && <Faces people={task.people} size={18} max={2} />}
              </Group>
            ))}
          </div>
          <div className="gantt-chart" style={{ width, height }}>
            {rests.map((i) => <div key={i} className="gantt-rest" style={{ left: i * px, width: px }} />)}
            <div className="gantt-head" style={{ height: HEAD }}>
              {months.map((m) => <div key={m.at} className="gantt-month" style={{ left: m.at, width: m.w }}><span>{m.w > 46 ? m.label : ''}</span></div>)}
              {ticks.map((k) => <span key={k.at} className="gantt-tick" style={{ left: k.at, minWidth: zoom === 'day' ? px : undefined }}>{k.label}</span>)}
            </div>
            {rows.map((r, i) => <div key={r.task.id} className="gantt-line" style={{ top: HEAD + i * ROW, height: ROW }} />)}
            <svg width={width} height={height} className="gantt-links">
              <defs><marker id="gantt-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8z" fill="context-stroke" /></marker></defs>
              {plan.links.map((l) => {
                const i = at.get(l.before_id), j = at.get(l.after_id), p = i !== undefined ? span(rows[i].task) : null, q = j !== undefined ? span(rows[j].task) : null
                if (!p || !q || i === undefined || j === undefined) return null
                const fromEnd = l.kind[0] === 'F', toEnd = l.kind[1] === 'F'
                const x1 = fromEnd ? p.b : p.a, x2 = toEnd ? q.b : q.a, y1 = HEAD + (i + 0.5) * ROW, y2 = HEAD + (j + 0.5) * ROW, s1 = fromEnd ? 7 : -7, s2 = toEnd ? 9 : -9
                const hot = rows[i].task.calc?.critical && rows[j].task.calc?.critical
                const straight = fromEnd && !toEnd && x2 - x1 > 14, mid = y1 + (j > i ? ROW / 2 : -ROW / 2)
                return <path key={l.id} fill="none" stroke={hot ? look.critical : 'var(--mantine-color-gray-5)'} strokeWidth={1.4} markerEnd="url(#gantt-arrow)" d={straight ? `M${x1} ${y1}H${x1 + s1}V${y2}H${x2}` : `M${x1} ${y1}H${x1 + s1}V${mid}H${x2 + s2}V${y2}H${x2}`} />
              })}
            </svg>
            {rows.map(({ task }, i) => {
              const s = span(task), c = task.calc
              if (!s || !c) return null
              const color = colorOf(task, look, plan.tasks) ?? 'var(--mantine-color-indigo-5)', crit = c.critical, top = HEAD + i * ROW
              const slack = task.kind === 'task' && task.status !== 'done' && (c.slack ?? 0) >= 1 ? x(forward(c.end!, c.slack!)) + px - s.b : 0
              const common = { onPointerMove: move, onPointerUp: () => up(task), onPointerCancel: () => setDrag(null) }
              return (
                <div key={task.id}>
                  {task.base && task.kind !== 'phase' && <div className="gantt-base" style={{ left: x(task.base[0]), width: Math.max(px, x(task.base[1]) + px - x(task.base[0])), top: top + ROW - 7 }} />}
                  {slack > 2 && <div className="gantt-slack" style={{ left: s.b, width: slack, top: top + ROW / 2 }} />}
                  {task.due && <div className="gantt-due" title={`${t('tasks.due')}: ${dayText(task.due)}`} style={{ left: x(task.due) + px - 1, top: top + 5, height: ROW - 10 }} />}
                  <HoverCard width={250} shadow="md" openDelay={350} disabled={!!drag}>
                    <HoverCard.Target>
                      {task.kind === 'milestone' ? <div className="gantt-mile" role="button" tabIndex={-1} style={{ left: s.a - 8, top: top + ROW / 2 - 8, background: crit ? look.critical : color }} onClick={() => onOpen(task.id)} />
                        : task.kind === 'phase' ? <div className="gantt-phase" style={{ left: s.a, width: s.b - s.a, top: top + 10 }} onClick={() => onOpen(task.id)}><div style={{ width: `${c.progress}%` }} /></div>
                          : (
                            <div className="gantt-bar" data-drag={edit && !task.started && task.status !== 'done' ? '' : undefined} style={{ left: s.a, width: s.b - s.a, top: top + 6, height: ROW - 14, '--bar': color, borderColor: crit ? look.critical : 'transparent' } as React.CSSProperties}
                              onPointerDown={(e) => down(e, task, 'move')} onClick={() => { if (!edit || task.started || task.status === 'done') onOpen(task.id) }} {...common}>
                              <div className="gantt-done" style={{ width: `${task.status === 'done' ? 100 : task.progress}%` }} />
                              {edit && task.status !== 'done' && <div className="gantt-grip" onPointerDown={(e) => down(e, task, 'size')} {...common} />}
                            </div>
                          )}
                    </HoverCard.Target>
                    <HoverCard.Dropdown>
                      <Text size="sm" fw={600}>{task.title}</Text>
                      <Text size="xs">{dayText(c.start, true)} – {dayText(c.end, true)}</Text>
                      {task.kind === 'task' && <Text size="xs">{t('plan.duration')}: {t('plan.nDays', { n: estimate(task, lang) })}</Text>}
                      {task.kind !== 'phase' && task.status !== 'done' && <Text size="xs" c={crit ? 'red' : undefined}>{crit ? t('plan.isCritical') : t('plan.hasSlack', { count: Math.floor(c.slack ?? 0), n: short(c.slack, lang) })}</Text>}
                      {task.people.length > 0 && <Text size="xs" c="dimmed">{task.people.map((p) => p.name).join(', ')}</Text>}
                    </HoverCard.Dropdown>
                  </HoverCard>
                </div>
              )
            })}
            <div className="gantt-today" style={{ left: x(plan.today) + px / 2, top: HEAD - 14, height: height - HEAD + 14 }}><span>{t('plan.today')}</span></div>
            {plan.project.due && <div className="gantt-today due" style={{ left: x(plan.project.due) + px, top: HEAD - 14, height: height - HEAD + 14 }}><span>{t('plan.dueLine')}</span></div>}
          </div>
        </div>
      </div>
    </Stack>
  )
}
