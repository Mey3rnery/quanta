// The way to an instrument plugged into the computer of whoever is clicking. The server knows what to send and how to read the
// answer; here only bytes go by: through the desktop app (desktop/link/src/serial.rs) or the browser's Web Serial.
import { api } from '../../api'
import i18n from '../../i18n'
import { appMode } from '../hub/mode'

export interface Conn { kind: 'serial' | 'tcp' | 'usb' | 'demo'; port: string | number; host: string; baud: number; bits: 7 | 8; parity: string; stop: 1 | 2; flow: 'none' | 'hw' | 'sw'; unit: number }
export interface Quantity { name: string; command: string; unit: string }
export interface Feed { id: number; channel_id: number; channel: string; quantity: string; every: number; last_at: string | null; error: string }
export interface Instrument {
  id: number; lab_id: number; lab_code: string; equipment_id: number | null; equipment: string; name: string; dialect: string; family: 'balance' | 'meter' | 'modbus'; label: string
  where: 'server' | 'here'; conn: Conn; quantities: Quantity[]; identity: string; active: boolean; can_edit: boolean; talk: Record<string, string>; listens: boolean; can_tare: boolean; feeds: Feed[]
}
export interface Measure { id: number; instrument_id: number | null; instrument: string; identity: string; quantity: string; text: string; value: number; unit: string; stable: boolean | null; raw: string; via: string; user: string; at: string }
export interface Said { error: string; text: string; unit: string; stable: boolean | null }
export interface Kinds {
  dialects: { key: string; label: string; family: Instrument['family']; serial: Partial<Conn>; help: string }[]
  presets: { label: string; name: string; command: string; unit: string }[]
  probes: { dialect: string; conn: Partial<Conn>; send: string }[]
}

interface Port { open(o: object): Promise<void>; close(): Promise<void>; readable: ReadableStream<Uint8Array> | null; writable: WritableStream<Uint8Array> | null; getInfo(): { usbVendorId?: number; usbProductId?: number } }
interface Serial { getPorts(): Promise<Port[]>; requestPort(): Promise<Port> }
const web = () => (navigator as unknown as { serial?: Serial }).serial
const say = (k: 'noWire' | 'pickPort' | 'portBusy' | 'portFell') => new Error(i18n.t(`inst.${k}`))

/** app: the desktop app does it; browser: Chrome or Edge; null: not from here (phone, Firefox). */
export const wire = (): 'app' | 'browser' | null => (appMode() === 'device' && !('QuantaPhone' in window) ? 'app' : web() ? 'browser' : null)

const from64 = (s: string) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0))
const to64 = (b: Uint8Array) => btoa(Array.from(b, (x) => String.fromCharCode(x)).join(''))

