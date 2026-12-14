// Typing is saved by itself: every moment as a private draft, and as ONE revision when the person leaves the page,
// presses Ctrl+S or keeps writing for a few minutes. So the signed history has meaningful steps, not keystrokes.
import { useCallback, useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api, ApiError, type Entry } from '../../api'
import type { BlockEditorHandle } from '../../components/blocks/BlockEditor'
import type { Tree } from './tree'
import { keepUnsent, offline } from '../../offline/offline'
import { onSynced } from '../../offline/sync'

const DRAFT_MS = 900
const REVISION_MS = 5 * 60_000

export interface Start { key: string; title: string; blocks: string; body: string; base: number; fromDraft: boolean }
export type SaveStatus = 'idle' | 'typing' | 'saved' | 'kept' | 'error'

/** Without the hub it is kept on this device, and goes later by itself. */
const saved = (): SaveStatus => (offline.away() ? 'kept' : 'saved')

const fromHead = (e: Entry): Start => ({ key: `r${e.revision}`, title: e.title, blocks: e.blocks, body: e.body, base: e.revision, fromDraft: false })
const differs = (e: Entry) => !!e.draft && (e.draft.title !== e.title || e.draft.blocks !== e.blocks || e.draft.body !== e.body)
const fromDraft = (e: Entry): Start => ({ key: `d${e.revision}-${e.draft!.updated_at}`, title: e.draft!.title, blocks: e.draft!.blocks, body: e.draft!.body, base: e.revision, fromDraft: true })

