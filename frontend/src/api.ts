import i18next from 'i18next'
import { answer, heard, offline, pass, setAway, translate } from './offline/offline'

// Typed client for the Quanta HTTP API.

export type Role = 'admin' | 'manager' | 'member' | 'guest'
export type Locale = 'pt-BR' | 'en'

export interface User {
  id: number
  username: string
  full_name: string
  email: string
  role: Role
  locale: Locale
  active: boolean
  totp_enabled?: boolean
}

/** A notebook page marked as a project. */
export interface Project {
  id: number
  page_id: number
  name: string
  icon: string
  created_at: string
}

export interface EntrySummary {
  id: number
  /** null outside any page, or when the page above is not yours to see */
  parent_id: number | null
  title: string
  tags: string[]
  author: string
  author_name: string
  created_at: string
  updated_at: string
  revision: number
  snippet: string | null
  icon: string
  cover: string
  level: 'view' | 'edit' | 'full'
  trashed_at: string | null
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
  /** block editor document (JSON); empty for Markdown-only entries */
  blocks: string
  html: string
  attachments: Attachment[]
  /** your own unsaved text */
  draft: { title: string; body: string; blocks: string; base_revision: number; updated_at: string } | null
  project_id: number | null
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
  blocks: string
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

/** Asks the server or, while the lab's hub is out of reach, this device (offline/offline.ts). */
export async function api<T = unknown>(path: string, opts: Opts = {}): Promise<T> {
  await pass(path)
  const method = opts.method ?? (opts.json !== undefined || opts.body ? 'POST' : 'GET')
  if (!offline.away()) {
    try {
      const said = await send<T>(path, opts)
      await heard(path, method, said)
      return said
    } catch (e) {
      if (path === '/auth/me' && e instanceof ApiError && e.status === 401) await heard(path, method, null)
      if (!(e instanceof AwayError)) throw e
      setAway(true)
    }
  }
  const said = await answer(path, { method, ...opts, ...(opts.json === undefined ? {} : { json: JSON.parse(translate(JSON.stringify(opts.json))) }) })
  if (said === undefined) throw new AwayError()
  return (said ?? undefined) as T
}

export class AwayError extends ApiError {
  constructor() { super(503, i18next.t('hub.needs')) }
}

/** Straight to the server, whatever happens. */
export async function send<T = unknown>(path: string, opts: Opts = {}): Promise<T> {
  path = translate(path)
  const init: RequestInit = { method: opts.method ?? (opts.json !== undefined || opts.body ? 'POST' : 'GET') }
  if (opts.json !== undefined) {
    init.headers = { 'Content-Type': 'application/json' }
    init.body = translate(JSON.stringify(opts.json))
  } else if (opts.body) {
    init.body = opts.body
  }
  const r = await fetch('/api' + path, init).catch(() => { throw new AwayError() })
  if (r.headers.get('X-Quanta-Hub') === 'away') throw new AwayError()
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

// ---------------------------------------------------------------- labs & equipment

export type LabRole = 'head' | 'technician' | 'member'
export type EquipmentStatus = 'available' | 'maintenance' | 'out_of_service'
export type ApprovalPolicy = 'none' | 'technician'
export type BookingStatus = 'pending' | 'approved' | 'rejected' | 'cancelled'

export interface Person {
  id: number
  username: string
  name: string
}

export interface LabMember {
  user_id: number
  username: string
  name: string
  email: string
  role: LabRole
}

export interface Lab {
  id: number
  name: string
  code: string
  description: string
  location: string
  email: string
  members: LabMember[]
  my_role: LabRole | null
}

export interface EquipmentInput {
  lab_id: number
  name: string
  category: string
  manufacturer: string
  model: string
  serial_number: string
  asset_tag: string
  location: string
  description: string
  status: EquipmentStatus
  status_note: string
  responsible_id: number | null
  approval_policy: ApprovalPolicy
  requires_training: boolean
  max_booking_hours: number | null
  min_notice_hours: number
  shared_with_partners: boolean
}

export interface Equipment extends EquipmentInput {
  id: number
  lab_code: string
  lab_name: string
  responsible: Person | null
  usage_hours: number
  trained: Person[]
  i_am_trained: boolean
  can_manage: boolean
}

export interface Booking {
  id: number
  equipment_id: number
  equipment_name: string
  lab_id: number
  lab_code: string
  user: Person
  project_id: number | null
  start: string
  end: string
  purpose: string
  status: BookingStatus
  decided_by: Person | null
  decided_at: string | null
  decision_note: string
  checkin_at: string | null
  checkout_at: string | null
  used_hours: number | null
  user_trained: boolean
  training_missing: boolean
  series_left?: number
  from_partner: boolean
  can_decide: boolean
  can_cancel: boolean
  can_check: boolean
}

export interface UsageRow {
  user: Person
  bookings: number
  hours: number
}

export interface AppNotification {
  id: number
  kind: string
  params: Record<string, string | number | boolean>
  link: string
  created_at: string
  read_at: string | null
}

// ---------------------------------------------------------------- federation

export interface InstanceInfo {
  instance_id: string
  name: string
  public_url: string
}

export interface Peer {
  id: number
  name: string
  url: string
  status: 'active' | 'suspended'
  created_at: string
  last_seen_at: string | null
  last_error: string
}

export interface Invite {
  id: number
  note: string
  created_at: string
  expires_at: string
  used_at: string | null
  code: string | null
}

export interface PartnerEquipment {
  id: number
  name: string
  category: string
  manufacturer: string
  model: string
  location: string
  description: string
  lab_code: string
  lab_name: string
  status: EquipmentStatus
  status_note: string
  requires_training: boolean
  max_booking_hours: number | null
  min_notice_hours: number
  peer_id: number
  peer_name: string
}

export interface BusySlot {
  start: string
  end: string
  status: BookingStatus
  user_name: string | null
  remote_booking_id: number | null
  mine: boolean
}

export interface RemoteBooking {
  id: number
  peer_id: number
  peer_name: string
  remote_id: number | null
  equipment_remote_id: number
  equipment_name: string
  lab_code: string
  start: string
  end: string
  purpose: string
  status: BookingStatus
  decided_by_name: string
  decision_note: string
  can_cancel: boolean
}

// ---------------------------------------------------------------- maintenance

export type PlanState = 'ok' | 'due_soon' | 'overdue'
export type Severity = 'low' | 'medium' | 'high' | 'critical'
export type TicketStatus = 'open' | 'in_progress' | 'waiting_parts' | 'resolved' | 'closed'
export type SensorState = 'ok' | 'warn' | 'alarm' | 'nodata'

export interface EqRef {
  id: number
  name: string
  lab_code: string
  status: EquipmentStatus
}

export interface PersonRef {
  id: number
  name: string
}

export interface MaintPlan {
  id: number
  equipment: EqRef
  kind: 'preventive' | 'calibration'
  title: string
  description: string
  checklist: string[]
  interval_days: number | null
  interval_hours: number | null
  warn_days: number
  assigned_to: PersonRef | null
  last_done_at: string | null
  state: PlanState
  due_at: string | null
  days_left: number | null
  hours_left: number | null
  can_manage: boolean
}

export interface MaintRecord {
  id: number
  kind: 'preventive' | 'calibration' | 'corrective' | 'other'
  title: string
  plan_id: number | null
  ticket_id: number | null
  performed_by: PersonRef | null
  performed_at: string
  usage_hours_at: number
  downtime_hours: number | null
  cost: number | null
  provider: string
  certificate: string
  valid_until: string | null
  checklist: { item: string; done: boolean }[]
  notes: string
}

export interface TicketComment {
  id: number
  author: PersonRef | null
  body: string
  status_change: string
  created_at: string
}

export interface Ticket {
  id: number
  equipment: EqRef
  title: string
  description: string
  severity: Severity
  status: TicketStatus
  reported_by: PersonRef | null
  assigned_to: PersonRef | null
  opened_at: string
  resolved_at: string | null
  resolution: string
  took_offline: boolean
  from_sensor: boolean
  downtime_hours: number | null
  can_manage: boolean
  comments: TicketComment[]
}

export interface Sensor {
  id: number
  lab_id: number
  equipment_id: number | null
  container_id: number | null
  name: string
  axis_label: string
  y_min: number | null
  y_max: number | null
  read_every_hours: number | null
  late: boolean
  unit: string
  warn_low: number | null
  warn_high: number | null
  alarm_low: number | null
  alarm_high: number | null
  log_scale: boolean
  state: SensorState
  last_value: number | null
  last_at: string | null
  slope_per_day: number | null
  eta: string | null
  eta_limit: number | null
  token: string | null
}

export interface EquipmentMaintenance {
  plans: MaintPlan[]
  tickets: Ticket[]
  records: MaintRecord[]
  sensors: Sensor[]
  can_manage: boolean
}

export interface MaintOverview {
  plans: MaintPlan[]
  tickets: Ticket[]
  sensors: (Sensor & { owner: { name: string; lab_code: string; link: string } })[]
  counts: { overdue: number; due_soon: number; open_tickets: number; sensor_alerts: number }
}

// ---------------------------------------------------------------- chat

export interface ChatPerson {
  id: number
  username: string
  name: string
  online: boolean
}

export interface ChatAttachment {
  id: number
  filename: string
  size: number
  media_type: string
  sha256: string
}

export interface LineComment {
  id: number
  attachment_id: number | null
  line: number
  author: ChatPerson | null
  body: string
  created_at: string
}

export interface ChatMessage {
  id: number
  conversation_id: number
  author: ChatPerson | null
  kind: 'text' | 'code' | 'voice' | 'poll' | 'event' | 'sticker' | 'system'
  body: string
  html: string
  code_language: string
  code_filename: string
  reply_to: { id: number; author: string; excerpt: string } | null
  created_at: string
  edited_at: string | null
  deleted: boolean
  attachments: ChatAttachment[]
  comments: LineComment[]
  poll?: import('./pages/chat/RichMessages').PollView
  event?: import('./pages/chat/RichMessages').EventView
  voice?: { duration: number }
  sticker?: { kind: string; media_type: string; name: string; url: string }
  reactions: { emoji: string; names: string[]; mine: boolean }[]
  pinned: boolean
}

export interface Conversation {
  id: number
  kind: 'direct' | 'group'
  title: string
  description: string
  members: (ChatPerson & { role: 'owner' | 'member' })[]
  last_message_at: string
  last_message: string
  unread: number
  muted: boolean
  my_role: 'owner' | 'member'
  wallpaper: string
  accent: string
}

export type ChatEvent =
  | { type: 'message' | 'message_updated'; conversation_id: number; message: ChatMessage }
  | { type: 'read' | 'conversation'; conversation_id: number }
  | { type: 'annotations'; conversation_id: number; attachment_id: number }
