// The notebook without the hub. While it is away, `api()` asks here: pages come from the copies on this device, and what is written
// waits in a list, one line per page. A page or file made here has a provisional number (negative) until the hub gives the real
// one; from then on every request that still says the provisional one is translated. sync.ts sends the list when the hub is back.
import { store } from './store'
import type { Entry, EntrySummary, User } from '../api'
import type { Tree } from '../pages/notebook/tree'

export interface Waiting {
  id: number
  at: number
  /** made here: where it goes */
  create?: { parent_id: number | null; scope: 'private' | 'server'; key: string }
  text?: { title: string; blocks: string; body: string; base_revision: number }
  tags?: string[]
  look?: { icon: string; cover: string }
}
export interface WaitingFile { id: number; url: string; name: string; type: string; blob: Blob }
interface Request { method: string; json?: unknown; body?: BodyInit }

export const FILES = 'quanta-files' // the browser's cache that the service worker answers from (public/sw.js)
const PROVISIONAL = /-\d{16}(?!\d)/g, FILE = /\/api\/notebook-files\/(-\d{16})\/0{16}\/[\w.]+/g

let away = false, user = 0
/** provisional number -> the real one, or the real address of a file */
let names: Record<string, string> = {}
const listeners = new Set<() => void>()
const tell = () => listeners.forEach((f) => f())

export const offline = {
  subscribe: (f: () => void) => { listeners.add(f); return () => { listeners.delete(f) } },
  away: () => away,
  user: () => user,
}
export function setAway(v: boolean) { if (away !== v) { away = v; tell() } }

const page = (id: number | string) => `${user}:page:${id}`, sign = (id: number | string) => `${user}:sign:${id}`
/** One change at a time to what waits: two at once would each keep only its own. */
let line: Promise<unknown> = Promise.resolve()
export function turn<T>(job: () => Promise<T>): Promise<T> { const next = line.then(job, job); line = next.catch(() => {}); return next }
/** A request about the notebook waits for what was written here before to be sent: otherwise an old page would come back. */
let gate: Promise<unknown> | null = null
export const gateWhile = (p: Promise<unknown>) => { gate = p; p.finally(() => { if (gate === p) gate = null }).catch(() => {}) }
export const pass = (path: string) => (gate && /^\/(entries|notebook\/tree)/.test(path) ? gate.catch(() => {}) : undefined)
/** Sent pages: which revision the text written on top of `from` is now on top of. */
const moved = new Map<number, { from: number; to: number }>()
export const movedOn = (id: number, from: number, to: number) => moved.set(id, { from, to })

const newId = () => -(Date.now() * 1000 + Math.floor(Math.random() * 1000))

// ---------------------------------------------------------------- who is using it

/** Copies belong to one person: somebody else in the same place starts with none. What waits to be sent stays, for its owner. */
export async function setUser(me: User | null) {
  const old = (await store.get<User>('kept', 'me'))?.id
  if (old && old !== me?.id) { await store.clean(`${old}:`); await caches?.delete(FILES).catch(() => {}); await filesBack(me?.id ?? 0) }
  user = me?.id ?? 0
  if (me) { await store.put('kept', 'me', me).catch(() => {}); names = (await store.get<typeof names>('waiting', `${user}:names`)) ?? {}; await collect().catch(() => {}) } else await store.drop('kept', 'me').catch(() => {})
}
/** The pictures not sent yet are in the list too: back to the cache for the person who is in. */
async function filesBack(id: number) { for (const f of await store.all<WaitingFile>('waiting', `${id}:file:`)) await show(f) }
const show = async (f: WaitingFile) => (await caches.open(FILES)).put(f.url, new Response(f.blob, { headers: { 'Content-Type': f.type } }))

// ---------------------------------------------------------------- provisional numbers

export const translate = (text: string) => (names && /-\d{16}/.test(text)
  ? text.replace(FILE, (all, id: string) => names[id] ?? all).replace(PROVISIONAL, (id) => (names[id]?.startsWith('/') ? id : names[id] ?? id)) : text)
export const isProvisional = (text: string) => /-\d{16}/.test(text)
export const realId = (id: number) => (id < 0 && names[id] ? Number(names[id]) : id)
export async function learn(id: number, real: string) { names = { ...names, [id]: real }; await store.put('waiting', `${user}:names`, names) }

// ---------------------------------------------------------------- the copies

