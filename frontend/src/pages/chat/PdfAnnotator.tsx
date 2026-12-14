import {
  ActionIcon,
  Alert,
  Anchor,
  Badge,
  Button,
  ColorSwatch,
  Group,
  Loader,
  Modal,
  Paper,
  ScrollArea,
  SegmentedControl,
  Stack,
  Text,
  Textarea,
  Tooltip,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import {
  IconArrowLeft,
  IconDownload,
  IconHighlight,
  IconMessagePlus,
  IconPencil,
  IconPointer,
  IconSquare,
  IconTrash,
  IconZoomIn,
  IconZoomOut,
} from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import * as pdfjs from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../../api'

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl

type Tool = 'select' | 'highlight' | 'rect' | 'ink' | 'note'
interface Ann {
  id: number
  page: number
  kind: 'highlight' | 'rect' | 'ink' | 'note' | 'reply'
  data: { x?: number; y?: number; w?: number; h?: number; points?: [number, number][]; width?: number }
  color: string
  body: string
  parent_id: number | null
  author: { id: number; name: string } | null
  created_at: string
  mine: boolean
}

const COLORS = ['#f5c518', '#40c057', '#f06595', '#339af0', '#e03131', '#9775fa']

export default function PdfAnnotator() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const attId = Number(useParams().attachmentId)
  const [params] = useSearchParams()
  const conv = params.get('conv')
  const name = params.get('name') ?? 'PDF'
  const [doc, setDoc] = useState<pdfjs.PDFDocumentProxy | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [scale, setScale] = useState(1.3)
  const [tool, setTool] = useState<Tool>('select')
  const [color, setColor] = useState(COLORS[0])
  const [selected, setSelected] = useState<number | null>(null)
  const [pendingNote, setPendingNote] = useState<{ page: number; x: number; y: number } | null>(null)
  const pagesRef = useRef<Record<number, HTMLDivElement | null>>({})

  const anns = useQuery({ queryKey: ['pdf-ann', attId], queryFn: () => api<Ann[]>(`/chat/attachments/${attId}/annotations`) })

  useEffect(() => {
    let cancelled = false
    const task = pdfjs.getDocument({ url: `/api/chat/attachments/${attId}?inline=1`, withCredentials: true })
    task.promise.then((d) => !cancelled && setDoc(d)).catch((e) => !cancelled && setError(String(e?.message ?? e)))
    return () => {
      cancelled = true
      task.destroy()
    }
  }, [attId])

  const create = async (body: Partial<Ann> & { page: number; kind: Ann['kind'] }) => {
    try {
      await api(`/chat/attachments/${attId}/annotations`, { json: { color, ...body } })
      qc.invalidateQueries({ queryKey: ['pdf-ann', attId] })
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }

  const threads = useMemo(() => {
    const list = anns.data ?? []
    const replies = (id: number) => list.filter((a) => a.parent_id === id)
    return list.filter((a) => !a.parent_id && (a.body || a.kind === 'note')).map((a) => ({ ...a, replies: replies(a.id) }))
  }, [anns.data])

  const goTo = (a: Ann) => {
    setSelected(a.id)
    pagesRef.current[a.page]?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  return (
    <div className="pdfa">
      <Group className="pdfa-bar" justify="space-between" wrap="nowrap" px="sm" py={6}>
        <Group gap="xs" wrap="nowrap" style={{ minWidth: 0 }}>
          {conv && (
            <ActionIcon variant="subtle" component={Link} to={`/chat/${conv}`} aria-label={t('common.back')}>
              <IconArrowLeft size={18} />
            </ActionIcon>
          )}
          <Text fw={600} truncate>
            {name}
          </Text>
          {doc && <Badge variant="light">{t('pdf.pages', { count: doc.numPages })}</Badge>}
        </Group>
        <Group gap={6} wrap="nowrap">
          <SegmentedControl
            size="xs"
            value={tool}
            onChange={(v) => setTool(v as Tool)}
            data={[
              { value: 'select', label: <Tooltip label={t('pdf.select')}><IconPointer size={16} /></Tooltip> },
              { value: 'highlight', label: <Tooltip label={t('pdf.highlight')}><IconHighlight size={16} /></Tooltip> },
              { value: 'rect', label: <Tooltip label={t('pdf.rect')}><IconSquare size={16} /></Tooltip> },
              { value: 'ink', label: <Tooltip label={t('pdf.ink')}><IconPencil size={16} /></Tooltip> },
              { value: 'note', label: <Tooltip label={t('pdf.note')}><IconMessagePlus size={16} /></Tooltip> },
            ]}
          />
          <Group gap={4}>
            {COLORS.map((c) => (
              <ColorSwatch key={c} color={c} size={18} component="button" onClick={() => setColor(c)} style={{ cursor: 'pointer', outline: c === color ? '2px solid var(--mantine-color-text)' : undefined, outlineOffset: 1 }} />
            ))}
          </Group>
          <ActionIcon variant="default" onClick={() => setScale((s) => Math.max(0.5, s - 0.2))} aria-label="zoom out"><IconZoomOut size={16} /></ActionIcon>
          <Text size="xs" w={38} ta="center">{Math.round(scale * 100)}%</Text>
          <ActionIcon variant="default" onClick={() => setScale((s) => Math.min(3, s + 0.2))} aria-label="zoom in"><IconZoomIn size={16} /></ActionIcon>
          <Button size="xs" variant="default" component="a" href={`/api/chat/attachments/${attId}`} leftSection={<IconDownload size={14} />}>{t('pdf.original')}</Button>
          <Button size="xs" component="a" href={`/api/chat/attachments/${attId}/annotated.pdf`} leftSection={<IconDownload size={14} />}>{t('pdf.annotated')}</Button>
        </Group>
      </Group>

      <div className="pdfa-main">
        <div className="pdfa-pages" data-tool={tool}>
          {error && <Alert color="red" m="md">{error}</Alert>}
          {!doc && !error && <Loader m="xl" />}
          {doc &&
            Array.from({ length: doc.numPages }, (_, i) => i + 1).map((n) => (
              <PdfPage
                key={n}
                doc={doc}
                n={n}
                scale={scale}
                tool={tool}
                color={color}
                anns={(anns.data ?? []).filter((a) => a.page === n && a.kind !== 'reply')}
                selected={selected}
                onSelect={setSelected}
                onCreate={create}
                onNote={(x, y) => setPendingNote({ page: n, x, y })}
                refCb={(el) => (pagesRef.current[n] = el)}
              />
            ))}
        </div>

        <ScrollArea className="pdfa-side" p="sm">
          <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb="xs">{t('pdf.comments')}</Text>
          {threads.length === 0 && <Text size="sm" c="dimmed">{t('pdf.noComments')}</Text>}
          <Stack gap="xs">
            {threads.map((a) => (
              <Thread key={a.id} a={a} attId={attId} active={a.id === selected} onClick={() => goTo(a)} />
            ))}
          </Stack>
        </ScrollArea>
      </div>

      <NoteModal
        opened={!!pendingNote}
        onClose={() => setPendingNote(null)}
        onSave={async (body) => {
          if (pendingNote) await create({ page: pendingNote.page, kind: 'note', data: { x: pendingNote.x, y: pendingNote.y }, body })
          setPendingNote(null)
        }}
      />
    </div>
  )
}

// ---------------------------------------------------------------- one page: canvas + drawing layer

function PdfPage({
  doc, n, scale, tool, color, anns, selected, onSelect, onCreate, onNote, refCb,
}: {
  doc: pdfjs.PDFDocumentProxy
  n: number
  scale: number
  tool: Tool
  color: string
  anns: Ann[]
  selected: number | null
  onSelect: (id: number | null) => void
  onCreate: (a: Partial<Ann> & { page: number; kind: Ann['kind'] }) => Promise<void>
  onNote: (x: number, y: number) => void
  refCb: (el: HTMLDivElement | null) => void
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const wrap = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState<{ w: number; h: number } | null>(null)
  const [visible, setVisible] = useState(n <= 2)
  // the shape being drawn lives in refs (always current, even if several pointer events arrive
  // before React re-renders); the state copies only drive the on-screen preview
  const [draft, setDraft] = useState<{ x0: number; y0: number; x1: number; y1: number } | null>(null)
  const [stroke, setStroke] = useState<[number, number][] | null>(null)
  const draftRef = useRef<typeof draft>(null)
  const strokeRef = useRef<[number, number][] | null>(null)

  // page size first (cheap), pixels only when the page scrolls into view
  useEffect(() => {
    doc.getPage(n).then((p) => {
      const vp = p.getViewport({ scale })
      setSize({ w: vp.width, h: vp.height })
    })
  }, [doc, n, scale])
  useEffect(() => {
    const el = wrap.current
    if (!el) return
    const io = new IntersectionObserver(([e]) => e.isIntersecting && setVisible(true), { rootMargin: '600px' })
    io.observe(el)
    return () => io.disconnect()
  }, [])
  useEffect(() => {
    if (!visible || !size || !canvas.current) return
    let task: pdfjs.RenderTask | null = null
    doc.getPage(n).then((p) => {
      const vp = p.getViewport({ scale })
      const dpr = window.devicePixelRatio || 1
      const c = canvas.current!
      c.width = vp.width * dpr
      c.height = vp.height * dpr
      task = p.render({ canvas: c, viewport: vp, transform: dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : undefined })
      task.promise.catch(() => undefined)
    })
    return () => task?.cancel()
  }, [visible, size, doc, n, scale])

  const frac = (e: React.PointerEvent): [number, number] => {
    const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect()
    return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))]
  }
  const down = (e: React.PointerEvent<SVGSVGElement>) => {
    if (tool === 'select') return
    const [x, y] = frac(e)
    if (tool === 'note') return onNote(x, y)
    try {
      e.currentTarget.setPointerCapture(e.pointerId) // keep drawing if the pointer leaves the page
    } catch {
      /* not supported for this pointer */
    }
    if (tool === 'ink') setStroke((strokeRef.current = [[x, y]]))
    else setDraft((draftRef.current = { x0: x, y0: y, x1: x, y1: y }))
  }
  const move = (e: React.PointerEvent<SVGSVGElement>) => {
    const [x, y] = frac(e)
    const st = strokeRef.current
    if (st) {
      if (st.length < 3900) st.push([x, y])
      setStroke([...st])
    } else if (draftRef.current) {
      setDraft((draftRef.current = { ...draftRef.current, x1: x, y1: y }))
    }
  }
  const up = async (e: React.PointerEvent<SVGSVGElement>) => {
    const st = strokeRef.current
    const d = draftRef.current
    if (d) {
      const [x, y] = frac(e) // the release point counts too
      d.x1 = x
      d.y1 = y
    }
    strokeRef.current = null
    draftRef.current = null
    setStroke(null)
    setDraft(null)
    if (st && st.length > 1) await onCreate({ page: n, kind: 'ink', data: { points: st, width: 2.5 } })
    if (d) {
      const box = { x: Math.min(d.x0, d.x1), y: Math.min(d.y0, d.y1), w: Math.abs(d.x1 - d.x0), h: Math.abs(d.y1 - d.y0) }
      if (box.w > 0.003 && box.h > 0.003) await onCreate({ page: n, kind: tool === 'highlight' ? 'highlight' : 'rect', data: box })
    }
  }

  const W = size?.w ?? 600
  const H = size?.h ?? 800
  return (
    <div ref={(el) => { wrap.current = el; refCb(el) }} className="pdfa-page" style={{ width: W, height: H }}>
      <canvas ref={canvas} style={{ width: W, height: H }} />
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} onPointerDown={down} onPointerMove={move} onPointerUp={up}>
        {anns.map((a) => {
          const d = a.data
          const sel = a.id === selected
          const pick = (e: React.MouseEvent) => {
            if (tool !== 'select') return
            e.stopPropagation()
            onSelect(a.id)
          }
          if (a.kind === 'highlight')
            return <rect key={a.id} x={d.x! * W} y={d.y! * H} width={d.w! * W} height={d.h! * H} fill={a.color} fillOpacity={0.35} stroke={sel ? a.color : 'none'} strokeWidth={2} onClick={pick} className="pdfa-ann" />
          if (a.kind === 'rect')
            return <rect key={a.id} x={d.x! * W} y={d.y! * H} width={d.w! * W} height={d.h! * H} fill="none" stroke={a.color} strokeWidth={sel ? 3.5 : 2} onClick={pick} className="pdfa-ann" />
          if (a.kind === 'ink')
            return <polyline key={a.id} points={d.points!.map(([x, y]) => `${x * W},${y * H}`).join(' ')} fill="none" stroke={a.color} strokeWidth={(d.width ?? 2.5) * (sel ? 1.8 : 1)} strokeLinecap="round" strokeLinejoin="round" onClick={pick} className="pdfa-ann" />
          return (
            <g key={a.id} transform={`translate(${d.x! * W - 11}, ${d.y! * H - 26})`} onClick={pick} className="pdfa-ann">
              <path d="M0 0h22v18h-8l-3 6-3-6H0z" fill={a.color} stroke={sel ? '#000' : '#00000055'} strokeWidth={sel ? 2 : 1} />
              <text x={11} y={13} fontSize={11} textAnchor="middle" fill="#fff" fontWeight={700}>✎</text>
            </g>
          )
        })}
        {draft && (
          <rect x={Math.min(draft.x0, draft.x1) * W} y={Math.min(draft.y0, draft.y1) * H} width={Math.abs(draft.x1 - draft.x0) * W} height={Math.abs(draft.y1 - draft.y0) * H}
            fill={tool === 'highlight' ? color : 'none'} fillOpacity={0.3} stroke={color} strokeDasharray="4 3" />
        )}
        {stroke && <polyline points={stroke.map(([x, y]) => `${x * W},${y * H}`).join(' ')} fill="none" stroke={color} strokeWidth={2.5} strokeLinecap="round" />}
      </svg>
      <span className="pdfa-num">{n}</span>
    </div>
  )
}

