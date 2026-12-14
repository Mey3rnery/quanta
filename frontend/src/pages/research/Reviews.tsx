// "Please read this page": asking, answering, and the steps a page belongs to.
import { Anchor, Badge, Button, Group, Modal, Paper, Select, Stack, Text, Textarea } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconChecks, IconSitemap } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { useAuth } from '../../auth'
import { useUsers } from '../../components/common'
import { fmtDate } from '../../i18n'
import { useTitle } from '../notebook/tree'
import { SureButton, TaskLine } from './bits'
import type { Person, Task } from './model'
import { TaskDrawer } from './TaskDrawer'
import { attempt, useStale } from './usePlan'

export interface Review { id: number; entry_id: number; title: string; author: Person; reviewer: Person; revision: number; current: number; message: string; status: 'pending' | 'approved' | 'changes'; reply: string; created_at: string; decided_at: string | null; mine: boolean }
const COLOR = { pending: 'yellow', approved: 'teal', changes: 'orange' } as const

export function ReviewCard({ r, onDone, title = true }: { r: Review; onDone?: () => void; title?: boolean }) {
  const { t } = useTranslation(), name = useTitle(), stale = useStale(), qc = useQueryClient(), { user } = useAuth()
  const [reply, setReply] = useState('')
  const after = () => { stale(); qc.invalidateQueries({ queryKey: ['reviews'] }); onDone?.() }
  const decide = async (status: string) => { if (await attempt(api(`/research/reviews/${r.id}/decide`, { json: { status, reply } }))) after() }
  return (
    <div className="review">
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <div style={{ minWidth: 0 }}>{title && <Anchor component={Link} to={`/notebook/entries/${r.entry_id}`} size="sm" fw={600} truncate display="block">{name(r.title)}</Anchor>}<Text size="xs" c="dimmed">{t(r.mine ? 'review.to' : 'review.from', { name: (r.mine ? r.reviewer : r.author).name })} · {fmtDate(r.created_at, false)}</Text></div>
        <Badge size="sm" variant="light" color={COLOR[r.status]} style={{ flexShrink: 0 }}>{t(`review.status.${r.status}`)}</Badge>
      </Group>
      {r.message && <Text size="sm" mt={4} style={{ whiteSpace: 'pre-wrap' }}>“{r.message}”</Text>}
      {r.reply && <Paper bg="var(--mantine-color-default-hover)" p="xs" mt={6}><Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>{r.reply}</Text></Paper>}
      {r.current > r.revision && r.status !== 'pending' && <Text size="xs" c="orange" mt={4}>{t('review.changedSince')}</Text>}
      {r.status === 'pending' && r.reviewer.id === user.id && (
        <Stack gap={6} mt={6}>
          <Textarea size="xs" autosize minRows={2} placeholder={t('review.replyHint')} aria-label={t('review.replyHint')} value={reply} onChange={(e) => setReply(e.currentTarget.value)} />
          <Group gap="xs"><Button size="compact-sm" color="teal" onClick={() => decide('approved')}>{t('review.approve')}</Button><Button size="compact-sm" variant="light" color="orange" disabled={!reply.trim()} onClick={() => decide('changes')}>{t('review.askChanges')}</Button></Group>
        </Stack>
      )}
      {r.mine && r.status === 'pending' && <SureButton size="compact-xs" mt={4} onSure={async () => { await attempt(api(`/research/reviews/${r.id}`, { method: 'DELETE' })); after() }}>{t('review.withdraw')}</SureButton>}
    </div>
  )
}

/** In the side panel of a notebook page: reviews of it and the steps it belongs to. */
export function PageWork({ id, canAsk, before }: { id: number; canAsk: boolean; before?: () => Promise<unknown> }) {
  const { t } = useTranslation(), users = useUsers(), { user } = useAuth(), qc = useQueryClient(), stale = useStale()
  const reviews = useQuery({ queryKey: ['reviews', id], queryFn: () => api<Review[]>(`/research/pages/${id}/reviews`) })
  const tasks = useQuery({ queryKey: ['page-tasks', id], queryFn: () => api<Task[]>(`/research/pages/${id}/tasks`) })
  const people = useQuery({ queryKey: ['mentorships'], queryFn: () => api<{ advisor: Person; status: string; i_advise: boolean }[]>('/research/mentorships'), enabled: canAsk })
  const [asking, setAsking] = useState(false), [who, setWho] = useState<string | null>(null), [message, setMessage] = useState(''), [task, setTask] = useState<Task | null>(null)
  const label = (text: string) => <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb={6}>{text}</Text>
  const advisor = people.data?.find((m) => !m.i_advise && m.status === 'active')?.advisor
  const send = async () => {
    await before?.()
    if (await attempt(api(`/research/pages/${id}/review`, { json: { reviewer_id: Number(who), message } }))) { setAsking(false); setMessage(''); notifications.show({ color: 'teal', message: t('review.sent') }); qc.invalidateQueries({ queryKey: ['reviews'] }); stale() }
  }
  return (
    <>
      {!!tasks.data?.length && <section>{label(t('tasks.ofPage'))}{tasks.data.map((x) => <TaskLine key={x.id} task={x} onOpen={setTask} />)}</section>}
      {(canAsk || !!reviews.data?.length) && (
        <section>
          {label(t('review.title'))}
          <Stack gap="sm">{reviews.data?.map((r) => <ReviewCard key={r.id} r={r} title={false} />)}</Stack>
          {canAsk && <Button mt="xs" size="xs" variant="default" leftSection={<IconChecks size={14} />} onClick={() => { setWho(advisor ? String(advisor.id) : null); setAsking(true) }}>{t('review.ask')}</Button>}
        </section>
      )}
      <Modal opened={asking} onClose={() => setAsking(false)} title={t('review.ask')}>
        <Stack>
          <Select searchable data-autofocus label={t('review.who')} value={who} onChange={setWho} nothingFoundMessage={t('common.none')} data={(users.data ?? []).filter((u) => u.active && u.id !== user.id).map((u) => ({ value: String(u.id), label: u.full_name ? `${u.full_name} (@${u.username})` : `@${u.username}` }))} />
          <Textarea autosize minRows={2} label={t('review.message')} value={message} onChange={(e) => setMessage(e.currentTarget.value)} />
          <Text size="xs" c="dimmed">{t('review.help')}</Text>
          <Group justify="flex-end"><Button disabled={!who} onClick={send}>{t('review.send')}</Button></Group>
        </Stack>
      </Modal>
      <TaskDrawer task={task} onClose={() => setTask(null)} />
    </>
  )
}

/** Above the text of a project's page: the way to its plan. */
export function ProjectStrip({ pageId }: { pageId: number }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['projects'], queryFn: () => api<{ id: number; page_id: number }[]>('/projects') })
  const p = q.data?.find((x) => x.page_id === pageId)
  return p ? <Button component={Link} to={`/projects/${p.id}?view=pert`} size="compact-sm" variant="light" leftSection={<IconSitemap size={15} />} className="no-print">{t('proj.openPlan')}</Button> : null
}
