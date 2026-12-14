// The plan of a project as the server sends it, and the small conversions the screens share. No React here.
export interface Person { id: number; name: string; username: string }
export type Status = 'todo' | 'doing' | 'review' | 'done'
export type Kind = 'task' | 'milestone' | 'phase'
export type LinkKind = 'FS' | 'SS' | 'FF' | 'SF'
export const STATUSES: Status[] = ['todo', 'doing', 'review', 'done']
export const STATUS_COLOR: Record<Status, string> = { todo: 'gray', doing: 'blue', review: 'violet', done: 'teal' }

export interface Calc { start: string | null; end: string | null; es?: number; ef?: number; ls?: number; lf?: number; slack?: number; free?: number; critical: boolean; progress: number }
export interface Task {
  id: number; project_id: number | null; mentorship_id: number | null; meeting_id: number | null; parent_id: number | null; kind: Kind; title: string; notes: string
  status: Status; priority: number; progress: number; due: string | null; checklist: { text: string; done: boolean }[]
  days: number; best: number | null; worst: number | null; not_before: string | null; started: string | null; finished: string | null
  cost: number | null; color: string; x: number | null; y: number | null; custom: Record<string, string | number | null>
  people: Person[]; pages: { id: number; title: string }[]; hidden_pages: number; created_at: string
  calc?: Calc | null; base?: [string, string] | null
  /** only in the lists of tasks */
  until?: string | null; late?: boolean; project?: { id: number; name: string } | null
}
export interface Link { id: number; before_id: number; after_id: number; kind: LinkKind; lag: number }
export interface Member extends Person { role: 'lead' | 'member' | 'viewer' }
export interface Project {
  id: number; page_id: number; name: string; icon: string; goal: string; status: 'active' | 'paused' | 'done'; start: string; due: string | null; end: string | null
  lab: { id: number; code: string } | null; team: Member[]; owner: Person; can_edit: boolean; can_lead: boolean
  total: number; done: number; late: number; progress: number; next: { date: string; title: string } | null
  pages?: { id: number; title: string; icon: string; author: string; updated_at: string }[]
}
export interface Field { id: string; name: string; type: 'text' | 'number' | 'select' | 'date'; options: string[] }

/** How the plan looks; saved with the project, so the whole team sees the same. */
export interface Look {
  box: 'classic' | 'card' | 'compact'
  shows: string[]
  values: 'dates' | 'days'
  color: 'status' | 'person' | 'phase' | 'own' | 'none'
  critical: string
  dir: 'LR' | 'TB'
  line: 'curve' | 'step' | 'straight'
  gap: 'tight' | 'normal' | 'wide'
  grid: boolean
  phases: boolean
  columns: string[]
}
export const LOOK: Look = { box: 'classic', shows: ['people', 'progress'], values: 'dates', color: 'status', critical: '#e03131', dir: 'LR', line: 'curve', gap: 'normal', grid: true, phases: true,
  columns: ['days', 'after', 'people', 'start', 'end', 'slack', 'progress'] }
export const SHOWS = ['people', 'progress', 'estimates', 'cost', 'pages', 'chance'] as const
export const COLUMNS = ['days', 'after', 'people', 'start', 'end', 'slack', 'free', 'progress', 'status', 'cost', 'pages'] as const
export interface Settings { weekdays: number[]; holidays: string[]; push: boolean; agenda: boolean; fields: Field[]; look: Partial<Look> }
export interface Plan {
  project: Project; settings: Settings; today: string; tasks: Task[]; links: Link[]; length: number; end: string | null; sd: number; cost: number
  baseline: { at: string; end: string } | null; task_id?: number
}
export interface Simulation { n: number; mean: number; sd: number; often: Record<string, number>; p50: string; p80: string; p95: string; by_day: { date: string; share: number }[]; chance?: number }

export const lookOf = (s: Settings): Look => ({ ...LOOK, ...s.look })

/** Tasks in reading order, with the depth of each; the ones inside a folded phase are left out. */
export function outline(tasks: Task[], folded: Set<number> = new Set()): { task: Task; depth: number }[] {
  const ids = new Set(tasks.map((t) => t.id)), kids = new Map<number | null, Task[]>()
  for (const t of tasks) {
    const up = t.parent_id !== null && ids.has(t.parent_id) ? t.parent_id : null
    kids.set(up, [...(kids.get(up) ?? []), t])
  }
  const out: { task: Task; depth: number }[] = []
  const walk = (up: number | null, depth: number) => kids.get(up)?.forEach((task) => { out.push({ task, depth }); if (!folded.has(task.id)) walk(task.id, depth + 1) })
  walk(null, 0)
  return out
}

