// What was lent, to whom and until when; and what the laboratory borrowed.
import { Badge, Button, Group, Modal, Paper, SegmentedControl, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { IconArrowBackUp, IconPlus } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { type RefHit, RefSelect } from '../../components/links'
import { dayText, DayInput } from '../research/bits'
import type { Person } from '../research/model'
import { attempt, useStale } from '../research/usePlan'
import { LabPick, MemberPick, useMyLabs } from './common'

export interface Loan { id: number; lab_id: number; lab_code: string; way: 'out' | 'in'; what: string; item_id: number | null; equipment_id: number | null; person: Person | null; outside: string; contact: string; taken: string; due: string | null; returned: string | null; note: string; late: boolean; can_edit: boolean }

function Form({ loan, onClose, onDone }: { loan: Loan | null; onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation(), { labs, lab } = useMyLabs()
  const [v, setV] = useState({ lab_id: loan?.lab_id ?? lab?.id, way: loan?.way ?? 'out', what: loan?.what ?? '', item_id: loan?.item_id ?? null, equipment_id: loan?.equipment_id ?? null, person_id: loan?.person?.id ?? null as number | null, outside: loan?.outside ?? '', contact: loan?.contact ?? '', taken: loan?.taken ?? null as string | null, due: loan?.due ?? null as string | null, note: loan?.note ?? '' })
  const [to, setTo] = useState(loan?.outside ? 'outside' : 'member'), [item, setItem] = useState<RefHit | null>(null)
  const inside = to === 'member' && v.way === 'out', members = labs.find((l) => l.id === v.lab_id)?.members ?? []
  const save = async () => { const json = { ...v, outside: inside ? '' : v.outside, contact: inside ? '' : v.contact, person_id: v.way === 'in' || inside ? v.person_id : null }; if (await attempt(api(loan ? `/team/loans/${loan.id}` : '/team/loans', { method: loan ? 'PUT' : 'POST', json }))) onDone() }
  return (
    <Modal opened onClose={onClose} title={t(loan ? 'loan.edit' : 'loan.new')}>
      <Stack>
        {!loan && <SegmentedControl value={v.way} onChange={(way) => setV({ ...v, way })} data={[{ value: 'out', label: t('loan.out') }, { value: 'in', label: t('loan.in') }]} />}
        <LabPick labs={labs} value={v.lab_id} label={t('proj.lab')} onChange={(lab_id) => setV({ ...v, lab_id, person_id: null })} />
        {v.way === 'out' && !loan && <RefSelect kind="item" label={t('loan.fromStock')} value={item} onChange={(h) => { setItem(h); setV({ ...v, item_id: h?.id ?? null, what: h?.label ?? v.what }) }} />}
        <TextInput label={t('loan.what')} placeholder={t('loan.whatHint')} value={v.what} onChange={(e) => setV({ ...v, what: e.currentTarget.value })} />
        {v.way === 'out' && <SegmentedControl value={to} onChange={setTo} data={[{ value: 'member', label: t('loan.member') }, { value: 'outside', label: t('loan.outsider') }]} />}
        {(inside || v.way === 'in') && <MemberPick label={t(v.way === 'in' ? 'loan.responsible' : 'loan.who')} clearable members={members} value={v.person_id} onChange={(person_id) => setV({ ...v, person_id })} />}
        {!inside && <><TextInput label={t(v.way === 'in' ? 'loan.owner' : 'loan.who')} placeholder={t('loan.outsideHint')} value={v.outside} onChange={(e) => setV({ ...v, outside: e.currentTarget.value })} /><TextInput label={t('loan.contact')} value={v.contact} onChange={(e) => setV({ ...v, contact: e.currentTarget.value })} /></>}
        <Group grow><DayInput label={t('loan.taken')} value={v.taken} onChange={(taken) => setV({ ...v, taken })} /><DayInput label={t('loan.due')} value={v.due} onChange={(due) => setV({ ...v, due })} /></Group>
        <TextInput label={t('train.note')} value={v.note} onChange={(e) => setV({ ...v, note: e.currentTarget.value })} />
        <Group justify="flex-end"><Button disabled={!v.what.trim() || !v.lab_id || (inside ? !v.person_id : !v.outside.trim())} onClick={save}>{t('common.save')}</Button></Group>
      </Stack>
    </Modal>
  )
}

export default function Loans() {
  const { t } = useTranslation(), { labs } = useMyLabs(), stale = useStale()
  const [tab, setTab] = useState('open'), [form, setForm] = useState<Loan | 'new' | null>(null)
  const q = useQuery({ queryKey: ['loans', tab], queryFn: () => api<Loan[]>(`/team/loans${tab === 'done' ? '?returned=true' : ''}`) })
  const done = () => { setForm(null); q.refetch(); stale() }
  const back = async (x: Loan, undo = false) => { await attempt(api(`/team/loans/${x.id}/return`, { json: { undo } })); done() }
  return (
    <Stack gap="lg">
      <Group justify="space-between"><div><Title order={2}>{t('loan.title')}</Title><Text c="dimmed" size="sm">{t('loan.subtitle')}</Text></div>{labs.length > 0 && <Button leftSection={<IconPlus size={16} />} onClick={() => setForm('new')}>{t('loan.new')}</Button>}</Group>
      <SegmentedControl w="fit-content" value={tab} onChange={setTab} data={[{ value: 'open', label: t('loan.open') }, { value: 'done', label: t('loan.done') }]} />
      {q.data?.length === 0 && <Text c="dimmed" ta="center" py="xl">{t('loan.none')}</Text>}
      {!!q.data?.length && (
        <Paper withBorder><Table.ScrollContainer minWidth={700}><Table verticalSpacing="sm">
          <Table.Thead><Table.Tr><Table.Th>{t('loan.what')}</Table.Th><Table.Th>{t('loan.who')}</Table.Th><Table.Th>{t('loan.taken')}</Table.Th><Table.Th>{t(tab === 'done' ? 'loan.returned' : 'loan.due')}</Table.Th><Table.Th /></Table.Tr></Table.Thead>
          <Table.Tbody>{q.data.map((x) => (
            <Table.Tr key={x.id}>
              <Table.Td><Text size="sm" fw={500}>{x.item_id ? <Link to={`/inventory/${x.item_id}`}>{x.what}</Link> : x.what}</Text><Group gap={4}><Badge size="xs" variant="light" color={x.way === 'in' ? 'grape' : 'indigo'}>{t(x.way === 'in' ? 'loan.in' : 'loan.out')}</Badge><Text size="xs" c="dimmed">{x.lab_code}{x.note && ` · ${x.note}`}</Text></Group></Table.Td>
              <Table.Td><Text size="sm">{x.way === 'in' ? x.outside : x.person?.name ?? x.outside}</Text><Text size="xs" c="dimmed">{x.contact}{x.way === 'in' && x.person && ` ${x.person.name}`}</Text></Table.Td>
              <Table.Td>{dayText(x.taken, true)}</Table.Td>
              <Table.Td><Text size="sm" c={x.late ? 'red' : undefined} fw={x.late ? 700 : 400}>{dayText(x.returned ?? x.due, true) || '–'}</Text></Table.Td>
              <Table.Td><Group gap="xs" justify="flex-end" wrap="nowrap">{x.can_edit && !x.returned && <><Button size="compact-sm" variant="light" onClick={() => back(x)}>{t('loan.giveBack')}</Button><Button size="compact-sm" variant="subtle" onClick={() => setForm(x)}>{t('common.edit')}</Button></>}{x.can_edit && x.returned && <Button size="compact-sm" variant="subtle" leftSection={<IconArrowBackUp size={14} />} onClick={() => back(x, true)}>{t('loan.undo')}</Button>}</Group></Table.Td>
            </Table.Tr>
          ))}</Table.Tbody>
        </Table></Table.ScrollContainer></Paper>
      )}
      {form && <Form loan={form === 'new' ? null : form} onClose={() => setForm(null)} onDone={done} />}
    </Stack>
  )
}
