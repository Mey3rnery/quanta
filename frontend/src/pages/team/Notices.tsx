// The notice board.
import { ActionIcon, Alert, Anchor, Badge, Button, Checkbox, Group, Modal, Paper, SegmentedControl, Select, Stack, Text, Textarea, TextInput, Title } from '@mantine/core'
import { IconCheck, IconPencil, IconPin, IconPlus, IconTrash } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { useAuth } from '../../auth'
import { fmtDate } from '../../i18n'
import { dayText, DayInput, SureButton } from '../research/bits'
import type { Person } from '../research/model'
import { attempt, useStale } from '../research/usePlan'
import { ReadersModal, useMyLabs } from './common'

export interface Notice { id: number; lab: { id: number; code: string } | null; title: string; body: string; html: string; level: 'info' | 'warn' | 'urgent'; pinned: boolean; must_read: boolean; until: string | null; by: Person; created_at: string; read: boolean; can_edit: boolean }
const COLOR = { info: 'indigo', warn: 'orange', urgent: 'red' } as const

export function NoticeCard({ n, onEdit, onDone }: { n: Notice; onEdit?: () => void; onDone: () => void }) {
  const { t } = useTranslation()
  const [who, setWho] = useState(false)
  return (
    <Paper withBorder p="md" style={{ borderLeft: `4px solid var(--mantine-color-${COLOR[n.level]}-filled)` }}>
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <div style={{ minWidth: 0 }}>
          <Group gap={6}>{n.pinned && <IconPin size={15} />}<Text fw={600}>{n.title}</Text>{n.lab && <Badge size="sm" variant="light">{n.lab.code}</Badge>}{n.level !== 'info' && <Badge size="sm" color={COLOR[n.level]}>{t(`notice.levels.${n.level}`)}</Badge>}</Group>
          <Text size="xs" c="dimmed">{n.by?.name} · {fmtDate(n.created_at, false)}{n.until && ` · ${t('notice.until', { date: dayText(n.until) })}`}</Text>
        </div>
        {n.can_edit && onEdit && <Group gap={2} wrap="nowrap"><ActionIcon variant="subtle" color="gray" aria-label={t('common.edit')} onClick={onEdit}><IconPencil size={15} /></ActionIcon><SureButton size="compact-xs" onSure={async () => { await attempt(api(`/team/notices/${n.id}`, { method: 'DELETE' })); onDone() }}><IconTrash size={15} aria-label={t('tasks.remove')} /></SureButton></Group>}
      </Group>
      {n.html && <div className="md" style={{ marginTop: 8 }} dangerouslySetInnerHTML={{ __html: n.html }} />}
      <Group mt="xs" gap="sm">
        {!n.read && <Button size="compact-sm" variant="light" leftSection={<IconCheck size={14} />} onClick={async () => { await attempt(api(`/team/notices/${n.id}/read`, { method: 'POST' })); onDone() }}>{t(n.must_read ? 'notice.iRead' : 'notice.ok')}</Button>}
        {n.can_edit && <Anchor component="button" type="button" size="xs" onClick={() => setWho(true)}>{t('team.readers')}</Anchor>}
      </Group>
      {who && <ReadersModal url={`/team/notices/${n.id}/readers`} title={n.title} onClose={() => setWho(false)} />}
    </Paper>
  )
}

function Form({ notice, onClose, onDone }: { notice: Notice | null; onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation(), { can } = useAuth(), { staffLabs } = useMyLabs()
  const [v, setV] = useState({ lab_id: notice ? notice.lab?.id ?? null : staffLabs[0]?.id ?? null, title: notice?.title ?? '', body: notice?.body ?? '', level: notice?.level ?? 'info', pinned: notice?.pinned ?? false, must_read: notice?.must_read ?? false, until: notice?.until ?? null })
  const save = async () => { if (await attempt(api(notice ? `/team/notices/${notice.id}` : '/team/notices', { method: notice ? 'PUT' : 'POST', json: v }).then(() => true))) onDone() }
  return (
    <Modal opened onClose={onClose} size="lg" title={t(notice ? 'notice.edit' : 'notice.new')}>
      <Stack>
        <Select label={t('notice.for')} allowDeselect={false} disabled={!!notice} value={v.lab_id ? String(v.lab_id) : 'all'} onChange={(x) => setV({ ...v, lab_id: x === 'all' ? null : Number(x) })} data={[...staffLabs.map((l) => ({ value: String(l.id), label: `${l.code} · ${l.name}` })), ...(can('admin') ? [{ value: 'all', label: t('notice.everyone') }] : [])]} />
        <TextInput data-autofocus label={t('notice.titleField')} value={v.title} onChange={(e) => setV({ ...v, title: e.currentTarget.value })} />
        <Textarea autosize minRows={4} label={t('notice.body')} description={t('notice.bodyHelp')} value={v.body} onChange={(e) => setV({ ...v, body: e.currentTarget.value })} />
        <SegmentedControl value={v.level} onChange={(level) => setV({ ...v, level })} data={(['info', 'warn', 'urgent'] as const).map((l) => ({ value: l, label: t(`notice.levels.${l}`) }))} />
        <DayInput label={t('notice.untilField')} value={v.until} onChange={(until) => setV({ ...v, until })} />
        <Checkbox label={t('notice.pin')} checked={v.pinned} onChange={(e) => setV({ ...v, pinned: e.currentTarget.checked })} />
        <Checkbox label={t('notice.mustRead')} checked={v.must_read} onChange={(e) => setV({ ...v, must_read: e.currentTarget.checked })} />
        <Group justify="flex-end"><Button disabled={!v.title.trim()} onClick={save}>{t(notice ? 'common.save' : 'notice.post')}</Button></Group>
      </Stack>
    </Modal>
  )
}

export default function Notices() {
  const { t } = useTranslation(), { staffLabs } = useMyLabs(), { can } = useAuth(), stale = useStale()
  const [old, setOld] = useState('now'), [form, setForm] = useState<Notice | 'new' | null>(null)
  const q = useQuery({ queryKey: ['notices', old], queryFn: () => api<Notice[]>(`/team/notices${old === 'old' ? '?old=true' : ''}`) })
  const done = () => { setForm(null); q.refetch(); stale() }
  return (
    <Stack gap="lg" maw={860} mx="auto">
      <Group justify="space-between"><div><Title order={2}>{t('notice.title')}</Title><Text c="dimmed" size="sm">{t('notice.subtitle')}</Text></div>{(staffLabs.length > 0 || can('admin')) && <Button leftSection={<IconPlus size={16} />} onClick={() => setForm('new')}>{t('notice.new')}</Button>}</Group>
      <SegmentedControl w="fit-content" value={old} onChange={setOld} data={[{ value: 'now', label: t('notice.current') }, { value: 'old', label: t('notice.old') }]} />
      {q.data?.length === 0 && <Alert variant="light" color="gray">{t('notice.none')}</Alert>}
      {q.data?.map((n) => <NoticeCard key={n.id} n={n} onEdit={() => setForm(n)} onDone={done} />)}
      {form && <Form notice={form === 'new' ? null : form} onClose={() => setForm(null)} onDone={done} />}
    </Stack>
  )
}
