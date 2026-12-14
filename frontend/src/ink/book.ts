// A handwriting notebook: a page whose content is a pile of sheets instead of text blocks. No React here.
// It is stored like any page (drafts, revisions, signed hash), as a list of `sheet` blocks. A sheet that is done becomes a file
// named by its content, and the page keeps its address and SHA-256: a long notebook doesn't send everything again at each save.
import { api } from '../api'
import i18next from 'i18next'
import { refUrl } from '../components/links'
import type { Under } from './under'
import { decode, encode, Ink, type Paper, type Stroke } from './sheet'

export const SHEET_HEIGHT = 1131 // A4
const SMALL = 1500 // characters: not worth a file

export interface Chip { kind: string; id: number; label: string; x: number; y: number }
interface Props { ink?: string; src?: string; sha?: string; paper: string; bg?: string; words?: string; title?: string; links?: Chip[] }
interface SheetBlock { id: string; type: 'sheet'; props: Props; children: [] }

export interface Leaf {
  id: string; ink: Ink; title: string; links: Chip[]
  /** the file with the strokes `saved`; null = the file was not read yet */
  file: { src: string; sha: string } | null
  saved: Stroke[] | null
  touched: number
}

const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(6)), (b) => b.toString(16).padStart(2, '0')).join('')
const blank = (paper: Paper): Leaf => ({ id: newId(), ink: new Ink([], SHEET_HEIGHT, paper), title: '', links: [], file: null, saved: null, touched: 0 })
const block = (l: Leaf, props: Props): SheetBlock => ({ id: l.id, type: 'sheet', props, children: [] })
const used = (l: Leaf) => !!(l.ink.bg || l.ink.strokes.length || (l.file && !l.saved) || l.links.length || l.title)

export const emptyBook = () => JSON.stringify([block(blank('ruled'), { paper: 'ruled' })])
export const isBook = (blocks: string) => { try { return blocks.includes('"sheet"') && (JSON.parse(blocks) as { type: string }[])[0]?.type === 'sheet' } catch { return false } }
export const sheetHash = (id: string, b?: readonly number[]) => `#folha-${id}${b ? `-${b.map(Math.round).join('-')}` : ''}`
export function readHash(hash: string): { id: string; box: number[] | null } | null {
  const m = /^#folha-([\w]+?)(?:-(\d+)-(\d+)-(\d+)-(\d+))?$/.exec(hash)
  return m && { id: m[1], box: m[2] ? m.slice(2).map(Number) : null }
}

export class Book {
  leaves: Leaf[]
  /** sheets in the order they were changed, for one undo over the whole notebook */
  private past: Leaf[] = []
  private future: Leaf[] = []
  /** `shape`: sheets were added or removed, or something around the ink changed */
  changed: (what: 'ink' | 'shape') => void = () => {}

  constructor(blocks: string) {
    this.leaves = (JSON.parse(blocks) as SheetBlock[]).filter((b) => b.type === 'sheet').map(({ id, props: p }) => {
      const strokes = decode(p.ink ?? '')
      return this.watch({
        id, ink: new Ink(strokes, SHEET_HEIGHT, p.paper as Paper, p.bg, p.words), title: p.title ?? '', links: p.links ?? [],
        file: p.src ? { src: p.src, sha: p.sha ?? '' } : null, saved: p.src ? null : strokes, touched: 0,
      })
    })
  }

  private watch(l: Leaf): Leaf {
    l.ink.changed = (kind) => {
      l.touched = Date.now()
      if (kind === 'ink') { this.past.push(l); this.future = [] }
      this.changed(kind === 'ink' && this.leaves[this.leaves.length - 1] !== l ? 'ink' : 'shape')
    }
    return l
  }

