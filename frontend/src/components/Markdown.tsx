import katex from 'katex'
import { useEffect, useRef } from 'react'
import { KATEX_MACROS } from '../latex'

/** Renders server-produced HTML (raw HTML in Markdown is escaped server-side) and typesets math. */
export default function Markdown({ html }: { html: string }) {
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    ref.current?.querySelectorAll<HTMLElement>('.math').forEach((el) => {
      katex.render(el.textContent ?? '', el, {
        displayMode: el.classList.contains('block') || el.classList.contains('display'),
        throwOnError: false,
        macros: { ...KATEX_MACROS }, // copy: KaTeX mutates the object with \gdef
        trust: false,
      })
    })
  }, [html])

  return <div ref={ref} className="md" dangerouslySetInnerHTML={{ __html: html }} />
}
