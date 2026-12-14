// Who is trained on what: people × instruments and courses.
import { ActionIcon, Alert, Button, Checkbox, Group, Loader, Menu, Modal, NumberInput, Paper, ScrollArea, Stack, Table, Text, TextInput, Title, Tooltip, UnstyledButton } from '@mantine/core'
import { IconCertificate, IconCheck, IconClock, IconDots, IconMicroscope, IconPlus, IconX } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { useAuth } from '../../auth'
import { dayText, DayInput, Face } from '../research/bits'
import type { Person } from '../research/model'
import { attempt, useStale } from '../research/usePlan'
import { FilePick, LabPick, STATE_COLOR, useMyLabs } from './common'

interface Cell { id: number; date: string; expires: string | null; note: string; filename: string; state: keyof typeof STATE_COLOR }
interface Column { key: string; name: string; kind: 'course' | 'equipment'; description: string; valid_months: number | null; everyone: boolean }
interface Matrix { can_manage: boolean; columns: Column[]; people: (Person & { cells: Record<string, Cell> })[]; requests: { id: number; key: string; user: Person; note: string; created_at: string; mine: boolean }[] }

export function AskTraining({ target, name, onClose, onDone }: { target: string; name: string; onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation()
  const [note, setNote] = useState('')
  const ask = async () => { if (await attempt(api(`/team/trainings/${target}/ask`, { json: { note } }))) onDone() }
  return <Modal opened onClose={onClose} title={t('train.askFor', { name })}><Stack><TextInput data-autofocus label={t('train.note')} placeholder={t('train.askHint')} value={note} onChange={(e) => setNote(e.currentTarget.value)} /><Group justify="flex-end"><Button onClick={ask}>{t('train.ask')}</Button></Group></Stack></Modal>
}

function CourseForm({ lab, course, onClose, onDone }: { lab: number; course: Column | null; onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation()
  const [v, setV] = useState({ name: course?.name ?? '', description: course?.description ?? '', valid_months: course?.valid_months ?? null as number | null, everyone: course?.everyone ?? false })
  const save = async () => { const r = await attempt(api(course ? `/team/courses/${course.key.slice(1)}` : `/team/courses?lab_id=${lab}`, { method: course ? 'PUT' : 'POST', json: v }).then(() => true)); if (r) onDone() }
  return (
    <Modal opened onClose={onClose} title={t(course ? 'train.editCourse' : 'train.newCourse')}>
      <Stack>
        <TextInput data-autofocus label={t('common.name')} placeholder={t('train.courseHint')} value={v.name} onChange={(e) => setV({ ...v, name: e.currentTarget.value })} />
        <TextInput label={t('common.description')} value={v.description} onChange={(e) => setV({ ...v, description: e.currentTarget.value })} />
        <NumberInput label={t('train.valid')} placeholder={t('train.forever')} min={1} value={v.valid_months ?? ''} onChange={(x) => setV({ ...v, valid_months: typeof x === 'number' ? x : null })} />
        <Checkbox label={t('train.everyone')} checked={v.everyone} onChange={(e) => setV({ ...v, everyone: e.currentTarget.checked })} />
        <Group justify="flex-end"><Button disabled={!v.name.trim()} onClick={save}>{t('common.save')}</Button></Group>
      </Stack>
    </Modal>
  )
}

function Record({ who, col, cell, onClose, onDone }: { who: Person; col: Column; cell?: Cell; onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation()
  const [date, setDate] = useState<string | null>(dayjs().format('YYYY-MM-DD')), [expires, setExpires] = useState<string | null>(null), [note, setNote] = useState(cell?.note ?? ''), [file, setFile] = useState<File | null>(null)
  const url = `/team/trainings/${col.key}/${who.id}`
  const save = async () => {
    const body = new FormData()
    if (date) body.append('date', date)
    if (expires) body.append('expires', expires)
    body.append('note', note)
    if (file) body.append('file', file)
    if (await attempt(api(url, { method: 'PUT', body }).then(() => true))) onDone()
  }
  return (
    <Modal opened onClose={onClose} title={`${who.name} · ${col.name}`}>
      <Stack>
        {cell && <Alert color={STATE_COLOR[cell.state]}>{t('train.since', { date: dayText(cell.date, true) })}{cell.expires && ` · ${t(cell.state === 'expired' ? 'train.expiredOn' : 'train.until', { date: dayText(cell.expires, true) })}`}{cell.note && <Text size="sm">{cell.note}</Text>}{cell.filename && <a href={`/api${url}/file`}>{cell.filename}</a>}</Alert>}
        <Group grow align="flex-start"><DayInput label={t('train.date')} clearable={false} value={date} onChange={setDate} /><DayInput label={t('train.expires')} description={col.valid_months && !expires ? t('train.auto', { n: col.valid_months }) : undefined} value={expires} onChange={setExpires} /></Group>
        <TextInput label={t('train.note')} value={note} onChange={(e) => setNote(e.currentTarget.value)} />
        <FilePick file={file} onPick={setFile} have={t('train.certificate')} />
        <Group justify="space-between">
          {cell ? <Button variant="subtle" color="red" onClick={async () => { if (await attempt(api(url, { method: 'DELETE' }).then(() => true))) onDone() }}>{t('train.revoke')}</Button> : <span />}
          <Button onClick={save}>{t(cell ? 'train.renew' : 'train.record')}</Button>
        </Group>
      </Stack>
    </Modal>
  )
}

export default function Trainings() {
  const { t } = useTranslation(), { user } = useAuth()
  const { labs, lab, setLab, ready } = useMyLabs(), stale = useStale()
  const q = useQuery({ queryKey: ['trainings', lab?.id], queryFn: () => api<Matrix>(`/team/trainings?lab_id=${lab!.id}`), enabled: !!lab })
  const [course, setCourse] = useState<Column | 'new' | null>(null), [rec, setRec] = useState<{ who: Person; col: Column } | null>(null), [ask, setAsk] = useState<Column | null>(null), [filter, setFilter] = useState('')
  const done = () => { setCourse(null); setRec(null); setAsk(null); q.refetch(); stale() }
  if (ready && !lab) return <Text c="dimmed">{t('team.noLab')}</Text>
  const m = q.data, cols = m?.columns ?? [], col = (k: string) => cols.find((c) => c.key === k)
  return (
    <Stack gap="lg">
      <Group justify="space-between"><div><Title order={2}>{t('train.title')}</Title><Text c="dimmed" size="sm">{t('train.subtitle')}</Text></div>
        <Group><LabPick labs={labs} value={lab?.id} onChange={setLab} />{m?.can_manage && <Button leftSection={<IconPlus size={16} />} onClick={() => setCourse('new')}>{t('train.newCourse')}</Button>}</Group></Group>
      {q.isPending && <Loader />}
      {!!m?.requests.length && (
        <Paper withBorder p="md"><Title order={5} mb="xs">{t('train.requests')}</Title>
          {m.requests.map((r) => <Group key={r.id} gap="sm" py={4}><Face p={r.user} /><Text size="sm" style={{ flex: 1 }}>{r.user.name} · <b>{col(r.key)?.name}</b>{r.note && <Text span c="dimmed" size="sm"> — {r.note}</Text>}</Text>
            {m.can_manage && col(r.key) ? <><Button size="compact-sm" onClick={() => setRec({ who: r.user, col: col(r.key)! })}>{t('train.record')}</Button><Button size="compact-sm" variant="subtle" color="red" onClick={async () => { await attempt(api(`/team/training-requests/${r.id}/refuse`, { json: { reply: '' } })); done() }}>{t('adv.refuse')}</Button></> : <Text size="xs" c="dimmed">{t('train.waiting')}</Text>}</Group>)}
        </Paper>
      )}
      {m && cols.length === 0 && <Text c="dimmed" ta="center" py="xl">{t('train.none')}</Text>}
      {m && cols.length > 0 && !m.can_manage && (
        <Paper withBorder p="md">
          {cols.map((c) => { const cell = m.people[0]?.cells[c.key], asked = m.requests.some((r) => r.key === c.key); return (
            <Group key={c.key} py={6} className="task-line">{c.kind === 'course' ? <IconCertificate size={18} /> : <IconMicroscope size={18} />}<div style={{ flex: 1 }}><Text size="sm" fw={500}>{c.name}</Text><Text size="xs" c={cell ? STATE_COLOR[cell.state] : 'dimmed'}>{cell ? (cell.expires ? t(cell.state === 'expired' ? 'train.expiredOn' : 'train.until', { date: dayText(cell.expires, true) }) : t('train.since', { date: dayText(cell.date, true) })) : t(c.everyone ? 'train.required' : 'train.notYet')}</Text></div>
              {cell?.filename && <Button size="compact-sm" variant="subtle" component="a" href={`/api/team/trainings/${c.key}/${user.id}/file`}>{t('train.certificate')}</Button>}
              {(!cell || cell.state !== 'ok') && (asked ? <Text size="xs" c="dimmed">{t('train.waiting')}</Text> : <Button size="compact-sm" variant="light" onClick={() => setAsk(c)}>{t('train.ask')}</Button>)}</Group>
          ) })}
        </Paper>
      )}
      {m?.can_manage && cols.length > 0 && (
        <>
          <TextInput w={260} size="xs" placeholder={t('common.search')} aria-label={t('common.search')} value={filter} onChange={(e) => setFilter(e.currentTarget.value)} />
          <ScrollArea type="auto" offsetScrollbars>
            <Table withTableBorder withColumnBorders className="matrix">
              <Table.Thead><Table.Tr><Table.Th>{t('train.person')}</Table.Th>{cols.map((c) => <Table.Th key={c.key}><Group gap={4} wrap="nowrap">{c.kind === 'course' ? <IconCertificate size={14} /> : <IconMicroscope size={14} />}<Tooltip label={c.description || c.name}><Text span size="xs" fw={600} lineClamp={2} maw={110}>{c.name}{c.everyone && ' *'}</Text></Tooltip>
                {c.kind === 'course' && <Menu withinPortal><Menu.Target><ActionIcon size="xs" variant="subtle" color="gray" aria-label={t('plan.options')}><IconDots size={12} /></ActionIcon></Menu.Target><Menu.Dropdown><Menu.Item onClick={() => setCourse(c)}>{t('common.edit')}</Menu.Item><Menu.Item color="red" onClick={async () => { await attempt(api(`/team/courses/${c.key.slice(1)}`, { method: 'DELETE' })); done() }}>{t('train.archive')}</Menu.Item></Menu.Dropdown></Menu>}</Group></Table.Th>)}</Table.Tr></Table.Thead>
              <Table.Tbody>
                {m.people.filter((p) => p.name.toLowerCase().includes(filter.toLowerCase())).map((p) => (
                  <Table.Tr key={p.id}><Table.Td><Group gap="xs" wrap="nowrap"><Face p={p} size={22} /><Text size="sm" truncate maw={170}>{p.name}</Text></Group></Table.Td>
                    {cols.map((c) => { const cell = p.cells[c.key]; return (
                      <Table.Td key={c.key} p={0}><Tooltip openDelay={300} label={cell ? (cell.expires ? t(cell.state === 'expired' ? 'train.expiredOn' : 'train.until', { date: dayText(cell.expires, true) }) : t('train.since', { date: dayText(cell.date, true) })) : t('train.notYet')}>
                        <UnstyledButton className="matrix-cell" data-state={cell?.state ?? (c.everyone ? 'missing' : 'none')} onClick={() => setRec({ who: p, col: c })} aria-label={`${p.name}: ${c.name}`}>
                          {cell ? cell.state === 'expired' ? <IconX size={16} /> : cell.state === 'soon' ? <IconClock size={16} /> : <IconCheck size={16} /> : c.everyone ? '!' : '·'}{cell?.expires && <span>{dayText(cell.expires)}</span>}
                        </UnstyledButton></Tooltip></Table.Td>
                    ) })}</Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </ScrollArea>
          <Text size="xs" c="dimmed">{t('train.legend')}</Text>
        </>
      )}
      {course && lab && <CourseForm lab={lab.id} course={course === 'new' ? null : course} onClose={() => setCourse(null)} onDone={done} />}
      {rec && <Record who={rec.who} col={rec.col} cell={m?.people.find((p) => p.id === rec.who.id)?.cells[rec.col.key]} onClose={() => setRec(null)} onDone={done} />}
      {ask && <AskTraining target={ask.key} name={ask.name} onClose={() => setAsk(null)} onDone={done} />}
    </Stack>
  )
}
