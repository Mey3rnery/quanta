// Import the lab's existing spreadsheet: pick the file, check how each column was understood, preview, import.
import { Alert, Badge, Button, FileInput, Group, Modal, ScrollArea, Select, Stack, Table, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconFileSpreadsheet } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { useLabs } from '../../components/common'

interface Row { line: number; error: string; warnings: string[]; item: { name: string; cas: string; quantity: number; unit: string; expiry_date: string | null; hazards: string[]; location: string } | null }
interface Result { columns: { header: string; field: string }[]; fields: string[]; rows: Row[]; ok: number; errors: number; new_locations: string[]; created: number }

export default function ImportSheet({ opened, onClose }: { opened: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const labs = useLabs()
  const mine = (labs.data ?? []).filter((l) => l.my_role)
  const [lab, setLab] = useState<string | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [mapping, setMapping] = useState<Record<string, string>>({})
  const [res, setRes] = useState<Result | null>(null)
  const [busy, setBusy] = useState(false)
  const labId = lab ?? (mine.length === 1 ? String(mine[0].id) : null)

  const send = async (dryRun: boolean, f = file, m = mapping) => {
    if (!f || !labId) return
    const fd = new FormData()
    fd.append('file', f)
    fd.append('lab_id', labId)
    fd.append('dry_run', String(dryRun))
    fd.append('mapping', JSON.stringify(m))
    setBusy(true)
    try {
      const r = await api<Result>('/inventory/import', { method: 'POST', body: fd })
      if (dryRun) setRes(r)
      else {
        notifications.show({ color: 'green', message: t('inventory.import.done', { n: r.created }) })
        qc.invalidateQueries({ queryKey: ['inv-items'] })
        qc.invalidateQueries({ queryKey: ['inv-summary'] })
        qc.invalidateQueries({ queryKey: ['inv-storage'] })
        qc.invalidateQueries({ queryKey: ['inv-locs'] })
        close()
      }
    } catch (e) {
      setRes(null)
      notifications.show({ color: 'red', message: (e as Error).message })
    } finally { setBusy(false) }
  }
  const close = () => { setFile(null); setRes(null); setMapping({}); onClose() }
  const fieldLabel = (f: string) => (f ? t(`inventory.import.fields.${f}`) : t('inventory.import.ignore'))

  return (
    <Modal opened={opened} onClose={close} title={t('inventory.import.title')} size="xl">
      <Stack>
        <Text size="sm" c="dimmed">{t('inventory.import.help')}</Text>
        <Group grow align="flex-end">
          {mine.length > 1 && <Select label={t('equipment.lab')} data={mine.map((l) => ({ value: String(l.id), label: l.code }))} value={labId} onChange={setLab} />}
          <FileInput label={t('inventory.import.file')} accept=".xlsx,.xlsm,.csv,.tsv,.txt" leftSection={<IconFileSpreadsheet size={16} />}
            value={file} onChange={(f) => { setFile(f); setMapping({}); setRes(null); if (f) send(true, f, {}) }} disabled={!labId} clearable />
        </Group>

        {res && (
          <>
            <Text fw={600} size="sm">{t('inventory.import.columns')}</Text>
            <ScrollArea type="auto">
              <Group wrap="nowrap" gap="xs" pb="xs">
                {res.columns.map((c, i) => (
                  <Select key={i} size="xs" w={160} label={c.header || `#${i + 1}`} value={c.field}
                    data={['', ...res.fields].map((f) => ({ value: f, label: fieldLabel(f) }))}
                    onChange={(v) => { const m = { ...mapping, [i]: v ?? '' }; setMapping(m); send(true, file, m) }} />
                ))}
              </Group>
            </ScrollArea>
            <Group gap="xs">
              <Badge color="green" variant="light">{t('inventory.import.ok', { n: res.ok })}</Badge>
              {res.errors > 0 && <Badge color="red" variant="light">{t('inventory.import.errors', { n: res.errors })}</Badge>}
              {res.new_locations.length > 0 && <Text size="xs" c="dimmed">{t('inventory.import.newLocations', { list: res.new_locations.join(', ') })}</Text>}
            </Group>
            <ScrollArea h={300} type="auto">
              <Table striped fz="xs" stickyHeader>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>{t('inventory.import.line')}</Table.Th>
                    <Table.Th>{fieldLabel('name')}</Table.Th>
                    <Table.Th>CAS</Table.Th>
                    <Table.Th>{fieldLabel('quantity')}</Table.Th>
                    <Table.Th>{fieldLabel('expiry_date')}</Table.Th>
                    <Table.Th>{fieldLabel('location')}</Table.Th>
                    <Table.Th>GHS</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {res.rows.map((r) => (
                    <Table.Tr key={r.line} bg={r.error ? 'var(--mantine-color-red-light)' : undefined}>
                      <Table.Td>{r.line}</Table.Td>
                      {r.item ? (
                        <>
                          <Table.Td>
                            {r.item.name}
                            {r.warnings.map((w) => <Text key={w} size="xs" c="orange">{w}</Text>)}
                          </Table.Td>
                          <Table.Td>{r.item.cas}</Table.Td>
                          <Table.Td>{r.item.quantity} {r.item.unit}</Table.Td>
                          <Table.Td>{r.item.expiry_date ?? ''}</Table.Td>
                          <Table.Td>{r.item.location}</Table.Td>
                          <Table.Td>{r.item.hazards.join(' ')}</Table.Td>
                        </>
                      ) : <Table.Td colSpan={6}><Text size="xs" c="red">{r.error}</Text></Table.Td>}
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </ScrollArea>
            {res.errors > 0 && <Alert color="yellow" p="xs"><Text size="xs">{t('inventory.import.errorsHelp')}</Text></Alert>}
          </>
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={close}>{t('common.cancel')}</Button>
          <Button disabled={!res || !res.ok} loading={busy} onClick={() => send(false)}>{t('inventory.import.go', { n: res?.ok ?? 0 })}</Button>
        </Group>
      </Stack>
    </Modal>
  )
}
