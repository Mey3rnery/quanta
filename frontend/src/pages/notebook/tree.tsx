import { notifications } from '@mantine/notifications'
import { IconFileText } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { api, type Entry } from '../../api'
import type { RefHit } from '../../components/links'
import { emptyBook } from '../../ink/book'

export type Section = 'private' | 'shared' | 'server'
/** A page you can see. parent_id is null when it is outside any page, or when the page above is not yours to see. */
export interface PageNode { id: number; parent_id: number | null; title: string; icon: string; level: 'view' | 'edit' | 'full'; section: Section; mine: boolean }
export interface Tree { pages: PageNode[]; favorites: number[]; recent: number[]; trash: number }

export const useTree = () => useQuery({ queryKey: ['notebook-tree'], queryFn: () => api<Tree>('/notebook/tree') })

export const find = (tree: Tree | undefined, id: number | null) => tree?.pages.find((p) => p.id === id)
export const childrenOf = (tree: Tree, id: number | null) => tree.pages.filter((p) => p.parent_id === id)

/** The pages from the outermost one down to `id` (included). */
export function chain(tree: Tree | undefined, id: number | null): PageNode[] {
  const out: PageNode[] = []
  for (let p = find(tree, id); p; p = find(tree, p.parent_id)) out.unshift(p)
  return out
}

export function PageIcon({ icon, size = 17 }: { icon?: string; size?: number }) {
  return icon ? <span className="emoji nb-pi" style={{ fontSize: size - 1 }}>{icon}</span> : <IconFileText className="nb-pi" size={size} stroke={1.5} />
}

export const useTitle = () => {
  const { t } = useTranslation()
  return (title: string | undefined) => title?.trim() || t('nb.untitled')
}

// ---------------------------------------------------------------- dragging: where the page goes, and whether it may

export type Spot = { id: number; at: 'before' | 'after' | 'inside' } | { section: 'private' | 'server' }
export interface Move { parent_id: number | null; after_id?: number | null; last?: boolean; section?: 'private' | 'server' }

/** The move a drop means, or null when it is not allowed (same rules as the server: notebook/pages.py). */
export function planMove(tree: Tree, id: number, spot: Spot): Move | null {
  const page = find(tree, id)
  if (!page) return null
  if ('section' in spot) return page.level === 'full' && page.mine ? { parent_id: null, last: true, section: spot.section } : null
  const target = find(tree, spot.id)
  if (!target || chain(tree, target.id).some((p) => p.id === id)) return null
  if (spot.at === 'inside') return page.level === 'full' && target.level !== 'view' ? { parent_id: target.id, last: true } : null
  const parent = find(tree, target.parent_id)
  const same = page.parent_id === target.parent_id && (parent || page.section === target.section)
  if (parent ? parent.level === 'view' || (!same && page.level !== 'full') : !page.mine || !target.mine) return null
  if (!parent && !same && target.section === 'shared') return null // sharing is done in "Share", with names
  const around = childrenOf(tree, target.parent_id).filter((p) => p.id !== id && (parent || p.section === target.section))
  const i = around.findIndex((p) => p.id === target.id)
  const after = spot.at === 'after' ? target.id : around[i - 1]?.id ?? null
  return { parent_id: target.parent_id, after_id: after, ...(!parent && !same ? { section: target.section as 'private' | 'server' } : {}) }
}

/** Would more (or other) people see the page after this move? Then it is worth asking first. */
export function exposes(tree: Tree, id: number, move: Move): Section | null {
  const page = find(tree, id)!
  if (move.parent_id === page.parent_id && !move.section) return null
  const to = move.parent_id === null ? move.section ?? 'private' : find(tree, move.parent_id)!.section
  return to === 'private' || (to === 'server' && page.section === 'server') ? null : to
}

// ---------------------------------------------------------------- actions

export function useRefreshNotebook() {
  const qc = useQueryClient()
  return () => Promise.all(['notebook-tree', 'entries', 'entry', 'projects', 'notebook-trash', 'access', 'tags'].map((k) => qc.invalidateQueries({ queryKey: [k] })))
}

export interface NewPage { parent_id?: number | null; scope?: 'private' | 'server'; title?: string; refs?: RefHit[]; blocks?: unknown[]; tags?: string[]; /** a handwriting notebook */ book?: boolean }

export function useNotebookActions() {
  const { t } = useTranslation()
  const refresh = useRefreshNotebook()
  const navigate = useNavigate()
  const run = async (path: string, opts: Parameters<typeof api>[1], message?: string) => {
    try {
      await api(path, opts)
      await refresh()
      if (message) notifications.show({ message })
      return true
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
      return false
    }
  }
  /** Creates the page at once and opens it: there is no form to fill in. */
  const create = async ({ parent_id, scope, title = '', refs = [], blocks = [], tags = [], book }: NewPage = {}, open = true) => {
    const cite = refs.length ? [{ type: 'paragraph', content: refs.flatMap((r) => [{ type: 'ref', props: { kind: r.kind, id: r.id, label: r.label } }, ' ']) }, { type: 'paragraph' }] : []
    try {
      const all = [...cite, ...blocks]
      // the Markdown copy (from which the server reads the citations) comes from the editor itself
      const { blocksToMarkdown } = all.length ? await import('../../components/blocks/BlockEditor') : { blocksToMarkdown: null }
      const doc = blocksToMarkdown?.(all as never)
      const page = await api<Entry>('/entries', { json: { title, parent_id: parent_id ?? null, scope: scope ?? 'private', tags, blocks: book ? emptyBook() : doc?.blocks ?? '', body: doc?.markdown ?? '' } })
      if (book) await api(`/entries/${page.id}/look`, { method: 'PUT', json: { icon: '📓', cover: '' } })
      await refresh()
      if (open) navigate(`/notebook/entries/${page.id}`)
      return page
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
      return null
    }
  }
  return {
    run,
    create,
    move: (id: number, m: Move) => run('/notebook/move', { json: { id, ...m } }),
    favorite: (id: number, on: boolean) => run(`/entries/${id}/favorite`, { method: 'PUT', json: { on } }),
    trash: (id: number) => run(`/entries/${id}/trash`, { method: 'POST' }, t('nb.trashed')),
    restore: (id: number) => run(`/entries/${id}/restore`, { method: 'POST' }, t('nb.restored')),
  }
}
