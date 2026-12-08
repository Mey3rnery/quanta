// Notion-like block editor for notebook entries (BlockNote), with LaTeX math and charts of datasets.
// Loaded lazily: the editor is big and most pages never need it.
// only the editor's own styles: '@blocknote/mantine/style.css' re-imports all of Mantine's CSS and overrides the app theme
import '@blocknote/mantine/blocknoteStyles.css'
import './blocks.css'
import { type BlockNoteEditor, BlockNoteSchema, defaultBlockSpecs, defaultInlineContentSpecs, filterSuggestionItems, insertOrUpdateBlockForSlashMenu, type PartialBlock } from '@blocknote/core'
import { en, pt } from '@blocknote/core/locales'
import { BlockNoteView } from '@blocknote/mantine'
import { createReactBlockSpec, createReactInlineContentSpec, getDefaultReactSlashMenuItems, SuggestionMenuController, useCreateBlockNote } from '@blocknote/react'
import { Anchor, Group, Loader, Popover, Select, Text, Textarea, TextInput, useComputedColorScheme } from '@mantine/core'
import { IconChartLine, IconMathFunction, IconSum } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import katex from 'katex'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { KATEX_MACROS } from '../../latex'
import DataChart from '../DataChart'
import { RefChip, RefIcon, refUrl, searchRefs } from '../links'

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
  { type: 'ref', propSchema: { kind: { default: 'item' }, id: { default: 0 }, label: { default: '' } }, content: 'none' },
  {
    render: ({ inlineContent, editor }) => {
      const { kind, id, label } = inlineContent.props
      return <RefChip kind={kind} id={id} label={label} link={!editor.isEditable} />
    },
    // the Markdown copy is a plain link to the page: the server reads the references back from it (notebook/refs.py)
    toExternalHTML: ({ inlineContent }) => <a href={refUrl(inlineContent.props.kind, inlineContent.props.id)}>{`@${inlineContent.props.label}`}</a>,
  },
)

// ---------------------------------------------------------------- chart of a dataset

interface Col { name: string; unit: string }
interface DatasetLite { id: number; title: string; kind: string; columns: Col[]; plot: { x: number; y: number[]; log_x: boolean; log_y: boolean; reverse_x?: boolean }; data?: (number | null)[][] }
const colLabel = (c?: Col) => (c ? (c.unit ? `${c.name} (${c.unit})` : c.name) : '')

function DatasetChart({ id }: { id: number }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['dataset', id], queryFn: () => api<DatasetLite>(`/data/${id}`), retry: false })
  const [range, setRange] = useState<[number, number] | null>(null)
  if (q.isPending) return <Loader size="sm" />
  if (q.isError) return <Text size="sm" c="orange">{t('notebook.blocks.chartNoAccess')}</Text>
  const d = q.data
  const p = d.plot
  if (!d.data || !d.columns.length) return <Anchor component={Link} to={`/data/${d.id}`}>{d.title}</Anchor>
  const series = p.y.map((yi) => ({ name: colLabel(d.columns[yi]), xs: d.data![p.x], ys: d.data![yi] }))
  return (
    <div style={{ width: '100%' }}>
      <Group justify="space-between" mb={4}>
        <Anchor component={Link} to={`/data/${d.id}`} size="sm" fw={600}>{d.title}</Anchor>
        <Text size="xs" c="dimmed">{t('notebook.blocks.chartHint')}</Text>
      </Group>
      <DataChart series={series} xLabel={colLabel(d.columns[p.x])} yLabel={p.y.length === 1 ? colLabel(d.columns[p.y[0]]) : ''} logX={p.log_x} logY={p.log_y}
        reverseX={!!p.reverse_x} range={range} onRange={setRange} legend={p.y.length > 1} />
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
      return <DatasetChart id={id} />
    },
    toExternalHTML: ({ block }) => <p><a href={`/data/${block.props.dataset}`}>{`📈 ${block.props.title || block.props.dataset}`}</a></p>,
  },
)

export const schema = BlockNoteSchema.create({
  blockSpecs: { ...defaultBlockSpecs, math: MathBlock(), chart: ChartBlock() },
  inlineContentSpecs: { ...defaultInlineContentSpecs, mathInline: MathInline, ref: RefInline },
})
export type Blocks = PartialBlock<typeof schema.blockSchema, typeof schema.inlineContentSchema, typeof schema.styleSchema>[]