// ---------------------------------------------------------------- comments side panel

function Thread({ a, attId, active, onClick }: { a: Ann & { replies: Ann[] }; attId: number; active: boolean; onClick: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [reply, setReply] = useState('')
  const refresh = () => qc.invalidateQueries({ queryKey: ['pdf-ann', attId] })
  return (
    <Paper withBorder p="xs" radius="md" onClick={onClick} style={{ cursor: 'pointer', borderLeft: `4px solid ${a.color}`, outline: active ? '2px solid var(--mantine-primary-color-filled)' : undefined }}>
      <Group justify="space-between" gap={4} wrap="nowrap">
        <Text size="xs" fw={600}>
          {a.author?.name} <Text span size="xs" c="dimmed" fw={400}>· {t('pdf.page', { n: a.page })} · {dayjs(a.created_at).format('DD/MM HH:mm')}</Text>
        </Text>
        {a.mine && (
          <ActionIcon size="xs" variant="subtle" color="gray" onClick={(e) => { e.stopPropagation(); api(`/chat/annotations/${a.id}`, { method: 'DELETE' }).then(refresh) }} aria-label={t('chat.delete')}>
            <IconTrash size={12} />
          </ActionIcon>
        )}
      </Group>
      {a.body && <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>{a.body}</Text>}
      {a.replies.map((r) => (
        <Text key={r.id} size="sm" mt={4} pl="xs" style={{ borderLeft: '2px solid var(--mantine-color-default-border)' }}>
          <b>{r.author?.name}:</b> {r.body}
        </Text>
      ))}
      {active && (
        <Group gap={4} mt={6} wrap="nowrap" onClick={(e) => e.stopPropagation()}>
          <Textarea size="xs" autosize minRows={1} placeholder={t('pdf.reply')} value={reply} onChange={(e) => setReply(e.currentTarget.value)} style={{ flex: 1 }} />
          <Button size="compact-xs" disabled={!reply.trim()} onClick={async () => {
            await api(`/chat/attachments/${attId}/annotations`, { json: { page: a.page, kind: 'reply', parent_id: a.id, body: reply } })
            setReply('')
            refresh()
          }}>{t('chat.send')}</Button>
        </Group>
      )}
    </Paper>
  )
}

function NoteModal({ opened, onClose, onSave }: { opened: boolean; onClose: () => void; onSave: (body: string) => Promise<void> }) {
  const { t } = useTranslation()
  const [body, setBody] = useState('')
  useEffect(() => setBody(''), [opened])
  return (
    <Modal opened={opened} onClose={onClose} title={t('pdf.note')}>
      <Stack>
        <Textarea autosize minRows={3} value={body} onChange={(e) => setBody(e.currentTarget.value)} data-autofocus placeholder={t('pdf.notePlaceholder')} />
        <Group justify="flex-end">
          <Anchor component="button" size="sm" onClick={onClose}>{t('common.cancel')}</Anchor>
          <Button disabled={!body.trim()} onClick={() => onSave(body)}>{t('common.save')}</Button>
        </Group>
      </Stack>
    </Modal>
  )
}
