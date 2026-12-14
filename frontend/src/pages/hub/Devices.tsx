// The lab's hub: turn it on, bring devices and people in with a code, see and remove the ones that are in.
import { ActionIcon, Alert, Badge, Button, Code, CopyButton, Group, List, Loader, Modal, Paper, Select, SegmentedControl, Stack, Switch, Table, Text, TextInput, Title, Tooltip } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconCheck, IconCopy, IconDeviceLaptop, IconPlugConnected, IconPower, IconServer2, IconTransfer } from '@tabler/icons-react'
import QRCode from 'qrcode'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { fmtDate } from '../../i18n'
import { SureButton } from '../research/bits'
import { keptInfo } from '../../offline/sync'
import { appMode, askWindow } from './mode'

interface Device { id: number; name: string; person: string; mine: boolean; created_at: string; last_seen: string | null; connected: boolean }
interface Hub {
  app: boolean; on: boolean; outside: boolean; name: string; can_manage: boolean; ready: boolean; reachable: boolean; error: string; firewall: boolean; port: number
  labs: { id: number; name: string; code: string }[]; devices: Device[]
}
const fail = (e: unknown) => { notifications.show({ color: 'red', message: (e as Error).message }) }

function Connect({ hub, onClose }: { hub: Hub; onClose: () => void }) {
  const { t } = useTranslation()
  const [kind, setKind] = useState<'me' | 'person'>('me'), [lab, setLab] = useState<string | null>(hub.labs[0] ? String(hub.labs[0].id) : null)
  const [code, setCode] = useState<{ code: string; link: string; minutes: number } | null>(null), [before] = useState(() => new Set(hub.devices.map((d) => d.id)))
  const [qr, setQr] = useState('')
  useEffect(() => { if (code) QRCode.toString(code.link, { type: 'svg', margin: 2, errorCorrectionLevel: 'M' }).then(setQr) }, [code])
  const invite = hub.can_manage || hub.labs.length > 0
  const make = () => api<typeof code>('/hub/codes', { json: { kind, lab_id: kind === 'person' && lab ? Number(lab) : null } }).then(setCode, fail)
  const entered = hub.devices.find((d) => !before.has(d.id))
  return (
    <Modal opened onClose={onClose} title={t('hub.connect')} size="lg">
      {entered && code ? (
        <Stack align="center" py="lg"><IconCheck size={44} color="var(--mantine-color-teal-6)" /><Text fw={600}>{t('hub.entered', { name: entered.name })}</Text><Button onClick={onClose}>{t('hub.done')}</Button></Stack>
      ) : !code ? (
        <Stack>
          {invite && <SegmentedControl value={kind} onChange={(v) => setKind(v as 'me' | 'person')} data={[{ value: 'me', label: t('hub.mine') }, { value: 'person', label: t('hub.person') }]} />}
          <Text size="sm" c="dimmed">{t(kind === 'me' ? 'hub.mineHelp' : 'hub.personHelp')}</Text>
          {kind === 'person' && hub.labs.length > 0 && <Select label={t('hub.lab')} data={hub.labs.map((l) => ({ value: String(l.id), label: l.name }))} value={lab} onChange={setLab} clearable={hub.can_manage} />}
          <Group justify="flex-end"><Button onClick={make}>{t('hub.showCode')}</Button></Group>
        </Stack>
      ) : (
        <Stack>
          <Group align="center" wrap="nowrap" gap="lg">
            <div style={{ width: 170, flex: 'none', background: '#fff', borderRadius: 8, lineHeight: 0 }} data-testid="qr" dangerouslySetInnerHTML={{ __html: qr }} />
            <div><Text size="sm" fw={600}>{t('hub.phone')}</Text><Text size="sm" c="dimmed">{t('hub.phoneHelp')}</Text></div>
          </Group>
          <Text size="sm" fw={600}>{t('hub.onTheOther')}</Text>
          <List type="ordered" size="sm" spacing={4}><List.Item>{t('hub.step1')}</List.Item><List.Item>{t('hub.step2')}</List.Item><List.Item>{t('hub.step3')}</List.Item></List>
          <Text ta="center" ff="monospace" fw={700} fz={44} lts={4} my="xs" data-testid="code">{code.code}</Text>
          <Text ta="center" size="xs" c="dimmed">{t('hub.valid', { n: code.minutes })}</Text>
          {hub.outside && (
            <Paper withBorder p="sm"><Text size="sm" mb={6}>{t('hub.linkHelp')}</Text>
              <Group wrap="nowrap" gap="xs"><Code style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{code.link}</Code>
                <CopyButton value={code.link}>{({ copied, copy }) => <Button size="xs" variant="light" leftSection={copied ? <IconCheck size={14} /> : <IconCopy size={14} />} onClick={copy}>{t(copied ? 'hub.copied' : 'hub.copy')}</Button>}</CopyButton></Group></Paper>
          )}
          <Group gap="xs" justify="center"><Loader size="xs" /><Text size="sm" c="dimmed">{t('hub.waiting')}</Text></Group>
        </Stack>
      )}
    </Modal>
  )
}

