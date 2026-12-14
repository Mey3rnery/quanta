// Everything about one step or task. Each field is saved as soon as you leave it.
import { ActionIcon, Anchor, Button, Checkbox, Collapse, ColorSwatch, Divider, Drawer, Group, NumberInput, Select, SegmentedControl, Slider, Stack, Text, Textarea, TextInput, Tooltip } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { IconChevronDown, IconChevronRight, IconFilePlus, IconPlus, IconTrash, IconX } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { useUsers } from '../../components/common'
import { PageIcon, useNotebookActions, useTitle, useTree } from '../notebook/tree'
import { dayText, DayInput, PeoplePick, SureButton, useLang } from './bits'
import { estimate, type Field, kindName, type LinkKind, MANTINE, numbers, parseEstimate, type Person, short, STATUS_COLOR, STATUSES, type Task } from './model'
import { attempt, type PlanStore, usePlanQuery, usePlanStore, useStale } from './usePlan'

type Change = Record<string, unknown>

/** A text that is sent when you leave it. */
export function Saved({ value, onSave, area, ...rest }: { value: string; onSave: (v: string) => void; area?: boolean; label?: string; placeholder?: string; error?: string | false; description?: string; disabled?: boolean; size?: string; minRows?: number; className?: string; variant?: string; 'aria-label'?: string }) {
  const [text, setText] = useState<string | null>(null)
  const { minRows, ...plain } = rest
  const props = { value: text ?? value, onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setText(e.currentTarget.value), onBlur: () => { if (text !== null && text !== value) onSave(text); setText(null) } }
  return area ? <Textarea autosize minRows={minRows ?? 2} {...plain} {...props} /> : <TextInput {...plain} {...props} onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') { setText(null); e.stopPropagation() } }} />
}

function CustomInput({ f, value, onSave, disabled }: { f: Field; value: string | number | null | undefined; onSave: (v: string | number | null) => void; disabled: boolean }) {
  if (f.type === 'select') return <Select label={f.name} clearable disabled={disabled} data={f.options} value={value ? String(value) : null} onChange={onSave} />
  if (f.type === 'date') return <DayInput label={f.name} disabled={disabled} value={value ? String(value) : null} onChange={onSave} />
  if (f.type === 'number') return <NumberInput label={f.name} disabled={disabled} decimalSeparator="," defaultValue={value ?? ''} onBlur={(e) => { const v = Number(e.currentTarget.value.replace(',', '.')); onSave(e.currentTarget.value === '' || Number.isNaN(v) ? null : v) }} />
  return <Saved label={f.name} disabled={disabled} value={String(value ?? '')} onSave={(v) => onSave(v || null)} />
}

function Pages({ task, save, parent, disabled }: { task: Task; save: (c: Change) => void; parent: number | null; disabled: boolean }) {
  const { t } = useTranslation()
  const tree = useTree(), name = useTitle(), { create } = useNotebookActions()
  const ids = task.pages.map((p) => p.id)
  const fresh = async () => {
    const e = await create({ parent_id: parent, title: task.title }, false)
    if (e) save({ pages: [...ids, e.id] })
  }
  return (
    <div>
      <Text size="sm" fw={500}>{t('tasks.pages')}</Text>
      <Text size="xs" c="dimmed" mb={6}>{t('tasks.pagesHelp')}</Text>
      <Stack gap={4}>
        {task.pages.map((p) => (
          <Group key={p.id} gap={6} wrap="nowrap">
            <PageIcon icon={tree.data?.pages.find((x) => x.id === p.id)?.icon} />
            <Anchor component={Link} to={`/notebook/entries/${p.id}`} size="sm" truncate style={{ flex: 1 }}>{name(p.title)}</Anchor>
            {!disabled && <ActionIcon size="sm" variant="subtle" color="gray" aria-label={t('tasks.unlink')} onClick={() => save({ pages: ids.filter((i) => i !== p.id) })}><IconX size={14} /></ActionIcon>}
          </Group>
        ))}
        {task.hidden_pages > 0 && <Text size="xs" c="dimmed">{t('tasks.hiddenPages', { count: task.hidden_pages })}</Text>}
        {!disabled && (
          <Group gap="xs" wrap="nowrap">
            <Select flex={1} size="xs" searchable limit={60} placeholder={t('tasks.linkPage')} value={null} nothingFoundMessage={t('common.none')} onChange={(v) => v && save({ pages: [...ids, Number(v)] })}
              data={(tree.data?.pages ?? []).filter((p) => !ids.includes(p.id)).map((p) => ({ value: String(p.id), label: `${p.icon ? `${p.icon} ` : ''}${name(p.title)}` }))} />
            <Button size="xs" variant="light" leftSection={<IconFilePlus size={14} />} onClick={fresh}>{t('tasks.newPage')}</Button>
          </Group>
        )}
      </Stack>
    </div>
  )
}

