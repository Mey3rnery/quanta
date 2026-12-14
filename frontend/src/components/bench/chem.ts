// Chemistry of the bench: molar mass from a formula, units, and what to weigh. No React here.

/** IUPAC abridged standard atomic weights (2021), g/mol; the longest-lived isotope for the ones without one. */
const WEIGHT: Record<string, number> = Object.fromEntries('H 1.008 He 4.0026 Li 6.94 Be 9.0122 B 10.81 C 12.011 N 14.007 O 15.999 F 18.998 Ne 20.180 Na 22.990 Mg 24.305 Al 26.982 Si 28.085 P 30.974 S 32.06 Cl 35.45 Ar 39.95 K 39.098 Ca 40.078 Sc 44.956 Ti 47.867 V 50.942 Cr 51.996 Mn 54.938 Fe 55.845 Co 58.933 Ni 58.693 Cu 63.546 Zn 65.38 Ga 69.723 Ge 72.630 As 74.922 Se 78.971 Br 79.904 Kr 83.798 Rb 85.468 Sr 87.62 Y 88.906 Zr 91.224 Nb 92.906 Mo 95.95 Tc 97 Ru 101.07 Rh 102.91 Pd 106.42 Ag 107.87 Cd 112.41 In 114.82 Sn 118.71 Sb 121.76 Te 127.60 I 126.90 Xe 131.29 Cs 132.91 Ba 137.33 La 138.91 Ce 140.12 Pr 140.91 Nd 144.24 Pm 145 Sm 150.36 Eu 151.96 Gd 157.25 Tb 158.93 Dy 162.50 Ho 164.93 Er 167.26 Tm 168.93 Yb 173.05 Lu 174.97 Hf 178.49 Ta 180.95 W 183.84 Re 186.21 Os 190.23 Ir 192.22 Pt 195.08 Au 196.97 Hg 200.59 Tl 204.38 Pb 207.2 Bi 208.98 Po 209 At 210 Rn 222 Fr 223 Ra 226 Ac 227 Th 232.04 Pa 231.04 U 238.03 Np 237 Pu 244 Am 243'.split(' ').reduce<[string, number][]>((l, x, i, a) => (i % 2 ? l : [...l, [x, Number(a[i + 1])]]), []))

export type Atoms = Record<string, number>
const SUB = '₀₁₂₃₄₅₆₇₈₉'

/** "Fe(NO3)3·9H2O", "La0.7Sr0.3MnO3" → how many of each atom; null when it isn't a formula. */
export function atoms(formula: string): Atoms | null {
  const s = formula.replace(/[₀-₉]/g, (c) => String(SUB.indexOf(c))).replace(/\s/g, '').replace(/,/g, '.')
    .replace(/[.*•⋅∙]\s*(\d*(?:\.\d+)?)H2O/g, '·$1H2O') // the point before the water of a hydrate
  if (!s) return null
  const out: Atoms = {}
  for (const part of s.split('·')) {
    const [, times, rest] = /^(\d*(?:\.\d+)?)(.*)$/.exec(part)!
    let i = 0
    const number = () => { const m = /^\d*\.?\d+/.exec(rest.slice(i)); if (!m) return 1; i += m[0].length; return Number(m[0]) }
    const group = (close: string): Atoms | null => {
      const g: Atoms = {}
      while (i < rest.length) {
        const c = rest[i]
        if (c === close) { i++; return g }
        if (c === '(' || c === '[') {
          i++
          const inner = group(c === '(' ? ')' : ']')
          if (!inner) return null
          const n = number()
          for (const [el, k] of Object.entries(inner)) g[el] = (g[el] ?? 0) + k * n
          continue
        }
        const m = /^[A-Z][a-z]?/.exec(rest.slice(i))
        const el = m && (m[0] in WEIGHT ? m[0] : m[0][0] in WEIGHT ? m[0][0] : '')
        if (!el) return null
        i += el.length
        g[el] = (g[el] ?? 0) + number()
      }
      return close ? null : g
    }
    const g = group('')
    if (!g || !Object.keys(g).length) return null
    for (const [el, k] of Object.entries(g)) out[el] = (out[el] ?? 0) + k * Number(times || 1)
  }
  return out
}

export const molarMass = (formula: string): number => { const a = atoms(formula); return a ? Object.entries(a).reduce((m, [el, n]) => m + WEIGHT[el] * n, 0) : NaN }

// ---------------------------------------------------------------- units

