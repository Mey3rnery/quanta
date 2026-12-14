import { api } from '../../api'

export type Kind = 'official' | 'site' | 'supplier' | 'invoice'
export type Method = 'auto' | 'mean' | 'median' | 'lowest'
export type Missing = 'prices' | 'suppliers' | 'proof' | 'old' | 'reason' | 'cnpj' | 'twice'
export interface Price { id: number; kind: Kind; supplier: string; cnpj: string; price: number; freight: number | null; day: string; seen_at: string; url: string; about: string; ref: string; reason: string; left_out: string; filename: string; picture: boolean; user: string; old: boolean; far: '' | 'low' | 'high'; per: { per: 'kg' | 'L' | 'un'; price: number } | null; other: boolean; unsigned: boolean }
export interface BItem {
  id: number; name: string; details: string; quantity: number; unit: string; catmat: number | null; method: Method; why: string; order_id: number | null; order_status: string | null; prices: Price[]
  stats: { n: number; mean: number | null; median: number | null; lowest: number | null; cv: number | null; suggested: 'mean' | 'median'; method: 'mean' | 'median' | 'lowest'; value: number | null }
  total: number | null; missing: Missing[]; stock: { id: number; name: string; quantity: number; unit: string }[]
}
/** Where to buy with the prices of the list, each store charging its freight once. */
export interface Buy { stores: { supplier: string; items: { id: number; name: string; total: number; url: string }[]; freight: number | null; goods: number }[]; total: number; unknown: number; without: string[] }
export interface Before { price: number; unit: string; day: string; supplier: string; where: string; to: string; bought: boolean }
export const FORM = ['unit', 'contact', 'email', 'phone', 'siape', 'purpose', 'place', 'deadline', 'conditions'] as const
export const AGENCIES = ['ufes', 'fapes', 'capes', 'cnpq', 'other'] as const
export type Send = Record<'agency_name' | 'project' | 'process' | 'advisor', string> & { agency: (typeof AGENCIES)[number] }
export const PAPERS = ['dfd', 'etp', 'lite', 'contract', 'tr', 'stockroom'] as const
export interface Budget { id: number; lab_id: number; lab_code: string; title: string; uasg: string; form: Record<(typeof FORM)[number], string> & Send; done: string[]; created_by: string; created_at: string; updated_at: string; items: BItem[]; requests: Request[]; alike: number[][]; buy: Buy | null; total: number; limit: number | null; can_edit: boolean; can_delete: boolean }
export interface Row { id: number; title: string; lab_code: string; created_by: string; updated_at: string; items: number; ready: number; total: number }
export interface Paid { id: string; code: number; date: string; price: number; quantity: number; pack: string; supplier: string; brand: string; org: string; uf: string; description: string }
export interface Ata { ata: string; item: string; name: string; supplier: string; price: number; until: string; quantity: number; used: number; pncp: string }
export interface Named { code: number; name: string; of?: string }

export const SUPPLIER = ['name', 'cnpj', 'contact', 'email', 'phone', 'site', 'address', 'sells', 'notes'] as const
export type Supplier = Record<(typeof SUPPLIER)[number], string> & { id: number; star: boolean; asked: number; answered: number }
export interface Request {
  id: number; supplier_id: number | null; name: string; email: string; reason: string; how: 'mail' | 'other'; state: 'waiting' | 'answered' | 'declined'; subject: string; body: string; due: string | null; sent_at: string; sent_by: string; sent_by_id: number | null; sent_file: boolean; reminded_at: string | null
  reply: { uid: number; subject: string; date: string | null; from: string; text: string; files: { index: number; filename: string }[] } | null
  proposal: { cnpj: string; day: string; valid: string | null; person: string; phone: string; address: string; delivery: string; notes: string; total: number | null } | null
  answered_at: string | null; filename: string; item_ids: number[]; prices: Record<number, number>; total: number; late: boolean; missing: ('cnpj' | 'person' | 'phone' | 'address' | 'file' | 'sum' | 'expired' | 'items' | 'reason')[]
}
/** What could be read in a proposal: suggestions, to be checked by whoever is looking. */
export interface Found { read: boolean; cnpj: string; day: string | null; valid: string | null; total: number | null; email: string; phone: string; prices: Record<number, number> }

/** What the page of a product says (budgets/page.py). */
export interface Page { url: string; host: string; name: string; price: number | null; brand: string; ean: string; seller: string; cnpj: string; available: boolean | null; from: boolean | null; full: number | null; market: boolean }
/** Where to look: these open in the browser, and the link of the product found comes back here. */
export const STORES: [string, (q: string) => string][] = [
  ['Google Shopping', (q) => `https://www.google.com/search?udm=28&q=${q}`], ['Mercado Livre', (q) => `https://lista.mercadolivre.com.br/${q}`], ['Amazon', (q) => `https://www.amazon.com.br/s?k=${q}`],
  ['Magazine Luiza', (q) => `https://www.magazineluiza.com.br/busca/${q}/`], ['KaBuM!', (q) => `https://www.kabum.com.br/busca/${q}`], ['MakerHero', (q) => `https://www.makerhero.com/?s=${q}&post_type=product`],
]

export const brl = (v: number | null | undefined) => (v == null ? '—' : v.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }))
export const changed = (path: string, method: string, json?: object) => api<Budget>(`/budgets${path}`, { method, json })
/** The page of the agreement at PNCP: 32479123000143-1-000283/2025-000005 → /atas/cnpj/ano/compra/ata */
export function pncp(a: Ata): string | null {
  const m = /^(\d{14})-1-0*(\d+)\/(\d{4})-0*(\d+)$/.exec(a.pncp)
  return m && `https://pncp.gov.br/app/atas/${m[1]}/${m[3]}/${m[2]}/${m[4]}`
}
export const UFS = 'AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO'.split(' ')
