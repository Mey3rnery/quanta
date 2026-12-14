// The PERT/CPM diagram: boxes you can drag, arrows you draw from one box to the next.
import '@xyflow/react/dist/style.css'
import { graphlib, layout } from '@dagrejs/dagre'
import { ActionIcon, Button, Group, NumberInput, Paper, Progress, Select, Stack, Text, Tooltip, useComputedColorScheme } from '@mantine/core'
import { useClickOutside } from '@mantine/hooks'
import { IconFlag, IconLayoutDistributeHorizontal, IconNotebook, IconTrash } from '@tabler/icons-react'
import { Background, BackgroundVariant, Controls, type Edge, getNodesBounds, Handle, MarkerType, MiniMap, type Node, type NodeProps, Panel, Position, ReactFlow, ReactFlowProvider, useNodesState, useReactFlow } from '@xyflow/react'
import { createContext, memo, useContext, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { dayText, Faces, useLang } from './bits'
import { colorOf, estimate, kindName, type Link, type LinkKind, type Look, lookOf, numbers, type Plan, short, type Task } from './model'
import type { Shot } from './picture'
import { type PlanStore, useSimulation } from './usePlan'

type Box = Node<{ task: Task; color: string | null; n: number; chance?: number; gone?: boolean }, 'step' | 'mile'>
type Frame = Node<{ title: string; color: string | null }, 'phase'>
type Any = Box | Frame

const View = createContext<{ look: Look; plan: Plan } | null>(null)
const SIZE: Record<Look['box'], number> = { classic: 224, card: 208, compact: 168 }
const GAP = { tight: [40, 18], normal: [72, 32], wide: [130, 60] } as const

function heightOf(t: Task, look: Look) {
  if (t.kind === 'milestone') return 58
  const extras = look.shows.filter((s) => s !== 'progress').length
  return (look.box === 'classic' ? 108 : look.box === 'card' ? 70 : 44) + (look.box === 'compact' ? 0 : (extras ? 26 : 0) + (look.shows.includes('progress') ? 8 : 0))
}

/** Where each box goes: where someone put it, or where the automatic layout says. */
function place(plan: Plan, look: Look): Map<number, { x: number; y: number }> {
  const acts = plan.tasks.filter((t) => t.kind !== 'phase'), w = SIZE[look.box], [far, near] = GAP[look.gap]
  const auto = new Map<number, { x: number; y: number }>()
  const run = (compound: boolean) => {
    const g = new graphlib.Graph({ compound, multigraph: false })
    g.setGraph({ rankdir: look.dir, ranksep: far, nodesep: near, marginx: 20, marginy: 20 })
    g.setDefaultEdgeLabel(() => ({}))
    if (compound) for (const p of plan.tasks) if (p.kind === 'phase') g.setNode(`p${p.id}`, {})
    for (const t of acts) {
      g.setNode(String(t.id), { width: w, height: heightOf(t, look) })
      if (compound && t.parent_id) g.setParent(String(t.id), `p${t.parent_id}`)
    }
    if (compound) for (const p of plan.tasks) if (p.kind === 'phase' && p.parent_id) g.setParent(`p${p.id}`, `p${p.parent_id}`)
    for (const l of plan.links) g.setEdge(String(l.before_id), String(l.after_id))
    layout(g)
    for (const t of acts) { const n = g.node(String(t.id)) as { x: number; y: number }; auto.set(t.id, { x: n.x - w / 2, y: n.y - heightOf(t, look) / 2 }) }
  }
  try { run(look.phases && plan.tasks.some((t) => t.kind === 'phase')) } catch { run(false) }
  const set = new Map(acts.filter((t) => t.x !== null && t.y !== null).map((t) => [t.id, { x: t.x!, y: t.y! }]))
  if (!set.size) return auto
  // a new step in a diagram arranged by hand goes after what it depends on, in the first free place
  const free = (x: number, y: number) => ![...set.values()].some((p) => Math.abs(p.x - x) < w + 10 && Math.abs(p.y - y) < 120)
  for (const t of acts) {
    if (set.has(t.id)) continue
    const from = plan.links.filter((l) => l.after_id === t.id).map((l) => set.get(l.before_id)).filter((p) => !!p)
    let { x, y } = from.length ? (look.dir === 'LR' ? { x: Math.max(...from.map((p) => p.x)) + w + far, y: from[0].y } : { x: from[0].x, y: Math.max(...from.map((p) => p.y)) + 120 + far }) : auto.get(t.id)!
    for (let i = 0; i < 200 && !free(x, y); i++) if (look.dir === 'LR') y += 60; else x += 60
    set.set(t.id, { x, y })
  }
  return set
}

function Extras({ t, look, plan, chance }: { t: Task; look: Look; plan: Plan; chance?: number }) {
  const { t: tr } = useTranslation(), { lang } = useLang()
  const bits: React.ReactNode[] = []
  for (const s of look.shows) {
    if (s === 'estimates' && t.best !== null) bits.push(<Tooltip key={s} label={tr('plan.shows.estimates')}><span>{estimate(t, lang)}</span></Tooltip>)
    if (s === 'cost' && t.cost) bits.push(<span key={s}>{t.cost.toLocaleString(lang, { style: 'currency', currency: 'BRL', maximumFractionDigits: 0 })}</span>)
    if (s === 'pages' && t.pages.length) bits.push(<span key={s}><IconNotebook size={12} style={{ verticalAlign: -2 }} /> {t.pages.length}</span>)
    if (s === 'chance' && chance !== undefined && t.status !== 'done') bits.push(<Tooltip key={s} label={tr('plan.oftenHelp')}><span>⚠ {Math.round(chance * 100)}%</span></Tooltip>)
    if (s.startsWith('f:')) { const f = plan.settings.fields.find((x) => `f:${x.id}` === s), v = f && t.custom[f.id]; if (f && v !== null && v !== undefined && v !== '') bits.push(<Tooltip key={s} label={f.name}><span className="pert-field">{f.type === 'date' ? dayText(String(v)) : String(v)}</span></Tooltip>) }
  }
  const people = look.shows.includes('people') && t.people.length > 0
  if (look.shows.filter((s) => s !== 'progress').length === 0) return null
  return <div className="pert-extras">{people && <Faces people={t.people} size={18} max={3} />}<div className="pert-bits">{bits}</div></div>
}

const Handles = ({ look }: { look: Look }) => (
  <>
    <Handle type="target" position={look.dir === 'LR' ? Position.Left : Position.Top} />
    <Handle type="source" position={look.dir === 'LR' ? Position.Right : Position.Bottom} />
  </>
)

const StepBox = memo(function StepBox({ data, selected }: NodeProps<Box>) {
  const { look, plan } = useContext(View)!, { t: tr } = useTranslation(), { lang } = useLang()
  const { task: t, color, n, chance } = data, c = t.calc, crit = !!c?.critical
  const style = { '--box': color ?? 'var(--mantine-color-gray-5)', '--crit': look.critical, width: SIZE[look.box] } as React.CSSProperties
  const dates = look.values === 'dates', num = (v?: number) => short(v, lang)
  if (t.kind === 'milestone') return (
    <div className={`pert-box pert-mile${crit ? ' critical' : ''}${selected ? ' selected' : ''}`} data-done={t.status === 'done' || undefined} style={style}>
      <Handles look={look} /><IconFlag size={18} color={crit ? look.critical : color ?? undefined} /><div style={{ minWidth: 0 }}><div className="pert-title">{t.title}</div><div className="pert-date">{dayText(c?.end)}</div></div>
    </div>
  )
  return (
    <div className={`pert-box pert-${look.box}${crit ? ' critical' : ''}${selected ? ' selected' : ''}`} data-done={t.status === 'done' || undefined} style={style}>
      <Handles look={look} />
      {look.box === 'classic' ? (
        <>
          <div className="pert-row">
            <Tooltip label={tr('plan.cell.es')}><span>{dates ? dayText(c?.start) : num(c?.es)}</span></Tooltip>
            <Tooltip label={tr('plan.cell.days')}><b>{tr('plan.nDays', { n: num(t.days) })}</b></Tooltip>
            <Tooltip label={tr('plan.cell.ef')}><span>{dates ? dayText(c?.end) : num(c?.ef)}</span></Tooltip>
          </div>
          <div className="pert-title"><small>{n}</small> {t.title}</div>
          <div className="pert-row bottom">
            <Tooltip label={tr('plan.cell.ls')}><span>{num(c?.ls)}</span></Tooltip>
            <Tooltip label={tr('plan.cell.slack')}><span>{tr('plan.slackN', { n: num(c?.slack) })}</span></Tooltip>
            <Tooltip label={tr('plan.cell.lf')}><span>{num(c?.lf)}</span></Tooltip>
          </div>
        </>
      ) : (
        <div className="pert-body"><div className="pert-title"><small>{n}</small> {t.title}</div><div className="pert-date">{dayText(c?.start)} – {dayText(c?.end)}{look.box === 'card' && ` · ${tr('plan.nDays', { n: num(t.days) })}`}</div></div>
      )}
      {look.box !== 'compact' && <Extras t={t} look={look} plan={plan} chance={chance} />}
      {look.box !== 'compact' && look.shows.includes('progress') && <Progress value={t.status === 'done' ? 100 : t.progress} size={5} radius={0} color={t.status === 'done' ? 'teal' : 'blue'} aria-label={`${t.progress}%`} />}
    </div>
  )
})

const PhaseFrame = memo(function PhaseFrame({ data }: NodeProps<Frame>) {
  return <div className="pert-phase" style={{ '--box': data.color ?? 'var(--mantine-color-gray-5)' } as React.CSSProperties}><span>{data.title}</span></div>
})
const TYPES = { step: StepBox, mile: StepBox, phase: PhaseFrame }
const LINE = { curve: 'default', step: 'smoothstep', straight: 'straight' } as const

/** The frames around the phases, from where their boxes are now. */
function frames(plan: Plan, look: Look, boxes: Any[]): Frame[] {
  if (!look.phases) return []
  const out: Frame[] = [], at = new Map(boxes.filter((b) => b.type !== 'phase').map((b) => [Number(b.id), b]))
  const visit = (p: Task, depth: number): { x: number; y: number; r: number; b: number } | null => {
    const areas = plan.tasks.filter((t) => t.parent_id === p.id).map((t) => {
      if (t.kind === 'phase') return visit(t, depth + 1)
      const n = at.get(t.id)
      return n ? { x: n.position.x, y: n.position.y, r: n.position.x + (n.measured?.width ?? SIZE[look.box]), b: n.position.y + (n.measured?.height ?? heightOf(t, look)) } : null
    }).filter((a) => a !== null)
    if (!areas.length) return null
    const a = { x: Math.min(...areas.map((v) => v.x)) - 14, y: Math.min(...areas.map((v) => v.y)) - 34, r: Math.max(...areas.map((v) => v.r)) + 14, b: Math.max(...areas.map((v) => v.b)) + 14 }
    out.push({ id: `p${p.id}`, type: 'phase', position: { x: a.x, y: a.y }, width: a.r - a.x, height: a.b - a.y, data: { title: p.title, color: colorOf(p, { ...look, color: 'phase' }, plan.tasks) }, draggable: false, selectable: true, connectable: false, zIndex: -10 + depth })
    return a
  }
  for (const p of plan.tasks) if (p.kind === 'phase' && !p.parent_id) visit(p, 0)
  return out
}

export interface NetworkHandle { shot: () => Shot | null }
interface Props { store: PlanStore; onOpen: (id: number) => void; handle: React.Ref<NetworkHandle> }

function Flow({ store, onOpen, handle }: Props) {
  const { t } = useTranslation(), { pt, lang } = useLang()
  const { plan } = store, look = lookOf(plan.settings), edit = plan.project.can_edit
  const scheme = useComputedColorScheme()
  const flow = useReactFlow<Any>()
  const sim = useSimulation(plan.project.id, look.shows.includes('chance') && plan.tasks.length > 0)
  const spots = useMemo(() => place(plan, look), [plan]) // eslint-disable-line react-hooks/exhaustive-deps
  const boxes = useMemo<Box[]>(() => {
    const nums = numbers(plan.tasks)
    return plan.tasks.filter((x) => x.kind !== 'phase').map((x) => ({ id: String(x.id), type: x.kind === 'milestone' ? 'mile' as const : 'step' as const, position: spots.get(x.id)!, draggable: edit,
      data: { task: x, color: colorOf(x, look, plan.tasks), n: nums.get(x.id)!, chance: sim.data?.often[x.id] } }))
  }, [plan, spots, sim.data]) // eslint-disable-line react-hooks/exhaustive-deps
  const [nodes, setNodes, onNodesChange] = useNodesState<Any>(boxes)
  useEffect(() => { setNodes((old) => boxes.map((b) => { const o = old.find((x) => x.id === b.id); return o ? { ...b, measured: o.measured, selected: o.selected } as Any : b })) }, [boxes, setNodes])
  const shown = useMemo(() => [...frames(plan, look, nodes), ...nodes], [plan, nodes]) // eslint-disable-line react-hooks/exhaustive-deps
  const [line, setLine] = useState<{ link: Link; x: number; y: number } | null>(null)
  const away = useClickOutside(() => setLine(null), ['mousedown', 'touchstart'])

  const edges = useMemo<Edge[]>(() => {
    const crit = new Map(plan.tasks.map((x) => [x.id, x.calc]))
    return plan.links.map((l) => {
      const a = crit.get(l.before_id), b = crit.get(l.after_id)
      // an arrow is on the critical path when both ends are and nothing waits in between
      const gap = a && b ? { FS: b.es! - a.ef!, SS: b.es! - a.es!, FF: b.ef! - a.ef!, SF: b.ef! - a.es! }[l.kind] - l.lag : 1
      const hot = !!a?.critical && !!b?.critical && gap < 1e-6
      const color = hot ? look.critical : 'var(--mantine-color-gray-5)'
      return { id: String(l.id), source: String(l.before_id), target: String(l.after_id), type: LINE[look.line], style: { stroke: color, strokeWidth: hot ? 2.6 : 1.6 }, markerEnd: { type: MarkerType.ArrowClosed, color, width: 16, height: 16 },
        label: l.kind !== 'FS' || l.lag ? `${kindName(l.kind, pt)}${l.lag ? (l.lag > 0 ? '+' : '') + short(l.lag, lang) : ''}` : undefined, interactionWidth: 24,
        // plain colours: variables don't survive in the saved picture
        labelStyle: { fontSize: 11, fontFamily: 'sans-serif', fill: scheme === 'dark' ? '#e9ecef' : '#212529' }, labelBgStyle: { fill: scheme === 'dark' ? '#1a1b1e' : '#ffffff' } }
    })
  }, [plan, look.line, look.critical, pt, lang, scheme])

  useImperativeHandle(handle, () => ({
    shot: () => {
      const el = document.querySelector<HTMLElement>('.pert-flow .react-flow__viewport')
      if (!el) return null
      const b = getNodesBounds(flow.getNodes()), m = 30
      return { el, width: Math.ceil(b.width + 2 * m), height: Math.ceil(b.height + 2 * m), style: { width: `${b.width + 2 * m}px`, height: `${b.height + 2 * m}px`, transform: `translate(${m - b.x}px, ${m - b.y}px) scale(1)` } }
    },
  }), [flow])
  // a long plan would open too small to read: start where the work is
  const now = useRef(0)
  useEffect(() => { now.current = (plan.tasks.find((x) => x.kind !== 'phase' && x.status === 'doing') ?? plan.tasks.find((x) => x.kind !== 'phase' && x.status !== 'done'))?.id ?? 0 }, [plan])
  useEffect(() => {
    const id = setTimeout(async () => {
      await flow.fitView({ padding: 0.12, maxZoom: 1.1 })
      const n = flow.getInternalNode(String(now.current))
      if (flow.getZoom() < 0.6 && n) flow.setCenter(n.internals.positionAbsolute.x + Math.min(260, (document.querySelector('.pert-flow')?.clientWidth ?? 900) / 3), n.internals.positionAbsolute.y + 40, { zoom: 0.8 })
    }, 60)
    return () => clearTimeout(id)
  }, [look.dir, look.gap, look.box, flow])

  const put = (l: Link, change: Partial<Link>) => { const next = { ...l, ...change }; setLine((x) => x && { ...x, link: next }); store.send(`/research/projects/${store.id}/links`, { method: 'PUT', json: { before_id: l.before_id, after_id: l.after_id, kind: next.kind, lag: next.lag } }) }
  const fresh = async (x: number, y: number, after?: number) => {
    const p = flow.screenToFlowPosition({ x, y })
    const out = await store.add({ title: t('plan.newStep'), days: 5, x: Math.round(p.x), y: Math.round(p.y), after_id: after })
    if (out?.task_id) onOpen(out.task_id)
  }
  const tidy = async () => { await store.send(`/research/projects/${store.id}/positions`, { method: 'PUT', json: { spots: Object.fromEntries(plan.tasks.filter((x) => x.kind !== 'phase').map((x) => [x.id, null])) } }); setTimeout(() => flow.fitView({ padding: 0.12, maxZoom: 1.1, duration: 300 }), 80) }

  return (
    <View.Provider value={useMemo(() => ({ look, plan }), [plan])}>{/* eslint-disable-line react-hooks/exhaustive-deps */}
      <div className="pert-flow" onDoubleClick={(e) => { if (edit && (e.target as HTMLElement).classList.contains('react-flow__pane')) fresh(e.clientX, e.clientY) }}>
        <ReactFlow<Any> nodes={shown} edges={edges} nodeTypes={TYPES} onNodesChange={onNodesChange} forceColorMode={scheme} minZoom={0.1} maxZoom={2} fitView fitViewOptions={{ padding: 0.12, maxZoom: 1.1 }}
          zoomOnDoubleClick={false} deleteKeyCode={null} nodesConnectable={edit} connectionRadius={40} snapToGrid={look.grid} snapGrid={[10, 10]} nodeDragThreshold={4}
          onNodeClick={(_, n) => onOpen(Number(n.id.replace('p', '')))}
          onNodeDragStop={(_, __, moved) => store.send(`/research/projects/${store.id}/positions`, { method: 'PUT', json: { spots: Object.fromEntries(
            // the first box moved by hand keeps all the others where they are
            (plan.tasks.some((x) => x.x !== null) ? moved : nodes.map((n) => moved.find((m) => m.id === n.id) ?? n)).filter((n) => n.type !== 'phase').map((n) => [n.id, [Math.round(n.position.x), Math.round(n.position.y)]])) } })}
          onConnect={(c) => store.send(`/research/projects/${store.id}/links`, { method: 'PUT', json: { before_id: Number(c.source), after_id: Number(c.target) } })}
          onConnectEnd={(e, s) => { if (edit && !s.toNode && s.fromNode && s.fromHandle?.type === 'source') { const p = 'changedTouches' in e ? e.changedTouches[0] : e; if ((e.target as HTMLElement)?.closest?.('.react-flow__pane')) fresh(p.clientX, p.clientY, Number(s.fromNode.id)) } }}
          onEdgeClick={(e, g) => edit && setLine({ link: plan.links.find((l) => String(l.id) === g.id)!, x: e.clientX, y: e.clientY })}>
          {look.grid && <Background variant={BackgroundVariant.Dots} gap={20} size={1.2} />}
          <Controls showInteractive={false} />
          {plan.tasks.length > 25 && <MiniMap pannable zoomable />}
          {edit && <Panel position="top-right"><Button size="xs" variant="default" leftSection={<IconLayoutDistributeHorizontal size={15} />} onClick={tidy}>{t('plan.tidy')}</Button></Panel>}
          {edit && <Panel position="bottom-center"><Text size="xs" c="dimmed" className="pert-hint">{t('plan.diagramHint')}</Text></Panel>}
        </ReactFlow>
        {line && (
          <Paper ref={away} withBorder shadow="lg" p="sm" style={{ position: 'fixed', zIndex: 300, left: Math.min(line.x, innerWidth - 300), top: Math.min(line.y + 10, innerHeight - 190), width: 280 }}>
            <Stack gap="xs">
              <Select size="xs" label={t('plan.linkKind')} allowDeselect={false} comboboxProps={{ withinPortal: false }} value={line.link.kind} data={(['FS', 'SS', 'FF', 'SF'] as const).map((k) => ({ value: k, label: `${kindName(k, pt)} · ${t(`plan.link.${k}`)}` }))} onChange={(v) => put(line.link, { kind: v as LinkKind })} />
              <Group align="flex-end" justify="space-between">
                <NumberInput size="xs" w={150} label={t('plan.lag')} decimalSeparator="," value={line.link.lag} onChange={(v) => typeof v === 'number' && v !== line.link.lag && put(line.link, { lag: v })} />
                <ActionIcon variant="light" color="red" size={30} aria-label={t('tasks.remove')} onClick={() => { store.send(`/research/projects/${store.id}/links/${line.link.id}`, { method: 'DELETE' }); setLine(null) }}><IconTrash size={16} /></ActionIcon>
              </Group>
            </Stack>
          </Paper>
        )}
      </div>
    </View.Provider>
  )
}

export default function Network(props: Props) {
  return <ReactFlowProvider><Flow {...props} /></ReactFlowProvider>
}
