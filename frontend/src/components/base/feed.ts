// Rows that come from the app itself: samples, stock or bookings. New ones arrive by themselves, and the columns marked
// `auto` follow the app; everything else in the row belongs to whoever writes the page.
import { api, qs } from '../../api'
import { type Base, type Cell, COLORS, type Feed, type Field, type FieldType, isLink, type LinkCell, newId, parse, type Row } from './model'

interface Thing { link: LinkCell; cells: Record<string, string> }
type Auto = [key: string, type: FieldType]
const COLUMNS: Record<Feed['kind'], Auto[]> = {
  sample: [['code', 'text'], ['step', 'text'], ['date', 'date'], ['place', 'text'], ['owner', 'text']],
  stock: [['code', 'text'], ['kind', 'select'], ['amount', 'number'], ['unit', 'text'], ['expiry', 'date'], ['place', 'text']],
  booking: [['equipment', 'text'], ['date', 'date'], ['time', 'text'], ['person', 'text'], ['status', 'select']],
}
export const FEEDS = Object.keys(COLUMNS) as Feed['kind'][]

interface Item { id: number; kind: string; name: string; code: string; quantity: number; unit: string; expiry_date: string | null; location: string; owner: { name: string } | null; extra: { step?: string; step_date?: string } }
interface Booking { id: number; equipment_name: string; user: { name: string }; start: string; end: string; status: string }
const pad = (n: number) => String(n).padStart(2, '0')
const local = (s: string) => { const d = new Date(s); return [`${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`, `${pad(d.getHours())}:${pad(d.getMinutes())}`] }

export async function fetchThings(f: Feed): Promise<Thing[]> {
  if (f.kind === 'booking') {
    const start = new Date(Date.now() - 30 * 864e5).toISOString()
    const list = await api<Booking[]>('/bookings' + qs({ lab_id: f.lab, start, mine: f.mine ? 'true' : undefined, status: 'pending,approved' }))
    const s = f.q?.trim().toLowerCase()
    return list.filter((b) => !s || b.equipment_name.toLowerCase().includes(s)).map((b) => {
      const [date, from] = local(b.start), [, to] = local(b.end)
      return { link: { kind: 'booking', id: b.id, label: `${b.equipment_name} ${date.split('-').reverse().slice(0, 2).join('/')} ${from}` }, cells: { equipment: b.equipment_name, date, time: `${from}–${to}`, person: b.user.name, status: b.status } }
    })
  }
  const list = await api<Item[]>('/inventory/items' + qs({ lab_id: f.lab, q: f.q, kind: f.kind === 'sample' ? 'sample' : undefined }))
  return list.filter((i) => f.kind === 'sample' || i.kind !== 'sample').map((i) => ({
    link: { kind: 'item', id: i.id, label: i.name },
    cells: { code: i.code, step: i.extra.step ?? '', date: i.extra.step_date ?? '', place: i.location, owner: i.owner?.name ?? '', kind: i.kind, amount: String(i.quantity), unit: i.unit, expiry: i.expiry_date ?? '' },
  }))
}

const keyOf = (c: LinkCell) => `${c.kind}${c.id}`

/** Connects the base: the first column becomes the link, if it has nothing written yet, and the columns of the app are added. */
export function connect(b: Base, feed: Omit<Feed, 'link'>, t: (k: string) => string): Base {
  const clean = b.rows.every((r) => Object.values(r.cells).every((c) => !c))
  const link: Field = clean ? { ...b.fields[0], type: 'link' } : { id: newId(), name: t(`base.feeds.${feed.kind}`), type: 'link' }
  const auto = COLUMNS[feed.kind].map(([key, type]): Field => ({ id: newId(), name: t(`base.auto.${key}`), type, auto: key, ...(type === 'select' ? { options: [] } : {}) }))
  const kept = clean ? b.fields.slice(1) : b.fields
  return { ...b, feed: { ...feed, link: link.id }, rows: clean ? [] : b.rows, fields: clean ? [link, ...auto, ...kept.filter((f) => f.type !== 'date')] : [...kept, link, ...auto] }
}

/** The base with what is in the app now; the same object when nothing changed. */
export function merge(b: Base, things: Thing[], t: (k: string) => string): Base {
  const { feed } = b
  if (!feed) return b
  const fields = b.fields.map((f) => ({ ...f, options: f.options?.map((o) => ({ ...o })) })), auto = fields.filter((f) => f.auto)
  const by = new Map(things.map((x) => [keyOf(x.link), x])), gone = new Set(feed.gone)
  const fill = (r: Row, x: Thing): Row => {
    const cells: Record<string, Cell> = { ...r.cells, [feed.link]: x.link }
    for (const f of auto) {
      const s = x.cells[f.auto!] ?? ''
      if (f.type !== 'select' || !s) { cells[f.id] = parse(s, f); continue }
      // the choice is known by the app's own word, so people using other languages see the same one
      f.options ??= []
      if (!f.options.some((o) => o.id === s)) f.options.push({ id: s, name: t(f.auto === 'kind' ? `inventory.kinds.${s}` : `bookings.statuses.${s}`), color: COLORS[f.options.length % COLORS.length] })
      cells[f.id] = s
    }
    return { ...r, cells }
  }
  const rows = b.rows.map((r) => { const c = r.cells[feed.link], x = isLink(c) && by.get(keyOf(c)); if (!x) return r; by.delete(keyOf(x.link)); return fill(r, x) })
  for (const [k, x] of by) if (!gone.has(k)) rows.push(fill({ id: `app-${k}`, cells: {} }, x)) // always the same id: the rows are only saved when somebody changes something
  const next = { ...b, fields, rows }
  return JSON.stringify([fields, rows]) === JSON.stringify([b.fields, b.rows]) ? b : next
}

/** A row deleted here doesn't come back by itself. */
export function forget(b: Base, id: string): Base {
  const c = b.feed && b.rows.find((r) => r.id === id)?.cells[b.feed.link]
  return { ...b, rows: b.rows.filter((r) => r.id !== id), ...(b.feed && isLink(c) ? { feed: { ...b.feed, gone: [...(b.feed.gone ?? []), keyOf(c as LinkCell)] } } : {}) }
}
