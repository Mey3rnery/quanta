// Small pieces the project, task and advising screens share.
import { Avatar, Badge, Button, type ButtonProps, Checkbox, Group, type MantineSize, Menu, MultiSelect, Text, Tooltip, UnstyledButton } from '@mantine/core'
import { DateInput } from '@mantine/dates'
import dayjs from 'dayjs'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { PALETTE, STATUS_COLOR, STATUSES, type Person, type Status, type Task } from './model'
import { attempt, useStale } from './usePlan'

export const useLang = () => { const { i18n } = useTranslation(); return { lang: i18n.language, pt: i18n.language === 'pt-BR' } }

/** "12/03", with the year only when it isn't this one. */
export const dayText = (d: string | null | undefined, year?: boolean) => {
  if (!d) return ''
  const x = dayjs(d), pt = dayjs.locale() === 'pt-br', y = year ?? !x.isSame(dayjs(), 'year')
  return x.format(pt ? (y ? 'DD/MM/YY' : 'DD/MM') : y ? 'MMM D, YY' : 'MMM D')
}

export function DayInput({ label, value, onChange, description, disabled, required, error, clearable = true, size, w }: {
  label?: string; value: string | null | undefined; onChange: (v: string | null) => void; description?: string; disabled?: boolean; required?: boolean; error?: string; clearable?: boolean; size?: MantineSize; w?: number
}) {
  const { pt } = useLang()
  return <DateInput label={label} description={description} value={value ?? null} disabled={disabled} required={required} error={error} clearable={clearable && !disabled} size={size} w={w}
    valueFormat={pt ? 'DD/MM/YYYY' : 'MMM D, YYYY'} placeholder={pt ? 'dd/mm/aaaa' : 'yyyy-mm-dd'}
    dateParser={(s) => {
      const m = s.trim().match(/^(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?$/)
      const d = m && pt ? dayjs(`${m[3] ? m[3].padStart(4, '20') : dayjs().year()}-${m[2].padStart(2, '0')}-${m[1].padStart(2, '0')}`) : dayjs(s)
      return d.isValid() ? d.format('YYYY-MM-DD') : null
    }} onChange={(v) => onChange(v ? dayjs(v).format('YYYY-MM-DD') : null)} />
}

export function Face({ p, size = 24 }: { p: Person; size?: number }) {
  const letters = p.name.split(/\s+/).filter(Boolean).slice(0, 2).map((x) => x[0]!.toUpperCase()).join('')
  return <Tooltip label={p.name}><Avatar size={size} radius="xl" variant="filled" color={PALETTE[p.id % PALETTE.length]} aria-label={p.name}>{letters}</Avatar></Tooltip>
}
export function Faces({ people, size = 24, max = 4 }: { people: Person[]; size?: number; max?: number }) {
  return (
    <Avatar.Group spacing={size / 3}>
      {people.slice(0, max).map((p) => <Face key={p.id} p={p} size={size} />)}
      {people.length > max && <Avatar size={size} radius="xl">+{people.length - max}</Avatar>}
    </Avatar.Group>
  )
}

export function StatusPick({ value, onChange, size = 'sm' }: { value: Status; onChange?: (s: Status) => void; size?: string }) {
  const { t } = useTranslation()
  const badge = <Badge color={STATUS_COLOR[value]} variant={value === 'done' ? 'filled' : 'light'} size={size} style={{ cursor: onChange ? 'pointer' : undefined }}>{t(`tasks.status.${value}`)}</Badge>
  if (!onChange) return badge
  return (
    <Menu withinPortal shadow="md">
      <Menu.Target><UnstyledButton aria-label={t('tasks.statusLabel')} onClick={(e) => e.stopPropagation()}>{badge}</UnstyledButton></Menu.Target>
      <Menu.Dropdown onClick={(e) => e.stopPropagation()}>{STATUSES.map((s) => <Menu.Item key={s} onClick={() => onChange(s)}><Badge color={STATUS_COLOR[s]} variant="light">{t(`tasks.status.${s}`)}</Badge></Menu.Item>)}</Menu.Dropdown>
    </Menu>
  )
}

export function PeoplePick({ people, value, onChange, label, disabled, size }: { people: Person[]; value: number[]; onChange: (ids: number[]) => void; label?: string; disabled?: boolean; size?: string }) {
  const { t } = useTranslation()
  return <MultiSelect label={label} searchable hidePickedOptions disabled={disabled} size={size} value={value.map(String)} onChange={(v) => onChange(v.map(Number))} nothingFoundMessage={t('common.none')}
    placeholder={value.length ? undefined : t('tasks.choosePeople')} data={people.map((p) => ({ value: String(p.id), label: p.name === p.username ? p.name : `${p.name} (@${p.username})` }))} />
}

/** Asks "really?" on the button itself instead of opening a dialog. */
export function SureButton({ onSure, children, sure, ...rest }: ButtonProps & { onSure: () => void; children: React.ReactNode; sure?: string }) {
  const { t } = useTranslation()
  const [asking, ask] = useState(false)
  useEffect(() => { if (asking) { const id = setTimeout(() => ask(false), 4000); return () => clearTimeout(id) } }, [asking])
  return <Button color="red" variant={asking ? 'filled' : 'subtle'} {...rest} onClick={() => { if (asking) { ask(false); onSure() } else ask(true) }}>{asking ? sure ?? t('tasks.sure') : children}</Button>
}

/** One task in a list: tick it, or open it. */
export function TaskLine({ task, onOpen, showProject = true, showPeople = false }: { task: Task; onOpen: (t: Task) => void; showProject?: boolean; showPeople?: boolean }) {
  const { t } = useTranslation()
  const stale = useStale()
  const [off, setOff] = useState(false) // ticked: crossed out at once
  const done = off || task.status === 'done'
  const tick = async () => { setOff(!done); await attempt(api(`/research/tasks/${task.id}`, { method: 'PATCH', json: { status: done ? 'todo' : 'done' } })); stale(); setOff(false) }
  return (
    <Group gap="sm" wrap="nowrap" className="task-line">
      <Checkbox checked={done} onChange={tick} radius="xl" aria-label={t('tasks.tick', { title: task.title })} />
      <UnstyledButton onClick={() => onOpen(task)} style={{ flex: 1, minWidth: 0 }}>
        <Text size="sm" truncate td={done ? 'line-through' : undefined} c={done ? 'dimmed' : undefined}>{task.priority === 2 && '❗ '}{task.title}</Text>
        {showProject && task.project && <Text size="xs" c="dimmed" truncate>{task.project.name}</Text>}
      </UnstyledButton>
      {showPeople && <Faces people={task.people} size={22} />}
      {task.status !== 'todo' && task.status !== 'done' && <Badge size="xs" variant="light" color={STATUS_COLOR[task.status]}>{t(`tasks.status.${task.status}`)}</Badge>}
      {task.until && <Text size="xs" fw={task.late ? 700 : 400} c={task.late ? 'red' : 'dimmed'} style={{ whiteSpace: 'nowrap' }}>{task.late && `${t('tasks.late')} · `}{dayText(task.until)}</Text>}
    </Group>
  )
}
