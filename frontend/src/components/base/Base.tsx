import { ActionIcon, Button, ColorSwatch, Anchor, Group, Loader, Menu, Modal, Popover, SegmentedControl, Select, Stack, Switch, Text, TextInput, Tooltip, UnstyledButton } from '@mantine/core'
import { IconArrowDown, IconArrowLeft, IconArrowRight, IconArrowsMaximize, IconArrowUp, IconCalendar, IconChevronLeft, IconChevronRight, IconCopy, IconLayoutKanban, IconPhoto, IconPlugConnected, IconPlus, IconTable, IconTrash, IconX } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { type PointerEvent as RPointer, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type Entry } from '../../api'
import { useLabs } from '../common'
import { type RefHit, RefSelect } from '../links'
import { Edited, Shown, Tag } from './cells'
import { connect, FEEDS, fetchThings, forget, merge } from './feed'
import { addRow, type Base as Data, type Cell, COLORS, day, type Field, fresh, newId, paste, read, rename, type Row, say, setCell, setField, setType, sorted, text, total, TOTALS, TYPES, VIEWS, type ViewKind } from './model'
import { calc } from './formula'
import './base.css'

const ICONS = { table: IconTable, board: IconLayoutKanban, calendar: IconCalendar, gallery: IconPhoto }
type Change = (f: (b: Data) => Data) => void

const HOLD_MS = 350
/** Takes a card to a place marked with `data-drop`. With the finger it has to be held for a moment first: a quick move scrolls the page. */
function useCarry(drop: (row: string, place: string) => void) {
  const on = useRef<{ row: string; x: number; y: number; el: HTMLElement; ghost: HTMLElement | null; over: HTMLElement | null; held: boolean; timer: number } | null>(null)
  const moved = useRef(false)
  const lift = () => {
    const c = on.current!
    moved.current = true
    c.ghost = c.el.cloneNode(true) as HTMLElement
    c.ghost.classList.add('base-ghost')
    c.ghost.style.width = `${c.el.offsetWidth}px`
    c.ghost.style.transform = `translate(${c.x + 6}px, ${c.y + 6}px)`
    document.body.append(c.ghost)
    c.el.setAttribute('data-carried', '')
  }
  // the browser decides to scroll at the first touchmove: that is when it has to be told not to
  useEffect(() => {
    const hold = (e: TouchEvent) => { if (on.current?.ghost) e.preventDefault() }
    const menu = (e: Event) => { if (on.current?.ghost) e.preventDefault() }
    document.addEventListener('touchmove', hold, { passive: false })
    document.addEventListener('contextmenu', menu)
    return () => { document.removeEventListener('touchmove', hold); document.removeEventListener('contextmenu', menu); window.clearTimeout(on.current?.timer); on.current?.ghost?.remove() }
  }, [])
  const end = (e: RPointer, done: boolean) => {
    const c = on.current
    on.current = null
    if (!c) return
    window.clearTimeout(c.timer)
    c.ghost?.remove()
    c.over?.removeAttribute('data-over')
    c.el.removeAttribute('data-carried')
    if (done && c.ghost && c.over) drop(c.row, c.over.dataset.drop!)
    if (c.el.hasPointerCapture(e.pointerId)) c.el.releasePointerCapture(e.pointerId)
  }
  return {
    moved,
    card: (row: string) => ({
      onPointerDown: (e: RPointer<HTMLElement>) => { 
        moved.current = false
        if (e.button !== 0) return
        const touch = e.pointerType === 'touch'
        on.current = { row, x: e.clientX, y: e.clientY, el: e.currentTarget, ghost: null, over: null, held: !touch, timer: touch ? window.setTimeout(() => { lift(); navigator.vibrate?.(15) }, HOLD_MS) : 0 }
      },
      onPointerMove: (e: RPointer<HTMLElement>) => {
        const c = on.current
        if (!c) return
        if (!c.ghost) {
          if (Math.hypot(e.clientX - c.x, e.clientY - c.y) < 6) return
          if (!c.held) { end(e, false); return } // a finger that moves right away is scrolling
          lift()
        }
        if (!c.el.hasPointerCapture(e.pointerId)) c.el.setPointerCapture(e.pointerId)
        c.ghost!.style.transform = `translate(${e.clientX + 6}px, ${e.clientY + 6}px)`
        const over = document.elementFromPoint(e.clientX, e.clientY)?.closest<HTMLElement>('[data-drop]') ?? null
        const mine = over && over.closest('.base') === c.el.closest('.base') ? over : null
        if (mine !== c.over) { c.over?.removeAttribute('data-over'); mine?.setAttribute('data-over', ''); c.over = mine }
      },
      onPointerUp: (e: RPointer<HTMLElement>) => end(e, true),
      onPointerCancel: (e: RPointer<HTMLElement>) => end(e, false),
    }),
  }
}

