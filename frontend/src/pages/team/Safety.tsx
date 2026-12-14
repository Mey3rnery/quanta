// Incidents, protective equipment, radiation doses and documents with an expiry date.
import { Alert, Anchor, Badge, Button, Checkbox, FileButton, Group, Modal, NumberInput, Paper, SegmentedControl, Select, Stack, Table, Tabs, Text, Textarea, TextInput, Title } from '@mantine/core'
import { DateTimePicker } from '@mantine/dates'
import { IconAlertTriangle, IconFileCertificate, IconPlus, IconRadioactive, IconShieldCheck, IconTrash, IconUpload } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { api, type Lab } from '../../api'
import { fmtDate } from '../../i18n'
import { dayText, DayInput, SureButton, useLang } from '../research/bits'
import { type Person, short } from '../research/model'
import { attempt, useStale } from '../research/usePlan'
import { FilePick, LabPick, MemberPick, ReadersModal, STATE_COLOR, useMyLabs } from './common'

interface Incident { id: number; lab_id: number; lab_code: string; kind: string; severity: number; at: string; place: string; people: string; description: string; action: string; status: 'open' | 'closed'; by: Person | null; filename: string; can_manage: boolean }
interface Ppe { id: number; user: Person; item: string; ca: string; quantity: number; date: string; expires: string | null; state: keyof typeof STATE_COLOR }
interface DoseRow { user: Person; months: Record<string, { id: number; body: number; hands: number | null; dosimeter: string; note: string }>; body: number; hands: number; five: number; state: 'ok' | 'look' | 'over' }
export interface Doc { id: number; lab_id: number; lab_code: string; kind: string; title: string; number: string; notes: string; expires: string | null; state: keyof typeof STATE_COLOR; must_read: boolean; version: number; filename: string; updated_at: string; read: boolean; can_manage: boolean; readers: number | null; members: number }

const upload = (url: string, file: File) => { const body = new FormData(); body.append('file', file); return attempt(api(url, { body }).then(() => true)) }

