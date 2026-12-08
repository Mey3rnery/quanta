/// <reference lib="webworker" />
// Classical Monte Carlo (Metropolis) for Ising and Heisenberg spins on square / simple-cubic lattices.
// Energy E = −J Σ⟨ij⟩ Sᵢ·Sⱼ − h Σ Sᵢᶻ, T in units of |J|/k_B. Antiferromagnets (J < 0) use the staggered magnetisation.

export interface McParams {
  model: 'ising' | 'heisenberg'
  dim: 2 | 3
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

self.onmessage = (ev: MessageEvent<McParams>) => {
  const p = ev.data
  const r = rng(p.seed)
  const L = p.L
  const N = p.dim === 2 ? L * L : L * L * L
  const z = p.dim * 2
  // neighbours (periodic) and sublattice sign
  const nb = new Int32Array(N * z)
  const sg = new Int8Array(N)
  for (let i = 0; i < N; i++) {
    const x = i % L, y = Math.floor(i / L) % L, w = p.dim === 3 ? Math.floor(i / (L * L)) : 0
    const id = (a: number, b: number, c: number) => ((a + L) % L) + ((b + L) % L) * L + ((c + L) % L) * L * L
    const list = [id(x + 1, y, w), id(x - 1, y, w), id(x, y + 1, w), id(x, y - 1, w)]
    if (p.dim === 3) list.push(id(x, y, w + 1), id(x, y, w - 1))
    list.forEach((j, k) => { nb[i * z + k] = j })
    sg[i] = (x + y + w) % 2 === 0 ? 1 : -1
  }
  const stag = p.J < 0
  const temps = Array.from({ length: p.nT }, (_, k) => (p.nT === 1 ? p.tMax : p.tMax - (k * (p.tMax - p.tMin)) / (p.nT - 1)))
  if (p.model === 'ising') {
    const s = new Int8Array(N).map(() => (r() < 0.5 ? 1 : -1))
    temps.forEach((T, k) => {
      const beta = 1 / T
      // acceptance table for ΔE = 2 s (J Σ s_nb + h): Σ s_nb ∈ {−z…z}
      const sweep = () => {
        let acc = 0
        for (let n = 0; n < N; n++) {
          const i = (r() * N) | 0
          let sum = 0
          for (let q = 0; q < z; q++) sum += s[nb[i * z + q]]
          const dE = 2 * s[i] * (p.J * sum + p.h)
          if (dE <= 0 || r() < Math.exp(-beta * dE)) { s[i] = -s[i]; acc++ }
        }
        return acc / N
      }
      for (let n = 0; n < p.therm; n++) sweep()
      let e1 = 0, e2 = 0, m1 = 0, m2 = 0, m4 = 0, acc = 0
      for (let n = 0; n < p.meas; n++) {
        acc += sweep()
        let E = 0, M = 0
        for (let i = 0; i < N; i++) {
          let sum = 0
          for (let q = 0; q < z; q += 2) sum += s[nb[i * z + q]] // each bond once (the "+" neighbours)
          E += -p.J * s[i] * sum - p.h * s[i]
          M += stag ? s[i] * sg[i] : s[i]
        }
        const m = Math.abs(M) / N
        e1 += E; e2 += E * E; m1 += m; m2 += m * m; m4 += m * m * m * m
      }
      const n = p.meas
      e1 /= n; e2 /= n; m1 /= n; m2 /= n; m4 /= n
      const row: McRow = { T, E: e1 / N, M: m1, chi: (N * (m2 - m1 * m1)) / T, C: (e2 - e1 * e1) / (N * T * T), U4: 1 - m4 / (3 * m2 * m2), acc: acc / n }
      postMessage({ type: 'row', row, snap: p.dim === 2 ? s.slice() : undefined, done: (k + 1) / temps.length } satisfies McMsg)
    })
  } else {
    const sx = new Float64Array(N), sy = new Float64Array(N), sz = new Float64Array(N)
    const randUnit = () => {
      const c = 2 * r() - 1, ph = 2 * Math.PI * r(), sn = Math.sqrt(1 - c * c)
      return [sn * Math.cos(ph), sn * Math.sin(ph), c]
    }
    for (let i = 0; i < N; i++) [sx[i], sy[i], sz[i]] = randUnit()
    let step = 0.6
    temps.forEach((T, k) => {
      const beta = 1 / T
      const sweep = () => {
        let acc = 0
        for (let n = 0; n < N; n++) {
          const i = (r() * N) | 0
          let hx = 0, hy = 0, hz = 0
          for (let q = 0; q < z; q++) { const j = nb[i * z + q]; hx += sx[j]; hy += sy[j]; hz += sz[j] }
          hx *= p.J; hy *= p.J; hz = hz * p.J + p.h
          const d = randUnit()
          let nx = sx[i] + step * d[0], ny = sy[i] + step * d[1], nz = sz[i] + step * d[2]
          const len = Math.hypot(nx, ny, nz)
          nx /= len; ny /= len; nz /= len
          const dE = -((nx - sx[i]) * hx + (ny - sy[i]) * hy + (nz - sz[i]) * hz)
          if (dE <= 0 || r() < Math.exp(-beta * dE)) { sx[i] = nx; sy[i] = ny; sz[i] = nz; acc++ }
        }
        return acc / N
      }
      for (let n = 0; n < p.therm; n++) {
        const a = sweep()
        step = Math.min(2, Math.max(0.05, step * (a > 0.5 ? 1.05 : 0.95))) // keep the acceptance near 50 %
      }
      let e1 = 0, e2 = 0, m1 = 0, m2 = 0, m4 = 0, acc = 0
      for (let n = 0; n < p.meas; n++) {
        acc += sweep()
        let E = 0, Mx = 0, My = 0, Mz = 0
        for (let i = 0; i < N; i++) {
          let ax = 0, ay = 0, az = 0
          for (let q = 0; q < z; q += 2) { const j = nb[i * z + q]; ax += sx[j]; ay += sy[j]; az += sz[j] }
          E += -p.J * (sx[i] * ax + sy[i] * ay + sz[i] * az) - p.h * sz[i]
          const f = stag ? sg[i] : 1
          Mx += f * sx[i]; My += f * sy[i]; Mz += f * sz[i]
        }
        const m = Math.hypot(Mx, My, Mz) / N
        e1 += E; e2 += E * E; m1 += m; m2 += m * m; m4 += m * m * m * m
      }
      const n = p.meas
      e1 /= n; e2 /= n; m1 /= n; m2 /= n; m4 /= n
      const row: McRow = { T, E: e1 / N, M: m1, chi: (N * (m2 - m1 * m1)) / T, C: (e2 - e1 * e1) / (N * T * T), U4: 1 - m4 / (3 * m2 * m2), acc: acc / n }
      let snap: Int8Array | undefined
      if (p.dim === 2) snap = Int8Array.from(sz, (v) => Math.round(v * 100))
      postMessage({ type: 'row', row, snap, done: (k + 1) / temps.length } satisfies McMsg)
    })
  }
  postMessage({ type: 'done' } satisfies McMsg)
}