/** The numbers people use to say "depends on 2 and 3": the line of each task in the full outline. */
export const numbers = (tasks: Task[]) => new Map(outline(tasks).map((r, i) => [r.task.id, i + 1]))

// ---------------------------------------------------------------- durations

const UNITS: [RegExp, (perWeek: number) => number][] = [
  [/^(h|hs|hora|horas|hour|hours)$/, () => 1 / 8], [/^(d|dia|dias|day|days)?$/, () => 1], [/^(s|w|sem|semana|semanas|week|weeks|wk)$/, (w) => w],
  [/^(m|mes|meses|month|months|mo)$/, (w) => (w * 52) / 12], [/^(a|y|ano|anos|year|years)$/, (w) => w * 52],
]

/** "5", "2 sem", "1,5 mês", "4h" in working days; null when it doesn't make sense. */
export function parseDays(text: string, perWeek = 5): number | null {
  const m = text.trim().toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').match(/^(\d+(?:[.,]\d+)?)\s*([a-z]*)\.?$/)
  if (!m) return null
  const unit = UNITS.find(([re]) => re.test(m[2]))
  return unit ? Math.round(Number(m[1].replace(',', '.')) * unit[1](perWeek) * 1000) / 1000 : null
}

/** One value, or the three PERT estimates: "3/5/10" (best / most likely / worst). */
export function parseEstimate(text: string, perWeek = 5): { days: number; best: number | null; worst: number | null } | null {
  const parts = text.split(/[/;|]|\s-\s|(?<=\d)-(?=\d)/).map((p) => p.trim()).filter(Boolean)
  if (parts.length !== 1 && parts.length !== 3) return null
  // "2/3/5 sem": the unit at the end is for all
  const unit = parts[parts.length - 1].match(/[a-zA-Zê]+\.?$/)?.[0] ?? ''
  const v = parts.map((p) => parseDays(/[a-zA-Z]/.test(p) ? p : `${p} ${unit}`, perWeek))
  if (v.some((x) => x === null)) return null
  const [a, m, b] = v as number[]
  return v.length === 1 ? { days: a, best: null, worst: null } : a <= m && m <= b ? { days: m, best: a, worst: b } : null
}

export const short = (n: number | null | undefined, lang = 'pt-BR') => (n === null || n === undefined ? '' : n.toLocaleString(lang, { maximumFractionDigits: 1 }))
export const estimate = (t: Pick<Task, 'days' | 'best' | 'worst'>, lang?: string) => (t.best !== null && t.worst !== null ? `${short(t.best, lang)}/${short(t.days, lang)}/${short(t.worst, lang)}` : short(t.days, lang))

// ---------------------------------------------------------------- "depends on" as text

const PT: Record<string, LinkKind> = { TI: 'FS', II: 'SS', TT: 'FF', IT: 'SF' }
/** How people write the kind of a link: English FS/SS/FF/SF, Portuguese TI/II/TT/IT (término, início). */
export const kindName = (k: LinkKind, pt: boolean) => (pt ? Object.keys(PT).find((x) => PT[x] === k)! : k)

export function depText(task: Task, links: Link[], nums: Map<number, number>, pt: boolean, lang?: string) {
  return links.filter((l) => l.after_id === task.id && nums.has(l.before_id)).sort((a, b) => nums.get(a.before_id)! - nums.get(b.before_id)!)
    .map((l) => `${nums.get(l.before_id)}${l.kind !== 'FS' || l.lag ? ` ${kindName(l.kind, pt)}${l.lag ? (l.lag > 0 ? '+' : '') + short(l.lag, lang) : ''}` : ''}`).join('; ')
}

