// The handwriting notebook on the screen: sheets one below the other, like in a notes app.
import { ActionIcon, Button, Loader, Menu, Popover, ScrollArea, Text, TextInput, Tooltip, UnstyledButton } from '@mantine/core'
import { useDebouncedValue, useHotkeys } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconDots, IconFilePlus, IconLink, IconPlus, IconTrash, IconX, IconZoomIn, IconZoomOut } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { memo, useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useLocation } from 'react-router-dom'
import type { BlockEditorHandle } from '../components/blocks/BlockEditor'
import { RefChip, RefIcon, searchRefs, type RefHit } from '../components/links'
import '../components/blocks/blocks.css' // the look of the link labels
import { Book, readHash, sheetHash, SHEET_HEIGHT, type Chip, type Leaf } from './book'
import { fingerPan } from './pan'
import { WIDTH, type Box, type Sheet } from './sheet'
import { SheetView, Tools, useTool } from './tools'

const REST_MS = 900

/** Looks for a page, sample, equipment, dataset… to link. */
function Picker({ onPick }: { onPick: (h: RefHit) => void }) {
  const { t } = useTranslation()
  const [text, setText] = useState('')
  const [q] = useDebouncedValue(text.trim(), 200)
  const hits = useQuery({ queryKey: ['ref-search', q], queryFn: () => searchRefs(q), staleTime: 30_000 })
  return (
    <>
      <TextInput data-autofocus autoFocus placeholder={t('ink.linkSearch')} value={text} onChange={(e) => setText(e.currentTarget.value)} mb={6} />
      <ScrollArea.Autosize mah={260}>
        {(hits.data ?? []).filter((h) => h.kind !== 'user').map((h) => (
          <UnstyledButton key={`${h.kind}${h.id}`} className="ink-hit" onClick={() => onPick(h)}>
            <RefIcon kind={h.kind} size={16} /><span>{h.label || t('nb.untitled')}</span><small>{t(`links.kinds.${h.kind}`)}</small>
          </UnstyledButton>
        ))}
        {hits.data?.length === 0 && <Text size="sm" c="dimmed">{t('nb.nothingFound')}</Text>}
      </ScrollArea.Autosize>
    </>
  )
}

function LinkButton({ label, onPick }: { label: string; onPick: (h: RefHit) => void }) {
  const [open, setOpen] = useState(false)
  return (
    <Popover opened={open} onChange={setOpen} position="bottom" withArrow trapFocus width={300}>
      <Popover.Target><Tooltip label={label}><ActionIcon variant="subtle" color="gray" size="lg" aria-label={label} onClick={() => setOpen((o) => !o)}><IconLink size={19} /></ActionIcon></Tooltip></Popover.Target>
      <Popover.Dropdown><Picker onPick={(h) => { setOpen(false); onPick(h) }} /></Popover.Dropdown>
    </Popover>
  )
}

/** A link stuck on the sheet like a label: tap to open, drag to move. */
function ChipView({ chip, editable, onMove, onRemove }: { chip: Chip; editable: boolean; onMove: (x: number, y: number) => void; onRemove: () => void }) {
  const { t } = useTranslation()
  const [at, setAt] = useState<[number, number] | null>(null)
  const drag = useRef<{ x: number; y: number; far: boolean } | null>(null)
  const [x, y] = at ?? [chip.x, chip.y]
  return (
    <div className="ink-chip" style={{ left: `${(x / WIDTH) * 100}%`, top: `${(y / SHEET_HEIGHT) * 100}%` }} data-edit={editable || undefined}
      onPointerDown={(e) => { if (editable && e.button === 0) drag.current = { x: e.clientX, y: e.clientY, far: false } }}
      onPointerMove={(e) => {
        const d = drag.current
        if (!d) return
        const dx = e.clientX - d.x, dy = e.clientY - d.y
        if (!d.far && Math.hypot(dx, dy) < 6) return
        if (!d.far) { d.far = true; e.currentTarget.setPointerCapture(e.pointerId) }
        const k = WIDTH / e.currentTarget.parentElement!.clientWidth
        setAt([Math.min(WIDTH - 60, Math.max(0, chip.x + dx * k)), Math.min(SHEET_HEIGHT - 30, Math.max(0, chip.y + dy * k))])
      }}
      onPointerUp={() => { if (at) onMove(Math.round(at[0]), Math.round(at[1])); setAt(null); window.setTimeout(() => { drag.current = null }) }}
      onPointerCancel={() => { drag.current = null; setAt(null) }}
      onDragStart={(e) => e.preventDefault()}
      onClickCapture={(e) => { if (drag.current?.far) { e.preventDefault(); e.stopPropagation() } }}>
      <RefChip kind={chip.kind} id={chip.id} label={chip.label || t('nb.untitled')} />
      {editable && <button type="button" aria-label={t('ink.unlink')} title={t('ink.unlink')} onClick={onRemove}><IconX size={13} /></button>}
    </div>
  )
}

