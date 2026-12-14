// Stores inside the app (desktop/src-tauri/src/store.rs): a window of its own with the store, and a button that sends the page back here.
// In a browser `hasStore()` is false and the stores open in another tab.
import type { QueryClient } from '@tanstack/react-query'
import { api } from '../../api'
import i18n from '../../i18n'
import { brl, type Budget } from './model'

interface Target { budget: number; item: number | null; price?: number }
interface Seen { url: string; html: string; price: string | null; shot: string | null; target: Target }
interface Answer { name: string; budget: Budget | null; added: { item: string; price: number; seller: string; other: boolean; out: boolean; from: boolean; full: number | null; unsigned: boolean; alike: boolean } | null }
const win = window as unknown as { quantaStore?: { shots?: 1; take?: (s: Seen) => void } }

const tell = (path: string, d: object) => { location.href = `quanta-app:${path}?d=${encodeURIComponent(JSON.stringify(d))}` }
const say = (ok: boolean, text: string, ask = false) => tell('loja-diz', { ok, text, ask })
/** "1.234,50", "1234,5" and "1234.50" */
const typed = (s: string) => { const v = s.replace(/[^\d.,]/g, ''); return Number(v.includes(',') || /^\d{1,3}(\.\d{3})+$/.test(v) ? v.replace(/\./g, '').replace(',', '.') : v) || null }

export const hasStore = () => !!win.quantaStore
/** Whether the window takes the picture of the page by itself. */
export const hasShots = () => !!win.quantaStore?.shots
/** `price`: only the picture for a price already written down. */
export function openStore(url: string, budget: number, item?: { id: number; name: string }, price?: number) {
  const t = i18n.t
  tell('loja', { url, target: { budget, item: item?.id ?? null, price } satisfies Target, texts: {
    add: price ? t('budget.shop.shot') : item ? t('budget.shop.addTo', { name: item.name.length > 34 ? `${item.name.slice(0, 33)}…` : item.name }) : t('budget.shop.add'),
    reading: t('budget.shop.reading'), back: t('budget.shop.back'), use: t('budget.shop.use'), quanta: t('budget.shop.quanta'), move: t('budget.shop.move'),
  } })
}

export function startStore(qc: QueryClient) {
  if (!win.quantaStore) return
  const t = i18n.t
  win.quantaStore.take = async ({ url, html, price, shot, target }) => {
    const value = price ? typed(price) : null
    if (price && !value) return say(false, t('budget.shop.badPrice'), true)
    try {
      if (target.price) {
        if (!shot) return say(false, t('budget.shop.noShot'))
        const r = await api<{ ok: boolean; now: number | null; budget: Budget | null }>(`/budgets/prices/${target.price}/shot`, { json: { url, html, shot } })
        if (!r.ok) return say(false, t('budget.shop.changed', { now: brl(r.now) }))
        qc.setQueryData(['budget', target.budget], r.budget)
        return say(true, t('budget.shop.shotKept'))
      }
      const r = await api<Answer>(`/budgets/${target.budget}/seen`, { json: { url, html, shot, price: value, item: target.item } })
      if (!r.added || !r.budget) return say(false, t(r.name ? 'budget.shop.noPrice' : 'budget.shop.noName'), !!r.name)
      qc.setQueryData(['budget', target.budget], r.budget)
      qc.invalidateQueries({ queryKey: ['budgets'] })
      const a = r.added, more = [a.other && t('budget.shop.other'), a.from && t('budget.pageFrom'), a.out && t('budget.pageOut'), a.full && t('budget.onlyCash', { full: brl(a.full) }), a.alike && t('budget.shop.alike')].filter(Boolean)
      say(!more.length, [t('budget.shop.added', { name: r.name.slice(0, 90), price: brl(a.price), seller: a.seller }), ...more].join(' '))
    } catch (e) { say(false, (e as Error).message) }
  }
}