export const waiting = async () => (await store.all<Waiting>('waiting', `${user}:page:`)).sort((a, b) => a.at - b.at)
export const waitingFiles = () => store.all<WaitingFile>('waiting', `${user}:file:`)
export const waitingFor = (id: number) => store.get<Waiting>('waiting', page(id))
export const keepWaiting = async (w: Waiting) => { await store.put('waiting', page(w.id), w); tell() }
export const waitingCount = async () => (await waiting()).length
export const sent = async (key: 'page' | 'file', id: number) => { await store.drop('waiting', `${user}:${key}:${id}`); tell() }
export const copies = () => store.all<Entry>('kept', `${user}:page:`)
export const copy = (id: number) => store.get<Entry>('kept', page(id))
export const keepCopy = (e: Entry): Promise<void> => store.put('kept', page(e.id), e).catch(() => {})
export const keepSignatures = (id: number, s: unknown): Promise<void> => store.put('kept', sign(id), s).catch(() => {})
export const dropCopy = async (id: number) => { await store.drop('kept', page(id)).catch(() => {}); await store.drop('kept', sign(id)).catch(() => {}) }

/** An answer that came from the hub: worth keeping? */
export async function heard(path: string, method: string, said: unknown) {
  if (['/auth/me', '/auth/login', '/hub/join'].includes(path)) return (said as User | null)?.username || said === null ? setUser(said as User | null) : undefined
  if (path === '/auth/logout') return setUser(null)
  if (!user) return
  const m = path.match(/^\/entries\/(\d+)(\/signatures)?$/)
  if (m?.[2] && method === 'GET') return keepSignatures(Number(m[1]), said)
  if (m && (method === 'GET' || method === 'PUT') && !(await waitingFor(Number(m[1])))) return keepCopy(said as Entry)
  if (method === 'GET' && (path === '/notebook/tree' || path === '/entry-templates')) await store.put('kept', `${user}:${path}`, said).catch(() => {})
}

// ---------------------------------------------------------------- answering in place of the hub

const summary = ({ body, blocks: _b, html: _h, attachments: _a, draft: _d, ...e }: Entry): EntrySummary => ({ ...e, snippet: body.slice(0, 160) })
const plain = (s: string) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()

async function tree(change?: (t: Tree) => void): Promise<Tree> {
  const key = `${user}:/notebook/tree`
  const t = (await store.get<Tree>('kept', key)) ?? { pages: [], favorites: [], recent: [], trash: 0 }
  if (change) { change(t); await store.put('kept', key, t) }
  return t
}

const create = (d: Parameters<typeof make>[0]) => turn(() => make(d))
async function make(d: { title?: string; body?: string; blocks?: string; tags?: string[]; parent_id?: number | null; scope?: 'private' | 'server' }): Promise<Entry> {
  const me = (await store.get<User>('kept', 'me'))!, id = newId(), now = new Date().toISOString(), parent_id = d.parent_id ?? null, scope = d.scope ?? 'private'
  const text = { title: d.title ?? '', blocks: d.blocks ?? '', body: d.body ?? '' }
  const e: Entry = {
    ...text, id, parent_id, tags: d.tags ?? [], author: me.username, author_name: me.full_name || me.username, created_at: now, updated_at: now, revision: 1, snippet: null,
    icon: '', cover: '', level: 'full', trashed_at: null, html: '', attachments: [], draft: null, project_id: null,
  }
  await keepWaiting({ id, at: Date.now(), create: { parent_id, scope, key: crypto.randomUUID?.() ?? String(id) }, text: { ...text, base_revision: 1 }, tags: e.tags })
  await keepCopy(e)
  await tree((t) => {
    const above = t.pages.find((p) => p.id === parent_id)
    t.pages.push({ id, parent_id, title: e.title, icon: '', level: 'full', section: above?.section ?? scope, mine: true })
    t.recent = [id, ...t.recent].slice(0, 8)
  })
  return e
}

const change = (id: number, how: (w: Waiting, e: Entry) => void) => turn(() => alter(id, how))
async function alter(id: number, how: (w: Waiting, e: Entry) => void): Promise<Entry> {
  const e = await copy(id)
  const w = (await waitingFor(id)) ?? { id, at: Date.now() }
  // a page seen before copies existed: its text can wait all the same
  const now = e ?? ({ id, revision: 0, tags: [], title: '', body: '', blocks: '', icon: '', cover: '' } as unknown as Entry)
  how(w, now)
  now.updated_at = new Date().toISOString()
  await keepWaiting(w)
  if (e) {
    await keepCopy(e)
    await tree((t) => { const p = t.pages.find((x) => x.id === id); if (p) Object.assign(p, { title: e.title, icon: e.icon }) })
  }
  return now
}

