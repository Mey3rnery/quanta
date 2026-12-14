/// <reference lib="webworker" />
// Classical Monte Carlo for Ising, XY and Heisenberg spins on 2D and 3D lattices, in the browser.
// Energy E = −J Σ⟨ij⟩ Sᵢ·Sⱼ − h Σ Sᵢ(field axis), T in units of |J|/k_B.
// Updates: Metropolis (single spin) or Wolff (cluster; only without field, much faster near T_c).
// Antiferromagnets (J < 0) on bipartite lattices use the staggered magnetisation; on frustrated lattices
// (triangular, fcc) the plain one, and there is no simple order parameter.

export type Lattice = 'square' | 'triangular' | 'honeycomb' | 'sc' | 'bcc' | 'fcc'
export type Model = 'ising' | 'xy' | 'heisenberg'
export interface McParams {
  model: Model
  lattice: Lattice
  algo: 'metropolis' | 'wolff'
  L: number
  J: number
  h: number
  tMin: number
  tMax: number
  nT: number
  therm: number
  meas: number
  seed: number
}
export interface McRow { T: number; E: number; M: number; chi: number; C: number; U4: number; acc: number }
export type McMsg = { type: 'row'; row: McRow; snap?: Int8Array; done: number } | { type: 'done' }

export const LATTICES: Record<Lattice, { dim: 2 | 3; z: number; bipartite: boolean; basis: number }> = {
  square: { dim: 2, z: 4, bipartite: true, basis: 1 },
  triangular: { dim: 2, z: 6, bipartite: false, basis: 1 },
  honeycomb: { dim: 2, z: 3, bipartite: true, basis: 2 },
  sc: { dim: 3, z: 6, bipartite: true, basis: 1 },
  bcc: { dim: 3, z: 8, bipartite: true, basis: 2 },
  fcc: { dim: 3, z: 12, bipartite: false, basis: 1 },
}