function Card({ b, row, skip, carry, open }: { b: Data; row: Row; skip?: string; carry?: ReturnType<typeof useCarry>; open: (id: string) => void }) {
  const { t } = useTranslation()
  const [name, ...rest] = b.fields
  return (
    <div className="base-card" role="button" tabIndex={0} {...(carry ? carry.card(row.id) : {})}
      onClick={(e) => { if (!carry?.moved.current && !(e.target as Element).closest('a')) open(row.id) }} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); open(row.id) } }}>
      <div className="base-card-name">{text(row.cells[name.id], name) || <span className="base-none">{t('nb.untitled')}</span>}</div>
      {rest.filter((f) => f.id !== skip && f.type !== 'image' && (f.type === 'check' ? row.cells[f.id] === true : say(b, row, f) !== '')).map((f) => (
        <div key={f.id} className="base-card-line">{(f.type === 'number' || f.type === 'formula' || f.type === 'check') && <span className="base-none">{f.name}</span>}<Shown cell={row.cells[f.id]} field={f} said={say(b, row, f)} /></div>
      ))}
    </div>
  )
}

/** Name, type, choices and order of a column. */
function Column({ b, f, change, editable }: { b: Data; f: Field; change: Change; editable: boolean }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const i = b.fields.indexOf(f), mine = b.sort?.field === f.id
  const label = <>{f.name || '—'}{f.unit && (f.type === 'number' || f.type === 'formula') ? ` (${f.unit})` : ''}{mine && (b.sort!.desc ? <IconArrowDown size={12} /> : <IconArrowUp size={12} />)}</>
  if (!editable) return <span className="base-th">{label}</span>
  const set = (p: Partial<Field>) => change((x) => setField(x, f.id, p))
  const move = (d: number) => change((x) => { const fs = [...x.fields]; const [m] = fs.splice(i, 1); fs.splice(i + d, 0, m); return { ...x, fields: fs } })
  const options = f.options ?? []
  const option = (id: string, p: { name?: string; color?: string }) => set({ options: options.map((o) => (o.id === id ? { ...o, ...p } : o)) })
  return (
    <Popover opened={open} onChange={setOpen} position="bottom-start" withinPortal trapFocus shadow="md">
      <Popover.Target><UnstyledButton className="base-th" onClick={() => setOpen((v) => !v)}>{label}</UnstyledButton></Popover.Target>
      <Popover.Dropdown p="xs" w={260}>
        <Stack gap={8}>
          <TextInput size="xs" label={t('base.column')} value={f.name} onChange={(e) => { const v = e.currentTarget.value; change((x) => rename(x, f.id, v)) }} />
          {f.auto ? <Text size="xs" c="dimmed">{t('base.autoHelp')}</Text> : <Select size="xs" label={t('base.type')} allowDeselect={false} value={f.type} comboboxProps={{ withinPortal: false }} data={TYPES.map((x) => ({ value: x, label: t(`base.types.${x}`) }))} onChange={(v) => v && change((x) => setType(x, f.id, v as Field['type']))} />}
          {f.type === 'formula' && (
            <div>
              <TextInput size="xs" label={t('base.formula')} placeholder="[A] / [B]" value={f.expr ?? ''} onChange={(e) => set({ expr: e.currentTarget.value })} error={!!f.expr && !readable(f.expr) && t('base.formulaBad')} />
              <Group gap={4} mt={4}>{b.fields.filter((x) => x.id !== f.id && ['number', 'formula', 'date', 'check'].includes(x.type)).map((x) => <UnstyledButton key={x.id} className="base-chip" onClick={() => set({ expr: `${f.expr ?? ''}[${x.name}]` })}>{x.name}</UnstyledButton>)}</Group>
              <Text size="xs" c="dimmed" mt={4}>{t('base.formulaHelp')}</Text>
            </div>
          )}
          {(f.type === 'number' || f.type === 'formula') && <TextInput size="xs" label={t('base.unit')} placeholder="K, mbar, Ω…" value={f.unit ?? ''} onChange={(e) => set({ unit: e.currentTarget.value || undefined })} />}
          {f.type === 'select' && (
            <div>
              <Text size="xs" fw={500} mb={4}>{t('base.options')}</Text>
              {options.map((o) => (
                <Group key={o.id} gap={4} wrap="nowrap" mb={4}>
                  <ColorSwatch component="button" type="button" size={18} color={`var(--mantine-color-${o.color}-5)`} aria-label={t('base.color')} title={t('base.color')} onClick={() => option(o.id, { color: COLORS[(COLORS.indexOf(o.color as 'gray') + 1) % COLORS.length] })} style={{ cursor: 'pointer', flexShrink: 0 }} />
                  <TextInput size="xs" flex={1} value={o.name} aria-label={t('base.options')} onChange={(e) => option(o.id, { name: e.currentTarget.value })} />
                  <ActionIcon variant="subtle" color="gray" size="sm" aria-label={t('base.remove')} onClick={() => set({ options: options.filter((x) => x.id !== o.id) })}><IconX size={12} /></ActionIcon>
                </Group>
              ))}
              <Button size="compact-xs" variant="subtle" onClick={() => set({ options: [...options, { id: newId(), name: `${t('base.option')} ${options.length + 1}`, color: COLORS[options.length % COLORS.length] }] })}>+ {t('base.option')}</Button>
            </div>
          )}
          <Group gap={2} justify="space-between">
            <Group gap={2}>
              <Tooltip label={t('base.asc')}><ActionIcon variant={mine && !b.sort!.desc ? 'light' : 'subtle'} color="gray" aria-label={t('base.asc')} onClick={() => change((x) => ({ ...x, sort: mine && !b.sort!.desc ? undefined : { field: f.id, desc: false } }))}><IconArrowUp size={15} /></ActionIcon></Tooltip>
              <Tooltip label={t('base.desc')}><ActionIcon variant={mine && b.sort!.desc ? 'light' : 'subtle'} color="gray" aria-label={t('base.desc')} onClick={() => change((x) => ({ ...x, sort: mine && b.sort!.desc ? undefined : { field: f.id, desc: true } }))}><IconArrowDown size={15} /></ActionIcon></Tooltip>
              <Tooltip label={t('base.left')}><ActionIcon variant="subtle" color="gray" aria-label={t('base.left')} disabled={i === 0} onClick={() => move(-1)}><IconArrowLeft size={15} /></ActionIcon></Tooltip>
              <Tooltip label={t('base.right')}><ActionIcon variant="subtle" color="gray" aria-label={t('base.right')} disabled={i === b.fields.length - 1} onClick={() => move(1)}><IconArrowRight size={15} /></ActionIcon></Tooltip>
            </Group>
            <Tooltip label={t('base.dropColumn')}><ActionIcon variant="subtle" color="red" aria-label={t('base.dropColumn')} disabled={b.fields.length === 1}
              onClick={() => change((x) => ({ ...x, fields: x.fields.filter((y) => y.id !== f.id), sort: mine ? undefined : x.sort, rows: x.rows.map((r) => ({ ...r, cells: Object.fromEntries(Object.entries(r.cells).filter(([k]) => k !== f.id)) })) }))}><IconTrash size={15} /></ActionIcon></Tooltip>
          </Group>
        </Stack>
      </Popover.Dropdown>
    </Popover>
  )
}

