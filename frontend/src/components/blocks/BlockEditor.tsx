// Notion-like block editor for notebook entries (BlockNote), with LaTeX math and charts of datasets.
// Loaded lazily: the editor is big and most pages never need it.
// only the editor's own styles: '@blocknote/mantine/style.css' re-imports all of Mantine's CSS and overrides the app theme
import '@blocknote/mantine/blocknoteStyles.css'
import './blocks.css'
import { BlockNoteEditor, BlockNoteSchema, defaultBlockSpecs, defaultInlineContentSpecs, filterSuggestionItems, insertOrUpdateBlockForSlashMenu, type PartialBlock } from '@blocknote/core'
import { en, pt } from '@blocknote/core/locales'
import { BlockNoteView } from '@blocknote/mantine'
import { getMultiColumnSlashMenuItems, locales as columnLocales, multiColumnDropCursor, withMultiColumn } from '@blocknote/xl-multi-column'
import { createReactBlockSpec, createReactInlineContentSpec, getDefaultReactSlashMenuItems, SuggestionMenuController, useCreateBlockNote } from '@blocknote/react'
import { Anchor, Group, Loader, Modal, Popover, Select, Text, Textarea, TextInput, UnstyledButton, useComputedColorScheme } from '@mantine/core'
import { IconBulb, IconCalculator, IconChartLine, IconFileText, IconLayersLinked, IconLayoutKanban, IconMathFunction, IconNotebook, IconPhotoEdit, IconScale, IconScribble, IconSum } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import katex from 'katex'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../../api'
import { KATEX_MACROS } from '../../latex'
import Base, { Mirror, MirrorPicker } from '../base/Base'
import { fresh, isLink, read, say, sorted, total } from '../base/model'
import Bench from '../bench/Bench'
import Read, { summary } from '../../pages/instruments/Read'
import { saying } from '../../pages/instruments/wire'
import { readQuick } from '../bench/quick'
import Used, { sayUsed, usedProp } from '../bench/Used'
import DataChart from '../DataChart'
import i18next from 'i18next'
import { askUnder } from '../../ink/askUnder'
import { fromSvg } from '../../ink/under'
import Sketch, { flushInk, over } from '../../ink/Sketch'
import { RefChip, RefIcon, refUrl, searchRefs } from '../links'
import { said } from '../../said'
import { find, PageIcon, useTree } from '../../pages/notebook/tree'

function Tex({ latex, display }: { latex: string; display: boolean }) {
  const ref = useRef<HTMLSpanElement>(null)
  useEffect(() => {
    if (ref.current) katex.render(latex || '\\square', ref.current, { displayMode: display, throwOnError: false, macros: { ...KATEX_MACROS } })
  }, [latex, display])
  return <span ref={ref} />
}

// ---------------------------------------------------------------- display math block

const MathBlock = createReactBlockSpec(
  { type: 'math', propSchema: { latex: { default: '' } }, content: 'none' },
  {
    render: ({ block, editor }) => {
      const { t } = useTranslation()
      const [open, setOpen] = useState(!block.props.latex)
      const latex = block.props.latex
      return (
        <div style={{ width: '100%' }}>
          <div onClick={() => editor.isEditable && setOpen(true)} style={{ cursor: editor.isEditable ? 'pointer' : 'default', textAlign: 'center', padding: '4px 0', minHeight: 32 }}>
            {latex ? <Tex latex={latex} display /> : <Text size="sm" c="dimmed">{t('notebook.blocks.mathEmpty')}</Text>}
          </div>
          {open && editor.isEditable && (
            <Textarea autoFocus autosize minRows={1} ff="monospace" placeholder="E = mc^2" value={latex}
              onChange={(e) => editor.updateBlock(block, { props: { latex: e.currentTarget.value } })}
              onBlur={() => latex && setOpen(false)} onKeyDown={(e) => { if (e.key === 'Escape' || (e.key === 'Enter' && (e.ctrlKey || e.metaKey))) setOpen(false) }}
              description={t('notebook.blocks.mathHelp')} />
          )}
        </div>
      )
    },
    // Markdown/HTML copy: the formula between $$ so search, export and the old editor keep it
    toExternalHTML: ({ block }) => <p>{`$$${block.props.latex}$$`}</p>,
  },
)

// ---------------------------------------------------------------- inline math

