// Sends what was written without the hub as soon as it answers again, and keeps the copies on this device up to date.
import type { QueryClient } from '@tanstack/react-query'
import { notifications } from '@mantine/notifications'
import i18next from 'i18next'
import { ApiError, AwayError, send, type Entry } from '../api'
import { appMode } from '../pages/hub/mode'
import {
  copies, dropCopy, FILES, gateWhile, isProvisional, keepCopy, keepSignatures, keepWaiting, learn, movedOn, offline, sent, setAway, translate, turn, waiting, waitingFiles, waitingFor, type Waiting,
} from './offline'
import { store } from './store'

const BIG = 25 * 1024 * 1024 // a film is not worth a phone's memory
const REAL = /\/api\/notebook-files\/\d+\/[0-9a-f]{16}\/[\w.%~-]+/g

// ---------------------------------------------------------------- the page on the screen wants to know

export interface Synced { id: number; entry?: Entry; /** somebody changed it meanwhile: the person chooses */ conflict?: boolean }
const listeners = new Set<(s: Synced) => void>()
export const onSynced = (f: (s: Synced) => void) => { listeners.add(f); return () => { listeners.delete(f) } }
const tell = (s: Synced) => listeners.forEach((f) => f(s))

// ---------------------------------------------------------------- sending

const refused = new Set<string>() // the server said no to exactly this: not again until the app is opened again
const status = (e: unknown) => (e instanceof ApiError && !(e instanceof AwayError) ? e.status : 0)

/** After a page went: what was written while it was going stays in the list, now on top of the new revision. */
const settle = (w: Waiting, e: Entry, conflict = false): Promise<void> => turn(async () => {
  const now = await waitingFor(w.id)
  const rest: Waiting = { id: e.id, at: w.at }
  if (now?.text && JSON.stringify(now.text) !== JSON.stringify(w.text)) rest.text = { ...now.text, base_revision: e.revision }
  if (now?.tags && JSON.stringify(now.tags) !== JSON.stringify(w.tags)) rest.tags = now.tags
  if (now?.look && (w.create || JSON.stringify(now.look) !== JSON.stringify(w.look))) rest.look = now.look
  if (w.text && !conflict) movedOn(e.id, w.text.base_revision, e.revision)
  if (w.create) await learn(w.id, String(e.id)) // before its old line goes: closed in between, it is only sent again
  if (rest.text || rest.tags || rest.look) await keepWaiting(rest)
  if (w.id !== e.id || !(rest.text || rest.tags || rest.look)) await sent('page', w.id)
  if (w.id !== e.id) await dropCopy(w.id)
  await keepCopy(rest.text ? { ...e, title: rest.text.title, blocks: rest.text.blocks, body: rest.text.body } : e)
  if (!conflict) tell({ id: w.id, entry: e })
})

async function make(w: Waiting): Promise<void> {
  const { base_revision: _, ...text } = w.text!
  const { parent_id, ...where } = w.create!
  // it cites a page that comes after it in the list: goes without text now, and the text right after
  const whole = !isProvisional(translate(JSON.stringify(text)))
  const json = { ...where, ...(whole ? text : { title: text.title }), tags: w.tags ?? [] }
  const e = await send<Entry>('/entries', { json: { ...json, parent_id } }).catch((x) => {
    if (parent_id !== null && [403, 404].includes(status(x))) return send<Entry>('/entries', { json: { ...json, parent_id: null } }) // the page above is gone
    throw x
  })
  // made by an earlier try, whose answer didn't arrive, and written since
  const same = whole && e.title === text.title && e.blocks === JSON.parse(translate(JSON.stringify(text.blocks)))
  await settle(same ? w : { ...w, text: undefined }, e)
}

async function update(w: Waiting, conflicts: number[]): Promise<void> {
  let e: Entry | undefined, conflict = false
  if (w.text) {
    try {
      e = await send<Entry>(`/entries/${w.id}`, { method: 'PUT', json: w.text })
    } catch (x) {
      if (status(x) === 409) { await send(`/entries/${w.id}/draft`, { method: 'PUT', json: w.text }); conflict = true; conflicts.push(w.id) }
      else if ([403, 404].includes(status(x))) {
        // no longer ours to write in: the text becomes a page of its own
        const title = i18next.t('nb.rescued', { title: w.text.title || i18next.t('nb.untitled') }).slice(0, 300)
        const e2 = await send<Entry>('/entries', { json: { ...w.text, title, parent_id: null, scope: 'private', key: `r${w.id}-${w.at}` } })
        await turn(() => sent('page', w.id))
        await dropCopy(w.id)
        return keepCopy(e2)
      } else throw x
    }
  }
  if (w.tags) await send(`/entries/${w.id}/tags`, { method: 'PUT', json: { tags: w.tags } })
  if (w.look) await send(`/entries/${w.id}/look`, { method: 'PUT', json: w.look })
  await settle(w, e && !w.tags && !w.look ? e : await send<Entry>(`/entries/${w.id}`), conflict)
}

