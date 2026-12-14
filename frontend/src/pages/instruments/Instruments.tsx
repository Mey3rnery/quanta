// Balances, multimeters and controllers the app can read: the list, the form (with "find it by itself"), past readings and what
// goes into the meters from time to time.
import { ActionIcon, Alert, Badge, Button, Collapse, Group, Menu, Modal, NumberInput, Paper, Radio, Select, SimpleGrid, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconDots, IconHistory, IconPencil, IconPlugConnected, IconPlus, IconScale, IconSearch, IconTrash, IconWaveSine } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type Equipment, type Lab } from '../../api'
import { useAuth } from '../../auth'
import { useLabs } from '../../components/common'
import { fmtDate } from '../../i18n'
import Read, { useInstruments } from './Read'
import { ask, choosePort, type Conn, type Instrument, type Kinds, type Measure, portsHere, rememberPort, saying, wire } from './wire'

const fail = (e: unknown) => { notifications.show({ color: 'red', message: (e as Error).message }) }
const CONN: Conn = { kind: 'serial', port: '', host: '', baud: 9600, bits: 8, parity: 'N', stop: 1, flow: 'none', unit: 1 }

export default function Instruments() {
  const { t, i18n } = useTranslation(), { user } = useAuth(), labs = useLabs(), q = useInstruments(), qc = useQueryClient()
  const [form, setForm] = useState<Instrument | 'new' | null>(null), [reading, setReading] = useState<Instrument | null>(null)
  const [past, setPast] = useState<Instrument | null>(null), [feeding, setFeeding] = useState<Instrument | null>(null)
  const staff = (labs.data ?? []).filter((l) => user?.role === 'admin' || l.my_role === 'head' || l.my_role === 'technician')
  const refresh = () => qc.invalidateQueries({ queryKey: ['instruments'] })
  const remove = (i: Instrument) => { if (window.confirm(t('inst.removeSure', { name: i.name }))) api(`/instruments/${i.id}`, { method: 'DELETE' }).then(refresh, fail) }
  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <div style={{ maxWidth: 720 }}><Title order={2}>{t('inst.title')}</Title><Text c="dimmed" size="sm">{t('inst.subtitle')}</Text></div>
        {staff.length > 0 && <Button leftSection={<IconPlus size={16} />} onClick={() => setForm('new')}>{t('inst.new')}</Button>}
      </Group>
      {q.data?.length === 0 && <Paper withBorder p="xl" ta="center"><Text fw={600}>{t('inst.none')}</Text><Text size="sm" c="dimmed" maw={560} mx="auto" mt={4}>{t(staff.length ? 'inst.noneHelp' : 'inst.noneMember')}</Text></Paper>}
      <SimpleGrid cols={{ base: 1, md: 2 }}>
        {q.data?.map((i) => (
          <Paper key={i.id} withBorder p="md">
            <Group justify="space-between" wrap="nowrap" align="flex-start">
              <div style={{ minWidth: 0 }}>
                <Group gap={6}><Text fw={600}>{i.name}</Text><Badge size="sm" variant="light">{i.lab_code}</Badge>{i.conn.kind === 'demo' && <Badge size="sm" color="orange" variant="light">{t('inst.pretendShort')}</Badge>}</Group>
                <Text size="sm" c="dimmed">{[i.label, i.equipment].filter(Boolean).join(' · ')}</Text>
                {i.identity && <Text size="xs" c="dimmed" truncate>{i.identity}</Text>}
                <Text size="xs" c="dimmed">{i.where === 'here' ? t('inst.whereHere') : i.conn.kind === 'tcp' ? `${i.conn.host}:${i.conn.port}` : t('inst.whereServer')}</Text>
              </div>
              <Menu position="bottom-end"><Menu.Target><ActionIcon variant="subtle" color="gray" aria-label={t('inst.more')}><IconDots size={18} /></ActionIcon></Menu.Target>
                <Menu.Dropdown>
                  <Menu.Item leftSection={<IconHistory size={15} />} onClick={() => setPast(i)}>{t('inst.past')}</Menu.Item>
                  {i.can_edit && i.where === 'server' && !i.listens && <Menu.Item leftSection={<IconWaveSine size={15} />} onClick={() => setFeeding(i)}>{t('inst.feeds')}</Menu.Item>}
                  {i.can_edit && <><Menu.Item leftSection={<IconPencil size={15} />} onClick={() => setForm(i)}>{t('common.edit')}</Menu.Item><Menu.Item color="red" leftSection={<IconTrash size={15} />} onClick={() => remove(i)}>{t('common.delete')}</Menu.Item></>}
                </Menu.Dropdown>
              </Menu>
            </Group>
            {i.feeds.map((f) => <Text key={f.id} size="xs" c={f.error ? 'orange' : 'dimmed'} mt={4}>{t('inst.feeding', { channel: f.channel, every: f.every })}{f.error && ` · ${f.error}`}</Text>)}
            <Button mt="sm" variant="light" leftSection={<IconScale size={16} />} onClick={() => setReading(i)}>{t('inst.read')}</Button>
          </Paper>
        ))}
      </SimpleGrid>
      {reading && <Read only={reading.id} use={t('inst.keep')} onClose={() => setReading(null)} onDone={(ms) => { setReading(null); notifications.show({ message: t('inst.kept', { what: saying(ms[ms.length - 1], i18n.language) }) }) }} />}
      {form && <Form i={form === 'new' ? null : form} labs={staff} onClose={() => setForm(null)} onDone={() => { setForm(null); refresh() }} />}
      {past && <Past i={past} onClose={() => setPast(null)} />}
      {feeding && <Feeds i={q.data?.find((x) => x.id === feeding.id) ?? feeding} onClose={() => setFeeding(null)} onDone={refresh} />}
    </Stack>
  )
}