const MathInline = createReactInlineContentSpec(
  { type: 'mathInline', propSchema: { latex: { default: '' } }, content: 'none' },
  {
    render: ({ inlineContent, updateInlineContent, editor }) => {
      const [open, setOpen] = useState(!inlineContent.props.latex)
      const latex = inlineContent.props.latex
      return (
        <Popover opened={open && editor.isEditable} onChange={setOpen} position="bottom" withArrow trapFocus>
          <Popover.Target>
            <span onClick={() => editor.isEditable && setOpen(true)} style={{ cursor: editor.isEditable ? 'pointer' : 'text' }}>
              <Tex latex={latex} display={false} />
            </span>
          </Popover.Target>
          <Popover.Dropdown p={6}>
            <TextInput size="xs" ff="monospace" w={280} placeholder="\alpha^2" value={latex}
              onChange={(e) => updateInlineContent({ type: 'mathInline', props: { latex: e.currentTarget.value } })}
              onKeyDown={(e) => { if (e.key === 'Enter' || e.key === 'Escape') { e.preventDefault(); setOpen(false) } }} />
          </Popover.Dropdown>
        </Popover>
      )
    },
    toExternalHTML: ({ inlineContent }) => <span>{`$${inlineContent.props.latex}$`}</span>,
  },
)

// ---------------------------------------------------------------- @ reference to a sample, equipment, dataset, booking or entry

const RefInline = createReactInlineContentSpec(
  { type: 'ref', propSchema: { kind: { default: 'item' }, id: { default: 0 }, label: { default: '' }, /** how much of an item was used here (components/bench/Used.tsx) */ used: { default: '' } }, content: 'none' },
  {
    render: ({ inlineContent, updateInlineContent, editor }) => {
      const { kind, id, label, used } = inlineContent.props
      if (kind !== 'item') return <RefChip kind={kind} id={id} label={label} />
      return <span style={{ whiteSpace: 'nowrap' }}><RefChip kind={kind} id={id} label={label} said={used && sayUsed(used)} /><Used item={id} used={used} editable={editor.isEditable} onChange={(u) => updateInlineContent({ type: 'ref', props: { kind, id, label, used: u } })} /></span>
    },
    // the Markdown copy is a plain link to the page: the server reads the references back from it (notebook/refs.py)
    toExternalHTML: ({ inlineContent }) => <a href={`${refUrl(inlineContent.props.kind, inlineContent.props.id)}${inlineContent.props.used ? `?usou=${inlineContent.props.used}` : ''}`}>{`@${inlineContent.props.label}${inlineContent.props.used ? ` · ${sayUsed(inlineContent.props.used)}` : ''}`}</a>,
  },
)

// ---------------------------------------------------------------- chart of a dataset

interface Col { name: string; unit: string }
interface DatasetLite { id: number; title: string; kind: string; columns: Col[]; plot: { x: number; y: number[]; log_x: boolean; log_y: boolean; reverse_x?: boolean }; data?: (number | null)[][] }
const colLabel = (c?: Col) => (c ? (c.unit ? `${said(c.name)} (${said(c.unit)})` : said(c.name)) : '')

function DatasetChart({ id, onAnnotate }: { id: number; onAnnotate?: (svg: SVGSVGElement, title: string, chart: string) => void }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['dataset', id], queryFn: () => api<DatasetLite>(`/data/${id}`), retry: false })
  const [range, setRange] = useState<[number, number] | null>(null)
  const box = useRef<HTMLDivElement>(null)
  if (q.isPending) return <Loader size="sm" />
  if (q.isError) return <Text size="sm" c="orange">{t('notebook.blocks.chartNoAccess')}</Text>
  const d = q.data
  const p = d.plot
  if (!d.data || !d.columns.length) return <Anchor component={Link} to={`/data/${d.id}`}>{d.title}</Anchor>
  const series = p.y.map((yi) => ({ name: colLabel(d.columns[yi]), xs: d.data![p.x], ys: d.data![yi] }))
  return (
    <div style={{ width: '100%' }} ref={box}>
      <Group justify="space-between" mb={4}>
        <Anchor component={Link} to={`/data/${d.id}`} size="sm" fw={600}>{d.title}</Anchor>
        <Group gap="xs">
          <Text size="xs" c="dimmed">{t('notebook.blocks.chartHint')}</Text>
          {onAnnotate && <UnstyledButton className="nb-annotate no-print" onClick={() => { const s = box.current?.querySelector('svg[role=img]'); if (s) onAnnotate(s as SVGSVGElement, d.title, chartNow(d)) }}><IconScribble size={14} /> {t('ink.annotate')}</UnstyledButton>}
        </Group>
      </Group>
      <DataChart series={series} xLabel={colLabel(d.columns[p.x])} yLabel={p.y.length === 1 ? colLabel(d.columns[p.y[0]]) : ''} logX={p.log_x} logY={p.log_y}
        reverseX={!!p.reverse_x} range={range} onRange={setRange} legend={p.y.length > 1} />
    </div>
  )
}

