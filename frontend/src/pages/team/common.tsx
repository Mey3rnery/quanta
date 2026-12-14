import { FileButton, Button, Group, Modal, Select, Text } from '@mantine/core'
import { IconPaperclip } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { api, type Lab, type LabMember } from '../../api'
import { useAuth } from '../../auth'
import { useLabs } from '../../components/common'
import { Face } from '../research/bits'
import type { Person } from '../research/model'

export const isStaff = (l: Lab | undefined, admin: boolean) => !!l && (admin || l.my_role === 'head' || l.my_role === 'technician')

/** Laboratories of mine (or all, for the server's admin), and the one chosen in the address (`?lab=`). */
export function useMyLabs() {
  const { can } = useAuth(), q = useLabs()
  const [params, setParams] = useSearchParams()
  const admin = can('admin'), labs = (q.data ?? []).filter((l) => l.my_role || admin)
  const asked = Number(params.get('lab'))
  const lab = labs.find((l) => l.id === asked) ?? labs.find((l) => isStaff(l, false)) ?? labs[0]
  return { labs, lab, staff: isStaff(lab, admin), staffLabs: labs.filter((l) => isStaff(l, admin)), ready: !q.isPending, setLab: (id: number) => setParams((p) => { const n = new URLSearchParams(p); n.set('lab', String(id)); return n }, { replace: true }) }
}

export function LabPick({ labs, value, onChange, label }: { labs: Lab[]; value: number | undefined; onChange: (id: number) => void; label?: string }) {
  if (labs.length < 2) return null
  return <Select label={label} allowDeselect={false} value={value ? String(value) : null} onChange={(v) => v && onChange(Number(v))} data={labs.map((l) => ({ value: String(l.id), label: `${l.code} · ${l.name}` }))} w={label ? undefined : 260} />
}

export function MemberPick({ members, value, onChange, label, clearable }: { members: LabMember[]; value: number | null; onChange: (id: number | null) => void; label: string; clearable?: boolean }) {
  return <Select label={label} searchable clearable={clearable} value={value ? String(value) : null} onChange={(v) => onChange(v ? Number(v) : null)} data={members.map((m) => ({ value: String(m.user_id), label: m.name === m.username ? m.name : `${m.name} (@${m.username})` }))} />
}

export function FilePick({ file, onPick, have }: { file: File | null; onPick: (f: File | null) => void; have?: string }) {
  const { t } = useTranslation()
  return (
    <Group gap="xs"><FileButton onChange={onPick}>{(p) => <Button {...p} size="xs" variant="default" leftSection={<IconPaperclip size={14} />}>{t('team.attach')}</Button>}</FileButton><Text size="xs" c="dimmed">{file?.name ?? have}</Text></Group>
  )
}

/** Who has read a notice or a document. */
export function ReadersModal({ url, title, onClose }: { url: string; title: string; onClose: () => void }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['readers', url], queryFn: () => api<(Person & { at: string | null })[]>(url) })
  return (
    <Modal opened onClose={onClose} title={title}>
      {q.data?.map((p) => <Group key={p.id} gap="sm" py={4}><Face p={p} /><Text size="sm" style={{ flex: 1 }}>{p.name}</Text><Text size="xs" c={p.at ? 'teal' : 'red'}>{p.at ? t('team.readAt', { date: new Date(p.at).toLocaleDateString() }) : t('team.notRead')}</Text></Group>)}
    </Modal>
  )
}
export const STATE_COLOR = { ok: 'teal', soon: 'orange', expired: 'red' } as const