interface Actions {
  add: (l: Leaf, h: RefHit, x: number, y: number) => void; link: (l: Leaf, b?: Box) => void; insert: (l: Leaf) => void; remove: (l: Leaf) => void; sheet: (l: Leaf, s: Sheet | null) => void
}

/** One sheet. Only what is near the screen is loaded and drawn. `v` changes when something around the ink did. */
const LeafView = memo(function LeafView({ leaf, n, editable, book, act, mark }: { leaf: Leaf; n: number; editable: boolean; book: Book; act: Actions; mark: number[] | null; v: number }) {
  const { t } = useTranslation()
  const host = useRef<HTMLDivElement>(null)
  const [near, setNear] = useState(false)
  const [state, setState] = useState<'ok' | 'wait' | 'error'>(leaf.file && !leaf.saved ? 'wait' : 'ok')
  const [title, setTitle] = useState(leaf.title)
  useEffect(() => {
    const o = new IntersectionObserver((e) => setNear(e[e.length - 1].isIntersecting), { root: host.current!.closest('.ink-scroll'), rootMargin: '70% 0px' })
    o.observe(host.current!)
    return () => o.disconnect()
  }, [])
  const load = useCallback(() => { setState('wait'); book.load(leaf).then(() => setState('ok'), () => setState('error')) }, [book, leaf])
  useEffect(() => { if (near && leaf.file && !leaf.saved) load() }, [near, leaf, load])
  return (
    <section className="ink-leaf" ref={host} id={`folha-${leaf.id}`}>
      {near && <SheetView data={leaf.ink} editable={editable && state === 'ok'} sheetRef={(s) => act.sheet(leaf, s)} more={(b, done) => (
        <>
          <LinkButton label={t('ink.linkPiece')} onPick={(h) => { act.add(leaf, h, b[0], Math.min(SHEET_HEIGHT - 34, b[3] + 4)); done() }} />
          <Button size="compact-sm" variant="subtle" color="gray" onClick={() => { act.link(leaf, b); done() }}>{t('ink.copyPiece')}</Button>
        </>
      )} />}
      {state === 'wait' && <Loader size="sm" className="ink-over" />}
      {state === 'error' && <Button className="ink-over" size="xs" variant="default" onClick={load}>{t('ink.retry')}</Button>}
      {leaf.links.map((c, i) => (
        <ChipView key={i} chip={c} editable={editable} onMove={(x, y) => book.set(leaf, { links: leaf.links.map((o, j) => (j === i ? { ...o, x, y } : o)) })} onRemove={() => book.set(leaf, { links: leaf.links.filter((_, j) => j !== i) })} />
      ))}
      {mark && <div className="ink-mark" style={{ left: `${(mark[0] / WIDTH) * 100}%`, top: `${(mark[1] / SHEET_HEIGHT) * 100}%`, width: `${((mark[2] - mark[0]) / WIDTH) * 100}%`, height: `${((mark[3] - mark[1]) / SHEET_HEIGHT) * 100}%` }} />}
      <div className="ink-foot"><span>{leaf.title && `${leaf.title} · `}{n}</span></div>
      <Menu position="bottom-end" width={260} onClose={() => { if (title.trim() !== leaf.title) book.set(leaf, { title: title.trim() }) }}>
        <Menu.Target><ActionIcon className="ink-more no-print" variant="subtle" color="gray" aria-label={t('ink.sheetMenu', { n })}><IconDots size={18} /></ActionIcon></Menu.Target>
        <Menu.Dropdown>
          {editable && <TextInput m={6} size="sm" maxLength={120} label={t('ink.sheetTitle')} placeholder={t('ink.sheetTitleHelp')} value={title} onChange={(e) => setTitle(e.currentTarget.value)} onKeyDown={(e) => e.stopPropagation()} />}
          <Menu.Item leftSection={<IconLink size={16} />} onClick={() => act.link(leaf)}>{t('ink.copySheet')}</Menu.Item>
          {editable && <Menu.Item leftSection={<IconFilePlus size={16} />} onClick={() => act.insert(leaf)}>{t('ink.insert')}</Menu.Item>}
          {editable && <Menu.Item color="red" leftSection={<IconTrash size={16} />} onClick={() => act.remove(leaf)}>{t('ink.removeSheet')}</Menu.Item>}
        </Menu.Dropdown>
      </Menu>
    </section>
  )
})