function TotalCell({ b, rows, f, change, editable }: { b: Data; rows: Row[]; f: Field; change: Change; editable: boolean }) {
  const { t } = useTranslation()
  const numeric = f.type === 'number' || f.type === 'formula'
  const says = f.total && <><span className="base-none">{t(`base.totals.${f.total}`)}</span> {total(b, rows, f)}{f.unit && f.total !== 'count' && ` ${f.unit}`}</>
  if (!editable) return <span className="base-total">{says}</span>
  return (
    <Menu withinPortal position="top-start">
      <Menu.Target><UnstyledButton className="base-total" aria-label={`${t('base.total')} ${f.name}`}>{says || <span className="base-none base-hint">{t('base.total')}</span>}</UnstyledButton></Menu.Target>
      <Menu.Dropdown>
        {TOTALS.filter((x) => numeric || x === 'count').map((x) => <Menu.Item key={x} onClick={() => change((d) => setField(d, f.id, { total: x }))}>{t(`base.totals.${x}`)}</Menu.Item>)}
        {f.total && <Menu.Item c="dimmed" onClick={() => change((d) => setField(d, f.id, { total: undefined }))}>{t('base.empty')}</Menu.Item>}
      </Menu.Dropdown>
    </Menu>
  )
}

/** Which column splits the board or the calendar, when there is more than one to choose from. */
function Splitter({ b, type, value, set }: { b: Data; type: 'select' | 'date'; value: string; set: (id: string) => void }) {
  const { t } = useTranslation()
  const all = b.fields.filter((f) => f.type === type)
  return all.length > 1 ? <Select size="xs" w={170} mb={6} allowDeselect={false} aria-label={t('base.by')} leftSection={<Text size="xs" c="dimmed">{t('base.by')}</Text>} leftSectionWidth={36} data={all.map((f) => ({ value: f.id, label: f.name || '—' }))} value={value} onChange={(v) => v && set(v)} /> : null
}

