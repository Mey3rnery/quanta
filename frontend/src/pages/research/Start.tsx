// An empty plan: begin from a ready-made one, from a pasted table, or from a blank page.
import { Alert, Button, Card, Group, Modal, SimpleGrid, Stack, Table, Text, Textarea, TextInput, Title } from '@mantine/core'
import { IconClipboardList, IconPlus, IconSitemap } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useLang } from './bits'
import { estimate, readTable } from './model'
import { templateRows, templates } from './templates'
import type { PlanStore } from './usePlan'

export function ImportModal({ store, onClose }: { store: PlanStore; onClose: () => void }) {
  const { t } = useTranslation(), { lang } = useLang()
  const [text, setText] = useState(''), [busy, setBusy] = useState(false)
  const { rows, bad } = readTable(text, store.plan.settings.weekdays.length)
  const go = async () => { setBusy(true); const out = await store.send(`/research/projects/${store.id}/import`, { json: rows }); setBusy(false); if (out) onClose() }
  return (
    <Modal opened onClose={onClose} size="xl" title={t('plan.paste')}>
      <Stack>
        <Text size="sm">{t('plan.pasteHelp')}</Text>
        <Textarea data-autofocus autosize minRows={6} maxRows={14} ff="monospace" value={text} onChange={(e) => setText(e.currentTarget.value)} placeholder={t('plan.pasteExample')} styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)', fontSize: 13 } }} />
        {bad.length > 0 && <Alert color="orange" title={t('plan.badLines', { count: bad.length })}>{bad.slice(0, 5).map((b) => <Text key={b.line} size="sm">{b.line}: {b.text}</Text>)}</Alert>}
        {rows.length > 0 && (
          <Table.ScrollContainer minWidth={500} mah={260}>
            <Table fz="sm">
              <Table.Thead><Table.Tr><Table.Th>{t('plan.code')}</Table.Th><Table.Th>{t('plan.step')}</Table.Th><Table.Th>{t('plan.columns.days')}</Table.Th><Table.Th>{t('plan.columns.after')}</Table.Th></Table.Tr></Table.Thead>
              <Table.Tbody>{rows.map((r) => <Table.Tr key={r.key}><Table.Td>{r.kind === 'phase' ? '' : r.key}</Table.Td><Table.Td fw={r.kind === 'phase' ? 700 : 400}>{r.title}</Table.Td><Table.Td>{r.kind === 'phase' ? '' : estimate({ days: r.days ?? 0, best: r.best ?? null, worst: r.worst ?? null }, lang)}</Table.Td><Table.Td>{r.after?.join(', ')}</Table.Td></Table.Tr>)}</Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
        <Group justify="flex-end"><Button loading={busy} disabled={!rows.length} onClick={go}>{t('plan.addSteps', { count: rows.filter((r) => r.kind !== 'phase').length })}</Button></Group>
      </Stack>
    </Modal>
  )
}

export function TemplateCards({ store, onDone }: { store: PlanStore; onDone?: () => void }) {
  const { t } = useTranslation(), { pt } = useLang()
  const [busy, setBusy] = useState('')
  return (
    <SimpleGrid cols={{ base: 1, xs: 2, md: 3 }}>
      {templates(pt).map((x) => (
        <Card key={x.id} withBorder component="button" type="button" className="card-link" ta="left" disabled={!!busy} style={{ cursor: 'pointer' }}
          onClick={async () => { setBusy(x.id); const out = await store.send(`/research/projects/${store.id}/import`, { json: templateRows(x.id, pt) }); setBusy(''); if (out) onDone?.() }}>
          <Group wrap="nowrap" align="flex-start"><IconSitemap size={20} /><div><Text fw={600} size="sm">{x.name}</Text><Text size="xs" c="dimmed">{busy === x.id ? t('common.loading') : t('plan.nSteps', { count: x.steps })}</Text></div></Group>
        </Card>
      ))}
    </SimpleGrid>
  )
}

export default function Start({ store }: { store: PlanStore }) {
  const { t } = useTranslation()
  const [title, setTitle] = useState(''), [paste, setPaste] = useState(false)
  const add = () => { if (title.trim()) store.add({ title: title.trim(), days: 5 }) }
  if (!store.plan.project.can_edit) return <Text c="dimmed" ta="center" py="xl">{t('plan.emptyView')}</Text>
  return (
    <Stack gap="lg" py="md">
      <div><Title order={4}>{t('plan.emptyTitle')}</Title><Text size="sm" c="dimmed">{t('plan.emptyHelp')}</Text></div>
      <TemplateCards store={store} />
      <Group align="flex-end">
        <TextInput flex={1} label={t('plan.firstStep')} placeholder={t('plan.firstStepHint')} value={title} onChange={(e) => setTitle(e.currentTarget.value)} onKeyDown={(e) => e.key === 'Enter' && add()} />
        <Button leftSection={<IconPlus size={16} />} disabled={!title.trim()} onClick={add}>{t('plan.newStep')}</Button>
        <Button variant="default" leftSection={<IconClipboardList size={16} />} onClick={() => setPaste(true)}>{t('plan.paste')}</Button>
      </Group>
      {paste && <ImportModal store={store} onClose={() => setPaste(false)} />}
    </Stack>
  )
}
