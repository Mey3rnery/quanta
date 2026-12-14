// Watched folders: the instrument saves a file and it becomes data here, without anyone uploading it.
import { ActionIcon, Alert, Anchor, Badge, Button, Collapse, Group, List, Menu, Modal, NumberInput, Paper, Radio, SegmentedControl, Select, Stack, Switch, Table, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconDots, IconDownload, IconFolderPlus } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import relativeTime from 'dayjs/plugin/relativeTime'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, qs } from '../../api'
import { useAuth } from '../../auth'
import { useLabs } from '../../components/common'

dayjs.extend(relativeTime)

interface Folder {
  id: number; name: string; lab_id: number; lab_code: string; equipment_id: number | null; equipment: string | null; mode: 'server' | 'bridge'; path: string
  pattern: string; quiet: number; share: boolean; active: boolean; last_seen: string | null; error: string; can_edit: boolean; owner: string | null
  counts: Partial<Record<'old' | 'waiting' | 'received' | 'done' | 'error', number>>
}
interface File { id: number; path: string; state: 'waiting' | 'received' | 'done' | 'error'; error: string; updated_at: string; dataset: { id: number; title: string; unread: boolean; owner: string | null } | null }
const fail = (e: unknown) => { notifications.show({ color: 'red', message: (e as Error).message }) }

export default function WatchPage() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const labs = useLabs()
  const { user } = useAuth()
  const q = useQuery({ queryKey: ['watch'], queryFn: () => api<Folder[]>('/watch'), refetchInterval: 5000 })
  const [form, setForm] = useState<Folder | 'new' | null>(null)
  const [bridge, setBridge] = useState<Folder | null>(null)
  const staff = (labs.data ?? []).filter((l) => user?.role === 'admin' || l.my_role === 'head' || l.my_role === 'technician')
  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <div style={{ maxWidth: 720 }}>
          <Anchor component={Link} to="/data" size="sm">{t('data.title')}</Anchor>
          <Title order={2}>{t('watch.title')}</Title>
          <Text c="dimmed" size="sm">{t('watch.subtitle')}</Text>
        </div>
        {staff.length > 0 && <Button leftSection={<IconFolderPlus size={16} />} onClick={() => setForm('new')}>{t('watch.new')}</Button>}
      </Group>
      {q.data?.length === 0 && <Paper withBorder p="xl" ta="center"><Text fw={600}>{t('watch.none')}</Text><Text size="sm" c="dimmed" maw={560} mx="auto" mt={4}>{t('watch.noneHelp')} {staff.length === 0 && t('watch.noneMember')}</Text></Paper>}
      {q.data?.map((f) => <Card key={f.id} f={f} onEdit={() => setForm(f)} onBridge={() => setBridge(f)} />)}
      {(q.data?.length ?? 0) > 0 && <Text size="xs" c="dimmed" maw={720}>{t('watch.whose')}</Text>}
      {form && <Form folder={form === 'new' ? null : form} labs={staff} admin={user?.role === 'admin'} onClose={() => setForm(null)}
        onDone={(f) => { setForm(null); qc.invalidateQueries({ queryKey: ['watch'] }); if (form === 'new' && f.mode === 'bridge') setBridge(f) }} />}
      {bridge && <BridgeModal f={bridge} onClose={() => setBridge(null)} />}
    </Stack>
  )
}

function Status({ f }: { f: Folder }) {
  const { t } = useTranslation()
  if (!f.active) return <Badge color="gray" variant="light">{t('watch.paused')}</Badge>
  if (f.error) return <Badge color="red" variant="light">{t('watch.problem')}</Badge>
  if (!f.last_seen) return <Badge color="yellow" variant="light">{t('watch.never')}</Badge>
  if (dayjs().diff(f.last_seen, 'second') > 180) return <Badge color="orange" variant="light">{t('watch.lost', { when: dayjs(f.last_seen).fromNow() })}</Badge>
  return <Badge color="teal" variant="light">{t('watch.live')}</Badge>
}