interface ViewProps { b: Data; rows: Row[]; change: Change; editable: boolean; open: (id: string) => void; add: (cells?: Record<string, Cell>) => void }

const PAGE = 200
function Table({ b, rows: now, change, editable, open, add }: ViewProps) {
  const { t } = useTranslation()
  const body = useRef<HTMLTableSectionElement>(null)
  // while somebody types the lines stay where they are, even if the table is sorted by what is being typed
  const [held, setHeld] = useState<string[] | null>(null)
  const rows = useMemo(() => {
    if (!held) return now
    const all = new Map(b.rows.map((r) => [r.id, r]))
    return [...held.map((id) => all.get(id)).filter((r) => !!r), ...b.rows.filter((r) => !held.includes(r.id) && now.includes(r))]
  }, [now, held, b.rows])
  const [shown, setShown] = useState(PAGE)
  const last = rows.length - 1
  const focus = useRef<string | null>(null)
  const before = useRef(now.length)
  useEffect(() => { // a row just added is never hidden behind "show more"
    if (now.length === before.current + 1) setShown((n) => Math.max(n, now.length))
    before.current = now.length
  }, [now.length])
  useEffect(() => { // Enter on the last row made a new one: keep typing there
    if (focus.current) { body.current?.querySelector<HTMLElement>(`tr:last-child td[data-field="${focus.current}"] input`)?.focus(); focus.current = null }
  }, [rows.length])
  return (
    <div className="base-scroll">
      <table className="base-table">
        <thead><tr>{b.fields.map((f) => <th key={f.id}><Column b={b} f={f} change={change} editable={editable} /></th>)}
          {editable && <th className="base-tools"><Tooltip label={t('base.newColumn')}><ActionIcon variant="subtle" color="gray" size="sm" aria-label={t('base.newColumn')} onClick={() => change((x) => ({ ...x, fields: [...x.fields, { id: newId(), name: `${t('base.column')} ${x.fields.length + 1}`, type: 'text' }] }))}><IconPlus size={14} /></ActionIcon></Tooltip></th>}</tr></thead>
        <tbody ref={body} onFocus={() => setHeld((h) => h ?? now.map((r) => r.id))} onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setHeld(null) }}>
          {rows.slice(0, shown).map((r, i) => (
            <tr key={r.id}>
              {b.fields.map((f) => (
                <td key={f.id} data-field={f.id} data-type={f.type}>
                  {editable && !f.auto && f.type !== 'formula' && !(f.id === b.feed?.link && r.cells[f.id])
                    ? <Edited cell={r.cells[f.id]} field={f} onChange={(c) => change((x) => setCell(x, r.id, f.id, c))} onField={(p) => change((x) => setField(x, f.id, p))}
                        onPaste={(clip) => change((x) => paste(x, r.id, f.id, clip, (n) => `${t('base.column')} ${n}`))}
                        onEnter={() => { if (i === last) { focus.current = f.id; add() } else body.current?.rows[i + 1]?.querySelector<HTMLElement>(`td[data-field="${f.id}"] input`)?.focus() }} />
                    : <Shown cell={r.cells[f.id]} field={f} said={say(b, r, f)} />}
                </td>
              ))}
              {editable && <td className="base-tools"><ActionIcon variant="subtle" color="gray" size="sm" aria-label={t('base.openRow')} title={t('base.openRow')} onClick={() => open(r.id)}><IconArrowsMaximize size={13} /></ActionIcon></td>}
            </tr>
          ))}
        </tbody>
        {(editable || b.fields.some((f) => f.total)) && <tfoot><tr>{b.fields.map((f) => <td key={f.id}><TotalCell b={b} rows={now} f={f} change={change} editable={editable} /></td>)}{editable && <td className="base-tools" />}</tr></tfoot>}
      </table>
      {rows.length > shown && <UnstyledButton className="base-add" onClick={() => setShown(shown + 5 * PAGE)}>{t('base.showMore', { n: rows.length - shown })}</UnstyledButton>}
    </div>
  )
}

