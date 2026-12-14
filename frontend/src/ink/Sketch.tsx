// The drawing block of a text page: one sheet (sheet.ts) with its tools.
import { Text } from '@mantine/core'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { decode, encode, Ink, type Paper, type Sheet } from './sheet'
import { SheetView, Tools } from './tools'
import type { Under } from './under'

// Writing goes to the page a moment after the pen rests, so saving never competes with it.
const REST_MS = 900
const waiting = new Set<() => void>()
/** Hands over what was just drawn. Call before reading the page's content. */
export const flushInk = () => { for (const f of [...waiting]) f() }

export interface SketchData { ink: string; height: number; paper: string; bg: string; words: string }
/** A drawing over a picture. */
export const over = (u: Under): Partial<SketchData> => ({ bg: u.url, words: u.words ?? '', height: Math.min(3200, u.height), paper: 'plain' })

export default function Sketch({ data, editable, onChange, onMore }: {
  data: SketchData; editable: boolean; onChange: (d: SketchData) => void; /** the other pages of a PDF go in new blocks */ onMore: (p: Under[]) => void
}) {
  const { t } = useTranslation()
  const [ink] = useState(() => new Ink(decode(data.ink), data.height, data.paper as Paper, data.bg, data.words))
  const sheet = useRef<Sheet | null>(null)
  const sent = useRef(data)
  const latest = useRef(onChange)
  latest.current = onChange
  const [, again] = useState(0)

  useEffect(() => {
    let timer = 0
    const flush = () => {
      window.clearTimeout(timer)
      waiting.delete(flush)
      sent.current = { ink: encode(ink.strokes), height: ink.height, paper: ink.paper, bg: ink.bg, words: ink.words }
      latest.current(sent.current)
      again((n) => n + 1)
    }
    // between two letters nothing else happens: not even the undo button is refreshed
    const rest = () => { if (sheet.current?.writing) timer = window.setTimeout(rest, REST_MS); else flush() }
    ink.changed = (kind) => {
      if (kind !== 'ink' || !waiting.has(flush)) again((n) => n + 1)
      waiting.add(flush)
      window.clearTimeout(timer)
      timer = window.setTimeout(rest, REST_MS)
    }
    return () => { if (waiting.has(flush)) flush(); ink.changed = () => {} }
  }, [ink])

  // changed from outside (undo of the page)
  useEffect(() => {
    const now = sent.current
    if (data.ink === now.ink && data.height === now.height && data.paper === now.paper && data.bg === now.bg) return
    if (waiting.size) return // our own newer strokes are on the way
    sent.current = data
    Object.assign(ink, { strokes: decode(data.ink), height: data.height, paper: data.paper as Paper, bg: data.bg, words: data.words, past: [], future: [] })
    ink.shown?.()
    again((n) => n + 1)
  }, [data, ink])

  return (
    <div className="ink-block" contentEditable={false}>
      {editable && <Tools paper={ink.paper} onPaper={(p) => ink.setPaper(p)} undo={ink.past.length ? () => ink.undo() : null} redo={ink.future.length ? () => ink.redo() : null} onPaste={(s) => sheet.current?.paste(s)}
        onUnder={(p) => {
          if (ink.bg || ink.strokes.length) { onMore(p); return } // what is already here stays as it is
          ink.paper = 'plain'
          ink.setUnder(p[0].url, over(p[0]).height, p[0].words)
          if (p.length > 1) onMore(p.slice(1))
        }} onClear={ink.bg ? () => ink.setUnder('') : null} />}
      <div className="ink-frame"><SheetView data={ink} editable={editable} grows pans sheetRef={(s) => { sheet.current = s }} /></div>
      {editable && !isSecureContext && <Text size="xs" c="orange" mt={4} className="no-print">{t('ink.insecure')}</Text>}
    </div>
  )
}