const chartNow = (d: DatasetLite) => JSON.stringify({ id: d.id, plot: d.plot })

/** A chart somebody wrote over, when the original is drawn another way now (other columns, log scale…). It never changes by
 *  itself: an arrow would point at another peak without anybody noticing. */
function ChartWatch({ chart, editable, onNew }: { chart: string; editable: boolean; onNew: (p: { bg: string; chart: string }) => void }) {
  const { t } = useTranslation()
  const { id } = JSON.parse(chart) as { id: number }
  const q = useQuery({ queryKey: ['dataset', id], queryFn: () => api<DatasetLite>(`/data/${id}`), retry: false })
  const [busy, setBusy] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!busy || !q.data) return
    const timer = window.setTimeout(async () => { // after the chart has measured itself
      const svg = box.current?.querySelector('svg[role=img]')
      if (svg) onNew({ bg: (await fromSvg(svg as SVGSVGElement, q.data.title)).url, chart: chartNow(q.data) })
      setBusy(false)
    }, 400)
    return () => window.clearTimeout(timer)
  }, [busy]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!q.data) return null
  const old = chartNow(q.data) !== chart
  return (
    <div contentEditable={false}>
      <Group gap="xs" mb={4} className="no-print">
        <Anchor component={Link} to={`/data/${id}`} size="xs">{q.data.title}</Anchor>
        {old && <Text size="xs" c="orange">{t('ink.chartOld')}</Text>}
        {old && editable && <UnstyledButton className="nb-annotate" disabled={busy} onClick={() => setBusy(true)}>{t('ink.chartNew')}</UnstyledButton>}
      </Group>
      {busy && <div ref={box} style={{ position: 'fixed', left: -2000, top: 0, width: 760 }}><DatasetChart id={id} /></div>}
    </div>
  )
}

function DatasetPicker({ onPick }: { onPick: (id: number) => void }) {
  const { t } = useTranslation()
  const list = useQuery({ queryKey: ['datasets-pick'], queryFn: () => api<{ id: number; title: string; kind: string; filename: string }[]>('/data') })
  return (
    <Select w="100%" searchable autoFocus placeholder={t('notebook.blocks.chartPick')} nothingFoundMessage={t('notebook.blocks.chartNone')}
      data={(list.data ?? []).map((d) => ({ value: String(d.id), label: `${d.title} · ${d.filename}` }))}
      onChange={(v) => v && onPick(Number(v))} leftSection={<IconChartLine size={16} />} />
  )
}

const ChartBlock = createReactBlockSpec(
  { type: 'chart', propSchema: { dataset: { default: 0 }, title: { default: '' } }, content: 'none' },
  {
    render: ({ block, editor }) => {
      const { t } = useTranslation()
      const id = block.props.dataset
      if (!id) {
        return editor.isEditable
          ? <DatasetPicker onPick={(d) => api<DatasetLite>(`/data/${d}`).then((x) => editor.updateBlock(block, { props: { dataset: d, title: x.title } }))} />
          : <Text size="sm" c="dimmed">{t('notebook.blocks.chartEmpty')}</Text>
      }
      return <DatasetChart id={id} onAnnotate={editor.isEditable ? async (svg, title, chart) => { (editor as unknown as Ed).insertBlocks([{ type: 'sketch', props: { ...over(await fromSvg(svg, title)), chart } }], block.id, 'after') } : undefined} />
    },
    toExternalHTML: ({ block }) => <p><a href={`/data/${block.props.dataset}`}>{`📈 ${block.props.title || block.props.dataset}`}</a></p>,
  },
)

// ---------------------------------------------------------------- callout: a colored box to call attention

const CALLOUTS = [['💡', 'yellow'], ['⚠️', 'orange'], ['☢️', 'red'], ['✅', 'green'], ['📌', 'blue'], ['🧪', 'grape'], ['❄️', 'cyan'], ['📝', 'gray']]