function Board({ b, rows, change, editable, open, add }: ViewProps) {
  const { t } = useTranslation()
  const fits = b.fields.filter((x) => x.type === 'select'), f = fits.find((x) => x.id === b.lane) ?? fits[0]
  const [full, setFull] = useState<Set<string>>(new Set())
  const carry = useCarry((row, place) => change((x) => setCell(x, row, f!.id, place || undefined)))
  if (!f) return <Missing type="select" change={change} editable={editable} />
  const known = new Set(f.options?.map((o) => o.id))
  const loose = rows.filter((r) => !known.has(String(r.cells[f.id] ?? '')))
  // the ones without a choice come first: that is where they leave from
  const columns = [...(loose.length ? [{ id: '', head: <span className="base-none">{t('base.noChoice')}</span>, rows: loose }] : []),
    ...(f.options ?? []).map((o) => ({ id: o.id, head: <Tag o={o} />, rows: rows.filter((r) => r.cells[f.id] === o.id) }))]
  return (
    <>{editable && <Splitter b={b} type="select" value={f.id} set={(lane) => change((x) => ({ ...x, lane }))} />}
    <div className="base-scroll"><div className="base-board">
      {columns.map((c) => (
        <div key={c.id} className="base-lane" data-drop={c.id}>
          <div className="base-lane-head">{c.head}<span className="base-none">{c.rows.length}</span></div>
          {c.rows.slice(0, full.has(c.id) ? undefined : 60).map((r) => <Card key={r.id} b={b} row={r} skip={f.id} carry={editable && !f.auto ? carry : undefined} open={open} />)}
          {!full.has(c.id) && c.rows.length > 60 && <UnstyledButton className="base-add" onClick={() => setFull(new Set(full).add(c.id))}>{t('base.showMore', { n: c.rows.length - 60 })}</UnstyledButton>}
          {editable && <UnstyledButton className="base-add" onClick={() => add({ [f.id]: c.id || undefined })}><IconPlus size={13} /> {t('base.newRow')}</UnstyledButton>}
        </div>
      ))}
    </div></div></>
  )
}

function Calendar({ b, rows, change, editable, open, add }: ViewProps) {
  const { t, i18n } = useTranslation()
  const fits = b.fields.filter((x) => x.type === 'date'), f = fits.find((x) => x.id === b.when) ?? fits[0]
  const of = (r: Row) => day(String((f && r.cells[f.id]) ?? ''))
  const [month, setMonth] = useState(() => {
    const now = dayjs().startOf('month'), dates = rows.map(of).filter(Boolean).sort()
    return dates.length && !dates.some((d) => dayjs(d).isSame(now, 'month')) ? dayjs(dates[dates.length - 1]).startOf('month') : now
  })
  const carry = useCarry((row, place) => change((x) => setCell(x, row, f!.id, place)))
  if (!f) return <Missing type="date" change={change} editable={editable} />
  const start = month.subtract(month.day(), 'day'), weeks = Math.ceil((month.day() + month.daysInMonth()) / 7)
  const byDay = new Map<string, Row[]>()
  for (const r of rows) { const d = of(r); byDay.set(d, [...(byDay.get(d) ?? []), r]) }
  const title = new Intl.DateTimeFormat(i18n.language, { month: 'long', year: 'numeric' }).format(month.toDate())
  const loose = byDay.get('') ?? []
  return (
    <div>
      <Group gap={4} mb={6}>
        <ActionIcon variant="subtle" color="gray" aria-label={t('base.before')} onClick={() => setMonth(month.subtract(1, 'month'))}><IconChevronLeft size={16} /></ActionIcon>
        <Text size="sm" fw={600} miw={130} ta="center">{title}</Text>
        <ActionIcon variant="subtle" color="gray" aria-label={t('base.after')} onClick={() => setMonth(month.add(1, 'month'))}><IconChevronRight size={16} /></ActionIcon>
        <Button size="compact-xs" variant="subtle" color="gray" onClick={() => setMonth(dayjs().startOf('month'))}>{t('base.today')}</Button>
        {editable && <div style={{ marginLeft: 'auto' }}><Splitter b={b} type="date" value={f.id} set={(when) => change((x) => ({ ...x, when }))} /></div>}
      </Group>
      <div className="base-scroll"><div className="base-month">
        {Array.from({ length: 7 }, (_, i) => <div key={i} className="base-weekday">{new Intl.DateTimeFormat(i18n.language, { weekday: 'short' }).format(start.add(i, 'day').toDate())}</div>)}
        {Array.from({ length: weeks * 7 }, (_, i) => {
          const d = start.add(i, 'day'), iso = d.format('YYYY-MM-DD')
          return (
            <div key={iso} className="base-day" data-drop={iso} data-out={!d.isSame(month, 'month') || undefined} data-today={d.isSame(dayjs(), 'day') || undefined}>
              <div className="base-day-head"><span>{d.date()}</span>{editable && <UnstyledButton aria-label={`${t('base.newRow')} ${iso}`} onClick={() => add({ [f.id]: iso })}><IconPlus size={12} /></UnstyledButton>}</div>
              {(byDay.get(iso) ?? []).map((r) => <Card key={r.id} b={b} row={r} skip={f.id} carry={editable ? carry : undefined} open={open} />)}
            </div>
          )
        })}
      </div></div>
      {loose.length > 0 && <><Text size="xs" c="dimmed" mt={8} mb={4}>{t('base.noDate')}</Text><div className="base-loose">{loose.map((r) => <Card key={r.id} b={b} row={r} carry={editable ? carry : undefined} open={open} />)}</div></>}
    </div>
  )
}

