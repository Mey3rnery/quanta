// The register of suppliers. The CNPJ is enough: name, address and phone come from the Receita.
import { ActionIcon, Anchor, Badge, Button, Group, Modal, Paper, SimpleGrid, Stack, Text, Textarea, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconPlus, IconSearch, IconStar, IconStarFilled } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { useAuth } from '../../auth'
import { type Supplier, SUPPLIER } from './model'

export const useSuppliers = () => useQuery({ queryKey: ['suppliers'], queryFn: () => api<Supplier[]>('/suppliers') })
const plain = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
const oops = (e: Error) => notifications.show({ color: 'red', message: e.message })

export default function Suppliers() {
  const { t } = useTranslation(), { can } = useAuth(), q = useSuppliers(), qc = useQueryClient()
  const [find, setFind] = useState(''), [form, setForm] = useState<Supplier | 'new' | null>(null)
  const words = plain(find).split(/\s+/).filter(Boolean)
  const rows = (q.data ?? []).filter((s) => { const all = plain([s.name, s.sells, s.contact, s.email, s.cnpj, s.address, s.notes].join(' ')); return words.every((w) => all.includes(w)) })
  return (
    <Stack gap="lg">
      <Group justify="space-between"><div style={{ maxWidth: 720 }}><Title order={2}>{t('supplier.title')}</Title><Text c="dimmed" size="sm">{t('supplier.subtitle')}</Text></div>
        {can('member') && <Button leftSection={<IconPlus size={16} />} onClick={() => setForm('new')}>{t('supplier.new')}</Button>}</Group>
      {(q.data?.length ?? 0) > 3 && <TextInput leftSection={<IconSearch size={16} />} placeholder={t('supplier.find')} value={find} onChange={(e) => setFind(e.currentTarget.value)} />}
      {q.data?.length === 0 && <Paper withBorder p="xl" ta="center"><Text fw={600}>{t('supplier.none')}</Text><Text size="sm" c="dimmed" maw={560} mx="auto" mt={4}>{t('supplier.noneHelp')}</Text></Paper>}
      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="sm">{rows.map((s) => (
        <Paper key={s.id} withBorder p="md"><Group justify="space-between" wrap="nowrap" align="flex-start">
          <div style={{ minWidth: 0, flex: 1, cursor: can('member') ? 'pointer' : undefined }} onClick={() => can('member') && setForm(s)}><Text fw={600}>{s.name}</Text>{s.sells && <Text size="sm" c="dimmed" lineClamp={2}>{s.sells}</Text>}
            <Text size="sm">{[s.contact, s.phone].filter(Boolean).join(' · ')}</Text></div>
          <ActionIcon variant="subtle" color={s.star ? 'yellow' : 'gray'} aria-label={t('supplier.star')} aria-pressed={s.star} onClick={() => api(`/suppliers/${s.id}/star`, { method: 'PUT', json: { on: !s.star } }).then(() => qc.invalidateQueries({ queryKey: ['suppliers'] }), oops)}>{s.star ? <IconStarFilled size={17} /> : <IconStar size={17} />}</ActionIcon></Group>
          <Group gap="sm" mt={4}>{s.email ? <Text size="sm">{s.email}</Text> : <Badge size="sm" color="orange" variant="light">{t('supplier.noMail')}</Badge>}{s.site && <Anchor href={s.site} target="_blank" rel="noreferrer" size="sm">{t('supplier.site')}</Anchor>}
            {s.asked > 0 && <Text size="xs" c="dimmed">{t('supplier.record', { asked: s.asked, answered: s.answered })}</Text>}</Group></Paper>))}</SimpleGrid>
      {form && <SupplierForm s={form === 'new' ? null : form} onClose={() => setForm(null)} />}
    </Stack>
  )
}

export function SupplierForm({ s, onClose, onDone }: { s: Supplier | null; onClose: () => void; onDone?: (id: number) => void }) {
  const { t } = useTranslation(), qc = useQueryClient()
  const [v, setV] = useState(() => Object.fromEntries(SUPPLIER.map((k) => [k, s?.[k] ?? ''])) as Record<(typeof SUPPLIER)[number], string>), [busy, setBusy] = useState(false), [status, setStatus] = useState('')
  const digits = v.cnpj.replace(/\D/g, '')
  const set = (k: (typeof SUPPLIER)[number]) => (e: { currentTarget: { value: string } }) => setV({ ...v, [k]: e.currentTarget.value })
  const look = () => {
    setBusy(true)
    api<Record<string, string>>(`/suppliers/cnpj/${digits}`).then((r) => { setStatus(r.status); setV((o) => ({ ...o, name: o.name || r.name, address: o.address || r.address, phone: o.phone || r.phone, email: o.email || r.email, sells: o.sells || r.sells })) }, oops).finally(() => setBusy(false))
  }
  const save = () => {
    setBusy(true)
    const p: Promise<{ id: number } | void> = s ? api(`/suppliers/${s.id}`, { method: 'PUT', json: v }) : api<{ id: number }>('/suppliers', { json: v })
    p.then(async (r) => { await qc.invalidateQueries({ queryKey: ['suppliers'] }); if (r) onDone?.(r.id); onClose() }, oops).finally(() => setBusy(false))
  }
  return (
    <Modal opened onClose={onClose} size="lg" title={s ? s.name : t('supplier.new')}><Stack>
      <Group align="flex-end" wrap="nowrap"><TextInput flex={1} label="CNPJ" description={t('supplier.cnpjHelp')} value={v.cnpj} onChange={set('cnpj')} data-autofocus onKeyDown={(e) => e.key === 'Enter' && digits.length === 14 && look()} /><Button variant="light" loading={busy} disabled={digits.length !== 14} onClick={look}>{t('supplier.fill')}</Button></Group>
      {status && status !== 'ATIVA' && <Text size="sm" c="orange">{t('supplier.status', { status })}</Text>}
      <TextInput label={t('common.name')} required value={v.name} onChange={set('name')} />
      <SimpleGrid cols={{ base: 1, sm: 2 }}><TextInput label={t('supplier.email')} description={t('supplier.emailHelp')} type="email" value={v.email} onChange={set('email')} /><TextInput label={t('supplier.contact')} description={t('supplier.contactHelp')} value={v.contact} onChange={set('contact')} /><TextInput label={t('supplier.phone')} value={v.phone} onChange={set('phone')} /><TextInput label={t('supplier.site')} value={v.site} onChange={set('site')} /></SimpleGrid>
      <TextInput label={t('supplier.address')} value={v.address} onChange={set('address')} /><TextInput label={t('supplier.sells')} placeholder={t('supplier.sellsHint')} value={v.sells} onChange={set('sells')} /><Textarea label={t('supplier.notes')} autosize value={v.notes} onChange={set('notes')} />
      <Group justify="space-between">{s ? <Button variant="subtle" color="red" onClick={() => { if (window.confirm(t('supplier.deleteSure'))) api(`/suppliers/${s.id}`, { method: 'DELETE' }).then(() => { qc.invalidateQueries({ queryKey: ['suppliers'] }); onClose() }, oops) }}>{t('common.delete')}</Button> : <span />}<Button loading={busy} disabled={!v.name.trim()} onClick={save}>{t('common.save')}</Button></Group>
    </Stack></Modal>
  )
}
