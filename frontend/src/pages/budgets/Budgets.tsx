// Budgets: the list of price surveys.
import { Badge, Button, Group, Modal, Paper, Progress, Select, Stack, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconPlus } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../../api'
import { useAuth } from '../../auth'
import { useLabs } from '../../components/common'
import { fmtDate } from '../../i18n'
import { brl, type Budget, type Row } from './model'

export default function Budgets() {
  const { t } = useTranslation(), { user } = useAuth(), labs = useLabs(), go = useNavigate()
  const q = useQuery({ queryKey: ['budgets'], queryFn: () => api<Row[]>('/budgets') })
  const mine = (labs.data ?? []).filter((l) => l.my_role || user?.role === 'admin')
  const [title, setTitle] = useState<string | null>(null), [lab, setLab] = useState<string | null>(null), [busy, setBusy] = useState(false)
  const create = () => {
    setBusy(true)
    api<Budget>('/budgets', { json: { lab_id: Number(lab ?? mine[0]?.id), title } }).then((b) => go(`/budgets/${b.id}`), (e) => notifications.show({ color: 'red', message: e.message })).finally(() => setBusy(false))
  }
  return (
    <Stack gap="lg">
      <Group justify="space-between"><div style={{ maxWidth: 720 }}><Title order={2}>{t('budget.title')}</Title><Text c="dimmed" size="sm">{t('budget.subtitle')}</Text></div>
        {mine.length > 0 && user?.role !== 'guest' && <Button leftSection={<IconPlus size={16} />} onClick={() => setTitle('')}>{t('budget.new')}</Button>}</Group>
      {q.data?.length === 0 && <Paper withBorder p="xl" ta="center"><Text fw={600}>{t('budget.none')}</Text><Text size="sm" c="dimmed" maw={560} mx="auto" mt={4}>{t('budget.noneHelp')}</Text></Paper>}
      <Stack gap="xs">{q.data?.map((b) => (
        <Paper key={b.id} withBorder p="md" component={Link} to={`/budgets/${b.id}`} style={{ textDecoration: 'none', color: 'inherit' }}>
          <Group justify="space-between"><div><Group gap={6}><Text fw={600}>{b.title}</Text><Badge size="sm" variant="light">{b.lab_code}</Badge></Group><Text size="xs" c="dimmed">{b.created_by} · {fmtDate(b.updated_at)}</Text></div>
            <div style={{ textAlign: 'right' }}><Text fw={600}>{brl(b.total)}</Text><Text size="xs" c="dimmed">{t('budget.readyOf', { ready: b.ready, n: b.items })}</Text></div></Group>
          <Progress size="xs" mt={8} color="teal" value={b.items ? (b.ready / b.items) * 100 : 0} aria-label={t('budget.readyOf', { ready: b.ready, n: b.items })} />
        </Paper>))}</Stack>
      <Modal opened={title !== null} onClose={() => setTitle(null)} title={t('budget.new')}>
        <Stack><TextInput label={t('budget.name')} placeholder={t('budget.namePlaceholder')} value={title ?? ''} onChange={(e) => setTitle(e.currentTarget.value)} data-autofocus onKeyDown={(e) => e.key === 'Enter' && title?.trim() && create()} />
          {mine.length > 1 && <Select label={t('inst.lab')} allowDeselect={false} value={lab ?? String(mine[0].id)} data={mine.map((l) => ({ value: String(l.id), label: l.name }))} onChange={setLab} />}
          <Button loading={busy} disabled={!title?.trim()} onClick={create}>{t('common.create')}</Button></Stack>
      </Modal>
    </Stack>
  )
}
