import { Alert, Anchor, Badge, Breadcrumbs, Button, Group, NumberInput, Paper, Select, Stack, Text, Textarea, Timeline, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconMessage, IconRefresh } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { api, type Lab, type Ticket, type TicketStatus } from '../../api'
import { useAuth } from '../../auth'
import { SeverityBadge, TicketStatusBadge } from './parts'

const STATUSES: TicketStatus[] = ['open', 'in_progress', 'waiting_parts', 'resolved', 'closed']

export default function TicketPage() {
  const { t } = useTranslation()
  const { can } = useAuth()
  const qc = useQueryClient()
  const id = Number(useParams().ticketId)
  const q = useQuery({ queryKey: ['ticket', id], queryFn: () => api<Ticket>(`/maintenance/tickets/${id}`) })
  const [body, setBody] = useState('')
  const [status, setStatus] = useState<string | null>(null)
  const [assignee, setAssignee] = useState<string | null>(null)
  const [cost, setCost] = useState<number | ''>('')
  const [busy, setBusy] = useState(false)

  const tk = q.data
  const labs = useQuery({ queryKey: ['labs'], queryFn: () => api<Lab[]>('/labs'), enabled: !!tk?.can_manage })
  if (q.isError) return <Alert color="red">{t('common.notFound')}</Alert>
  if (!tk) return null

  const lab = labs.data?.find((l) => l.code === tk.equipment.lab_code)
  const staff = (lab?.members ?? []).filter((m) => m.role !== 'member').map((m) => ({ value: String(m.user_id), label: m.name }))
  const resolving = status === 'resolved' || status === 'closed'

  const send = async () => {
    setBusy(true)
    try {
      const out = await api<Ticket>(`/maintenance/tickets/${id}/comments`, {
        json: {
          body,
          status: status && status !== tk.status ? status : null,
          assigned_to_id: assignee ? Number(assignee) : null,
          cost: resolving && cost !== '' ? cost : null,
        },
      })
      qc.setQueryData(['ticket', id], out)
      qc.invalidateQueries({ queryKey: ['maintenance', tk.equipment.id] })
      qc.invalidateQueries({ queryKey: ['maintenance-overview'] })
      qc.invalidateQueries({ queryKey: ['equipment', tk.equipment.id] })
      setBody('')
      setStatus(null)
      setAssignee(null)
      setCost('')
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Stack gap="lg" maw={860}>
      <Breadcrumbs>
        <Anchor component={Link} to="/maintenance" size="sm">
          {t('maintenance.title')}
        </Anchor>
        <Anchor component={Link} to={`/equipment/${tk.equipment.id}?tab=maintenance`} size="sm">
          {tk.equipment.name}
        </Anchor>
        <Text size="sm">#{tk.id}</Text>
      </Breadcrumbs>

      <div>
        <Group gap="sm">
          <Title order={2}>{tk.title}</Title>
        </Group>
        <Group gap={8} mt={6}>
          <SeverityBadge severity={tk.severity} />
          <TicketStatusBadge status={tk.status} />
          {tk.took_offline && <Badge color="red" variant="outline">{t('maintenance.offline')}</Badge>}
          <Text size="sm" c="dimmed">
            {dayjs(tk.opened_at).format('DD/MM/YYYY HH:mm')} ·{' '}
            {tk.from_sensor ? t('maintenance.autoSensor') : t('maintenance.reportedBy', { name: tk.reported_by?.name ?? '—' })}
            {tk.assigned_to && ` · ${t('maintenance.assignedTo')}: ${tk.assigned_to.name}`}
            {tk.downtime_hours !== null && ` · ${t('maintenance.downtimeSoFar', { n: tk.downtime_hours })}`}
          </Text>
        </Group>
      </div>

      {tk.description && (
        <Paper withBorder p="md">
          <Text style={{ whiteSpace: 'pre-wrap' }}>{tk.description}</Text>
        </Paper>
      )}

      {tk.comments.length > 0 && (
        <Timeline bulletSize={22} lineWidth={2}>
          {tk.comments.map((c) => (
            <Timeline.Item key={c.id} bullet={c.status_change ? <IconRefresh size={12} /> : <IconMessage size={12} />}>
              <Text size="sm" fw={600}>
                {c.author?.name ?? '—'}{' '}
                <Text span size="xs" c="dimmed" fw={400}>
                  {dayjs(c.created_at).format('DD/MM HH:mm')}
                  {c.status_change &&
                    ` · ${t('maintenance.statusChanged', {
                      change: c.status_change
                        .split('→')
                        .map((s) => t(`maintenance.statuses.${s}`))
                        .join(' → '),
                    })}`}
                </Text>
              </Text>
              {c.body && (
                <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
                  {c.body}
                </Text>
              )}
            </Timeline.Item>
          ))}
        </Timeline>
      )}

      {can('member') && (
        <Paper withBorder p="md">
          <Stack gap="sm">
            <Textarea placeholder={t('maintenance.commentPlaceholder')} value={body} onChange={(e) => setBody(e.currentTarget.value)} autosize minRows={2} />
            {tk.can_manage && (
              <Group grow align="flex-end">
                <Select
                  label={t('maintenance.changeStatus')}
                  data={STATUSES.map((s) => ({ value: s, label: t(`maintenance.statuses.${s}`) }))}
                  value={status ?? tk.status}
                  onChange={setStatus}
                  allowDeselect={false}
                />
                <Select label={t('maintenance.assign')} data={staff} value={assignee ?? (tk.assigned_to ? String(tk.assigned_to.id) : null)} onChange={setAssignee} />
                {resolving && <NumberInput label={t('maintenance.resolveCost')} min={0} decimalScale={2} value={cost} onChange={(v) => setCost(v === '' ? '' : Number(v))} />}
              </Group>
            )}
            <Group justify="flex-end">
              <Button onClick={send} loading={busy} disabled={!body.trim() && (!status || status === tk.status) && !assignee}>
                {status && status !== tk.status ? t(`maintenance.statuses.${status}`) : t('maintenance.comment')}
              </Button>
            </Group>
          </Stack>
        </Paper>
      )}
    </Stack>
  )
}