let busy: Promise<boolean> | null = null
/** true: nothing is left to send (or only what the server refuses). */
export const sendAll = (qc: QueryClient) => (busy ??= round(qc).finally(() => { busy = null }))

async function round(qc: QueryClient): Promise<boolean> {
  if (!offline.user()) return true
  const conflicts: number[] = []
  let done = 0
  try {
    for (const f of await waitingFiles()) {
      const body = new FormData()
      body.append('file', new File([f.blob], f.name, { type: f.type }))
      try {
        const { url } = await send<{ url: string }>('/notebook-files', { body })
        await (await caches.open(FILES)).put(url, new Response(f.blob, { headers: { 'Content-Type': f.type } }))
        await learn(f.id, url)
        await sent('file', f.id)
      } catch (e) { if (e instanceof AwayError || status(e) === 401) throw e }
    }
    for (let turns = 0; turns < 20; turns++) {
      const list = (await waiting()).filter((w) => !refused.has(JSON.stringify(w)))
      if (!list.length) break
      const fresh = list.filter((w) => w.create)
      for (const w of fresh.length ? fresh : list) {
        try { await (w.create ? make(w) : update(w, conflicts)); done++ } catch (e) {
          if (e instanceof AwayError || status(e) === 401) throw e
          refused.add(JSON.stringify(w))
        }
      }
    }
    return true
  } catch (e) { return !(e instanceof AwayError) } finally { // logged out meanwhile: back all the same, to the login page
    if (done) {
      notifications.show({ color: conflicts.length ? 'orange' : 'teal', message: i18next.t(conflicts.length ? 'nb.sentConflict' : 'nb.sentAll', { count: done }) })
      for (const k of ['notebook-tree', 'entries', 'revisions', 'backlinks', 'tags', ...(conflicts.length ? ['entry'] : [])]) qc.invalidateQueries({ queryKey: [k] })
    }
    // the page on the screen asks the hub again, so only once it is considered back
    if (conflicts.length) setTimeout(() => conflicts.forEach((id) => tell({ id, conflict: true })), 300)
  }
}

// ---------------------------------------------------------------- copies: every page you can see, on the lab's own devices

interface Part { pages: { stamp: string; entry: Entry; signatures: unknown[] }[]; gone: number[]; more: boolean }

/** Only in the app: a browser may be anybody's computer, and there only the pages opened are kept, until the person leaves. */
async function keepAll() {
  const user = offline.user(), key = `${user}:stamps`
  if (!user || appMode() !== 'device') return
  const have = (await store.get<Record<string, string>>('kept', key)) ?? {}
  for (let more = true; more && !offline.away() && offline.user() === user;) {
    const part = await send<Part>('/notebook/offline', { json: { have } })
    for (const p of part.pages) {
      have[p.entry.id] = p.stamp
      if (!(await waitingFor(p.entry.id))) { await keepCopy(p.entry); await keepSignatures(p.entry.id, p.signatures) }
    }
    for (const id of part.gone) { delete have[id]; await dropCopy(id) }
    await store.put('kept', key, have)
    more = part.more
  }
  if ('caches' in window) await keepFiles()
  await store.put('kept', `${user}:when`, Date.now())
}

async function keepFiles() {
  const box = await caches.open(FILES)
  const want = new Set((await copies()).flatMap((e) => `${e.blocks} ${e.body} ${e.cover}`.match(REAL) ?? []))
  for (const r of await box.keys()) { const path = new URL(r.url).pathname; if (want.has(path)) want.delete(path); else if (!isProvisional(path)) await box.delete(r) }
  for (const url of want) {
    if (offline.away()) return
    const r = await fetch(url)
    if (r.ok && Number(r.headers.get('Content-Length') ?? 0) < BIG) await box.put(url, r); else await r.body?.cancel()
  }
}
export const keptInfo = async () => ({ pages: (await copies()).length, when: await store.get<number>('kept', `${offline.user()}:when`) })

// ---------------------------------------------------------------- the clockwork

export function startOffline(qc: QueryClient) {
  let last = 0, knew = 0, keeping = false
  const keep = () => { if (!keeping) { keeping = true; last = Date.now(); keepAll().catch(() => {}).finally(() => { keeping = false }) } }
  const look = async () => {
    if (offline.away()) {
      const ok = await fetch('/api/health').then((r) => r.ok, () => false)
      if (!ok || !(await sendAll(qc))) return
      setAway(false)
      qc.invalidateQueries()
      keep()
    } else if (offline.user()) {
      if (knew !== offline.user()) { knew = offline.user(); gateWhile(sendAll(qc)) } else if ((await waiting()).length) await sendAll(qc)
      if (Date.now() - last > 120_000) keep()
    }
  }
  let looking = false
  const tick = () => { if (!looking) { looking = true; look().catch(() => {}).finally(() => { looking = false }) } }
  setInterval(tick, 3000)
  offline.subscribe(() => { if (offline.away()) setTimeout(tick, 200) })
  // whoever comes in (or opens the app) starts by sending what was left here
  qc.getQueryCache().subscribe((e) => { if (e.query.queryKey[0] === 'me' && offline.user() && knew !== offline.user() && !offline.away()) tick() })
}
