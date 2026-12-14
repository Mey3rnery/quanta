// A small database inside a page: typed columns and rows, seen as a table, a board, a calendar or cards. No React here.
// It is stored whole in the block, so it is as private, as versioned and as signed as the rest of the page.
import dayjs from 'dayjs'
import i18next from 'i18next'
import { calc, measure, type Measure, showMeasure, spread } from './formula'

export const TYPES = ['text', 'number', 'select', 'date', 'check', 'link', 'image', 'formula'] as const
export type FieldType = (typeof TYPES)[number]
export const VIEWS = ['table', 'board', 'calendar', 'gallery'] as const
export type ViewKind = (typeof VIEWS)[number]
export const COLORS = ['gray', 'blue', 'green', 'yellow', 'red', 'violet', 'orange', 'teal', 'pink'] as const

export interface Option { id: string; name: string; color: string }
/** the first field is the name of the row: it titles the cards */
export interface Field { id: string; name: string; type: FieldType; unit?: string; options?: Option[]; /** formula: `[Mass] / [Volume]` */ expr?: string; total?: Total; /** filled by the app (feed.ts) with this piece of what the row links to */ auto?: string }
export const TOTALS = ['sum', 'mean', 'sd', 'min', 'max', 'count'] as const
export type Total = (typeof TOTALS)[number]
export interface LinkCell { kind: string; id: number; label: string }
/** Numbers and dates are kept as typed (or as `2026-12-31`), so changing the type of a column never loses anything. A choice keeps the option's id. */
export type Cell = string | boolean | LinkCell | undefined
export interface Row { id: string; cells: Record<string, Cell> }
export interface Base { title: string; fields: Field[]; rows: Row[]; view: ViewKind; sort?: { field: string; desc: boolean }
  /** columns that split the board and the calendar; the first one that fits when there is none */ lane?: string; when?: string
  /** rows that come from the app (feed.ts); `gone`: the ones somebody deleted here */ feed?: Feed }
export interface Feed { kind: 'sample' | 'stock' | 'booking'; lab?: number; q?: string; mine?: boolean; link: string; gone?: string[] }

export const newId = () => Math.random().toString(36).slice(2, 8)
export const isLink = (c: Cell): c is LinkCell => typeof c === 'object'

export function fresh(t: (k: string) => string): Base {
  const options = (['todo', 'doing', 'done'] as const).map((k, i) => ({ id: newId(), name: t(`base.start.${k}`), color: ['gray', 'blue', 'green'][i] }))
  return {
    title: '', view: 'table', rows: Array.from({ length: 3 }, () => ({ id: newId(), cells: {} })),
    fields: [{ id: newId(), name: t('base.start.name'), type: 'text' }, { id: newId(), name: t('base.start.status'), type: 'select', options }, { id: newId(), name: t('base.start.date'), type: 'date' }],
  }
}

export function read(data: string): Base | null {
  try {
    const b = JSON.parse(data) as Base
    return Array.isArray(b.fields) && b.fields.length && Array.isArray(b.rows) ? b : null
  } catch { return null }
}

/** "1,5e-3", "1.234,5" or "1.5" → number; NaN when it isn't one */
export const num = (text: string): number => measure(text).v

const DATES = [/^(\d{4})-(\d{1,2})-(\d{1,2})/, /^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$/]
/** `2026-12-31` or `31/12/2026` → `2026-12-31`, or '' */
export function day(text: string): string {
  const a = DATES[0].exec(text.trim()), b = DATES[1].exec(text.trim())
  const [y, m, d] = a ? [a[1], a[2], a[3]] : b ? [b[3], b[2], b[1]] : ['', '', '']
  const iso = `${y}-${m.padStart(2, '0')}-${d.padStart(2, '0')}`
  return y && dayjs(iso).format('YYYY-MM-DD') === iso ? iso : ''
}

