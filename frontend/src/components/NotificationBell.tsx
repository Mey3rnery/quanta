import { ActionIcon, Button, Divider, Group, Indicator, Popover, ScrollArea, Stack, Text, UnstyledButton } from '@mantine/core'
import { IconBell } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import { useNavigate } from 'react-router-dom'
import { api, type AppNotification } from '../api'

export function notificationText(t: TFunction, n: AppNotification) {
  const p = n.params
  const params = {
    ...p,
    start: p.start ? dayjs(String(p.start)).format('DD/MM HH:mm') : '',
    ...(typeof p.what === 'string' && n.kind.startsWith('deadline') ? { what: t(`adv.kinds.${p.what}`) } : {}),
    by: p.auto ? t('notifications.auto') : p.by,
  }
  return t(`notifications.kinds.${n.kind.replace('.', '_')}`, params) as string
}

export default function NotificationBell() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [opened, setOpened] = useState(false)

  const count = useQuery({
    queryKey: ['notifications', 'count'],
    queryFn: () => api<{ count: number }>('/notifications/unread-count'),
    refetchInterval: 30_000,
  })
  const list = useQuery({
    queryKey: ['notifications', 'list'],
    queryFn: () => api<AppNotification[]>('/notifications?limit=30'),
    enabled: opened,
  })

  const markRead = async (ids: number[]) => {
    await api('/notifications/read', { json: { ids } })
    qc.invalidateQueries({ queryKey: ['notifications'] })
  }

  const open = async (n: AppNotification) => {
    setOpened(false)
    if (!n.read_at) await markRead([n.id])
    // new data is likely waiting on the page we go to
    qc.invalidateQueries({ queryKey: ['bookings'] })
    if (n.link) navigate(n.link)
  }

  const unread = count.data?.count ?? 0

  return (
    <Popover width={380} position="bottom-end" shadow="md" opened={opened} onChange={setOpened}>
      <Popover.Target>
        <Indicator label={unread > 9 ? '9+' : unread} size={16} disabled={!unread} color="red" offset={4}>
          <ActionIcon variant="subtle" color="gray" size="lg" onClick={() => setOpened((o) => !o)} aria-label={t('notifications.title')}>
            <IconBell size={20} />
          </ActionIcon>
        </Indicator>
      </Popover.Target>
      <Popover.Dropdown p={0}>
        <Group justify="space-between" px="md" py="xs">
          <Text fw={600}>{t('notifications.title')}</Text>
          {unread > 0 && (
            <Button size="compact-xs" variant="subtle" onClick={() => markRead([])}>
              {t('notifications.markAll')}
            </Button>
          )}
        </Group>
        <Divider />
        <ScrollArea.Autosize mah={420}>
          {list.data?.length === 0 && (
            <Text c="dimmed" size="sm" p="md" ta="center">
              {t('notifications.none')}
            </Text>
          )}
          <Stack gap={0}>
            {list.data?.map((n) => (
              <UnstyledButton key={n.id} onClick={() => open(n)} px="md" py="sm" className="notif-item" data-unread={!n.read_at || undefined}>
                <Text size="sm" fw={n.read_at ? 400 : 600}>
                  {notificationText(t, n)}
                </Text>
                <Text size="xs" c="dimmed">
                  {dayjs(n.created_at).format('DD/MM HH:mm')}
                </Text>
              </UnstyledButton>
            ))}
          </Stack>
        </ScrollArea.Autosize>
      </Popover.Dropdown>
    </Popover>
  )
}