export default function Devices() {
  const { t } = useTranslation(), qc = useQueryClient(), mode = appMode()
  const q = useQuery({ queryKey: ['hub'], queryFn: () => api<Hub>('/hub'), refetchInterval: 3000 })
  const here = useQuery({ queryKey: ['kept-here'], queryFn: keptInfo, enabled: mode === 'device', refetchInterval: 10_000 })
  const [name, setName] = useState<string | null>(null), [connecting, setConnecting] = useState(false), [opening, setOpening] = useState(false)
  const h = q.data
  if (!h) return <Loader />
  const save = (v: Partial<Pick<Hub, 'on' | 'outside' | 'name'>>) => api<Hub>('/hub', { method: 'PUT', json: { on: h.on, outside: h.outside, name: h.name, ...v } }).then((r) => { qc.setQueryData(['hub'], r); setName(null) }, fail)
  const firewall = async () => { setOpening(true); try { await api('/hub/firewall', { method: 'POST' }); notifications.show({ color: 'teal', message: t('hub.firewallDone') }) } catch (e) { fail(e) } finally { setOpening(false) } }
  const manage = h.can_manage && mode !== 'device'
  return (
    <Stack maw={860} gap="lg">
      <Group justify="space-between">
        <div><Title order={2}>{t('hub.title')}</Title><Text c="dimmed" size="sm">{t('hub.subtitle')}</Text></div>
        {h.ready && <Button leftSection={<IconPlugConnected size={16} />} onClick={() => setConnecting(true)}>{t('hub.connect')}</Button>}
      </Group>

      {!h.app && <Alert color="blue" variant="light" title={t('hub.onlyServer')}>{t('hub.onlyServerHelp')}</Alert>}

      {mode === 'device' && (
        <Paper withBorder p="md"><Group justify="space-between"><Group gap="sm"><IconDeviceLaptop size={26} stroke={1.5} /><div><Text fw={600}>{t('hub.thisDevice', { name: h.name })}</Text><Text size="sm" c="dimmed">{t('hub.thisDeviceHelp')}</Text>{!!here.data?.when && <Text size="sm" c="dimmed">{t('hub.copyHere', { count: here.data.pages, at: fmtDate(new Date(here.data.when).toISOString()) })}</Text>}</div></Group>
          <Button variant="default" leftSection={<IconTransfer size={16} />} onClick={() => askWindow('trocar')}>{t('hub.change')}</Button></Group></Paper>
      )}

      {h.app && manage && (
        <Paper withBorder p="md">
          <Stack>
            <Group justify="space-between" wrap="nowrap" align="flex-start">
              <Group gap="sm" wrap="nowrap" align="flex-start"><IconServer2 size={26} stroke={1.5} /><div><Group gap="xs"><Text fw={600}>{t('hub.switch')}</Text>{h.on && <Badge variant="light" color={h.ready ? 'teal' : h.error ? 'red' : 'yellow'}>{t(h.ready ? 'hub.ready' : h.error ? 'hub.problem' : 'hub.starting')}</Badge>}</Group>
                <Text size="sm" c="dimmed">{t('hub.switchHelp')}</Text></div></Group>
              <Switch size="lg" checked={h.on} aria-label={t('hub.switch')} onChange={(e) => save({ on: e.currentTarget.checked })} />
            </Group>
            {h.on && h.error && <Alert color="red">{h.error}</Alert>}
            {h.on && <>
              <Group align="flex-end"><TextInput label={t('hub.name')} description={t('hub.nameHelp')} maxLength={60} value={name ?? h.name} onChange={(e) => setName(e.currentTarget.value)} style={{ flex: 1 }} />{name !== null && name !== h.name && <Button onClick={() => save({ name })}>{t('common.save')}</Button>}</Group>
              <Switch checked={h.outside} onChange={(e) => save({ outside: e.currentTarget.checked })} label={<Group gap="xs">{t('hub.outside')}{h.outside && h.ready && <Badge size="sm" variant="light" color={h.reachable ? 'teal' : 'yellow'}>{t(h.reachable ? 'hub.reachable' : 'hub.noInternet')}</Badge>}</Group>} description={t('hub.outsideHelp')} />
              {h.firewall && <Alert color="orange" variant="light" title={t('hub.firewall')}><Text size="sm" mb="xs">{t('hub.firewallHelp')} <Code>sudo ufw allow {h.port}/udp</Code></Text><Button size="xs" variant="light" color="orange" loading={opening} onClick={firewall}>{t('hub.firewallOpen')}</Button></Alert>}
              <Alert color="gray" variant="light"><Text size="sm">{t('hub.keepOn')}</Text>
                {mode === 'hub' && <Button mt="xs" size="xs" variant="subtle" color="gray" leftSection={<IconPower size={14} />} onClick={() => askWindow('sair')}>{t('hub.quit')}</Button>}</Alert>
            </>}
          </Stack>
        </Paper>
      )}
      {h.app && !h.on && mode === 'hub' && <Group gap="xs"><Text size="sm" c="dimmed">{t('hub.elsewhere')}</Text><Button size="compact-sm" variant="subtle" onClick={() => askWindow('trocar')}>{t('hub.joinOther')}</Button></Group>}
      {h.app && !h.on && !manage && <Text c="dimmed">{t('hub.off')}</Text>}

      {(h.on || h.devices.length > 0) && (
        <section><Title order={4} mb="xs">{t(h.can_manage ? 'hub.all' : 'hub.yours')}</Title>
          {h.devices.length === 0 ? <Text c="dimmed" size="sm">{t('hub.none')}</Text> : (
            <Paper withBorder><Table.ScrollContainer minWidth={480}><Table verticalSpacing="xs"><Table.Tbody>
              {h.devices.map((d) => (
                <Table.Tr key={d.id}>
                  <Table.Td><Group gap="xs" wrap="nowrap"><Tooltip label={t(d.connected ? 'hub.connected' : 'hub.away')}><ActionIcon component="span" variant="transparent" color={d.connected ? 'teal' : 'gray'} aria-label={t(d.connected ? 'hub.connected' : 'hub.away')}><IconDeviceLaptop size={18} /></ActionIcon></Tooltip><Text size="sm" fw={500}>{d.name}</Text></Group></Table.Td>
                  {h.can_manage && <Table.Td><Text size="sm">{d.person || t('hub.noAccount')}</Text></Table.Td>}
                  <Table.Td><Text size="sm" c={d.connected ? 'teal' : 'dimmed'}>{d.connected ? t('hub.connected') : d.last_seen ? t('hub.seen', { at: fmtDate(d.last_seen) }) : t('hub.never')}</Text></Table.Td>
                  <Table.Td ta="right"><SureButton size="compact-sm" sure={t('hub.sure')} onSure={() => api(`/hub/devices/${d.id}`, { method: 'DELETE' }).then(() => q.refetch(), fail)}>{t('hub.remove')}</SureButton></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody></Table></Table.ScrollContainer></Paper>
          )}
        </section>
      )}
      {connecting && <Connect hub={h} onClose={() => setConnecting(false)} />}
    </Stack>
  )
}