export default function BookView({ initial, editable = true, pageId, head, foot, onReady, onChange }: {
  initial: string; editable?: boolean; pageId: number; head?: ReactNode; foot?: ReactNode; onReady?: (h: BlockEditorHandle) => void; onChange?: () => void
}) {
  const { t } = useTranslation()
  const { hash } = useLocation()
  const [book] = useState(() => new Book(initial))
  const [v, again] = useState(0)
  const [at, setAt] = useState(0) // the sheet in the middle of the screen
  const [zoom, setZoomState] = useState(1)
  const [mark, setMark] = useState<{ id: string; box: number[] } | null>(null)
  const scroll = useRef<HTMLDivElement>(null)
  const pages = useRef<HTMLDivElement>(null)
  const sheets = useRef(new Map<Leaf, Sheet>())
  const zoomRef = useRef(1)
  const tool = useTool()
  const finger = useRef(tool.finger)
  finger.current = tool.finger
  const change = useRef(onChange)
  change.current = onChange

  const handOver = useRef(() => {})
  useEffect(() => {
    onReady?.({ // once: it sets what counts as "unchanged"
      blocks: () => book.blocks(), markdown: () => Book.markdown(book.blocks()), render: (b) => Book.markdown(b),
      replace: () => {}, focus: () => {}, flush: () => handOver.current(), isEmpty: () => false, pages: () => [],
    })
  }, [book]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!editable) return
    let timer = 0, pending = false
    const busy = () => [...sheets.current.values()].some((s) => s.writing)
    const flush = () => { window.clearTimeout(timer); pending = false; book.extend(); again((n) => n + 1); change.current?.() }
    // like the drawing block: nothing else runs between two letters
    const rest = () => { if (busy()) timer = window.setTimeout(rest, REST_MS); else flush() }
    handOver.current = () => { if (pending) flush() }
    book.changed = (what) => {
      if (what === 'shape' || !pending) { book.extend(); again((n) => n + 1) }
      pending = true
      window.clearTimeout(timer)
      timer = window.setTimeout(rest, REST_MS)
    }
    book.extend()
    again((n) => n + 1)
    const pack = window.setInterval(() => { if (!busy()) book.pack(20_000) }, 15_000)
    return () => { handOver.current(); window.clearInterval(pack); book.changed = () => {}; handOver.current = () => {} }
  }, [book, editable])

  // ------------------------------------------------ moving around

  /** Zooms keeping the point x, y of the screen where it is. */
  const zoomBy = useCallback((factor: number, x?: number, y?: number) => {
    const s = scroll.current!, p = pages.current!
    const next = Math.min(3, Math.max(0.5, zoomRef.current * factor))
    const r = s.getBoundingClientRect()
    const cx = x ?? r.left + r.width / 2, cy = y ?? r.top + r.height / 2
    const before = p.getBoundingClientRect(), fx = (cx - before.left) / before.width, fy = (cy - before.top) / before.height
    zoomRef.current = next
    p.style.setProperty('--zoom', String(next))
    const after = p.getBoundingClientRect()
    s.scrollBy({ left: after.left + fx * after.width - cx, top: after.top + fy * after.height - cy, behavior: 'instant' })
    setZoomState(next)
  }, [])
  useEffect(() => (editable ? fingerPan(pages.current!, { scroller: () => scroll.current, alone: () => !finger.current, zoom: zoomBy }) : undefined), [editable, zoomBy])

  const onScroll = () => {
    const s = scroll.current!, mid = s.getBoundingClientRect().top + s.clientHeight / 2
    const i = [...pages.current!.querySelectorAll('.ink-leaf')].findIndex((l) => l.getBoundingClientRect().bottom > mid)
    setAt(i < 0 ? book.leaves.length - 1 : i)
  }
  const go = (l: Leaf | null | undefined) => { if (l) document.getElementById(`folha-${l.id}`)?.scrollIntoView({ block: 'start', behavior: 'smooth' }) }
  const show = (l: Leaf | null) => { // after undo: only if it is out of sight
    const r = l && document.getElementById(`folha-${l.id}`)?.getBoundingClientRect()
    if (r && (r.bottom < 80 || r.top > innerHeight - 80)) go(l)
  }

  // the address of a sheet or of a piece of it
  useEffect(() => {
    const to = readHash(hash)
    const leaf = to && document.getElementById(`folha-${to.id}`)
    if (!to || !leaf) return
    const top = to.box ? (to.box[1] / SHEET_HEIGHT) * leaf.clientHeight - 120 : -12
    scroll.current!.scrollTop += leaf.getBoundingClientRect().top - scroll.current!.getBoundingClientRect().top + top
    if (!to.box) return
    setMark({ id: to.id, box: to.box })
    const timer = window.setTimeout(() => setMark(null), 4000)
    return () => window.clearTimeout(timer)
  }, [hash])

  const leaf = book.leaves[Math.min(at, book.leaves.length - 1)]
  const [act] = useState<Actions>(() => ({
    add: (l, h, x, y) => book.set(l, { links: [...l.links, { kind: h.kind, id: h.id, label: h.label, x: Math.round(Math.min(x, WIDTH - 160)), y: Math.round(y) }] }),
    link: (l, b) => {
      const url = `${location.origin}/notebook/entries/${pageId}${sheetHash(l.id, b && b.map((n) => Math.max(0, n)))}`
      const done = () => notifications.show({ message: t('ink.linkReady') })
      if (navigator.clipboard) navigator.clipboard.writeText(url).then(done, () => notifications.show({ message: url, autoClose: false }))
      else notifications.show({ message: url, autoClose: false }) // plain http: the browser doesn't let us copy
    },
    insert: (l) => { const fresh = book.insert(l); window.setTimeout(() => go(fresh), 60) },
    remove: (l) => {
      const back = book.remove(l)
      const id = notifications.show({ message: <>{t('ink.sheetRemoved')} <Button size="compact-xs" variant="light" ml={8} onClick={() => { back(); notifications.hide(id) }}>{t('ink.undo')}</Button></>, autoClose: 10_000 })
    },
    sheet: (l, s) => { if (s) sheets.current.set(l, s); else sheets.current.delete(l) },
  }))
  /** The top of the sheet that is on the screen, in sheet units. */
  const inSight = () => {
    const r = document.getElementById(`folha-${leaf.id}`)!.getBoundingClientRect(), top = scroll.current!.getBoundingClientRect().top
    return Math.min(SHEET_HEIGHT - 60, Math.max(30, ((top + 70 - r.top) * WIDTH) / r.width))
  }
  useHotkeys(editable ? [['mod+Z', () => show(book.undo())], ['mod+shift+Z', () => show(book.redo())], ['mod+Y', () => show(book.redo())]] : [])

  return (
    <div className="ink-book">
      <div className="ink-dock no-print">
        {editable && (
          <Tools paper={leaf.ink.paper} onPaper={(p) => leaf.ink.setPaper(p)} undo={book.canUndo ? () => show(book.undo()) : null} redo={book.canRedo ? () => show(book.redo()) : null} onPaste={(s) => sheets.current.get(leaf)?.paste(s)}
            onUnder={(p) => { const l = book.under(leaf, p); window.setTimeout(() => go(l), 60) }} onClear={leaf.ink.bg ? () => leaf.ink.setUnder('') : null}>
            <span className="ink-bar" />
            <LinkButton label={t('ink.link')} onPick={(h) => act.add(leaf, h, 40, inSight())} />
          </Tools>
        )}
        <div className="ink-tools">
          <ActionIcon variant="subtle" color="gray" size="lg" aria-label={t('ink.zoomOut')} title={t('ink.zoomOut')} onClick={() => zoomBy(1 / 1.25)}><IconZoomOut size={19} /></ActionIcon>
          <UnstyledButton className="ink-zoom" title={t('ink.zoomReset')} onClick={() => zoomBy(1 / zoom)}>{Math.round(zoom * 100)}%</UnstyledButton>
          <ActionIcon variant="subtle" color="gray" size="lg" aria-label={t('ink.zoomIn')} title={t('ink.zoomIn')} onClick={() => zoomBy(1.25)}><IconZoomIn size={19} /></ActionIcon>
          <span className="ink-bar" />
          <Menu position="bottom-end">
            <Menu.Target><UnstyledButton className="ink-zoom" aria-label={t('ink.goTo')} title={t('ink.goTo')}>{Math.min(at, book.leaves.length - 1) + 1} / {book.leaves.length}</UnstyledButton></Menu.Target>
            <Menu.Dropdown><ScrollArea.Autosize mah={360}>{book.leaves.map((l, i) => <Menu.Item key={l.id} fw={l === leaf ? 700 : undefined} onClick={() => go(l)}>{t('ink.sheet', { n: i + 1 })}{l.title && `: ${l.title}`}</Menu.Item>)}</ScrollArea.Autosize></Menu.Dropdown>
          </Menu>
        </div>
      </div>
      <div className="ink-scroll" ref={scroll} onScroll={onScroll}>
        {head}
        {editable && !isSecureContext && <Text size="xs" c="orange" ta="center" mb={6} className="no-print">{t('ink.insecure')}</Text>}
        <div className="ink-pages" ref={pages} data-edit={editable || undefined}>
          {book.leaves.map((l, i) => <LeafView key={l.id} leaf={l} n={i + 1} editable={editable} book={book} act={act} mark={mark?.id === l.id ? mark.box : null} v={v} />)}
          {editable && <Button className="no-print" variant="subtle" color="gray" leftSection={<IconPlus size={16} />} onClick={() => act.insert(book.leaves[book.leaves.length - 1])}>{t('ink.addSheet')}</Button>}
        </div>
        {foot}
      </div>
    </div>
  )
}
