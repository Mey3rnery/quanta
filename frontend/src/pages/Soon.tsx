import { Badge, Paper, Stack, Text, Title } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { useParams } from 'react-router-dom'

const MODULE_TEXT: Record<string, string> = {
  equipment: 'equipment',
  bookings: 'equipment',
  maintenance: 'maintenance',
  inventory: 'inventory',
  gases: 'gases',
  computing: 'computing',
  calendar: 'calendar',
  data: 'data',
  tools: 'tools',
}

export default function Soon() {
  const { t } = useTranslation()
  const { module = '' } = useParams()
  const key = MODULE_TEXT[module]
  if (!key) return null
  return (
    <Paper withBorder p="xl" radius="lg" maw={640}>
      <Stack gap="sm">
        <Badge variant="light" color="gray" w="fit-content">
          {t('nav.soon')}
        </Badge>
        <Title order={2}>{t(`nav.${module}`)}</Title>
        <Text c="dimmed">{t(`modules.${key}`)}</Text>
      </Stack>
    </Paper>
  )
}
