// Comments under a notebook entry. "@username" warns that person; typing @ suggests names.
import { ActionIcon, Anchor, Avatar, Button, Group, Paper, Stack, Text, Textarea, Tooltip } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconTrash } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Fragment, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type User } from '../api'
import { useAuth } from '../auth'
import { fmtDate } from '../i18n'

interface Comment { id: number; body: string; deleted: boolean; revision: number; created_at: string; author: string; username: string; mine: boolean; can_delete: boolean }

/** Text with @username shown highlighted. */
function WithMentions({ text }: { text: string }) {
  const parts = text.split(/(?<![\w[/.@-])(@[a-z0-9][a-z0-9._-]{1,63})/gi)
  return <>{parts.map((p, i) => (i % 2 ? <Text key={i} span c="blue" fw={600}>{p}</Text> : <Fragment key={i}>{p}</Fragment>))}</>
}

export default function Comments({ entryId }: { entryId: number }) {
  const { t } = useTranslation()
  const { can } = useAuth()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['comments', entryId], queryFn: () => api<Comment[]>(`/entries/${entryId}/comments`) })
  const users = useQuery({ queryKey: ['users'], queryFn: () => api<User[]>('/users'), enabled: can('member') })
  const [body, setBody] = useState('')
  const [busy, setBusy] = useState(false)
  // the word being typed, when it starts with @: suggest people
  const typing = /(?:^|\s)@([\w.-]*)$/.exec(body)?.[1]
  const hints = typing === undefined ? [] : (users.data ?? []).filter((u) => u.active && (u.username.startsWith(typing.toLowerCase()) || (u.full_name || '').toLowerCase().includes(typing.toLowerCase()))).slice(0, 6)
  const pick = (u: User) => setBody((b) => b.replace(/@([\w.-]*)$/, `@${u.username} `))

  const send = async () => {
    setBusy(true)
    try {
      await api(`/entries/${entryId}/comments`, { json: { body } })
      setBody('')
      qc.invalidateQueries({ queryKey: ['comments', entryId] })
    } catch (e) { notifications.show({ color: 'red', message: (e as Error).message }) } finally { setBusy(false) }
  }
  const remove = async (c: Comment) => {
    await api(`/comments/${c.id}`, { method: 'DELETE' })
    qc.invalidateQueries({ queryKey: ['comments', entryId] })
  }

  const list = q.data ?? []
  return (
    <Paper withBorder p="lg" radius="md" mt="md" className="no-print">
      <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb="sm">{t('comments.title', { n: list.filter((c) => !c.deleted).length })}</Text>
      <Stack gap="md">
        {list.map((c) => (
          <Group key={c.id} id={`c${c.id}`} align="flex-start" wrap="nowrap" gap="sm">
            <Avatar size="sm" radius="xl" color="indigo">{c.author.slice(0, 2).toUpperCase()}</Avatar>
            <div style={{ flex: 1, minWidth: 0 }}>
              <Group gap={6}>
                <Text size="sm" fw={600}>{c.author}</Text>
                <Text size="xs" c="dimmed">{fmtDate(c.created_at)} · {t('notebook.rev', { n: c.revision })}</Text>
              </Group>
              {c.deleted
                ? <Text size="sm" c="dimmed" fs="italic">{t('comments.removed')}</Text>
                : <Text size="sm" style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}><WithMentions text={c.body} /></Text>}
            </div>
            {c.can_delete && (
              <Tooltip label={t('comments.delete')}>
                <ActionIcon variant="subtle" color="gray" size="sm" onClick={() => remove(c)}><IconTrash size={14} /></ActionIcon>
              </Tooltip>
            )}
          </Group>
        ))}
        {list.length === 0 && <Text size="sm" c="dimmed">{t('comments.none')}</Text>}
        {can('member') && (
          <Stack gap={6}>
            <Textarea placeholder={t('comments.placeholder')} autosize minRows={2} maxLength={5000} value={body}
              onChange={(e) => setBody(e.currentTarget.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && body.trim()) send() }} />
            {hints.length > 0 && (
              <Group gap={6}>
                {hints.map((u) => (
                  <Anchor key={u.id} size="xs" component="button" type="button" onClick={() => pick(u)}>
                    @{u.username}{u.full_name && ` (${u.full_name})`}
                  </Anchor>
                ))}
              </Group>
            )}
            <Group justify="space-between">
              <Text size="xs" c="dimmed">{t('comments.help')}</Text>
              <Button size="xs" onClick={send} loading={busy} disabled={!body.trim()}>{t('comments.send')}</Button>
            </Group>
          </Stack>
        )}
      </Stack>
    </Paper>
  )
}
