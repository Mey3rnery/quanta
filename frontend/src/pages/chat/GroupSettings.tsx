import { ActionIcon, Avatar, Badge, Button, Drawer, Group, MultiSelect, Stack, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconBell, IconBellOff, IconLogout, IconX } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { api, type Conversation } from '../../api'
import { useAuth } from '../../auth'
import { useUsers } from '../../components/common'
import { AppearancePanel } from './appearance'

/** Side panel: members, rename, add/remove people, mute, leave. */
export default function GroupSettings({ conv, opened, onClose }: { conv: Conversation; opened: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  const { user } = useAuth()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const users = useUsers()
  const [title, setTitle] = useState(conv.title)
  const [adding, setAdding] = useState<string[]>([])
  useEffect(() => setTitle(conv.title), [conv.title])

  const owner = conv.kind === 'group' && conv.my_role === 'owner'
  const refresh = () => qc.invalidateQueries({ queryKey: ['chat-conversations'] })
  const run = async (fn: () => Promise<unknown>) => {
    try {
      await fn()
      refresh()
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }

  const candidates = (users.data ?? [])
    .filter((u) => u.active && !conv.members.some((m) => m.id === u.id))
    .map((u) => ({ value: String(u.id), label: u.full_name || u.username }))

  return (
    <Drawer opened={opened} onClose={onClose} position="right" size="md" title={<Title order={4}>{conv.kind === 'group' ? t('chat.settings') : conv.title}</Title>}>
      <Stack>
        {owner && (
          <Group align="flex-end" gap="xs">
            <TextInput label={t('chat.groupName')} value={title} onChange={(e) => setTitle(e.currentTarget.value)} style={{ flex: 1 }} />
            <Button variant="default" disabled={!title.trim() || title === conv.title} onClick={() => run(() => api(`/chat/conversations/${conv.id}`, { method: 'PATCH', json: { title } }))}>
              {t('chat.rename')}
            </Button>
          </Group>
        )}

        <Text size="xs" tt="uppercase" fw={600} c="dimmed">
          {t('chat.members')} ({conv.members.length})
        </Text>
        <Stack gap={6}>
          {conv.members.map((m) => (
            <Group key={m.id} justify="space-between" wrap="nowrap">
              <Group gap="xs" wrap="nowrap">
                <Avatar size="sm" radius="xl" color={m.online ? 'green' : 'gray'}>
                  {m.name.slice(0, 2).toUpperCase()}
                </Avatar>
                <div>
                  <Text size="sm">
                    {m.name} {m.id === user.id && <Text span c="dimmed">({t('chat.you')})</Text>}
                  </Text>
                  <Text size="xs" c={m.online ? 'green' : 'dimmed'}>
                    {m.online ? t('chat.online') : `@${m.username}`}
                  </Text>
                </div>
                {m.role === 'owner' && conv.kind === 'group' && <Badge size="xs" variant="light">{t('chat.owner')}</Badge>}
              </Group>
              {owner && m.id !== user.id && (
                <ActionIcon variant="subtle" color="red" size="sm" aria-label={t('chat.remove')} onClick={() => run(() => api(`/chat/conversations/${conv.id}/members/${m.id}`, { method: 'DELETE' }))}>
                  <IconX size={14} />
                </ActionIcon>
              )}
            </Group>
          ))}
        </Stack>

        {owner && (
          <Group align="flex-end" gap="xs">
            <MultiSelect label={t('chat.addPeople')} data={candidates} value={adding} onChange={setAdding} searchable style={{ flex: 1 }} />
            <Button
              disabled={!adding.length}
              onClick={() =>
                run(async () => {
                  await api(`/chat/conversations/${conv.id}/members`, { json: { user_ids: adding.map(Number) } })
                  setAdding([])
                })
              }
            >
              {t('chat.create')}
            </Button>
          </Group>
        )}

        <Text size="xs" tt="uppercase" fw={600} c="dimmed" mt="sm">
          {t('chat.appearance')}
        </Text>
        <AppearancePanel conv={conv} />

        <Button
          variant="default"
          leftSection={conv.muted ? <IconBell size={16} /> : <IconBellOff size={16} />}
          onClick={() => run(() => api(`/chat/conversations/${conv.id}/me`, { method: 'PATCH', json: { muted: !conv.muted } }))}
        >
          {conv.muted ? t('chat.unmute') : t('chat.mute')}
        </Button>
        {conv.kind === 'group' && (
          <Button
            color="red"
            variant="light"
            leftSection={<IconLogout size={16} />}
            onClick={() =>
              run(async () => {
                await api(`/chat/conversations/${conv.id}/members/${user.id}`, { method: 'DELETE' })
                onClose()
                navigate('/chat')
              })
            }
          >
            {t('chat.leave')}
          </Button>
        )}
      </Stack>
    </Drawer>
  )
}