/** The number in a cell. Dates count in days, so one date minus another is how long it took. */
export function value(b: Base, r: Row, f: Field, depth = 0, /** tries another number in one column */ as?: { id: string; v: number }): number {
  if (as?.id === f.id) return as.v
  const c = r.cells[f.id]
  if (f.type === 'formula') {
    if (depth > 20) return NaN // a formula that uses itself
    try { return calc(f.expr ?? '', (name) => { const g = b.fields.find((x) => x.name.trim().toLowerCase() === name.toLowerCase()); return g ? value(b, r, g, depth + 1, as) : NaN }) } catch { return NaN }
  }
  if (f.type === 'check') return c === true ? 1 : 0
  if (f.type === 'date') { const d = day(String(c ?? '')); return d ? Math.round(Date.parse(d) / 864e5) : NaN }
  return isLink(c) || typeof c === 'boolean' ? NaN : num(text(c, f))
}

/** The value and its uncertainty. Each measured column is moved by its own error and everything is calculated again, so a column
 *  used twice (even through another formula) counts as the same measurement, not as two. */
export function result(b: Base, r: Row, f: Field): Measure {
  const v = value(b, r, f)
  if (f.type !== 'formula') return { v, e: f.type === 'number' && !isLink(r.cells[f.id]) ? measure(text(r.cells[f.id], f)).e : 0 }
  const parts = b.fields.filter((g) => g.type === 'number').map((g) => ({ id: g.id, ...measure(text(r.cells[g.id], g)) })).filter((m) => m.e > 0)
  return { v, e: Math.hypot(...parts.map((m) => spread((x) => value(b, r, f, 0, { id: m.id, v: x }), m))) }
}

export function total(b: Base, rows: Row[], f: Field): string {
  if (!f.total) return ''
  if (f.total === 'count') return String(rows.filter((r) => (f.type === 'check' ? r.cells[f.id] === true : say(b, r, f) !== '')).length)
  const all = rows.map((r) => result(b, r, f)).filter((m) => Number.isFinite(m.v)), v = all.map((m) => m.v), n = v.length, sum = v.reduce((a, x) => a + x, 0), mean = sum / n
  if (!n) return ''
  const out = { sum, mean, min: v.reduce((a, x) => Math.min(a, x), Infinity), max: v.reduce((a, x) => Math.max(a, x), -Infinity), sd: Math.sqrt(v.reduce((a, x) => a + (x - mean) ** 2, 0) / (n - 1)) }[f.total]
  const e = f.total === 'sum' || f.total === 'mean' ? Math.hypot(...all.map((m) => m.e)) / (f.total === 'mean' ? n : 1) : 0
  return showMeasure({ v: out, e }, i18next.language)
}

/** What a cell says, whatever the column. */
export const say = (b: Base, r: Row, f: Field) => (f.type === 'formula' ? showMeasure(result(b, r, f), i18next.language) : text(r.cells[f.id], f))

/** A column with a new name keeps its place in the formulas. */
export function rename(b: Base, id: string, name: string): Base {
  const old = b.fields.find((f) => f.id === id)!.name.trim().toLowerCase()
  const fix = (e: string) => e.replace(/\[([^\]]*)\]/g, (m, n: string) => (old && n.trim().toLowerCase() === old ? `[${name.replace(/[[\]]/g, '')}]` : m))
  return { ...b, fields: b.fields.map((f) => (f.id === id ? { ...f, name: name.replace(/[[\]]/g, '') } : f.expr ? { ...f, expr: fix(f.expr) } : f)) }
}

/** What a cell says, as plain text. */
export function text(c: Cell, f: Field): string {
  if (c === undefined || c === '') return ''
  if (typeof c === 'boolean') return c ? 'x' : ''
  if (isLink(c)) return c.label
  if (f.type === 'select') return f.options?.find((o) => o.id === c)?.name ?? ''
  if (f.type === 'date') { const d = day(c); return d ? d.split('-').reverse().join('/') : c }
  return c
}

const YES = /^(x|sim|s|yes|y|true|1|ok|✓|☑)$/i
/** Plain text (typed, pasted, or from a column of another type) → cell. A choice that doesn't exist yet is created in `f`. */
export function parse(s: string, f: Field): Cell {
  const v = s.trim()
  if (f.type === 'check') return YES.test(v)
  if (!v) return undefined
  if (f.type === 'date') return day(v) || v
  if (f.type !== 'select') return f.type === 'text' ? s : v
  f.options ??= []
  let o = f.options.find((x) => x.name.toLowerCase() === v.toLowerCase())
  if (!o) { o = { id: newId(), name: v, color: COLORS[f.options.length % COLORS.length] }; f.options.push(o) }
  return o.id
}