function Gallery({ b, rows, editable, open, add }: ViewProps) {
  const { t } = useTranslation()
  const f = b.fields.find((x) => x.type === 'image')
  const [shown, setShown] = useState(60)
  return (
    <div className="base-gallery">
      {rows.slice(0, shown).map((r) => (
        <div key={r.id} className="base-shot">
          {f && <UnstyledButton className="base-cover" aria-label={t('base.openRow')} onClick={() => open(r.id)}>{r.cells[f.id] ? <Shown cell={r.cells[f.id]} field={f} /> : <IconPhoto size={26} stroke={1.2} />}</UnstyledButton>}
          <Card b={b} row={r} open={open} />
        </div>
      ))}
      {rows.length > shown && <UnstyledButton className="base-add" onClick={() => setShown(shown + 300)}>{t('base.showMore', { n: rows.length - shown })}</UnstyledButton>}
      {editable && <UnstyledButton className="base-add" onClick={() => add()}><IconPlus size={13} /> {t('base.newRow')}</UnstyledButton>}
    </div>
  )
}

/** The view needs a column that isn't there yet. */
function Missing({ type, change, editable }: { type: 'select' | 'date'; change: Change; editable: boolean }) {
  const { t } = useTranslation()
  return (
    <Group gap="sm" p="md">
      <Text size="sm" c="dimmed">{t(`base.needs.${type}`)}</Text>
      {editable && <Button size="xs" variant="light" onClick={() => change((x) => {
        const f = fresh(t).fields.find((y) => y.type === type)!
        return { ...x, fields: [...x.fields, f] }
      })}>{t('base.create')}</Button>}
    </Group>
  )
}

const SHOW = { table: Table, board: Board, calendar: Calendar, gallery: Gallery }

/** Rows that come from the samples, the stock or the bookings of the app. */
function FeedMenu({ b, change }: { b: Data; change: Change }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const labs = useLabs()
  const [draft, setDraft] = useState<{ kind: (typeof FEEDS)[number]; lab?: number; q?: string; mine?: boolean }>({ kind: 'sample' })
  const now = b.feed ?? draft
  const set = (p: Partial<typeof draft>) => (b.feed ? change((x) => ({ ...x, feed: { ...x.feed!, ...p } })) : setDraft({ ...draft, ...p }))
  return (
    <Popover opened={open} onChange={setOpen} position="bottom-end" withinPortal trapFocus shadow="md">
      <Popover.Target><Tooltip label={t('base.feed')}><ActionIcon variant={b.feed ? 'light' : 'subtle'} color={b.feed ? undefined : 'gray'} aria-label={t('base.feed')} onClick={() => setOpen((v) => !v)}><IconPlugConnected size={16} /></ActionIcon></Tooltip></Popover.Target>
      <Popover.Dropdown w={280}>
        <Stack gap="xs">
          <Text size="xs" c="dimmed">{t(b.feed ? 'base.feedOn' : 'base.feedHelp')}</Text>
          <Select size="xs" label={t('base.feedWhat')} disabled={!!b.feed} allowDeselect={false} comboboxProps={{ withinPortal: false }} value={now.kind} onChange={(v) => v && set({ kind: v as typeof draft.kind })} data={FEEDS.map((k) => ({ value: k, label: t(`base.feeds.${k}`) }))} />
          <Select size="xs" label={t('equipment.lab')} clearable comboboxProps={{ withinPortal: false }} placeholder={t('base.allLabs')} value={now.lab ? String(now.lab) : null} onChange={(v) => set({ lab: v ? Number(v) : undefined })} data={(labs.data ?? []).map((l) => ({ value: String(l.id), label: l.name }))} />
          <TextInput size="xs" label={t('base.feedFilter')} value={now.q ?? ''} onChange={(e) => set({ q: e.currentTarget.value || undefined })} />
          {now.kind === 'booking' && <Switch size="xs" label={t('base.feedMine')} checked={!!now.mine} onChange={(e) => set({ mine: e.currentTarget.checked || undefined })} />}
          {b.feed
            ? <Button size="xs" variant="subtle" color="gray" onClick={() => { change((x) => ({ ...x, feed: undefined, fields: x.fields.map((f) => ({ ...f, auto: undefined })) })); setOpen(false) }}>{t('base.feedOff')}</Button>
            : <Button size="xs" onClick={() => { change((x) => connect(x, draft, t)); setOpen(false) }}>{t('base.feedGo')}</Button>}
        </Stack>
      </Popover.Dropdown>
    </Popover>
  )
}

