// Passing my notebook pages to somebody else, before leaving the laboratory.
import { Alert, Button, Checkbox, Group, Modal, ScrollArea, Select, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconArrowsExchange } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { useAuth } from '../auth'
import { useUsers } from './common'

interface Mine { id: number; title: string; icon: string; inside: number; private_inside: string[]; nested: boolean }

export default function GivePages({ size = 'sm' }: { size?: string }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  return (
    <>
      <Button w="fit-content" size={size} variant="default" leftSection={<IconArrowsExchange size={16} />} onClick={() => setOpen(true)}>{t('give.open')}</Button>
      {open && <Give onClose={() => setOpen(false)} />}
    </>
  )
}

function Give({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation(), { user } = useAuth(), users = useUsers(), qc = useQueryClient()
  const q = useQuery({ queryKey: ['handover-pages'], queryFn: () => api<Mine[]>('/notebook/handover'), gcTime: 0 })
  const [off, setOff] = useState<Set<number>>(new Set()), [to, setTo] = useState<string | null>(null), [keep, setKeep] = useState(true), [busy, setBusy] = useState(false)
  const pages = q.data ?? [], chosen = pages.filter((p) => !off.has(p.id))
  const name = users.data?.find((u) => String(u.id) === to)
  const secret = chosen.flatMap((p) => p.private_inside)
  const give = async () => {
    setBusy(true)
    try {
      const r = await api<{ moved: number }>('/notebook/handover', { json: { ids: chosen.map((p) => p.id), to_id: Number(to), keep } })
      notifications.show({ color: 'green', message: t('give.done', { count: r.moved, name: name?.full_name || name?.username }) })
      qc.invalidateQueries()
      onClose()
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal opened onClose={onClose} size="lg" title={t('give.open')}>
      <Stack>
        <Text size="sm" c="dimmed">{t('give.help')}</Text>
        {q.data && pages.length === 0 ? <Text>{t('give.none')}</Text> : (
          <>
            <Select label={t('give.to')} searchable value={to} onChange={setTo} data={(users.data ?? []).filter((u) => u.active && u.id !== user.id && u.role !== 'guest').map((u) => ({ value: String(u.id), label: `${u.full_name || u.username} (@${u.username})` }))} />
            <div>
              <Checkbox mb="xs" fw={600} label={t('give.all', { n: chosen.length, total: pages.length })} checked={chosen.length === pages.length} indeterminate={chosen.length > 0 && chosen.length < pages.length} onChange={() => setOff(off.size ? new Set() : new Set(pages.map((p) => p.id)))} />
              <ScrollArea.Autosize mah={280}>
                <Stack gap={8}>{pages.map((p) => <Checkbox key={p.id} checked={!off.has(p.id)} label={p.title || t('give.untitled')} description={p.inside > 0 ? t('give.inside', { count: p.inside }) : undefined}
                  onChange={() => { const s = new Set(off); if (!s.delete(p.id)) s.add(p.id); setOff(s) }} />)}</Stack>
              </ScrollArea.Autosize>
            </div>
            {secret.length > 0 && <Alert color="orange">{t('give.private', { titles: secret.slice(0, 6).join(', ') })}</Alert>}
            <Checkbox label={t('give.keep')} checked={keep} onChange={(e) => setKeep(e.currentTarget.checked)} />
            <Text size="sm">{t('give.warn')}</Text>
            <Group justify="flex-end"><Button variant="default" onClick={onClose}>{t('common.cancel')}</Button><Button disabled={!to || !chosen.length} loading={busy} onClick={give}>{t('give.go', { count: chosen.length })}</Button></Group>
          </>
        )}
      </Stack>
    </Modal>
  )
}
