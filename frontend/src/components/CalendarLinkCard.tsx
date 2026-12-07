import { Button, CopyButton, Group, Paper, Stack, Text, TextInput, Title } from '@mantine/core'
import { IconCalendarShare, IconCheck, IconCopy, IconRefresh } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api } from '../api'

export default function CalendarLinkCard() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const link = useQuery({ queryKey: ['calendar-link'], queryFn: () => api<{ url: string }>('/calendar-link') })

  return (
    <Paper withBorder p="lg">
      <Stack gap="sm">
        <Group gap="xs">
          <IconCalendarShare size={20} />
          <Title order={4}>{t('calendarLink.title')}</Title>
        </Group>
        <Text size="sm" c="dimmed">
          {t('calendarLink.text')}
        </Text>
        <Group gap="xs" wrap="nowrap">
          <TextInput value={link.data?.url ?? ''} readOnly style={{ flex: 1 }} ff="monospace" size="xs" onFocus={(e) => e.currentTarget.select()} />
          <CopyButton value={link.data?.url ?? ''}>
            {({ copied, copy }) => (
              <Button size="xs" onClick={copy} color={copied ? 'green' : undefined} leftSection={copied ? <IconCheck size={14} /> : <IconCopy size={14} />}>
                {copied ? t('calendarLink.copied') : t('calendarLink.copy')}
              </Button>
            )}
          </CopyButton>
        </Group>
        <Text size="xs">{t('calendarLink.google')}</Text>
        <Text size="xs">{t('calendarLink.outlook')}</Text>
        <Group justify="space-between" mt="xs">
          <Text size="xs" c="dimmed" maw={420}>
            {t('calendarLink.resetHelp')}
          </Text>
          <Button
            size="xs"
            variant="subtle"
            color="gray"
            leftSection={<IconRefresh size={14} />}
            onClick={async () => qc.setQueryData(['calendar-link'], await api('/calendar-link/reset', { method: 'POST' }))}
          >
            {t('calendarLink.reset')}
          </Button>
        </Group>
      </Stack>
    </Paper>
  )
}
