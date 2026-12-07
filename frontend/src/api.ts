// Typed client for the Quanta HTTP API.

export type Role = 'admin' | 'manager' | 'member' | 'guest'
export type Locale = 'pt-BR' | 'en'
export type ProjectKind = 'experimental' | 'computational' | 'mixed'

export interface User {
  id: number
  username: string
  full_name: string
  email: string
  role: Role
  locale: Locale
  active: boolean
}

export interface Project {
  id: number
  name: string
  description: string
  kind: ProjectKind
  created_at: string
  entry_count: number
}

export interface EntrySummary {
  id: number
  project_id: number
  title: string
  tags: string[]
  author: string
  author_name: string
  created_at: string
  updated_at: string
  revision: number
  snippet: string | null
}

export interface Attachment {
  id: number
  filename: string
  sha256: string
  size: number
  media_type: string
  created_at: string
}

export interface Entry extends EntrySummary {
  body: string
  html: string
  attachments: Attachment[]
}

export interface Revision {
  number: number
  title: string
  author: string
  created_at: string
  hash: string
  prev_hash: string
}

export interface RevisionDetail extends Revision {
  body: string
  html: string
}

export interface VerifyResult {
  entry_id: number
  ok: boolean
  revisions: number
  problems: string[]
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

type Opts = { method?: string; json?: unknown; body?: BodyInit }

export async function api<T = unknown>(path: string, opts: Opts = {}): Promise<T> {
  const init: RequestInit = { method: opts.method ?? (opts.json !== undefined || opts.body ? 'POST' : 'GET') }
  if (opts.json !== undefined) {
    init.headers = { 'Content-Type': 'application/json' }
    init.body = JSON.stringify(opts.json)
  } else if (opts.body) {
    init.body = opts.body
  }
  const r = await fetch('/api' + path, init)
  if (!r.ok) {
    let msg = r.statusText
    try {
      const j = await r.json()
      if (typeof j.detail === 'string') msg = j.detail
      else if (Array.isArray(j.detail)) msg = j.detail.map((d: { msg: string }) => d.msg).join('; ')
    } catch {
      /* not JSON */
    }
    throw new ApiError(r.status, msg)
  }
  if (r.status === 204) return undefined as T
  return r.json() as Promise<T>
}

export const qs = (params: Record<string, string | number | undefined | null>) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}