export const write = (id: number, text: NonNullable<Waiting['text']>) => change(id, (w, e) => {
  // what the text started from is what the first change made here started from
  const m = moved.get(id), base = m?.from === text.base_revision ? m.to : text.base_revision
  w.text = { ...text, base_revision: w.text?.base_revision ?? base }
  Object.assign(e, { title: text.title, blocks: text.blocks, body: text.body, html: '', draft: null })
})

async function file(body: BodyInit | undefined) {
  const f = body instanceof FormData ? body.get('file') : null
  // a sheet of handwriting stays inside its page until it can be a file
  if (!(f instanceof File) || f.name === 'folha.json' || !('caches' in window) || !navigator.serviceWorker?.controller) return undefined
  const id = newId(), ext = f.name.match(/\.\w{1,8}$/)?.[0] ?? ''
  const w: WaitingFile = { id, url: `/api/notebook-files/${id}/${'0'.repeat(16)}/arquivo${ext}`, name: f.name, type: f.type || 'application/octet-stream', blob: f }
  await store.put('waiting', `${user}:file:${id}`, w)
  await show(w)
  return { id, url: w.url, sha256: '', size: f.size }
}

/** What the hub would say, or undefined when only it can say it. `null` is an empty answer. */
export async function answer(path: string, { method, json, body }: Request): Promise<unknown> {
  if (path === '/auth/me' && method === 'GET') {
    const me = await store.get<User>('kept', 'me')
    if (me) await setUser(me)
    return me
  }
  if (!user) return undefined
  if (path === '/notebook-files' && method === 'POST') return file(body)
  const [where, query] = path.split('?')
  if (method === 'GET') {
    if (where === '/notebook/tree') return tree()
    if (where === '/entry-templates') return (await store.get('kept', `${user}:${where}`)) ?? []
    if (where === '/tags') return [...new Set((await copies()).flatMap((e) => e.tags))].sort()
    if (where === '/entries') {
      const p = new URLSearchParams(query), q = plain(p.get('q') ?? ''), tag = p.get('tag'), under = p.get('parent_id')
      return (await copies()).filter((e) => !e.trashed_at && (!tag || e.tags.includes(tag)) && (!under || e.parent_id === Number(under)) && (!q || plain(`${e.title} ${e.body}`).includes(q)))
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, 200).map(summary)
    }
  }
  if (where === '/entries' && method === 'POST') return create(json as Parameters<typeof create>[0])
  const m = where.match(/^\/entries\/(-?\d+)(?:\/(draft|tags|look|signatures|seen))?$/)
  if (!m) return undefined
  const id = realId(Number(m[1])), what = m[2]
  if (method === 'GET') return what === 'signatures' ? (await store.get('kept', sign(id))) ?? [] : what ? undefined : copy(id)
  if (what === 'seen') return null
  if (method === 'PUT') {
    if (!what) return write(id, json as NonNullable<Waiting['text']>)
    if (what === 'draft') { await write(id, json as NonNullable<Waiting['text']>); return null }
    if (what === 'tags') { await change(id, (w, e) => { w.tags = e.tags = (json as { tags: string[] }).tags }); return null }
    if (what === 'look') { await change(id, (w, e) => { w.look = json as Waiting['look']; Object.assign(e, w.look) }); return null }
  }
  return undefined
}

// ---------------------------------------------------------------- a page being closed has no time for the database: its text goes here

const KEY = 'quanta.unsent'
interface Unsent { user: number; id: number; payload: NonNullable<Waiting['text']> }
const unsent = (): Unsent[] => { try { return JSON.parse(localStorage.getItem(KEY) ?? '[]') } catch { return [] } }
export function keepUnsent(id: number, payload: Unsent['payload']) {
  try { if (user) localStorage.setItem(KEY, JSON.stringify([...unsent().filter((x) => x.user !== user || x.id !== id), { user, id, payload }])) } catch { /* full: the draft of a moment ago is in the database */ }
}
async function collect() {
  const mine = unsent().filter((x) => x.user === user)
  for (const u of mine) await write(u.id, u.payload)
  if (mine.length) localStorage.setItem(KEY, JSON.stringify(unsent().filter((x) => x.user !== user)))
}