/** The same base of another page, shown here as it is there now. */
export function Mirror({ page, block }: { page: number; block: string }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['entry', page], queryFn: () => api<Entry>(`/entries/${page}`), retry: false })
  if (q.isPending) return <Loader size="xs" />
  const found = q.data && basesOf((q.data.draft ?? q.data).blocks).find((x) => x.id === block)
  if (!found) return <Text size="sm" c="dimmed">{t('base.mirrorGone')}</Text>
  return <div style={{ width: '100%' }}><Base data={found.data} editable={false} onChange={() => {}} /><Anchor component={Link} to={`/notebook/entries/${page}`} size="xs" className="no-print">{t('base.mirrorEdit', { title: q.data!.title || t('nb.untitled') })}</Anchor></div>
}

/** Chooses a page and one of its bases. */
export function MirrorPicker({ onPick }: { onPick: (page: number, block: string) => void }) {
  const { t } = useTranslation()
  const [page, setPage] = useState<RefHit | null>(null)
  const q = useQuery({ queryKey: ['entry', page?.id], queryFn: () => api<Entry>(`/entries/${page!.id}`), enabled: !!page })
  const list = q.data ? basesOf((q.data.draft ?? q.data).blocks) : []
  return (
    <Stack gap={6} w="100%" maw={420}>
      <RefSelect kind="entry" label={t('base.mirrorPage')} value={page} onChange={setPage} />
      {q.data && !list.length && <Text size="sm" c="dimmed">{t('base.mirrorNone')}</Text>}
      {list.map((x) => <Button key={x.id} size="xs" variant="light" onClick={() => onPick(page!.id, x.id)}>{read(x.data)?.title || t('base.block')}</Button>)}
    </Stack>
  )
}

const basesOf = (blocks: string): { id: string; data: string }[] => {
  const walk = (l: { id: string; type: string; props?: { data?: string }; children?: never[] }[]): { id: string; data: string }[] => l.flatMap((x) => [...(x.type === 'base' && x.props?.data ? [{ id: x.id, data: x.props.data }] : []), ...walk(x.children ?? [])])
  try { return walk(JSON.parse(blocks)) } catch { return [] }
}

const readable = (expr: string) => { try { calc(expr, () => 1); return true } catch { return false } }