const CalloutBlock = createReactBlockSpec(
  { type: 'callout', propSchema: { icon: { default: '💡' }, color: { default: 'yellow' } }, content: 'inline' },
  {
    render: ({ block, editor, contentRef }) => {
      const { t } = useTranslation()
      const [open, setOpen] = useState(false)
      const { icon, color } = block.props
      return (
        <div className="nb-callout" style={{ background: `var(--mantine-color-${color}-light)` }}>
          <Popover opened={open && editor.isEditable} onChange={setOpen} position="bottom-start" withinPortal>
            <Popover.Target><UnstyledButton contentEditable={false} className="emoji" aria-label={t('notebook.blocks.calloutStyle')} onClick={() => setOpen((o) => !o)}>{icon}</UnstyledButton></Popover.Target>
            <Popover.Dropdown p={6}>
              <Group gap={4}>{CALLOUTS.map(([i, c]) => <UnstyledButton key={i} className="nb-callout-pick emoji" style={{ background: `var(--mantine-color-${c}-light)` }} onClick={() => { setOpen(false); editor.updateBlock(block, { props: { icon: i, color: c } }) }}>{i}</UnstyledButton>)}</Group>
            </Popover.Dropdown>
          </Popover>
          <div ref={contentRef} style={{ flex: 1, minWidth: 0 }} />
        </div>
      )
    },
    toExternalHTML: ({ block, contentRef }) => <blockquote><p>{`${block.props.icon} `}<span ref={contentRef} /></p></blockquote>,
  },
)

// ---------------------------------------------------------------- a page inside this page

const SubpageBlock = createReactBlockSpec(
  { type: 'subpage', propSchema: { page: { default: 0 } }, content: 'none' },
  {
    render: ({ block }) => {
      const { t } = useTranslation()
      const tree = useTree().data
      const p = find(tree, block.props.page)
      if (!tree) return <span className="nb-sub">…</span>
      return p
        ? <Link to={`/notebook/entries/${p.id}`} className="nb-sub" draggable={false}><PageIcon icon={p.icon} size={19} /><span>{p.title.trim() || t('nb.untitled')}</span></Link>
        : <span className="nb-sub" data-gone>{t('notebook.blocks.subpageGone')}</span>
    },
    // the text of this page must not tell the title of the other one: it may be closed to whoever reads this
    toExternalHTML: ({ block }) => <p><a href={`/notebook/entries/${block.props.page}`}>{`📄 #${block.props.page}`}</a></p>,
  },
)

// ---------------------------------------------------------------- handwriting

// the strokes live in the block itself, so they are part of the revision and of its signed hash
const SketchBlock = createReactBlockSpec(
  { type: 'sketch', propSchema: { ink: { default: '' }, height: { default: 340 }, paper: { default: 'ruled' }, bg: { default: '' }, words: { default: '' }, /** the chart under the writing, as it was: {id, plot} */ chart: { default: '' } }, content: 'none' },
  {
    render: ({ block, editor }) => <div style={{ width: '100%' }}>{block.props.chart && block.props.bg && <ChartWatch chart={block.props.chart} editable={editor.isEditable} onNew={(props) => editor.updateBlock(block.id, { props })} />}<Sketch data={block.props} editable={editor.isEditable} onMore={(p) => editor.insertBlocks(p.map((u) => ({ type: 'sketch' as const, props: over(u) })), block.id, 'after')} onChange={(props) => { if (editor.getBlock(block.id)) editor.updateBlock(block.id, { props }) }} /></div>,
    toExternalHTML: () => <p>{`✏️ ${i18next.t('ink.block')}`}</p>,
  },
)

// ---------------------------------------------------------------- small database: table, board, calendar, cards

