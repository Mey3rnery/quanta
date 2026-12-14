import { Group, Paper, SegmentedControl, Stack, Text, Title } from '@mantine/core'
import { IconMail } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api } from '../api'

type Mode = 'never' | 'offline' | 'always'

export default function ChatEmailCard() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['chat-settings'], queryFn: () => api<{ email_mode: Mode }>('/chat/settings') })
  return (
    <Paper withBorder p="lg">
      <Stack gap="sm">
        <Group gap="xs">
          <IconMail size={20} />
          <Title order={4}>{t('chat.emailTitle')}</Title>
        </Group>
        <Text size="sm" c="dimmed">
          {t('chat.emailHelp')}
        </Text>
        {q.data && (
          <SegmentedControl
            value={q.data.email_mode}
            onChange={async (v) => qc.setQueryData(['chat-settings'], await api('/chat/settings', { method: 'PUT', json: { email_mode: v } }))}
            data={(['never', 'offline', 'always'] as const).map((m) => ({ value: m, label: t(`chat.emailModes.${m}`) }))}
          />
        )}
      </Stack>
    </Paper>
  )
}
