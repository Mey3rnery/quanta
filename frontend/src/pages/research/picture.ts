// Saves what is on the screen as an image: PNG for slides, SVG for papers.
import { attempt } from './usePlan'

export interface Shot { el: HTMLElement; width: number; height: number; style?: Partial<CSSStyleDeclaration> }

export async function saveImage(shot: Shot, name: string, kind: 'png' | 'svg') {
  const { toPng, toSvg } = await import('html-to-image')
  const dark = document.documentElement.getAttribute('data-mantine-color-scheme') === 'dark'
  // a picture wider than this is refused by some browsers
  const pixelRatio = Math.min(2, 15000 / Math.max(shot.width, shot.height))
  const url = await attempt((kind === 'png' ? toPng : toSvg)(shot.el, { width: shot.width, height: shot.height, pixelRatio, backgroundColor: dark ? '#1a1b1e' : '#ffffff', style: shot.style, skipFonts: true,
    filter: (n) => !(n instanceof HTMLElement && n.dataset.noprint !== undefined) }))
  if (!url) return
  const a = document.createElement('a')
  a.href = url
  a.download = `${name.replace(/[\\/:*?"<>|]+/g, ' ').trim() || 'plano'}.${kind}`
  a.click()
}
