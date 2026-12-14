// The plan as a table: type in it, drag the lines, choose the columns.
import { ActionIcon, Group, Menu, Progress, Text, TextInput, UnstyledButton } from '@mantine/core'
import { IconArrowDown, IconArrowUp, IconChevronDown, IconChevronRight, IconDots, IconFlag, IconGripVertical, IconIndentDecrease, IconIndentIncrease, IconTrash } from '@tabler/icons-react'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { dayText, Faces, StatusPick, useLang } from './bits'
import { colorOf, depText, estimate, lookOf, numbers, outline, parseDeps, parseEstimate, short, type Task } from './model'
import { fail, type PlanStore } from './usePlan'

function Cell({ value, onSave, disabled, w, label, bold }: { value: string; onSave: (v: string) => void; disabled: boolean; w?: number | string; label: string; bold?: boolean }) {
  const [text, setText] = useState<string | null>(null)
  return <TextInput variant="unstyled" size="xs" w={w} aria-label={label} disabled={disabled} value={text ?? value} styles={{ input: { fontWeight: bold ? 700 : undefined, fontSize: 13.5, color: 'inherit', opacity: 1, cursor: disabled ? 'default' : undefined, background: 'none' } }}
    onChange={(e) => setText(e.currentTarget.value)} onBlur={() => { if (text !== null && text !== value) onSave(text); setText(null) }}
    onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') { setText(null); e.currentTarget.blur() } }} />
}