function Checks({ task, save, disabled }: { task: Task; save: (c: Change) => void; disabled: boolean }) {
  const { t } = useTranslation()
  const [text, setText] = useState('')
  const list = task.checklist, set = (checklist: Task['checklist']) => save({ checklist })
  const add = () => { if (text.trim()) set([...list, { text: text.trim(), done: false }]); setText('') }
  return (
    <div>
      <Text size="sm" fw={500} mb={6}>{t('tasks.checklist')}{list.length > 0 && ` (${list.filter((c) => c.done).length}/${list.length})`}</Text>
      <Stack gap={4}>
        {list.map((c, i) => (
          <Group key={i} gap={6} wrap="nowrap">
            <Checkbox size="xs" label={c.text} checked={c.done} disabled={disabled} style={{ flex: 1 }} onChange={() => set(list.map((x, j) => (j === i ? { ...x, done: !x.done } : x)))} />
            {!disabled && <ActionIcon size="sm" variant="subtle" color="gray" aria-label={t('tasks.remove')} onClick={() => set(list.filter((_, j) => j !== i))}><IconX size={14} /></ActionIcon>}
          </Group>
        ))}
        {!disabled && <TextInput size="xs" placeholder={t('tasks.addCheck')} value={text} onChange={(e) => setText(e.currentTarget.value)} onKeyDown={(e) => e.key === 'Enter' && add()} onBlur={add} />}
      </Stack>
    </div>
  )
}

function Links({ task, store, disabled }: { task: Task; store: PlanStore; disabled: boolean }) {
  const { t } = useTranslation(), { pt, lang } = useLang()
  const { plan, id, send } = store
  const nums = numbers(plan.tasks), by = new Map(plan.tasks.map((x) => [x.id, x]))
  const before = plan.links.filter((l) => l.after_id === task.id), after = plan.links.filter((l) => l.before_id === task.id)
  const taken = new Set([task.id, ...before.map((l) => l.before_id)])
  const put = (before_id: number, kind: LinkKind = 'FS', lag = 0) => send(`/research/projects/${id}/links`, { method: 'PUT', json: { before_id, after_id: task.id, kind, lag } })
  return (
    <div>
      <Text size="sm" fw={500} mb={6}>{t('plan.dependsOn')}</Text>
      <Stack gap={6}>
        {before.map((l) => (
          <Group key={l.id} gap={6} wrap="nowrap">
            <Text size="sm" truncate style={{ flex: 1 }}>{nums.get(l.before_id)}. {by.get(l.before_id)?.title}</Text>
            <Tooltip label={t(`plan.link.${l.kind}`)} multiline w={240}>
              <Select size="xs" w={72} allowDeselect={false} disabled={disabled} value={l.kind} data={(['FS', 'SS', 'FF', 'SF'] as const).map((k) => ({ value: k, label: kindName(k, pt) }))} onChange={(v) => put(l.before_id, v as LinkKind, l.lag)} aria-label={t('plan.linkKind')} />
            </Tooltip>
            <NumberInput key={l.lag} size="xs" w={84} disabled={disabled} defaultValue={l.lag} suffix=" d" decimalSeparator="," aria-label={t('plan.lag')} onBlur={(e) => { const v = Number(e.currentTarget.value.replace(/[^\d,.-]/g, '').replace(',', '.')) || 0; if (v !== l.lag) put(l.before_id, l.kind, v) }} />
            {!disabled && <ActionIcon size="sm" variant="subtle" color="gray" aria-label={t('tasks.remove')} onClick={() => send(`/research/projects/${id}/links/${l.id}`, { method: 'DELETE' })}><IconX size={14} /></ActionIcon>}
          </Group>
        ))}
        {!disabled && <Select size="xs" searchable placeholder={t('plan.addDependency')} value={null} nothingFoundMessage={t('common.none')} onChange={(v) => v && put(Number(v))}
          data={plan.tasks.filter((x) => x.kind !== 'phase' && !taken.has(x.id)).map((x) => ({ value: String(x.id), label: `${nums.get(x.id)}. ${x.title}` }))} />}
        {before.length === 0 && disabled && <Text size="xs" c="dimmed">{t('common.none')}</Text>}
        {after.length > 0 && <Text size="xs" c="dimmed">{t('plan.holds')}: {after.map((l) => by.get(l.after_id)?.title).join(', ')}</Text>}
        {task.calc?.slack !== undefined && <Text size="xs" c={task.calc.critical ? 'red' : 'dimmed'}>{task.status === 'done' ? t('plan.wasDone') : task.calc.critical ? t('plan.isCritical') : t('plan.hasSlack', { count: Math.floor(task.calc.slack), n: short(task.calc.slack, lang) })}</Text>}
      </Stack>
    </div>
  )
}