function Card({ f, onEdit, onBridge }: { f: Folder; onEdit: () => void; onBridge: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const files = useQuery({ queryKey: ['watch', f.id, 'files'], queryFn: () => api<File[]>(`/watch/${f.id}/files`), refetchInterval: 5000 })
  const run = (p: Promise<unknown>) => p.then(() => qc.invalidateQueries({ queryKey: ['watch'] }), fail)
  const [all, setAll] = useState(false)
  const [sure, setSure] = useState(false)
  const c = f.counts, coming = (c.waiting ?? 0) + (c.received ?? 0)
  const shown = files.data?.slice(0, all ? 100 : 6)
  return (
    <Paper withBorder p="lg">
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <div style={{ minWidth: 0 }}>
          <Group gap="sm"><Text fw={600}>{f.name}</Text><Status f={f} /></Group>
          <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>{[f.lab_code, f.equipment, t(f.mode === 'server' ? 'watch.server' : 'watch.bridge'), f.path].filter(Boolean).join(' · ')}</Text>
        </div>
        {f.can_edit && (
          <Group gap="xs" wrap="nowrap">
            {f.mode === 'bridge' && <Button size="xs" variant={f.last_seen ? 'default' : 'filled'} leftSection={<IconDownload size={14} />} onClick={onBridge}>{t('watch.getBridge')}</Button>}
            <Menu position="bottom-end">
              <Menu.Target><ActionIcon variant="subtle" color="gray" aria-label={t('watch.edit')}><IconDots size={18} /></ActionIcon></Menu.Target>
              <Menu.Dropdown>
                <Menu.Item onClick={onEdit}>{t('watch.edit')}</Menu.Item>
                <Menu.Item onClick={() => run(api(`/watch/${f.id}`, { method: 'PATCH', json: { active: !f.active } }))}>{t(f.active ? 'watch.pause' : 'watch.resume')}</Menu.Item>
                <Menu.Item color="red" onClick={() => setSure(true)}>{t('watch.remove')}</Menu.Item>
              </Menu.Dropdown>
            </Menu>
          </Group>
        )}
      </Group>
      {f.error && <Alert color="red" variant="light" mt="sm">{f.error}</Alert>}
      <Group gap="md" mt="sm">
        <Text size="sm">{t('watch.came', { n: c.done ?? 0 })}</Text>
        {coming > 0 && <Text size="sm" c="blue">{t('watch.waiting', { n: coming })}</Text>}
        {!!c.old && <Text size="sm" c="dimmed">{t('watch.oldN', { n: c.old })} {f.can_edit && <Anchor component="button" size="sm" onClick={() => run(api(`/watch/${f.id}/again`, { method: 'POST' }))}>{t('watch.takeOld')}</Anchor>}</Text>}
        {!!c.error && <Text size="sm" c="red">{t('watch.failed', { n: c.error })} {f.can_edit && <Anchor component="button" size="sm" onClick={() => run(api(`/watch/${f.id}/again` + qs({ what: 'error' }), { method: 'POST' }))}>{t('watch.again')}</Anchor>}</Text>}
      </Group>
      {shown && shown.length > 0 ? (
        <Table fz="sm" mt="xs" verticalSpacing={4}>
          <Table.Tbody>
            {shown.map((x) => (
              <Table.Tr key={x.id}>
                <Table.Td style={{ overflowWrap: 'anywhere' }}>{x.dataset ? <Anchor component={Link} to={`/data/${x.dataset.id}`} size="sm">{x.path}</Anchor> : x.path}
                  {(x.error || x.dataset?.unread) && <Text size="xs" c={x.error ? 'red' : 'dimmed'}>{x.error || t('watch.unread')}</Text>}</Table.Td>
                <Table.Td c="dimmed">{x.dataset?.owner}</Table.Td>
                <Table.Td c="dimmed" ta="right" style={{ whiteSpace: 'nowrap' }}>{x.state === 'done' ? dayjs(x.updated_at).format('DD/MM/YY HH:mm') : t(`watch.states.${x.state}`)}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      ) : f.last_seen && <Text size="sm" c="dimmed" mt="xs">{t('watch.noFiles')}</Text>}
      {!all && (files.data?.length ?? 0) > 6 && <Button size="compact-xs" variant="subtle" mt={4} onClick={() => setAll(true)}>{t('watch.files')} ({files.data!.length})</Button>}
      <Modal opened={sure} onClose={() => setSure(false)} title={t('watch.remove')}>
        <Text size="sm">{t('watch.removeSure', { name: f.name })}</Text>
        <Group justify="flex-end" mt="md"><Button variant="default" onClick={() => setSure(false)}>{t('common.cancel')}</Button><Button color="red" onClick={() => run(api(`/watch/${f.id}`, { method: 'DELETE' }))}>{t('watch.remove')}</Button></Group>
      </Modal>
    </Paper>
  )
}

function Form({ folder, labs, admin, onClose, onDone }: { folder: Folder | null; labs: { id: number; name: string }[]; admin: boolean; onClose: () => void; onDone: (f: Folder) => void }) {
  const { t } = useTranslation()
  const [v, setV] = useState({ mode: folder?.mode ?? 'bridge', name: folder?.name ?? '', lab: folder?.lab_id ?? labs[0]?.id, equipment: folder?.equipment_id ?? null, path: '', share: folder?.share ?? true, old: false, pattern: folder?.pattern ?? '', quiet: folder?.quiet ?? 30 })
  const set = (p: Partial<typeof v>) => setV((o) => ({ ...o, ...p }))
  const [more, setMore] = useState(!!folder?.pattern)
  const [busy, setBusy] = useState(false)
  const eq = useQuery({ queryKey: ['equipment', 'watch'], queryFn: () => api<{ id: number; name: string; lab_id: number }[]>('/equipment') })
  const mine = (eq.data ?? []).filter((e) => e.lab_id === v.lab)
  const save = async () => {
    setBusy(true)
    const json = { name: v.name.trim(), equipment_id: v.equipment, share: v.share, pattern: v.pattern, quiet: v.quiet }
    try {
      onDone(await (folder ? api<Folder>(`/watch/${folder.id}`, { method: 'PATCH', json }) : api<Folder>('/watch', { json: { ...json, lab_id: v.lab, mode: v.mode, path: v.path, take_old: v.old } })))
    } catch (e) { fail(e) } finally { setBusy(false) }
  }
  return (
    <Modal opened onClose={onClose} title={t(folder ? 'watch.edit' : 'watch.new')} size="lg">
      <Stack>
        {!folder && (
          <Radio.Group label={t('watch.where')} value={v.mode} onChange={(m) => set({ mode: m as Folder['mode'] })}>
            <Stack gap="xs" mt={6}>
              <Radio value="bridge" label={t('watch.bridge')} description={t('watch.bridgeHelp')} />
              <Radio value="server" label={t('watch.server')} description={admin ? t('watch.serverHelp') : t('watch.serverAdmin')} disabled={!admin} />
            </Stack>
          </Radio.Group>
        )}
        {!folder && v.mode === 'server' && <TextInput label={t('watch.path')} placeholder="/home/lab/medidas" value={v.path} onChange={(e) => set({ path: e.currentTarget.value })} />}
        <TextInput label={t('watch.name')} placeholder={t('watch.nameHint')} value={v.name} onChange={(e) => set({ name: e.currentTarget.value })} />
        {!folder && labs.length > 1 && <Select label={t('equipment.lab')} allowDeselect={false} data={labs.map((l) => ({ value: String(l.id), label: l.name }))} value={String(v.lab)} onChange={(x) => set({ lab: Number(x), equipment: null })} />}
        <Select label={t('watch.equipment')} description={t('watch.equipmentHelp')} clearable searchable data={mine.map((e) => ({ value: String(e.id), label: e.name }))} value={v.equipment ? String(v.equipment) : null}
          onChange={(x) => set({ equipment: x ? Number(x) : null, ...(v.name || !x ? {} : { name: mine.find((e) => e.id === Number(x))?.name ?? '' }) })} />
        <Switch label={t('watch.share')} description={t('watch.shareHelp')} checked={v.share} onChange={(e) => set({ share: e.currentTarget.checked })} />
        {!folder && <Switch label={t('watch.old')} checked={v.old} onChange={(e) => set({ old: e.currentTarget.checked })} />}
        <div><Button size="compact-sm" variant="subtle" onClick={() => setMore(!more)}>{t('watch.more')}</Button></div>
        <Collapse expanded={more}><Group grow align="flex-start">
          <TextInput label={t('watch.pattern')} description={t('watch.patternHelp')} value={v.pattern} onChange={(e) => set({ pattern: e.currentTarget.value })} />
          <NumberInput label={t('watch.quiet')} description={t('watch.quietHelp')} min={5} max={86400} value={v.quiet} onChange={(x) => set({ quiet: Number(x) || 30 })} />
        </Group></Collapse>
        <Button onClick={save} loading={busy} disabled={!v.name.trim() || (!folder && v.mode === 'server' && !v.path.trim())}>{t(folder ? 'common.save' : 'common.create')}</Button>
      </Stack>
    </Modal>
  )
}

function BridgeModal({ f, onClose }: { f: Folder; onClose: () => void }) {
  const { t } = useTranslation()
  const [system, setSystem] = useState<'windows' | 'python'>('windows')
  const [server, setServer] = useState(location.origin)
  useEffect(() => { // "localhost" is this computer only
    if (['localhost', '127.0.0.1'].includes(location.hostname)) api<{ ip: string }>('/watch/address').then((r) => setServer(location.origin.replace(location.hostname, r.ip)), () => {})
  }, [])
  const get = async () => {
    try {
      const r = await api<{ filename: string; text: string }>(`/watch/${f.id}/bridge`, { json: { system, server: server.trim().replace(/\/+$/, '') } })
      const a = document.createElement('a')
      a.href = URL.createObjectURL(new Blob([r.text], { type: 'application/octet-stream' }))
      a.download = r.filename
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 10_000)
    } catch (e) { fail(e) }
  }
  const steps = t(system === 'windows' ? 'watch.win' : 'watch.py', { returnObjects: true }) as unknown as string[]
  return (
    <Modal opened onClose={onClose} title={`${t('watch.bridgeTitle')} · ${f.name}`} size="lg">
      <Stack>
        <div><Text size="sm" fw={500} mb={4}>{t('watch.system')}</Text><SegmentedControl value={system} onChange={(x) => setSystem(x as typeof system)} data={[{ value: 'windows', label: 'Windows' }, { value: 'python', label: 'Linux / macOS' }]} /></div>
        <TextInput label={t('watch.address')} description={t('watch.addressHelp')} value={server} onChange={(e) => setServer(e.currentTarget.value)} />
        <div><Button leftSection={<IconDownload size={16} />} onClick={get}>{t('watch.download')}</Button></div>
        <List type="ordered" size="sm" spacing={4}>{steps.map((s) => <List.Item key={s}>{s}</List.Item>)}</List>
        <Text size="xs" c="dimmed">{t('watch.newer')}</Text>
      </Stack>
    </Modal>
  )
}
