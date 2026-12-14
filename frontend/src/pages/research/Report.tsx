// The report of the project as a PDF: the plan and the money come by themselves, the person writes what was done.
import { Button, Checkbox, Group, Modal, SimpleGrid, Stack, Text, Textarea, TextInput } from '@mantine/core'
import { useLocalStorage } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconFileTypePdf } from '@tabler/icons-react'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

const EMPTY = { to: '', process: '', since: '', until: '', done: '', results: '', problems: '', next: '', pages: true, funds: false }

export default function Report({ id, onClose }: { id: number; onClose: () => void }) {
  const { t } = useTranslation(), [busy, setBusy] = useState(false)
  const [v, setV] = useLocalStorage({ key: `quanta.report.${id}`, defaultValue: EMPTY, getInitialValueInEffect: false }) // a long text isn't lost by closing
  const set = (c: Partial<typeof EMPTY>) => setV({ ...EMPTY, ...v, ...c })
  const make = async () => {
    setBusy(true)
    try {
      const r = await fetch(`/api/research/projects/${id}/report.pdf`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...v, since: v.since || null, until: v.until || null }) })
      if (!r.ok) { const d = (await r.json().catch(() => null))?.detail; throw new Error(typeof d === 'string' ? d : t('proj.report.failed')) }
      const a = document.createElement('a'), url = URL.createObjectURL(await r.blob())
      a.href = url; a.download = `relatorio-projeto-${id}.pdf`; a.click()
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (e) { notifications.show({ color: 'red', message: (e as Error).message }) }
    setBusy(false)
  }
  return (
    <Modal opened onClose={onClose} size="lg" title={t('proj.report.title')}><Stack>
      <Text size="sm" c="dimmed">{t('proj.report.help')}</Text>
      <SimpleGrid cols={{ base: 1, sm: 2 }}>
        <TextInput label={t('proj.report.to')} placeholder="FAPES, CNPq, CAPES…" value={v.to} onChange={(e) => set({ to: e.currentTarget.value })} />
        <TextInput label={t('proj.report.process')} value={v.process} onChange={(e) => set({ process: e.currentTarget.value })} />
        <TextInput type="date" label={t('proj.report.since')} value={v.since} onChange={(e) => set({ since: e.currentTarget.value })} />
        <TextInput type="date" label={t('proj.report.until')} placeholder={dayjs().format('YYYY-MM-DD')} value={v.until} onChange={(e) => set({ until: e.currentTarget.value })} />
      </SimpleGrid>
      {(['done', 'results', 'problems', 'next'] as const).map((k) => <Textarea key={k} label={t(`proj.report.${k}`)} autosize minRows={2} maxRows={14} value={v[k]} onChange={(e) => set({ [k]: e.currentTarget.value })} />)}
      <Checkbox label={t('proj.report.pages')} description={t('proj.report.pagesHelp')} checked={v.pages} onChange={(e) => set({ pages: e.currentTarget.checked })} />
      <Checkbox label={t('proj.report.funds')} description={t('proj.report.fundsHelp')} checked={v.funds} onChange={(e) => set({ funds: e.currentTarget.checked })} />
      <Group justify="flex-end"><Button loading={busy} leftSection={<IconFileTypePdf size={17} />} onClick={make}>{t('proj.report.make')}</Button></Group>
    </Stack></Modal>
  )
}