const BaseBlock = createReactBlockSpec(
  { type: 'base', propSchema: { data: { default: '' }, page: { default: 0 }, block: { default: '' } }, content: 'none' },
  {
    render: ({ block, editor }) => block.props.page < 0
      ? (editor.isEditable ? <MirrorPicker onPick={(page, from) => editor.updateBlock(block, { props: { page, block: from } })} /> : <span />)
      : block.props.page > 0 ? <Mirror page={block.props.page} block={block.props.block} /> : <Base data={block.props.data} editable={editor.isEditable} onChange={(data) => { if (editor.getBlock(block.id)) editor.updateBlock(block.id, { props: { data } }) }} />,
    // the Markdown copy is a table, with links that the server reads (notebook/refs.py)
    toExternalHTML: ({ block }) => {
      // what is in the other page stays there: it may be closed to whoever reads this one
      if (block.props.page > 0) return <p><a href={`/notebook/entries/${block.props.page}`}>{`📄 #${block.props.page}`}</a></p>
      const b = read(block.props.data)
      if (!b) return <p />
      const head = b.fields.map((f) => `${f.name}${(f.type === 'number' || f.type === 'formula') && f.unit ? ` (${f.unit})` : ''}`)
      return (
        <div>
          {b.title && <p><strong>{b.title}</strong></p>}
          <table>
            <thead><tr>{head.map((h, i) => <th key={i}>{h}</th>)}</tr></thead>
            <tbody>{sorted(b).map((r) => <tr key={r.id}>{b.fields.map((f) => { const c = r.cells[f.id], s = say(b, r, f); return <td key={f.id}>{isLink(c) ? <a href={refUrl(c.kind, c.id)}>{`@${c.label}`}</a> : f.type === 'image' && s ? <img src={s} alt={f.name} /> : s}</td> })}</tr>)}
              {b.fields.some((f) => f.total) && <tr>{b.fields.map((f) => <td key={f.id}>{f.total && <strong>{`${i18next.t(`base.totals.${f.total}`)}: ${total(b, b.rows, f)}`}</strong>}</td>)}</tr>}</tbody>
          </table>
        </div>
      )
    },
  },
)

export const schema = withMultiColumn(BlockNoteSchema.create({
  blockSpecs: { ...defaultBlockSpecs, math: MathBlock(), chart: ChartBlock(), callout: CalloutBlock(), subpage: SubpageBlock(), sketch: SketchBlock(), base: BaseBlock() },
  inlineContentSpecs: { ...defaultInlineContentSpecs, mathInline: MathInline, ref: RefInline },
}))
export type Blocks = PartialBlock<typeof schema.blockSchema, typeof schema.inlineContentSchema, typeof schema.styleSchema>[]

export interface BlockEditorHandle {
  blocks: () => string
  markdown: () => string
  /** the Markdown copy of a saved document, without needing this editor on screen */
  render: (blocks: string) => string
  replace: (blocks: unknown[]) => void
  focus: () => void
  /** hands over what the pen has just drawn: call before reading the content */
  flush: () => void
  isEmpty: () => boolean
  /** ids of the pages shown as blocks in this one */
  pages: () => number[]
}

/** Blocks written by the app (templates, citations) → what the server stores. */
export function blocksToMarkdown(blocks: Blocks): { blocks: string; markdown: string } {
  const ed = BlockNoteEditor.create({ schema, initialContent: blocks as never })
  return { blocks: JSON.stringify(ed.document), markdown: ed.blocksToMarkdownLossy(ed.document) }
}

type Ed = BlockNoteEditor<typeof schema.blockSchema, typeof schema.inlineContentSchema, typeof schema.styleSchema>

/** Markdown (old entries) → blocks, keeping the LaTeX: formulas are swapped for placeholders before parsing
 *  (so `a_1 b_2` doesn't turn into italics) and come back as math blocks / inline math. */