async function app<T>(body: object): Promise<T> {
  const r = await fetch('/app/serial', { method: 'POST', headers: { 'X-Quanta': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  const j = await r.json().catch(() => ({ detail: r.statusText }))
  if (!r.ok) throw new Error(j.detail)
  return j
}

// each computer has its own port names: the choice stays on it
const key = (id: number) => `quanta.port.${id}`
export const portsHere = () => (wire() === 'app' ? app<{ port: string; label: string }[]>({ do: 'ports' }) : Promise.resolve([]))
export const rememberPort = (id: number, port: string) => localStorage.setItem(key(id), port)
async function portFor(id: number | null): Promise<string> {
  const all = await portsHere(), mine = id ? localStorage.getItem(key(id)) : null
  if (mine && all.some((p) => p.port === mine)) return mine
  if (all.length === 1) return all[0].port
  throw say(all.length ? 'pickPort' : 'noWire')
}

let opened: { port: Port; how: string } | null = null
let turn: Promise<unknown> = Promise.resolve()

/** Asks the person which port; only works from a click. */
export async function choosePort(): Promise<boolean> {
  const s = web()
  if (!s) return true
  return s.requestPort().then(async (p) => { await letGo(); chosen = p; return true }, () => false)
}
let chosen: Port | null = null
export async function letGo() {
  const o = opened
  opened = null
  await o?.port.close().catch(() => {})
}

/** Sends (base64) and returns what came (base64). One at a time. */
export function ask(id: number | null, conn: Partial<Conn>, send: string, { wait, silence = 0 }: { wait: number; silence?: number }): Promise<string> {
  const job = async () => {
    if (wire() === 'app') {
      const port = (id ? '' : String(conn.port ?? '')) || await portFor(id)
      const r = await app<{ raw: number[] }>({ do: 'ask', conn: { ...conn, port }, send: [...from64(send)], wait, silence })
      return to64(Uint8Array.from(r.raw))
    }
    return browserAsk(conn, from64(send), wait, silence)
  }
  const next = turn.then(job, job)
  turn = next.catch(() => {})
  return next
}

async function browserAsk(c: Partial<Conn>, send: Uint8Array, wait: number, silence: number): Promise<string> {
  const s = web()
  if (!s) throw say('noWire')
  const port = chosen ?? (await s.getPorts())[0]
  if (!port) throw say('pickPort')
  chosen = port
  const options = { baudRate: c.baud ?? 9600, dataBits: c.bits ?? 8, stopBits: c.stop ?? 1, parity: c.parity === 'E' ? 'even' : c.parity === 'O' ? 'odd' : 'none', flowControl: c.flow === 'hw' ? 'hardware' : 'none' }
  const how = JSON.stringify(options)
  if (opened?.port !== port || opened.how !== how || !port.readable) {
    await letGo()
    await port.open(options).catch(() => { throw say('portBusy') })
    opened = { port, how }
  }
  const reader = port.readable!.getReader(), got: number[] = []
  const end = setTimeout(() => reader.cancel().catch(() => {}), wait)
  let quiet = 0
  try {
    if (send.length) { const w = port.writable!.getWriter(); await w.write(send); w.releaseLock() }
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      got.push(...value)
      const last = got.findLast((b) => b !== 32)
      clearTimeout(quiet)
      if (last === 13 || last === 10 || last === 3) {
        if (!silence) break
        quiet = window.setTimeout(() => reader.cancel().catch(() => {}), silence)
      }
    }
  } catch { await letGo(); throw say('portFell') } finally { clearTimeout(end); clearTimeout(quiet); try { reader.releaseLock() } catch { /* gone */ } }
  return to64(Uint8Array.from(got))
}

const command = (i: Instrument, q: string) => to64(new TextEncoder().encode(`${(i.quantities.find((x) => x.name === q) ?? i.quantities[0])?.command ?? ''}\n`))

/** What it shows now; nothing is kept. */
export async function peek(i: Instrument, quantity: string): Promise<Said> {
  const raw = i.where === 'here' ? await ask(i.id, i.conn, i.talk.peek ?? command(i, quantity), { wait: 1500 }) : undefined
  return api<Said>(`/instruments/${i.id}/peek`, { json: { quantity, raw } })
}
/** Takes the reading for good. */
export async function take(i: Instrument, quantity: string, moving = false): Promise<Measure> {
  const raw = i.where === 'here' ? await ask(i.id, i.conn, i.talk.read ?? command(i, quantity), i.listens ? { wait: 60_000, silence: 400 } : { wait: 12_000 }) : undefined
  return api<Measure>(`/instruments/${i.id}/measures`, { json: { quantity, raw, moving } })
}
export async function tare(i: Instrument, what: 'tare' | 'zero'): Promise<void> {
  if (i.where === 'here') await ask(i.id, i.conn, i.talk[what], { wait: 1200 })
  else await api(`/instruments/${i.id}/do/${what}`, { method: 'POST' })
}
export const saying = (m: { text: string; unit: string }, lang: string) => `${lang === 'pt-BR' ? m.text.replace('.', ',') : m.text}${m.unit ? ` ${m.unit}` : ''}`