function IncidentForm({ x, labs, lab, onClose, onDone }: { x: Incident | null; labs: Lab[]; lab?: Lab; onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation()
  const [v, setV] = useState({ lab_id: x?.lab_id ?? lab?.id, kind: x?.kind ?? 'near_miss', severity: x?.severity ?? 1, at: x ? dayjs(x.at).format('YYYY-MM-DD HH:mm:ss') : dayjs().format('YYYY-MM-DD HH:mm:ss') as string | null, place: x?.place ?? '', people: x?.people ?? '', description: x?.description ?? '', action: x?.action ?? '', status: x?.status ?? 'open' })
  const [file, setFile] = useState<File | null>(null)
  const save = async () => { const r = await attempt(api<Incident>(x ? `/team/incidents/${x.id}` : '/team/incidents', { method: x ? 'PUT' : 'POST', json: { ...v, at: dayjs(v.at).toISOString() } })); if (r) { if (file) await upload(`/team/incidents/${r.id}/file`, file); onDone() } }
  return (
    <Modal opened onClose={onClose} size="lg" title={t(x ? 'safety.incident' : 'safety.report')}>
      <Stack>
        <Alert color="blue">{t('safety.reportHelp')}</Alert>
        <LabPick labs={labs} value={v.lab_id} label={t('proj.lab')} onChange={(lab_id) => setV({ ...v, lab_id })} />
        <Group grow align="flex-start"><Select label={t('safety.kind')} allowDeselect={false} value={v.kind} onChange={(k) => setV({ ...v, kind: k! })} data={(['near_miss', 'accident', 'exposure', 'spill', 'fire', 'other'] as const).map((k) => ({ value: k, label: t(`safety.kinds.${k}`) }))} /><DateTimePicker label={t('safety.when')} valueFormat={t('adv.dateTime')} value={v.at} onChange={(at) => setV({ ...v, at })} /></Group>
        <div><Text size="sm" fw={500} mb={4}>{t('safety.severity')}</Text><SegmentedControl fullWidth value={String(v.severity)} onChange={(s) => setV({ ...v, severity: Number(s) })} data={[1, 2, 3].map((n) => ({ value: String(n), label: t(`safety.severities.${n}`) }))} /></div>
        <Textarea data-autofocus autosize minRows={3} label={t('safety.what')} value={v.description} onChange={(e) => setV({ ...v, description: e.currentTarget.value })} />
        <Group grow><TextInput label={t('safety.place')} value={v.place} onChange={(e) => setV({ ...v, place: e.currentTarget.value })} /><TextInput label={t('safety.people')} value={v.people} onChange={(e) => setV({ ...v, people: e.currentTarget.value })} /></Group>
        <Textarea autosize minRows={2} label={t('safety.action')} description={t('safety.actionHelp')} value={v.action} onChange={(e) => setV({ ...v, action: e.currentTarget.value })} />
        <FilePick file={file} onPick={setFile} have={x?.filename || t('safety.photo')} />
        {x?.can_manage && <Checkbox label={t('safety.close')} checked={v.status === 'closed'} onChange={(e) => setV({ ...v, status: e.currentTarget.checked ? 'closed' : 'open' })} />}
        <Group justify="flex-end"><Button disabled={!v.description.trim() || !v.lab_id || !v.at} onClick={save}>{t('common.save')}</Button></Group>
      </Stack>
    </Modal>
  )
}

function Incidents() {
  const { t } = useTranslation(), { labs, lab } = useMyLabs(), stale = useStale()
  const q = useQuery({ queryKey: ['incidents'], queryFn: () => api<Incident[]>('/team/incidents') })
  const [form, setForm] = useState<Incident | 'new' | null>(null)
  return (
    <Stack>
      <Group justify="space-between"><Text size="sm" c="dimmed" maw={640}>{t('safety.incidentsHelp')}</Text>{labs.length > 0 && <Button color="orange" leftSection={<IconAlertTriangle size={16} />} onClick={() => setForm('new')}>{t('safety.report')}</Button>}</Group>
      {q.data?.length === 0 && <Text c="dimmed" ta="center" py="xl">{t('safety.noIncidents')}</Text>}
      {q.data?.map((x) => (
        <Paper key={x.id} withBorder p="md" component="button" type="button" ta="left" className="card-link" style={{ cursor: 'pointer', width: '100%' }} onClick={() => setForm(x)}>
          <Group justify="space-between"><Group gap="xs"><Badge color={['blue', 'orange', 'red'][x.severity - 1]} variant="light">{t(`safety.kinds.${x.kind}`)}</Badge><Text size="xs" c="dimmed">{x.lab_code} · {fmtDate(x.at)}{x.place && ` · ${x.place}`}</Text></Group><Badge color={x.status === 'open' ? 'yellow' : 'teal'}>{t(`safety.status.${x.status}`)}</Badge></Group>
          <Text size="sm" mt={6} lineClamp={3}>{x.description}</Text>{x.action && <Text size="sm" c="dimmed" mt={4} lineClamp={2}>→ {x.action}</Text>}
        </Paper>
      ))}
      {form && <IncidentForm x={form === 'new' ? null : form} labs={labs} lab={lab} onClose={() => setForm(null)} onDone={() => { setForm(null); q.refetch(); stale() }} />}
    </Stack>
  )
}

function PpeTab({ lab, staff }: { lab: Lab; staff: boolean }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['ppe', lab.id], queryFn: () => api<Ppe[]>(`/team/ppe?lab_id=${lab.id}`) })
  const blank = { user_id: null as number | null, item: '', ca: '', quantity: 1, date: dayjs().format('YYYY-MM-DD'), expires: null as string | null }
  const [v, setV] = useState(blank)
  return (
    <Stack>
      <Text size="sm" c="dimmed">{t('safety.ppeHelp')}</Text>
      {staff && <Paper withBorder p="md"><Group align="flex-end"><div style={{ width: 200 }}><MemberPick label={t('train.person')} members={lab.members} value={v.user_id} onChange={(user_id) => setV({ ...v, user_id })} /></div><TextInput flex={1} miw={160} label={t('safety.item')} placeholder={t('safety.itemHint')} value={v.item} onChange={(e) => setV({ ...v, item: e.currentTarget.value })} /><TextInput w={100} label={t('safety.ca')} value={v.ca} onChange={(e) => setV({ ...v, ca: e.currentTarget.value })} /><NumberInput w={80} min={1} label={t('safety.quantity')} value={v.quantity} onChange={(n) => setV({ ...v, quantity: Number(n) || 1 })} /><DayInput w={140} label={t('safety.delivered')} clearable={false} value={v.date} onChange={(d) => d && setV({ ...v, date: d })} /><DayInput w={140} label={t('train.expires')} value={v.expires} onChange={(expires) => setV({ ...v, expires })} />
        <Button disabled={!v.user_id || !v.item.trim()} onClick={async () => { if (await attempt(api(`/team/ppe?lab_id=${lab.id}`, { json: v }))) { setV({ ...blank, user_id: v.user_id }); q.refetch() } }}>{t('tasks.add')}</Button></Group></Paper>}
      {q.data?.length === 0 ? <Text c="dimmed" ta="center" py="xl">{t('common.none')}</Text> : (
        <Table.ScrollContainer minWidth={620}><Table><Table.Thead><Table.Tr><Table.Th>{t('train.person')}</Table.Th><Table.Th>{t('safety.item')}</Table.Th><Table.Th>{t('safety.ca')}</Table.Th><Table.Th>{t('safety.delivered')}</Table.Th><Table.Th>{t('train.expires')}</Table.Th><Table.Th /></Table.Tr></Table.Thead>
          <Table.Tbody>{q.data?.map((x) => <Table.Tr key={x.id}><Table.Td>{x.user.name}</Table.Td><Table.Td>{x.quantity > 1 && `${x.quantity} × `}{x.item}</Table.Td><Table.Td>{x.ca}</Table.Td><Table.Td>{dayText(x.date, true)}</Table.Td><Table.Td><Text size="sm" c={x.expires ? STATE_COLOR[x.state] : 'dimmed'}>{dayText(x.expires, true) || '–'}</Text></Table.Td><Table.Td>{staff && <SureButton size="compact-xs" onSure={async () => { await attempt(api(`/team/ppe/${x.id}`, { method: 'DELETE' })); q.refetch() }}><IconTrash size={14} aria-label={t('tasks.remove')} /></SureButton>}</Table.Td></Table.Tr>)}</Table.Tbody></Table></Table.ScrollContainer>
      )}
    </Stack>
  )
}