export default function Base({ data, editable, onChange }: { data: string; editable: boolean; onChange: (data: string) => void }) {
  const { t } = useTranslation()
  const [start] = useState(() => fresh(t))
  const stored = useMemo(() => read(data) ?? start, [data, start])
  // what comes from the app is always up to date while the page is being written, but it is only saved together with a change
  // made by a person: an open page must not make versions by itself, and an old version shows what it had
  const feed = editable ? stored.feed : undefined
  const things = useQuery({ queryKey: ['base-feed', feed?.kind, feed?.lab, feed?.q, feed?.mine], queryFn: () => fetchThings(feed!), enabled: !!feed, staleTime: 30_000, refetchInterval: 120_000 })
  const b = useMemo(() => (feed && things.data ? merge(stored, things.data, t) : stored), [stored, feed, things.data, t])
  // two changes in the same moment (a new choice and the cell that uses it) build on each other
  const latest = useRef(b)
  latest.current = b
  const asked = useRef(false) // somebody has just connected the base: what arrives is saved right away
  const change: Change = (f) => {
    const was = JSON.stringify(latest.current.feed)
    latest.current = f(latest.current)
    if (latest.current.feed && JSON.stringify(latest.current.feed) !== was) asked.current = true
    onChange(JSON.stringify(latest.current))
  }
  useEffect(() => { if (asked.current && things.data) { asked.current = false; change((x) => x) } }, [things.data]) // eslint-disable-line react-hooks/exhaustive-deps
  const [looking, setLooking] = useState<ViewKind | null>(null) // who can only read may still look at it another way
  const [row, setRow] = useState<string | null>(null)
  const [q, setQ] = useState('')
  const view = (!editable && looking) || b.view
  const rows = useMemo(() => {
    const s = q.trim().toLowerCase(), all = sorted(b)
    return s ? all.filter((r) => b.fields.some((f) => say(b, r, f).toLowerCase().includes(s))) : all
  }, [b, q])
  const add = (cells?: Record<string, Cell>) => { const [next, id] = addRow(latest.current, cells); change(() => next); if (view !== 'table') setRow(id) }
  // taking a card must not select the whole block in the editor: the next key would erase it
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = box.current!, hold = (e: MouseEvent) => { if ((e.target as Element).closest('.base-card')) e.stopPropagation() }
    el.addEventListener('mousedown', hold)
    return () => el.removeEventListener('mousedown', hold)
  }, [])
  const opened = b.rows.find((r) => r.id === row)
  const View = SHOW[view]
  return (
    <div className="base" contentEditable={false} ref={box}>
      <div className="base-bar no-print">
        {editable ? <input className="base-title" placeholder={t('base.untitled')} aria-label={t('base.untitled')} value={b.title} onChange={(e) => { const title = e.currentTarget.value; change((x) => ({ ...x, title })) }} onKeyDown={(e) => { if (e.key === 'Enter') e.preventDefault() }} /> : <span className="base-title">{b.title}</span>}
        <SegmentedControl size="xs" value={view} onChange={(v) => (editable ? change((x) => ({ ...x, view: v as ViewKind })) : setLooking(v as ViewKind))}
          data={VIEWS.map((v) => { const I = ICONS[v]; return { value: v, label: <Tooltip label={t(`base.views.${v}`)}><span className="base-view"><I size={15} aria-label={t(`base.views.${v}`)} /></span></Tooltip> } })} />
        {editable && <FeedMenu b={b} change={change} />}
        {b.rows.length > 7 && <TextInput size="xs" w={140} placeholder={t('base.find')} value={q} onChange={(e) => setQ(e.currentTarget.value)} />}
      </div>
      <View b={b} rows={rows} change={change} editable={editable} open={setRow} add={add} />
      {view === 'table' && (
        <div className="base-foot no-print">
          {editable && <UnstyledButton className="base-add" onClick={() => add()}><IconPlus size={13} /> {t('base.newRow')}</UnstyledButton>}
          <Text size="xs" c="dimmed">{t('base.rows', { count: rows.length })}</Text>
        </div>
      )}
      <Modal opened={!!opened} onClose={() => setRow(null)} title={opened ? text(opened.cells[b.fields[0].id], b.fields[0]) || t('nb.untitled') : ''} centered>
        {opened && (
          <Stack gap="xs">
            {b.fields.map((f, i) => (
              <div key={f.id} className="base-form"><Text size="sm" c="dimmed">{f.name}{f.unit && (f.type === 'number' || f.type === 'formula') ? ` (${f.unit})` : ''}</Text>
                <div>{editable && !f.auto && f.type !== 'formula' && !(f.id === b.feed?.link && opened.cells[f.id]) ? <Edited autoFocus={i === 0} cell={opened.cells[f.id]} field={f} onChange={(c) => change((x) => setCell(x, opened.id, f.id, c))} onField={(p) => change((x) => setField(x, f.id, p))} onEnter={() => setRow(null)} /> : <Shown cell={opened.cells[f.id]} field={f} said={say(b, opened, f)} />}</div></div>
            ))}
            {editable && (
              <Group justify="flex-end" gap="xs" mt="xs">
                <Button size="xs" variant="subtle" color="gray" leftSection={<IconCopy size={14} />} onClick={() => { const [next, id] = addRow(latest.current, { ...opened.cells }); change(() => next); setRow(id) }}>{t('base.duplicate')}</Button>
                <Button size="xs" variant="subtle" color="red" leftSection={<IconTrash size={14} />} onClick={() => { setRow(null); change((x) => forget(x, opened.id)) }}>{t('base.remove')}</Button>
              </Group>
            )}
          </Stack>
        )}
      </Modal>
    </div>
  )
}
