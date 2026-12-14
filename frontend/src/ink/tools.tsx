// The pen case (one for every sheet on this device), its tool bar, and a sheet on the screen with its selection.
import { ActionIcon, Group, Menu, Popover, Slider, Switch, Text, Tooltip, UnstyledButton } from '@mantine/core'
import {
  IconAdjustmentsHorizontal, IconArrowBackUp, IconArrowForwardUp, IconClipboard, IconCopy, IconEraser, IconHighlight, IconLassoPolygon, IconNotebook, IconPencil, IconPhoto, IconTrash,
} from '@tabler/icons-react'
import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { askUnder } from './askUnder'
import type { Under } from './under'
import { Ink, PAPERS, Sheet, WIDTH, type Box, type Paper, type Stroke, type Tool } from './sheet'
import './sketch.css'

const PENS = ['#1c2a6b', '#212529', '#c92a2a', '#2b8a3e', '#e8590c', '#862e9c']
const MARKERS = ['#fff08a', '#b8f2c0', '#ffc9de', '#b5e3ff']

interface Case { kind: Tool['kind']; pen: string; marker: string; size: number; assist: number; finger: boolean }
const KEY = 'quanta.ink'
const START: Case = { kind: 'pen', pen: PENS[0], marker: MARKERS[0], size: 2.4, assist: 0.4, finger: false }
const read = (): Case => { try { return { ...START, ...JSON.parse(localStorage.getItem(KEY) ?? '{}') } } catch { return START } }
const toTool = (c: Case): Tool => ({ kind: c.kind, color: c.kind === 'marker' ? c.marker : c.pen, size: c.kind === 'marker' ? 13 : c.size, assist: c.assist, finger: c.finger })

let box = read()
let tool = toTool(box)
let copied: Stroke[] = []
const listeners = new Set<() => void>()
const listen = (f: () => void) => { listeners.add(f); return () => { listeners.delete(f) } }
const tell = () => { for (const f of [...listeners]) f() }
const set = (change: Partial<Case>) => { box = { ...box, ...change }; tool = toTool(box); localStorage.setItem(KEY, JSON.stringify(box)); tell() }
const useCase = () => useSyncExternalStore(listen, () => box)
export const useTool = () => useSyncExternalStore(listen, () => tool)
const useCopied = () => useSyncExternalStore(listen, () => copied)