export function useDraft(entry: Entry, enabled: boolean) {
  const qc = useQueryClient()
  const [start, setStart] = useState(() => (differs(entry) && entry.draft!.base_revision === entry.revision ? fromDraft(entry) : fromHead(entry)))
  const [title, setTitleState] = useState(start.title)
  const [status, setStatus] = useState<SaveStatus>('idle')
  // the page got a newer revision from someone else while there is unsaved text of ours
  const [conflict, setConflict] = useState(() => differs(entry) && entry.draft!.base_revision !== entry.revision)
  const s = useRef({ start, title: start.title, base: start.base, baseline: null as string | null, dirty: start.fromDraft, unsent: false, handle: null as BlockEditorHandle | null, queue: Promise.resolve() as Promise<unknown>, conflict, failed: false })
  s.current.conflict = conflict
  const timer = useRef(0)
  const id = entry.id

  const begin = useCallback((next: Start) => {
    window.clearTimeout(timer.current)
    Object.assign(s.current, { start: next, title: next.title, base: next.base, baseline: null, dirty: next.fromDraft, unsent: false, handle: null })
    setStart(next)
    setTitleState(next.title)
    setStatus('idle')
    setConflict(false)
  }, [])

  // someone else's revision arrived and we have nothing pending: just show it
  useEffect(() => {
    if (entry.revision > s.current.base && !s.current.dirty && !s.current.conflict) begin(fromHead(entry))
  }, [entry, begin])

  const content = () => {
    const { handle, title: ttl, start: st, baseline } = s.current
    const blocks = handle?.blocks()
    // untouched body: keep what was there (an old Markdown page is not converted by a change of title)
    return blocks === undefined || blocks === baseline ? { title: ttl, blocks: st.blocks, body: st.body } : { title: ttl, blocks, body: handle!.markdown() }
  }
  // while React is taking the page away it can't draw formulas and page links into the Markdown copy:
  // take the blocks now and write the copy right after
  const contentLeaving = async () => {
    const { handle, title: ttl, start: st, baseline } = s.current
    const blocks = handle?.blocks()
    if (blocks === undefined || blocks === baseline) return { title: ttl, blocks: st.blocks, body: st.body }
    await new Promise((r) => setTimeout(r))
    return { title: ttl, blocks, body: handle!.render(blocks) }
  }
  // one request at a time, so that a late draft never lands after its revision
  const queue = <T,>(job: () => Promise<T>): Promise<T> => {
    const next = s.current.queue.then(job, job)
    s.current.queue = next.catch(() => {})
    return next
  }

  const sendDraft = useCallback(() => {
    if (!s.current.unsent || s.current.conflict) return
    s.current.unsent = false
    const payload = { ...content(), base_revision: s.current.base }
    queue(() => api(`/entries/${id}/draft`, { method: 'PUT', json: payload }))
      .then(() => { s.current.failed = false; setStatus((x) => (s.current.unsent ? x : saved())) })
      .catch((e) => {
        s.current.unsent = true
        s.current.failed = true
        setStatus('error')
        if (!(e instanceof ApiError && e.status < 500)) timer.current = window.setTimeout(sendDraft, 5000) // offline: keep trying
      })
  }, [id]) // eslint-disable-line react-hooks/exhaustive-deps

  const changed = useCallback(() => {
    if (!enabled) return
    s.current.dirty = true
    s.current.unsent = true
    setStatus('typing')
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(sendDraft, DRAFT_MS)
  }, [enabled, sendDraft])

  /** Turns what was typed into a revision. Safe to call any time. */
  const commit = useCallback(async (leaving?: 'leaving'): Promise<boolean> => {
    const c = s.current
    if (enabled) c.handle?.flush()
    if (!enabled || !c.dirty || c.conflict) return !c.conflict
    window.clearTimeout(timer.current)
    c.dirty = false
    c.unsent = false
    const sent = leaving ? await contentLeaving() : content()
    try {
      const now = await queue(() => api<Entry>(`/entries/${id}`, { method: 'PUT', json: { ...sent, base_revision: c.base } }))
      if (c.start.base <= now.revision) c.base = now.revision
      c.failed = false
      qc.setQueryData(['entry', id], now)
      for (const k of ['notebook-tree', 'entries', 'revisions', 'projects', 'backlinks', 'uses', 'inv-item', 'inv-items', 'inv-moves', 'inv-summary']) qc.invalidateQueries({ queryKey: [k] })
      setStatus(c.unsent ? 'typing' : saved())
      return true
    } catch (e) {
      c.dirty = true
      if (e instanceof ApiError && e.status === 409) {
        // keep our text as a draft on the old revision, then let the person choose
        await api(`/entries/${id}/draft`, { method: 'PUT', json: { ...sent, base_revision: c.base } }).catch(() => {})
        await qc.invalidateQueries({ queryKey: ['entry', id] })
        const fresh = qc.getQueryData<Entry>(['entry', id])
        if (fresh) begin(fromHead(fresh))
        setConflict(true)
      } else {
        c.unsent = true
        c.failed = true
        setStatus('error')
        if (!(e instanceof ApiError && e.status < 500)) {
          if (leaving) keepUnsent(id, { ...sent, base_revision: c.base })
          else timer.current = window.setTimeout(sendDraft, 5000)
        }
      }
      return false
    }
  }, [begin, enabled, id, qc, sendDraft]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const every = window.setInterval(() => commit(), REVISION_MS)
    const hide = () => {
      const c = s.current
      if (enabled) c.handle?.flush()
      if (!c.dirty || c.conflict || !enabled) return
      const now = { ...content(), base_revision: c.base }, json = JSON.stringify(now)
      if (c.failed || offline.away()) keepUnsent(id, now) // the last try didn't get there: this one may not either
      // the browser only lets small requests outlive the page; for a long text, the draft saved a moment ago is used
      if (json.length < 50_000) fetch(`/api/entries/${id}`, { method: 'PUT', keepalive: true, headers: { 'Content-Type': 'application/json' }, body: json }).catch(() => {})
      else navigator.sendBeacon(`/api/entries/${id}/draft/commit`)
    }
    const warn = (e: BeforeUnloadEvent) => { if (s.current.unsent && JSON.stringify(content()).length >= 50_000) e.preventDefault() }
    window.addEventListener('pagehide', hide)
    window.addEventListener('beforeunload', warn)
    return () => {
      window.clearInterval(every)
      window.clearTimeout(timer.current)
      window.removeEventListener('pagehide', hide)
      window.removeEventListener('beforeunload', warn)
      commit('leaving')
    }
  }, [commit, enabled, id, qc])

  // written here without the hub, and now sent: what is typed from now on goes on top of that revision
  useEffect(() => onSynced(({ id: which, entry: now, conflict: other }) => {
    if (which !== id) return
    if (other) { s.current.dirty = true; commit() } else if (now) {
      s.current.base = now.revision
      qc.setQueryData(['entry', id], now)
      setStatus((x) => (x === 'kept' ? 'saved' : x))
    }
  }), [commit, id, qc])

  return {
    start, title, status, conflict, commit: () => commit(),
    setTitle: (v: string) => {
      s.current.title = v
      setTitleState(v)
      // the side bar and the path above follow the typing
      qc.setQueryData<Tree>(['notebook-tree'], (t) => t && { ...t, pages: t.pages.map((p) => (p.id === id ? { ...p, title: v } : p)) })
      changed()
    },
    /** The editor is ready: what it shows now counts as "unchanged". */
    ready: (h: BlockEditorHandle) => { s.current.handle = h; s.current.baseline = h.blocks() },
    edited: () => { if (s.current.dirty || s.current.handle?.blocks() !== s.current.baseline) changed() },
    handle: () => s.current.handle,
    keepMine: () => { if (entry.draft) { begin(fromDraft(entry)); changed() } },
    discardMine: async () => { await api(`/entries/${id}/draft`, { method: 'DELETE' }).catch(() => {}); begin(fromHead({ ...entry, draft: null })) },
  }
}