export const MASS = { kg: 1e3, g: 1, mg: 1e-3, µg: 1e-6 }
export const VOLUME = { L: 1, mL: 1e-3, µL: 1e-6 }
export const AMOUNT = { mol: 1, mmol: 1e-3, µmol: 1e-6 }
/** molar ones in mol/L, the others in g/L */
export const CONC: Record<string, { per: 'mol' | 'mass'; f: number }> = {
  'mol/L': { per: 'mol', f: 1 }, 'mmol/L': { per: 'mol', f: 1e-3 }, 'µmol/L': { per: 'mol', f: 1e-6 },
  'g/L': { per: 'mass', f: 1 }, 'mg/mL': { per: 'mass', f: 1 }, 'mg/L': { per: 'mass', f: 1e-3 }, 'µg/mL': { per: 'mass', f: 1e-3 },
}
/** units of the same thing as this one, to choose from */
export const alike = (unit: string, molar = false): string[] => {
  const groups = [Object.keys(MASS), Object.keys(VOLUME), Object.keys(AMOUNT)], g = groups.find((x) => x.includes(unit))
  return !g ? [unit] : molar && g !== groups[1] ? [...new Set([...g, ...groups[0], ...groups[2]])] : g
}

/** g/L of a concentration; NaN when it needs a molar mass that isn't there */
export const gramsPerL = (c: number, unit: string, M: number): number => c * CONC[unit].f * (CONC[unit].per === 'mol' ? M : 1)

/** "99,5%", "0.37" or "37 % p/p" → 0..1 */
export function fraction(purity: string): number {
  const m = /(\d+(?:[.,]\d+)?)\s*(%?)/.exec(purity)
  const v = m ? Number(m[1].replace(',', '.')) : NaN
  return m && (m[2] || v > 1) ? (v > 0 && v <= 100 ? v / 100 : NaN) : v > 0 ? v : NaN
}

/** Picks the unit in which the number is easy to read on the scale or the pipette. */
export function nice(v: number, units: Record<string, number>): { v: number; unit: string } {
  const list = Object.entries(units).sort((a, b) => b[1] - a[1])
  const [unit, f] = list.find(([, x]) => Math.abs(v) / x >= 1) ?? list[list.length - 1]
  return { v: v / f, unit }
}

// ---------------------------------------------------------------- solid-state synthesis

export interface Precursor { formula: string; /** 0..1 */ purity: number; /** % weighed on top, for what evaporates */ excess: number }
const VOLATILE = new Set(['O', 'H', 'C', 'N']) // they come and go with the furnace's gas

/** Grams of each precursor for `grams` of the target, by balancing the elements that stay. */
export function batch(target: string, grams: number, list: Precursor[]): { grams: number[]; error?: 'formula' | 'missing' | 'extra' | 'balance'; element?: string } {
  const T = atoms(target), P = list.map((p) => atoms(p.formula)), fail = (error: 'formula' | 'missing' | 'extra' | 'balance', element?: string) => ({ grams: [], error, element })
  if (!T || P.some((p) => !p)) return fail('formula')
  const stays = (a: Atoms) => Object.keys(a).filter((el) => !VOLATILE.has(el))
  const need = stays(T), have = new Set(P.flatMap((p) => stays(p!)))
  const gone = need.find((el) => !have.has(el)), odd = [...have].find((el) => !need.includes(el))
  if (gone) return fail('missing', gone)
  if (odd) return fail('extra', odd)
  // least squares (normal equations), then the balance is checked: no exact solution, no answer
  const n = P.length, A = need.map((el) => P.map((p) => p![el] ?? 0)), b = need.map((el) => T[el])
  const M = P.map((_, i) => [...P.map((_, j) => A.reduce((s, r) => s + r[i] * r[j], 0)), A.reduce((s, r, k) => s + r[i] * b[k], 0)])
  for (let c = 0; c < n; c++) {
    const at = M.slice(c).reduce((best, r, i) => (Math.abs(r[c]) > Math.abs(M[best][c]) ? c + i : best), c)
    if (Math.abs(M[at][c]) < 1e-10) return fail('balance')
    ;[M[c], M[at]] = [M[at], M[c]]
    for (let r = 0; r < n; r++) if (r !== c) { const k = M[r][c] / M[c][c]; for (let j = c; j <= n; j++) M[r][j] -= k * M[c][j] }
  }
  const x = M.map((r, i) => r[n] / r[i])
  if (x.some((v) => v < -1e-9) || A.some((r, k) => Math.abs(r.reduce((s, a, j) => s + a * x[j], 0) - b[k]) > 1e-6 * Math.max(1, b[k]))) return fail('balance')
  const mol = grams / molarMass(target)
  return { grams: x.map((v, i) => v * mol * molarMass(list[i].formula) / list[i].purity * (1 + list[i].excess / 100)) }
}