interface FormProps { task: Task; save: (c: Change) => void; people: Person[]; editable: boolean; mine: boolean; store?: PlanStore; page: number | null; onDelete: () => void }

function Form({ task, save, people, editable, mine, store, page, onDelete }: FormProps) {
  const { t } = useTranslation(), { lang } = useLang()
  const { plan } = store ?? {}
  const perWeek = plan?.settings.weekdays.length ?? 5
  const [badDays, setBadDays] = useState(false)
  const [more, { toggle }] = useDisclosure(!!(task.cost || task.color || task.not_before))
  const ro = !editable, phase = task.kind === 'phase'
  return (
    <Stack gap="md" pb="xl">
      <Saved area minRows={1} variant="unstyled" className="task-title" aria-label={t('tasks.title')} value={task.title} disabled={ro} onSave={(v) => v.trim() && save({ title: v.trim().replace(/\n/g, ' ') })} />
      {store && <SegmentedControl size="xs" disabled={ro} value={task.kind} onChange={(kind) => save({ kind })} data={(['task', 'milestone', 'phase'] as const).map((k) => ({ value: k, label: t(`plan.kinds.${k}`) }))} />}
      {!phase && (
        <>
          <SegmentedControl size="sm" fullWidth disabled={ro && !mine} value={task.status} color={STATUS_COLOR[task.status]} onChange={(status) => save({ status })} data={STATUSES.map((s) => ({ value: s, label: t(`tasks.status.${s}`) }))} />
          {task.kind === 'task' && task.status !== 'done' && (
            <div>
              <Text size="sm" fw={500}>{t('tasks.progress')}</Text>
              <Slider key={task.progress} mx="sm" mt={4} mb="sm" disabled={ro && !mine} defaultValue={task.progress} step={5} label={(v) => `${v}%`} onChangeEnd={(progress) => save({ progress })} marks={[0, 25, 50, 75, 100].map((value) => ({ value, label: `${value}%` }))} thumbLabel={t('tasks.progress')} />
            </div>
          )}
          <PeoplePick label={t('tasks.people')} disabled={ro} people={[...people, ...task.people.filter((p) => !people.some((x) => x.id === p.id))]} value={task.people.map((p) => p.id)} onChange={(v) => save({ people: v })} />
        </>
      )}
      {store && task.kind === 'task' && (
        <Saved label={t('plan.duration')} description={t('plan.durationHelp')} disabled={ro} value={estimate(task, lang)} error={badDays && t('plan.badDuration')}
          onSave={(v) => { const e = parseEstimate(v, perWeek); setBadDays(!e); if (e) save({ ...e }) }} />
      )}
      {store && task.calc?.start && (
        <Group gap="xl">
          <div><Text size="xs" c="dimmed">{t('plan.start')}</Text><Text size="sm" fw={600}>{dayText(task.calc.start)}</Text></div>
          <div><Text size="xs" c="dimmed">{t('plan.end')}</Text><Text size="sm" fw={600}>{dayText(task.calc.end)}</Text></div>
          {task.base && <div><Text size="xs" c="dimmed">{t('plan.baseline')}</Text><Text size="sm">{dayText(task.base[0])} – {dayText(task.base[1])}</Text></div>}
        </Group>
      )}
      {store && plan && (
        <Select label={t('plan.phase')} disabled={ro} clearable placeholder={t('plan.noPhase')} value={task.parent_id ? String(task.parent_id) : null} onChange={(v) => save({ parent_id: v ? Number(v) : null })}
          data={plan.tasks.filter((x) => x.kind === 'phase' && x.id !== task.id).map((x) => ({ value: String(x.id), label: x.title }))} />
      )}
      {store && !phase && <Links task={task} store={store} disabled={ro} />}
      {!phase && (
        <Group grow align="flex-start">
          <DayInput label={t('tasks.due')} disabled={ro} value={task.due} onChange={(due) => save({ due })} />
          <Select label={t('tasks.priority')} allowDeselect={false} disabled={ro} value={String(task.priority)} data={[0, 1, 2].map((n) => ({ value: String(n), label: t(`tasks.priorities.${n}`) }))} onChange={(v) => save({ priority: Number(v) })} />
        </Group>
      )}
      <Divider />
      <Pages task={task} save={save} parent={page} disabled={ro} />
      {!phase && <Checks task={task} save={save} disabled={ro} />}
      <Saved area minRows={3} label={t('tasks.notes')} disabled={ro} value={task.notes} onSave={(notes) => save({ notes })} />
      {plan && plan.settings.fields.length > 0 && !phase && plan.settings.fields.map((f) => <CustomInput key={f.id} f={f} disabled={ro} value={task.custom[f.id]} onSave={(v) => save({ custom: { ...task.custom, [f.id]: v } })} />)}
      {store && (
        <>
          <Button variant="subtle" color="gray" size="compact-sm" w="fit-content" onClick={toggle} leftSection={more ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}>{t('plan.more')}</Button>
          <Collapse expanded={more}>
            <Stack gap="md">
              {!phase && (
                <>
                  <Group grow align="flex-start">
                    <DayInput label={t('plan.started')} disabled={ro} value={task.started} onChange={(started) => save({ started })} />
                    <DayInput label={t('plan.finished')} disabled={ro} value={task.finished} onChange={(finished) => save({ finished })} />
                  </Group>
                  <DayInput label={t('plan.notBefore')} description={t('plan.notBeforeHelp')} disabled={ro} value={task.not_before} onChange={(v) => save({ not_before: v })} />
                  <NumberInput label={t('plan.cost')} disabled={ro} defaultValue={task.cost ?? ''} min={0} decimalSeparator="," prefix="R$ " onBlur={(e) => { const s = e.currentTarget.value.replace(/[^\d,.]/g, '').replace(',', '.'); save({ cost: s ? Number(s) : null }) }} />
                </>
              )}
              <div>
                <Text size="sm" fw={500} mb={6}>{t('plan.color')}</Text>
                <Group gap={6}>
                  <Button size="compact-xs" variant={task.color ? 'default' : 'light'} disabled={ro} onClick={() => save({ color: '' })}>{t('plan.colorAuto')}</Button>
                  {Object.entries(MANTINE).map(([k, hex]) => <ColorSwatch key={k} component="button" type="button" disabled={ro} color={hex} size={22} aria-label={k} withShadow={task.color === k} style={{ cursor: 'pointer', outline: task.color === k ? `2px solid ${hex}` : undefined, outlineOffset: 2 }} onClick={() => save({ color: k })} />)}
                </Group>
              </div>
            </Stack>
          </Collapse>
        </>
      )}
      {editable && <SureButton leftSection={<IconTrash size={16} />} w="fit-content" sure={phase ? t('plan.sureDeletePhase') : undefined} onSure={onDelete}>{t('tasks.delete')}</SureButton>}
    </Stack>
  )
}