  /** There is always a clean sheet after the last one written on. */
  extend() { const last = this.leaves[this.leaves.length - 1]; if (used(last)) this.leaves = [...this.leaves, this.watch(blank(last.ink.bg ? 'ruled' : last.ink.paper))] }
  insert(after: Leaf): Leaf {
    const l = this.watch(blank(after.ink.paper)), i = this.leaves.indexOf(after) + 1
    this.leaves = [...this.leaves.slice(0, i), l, ...this.leaves.slice(i)]
    this.changed('shape')
    return l
  }
  /** A sheet over each picture: the first one on `at` if it is clean, the others after it. */
  under(at: Leaf, pages: Under[]): Leaf {
    let last = at, first: Leaf | null = null
    for (const { url, words } of pages) {
      const l: Leaf = !first && !used(at) ? at : this.watch(blank('plain'))
      if (l !== at) { const i = this.leaves.indexOf(last) + 1; this.leaves = [...this.leaves.slice(0, i), l, ...this.leaves.slice(i)] }
      l.ink.paper = 'plain'
      l.ink.bg = url
      l.ink.words = words ?? ''
      l.ink.shown?.()
      first ??= l
      last = l
    }
    this.changed('shape')
    return first ?? at
  }
  /** Returns how to put it back. */
  remove(l: Leaf): () => void {
    const i = this.leaves.indexOf(l)
    this.leaves = this.leaves.filter((x) => x !== l)
    if (!this.leaves.length) this.leaves = [this.watch(blank(l.ink.paper))]
    this.changed('shape')
    return () => { this.leaves = [...this.leaves.slice(0, i), l, ...this.leaves.slice(i)]; this.changed('shape') }
  }
  set(l: Leaf, v: Partial<Pick<Leaf, 'title' | 'links'>>) { Object.assign(l, v); this.changed('shape') }

  private step(from: Leaf[], to: Leaf[], how: 'undo' | 'redo'): Leaf | null {
    let l = from.pop()
    while (l && !this.leaves.includes(l)) l = from.pop() // its sheet was removed
    if (!l) return null
    to.push(l)
    l.ink[how]()
    return l
  }
  undo() { return this.step(this.past, this.future, 'undo') }
  redo() { return this.step(this.future, this.past, 'redo') }
  get canUndo() { return this.past.length > 0 }
  get canRedo() { return this.future.length > 0 }

  // ------------------------------------------------ saving

  async load(l: Leaf): Promise<void> {
    if (l.saved || !l.file) return
    const r = await fetch(l.file.src)
    if (!r.ok) throw new Error(String(r.status))
    const strokes = decode(await r.text())
    if (l.saved) return
    l.ink.strokes = l.saved = strokes
    l.ink.shown?.()
  }

  blocks(): string {
    let n = this.leaves.length
    while (n > 1 && !used(this.leaves[n - 1])) n-- // clean sheets at the end are not worth keeping
    return JSON.stringify(this.leaves.slice(0, n).map((l) => {
      const same = l.file && (!l.saved || l.saved === l.ink.strokes)
      return block(l, {
        ...(same ? l.file! : l.ink.strokes.length ? { ink: encode(l.ink.strokes) } : {}),
        paper: l.ink.paper, ...(l.ink.bg ? { bg: l.ink.bg, ...(l.ink.words ? { words: l.ink.words } : {}) } : {}), ...(l.title ? { title: l.title } : {}), ...(l.links.length ? { links: l.links } : {}),
      })
    }))
  }

  /** The text copy: search finds the titles, and the server reads the links from it (notebook/refs.py). */
  static markdown(blocks: string): string {
    return (JSON.parse(blocks) as SheetBlock[]).map(({ props: p }, i) => {
      const links = (p.links ?? []).map((c) => `- [${c.label.replace(/[[\]]/g, '')}](${refUrl(c.kind, c.id)})`)
      const title = `✏️ ${i18next.t('ink.sheet', { n: i + 1 })}${p.title ? `: ${p.title}` : ''}`
      return [`## ${title}`, ...(links.length ? [links.join('\n')] : [])].join('\n\n')
    }).join('\n\n')
  }

  /** Turns into files the sheets left alone for a while. If it fails they stay inside the page: nothing is lost. */
  async pack(idle: number): Promise<void> {
    for (const l of this.leaves) {
      const { strokes } = l.ink
      if (!l.touched || Date.now() - l.touched < idle || l.saved === strokes && l.file) continue
      const text = encode(strokes)
      if (text.length < SMALL) continue
      const body = new FormData()
      body.append('file', new File([text], 'folha.json', { type: 'application/json' }))
      try {
        const f = await api<{ url: string; sha256: string }>('/notebook-files', { body })
        l.file = { src: f.url, sha: f.sha256 }
        l.saved = strokes
      } catch { return }
    }
  }
}