export function Tools({ paper, onPaper, undo, redo, onPaste, onUnder, onClear, children }: {
  paper: Paper; onPaper: (p: Paper) => void; undo: (() => void) | null; redo: (() => void) | null; onPaste: (s: Stroke[]) => void
  /** write over a photo or a PDF */ onUnder: (p: Under[]) => void; /** take away the picture under the writing, if there is one */ onClear: (() => void) | null; children?: ReactNode
}) {
  const { t } = useTranslation()
  const c = useCase()
  const clip = useCopied()
  const colors = c.kind === 'marker' ? MARKERS : PENS
  const item = (kind: Tool['kind'], Icon: typeof IconPencil) => (
    <Tooltip label={t(`ink.${kind}`)}><ActionIcon variant={c.kind === kind ? 'filled' : 'subtle'} color={c.kind === kind ? undefined : 'gray'} size="lg" onClick={() => set({ kind })} aria-label={t(`ink.${kind}`)} aria-pressed={c.kind === kind}><Icon size={19} /></ActionIcon></Tooltip>
  )
  return (
    <Group className="ink-tools no-print" gap={4} wrap="wrap">
      {item('pen', IconPencil)}{item('marker', IconHighlight)}{item('eraser', IconEraser)}{item('lasso', IconLassoPolygon)}
      <span className="ink-bar" />
      {(c.kind === 'pen' || c.kind === 'marker') && colors.map((v) => (
        <UnstyledButton key={v} className="ink-color" style={{ background: v }} data-on={v === (c.kind === 'marker' ? c.marker : c.pen) || undefined} aria-label={`${t('ink.color')} ${v}`} onClick={() => set(c.kind === 'marker' ? { marker: v } : { pen: v })} />
      ))}
      <Popover position="bottom" withArrow>
        <Popover.Target><Tooltip label={t('ink.adjust')}><ActionIcon variant="subtle" color="gray" size="lg" aria-label={t('ink.adjust')}><IconAdjustmentsHorizontal size={19} /></ActionIcon></Tooltip></Popover.Target>
        <Popover.Dropdown w={270}>
          <Text size="sm">{t('ink.size')}</Text>
          <Slider min={1} max={8} step={0.2} value={c.size} onChange={(size) => set({ size })} label={(v) => v.toFixed(1)} mb="sm" />
          <Text size="sm">{t('ink.assist')}</Text>
          <Slider min={0} max={100} value={Math.round(c.assist * 100)} onChange={(v) => set({ assist: v / 100 })} />
          <Text size="xs" c="dimmed" mt={4} mb="sm">{t('ink.assistHelp')}</Text>
          <Switch checked={c.finger} onChange={(e) => set({ finger: e.currentTarget.checked })} label={t('ink.finger')} description={t('ink.fingerHelp')} />
        </Popover.Dropdown>
      </Popover>
      <Menu position="bottom">
        <Menu.Target><Tooltip label={t('ink.paper')}><ActionIcon variant="subtle" color="gray" size="lg" aria-label={t('ink.paper')}><IconNotebook size={19} /></ActionIcon></Tooltip></Menu.Target>
        <Menu.Dropdown>{PAPERS.map((p) => <Menu.Item key={p} fw={paper === p ? 700 : undefined} onClick={() => onPaper(p)}>{t(`ink.papers.${p}`)}</Menu.Item>)}{onClear && <Menu.Item color="red" onClick={onClear}>{t('ink.underRemove')}</Menu.Item>}</Menu.Dropdown>
      </Menu>
      <Tooltip label={t('ink.under')}><ActionIcon variant="subtle" color="gray" size="lg" aria-label={t('ink.under')} onClick={async () => { const p = await askUnder(); if (p.length) onUnder(p) }}><IconPhoto size={19} /></ActionIcon></Tooltip>
      {clip.length > 0 && <Tooltip label={t('ink.paste')}><ActionIcon variant="subtle" color="gray" size="lg" aria-label={t('ink.paste')} onClick={() => { set({ kind: 'lasso' }); onPaste(clip) }}><IconClipboard size={19} /></ActionIcon></Tooltip>}
      <span className="ink-bar" />
      <ActionIcon variant="subtle" color="gray" size="lg" disabled={!undo} onClick={() => undo?.()} aria-label={t('ink.undo')} title={t('ink.undo')}><IconArrowBackUp size={19} /></ActionIcon>
      <ActionIcon variant="subtle" color="gray" size="lg" disabled={!redo} onClick={() => redo?.()} aria-label={t('ink.redo')} title={t('ink.redo')}><IconArrowForwardUp size={19} /></ActionIcon>
      {children}
    </Group>
  )
}

/** A sheet on the screen. `more` adds buttons to the bar of the selection. */
export function SheetView({ data, editable, grows, pans, sheetRef, more }: {
  data: Ink; editable: boolean; grows?: boolean; pans?: boolean; sheetRef?: (s: Sheet | null) => void; more?: (b: Box, done: () => void) => ReactNode
}) {
  const { t } = useTranslation()
  const host = useRef<HTMLDivElement>(null)
  const sheet = useRef<Sheet | null>(null)
  const current = useTool()
  const [picked, setPicked] = useState<Box | null>(null)
  useEffect(() => {
    const s = new Sheet(host.current!, data, { grows, pans, selected: setPicked })
    sheet.current = s
    sheetRef?.(s)
    return () => { sheetRef?.(null); sheet.current = null; s.destroy() }
  }, [data, grows, pans]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { sheet.current?.setTool(editable ? current : null) }, [editable, current, data, grows, pans])
  const s = sheet.current
  const none = () => s?.select([])
  return (
    <>
      <div ref={host} className="ink-sheet" data-tool={editable ? current.kind : undefined} role="img" aria-label={t('ink.block')} />
      {picked && s && (
        <div className="ink-picked" style={{ left: `${(picked[0] / WIDTH) * 100}%`, top: `${(picked[1] / data.height) * 100}%`, width: `${((picked[2] - picked[0]) / WIDTH) * 100}%`, height: `${((picked[3] - picked[1]) / data.height) * 100}%` }}>
          <div className="ink-picked-bar" data-below={picked[1] < 70 || undefined} style={{ [picked[0] > WIDTH / 2 ? 'right' : 'left']: -4 }}>
            <ActionIcon variant="subtle" color="gray" size="lg" aria-label={t('ink.copy')} title={t('ink.copy')} onClick={() => { copied = s.selection; tell(); none() }}><IconCopy size={18} /></ActionIcon>
            {more?.(picked, none)}
            <ActionIcon variant="subtle" color="red" size="lg" aria-label={t('ink.remove')} title={t('ink.remove')} onClick={() => s.removeSelected()}><IconTrash size={18} /></ActionIcon>
          </div>
        </div>
      )}
    </>
  )
}