/** Inside a project page, where the plan is already open. */
export function PlanTaskDrawer({ store, id, onClose }: { store: PlanStore; id: number | null; onClose: () => void }) {
  const { t } = useTranslation()
  const task = store.plan.tasks.find((x) => x.id === id)
  const me = useQuery({ queryKey: ['me'], queryFn: () => api<{ id: number }>('/auth/me'), staleTime: Infinity })
  return (
    <Drawer opened={!!task} onClose={onClose} position="right" size={460} title={t(task ? `plan.kinds.${task.kind}` : 'plan.kinds.task')} overlayProps={{ backgroundOpacity: 0.15 }}>
      {task && <Form key={task.id} task={task} store={store} people={store.plan.project.team} page={store.plan.project.page_id} editable={store.plan.project.can_edit} mine={task.people.some((p) => p.id === me.data?.id)}
        save={(c) => store.patch(task.id, c)} onDelete={async () => { onClose(); await store.send(`/research/tasks/${task.id}`, { method: 'DELETE' }) }} />}
    </Drawer>
  )
}

function InPlan({ project, id, onClose }: { project: number; id: number; onClose: () => void }) {
  const q = usePlanQuery(project)
  return q.data ? <Loaded plan={q.data} id={id} onClose={onClose} /> : null
}
function Loaded({ plan, id, onClose }: { plan: PlanStore['plan']; id: number; onClose: () => void }) {
  return <PlanTaskDrawer store={usePlanStore(plan)} id={id} onClose={onClose} />
}