function rng(seed: number) {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

/** Neighbour table (periodic, L cells per axis) and sublattice sign. */
export function build(lattice: Lattice, L: number) {
  const { dim, z, basis } = LATTICES[lattice]
  const cells = dim === 2 ? L * L : L * L * L
  const N = cells * basis
  const nb = new Int32Array(N * z)
  const sg = new Int8Array(N)
  const cell = (x: number, y: number, w: number) => ((x + L) % L) + ((y + L) % L) * L + (dim === 3 ? ((w + L) % L) * L * L : 0)
  // offsets [dx, dy, dz, target sublattice] for each source sublattice
  const off: number[][][] = {
    square: [[[1, 0, 0, 0], [-1, 0, 0, 0], [0, 1, 0, 0], [0, -1, 0, 0]]],
    triangular: [[[1, 0, 0, 0], [-1, 0, 0, 0], [0, 1, 0, 0], [0, -1, 0, 0], [1, -1, 0, 0], [-1, 1, 0, 0]]],
    honeycomb: [[[0, 0, 0, 1], [-1, 0, 0, 1], [0, -1, 0, 1]], [[0, 0, 0, 0], [1, 0, 0, 0], [0, 1, 0, 0]]],
    sc: [[[1, 0, 0, 0], [-1, 0, 0, 0], [0, 1, 0, 0], [0, -1, 0, 0], [0, 0, 1, 0], [0, 0, -1, 0]]],
    // body centre B of cell (x,y,z) touches the 8 corners A at (x..x+1, y..y+1, z..z+1)
    bcc: [
      [0, -1].flatMap((a) => [0, -1].flatMap((b) => [0, -1].map((c) => [a, b, c, 1]))),
      [0, 1].flatMap((a) => [0, 1].flatMap((b) => [0, 1].map((c) => [a, b, c, 0]))),
    ],
    // primitive fcc cell: the 12 neighbours are ±a1, ±a2, ±a3, ±(a1−a2), ±(a1−a3), ±(a2−a3)
    fcc: [[[1, 0, 0, 0], [-1, 0, 0, 0], [0, 1, 0, 0], [0, -1, 0, 0], [0, 0, 1, 0], [0, 0, -1, 0],
      [1, -1, 0, 0], [-1, 1, 0, 0], [1, 0, -1, 0], [-1, 0, 1, 0], [0, 1, -1, 0], [0, -1, 1, 0]]],
  }[lattice]
  for (let c = 0; c < cells; c++) {
    const x = c % L, y = Math.floor(c / L) % L, w = dim === 3 ? Math.floor(c / (L * L)) : 0
    for (let s = 0; s < basis; s++) {
      const i = c * basis + s
      off[s].forEach(([dx, dy, dw, t], k) => { nb[i * z + k] = cell(x + dx, y + dy, w + dw) * basis + t })
      sg[i] = basis === 2 ? (s === 0 ? 1 : -1) : (x + y + w) % 2 === 0 ? 1 : -1
    }
  }
  return { N, z, nb, sg }
}

self.onmessage = (ev: MessageEvent<McParams>) => {
  const p = ev.data
  const r = rng(p.seed)
  const { N, z, nb, sg } = build(p.lattice, p.L)
  const info = LATTICES[p.lattice]
  const stag = p.J < 0 && info.bipartite
  const nc = p.model === 'ising' ? 1 : p.model === 'xy' ? 2 : 3 // spin components; the field acts on the last one
  const S = new Float64Array(N * nc)
  const randUnit = (out: number[]) => {
    if (nc === 1) { out[0] = r() < 0.5 ? 1 : -1; return }
    if (nc === 2) { const a = 2 * Math.PI * r(); out[0] = Math.cos(a); out[1] = Math.sin(a); return }
    const c = 2 * r() - 1, ph = 2 * Math.PI * r(), sn = Math.sqrt(1 - c * c)
    out[0] = sn * Math.cos(ph); out[1] = sn * Math.sin(ph); out[2] = c
  }
  const u = [0, 0, 0]
  for (let i = 0; i < N; i++) { randUnit(u); for (let a = 0; a < nc; a++) S[i * nc + a] = u[a] }
  const wolff = p.algo === 'wolff' && p.h === 0
  const inCluster = new Uint8Array(N)
  const stack = new Int32Array(N)
  let step = 0.6
  const temps = Array.from({ length: p.nT }, (_, k) => (p.nT === 1 ? p.tMax : p.tMax - (k * (p.tMax - p.tMin)) / (p.nT - 1)))

  const metropolis = (beta: number) => {
    let acc = 0
    const loc = [0, 0, 0], d = [0, 0, 0], nw = [0, 0, 0]
    for (let n = 0; n < N; n++) {
      const i = (r() * N) | 0
      for (let a = 0; a < nc; a++) loc[a] = 0
      for (let q = 0; q < z; q++) { const j = nb[i * z + q]; for (let a = 0; a < nc; a++) loc[a] += S[j * nc + a] }
      for (let a = 0; a < nc; a++) loc[a] *= p.J
      loc[nc - 1] += p.h
      if (nc === 1) {
        const dE = 2 * S[i] * loc[0]
        if (dE <= 0 || r() < Math.exp(-beta * dE)) { S[i] = -S[i]; acc++ }
        continue
      }
      randUnit(d)
      let len = 0
      for (let a = 0; a < nc; a++) { nw[a] = S[i * nc + a] + step * d[a]; len += nw[a] * nw[a] }
      len = Math.sqrt(len)
      let dE = 0
      for (let a = 0; a < nc; a++) { nw[a] /= len; dE -= (nw[a] - S[i * nc + a]) * loc[a] }
      if (dE <= 0 || r() < Math.exp(-beta * dE)) { for (let a = 0; a < nc; a++) S[i * nc + a] = nw[a]; acc++ }
    }
    return acc / N
  }

  // Wolff: reflect spins about the plane ⊥ to a random axis e; bond i–j added with 1 − exp(min(0, −2βJ (e·Sᵢ)(e·Sⱼ)))
  // (any sign of J: frustrated lattices stay correct, just slower). Returns the flipped fraction for the table.
  const wolffSweep = (beta: number) => {
    let flipped = 0
    const e = [0, 0, 0]
    while (flipped < N) {
      randUnit(e)
      if (nc === 1) e[0] = 1
      const seed = (r() * N) | 0
      let top = 0
      stack[top++] = seed
      inCluster[seed] = 1
      const members: number[] = [seed]
      while (top) {
        const i = stack[--top]
        let pi = 0
        for (let a = 0; a < nc; a++) pi += e[a] * S[i * nc + a]
        for (let q = 0; q < z; q++) {
          const j = nb[i * z + q]
          if (inCluster[j]) continue
          let pj = 0
          for (let a = 0; a < nc; a++) pj += e[a] * S[j * nc + a]
          const x = -2 * beta * p.J * pi * pj
          if (x < 0 && r() < 1 - Math.exp(x)) { inCluster[j] = 1; stack[top++] = j; members.push(j) }
        }
      }
      for (const i of members) {
        let pi = 0
        for (let a = 0; a < nc; a++) pi += e[a] * S[i * nc + a]
        for (let a = 0; a < nc; a++) S[i * nc + a] -= 2 * pi * e[a]
        inCluster[i] = 0
      }
      flipped += members.length
    }
    return flipped / N
  }

  temps.forEach((T, k) => {
    const beta = 1 / T
    const sweep = () => (wolff ? wolffSweep(beta) : metropolis(beta))
    for (let n = 0; n < p.therm; n++) {
      const a = sweep()
      if (!wolff && nc > 1) step = Math.min(2, Math.max(0.05, step * (a > 0.5 ? 1.05 : 0.95))) // acceptance near 50 %
    }
    let e1 = 0, e2 = 0, m1 = 0, m2 = 0, m4 = 0, acc = 0
    const M = [0, 0, 0]
    for (let n = 0; n < p.meas; n++) {
      acc += sweep()
      let E = 0
      M[0] = M[1] = M[2] = 0
      for (let i = 0; i < N; i++) {
        let dot = 0
        for (let q = 0; q < z; q++) { const j = nb[i * z + q]; for (let a = 0; a < nc; a++) dot += S[i * nc + a] * S[j * nc + a] }
        E += -0.5 * p.J * dot - p.h * S[i * nc + nc - 1] // each bond counted twice
        const f = stag ? sg[i] : 1
        for (let a = 0; a < nc; a++) M[a] += f * S[i * nc + a]
      }
      const m = Math.hypot(M[0], M[1], M[2]) / N
      e1 += E; e2 += E * E; m1 += m; m2 += m * m; m4 += m * m * m * m
    }
    const n = p.meas
    e1 /= n; e2 /= n; m1 /= n; m2 /= n; m4 /= n
    const row: McRow = { T, E: e1 / N, M: m1, chi: (N * (m2 - m1 * m1)) / T, C: (e2 - e1 * e1) / (N * T * T), U4: 1 - m4 / (3 * m2 * m2), acc: acc / n }
    let snap: Int8Array | undefined
    if (p.lattice === 'square' || p.lattice === 'triangular') snap = Int8Array.from({ length: N }, (_, i) => Math.round(S[i * nc + nc - 1] * 100))
    postMessage({ type: 'row', row, snap, done: (k + 1) / temps.length } satisfies McMsg)
  })
  postMessage({ type: 'done' } satisfies McMsg)
}
