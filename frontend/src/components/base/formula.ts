// Arithmetic over the columns of a row: `[Massa] / [Volume]`, `ln([R]) * 2,5`. Never runs code: it is read and calculated here.
export const FUNCS: Record<string, (x: number) => number> = {
  sqrt: Math.sqrt, raiz: Math.sqrt, ln: Math.log, log: Math.log10, exp: Math.exp, abs: Math.abs, sin: Math.sin, sen: Math.sin, cos: Math.cos, tan: Math.tan, round: Math.round, arred: Math.round,
}
const CONST: Record<string, number> = { pi: Math.PI, π: Math.PI, e: Math.E }
const WORD = /\s*(?:\[([^\]]*)\]|(\d+(?:[.,]\d+)?(?:e[+-]?\d+)?)|([a-zπ]\w*)|(\*\*|[-+*/^()×÷·−]))/iy

export class FormulaError extends Error {}

/** `get` gives the number in a column by its name; NaN when the cell is empty. Throws FormulaError when it can't be read. */
export function calc(expr: string, get: (column: string) => number): number {
  const toks: { k: 'n' | 'f' | 'o'; v: string; n: number }[] = []
  const TOKEN = new RegExp(WORD) // its own: `get` may calculate another formula in the middle of this one
  const src = expr.trimEnd()
  while (TOKEN.lastIndex < src.length) {
    const m = TOKEN.exec(src)
    if (!m) throw new FormulaError(expr)
    if (m[1] !== undefined) toks.push({ k: 'n', v: '', n: get(m[1].trim()) })
    else if (m[2]) toks.push({ k: 'n', v: '', n: Number(m[2].replace(',', '.')) })
    else if (m[3]) {
      const w = m[3].toLowerCase()
      if (w in CONST) toks.push({ k: 'n', v: '', n: CONST[w] })
      else if (w in FUNCS) toks.push({ k: 'f', v: w, n: 0 })
      else throw new FormulaError(m[3])
    } else toks.push({ k: 'o', v: ({ '**': '^', '×': '*', '·': '*', '÷': '/', '−': '-' } as Record<string, string>)[m[4]] ?? m[4], n: 0 })
  }
  let i = 0
  const eat = (v: string) => (toks[i]?.k === 'o' && toks[i].v === v ? (i++, true) : false)
  const sum = (): number => { let a = product(); for (;;) { if (eat('+')) a += product(); else if (eat('-')) a -= product(); else return a } }
  const product = (): number => { let a = signed(); for (;;) { if (eat('*')) a *= signed(); else if (eat('/')) a /= signed(); else return a } }
  const signed = (): number => (eat('-') ? -signed() : eat('+') ? signed() : power())
  const power = (): number => { const a = atom(); return eat('^') ? a ** signed() : a }
  const atom = (): number => {
    const t = toks[i++]
    if (!t) throw new FormulaError(expr)
    if (t.k === 'n') return t.n
    if (t.k === 'f' ? eat('(') : t.v === '(') {
      const a = sum()
      if (!eat(')')) throw new FormulaError(expr)
      return t.k === 'f' ? FUNCS[t.v](a) : a
    }
    throw new FormulaError(expr)
  }
  const out = sum()
  if (i < toks.length) throw new FormulaError(expr)
  return out
}

/** 6 significant digits, with the comma of the language */
export function show(n: number, language: string): string {
  if (!Number.isFinite(n)) return ''
  const a = Math.abs(n)
  return new Intl.NumberFormat(language, a && (a < 1e-4 || a >= 1e9) ? { notation: 'scientific', maximumSignificantDigits: 6 } : { maximumSignificantDigits: 6, useGrouping: false }).format(n)
}

// ---------------------------------------------------------------- uncertainty: 10,5 ± 0,2

export interface Measure { v: number; /** standard uncertainty; 0 when none was given */ e: number }

const plain = (s: string) => { const x = s.trim().replace(/\s/g, ''); return x ? Number(x.includes(',') ? x.replace(/\./g, '').replace(',', '.') : x) : NaN }
/** "10,5 ± 0,2", "10,5 +- 2%", "10,5(2)" (the error is in the last digits), "(1,50 ± 0,03)e-6" or just "10,5" */
export function measure(text: string): Measure {
  const s = text.trim().replace(/−/g, '-')
  const pow = /^\((.+)\)\s*(?:e|[×x*]\s*10\^)\s*([+-]?\d+)$/i.exec(s)
  if (pow) { const m = measure(pow[1]), k = 10 ** Number(pow[2]); return { v: m.v * k, e: m.e * k } }
  const pm = /^(.+?)\s*(?:±|\+\/?-)\s*(.+?)\s*(%?)$/.exec(s)
  if (pm) { const v = plain(pm[1]), e = Math.abs(plain(pm[2])); return Number.isNaN(e) ? { v: NaN, e: 0 } : { v, e: pm[3] ? Math.abs(v) * e / 100 : e } }
  const par = /^([+-]?\d+(?:[.,](\d+))?)\((\d+)\)(?:e([+-]?\d+))?$/i.exec(s)
  if (par) { const k = 10 ** Number(par[4] ?? 0); return { v: plain(par[1]) * k, e: Number(par[3]) * 10 ** -(par[2]?.length ?? 0) * k } }
  return { v: plain(s), e: 0 }
}

/** How much the uncertainty of one input moves the result. Both sides are tried, so a result at a maximum isn't said to be exact. */
export function spread(f: (x: number) => number, m: Measure): number {
  const at = f(m.v), up = f(m.v + m.e) - at, down = at - f(m.v - m.e)
  const slope = (f(m.v + m.e * 1e-3) - f(m.v - m.e * 1e-3)) / 2e-3
  if (Number.isFinite(slope) && Math.abs(slope) > 1e-3 * Math.max(Math.abs(up), Math.abs(down))) return Math.abs(slope)
  const sides = [up, down].map(Math.abs).filter(Number.isFinite)
  return sides.length ? Math.max(...sides) : NaN
}

/** The error with one digit (two when it starts with 1 or 2), the value with the same decimals. */
export function showMeasure({ v, e }: Measure, language: string): string {
  if (!Number.isFinite(v) || !Number.isFinite(e)) return ''
  if (!e) return show(v, language)
  const a = Math.max(Math.abs(v), e), far = a < 1e-3 || a >= 1e6, k = far ? Math.floor(Math.log10(a)) : 0
  const V = v / 10 ** k, E = e / 10 ** k
  let d = Math.floor(Math.log10(E))
  if (Number((E / 10 ** d).toPrecision(2)) < 2.95) d -= 1
  const round = (x: number) => (d > 0 ? Math.round(x / 10 ** d) * 10 ** d : x), places = Math.min(20, Math.max(0, -d))
  const f = (x: number) => new Intl.NumberFormat(language, { minimumFractionDigits: places, maximumFractionDigits: places, useGrouping: false }).format(round(x))
  return k ? `(${f(V)} ± ${f(E)})e${k}` : `${f(V)} ± ${f(E)}`
}