const copy = (f: Field): Field => ({ ...f, options: f.options?.map((o) => ({ ...o })) })
export const setCell = (b: Base, row: string, field: string, c: Cell): Base => ({ ...b, rows: b.rows.map((r) => (r.id === row ? { ...r, cells: { ...r.cells, [field]: c } } : r)) })
export const setField = (b: Base, id: string, p: Partial<Field>): Base => ({ ...b, fields: b.fields.map((f) => (f.id === id ? { ...f, ...p } : f)) })
export const addRow = (b: Base, cells: Record<string, Cell> = {}): [Base, string] => { const id = newId(); return [{ ...b, rows: [...b.rows, { id, cells }] }, id] }

export function setType(b: Base, id: string, type: FieldType): Base {
  const from = b.fields.find((f) => f.id === id)!, to = copy({ ...from, type })
  const keeps = (c: Cell) => (isLink(c) && (type === 'link' || type === 'text')) || (type === 'link' && c === undefined)
  if (type === 'formula') return { ...b, fields: b.fields.map((f) => (f.id === id ? { ...to, expr: to.expr ?? '' } : f)) } // the cells stay there, in case it is undone
  const rows = b.rows.map((r) => (keeps(r.cells[id]) ? r : { ...r, cells: { ...r.cells, [id]: parse(from.type === 'formula' ? say(b, r, from) : text(r.cells[id], from), to) } }))
  return { ...b, rows, fields: b.fields.map((f) => (f.id === id ? to : f)) }
}

/** Cells copied from a spreadsheet, written from this cell on; missing rows and columns are added. */
export function paste(b: Base, row: string, field: string, clip: string, name: (n: number) => string): Base {
  const lines = clip.replace(/\r/g, '').replace(/\n$/, '').split('\n').map((l) => l.split('\t'))
  const fields = b.fields.map(copy), x0 = fields.findIndex((f) => f.id === field)
  const wide = Math.max(...lines.map((l) => l.length))
  while (fields.length < x0 + wide) fields.push({ id: newId(), name: name(fields.length + 1), type: 'text' })
  const shown = sorted(b), from = shown.findIndex((r) => r.id === row)
  const at = new Map(lines.map((l, i) => [shown[from + i]?.id ?? newId(), l]))
  const write = (r: Row, l: string[]): Row => ({ ...r, cells: { ...r.cells, ...Object.fromEntries(l.map((s, i) => [fields[x0 + i].id, parse(s, fields[x0 + i])])) } })
  const rows = b.rows.map((r) => { const l = at.get(r.id); at.delete(r.id); return l ? write(r, l) : r })
  return { ...b, fields, rows: [...rows, ...[...at].map(([id, l]) => write({ id, cells: {} }, l))] }
}

export function sorted(b: Base): Row[] {
  const f = b.sort && b.fields.find((x) => x.id === b.sort!.field)
  if (!f) return b.rows
  const key = (r: Row): string | number => {
    const c = r.cells[f.id]
    if (f.type === 'number' || f.type === 'formula') return value(b, r, f)
    if (f.type === 'date') return day(String(c ?? ''))
    if (f.type === 'select') return f.options?.findIndex((o) => o.id === c) ?? -1
    return text(c, f)
  }
  const empty = (k: string | number) => k === '' || k === -1 || Number.isNaN(k)
  const dir = b.sort!.desc ? -1 : 1
  return b.rows.map((r) => ({ r, k: key(r) })).sort((a, c) => {
    if (empty(a.k) || empty(c.k)) return Number(empty(a.k)) - Number(empty(c.k)) // empty ones always at the end
    return dir * (typeof a.k === 'number' ? a.k - (c.k as number) : a.k.localeCompare(String(c.k), undefined, { numeric: true, sensitivity: 'base' }))
  }).map((x) => x.r)
}
