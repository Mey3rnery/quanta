// The one file to send: who it is for, what still lacks, and the PDF with the three prices and the lines to sign.
import { Alert, Button, Group, Modal, SegmentedControl, SimpleGrid, Stack, Text, Textarea, TextInput } from '@mantine/core'
import { IconAlertTriangle, IconCheck, IconFileTypePdf } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { AGENCIES, type Budget, type Send } from './model'

export default function SendPdf({ b, onClose, onSave }: { b: Budget; onClose: () => void; onSave: (c: Partial<Budget>) => Promise<boolean> }) {
  const { t } = useTranslation(), [f, setF] = useState(b.form), [busy, setBusy] = useState(false)
  const set = (c: Partial<Budget['form']>) => setF({ ...f, ...c })
  const kept = b.items.flatMap((i) => i.prices.filter((p) => !p.left_out))
  const few = b.items.filter((i) => i.prices.filter((p) => !p.left_out).length < 3 && !i.why).length, unsigned = kept.filter((p) => p.unsigned || (p.kind === 'supplier' && !p.cnpj)).length, blind = kept.filter((p) => p.kind === 'site' && !p.picture).length
  const lacks = [b.alike.length && t('budget.send.alike'), few && t('budget.send.few', { n: few }), unsigned && t('budget.send.unsigned', { n: unsigned }), blind && t('budget.send.blind', { n: blind }), !f.advisor.trim() && t('budget.send.noAdvisor'), !f.purpose.trim() && t('budget.send.noPurpose')].filter(Boolean)
  const text = (k: 'project' | 'process' | 'advisor' | 'contact' | 'unit' | 'phone', hint = false) => <TextInput label={t(`budget.send.${k}`)} description={hint ? t(`budget.send.${k}Help` as 'budget.send.processHelp') : undefined} inputWrapperOrder={['label', 'input', 'description']} value={f[k]} onChange={(e) => set({ [k]: e.currentTarget.value })} />
  const make = async () => {
    setBusy(true)
    if (await onSave({ form: f })) { const a = document.createElement('a'); a.href = `/api/budgets/${b.id}/paper/send.pdf`; a.download = ''; a.click() }
    setBusy(false)
  }
  return <Modal opened onClose={onClose} size="lg" title={t('budget.send.title')}><Stack>
    <div><Text size="sm" fw={500} mb={4}>{t('budget.send.to')}</Text><SegmentedControl fullWidth value={f.agency} onChange={(v) => set({ agency: v as Send['agency'] })} data={AGENCIES.map((a) => ({ value: a, label: a === 'other' ? t('budget.send.other') : a === 'cnpq' ? 'CNPq' : a.toUpperCase() }))} />
      <Text size="xs" c="dimmed" mt={4}>{t(f.agency === 'ufes' ? 'budget.send.byValue' : 'budget.send.byLowest')}</Text></div>
    {f.agency === 'other' && <TextInput label={t('budget.send.agency_name')} value={f.agency_name} onChange={(e) => set({ agency_name: e.currentTarget.value })} />}
    <SimpleGrid cols={{ base: 1, sm: 2 }}>{text('project')}{text('process', true)}{text('advisor', true)}{text('contact')}{text('unit')}{text('phone')}</SimpleGrid>
    <Textarea label={t('budget.fields.purpose')} autosize minRows={2} value={f.purpose} onChange={(e) => set({ purpose: e.currentTarget.value })} />
    {lacks.length ? <Alert color="orange" variant="light" icon={<IconAlertTriangle size={18} />} title={t('budget.send.lacks')}>{lacks.map((x) => <Text key={x as string} size="sm">• {x}</Text>)}</Alert> : <Alert color="teal" variant="light" icon={<IconCheck size={18} />}>{t('budget.send.ready')}</Alert>}
    <Group justify="space-between"><Text size="xs" c="dimmed" maw={360}>{t('budget.send.check')}</Text><Button loading={busy} leftSection={<IconFileTypePdf size={17} />} onClick={make}>{t(lacks.length ? 'budget.send.anyway' : 'budget.send.make')}</Button></Group></Stack></Modal>
}