function Doses({ lab, staff }: { lab: Lab; staff: boolean }) {
  const { t } = useTranslation(), { lang } = useLang()
  const [year, setYear] = useState(dayjs().year()), [cell, setCell] = useState<{ who: number; month: number } | null>(null)
  const q = useQuery({ queryKey: ['doses', lab.id, year], queryFn: () => api<{ limits: Record<string, number>; people: DoseRow[]; can_manage: boolean }>(`/team/doses?lab_id=${lab.id}&year=${year}`) })
  const d = q.data, rows = [...(d?.people ?? []), ...(staff ? lab.members.filter((m) => !d?.people.some((p) => p.user.id === m.user_id)).map((m): DoseRow => ({ user: { id: m.user_id, name: m.name, username: m.username }, months: {}, body: 0, hands: 0, five: 0, state: 'ok' })) : [])]
  const row = rows.find((r) => r.user.id === cell?.who), now = cell && row?.months[cell.month]
  return (
    <Stack>
      <Group justify="space-between"><Text size="sm" c="dimmed" maw={680}>{t('safety.dosesHelp', d?.limits ?? { year: 20, investigate: 6, hands: 500 })}</Text><NumberInput w={110} aria-label={t('safety.year')} value={year} min={1980} max={2100} onChange={(n) => typeof n === 'number' && n >= 1980 && n <= 2100 && setYear(n)} /></Group>
      <Table.ScrollContainer minWidth={900}><Table withTableBorder className="matrix"><Table.Thead><Table.Tr><Table.Th>{t('train.person')}</Table.Th>{Array.from({ length: 12 }, (_, m) => <Table.Th key={m}>{dayjs(new Date(2026, m, 1)).format('MMM')}</Table.Th>)}<Table.Th>{t('safety.total')}</Table.Th><Table.Th>{t('safety.five')}</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>{rows.map((r) => <Table.Tr key={r.user.id}><Table.Td>{r.user.name}</Table.Td>{Array.from({ length: 12 }, (_, m) => { const x = r.months[m + 1]; return <Table.Td key={m} p={0}><Button fullWidth variant="subtle" color="gray" size="compact-sm" disabled={!staff} onClick={() => setCell({ who: r.user.id, month: m + 1 })} aria-label={`${r.user.name} ${m + 1}`}>{x ? short(x.body, lang) : '·'}</Button></Table.Td> })}<Table.Td><Badge color={{ ok: 'teal', look: 'orange', over: 'red' }[r.state]} variant="light">{short(r.body, lang)} mSv</Badge></Table.Td><Table.Td>{short(r.five, lang)}</Table.Td></Table.Tr>)}</Table.Tbody></Table></Table.ScrollContainer>
      <Alert color="gray" icon={<IconRadioactive size={18} />}>{t('safety.dosesNote')}</Alert>
      {cell && row && <DoseForm key={`${cell.who}-${cell.month}`} title={`${row.user.name} · ${dayjs(new Date(year, cell.month - 1, 1)).format('MMMM YYYY')}`} now={now ?? null} onClose={() => setCell(null)}
        onSave={async (v) => { if (await attempt(api(`/team/doses?lab_id=${lab.id}`, { method: 'PUT', json: { user_id: cell.who, month: `${year}-${String(cell.month).padStart(2, '0')}-01`, ...v } }).then(() => true))) { setCell(null); q.refetch() } }}
        onDelete={now ? async () => { await attempt(api(`/team/doses/${now.id}`, { method: 'DELETE' })); setCell(null); q.refetch() } : undefined} />}
    </Stack>
  )
}
function DoseForm({ title, now, onClose, onSave, onDelete }: { title: string; now: DoseRow['months'][string] | null; onClose: () => void; onSave: (v: object) => void; onDelete?: () => void }) {
  const { t } = useTranslation()
  const [v, setV] = useState({ body: now?.body ?? '' as number | string, hands: now?.hands ?? '' as number | string, dosimeter: now?.dosimeter ?? '', note: now?.note ?? '' })
  return <Modal opened onClose={onClose} title={title}><Stack><Group grow><NumberInput data-autofocus label={t('safety.body')} suffix=" mSv" min={0} decimalSeparator="," value={v.body} onChange={(body) => setV({ ...v, body })} /><NumberInput label={t('safety.hands')} suffix=" mSv" min={0} decimalSeparator="," value={v.hands} onChange={(hands) => setV({ ...v, hands })} /></Group><TextInput label={t('safety.dosimeter')} value={v.dosimeter} onChange={(e) => setV({ ...v, dosimeter: e.currentTarget.value })} /><TextInput label={t('train.note')} value={v.note} onChange={(e) => setV({ ...v, note: e.currentTarget.value })} /><Group justify="space-between">{onDelete ? <Button variant="subtle" color="red" onClick={onDelete}>{t('tasks.remove')}</Button> : <span />}<Button disabled={typeof v.body !== 'number'} onClick={() => onSave({ ...v, hands: typeof v.hands === 'number' ? v.hands : null })}>{t('common.save')}</Button></Group></Stack></Modal>
}