export function markdownToBlocks(editor: Ed, md: string): Blocks {
  const formulas: { tex: string; display: boolean }[] = []
  const keep = (tex: string, display: boolean) => `QXMATH${formulas.push({ tex: tex.trim(), display }) - 1}QX`
  const code = /(```[\s\S]*?```|`[^`\n]*`)/g
  const src = md.split(code).map((part, i) => i % 2 ? part : part
    .replace(/\\\[([\s\S]+?)\\\]/g, (_, x) => keep(x, true))
    .replace(/\$\$([\s\S]+?)\$\$/g, (_, x) => keep(x, true))
    .replace(/\\\(([\s\S]+?)\\\)/g, (_, x) => keep(x, false))
    .replace(/\$(?!\s)([^$\n]+?)(?<!\s)\$(?!\d)/g, (_, x) => keep(x, false))
    .replace(/(?: {2,}|\\)\n(?!\n)/g, 'QXBR')).join('')
  const re = /QXMATH(\d+)QX/g
  const fix = (blocks: Blocks): Blocks => blocks.flatMap((b) => {
    const content = (b as { content?: unknown }).content
    const children = (b as { children?: Blocks }).children
    if (Array.isArray(content)) {
      // a single line break in Markdown is just a space (two spaces before it make a real one)
      const items = (content as { type: string; text?: string; styles?: object }[]).map((i) => (i.type === 'text' && i.text !== undefined && b.type !== 'codeBlock' ? { ...i, text: i.text.replace(/\s*\n\s*/g, ' ').replace(/QXBR/g, '\n') } : i))
      const only = items.length === 1 && items[0].type === 'text' && /^\s*QXMATH(\d+)QX\s*$/.exec(items[0].text ?? '')
      if (only && b.type === 'paragraph' && formulas[Number(only[1])].display) return [{ type: 'math', props: { latex: formulas[Number(only[1])].tex } } as Blocks[number]]
      const out: unknown[] = []
      for (const it of items) {
        if (it.type !== 'text' || !it.text?.includes('QXMATH')) { out.push(it); continue }
        let last = 0
        for (const m of it.text.matchAll(re)) {
          if (m.index! > last) out.push({ ...it, text: it.text.slice(last, m.index) })
          out.push({ type: 'mathInline', props: { latex: formulas[Number(m[1])].tex } })
          last = m.index! + m[0].length
        }
        if (last < it.text.length) out.push({ ...it, text: it.text.slice(last) })
      }
      return [{ ...b, content: out, children: children ? fix(children) : children } as Blocks[number]]
    }
    return [{ ...b, children: children ? fix(children) : children } as Blocks[number]]
  })
  return fix(editor.tryParseMarkdownToBlocks(src) as Blocks)
}

/** The block editor. `onReady` hands back functions to read the document (JSON) and its Markdown version. */
export default function BlockEditor({ initial, markdown, editable = true, onReady, onChange, onNewPage }: {
  initial?: string | Blocks
  /** start from an old Markdown entry */
  markdown?: string
  editable?: boolean
  onReady?: (h: BlockEditorHandle) => void
  onChange?: () => void
  /** creates a page inside this one and gives its id */
  onNewPage?: (book?: boolean) => Promise<number | null>
}) {
  const navigate = useNavigate()
  const { t, i18n } = useTranslation()
  const [weighing, setWeighing] = useState(false)
  const [bench, setBench] = useState('') // the block after which the result of the calculator goes
  const scheme = useComputedColorScheme('light')
  const content = useMemo(() => {
    const b = typeof initial === 'string' ? (initial ? (JSON.parse(initial) as Blocks) : undefined) : initial
    return b && b.length ? b : undefined
  }, [initial])
  const editor = useCreateBlockNote({
    schema,
    initialContent: content,
    dictionary: i18n.language.startsWith('pt')
      ? { ...pt, placeholders: { ...pt.placeholders, default: t('notebook.blocks.placeholder'), emptyDocument: t('notebook.blocks.placeholder') }, multi_column: columnLocales.pt }
      : { ...en, placeholders: { ...en.placeholders, default: t('notebook.blocks.placeholder'), emptyDocument: t('notebook.blocks.placeholder') }, multi_column: columnLocales.en },
    dropCursor: multiColumnDropCursor,
    uploadFile: async (file: File) => {
      const body = new FormData()
      body.append('file', file)
      return (await api<{ url: string }>('/notebook-files', { body })).url
    },
  }, [content])

  // an old Markdown page is converted before anyone can type: that is not a change
  const live = useRef(false)
  useEffect(() => {
    live.current = false
    if (markdown) editor.replaceBlocks(editor.document, markdownToBlocks(editor as unknown as Ed, markdown) as never)
    onReady?.({
      blocks: () => JSON.stringify(editor.document),
      markdown: () => editor.blocksToMarkdownLossy(editor.document),
      render: (b) => blocksToMarkdown(JSON.parse(b) as Blocks).markdown,
      replace: (b) => { editor.replaceBlocks(editor.document, b as never); editor.focus() },
      focus: () => editor.focus(),
      flush: flushInk,
      isEmpty: () => editor.document.every((b) => b.type === 'paragraph' && !b.children.length && Array.isArray(b.content) && b.content.length === 0),
      pages: () => {
        const ids: number[] = []
        editor.forEachBlock((b) => { if (b.type === 'subpage') ids.push(b.props.page); return true })
        return ids
      },
    })
    live.current = true
  }, [editor, markdown]) // eslint-disable-line react-hooks/exhaustive-deps

  const inside = async (book?: boolean) => {
    const page = await onNewPage?.(book)
    if (!page) return
    insertOrUpdateBlockForSlashMenu(editor, { type: 'subpage', props: { page } })
    navigate(`/notebook/entries/${page}`)
  }
  const extra = [
    ...(onNewPage ? [{ title: t('notebook.blocks.subpage'), subtext: t('notebook.blocks.subpageSub'), aliases: ['page', 'pagina', 'página', 'subpagina', 'sub'], group: t('notebook.blocks.pageGroup'), icon: <IconFileText size={18} />,
      onItemClick: () => inside() },
    { title: t('ink.book'), subtext: t('ink.bookSub'), aliases: ['caderno', 'escrita', 'caneta', 'folhas', 'manuscrito', 'notebook', 'handwriting', 'notes'], group: t('notebook.blocks.pageGroup'), icon: <IconNotebook size={18} />,
      onItemClick: () => inside(true) }] : []),
    { title: t('ink.block'), subtext: t('ink.blockSub'), aliases: ['desenho', 'caneta', 'mao', 'manuscrito', 'escrever', 'draw', 'pen', 'ink', 'sketch', 'handwriting'], group: t('notebook.blocks.pageGroup'), icon: <IconScribble size={18} />,
      onItemClick: () => insertOrUpdateBlockForSlashMenu(editor, { type: 'sketch' }) },
    { title: t('ink.under'), subtext: t('ink.underSub'), aliases: ['anotar', 'foto', 'imagem', 'pdf', 'artigo', 'annotate', 'photo', 'caneta'], group: t('notebook.blocks.pageGroup'), icon: <IconPhotoEdit size={18} />,
      onItemClick: async () => {
        const block = editor.getTextCursorPosition().block
        const p = await askUnder()
        if (p.length) editor.insertBlocks(p.map((u) => ({ type: 'sketch' as const, props: over(u) })), block, 'after')
      } },
    { title: t('base.block'), subtext: t('base.blockSub'), aliases: ['base', 'banco', 'tabela', 'kanban', 'quadro', 'calendario', 'galeria', 'lista', 'tarefas', 'database', 'table', 'board', 'calendar', 'gallery'], group: t('notebook.blocks.pageGroup'), icon: <IconLayoutKanban size={18} />,
      onItemClick: () => insertOrUpdateBlockForSlashMenu(editor, { type: 'base', props: { data: JSON.stringify(fresh(t)) } }) },
    { title: t('base.mirror'), subtext: t('base.mirrorSub'), aliases: ['base', 'espelho', 'mesma', 'mirror', 'linked', 'database'], group: t('notebook.blocks.pageGroup'), icon: <IconLayersLinked size={18} />,
      onItemClick: () => insertOrUpdateBlockForSlashMenu(editor, { type: 'base', props: { page: -1 } }) },
    { title: t('notebook.blocks.callout'), subtext: t('notebook.blocks.calloutSub'), aliases: ['destaque', 'aviso', 'callout', 'nota', 'atencao', 'caixa'], group: t('notebook.blocks.pageGroup'), icon: <IconBulb size={18} />,
      onItemClick: () => insertOrUpdateBlockForSlashMenu(editor, { type: 'callout' }) },
    { title: t('inst.read'), subtext: t('inst.readSub'), aliases: ['pesar', 'balanca', 'balança', 'peso', 'massa', 'medir', 'multimetro', 'instrumento', 'weigh', 'balance', 'scale', 'measure', 'meter'], group: t('notebook.blocks.science'), icon: <IconScale size={18} />,
      onItemClick: () => setWeighing(true) },
    { title: t('bench.title'), subtext: t('bench.sub'), aliases: ['calculadora', 'conta', 'solucao', 'diluicao', 'molaridade', 'massa', 'incerteza', 'erro', 'sintese', 'calculator', 'dilution', 'molarity', 'solution', 'uncertainty'], group: t('notebook.blocks.science'), icon: <IconCalculator size={18} />,
      onItemClick: () => setBench(editor.getTextCursorPosition().block.id) },
    { title: t('notebook.blocks.math'), subtext: t('notebook.blocks.mathSub'), aliases: ['latex', 'equacao', 'formula', 'math', 'tex'], group: t('notebook.blocks.science'), icon: <IconMathFunction size={18} />,
      onItemClick: () => insertOrUpdateBlockForSlashMenu(editor, { type: 'math', props: { latex: '' } }) },
    { title: t('notebook.blocks.mathInline'), subtext: t('notebook.blocks.mathInlineSub'), aliases: ['latex', 'inline', 'formula', 'math', '$'], group: t('notebook.blocks.science'), icon: <IconSum size={18} />,
      onItemClick: () => editor.insertInlineContent([{ type: 'mathInline', props: { latex: '' } }, ' ']) },
    { title: t('notebook.blocks.chart'), subtext: t('notebook.blocks.chartSub'), aliases: ['grafico', 'chart', 'plot', 'dados', 'data'], group: t('notebook.blocks.science'), icon: <IconChartLine size={18} />,
      onItemClick: () => insertOrUpdateBlockForSlashMenu(editor, { type: 'chart', props: { dataset: 0 } }) },
  ]

  // the column items go together with the other basic blocks (one heading per group)
  const menu = () => {
    const items = getDefaultReactSlashMenuItems(editor)
    const cols = getMultiColumnSlashMenuItems(editor)
    const at = items.findLastIndex((i) => i.group === cols[0]?.group) + 1
    return [...extra, ...items.slice(0, at), ...cols, ...items.slice(at)]
  }

  return (
    <>
    <BlockNoteView editor={editor} editable={editable} theme={scheme} slashMenu={false} onChange={() => live.current && onChange?.()} className="quanta-blocks">
      <SuggestionMenuController triggerCharacter="/" getItems={async (query) => filterSuggestionItems(menu(), query)} />
      <SuggestionMenuController triggerCharacter="@" getItems={async (query) => {
        // "@acetona 2,5 g": the amount goes along and comes out of the stock
        const quick = readQuick(query), name = query.replace(/\s+\d[\d.,]*\s*[a-zA-Zµμ]{0,4}$/, '')
        const [all, some] = await Promise.all([searchRefs(query).catch(() => []), quick || name !== query ? searchRefs(quick?.name ?? name).catch(() => []) : []])
        const taking = quick ? some.filter((h) => h.kind === 'item' && h.item_kind !== 'waste').map((h) => ({ ...h, used: usedProp(quick.amount, quick.unit) })) : []
        // the number is there but not the unit yet: keep the menu open
        const list = [...taking, ...(all.length || taking.length ? all : some).map((h) => ({ ...h, used: '' }))]
        return list.map((h) => ({
        // two bottles of the same thing: the code tells them apart (and the menu needs different titles)
        title: [h.label, ...(list.filter((x) => x.label === h.label).length > 1 ? [h.kind === 'item' ? h.sub ?? '' : `#${h.id}`] : []), ...(h.used ? [t('bench.use', { what: sayUsed(h.used) })] : [])].join(' · '),
        subtext: [h.item_kind ? t(`inventory.kinds.${h.item_kind}`) : h.data_kind ? t(`data.kinds.${h.data_kind}`) : '', h.sub].filter(Boolean).join(' · '),
        group: t(`links.kinds.${h.kind}`),
        icon: <RefIcon kind={h.kind} size={18} />,
        // people go in as plain @username: the server warns them when the entry is saved (notebook/comments.py)
        onItemClick: () => editor.insertInlineContent(h.kind === 'user' ? [`@${h.username} `] : [{ type: 'ref', props: { kind: h.kind, id: h.id, label: h.label, used: h.used } }, ' ']),
      })) }} />
    </BlockNoteView>
    {weighing && <Read withItem use={t('inst.use')} onClose={() => setWeighing(false)} onDone={(ms, item) => {
      setWeighing(false)
      // the stock goes down by the last reading only when there is one: several are repetitions of the same weighing
      const last = ms[ms.length - 1], mass = ['ug', 'mg', 'g', 'kg'].includes(last.unit) && last.value > 0
      editor.focus()
      editor.insertInlineContent([
        ...ms.flatMap((m, n) => [...(n ? ['; '] : []), { type: 'ref' as const, props: { kind: 'measure', id: m.id, label: saying(m, i18n.language), used: '' } }]), summary(ms, i18n.language),
        ...(item ? [` ${t('bench.of')} `, { type: 'ref' as const, props: { kind: 'item', id: item.id, label: item.label, used: mass && ms.length === 1 ? usedProp(last.value, last.unit) : '' } }] : []), ' ',
      ])
    }} />}
    <Modal opened={!!bench} onClose={() => setBench('')} title={t('bench.title')} size="xl">
      {bench && <Bench onInsert={(content) => {
        const at = editor.getBlock(bench) ?? editor.document[editor.document.length - 1]
        const empty = at.type === 'paragraph' && Array.isArray(at.content) && !at.content.length
        const put = { type: 'paragraph' as const, content: content as never }
        if (empty) editor.updateBlock(at, put); else editor.insertBlocks([put], at, 'after')
        setBench('')
      }} />}
    </Modal>
    </>
  )
}