function Past({ i, onClose }: { i: Instrument; onClose: () => void }) {
  const { t, i18n } = useTranslation(), q = useQuery({ queryKey: ['measures', i.id], queryFn: () => api<Measure[]>(`/instruments/${i.id}/measures`) })
  return (
    <Modal opened onClose={onClose} title={`${t('inst.past')} · ${i.name}`} size="lg">
      {q.data?.length === 0 ? <Text size="sm" c="dimmed">{t('inst.noPast')}</Text> : <Table.ScrollContainer minWidth={420}><Table><Table.Tbody>{q.data?.map((m) => (
        <Table.Tr key={m.id}><Table.Td><Link to={`/measures/${m.id}`}>{saying(m, i18n.language)}</Link></Table.Td><Table.Td>{m.quantity}</Table.Td><Table.Td>{m.user}</Table.Td><Table.Td c="dimmed">{fmtDate(m.at)}</Table.Td></Table.Tr>))}</Table.Tbody></Table></Table.ScrollContainer>}
    </Modal>
  )
}

function Feeds({ i, onClose, onDone }: { i: Instrument; onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['inst-channels', i.id, i.feeds.length], queryFn: () => api<{ id: number; name: string; unit: string; of: string }[]>(`/instruments/${i.id}/channels`) })
  const [channel, setChannel] = useState<string | null>(null), [quantity, setQuantity] = useState(i.quantities[0]?.name ?? ''), [every, setEvery] = useState<number | string>(60)
  const add = () => api(`/instruments/${i.id}/feeds`, { json: { channel_id: channel === 'new' ? null : Number(channel), quantity, every: Number(every) } }).then(() => { setChannel(null); onDone() }, fail)
  return (
    <Modal opened onClose={onClose} title={`${t('inst.feeds')} · ${i.name}`}>
      <Stack>
        <Text size="sm" c="dimmed">{t('inst.feedsHelp')}</Text>
        {i.feeds.map((f) => <Group key={f.id} justify="space-between" wrap="nowrap"><div><Text size="sm">{t('inst.feeding', { channel: f.channel, every: f.every })}{f.quantity && ` · ${f.quantity}`}</Text>{f.error && <Text size="xs" c="orange">{f.error}</Text>}</div>
          <ActionIcon variant="subtle" color="red" aria-label={t('common.delete')} onClick={() => api(`/instruments/${i.id}/feeds/${f.id}`, { method: 'DELETE' }).then(onDone, fail)}><IconTrash size={16} /></ActionIcon></Group>)}
        {i.quantities.length > 0 && <Select label={t('inst.quantity')} data={i.quantities.map((x) => x.name)} value={quantity} allowDeselect={false} onChange={(v) => setQuantity(v ?? '')} />}
        <Select label={t('inst.meter')} placeholder={t('links.pick')} value={channel} onChange={setChannel} data={[...(i.equipment_id ? [{ value: 'new', label: t('inst.newMeter', { name: i.equipment }) }] : []), ...(q.data ?? []).map((c) => ({ value: String(c.id), label: [c.name, c.of].filter(Boolean).join(' · ') }))]} />
        {!i.equipment_id && q.data?.length === 0 && <Text size="xs" c="dimmed">{t('inst.noMeter')}</Text>}
        <NumberInput label={t('inst.every')} min={5} max={86400} value={every} onChange={setEvery} />
        <Button disabled={!channel || !every} onClick={add}>{t('common.add')}</Button>
      </Stack>
    </Modal>
  )
}