export default function Table({ store, onOpen }: { store: PlanStore; onOpen: (id: number) => void }) {
  const { t } = useTranslation(), { lang, pt } = useLang()
  const { plan, patch, send, id } = store, look = lookOf(plan.settings), edit = plan.project.can_edit
  const [folded, setFolded] = useState<Set<number>>(new Set()), [dragging, setDragging] = useState<number | null>(null), [over, setOver] = useState<number | null>(null)
  const [title, setTitle] = useState('')
  const rows = outline(plan.tasks, folded), nums = useMemo(() => numbers(plan.tasks), [plan.tasks])
  const byNumber = useMemo(() => new Map([...nums].map(([k, v]) => [v, k])), [nums])
  const perWeek = plan.settings.weekdays.length
  const cols = look.columns, fields = plan.settings.fields.filter((f) => cols.includes(`f:${f.id}`))

  /** Puts a line before another one, in the same phase as that one. */
  const order = (list: { task: Task }[], parent?: { id: number; to: number | null }) =>
    send(`/research/projects/${id}/order`, { method: 'PUT', json: list.map(({ task }) => ({ id: task.id, parent_id: parent?.id === task.id ? parent.to : task.parent_id })) })
  const block = (task: Task) => { const all = outline(plan.tasks), i = all.findIndex((r) => r.task.id === task.id); let j = i + 1; while (j < all.length && all[j].depth > all[i].depth) j++; return { all, i, j } }
  const drop = (moved: number, target: Task, inside: boolean) => {
    const task = plan.tasks.find((x) => x.id === moved)!, { all, i, j } = block(task)
    const piece = all.slice(i, j)
    if (piece.some((r) => r.task.id === target.id)) return
    const rest = [...all.slice(0, i), ...all.slice(j)], at = rest.findIndex((r) => r.task.id === target.id)
    if (inside) { let end = at + 1; while (end < rest.length && rest[end].depth > rest[at].depth) end++; order([...rest.slice(0, end), ...piece, ...rest.slice(end)], { id: moved, to: target.id }) }
    else order([...rest.slice(0, at), ...piece, ...rest.slice(at)], { id: moved, to: target.parent_id })
  }
  const step = (task: Task, dir: 1 | -1) => {
    const mates = outline(plan.tasks).filter((r) => r.task.parent_id === task.parent_id), k = mates.findIndex((r) => r.task.id === task.id) + dir
    if (k < 0 || k >= mates.length) return
    if (dir === -1) drop(task.id, mates[k].task, false)
    else drop(mates[k].task.id, task, false)
  }
  const phases = plan.tasks.filter((x) => x.kind === 'phase')
  const links = async (task: Task, text: string) => {
    const want = parseDeps(text, byNumber)
    if (!want) return fail(new Error(t('plan.badDeps')))
    const have = plan.links.filter((l) => l.after_id === task.id)
    for (const l of have) if (!want.some((w) => w.before_id === l.before_id)) await send(`/research/projects/${id}/links/${l.id}`, { method: 'DELETE' })
    for (const w of want) if (!have.some((l) => l.before_id === w.before_id && l.kind === w.kind && l.lag === w.lag)) if (!await send(`/research/projects/${id}/links`, { method: 'PUT', json: { ...w, after_id: task.id } })) break
  }
  const add = async () => { if (title.trim() && await store.add({ title: title.trim(), days: 5 })) setTitle('') }

  const cell = (task: Task, c: string) => {
    const k = task.calc, act = task.kind !== 'phase'
    switch (c) {
      case 'days': return task.kind === 'task' ? <Cell label={t('plan.duration')} disabled={!edit} w={84} value={estimate(task, lang)} onSave={(v) => { const e = parseEstimate(v, perWeek); if (e) patch(task.id, { ...e }); else fail(new Error(t('plan.badDuration'))) }} /> : null
      case 'after': return act ? <Cell label={t('plan.dependsOn')} disabled={!edit} w={110} value={depText(task, plan.links, nums, pt, lang)} onSave={(v) => links(task, v)} /> : null
      case 'people': return act ? <Faces people={task.people} size={22} /> : null
      case 'start': return dayText(k?.start)
      case 'end': return <Text size="sm" c={k?.end && task.status !== 'done' && act && (k.end < plan.today || (task.due && k.end > task.due)) ? 'red' : undefined}>{dayText(k?.end)}</Text>
      case 'slack': return act && task.status !== 'done' ? k?.critical ? <Text size="sm" fw={700} style={{ color: look.critical }}>{t('plan.critical')}</Text> : short(k?.slack, lang) : ''
      case 'free': return act && task.status !== 'done' ? short(k?.free, lang) : ''
      case 'progress': return <Group gap={6} wrap="nowrap" w={96}><Progress flex={1} value={k?.progress ?? task.progress} size="sm" color={(k?.progress ?? 0) >= 100 ? 'teal' : 'blue'} /><Text size="xs" w={32}>{Math.round(k?.progress ?? task.progress)}%</Text></Group>
      case 'status': return act ? <StatusPick value={task.status} size="sm" onChange={edit ? (status) => patch(task.id, { status }) : undefined} /> : null
      case 'cost': return task.cost ? task.cost.toLocaleString(lang, { style: 'currency', currency: 'BRL' }) : ''
      case 'pages': return task.pages.length || ''
      default: { const f = fields.find((x) => `f:${x.id}` === c)!, v = task.custom[f.id]; return v === null || v === undefined ? '' : f.type === 'date' ? dayText(String(v)) : typeof v === 'number' ? short(v, lang) : String(v) }
    }
  }
  const shown = cols.filter((c) => !c.startsWith('f:') || fields.some((f) => `f:${f.id}` === c))
  return (
    <div className="plan-table-wrap">
      <table className="plan-table">
        <thead><tr><th style={{ width: 54 }}>{t('plan.number')}</th><th style={{ minWidth: 240 }}>{t('plan.step')}</th>{shown.map((c) => <th key={c}>{c.startsWith('f:') ? fields.find((f) => `f:${f.id}` === c)!.name : t(`plan.columns.${c}`)}</th>)}<th style={{ width: 30 }} /></tr></thead>
        <tbody>
          {rows.map(({ task, depth }) => (
            <tr key={task.id} data-phase={task.kind === 'phase' || undefined} data-over={over === task.id || undefined} data-done={task.status === 'done' || undefined}
              onDragOver={(e) => { if (dragging && dragging !== task.id) { e.preventDefault(); setOver(task.id) } }} onDragLeave={() => setOver(null)}
              onDrop={(e) => { e.preventDefault(); if (dragging) drop(dragging, task, task.kind === 'phase'); setDragging(null); setOver(null) }}>
              <td>
                <Group gap={2} wrap="nowrap">
                  {edit && <span draggable className="plan-grip" onDragStart={(e) => { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(task.id)); setDragging(task.id) }} onDragEnd={() => { setDragging(null); setOver(null) }}><IconGripVertical size={14} /></span>}
                  <Text span size="xs" c="dimmed">{nums.get(task.id)}</Text>
                </Group>
              </td>
              <td>
                <Group gap={4} wrap="nowrap" style={{ paddingLeft: depth * 18 }}>
                  {task.kind === 'phase' ? <ActionIcon size="xs" variant="subtle" color="gray" aria-label={t('plan.fold')} onClick={() => setFolded((f) => { const n = new Set(f); if (!n.delete(task.id)) n.add(task.id); return n })}>{folded.has(task.id) ? <IconChevronRight size={14} /> : <IconChevronDown size={14} />}</ActionIcon>
                    : task.kind === 'milestone' ? <IconFlag size={14} style={{ flexShrink: 0 }} /> : <span className="plan-dot" style={{ background: colorOf(task, look, plan.tasks) ?? 'transparent' }} />}
                  <div style={{ flex: 1 }}><Cell label={t('tasks.title')} disabled={!edit} bold={task.kind === 'phase'} value={task.title} onSave={(v) => v.trim() && patch(task.id, { title: v.trim() })} /></div>
                  <UnstyledButton className="plan-open" onClick={() => onOpen(task.id)}>{t('plan.open')}</UnstyledButton>
                </Group>
              </td>
              {shown.map((c) => <td key={c} onClick={() => { if (!['days', 'after', 'status'].includes(c)) onOpen(task.id) }}>{cell(task, c)}</td>)}
              <td>
                {edit && (
                  <Menu withinPortal shadow="md" position="bottom-end">
                    <Menu.Target><ActionIcon size="sm" variant="subtle" color="gray" aria-label={t('plan.options')}><IconDots size={15} /></ActionIcon></Menu.Target>
                    <Menu.Dropdown>
                      <Menu.Item leftSection={<IconArrowUp size={14} />} onClick={() => step(task, -1)}>{t('plan.up')}</Menu.Item>
                      <Menu.Item leftSection={<IconArrowDown size={14} />} onClick={() => step(task, 1)}>{t('plan.down')}</Menu.Item>
                      {phases.filter((p) => p.id !== task.id && p.id !== task.parent_id).map((p) => <Menu.Item key={p.id} leftSection={<IconIndentIncrease size={14} />} onClick={() => patch(task.id, { parent_id: p.id })}>{t('plan.into', { phase: p.title })}</Menu.Item>)}
                      {task.parent_id && <Menu.Item leftSection={<IconIndentDecrease size={14} />} onClick={() => patch(task.id, { parent_id: null })}>{t('plan.outOfPhase')}</Menu.Item>}
                      {task.kind !== 'phase' && <Menu.Item color="red" leftSection={<IconTrash size={14} />} onClick={() => send(`/research/tasks/${task.id}`, { method: 'DELETE' })}>{t('tasks.delete')}</Menu.Item>}
                    </Menu.Dropdown>
                  </Menu>
                )}
              </td>
            </tr>
          ))}
          {edit && <tr><td /><td colSpan={shown.length + 2}><TextInput variant="unstyled" size="sm" placeholder={t('plan.addLine')} aria-label={t('plan.addLine')} value={title} onChange={(e) => setTitle(e.currentTarget.value)} onKeyDown={(e) => e.key === 'Enter' && add()} /></td></tr>}
        </tbody>
      </table>
    </div>
  )
}
