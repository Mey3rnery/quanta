// What can lie under the writing: a photo, the pages of a PDF, a chart. Each becomes a picture on the server, and the sheet
// keeps its address. Everything goes through a canvas first, so a phone photo is already turned the right way up.
import { api } from '../api'
import { WIDTH } from './sheet'

/** height: how tall it is on a sheet of the usual width */
export interface Under { url: string; height: number; /** the text of the page of a PDF, for the search */ words?: string }

const MAX_PAGES = 300

async function store(c: HTMLCanvasElement, name: string, type = 'image/jpeg'): Promise<Under> {
  const blob = await new Promise<Blob>((ok, no) => c.toBlob((b) => (b ? ok(b) : no(new Error('canvas'))), type, 0.9))
  const height = Math.round((c.height * WIDTH) / c.width)
  c.width = c.height = 0
  const body = new FormData()
  body.append('file', new File([blob], `${name}.${type === 'image/png' ? 'png' : 'jpg'}`, { type }))
  return { url: (await api<{ url: string }>('/notebook-files', { body })).url, height }
}

function sheetOf(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const c = document.createElement('canvas')
  c.width = Math.round(w); c.height = Math.round(h)
  const g = c.getContext('2d')!
  g.fillStyle = '#fff'
  g.fillRect(0, 0, c.width, c.height)
  return [c, g]
}

export async function fromFile(file: File, progress: (done: number, total: number) => void = () => {}): Promise<Under[]> {
  const name = file.name.replace(/\.\w+$/, '')
  if (file.type !== 'application/pdf' && !/\.pdf$/i.test(file.name)) {
    const im = await createImageBitmap(file)
    const k = Math.min(1, 2400 / Math.max(im.width, im.height))
    const [c, g] = sheetOf(im.width * k, im.height * k)
    g.drawImage(im, 0, 0, c.width, c.height)
    im.close()
    return [await store(c, name, file.type === 'image/png' ? 'image/png' : 'image/jpeg')]
  }
  const [pdfjs, { default: worker }] = await Promise.all([import('pdfjs-dist'), import('pdfjs-dist/build/pdf.worker.min.mjs?url')])
  pdfjs.GlobalWorkerOptions.workerSrc = worker
  const task = pdfjs.getDocument({ data: await file.arrayBuffer() })
  const doc = await task.promise
  const total = Math.min(doc.numPages, MAX_PAGES), out: Under[] = []
  try {
    for (let n = 1; n <= total; n++) {
      progress(n, total)
      const page = await doc.getPage(n)
      const viewport = page.getViewport({ scale: 1700 / page.getViewport({ scale: 1 }).width })
      const [c] = sheetOf(viewport.width, viewport.height)
      await page.render({ canvas: c, viewport }).promise
      const words = (await page.getTextContent()).items.map((i) => ('str' in i ? i.str + (i.hasEOL ? ' ' : '') : '')).join('').replace(/\s+/g, ' ').slice(0, 12000)
      out.push({ ...(await store(c, `${name}-${n}`)), words })
      page.cleanup()
    }
  } finally { await task.destroy() }
  return out
}

/** A chart as it is on the screen, but always in the light colors: it goes on white paper. */
export async function fromSvg(svg: SVGSVGElement, name: string): Promise<Under> {
  const root = document.documentElement, scheme = root.getAttribute('data-mantine-color-scheme')
  const copy = svg.cloneNode(true) as SVGSVGElement
  root.setAttribute('data-mantine-color-scheme', 'light')
  try { // outside the page there is no style sheet: every element takes its own look with it
    const from = [svg, ...svg.querySelectorAll('*')], to = [copy, ...copy.querySelectorAll('*')]
    from.forEach((el, i) => {
      const s = getComputedStyle(el)
      for (const p of ['fill', 'stroke', 'stroke-width', 'stroke-dasharray', 'stroke-linejoin', 'stroke-linecap', 'opacity', 'font-size', 'font-family', 'font-weight', 'text-anchor']) (to[i] as SVGElement).style.setProperty(p, s.getPropertyValue(p))
    })
  } finally { if (scheme) root.setAttribute('data-mantine-color-scheme', scheme) }
  copy.setAttribute('xmlns', 'http://www.w3.org/2000/svg')
  const w = svg.clientWidth || svg.width.baseVal.value, h = svg.clientHeight || svg.height.baseVal.value
  const im = new Image()
  im.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(new XMLSerializer().serializeToString(copy))}`
  await im.decode()
  const k = 1800 / w, [c, g] = sheetOf(w * k, h * k)
  g.drawImage(im, 0, 0, c.width, c.height)
  return store(c, name, 'image/png')
}

/** Opens the file window. Call from a tap or a key. */
export function pickFile(): Promise<File | null> {
  return new Promise((ok) => {
    const i = document.createElement('input')
    i.type = 'file'
    i.accept = 'image/*,application/pdf'
    i.onchange = () => ok(i.files?.[0] ?? null)
    i.oncancel = () => ok(null)
    i.click()
  })
}