type How = 'demo' | 'server' | 'here' | 'tcp'

function Form({ i, labs, onClose, onDone }: { i: Instrument | null; labs: Lab[]; onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation()
  const kinds = useQuery({ queryKey: ['inst-kinds'], queryFn: () => api<Kinds>('/instruments/kinds'), staleTime: Infinity })
  const equipment = useQuery({ queryKey: ['equipment'], queryFn: () => api<Equipment[]>('/equipment') })
  const [lab, setLab] = useState(i?.lab_id ?? labs[0]?.id), [eq, setEq] = useState<string | null>(i?.equipment_id ? String(i.equipment_id) : null), [name, setName] = useState(i?.name ?? '')
  const [how, setHow] = useState<How>(!i ? 'server' : i.conn.kind === 'demo' ? 'demo' : i.conn.kind === 'tcp' ? 'tcp' : i.where)
  const [dialect, setDialect] = useState(i?.dialect ?? ''), [conn, setConn] = useState<Conn>({ ...CONN, ...i?.conn }), [quantities, setQuantities] = useState(i?.quantities ?? [])
  const [more, setMore] = useState(false), [busy, setBusy] = useState(false), [found, setFound] = useState(''), [trouble, setTrouble] = useState('')
  const set = (c: Partial<Conn>) => setConn((o) => ({ ...o, ...c }))
  const serverPorts = useQuery({ queryKey: ['inst-ports'], queryFn: () => api<{ kind: 'serial' | 'usb'; port: string; label: string }[]>('/instruments/ports'), enabled: how === 'server', refetchInterval: 3000 })
  const herePorts = useQuery({ queryKey: ['ports-here'], queryFn: portsHere, enabled: how === 'here' && wire() === 'app', refetchInterval: 3000 })
  const ports: { port: string; label: string; kind?: 'serial' | 'usb' }[] = (how === 'server' ? serverPorts.data : herePorts.data) ?? []
  const d = kinds.data?.dialects.find((x) => x.key === dialect), serial = how === 'here' || (how === 'server' && conn.kind !== 'usb')
  const wired: Conn = { ...conn, kind: how === 'demo' ? 'demo' : how === 'tcp' ? 'tcp' : how === 'here' ? 'serial' : conn.kind === 'usb' ? 'usb' : 'serial' }
  const pick = (k: string) => { setDialect(k); const x = kinds.data?.dialects.find((y) => y.key === k); if (x) { set(x.serial); if (x.family === 'balance') setQuantities([]); else if (!quantities.length) setQuantities([{ name: '', command: '', unit: '' }]) } }
  const got = (k: string, c: Partial<Conn>, said: string) => { pick(k); set(c); setFound(said); setName((n) => n || said.slice(0, 60)) }
  const look = async () => {
    setBusy(true); setFound(''); setTrouble('')
    try {
      if (how === 'here') {
        if (wire() === 'browser' && !(await choosePort())) return
        for (const [n, p] of (kinds.data?.probes ?? []).entries()) {
          const raw = await ask(null, { ...conn, ...p.conn, port: conn.port }, p.send, { wait: 1000 })
          const r = await api<{ ok: boolean; said: string; identity: string }>('/instruments/heard', { json: { probe: n, raw } })
          if (r.ok) return got(p.dialect, p.conn, r.identity || r.said)
        }
        setTrouble(t('inst.notFound'))
      } else {
        const r = await api<{ dialect: string; conn: Conn; identity: string; said: string }>('/instruments/look', { json: { conn: wired } })
        got(r.dialect, r.conn, r.identity || r.said)
      }
    } catch (e) { setTrouble((e as Error).message) } finally { setBusy(false) }
  }
  const save = async () => {
    setBusy(true); setTrouble('')
    try {
      const body = { lab_id: lab, equipment_id: eq ? Number(eq) : null, name, dialect: how === 'demo' ? 'sics' : dialect, where: how === 'here' ? 'here' : 'server', conn: { ...wired, port: how === 'here' ? '' : wired.port }, quantities: how === 'demo' ? [] : quantities.filter((x) => x.name && x.command), active: true }
      const saved = await api<Instrument>(i ? `/instruments/${i.id}` : '/instruments', { method: i ? 'PUT' : 'POST', json: body })
      if (how === 'here' && conn.port) rememberPort(saved.id, String(conn.port))
      onDone()
    } catch (e) { setTrouble((e as Error).message) } finally { setBusy(false) }
  }
  const ready = how === 'demo' || (how === 'tcp' ? !!conn.host && !!conn.port : how === 'here' ? !!wire() && (wire() === 'browser' || !!conn.port) : !!conn.port)
  return (
    <Modal opened onClose={onClose} title={t(i ? 'inst.change' : 'inst.new')} size="lg">
      <Stack>
        <Radio.Group label={t('inst.whereIs')} value={how} onChange={(v) => { setHow(v as How); setFound(''); setTrouble(''); set({ port: '', kind: 'serial' }) }}>
          <Stack gap={8} mt={6}>{(['server', 'here', 'tcp', 'demo'] as const).map((k) => <Radio key={k} value={k} label={t(`inst.hows.${k}`)} description={t(`inst.howsSub.${k}`)} />)}</Stack>
        </Radio.Group>
        {(how === 'server' || (how === 'here' && wire() === 'app')) && <>
          <Select label={t('inst.port')} placeholder={t('links.pick')} value={conn.port ? String(conn.port) : null} data={[...ports, ...(conn.port && !ports.some((p) => p.port === conn.port) ? [{ port: String(conn.port), label: '' }] : [])].map((p) => ({ value: p.port, label: [p.label, p.port].filter((x, n, a) => x && a.indexOf(x) === n).join(' · ') }))}
            onChange={(v) => set({ port: v ?? '', kind: ports.find((p) => p.port === v)?.kind ?? 'serial' })} nothingFoundMessage={t('inst.noPort')} />
          {ports.length === 0 && <Text size="xs" c="dimmed">{t('inst.noPort')}</Text>}
        </>}
        {how === 'here' && !wire() && <Alert color="orange" variant="light">{t('inst.notFromHere')}</Alert>}
        {how === 'tcp' && <Group grow align="flex-start"><TextInput label={t('inst.host')} placeholder="192.168.0.50" value={conn.host} onChange={(e) => set({ host: e.currentTarget.value.trim() })} /><NumberInput label={t('inst.tcpPort')} description={t('inst.tcpHelp')} inputWrapperOrder={['label', 'input', 'description']} value={conn.port === '' ? '' : Number(conn.port)} onChange={(v) => set({ port: v })} min={1} max={65535} allowDecimal={false} /></Group>}
        {how !== 'demo' && <Button variant="light" leftSection={<IconSearch size={16} />} disabled={!ready} loading={busy} onClick={look} style={{ alignSelf: 'flex-start' }}>{t('inst.look')}</Button>}
        {found && <Alert color="teal" variant="light" icon={<IconPlugConnected size={18} />}>{t('inst.found', { what: found })}</Alert>}
        {trouble && <Alert color="orange" variant="light">{trouble}</Alert>}
        {how !== 'demo' && <div><Select label={t('inst.kind')} placeholder={t('links.pick')} value={dialect || null} allowDeselect={false} data={(kinds.data?.dialects ?? []).map((x) => ({ value: x.key, label: x.label }))} onChange={(v) => v && pick(v)} />{d?.help && <Text size="xs" c="dimmed" mt={4}>{d.help}</Text>}</div>}
        {how !== 'demo' && d && d.family !== 'balance' && <div>
          <Text size="sm" fw={500}>{t('inst.quantities')}</Text><Text size="xs" c="dimmed" mb={6}>{t(d.family === 'modbus' ? 'inst.modbusHelp' : 'inst.quantitiesHelp')}</Text>
          <Stack gap={6}>
            {quantities.map((x, n) => { const put = (c: object) => setQuantities(quantities.map((y, m) => (m === n ? { ...y, ...c } : y))); return (
              <Group key={n} gap={6} wrap="nowrap"><TextInput aria-label={t('inst.quantity')} placeholder={t('inst.quantity')} value={x.name} onChange={(e) => put({ name: e.currentTarget.value })} style={{ flex: 2 }} /><TextInput aria-label={t('inst.command')} placeholder={d.family === 'modbus' ? 'holding 100 float32' : 'FETC?'} value={x.command} onChange={(e) => put({ command: e.currentTarget.value })} style={{ flex: 2 }} /><TextInput aria-label={t('inst.unit')} placeholder={t('inst.unit')} value={x.unit} onChange={(e) => put({ unit: e.currentTarget.value })} w={80} />
                <ActionIcon variant="subtle" color="gray" aria-label={t('common.delete')} onClick={() => setQuantities(quantities.filter((_, m) => m !== n))}><IconTrash size={16} /></ActionIcon></Group>) })}
            <Group gap="xs"><Button size="xs" variant="subtle" leftSection={<IconPlus size={14} />} onClick={() => setQuantities([...quantities, { name: '', command: '', unit: '' }])}>{t('common.add')}</Button>
              {d.family === 'meter' && <Menu><Menu.Target><Button size="xs" variant="subtle">{t('inst.ready')}</Button></Menu.Target><Menu.Dropdown>{kinds.data?.presets.map((p) => <Menu.Item key={p.label} onClick={() => setQuantities([...quantities.filter((x) => x.command), { name: p.name, command: p.command, unit: p.unit }])}>{p.label}</Menu.Item>)}</Menu.Dropdown></Menu>}</Group>
          </Stack>
        </div>}
        {serial && d && <div><Button size="xs" variant="subtle" onClick={() => setMore(!more)}>{t('inst.serial')}: {conn.baud} · {conn.bits}{conn.parity}{conn.stop}</Button>
          <Collapse expanded={more}><SimpleGrid cols={{ base: 2, sm: 5 }} mt={6}>
            <Select label={t('inst.baud')} allowDeselect={false} value={String(conn.baud)} data={[...new Set(['300', '600', '1200', '2400', '4800', '9600', '19200', '38400', '57600', '115200', String(conn.baud)])]} onChange={(v) => set({ baud: Number(v) })} />
            <Select label={t('inst.bits')} allowDeselect={false} value={String(conn.bits)} data={['7', '8']} onChange={(v) => set({ bits: Number(v) as 7 | 8 })} />
            <Select label={t('inst.parity')} allowDeselect={false} value={conn.parity} data={(['N', 'E', 'O', 'M', 'S'] as const).map((k) => ({ value: k, label: t(`inst.parities.${k}`) }))} onChange={(v) => set({ parity: v ?? 'N' })} />
            <Select label={t('inst.stop')} allowDeselect={false} value={String(conn.stop)} data={['1', '2']} onChange={(v) => set({ stop: Number(v) as 1 | 2 })} />
            <Select label={t('inst.flow')} allowDeselect={false} value={conn.flow} data={(['none', 'hw', 'sw'] as const).map((k) => ({ value: k, label: t(`inst.flows.${k}`) }))} onChange={(v) => set({ flow: (v ?? 'none') as Conn['flow'] })} />
          </SimpleGrid></Collapse></div>}
        {d?.family === 'modbus' && <NumberInput label={t('inst.modbusUnit')} min={0} max={255} value={conn.unit} onChange={(v) => set({ unit: Number(v) })} />}
        <Group grow align="flex-start">
          <TextInput label={t('inst.name')} placeholder={t('inst.namePlaceholder')} value={name} onChange={(e) => setName(e.currentTarget.value)} />
          {labs.length > 1 && <Select label={t('inst.lab')} allowDeselect={false} value={String(lab)} data={labs.map((l) => ({ value: String(l.id), label: l.name }))} onChange={(v) => { setLab(Number(v)); setEq(null) }} />}
        </Group>
        <Select label={t('inst.equipment')} description={t('inst.equipmentHelp')} clearable searchable value={eq} onChange={setEq} data={(equipment.data ?? []).filter((e) => e.lab_id === lab).map((e) => ({ value: String(e.id), label: e.name }))} />
        <Button onClick={save} loading={busy} disabled={!name.trim() || (how !== 'demo' && (!dialect || !ready))}>{t('common.save')}</Button>
      </Stack>
    </Modal>
  )
}