function DocForm({ x, labs, lab, onClose, onDone }: { x: Doc | null; labs: Lab[]; lab?: Lab; onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation()
  const [v, setV] = useState({ lab_id: x?.lab_id ?? lab?.id, kind: x?.kind ?? 'pop', title: x?.title ?? '', number: x?.number ?? '', notes: x?.notes ?? '', expires: x?.expires ?? null, must_read: x?.must_read ?? false }), [file, setFile] = useState<File | null>(null)
  const save = async () => { const r = await attempt(api<Doc>(x ? `/team/documents/${x.id}` : '/team/documents', { method: x ? 'PUT' : 'POST', json: v })); if (r) { if (file) await upload(`/team/documents/${r.id}/file`, file); onDone() } }
  return (
    <Modal opened onClose={onClose} title={t(x ? 'safety.editDoc' : 'safety.newDoc')}><Stack>
      {!x && <LabPick labs={labs} value={v.lab_id} label={t('proj.lab')} onChange={(lab_id) => setV({ ...v, lab_id })} />}
      <Select label={t('safety.kind')} allowDeselect={false} value={v.kind} onChange={(k) => setV({ ...v, kind: k! })} data={(['pop', 'license', 'certificate', 'insurance', 'fds', 'other'] as const).map((k) => ({ value: k, label: t(`safety.docs.${k}`) }))} />
      <TextInput data-autofocus label={t('notice.titleField')} value={v.title} onChange={(e) => setV({ ...v, title: e.currentTarget.value })} />
      <Group grow><TextInput label={t('safety.number')} value={v.number} onChange={(e) => setV({ ...v, number: e.currentTarget.value })} /><DayInput label={t('train.expires')} value={v.expires} onChange={(expires) => setV({ ...v, expires })} /></Group>
      <Textarea autosize label={t('tasks.notes')} value={v.notes} onChange={(e) => setV({ ...v, notes: e.currentTarget.value })} />
      <FilePick file={file} onPick={setFile} have={x?.filename} />
      <Checkbox label={t('safety.mustRead')} checked={v.must_read} onChange={(e) => setV({ ...v, must_read: e.currentTarget.checked })} />
      <Group justify="flex-end"><Button disabled={!v.title.trim() || !v.lab_id} onClick={save}>{t('common.save')}</Button></Group>
    </Stack></Modal>
  )
}

function Documents() {
  const { t } = useTranslation(), { staffLabs, lab } = useMyLabs(), stale = useStale()
  const q = useQuery({ queryKey: ['documents'], queryFn: () => api<Doc[]>('/team/documents') })
  const [form, setForm] = useState<Doc | 'new' | null>(null), [who, setWho] = useState<Doc | null>(null)
  const done = () => { setForm(null); q.refetch(); stale() }
  return (
    <Stack>
      <Group justify="space-between"><Text size="sm" c="dimmed" maw={640}>{t('safety.docsHelp')}</Text>{staffLabs.length > 0 && <Button leftSection={<IconPlus size={16} />} onClick={() => setForm('new')}>{t('safety.newDoc')}</Button>}</Group>
      {q.data?.length === 0 && <Text c="dimmed" ta="center" py="xl">{t('safety.noDocs')}</Text>}
      {q.data?.map((x) => (
        <Paper key={x.id} withBorder p="md"><Group justify="space-between" align="flex-start">
          <div style={{ flex: 1, minWidth: 220 }}><Group gap="xs"><Badge variant="light">{t(`safety.docs.${x.kind}`)}</Badge><Text fw={600}>{x.title}</Text></Group><Text size="xs" c="dimmed">{[x.lab_code, x.number, x.version > 0 && t('safety.version', { n: x.version }), fmtDate(x.updated_at, false)].filter(Boolean).join(' · ')}</Text>{x.notes && <Text size="sm" mt={4}>{x.notes}</Text>}
            {x.expires && <Text size="sm" mt={4} c={STATE_COLOR[x.state]}>{t(x.state === 'expired' ? 'train.expiredOn' : 'train.until', { date: dayText(x.expires, true) })}</Text>}</div>
          <Group gap="xs">
            {x.filename && <Button size="compact-sm" variant="light" component="a" href={`/api/team/documents/${x.id}/file`} target="_blank">{t('plan.open')}</Button>}
            {x.must_read && !x.read && <Button size="compact-sm" onClick={async () => { await attempt(api(`/team/documents/${x.id}/read`, { method: 'POST' })); done() }}>{t('notice.iRead')}</Button>}
            {x.must_read && x.read && <Badge color="teal" variant="light">{t('safety.youRead')}</Badge>}
            {x.can_manage && <><FileButton onChange={async (f) => { if (f && await upload(`/team/documents/${x.id}/file`, f)) done() }}>{(p) => <Button {...p} size="compact-sm" variant="default" leftSection={<IconUpload size={14} />}>{t(x.filename ? 'safety.newVersion' : 'team.attach')}</Button>}</FileButton><Button size="compact-sm" variant="subtle" onClick={() => setForm(x)}>{t('common.edit')}</Button><SureButton size="compact-sm" onSure={async () => { await attempt(api(`/team/documents/${x.id}`, { method: 'DELETE' })); done() }}><IconTrash size={14} aria-label={t('tasks.remove')} /></SureButton></>}
          </Group></Group>
          {x.must_read && x.readers !== null && <Anchor component="button" type="button" size="xs" mt={6} onClick={() => setWho(x)}>{t('safety.readBy', { n: x.readers, m: x.members })}</Anchor>}
        </Paper>
      ))}
      {form && <DocForm x={form === 'new' ? null : form} labs={staffLabs} lab={staffLabs.find((l) => l.id === lab?.id) ?? staffLabs[0]} onClose={() => setForm(null)} onDone={done} />}
      {who && <ReadersModal url={`/team/documents/${who.id}/readers`} title={who.title} onClose={() => setWho(null)} />}
    </Stack>
  )
}

export default function Safety() {
  const { t } = useTranslation(), { labs, lab, staff, setLab } = useMyLabs()
  const [params, setParams] = useSearchParams(), tab = params.get('tab') ?? 'incidents'
  return (
    <Stack gap="lg">
      <Group justify="space-between"><div><Title order={2}>{t('safety.title')}</Title><Text c="dimmed" size="sm">{t('safety.subtitle')}</Text></div>{(tab === 'ppe' || tab === 'doses') && <LabPick labs={labs} value={lab?.id} onChange={setLab} />}</Group>
      <Tabs value={tab} onChange={(v) => setParams({ tab: v! })} keepMounted={false}>
        <Tabs.List mb="lg"><Tabs.Tab value="incidents" leftSection={<IconAlertTriangle size={16} />}>{t('safety.incidents')}</Tabs.Tab><Tabs.Tab value="documents" leftSection={<IconFileCertificate size={16} />}>{t('safety.documents')}</Tabs.Tab><Tabs.Tab value="ppe" leftSection={<IconShieldCheck size={16} />}>{t('safety.ppe')}</Tabs.Tab><Tabs.Tab value="doses" leftSection={<IconRadioactive size={16} />}>{t('safety.doses')}</Tabs.Tab></Tabs.List>
        <Tabs.Panel value="incidents"><Incidents /></Tabs.Panel><Tabs.Panel value="documents"><Documents /></Tabs.Panel>
        <Tabs.Panel value="ppe">{lab ? <PpeTab lab={lab} staff={staff} /> : t('team.noLab')}</Tabs.Panel><Tabs.Panel value="doses">{lab ? <Doses lab={lab} staff={staff} /> : t('team.noLab')}</Tabs.Panel>
      </Tabs>
    </Stack>
  )
}