/** "2; 3 II+2" back into links; null when something can't be read. */
export function parseDeps(text: string, byNumber: Map<number, number>): { before_id: number; kind: LinkKind; lag: number }[] | null {
  const out: { before_id: number; kind: LinkKind; lag: number }[] = []
  for (const part of text.split(/[;\n]|,\s+|(?<![+-]\s*\d+),/).map((p) => p.trim()).filter(Boolean)) {
    const m = part.toUpperCase().match(/^(\d+)\s*(FS|SS|FF|SF|TI|II|TT|IT)?\s*([+-]\s*\d+(?:[.,]\d+)?)?$/)
    const id = m && byNumber.get(Number(m[1]))
    if (!m || !id) return null
    out.push({ before_id: id, kind: PT[m[2]] ?? (m[2] as LinkKind) ?? 'FS', lag: m[3] ? Number(m[3].replace(/\s/g, '').replace(',', '.')) : 0 })
  }
  return out
}

// ---------------------------------------------------------------- a pasted table

export interface Row { key: string; title: string; kind?: Kind; phase?: string; days?: number; best?: number | null; worst?: number | null; after?: string[] }
export interface Pasted { rows: Row[]; bad: { line: number; text: string }[] }

/** Lines copied from a spreadsheet, or the classic textbook table: code, activity, duration(s), predecessors, phase. */
export function readTable(text: string, perWeek = 5): Pasted {
  const lines = text.split(/\r?\n/).map((l) => l.trimEnd()).filter((l) => l.trim())
  const sep = ['\t', ';', '|'].find((s) => lines.some((l) => l.includes(s))) ?? ','
  const cells = lines.map((l) => l.split(sep).map((c) => c.trim()))
  if (cells.length && cells[0].length > 1 && !cells[0].some((c, i) => i > 0 && parseEstimate(c, perWeek))) cells.shift() // titles of the columns
  const rows: Row[] = [], bad: Pasted['bad'] = [], phases = new Map<string, string>()
  const width = Math.max(0, ...cells.map((c) => c.length))
  cells.forEach((c, n) => {
    // three numeric columns in a row = the three estimates
    const three = width >= 6 && [2, 3, 4].every((i) => parseDays(c[i] ?? '', perWeek) !== null)
    const est = three ? (([a, m, b]) => (a <= m && m <= b ? { best: a, days: m, worst: b } : null))([2, 3, 4].map((i) => parseDays(c[i], perWeek)!)) : parseEstimate(c[2] ?? '', perWeek)
    const [key, title] = c, rest = c.slice(three ? 5 : 3)
    if (!key || !title || !est) return bad.push({ line: n + 1, text: c.join(' · ') })
    const none = /^[-–—]*$/
    const phase = rest[1]?.trim() ?? ''
    if (phase && !phases.has(phase)) { phases.set(phase, `F${phases.size + 1}·${phase}`.slice(0, 40)); rows.push({ key: phases.get(phase)!, title: phase, kind: 'phase' }) }
    rows.push({ key, title, kind: est.days === 0 ? 'milestone' : 'task', ...est, phase: phase ? phases.get(phase) : '',
      after: none.test(rest[0] ?? '') ? [] : rest[0].split(/[;,/\s]+(?=[^\s+-])(?!(?:FS|SS|FF|SF|TI|II|TT|IT)\b)/i).map((x) => x.trim()).filter(Boolean) })
  })
  return { rows, bad }
}

/** Colors for people and phases: far apart from each other and from the red of the critical path. */
export const PALETTE = ['#3b5bdb', '#0c8599', '#e67700', '#7048e8', '#2b8a3e', '#c2255c', '#1971c2', '#846358', '#5c940d', '#9c36b5']
export const MANTINE: Record<string, string> = { gray: '#868e96', blue: '#228be6', violet: '#7950f2', teal: '#12b886', indigo: '#4c6ef5', cyan: '#15aabf', green: '#40c057', yellow: '#fab005', orange: '#fd7e14', pink: '#e64980', grape: '#be4bdb' }

export function colorOf(t: Task, look: Look, tasks: Task[]): string | null {
  if (t.color) return MANTINE[t.color] ?? t.color
  if (look.color === 'status') return MANTINE[STATUS_COLOR[t.status]]
  if (look.color === 'person') return t.people[0] ? PALETTE[t.people[0].id % PALETTE.length] : MANTINE.gray
  if (look.color === 'phase') {
    const phases = tasks.filter((x) => x.kind === 'phase'), i = phases.findIndex((x) => x.id === (t.kind === 'phase' ? t.id : t.parent_id))
    return i < 0 ? MANTINE.gray : PALETTE[i % PALETTE.length]
  }
  return null
}
