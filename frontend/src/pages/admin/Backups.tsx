// Backups (admin): the server makes one by itself every day; here one can make another now, download, delete,
// and read how to restore (core/backup.py, `quanta restore`).
import { ActionIcon, Alert, Button, Code, Group, Paper, Stack, Table, Text, Title, Tooltip } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconDatabaseExport, IconDownload, IconTrash } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { fmtDate, fmtSize } from '../../i18n'

interface Info { backups: { name: string; size: number; created_at: string }[]; sqlite: boolean; folder: string; every_hours: number; keep: number }

export default function Backups() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['backups'], queryFn: () => api<Info>('/admin/backups') })
  const [busy, setBusy] = useState(false)
  const make = async () => {
    setBusy(true)
    try {
      await api('/admin/backups', { method: 'POST' })
      notifications.show({ color: 'green', message: t('backup.made') })
      qc.invalidateQueries({ queryKey: ['backups'] })
    } catch (e) { notifications.show({ color: 'red', message: (e as Error).message }) } finally { setBusy(false) }
  }
  const remove = async (name: string) => {
    await api(`/admin/backups/${name}`, { method: 'DELETE' })
    qc.invalidateQueries({ queryKey: ['backups'] })
  }
  const d = q.data
  return (
    <Stack maw={860}>
      <Group justify="space-between">
        <div>
          <Title order={2}>{t('backup.title')}</Title>
          <Text c="dimmed" size="sm">{t('backup.subtitle')}</Text>
        </div>
        <Button leftSection={<IconDatabaseExport size={16} />} onClick={make} loading={busy} disabled={d && !d.sqlite}>{t('backup.now')}</Button>
      </Group>
      {d && !d.sqlite && <Alert color="orange">{t('backup.postgres')}</Alert>}
      {d?.sqlite && (
        <Text size="sm">{d.every_hours > 0 ? t('backup.auto', { hours: d.every_hours, keep: d.keep }) : t('backup.autoOff')} <Code>{d.folder}</Code></Text>
      )}
      <Paper withBorder>
        <Table verticalSpacing="xs">
          <Table.Tbody>
            {d?.backups.length === 0 && <Table.Tr><Table.Td c="dimmed">{t('backup.none')}</Table.Td></Table.Tr>}
            {d?.backups.map((b) => (
              <Table.Tr key={b.name}>
                <Table.Td>{fmtDate(b.created_at)}</Table.Td>
                <Table.Td ff="monospace" fz="xs">{b.name}</Table.Td>
                <Table.Td ta="right">{fmtSize(b.size)}</Table.Td>
                <Table.Td w={90}>
                  <Group gap={4} justify="flex-end" wrap="nowrap">
                    <Tooltip label={t('backup.download')}>
                      <ActionIcon variant="subtle" component="a" href={`/api/admin/backups/${b.name}`}><IconDownload size={16} /></ActionIcon>
                    </Tooltip>
                    <Tooltip label={t('backup.delete')}>
                      <ActionIcon variant="subtle" color="red" onClick={() => remove(b.name)}><IconTrash size={16} /></ActionIcon>
                    </Tooltip>
                  </Group>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Paper>
      <Alert color="blue" variant="light" title={t('backup.whatTitle')}>
        <Text size="sm">{t('backup.what')}</Text>
      </Alert>
      <Alert color="gray" variant="light" title={t('backup.restoreTitle')}>
        <Stack gap={6}>
          <Text size="sm">{t('backup.restore1')}</Text>
          <Code block>quanta restore quanta-AAAAMMDD-HHMMSS.zip</Code>
          <Text size="sm">{t('backup.restore2')}</Text>
        </Stack>
      </Alert>
    </Stack>
  )
}