/** Anywhere else: lists of tasks, the first screen, advising. */
export function TaskDrawer({ task, onClose }: { task: Task | null; onClose: () => void }) {
  const { t } = useTranslation()
  const stale = useStale(), users = useUsers()
  const q = useQuery({ queryKey: ['tasks', 'one', task?.id], queryFn: () => api<Task>(`/research/tasks/${task!.id}`), enabled: !!task && !task.project_id })
  if (task?.project_id) return <InPlan project={task.project_id} id={task.id} onClose={onClose} />
  const now = q.data ?? task
  return (
    <Drawer opened={!!task} onClose={onClose} position="right" size={460} title={t('tasks.one')} overlayProps={{ backgroundOpacity: 0.15 }}>
      {now && <Form key={now.id} task={now} page={null} editable mine people={(users.data ?? []).filter((u) => u.active).map((u) => ({ id: u.id, name: u.full_name || u.username, username: u.username }))}
        save={async (c) => { await attempt(api(`/research/tasks/${now.id}`, { method: 'PATCH', json: c })); await q.refetch(); stale() }}
        onDelete={async () => { onClose(); await attempt(api(`/research/tasks/${now.id}`, { method: 'DELETE' })); stale() }} />}
    </Drawer>
  )
}

/** Write a task and press Enter. */
export function QuickTask({ extra, placeholder, onDone }: { extra?: Change; placeholder?: string; onDone?: () => void }) {
  const { t } = useTranslation()
  const stale = useStale()
  const [title, setTitle] = useState(''), [due, setDue] = useState<string | null>(null)
  const add = async () => {
    if (!title.trim()) return
    if (await attempt(api('/research/tasks', { json: { title: title.trim(), due, ...extra } }))) { setTitle(''); setDue(null); stale(); onDone?.() }
  }
  return (
    <Group gap="xs" wrap="nowrap" align="flex-end">
      <TextInput flex={1} placeholder={placeholder ?? t('tasks.quick')} aria-label={placeholder ?? t('tasks.quick')} value={title} onChange={(e) => setTitle(e.currentTarget.value)} onKeyDown={(e) => e.key === 'Enter' && add()} />
      <DayInput value={due} onChange={setDue} w={140} />
      <ActionIcon size={36} variant="light" aria-label={t('tasks.add')} onClick={add} disabled={!title.trim()}><IconPlus size={18} /></ActionIcon>
    </Group>
  )
}