export interface BlockEditorHandle { blocks: () => string; markdown: () => string }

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
    .replace(/\$(?!\s)([^$\n]+?)(?<!\s)\$(?!\d)/g, (_, x) => keep(x, false))).join('')
  const re = /QXMATH(\d+)QX/g
  const fix = (blocks: Blocks): Blocks => blocks.flatMap((b) => {
    const content = (b as { content?: unknown }).content
    const children = (b as { children?: Blocks }).children
    if (Array.isArray(content)) {
      const items = content as { type: string; text?: string; styles?: object }[]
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
export default function BlockEditor({ initial, markdown, editable = true, onReady, onChange }: {
  initial?: string | Blocks
  /** start from an old Markdown entry */
  markdown?: string
  editable?: boolean
  onReady?: (h: BlockEditorHandle) => void
  onChange?: () => void
}) {
  const { t, i18n } = useTranslation()
  const scheme = useComputedColorScheme('light')
  const content = useMemo(() => {
    const b = typeof initial === 'string' ? (initial ? (JSON.parse(initial) as Blocks) : undefined) : initial
    return b && b.length ? b : undefined
  }, [initial])
  const editor = useCreateBlockNote({
    schema,
    initialContent: content,
    dictionary: i18n.language.startsWith('pt') ? pt : en,
    uploadFile: async (file: File) => {
      const body = new FormData()
      body.append('file', file)
      return (await api<{ url: string }>('/notebook-files', { body })).url
    },
  }, [content])

  useEffect(() => {
    if (markdown) editor.replaceBlocks(editor.document, markdownToBlocks(editor as unknown as Ed, markdown) as never)
  }, [editor, markdown])

  useEffect(() => {
    onReady?.({ blocks: () => JSON.stringify(editor.document), markdown: () => editor.blocksToMarkdownLossy(editor.document) })
  }, [editor]) // eslint-disable-line react-hooks/exhaustive-deps

  const extra = [
    { title: t('notebook.blocks.math'), subtext: t('notebook.blocks.mathSub'), aliases: ['latex', 'equacao', 'formula', 'math', 'tex'], group: t('notebook.blocks.science'), icon: <IconMathFunction size={18} />,
      onItemClick: () => insertOrUpdateBlockForSlashMenu(editor, { type: 'math', props: { latex: '' } }) },
    { title: t('notebook.blocks.mathInline'), subtext: t('notebook.blocks.mathInlineSub'), aliases: ['latex', 'inline', 'formula', 'math', '$'], group: t('notebook.blocks.science'), icon: <IconSum size={18} />,
      onItemClick: () => editor.insertInlineContent([{ type: 'mathInline', props: { latex: '' } }, ' ']) },
    { title: t('notebook.blocks.chart'), subtext: t('notebook.blocks.chartSub'), aliases: ['grafico', 'chart', 'plot', 'dados', 'data'], group: t('notebook.blocks.science'), icon: <IconChartLine size={18} />,
      onItemClick: () => insertOrUpdateBlockForSlashMenu(editor, { type: 'chart', props: { dataset: 0 } }) },
  ]

  return (
    <BlockNoteView editor={editor} editable={editable} theme={scheme} slashMenu={false} onChange={() => onChange?.()} className="quanta-blocks">
      <SuggestionMenuController triggerCharacter="/" getItems={async (query) => filterSuggestionItems([...getDefaultReactSlashMenuItems(editor), ...extra], query)} />
      <SuggestionMenuController triggerCharacter="@" getItems={async (query) => (await searchRefs(query).catch(() => [])).map((h) => ({
        title: h.label,
        subtext: [h.item_kind ? t(`inventory.kinds.${h.item_kind}`) : h.data_kind ? t(`data.kinds.${h.data_kind}`) : '', h.sub].filter(Boolean).join(' · '),
        group: t(`links.kinds.${h.kind}`),
        icon: <RefIcon kind={h.kind} size={18} />,
        // people go in as plain @username: the server warns them when the entry is saved (notebook/comments.py)
        onItemClick: () => editor.insertInlineContent(h.kind === 'user' ? [`@${h.username} `] : [{ type: 'ref', props: { kind: h.kind, id: h.id, label: h.label } }, ' ']),
      }))} />
    </BlockNoteView>
  )
}
