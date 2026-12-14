import { AMOUNT, MASS, VOLUME } from './chem'

const UNITS = [...Object.keys({ ...MASS, ...VOLUME, ...AMOUNT }), 'un']
const SAME: Record<string, string> = { ml: 'mL', l: 'L', ul: 'µL', ug: 'µg', umol: 'µmol' }

/** "acetona 2,5 g" typed after the @ → what to look for and how much was used */
export function readQuick(query: string): { name: string; amount: number; unit: string } | null {
  const m = /^(.*\S)\s+(\d+(?:[.,]\d+)?)\s*([a-zA-Zµμ]+)$/.exec(query.trim())
  if (!m) return null
  const u = m[3].replace('μ', 'µ'), unit = UNITS.includes(u) ? u : SAME[u.toLowerCase()], amount = Number(m[2].replace(',', '.'))
  return unit && amount > 0 ? { name: m[1], amount, unit } : null
}
