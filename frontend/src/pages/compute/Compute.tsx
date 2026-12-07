import {
  ActionIcon,
  Alert,
  Anchor,
  Badge,
  Breadcrumbs,
  Button,
  Card,
  Code,
  CopyButton,
  Group,
  Modal,
  NumberInput,
  Paper,
  Progress,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Table,
  Tabs,
  Text,
  Textarea,
  TextInput,
  Title,
} from '@mantine/core'
import { DateTimePicker } from '@mantine/dates'
import { useElementSize } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconChevronLeft, IconChevronRight, IconCopy, IconCpu, IconDownload, IconPlus, IconServer2, IconTrash, IconWorld } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, qs } from '../../api'
import { useAuth } from '../../auth'
import { useLabs } from '../../components/common'
import i18n from '../../i18n'

interface Resource {
  id: number
  lab_id: number
  lab_code: string
  name: string
  kind: 'cluster' | 'server' | 'workstation' | 'gpu' | 'cloud' | 'external'
  hostname: string
  scheduler: 'slurm' | 'pbs' | 'sge' | 'lsf' | 'none'
  cores: number | null
  gpus: number | null
  gpu_model: string
  memory_gb: number | null
  monthly_core_hours: number | null
  allocation_ends: string | null
  equipment_id: number | null
  description: string
  active: boolean
  last_ingest_at: string | null
  has_token: boolean
  can_manage: boolean
  month: { core_hours: number; gpu_hours: number; jobs: number }
  me: { core_hours: number; gpu_hours: number; quota_core_hours: number | null; quota_gpu_hours: number | null; remote_username: string | null }
  token: string | null
}
interface Usage {
  month: string
  rows: { key: string; name: string; user_id: number | null; core_hours: number; gpu_hours: number; jobs: number; quota_core_hours: number | null }[]
  total_core_hours: number
  total_gpu_hours: number
  allocation: number | null
  history: { month: string; core_hours: number; gpu_hours: number }[]
}
interface Job {
  id: number
  job_id: string | null
  name: string
  account: string
  user: { id: number; name: string } | null
  remote_user: string
  start: string
  end: string
  cores: number
  gpus: number
  core_hours: number
  gpu_hours: number
  state: string
  source: 'manual' | 'auto'
  note: string
}

const KIND_ICON = { cluster: IconServer2, server: IconServer2, workstation: IconCpu, gpu: IconCpu, cloud: IconWorld, external: IconWorld }
const h = (n: number) => n.toLocaleString(i18n.language, { maximumFractionDigits: n < 10 ? 1 : 0 })

function Meter({ used, total, label }: { used: number; total: number | null; label: string }) {
  const { t } = useTranslation()
  const pct = total ? (used / total) * 100 : null
  return (
    <div>
      <Group justify="space-between" gap={4}>
        <Text size="xs" c="dimmed">{label}</Text>
        <Text size="xs" fw={600} style={{ fontVariantNumeric: 'tabular-nums' }}>
          {h(used)} {total ? `/ ${h(total)}` : ''} {t('compute.coreHoursShort')}
        </Text>
      </Group>
      {pct !== null && <Progress value={Math.min(100, pct)} color={pct >= 100 ? 'red' : pct >= 80 ? 'orange' : 'blue'} size="sm" mt={2} aria-label={`${Math.round(pct)}%`} />}
    </div>
  )
}

// ================================================================ list

export default function Compute() {
  const { t } = useTranslation()
  const labs = useLabs()
  const staff = (labs.data ?? []).filter((l) => l.my_role === 'head' || l.my_role === 'technician')
  const list = useQuery({ queryKey: ['compute'], queryFn: () => api<Resource[]>('/compute/resources') })
  const [editing, setEditing] = useState<Resource | 'new' | null>(null)
  const [logging, setLogging] = useState<Resource | null>(null)
  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <div>
          <Title order={2}>{t('compute.title')}</Title>
          <Text c="dimmed" size="sm">{t('compute.subtitle')}</Text>
        </div>
        {staff.length > 0 && <Button leftSection={<IconPlus size={16} />} onClick={() => setEditing('new')}>{t('compute.new')}</Button>}
      </Group>
      {list.data?.length === 0 && <Alert color="gray" variant="light">{t('compute.empty')}</Alert>}
      <SimpleGrid cols={{ base: 1, md: 2, xl: 3 }}>
        {list.data?.map((r) => {
          const Icon = KIND_ICON[r.kind]
          return (
            <Card key={r.id} withBorder padding="md">
              <Group justify="space-between" wrap="nowrap" align="flex-start">
                <Group gap="sm" wrap="nowrap">
                  <Icon size={28} stroke={1.5} />
                  <div>
                    <Anchor component={Link} to={`/compute/${r.id}`} fw={700} size="lg" c="var(--mantine-color-text)">{r.name}</Anchor>
                    <Text size="xs" c="dimmed">
                      {[t(`compute.kinds.${r.kind}`), r.cores && `${r.cores} ${t('compute.cores')}`, r.gpus && `${r.gpus}× ${r.gpu_model || 'GPU'}`, r.memory_gb && `${r.memory_gb} GB`].filter(Boolean).join(' · ')}
                    </Text>
                  </div>
                </Group>
                <Badge variant="light">{r.lab_code}</Badge>
              </Group>
              <Stack gap="xs" mt="md">
                <Meter used={r.me.core_hours} total={r.me.quota_core_hours} label={t('compute.myMonth')} />
                <Meter used={r.month.core_hours} total={r.monthly_core_hours} label={t('compute.groupMonth')} />
                {r.month.gpu_hours > 0 && <Text size="xs" c="dimmed">{t('compute.gpuHours', { n: h(r.month.gpu_hours) })}</Text>}
              </Stack>
              <Group justify="space-between" mt="md">
                <Text size="xs" c="dimmed">
                  {r.last_ingest_at ? t('compute.lastImport', { date: dayjs(r.last_ingest_at).format('DD/MM HH:mm') }) : r.scheduler === 'none' ? t('compute.manualOnly') : t('compute.noImport')}
                </Text>
                <Group gap={6}>
                  <Button size="xs" variant="light" onClick={() => setLogging(r)}>{t('compute.logUsage')}</Button>
                  <Button size="xs" variant="default" component={Link} to={`/compute/${r.id}`}>{t('compute.details')}</Button>
                </Group>
              </Group>
            </Card>
          )
        })}
      </SimpleGrid>
      <ResourceForm opened={editing !== null} existing={editing === 'new' ? undefined : editing ?? undefined} onClose={() => setEditing(null)} />
      <LogModal r={logging} onClose={() => setLogging(null)} />
    </Stack>
  )
}

// ================================================================ one resource

export function ResourcePage() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const { user } = useAuth()
  const id = Number(useParams().resourceId)
  const [month, setMonth] = useState(() => dayjs().format('YYYY-MM'))
  const [by, setBy] = useState<'user' | 'account'>('user')
  const [logOpen, setLogOpen] = useState(false)
  const [editOpen, setEditOpen] = useState(false)
  const res = useQuery({ queryKey: ['compute'], queryFn: () => api<Resource[]>('/compute/resources?include_inactive=true') })
  const r = res.data?.find((x) => x.id === id)
  const usage = useQuery({ queryKey: ['compute-usage', id, month, by], queryFn: () => api<Usage>('/compute/usage' + qs({ resource_id: id, month, by })) })
  const jobs = useQuery({ queryKey: ['compute-jobs', id, month], queryFn: () => api<Job[]>('/compute/jobs' + qs({ resource_id: id, month })) })
  if (!r) return null
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['compute'] })
    qc.invalidateQueries({ queryKey: ['compute-usage', id] })
    qc.invalidateQueries({ queryKey: ['compute-jobs', id] })
  }
  const shift = (n: number) => setMonth((m) => dayjs(`${m}-01`).add(n, 'month').format('YYYY-MM'))
  const u = usage.data
  return (
    <Stack gap="lg">
      <Breadcrumbs>
        <Anchor component={Link} to="/compute" size="sm">{t('compute.title')}</Anchor>
        <Text size="sm">{r.name}</Text>
      </Breadcrumbs>
      <Group justify="space-between" align="flex-start">
        <div>
          <Title order={2}>{r.name}</Title>
          <Text size="sm" c="dimmed">
            {[r.lab_code, t(`compute.kinds.${r.kind}`), r.hostname, r.scheduler !== 'none' && r.scheduler.toUpperCase(), r.cores && `${r.cores} ${t('compute.cores')}`, r.gpus && `${r.gpus}× ${r.gpu_model || 'GPU'}`].filter(Boolean).join(' · ')}
          </Text>
          {r.description && <Text size="sm" mt={4}>{r.description}</Text>}
        </div>
        <Group>
          <Button variant="light" onClick={() => setLogOpen(true)}>{t('compute.logUsage')}</Button>
          {r.can_manage && <Button variant="default" onClick={() => setEditOpen(true)}>{t('common.edit')}</Button>}
        </Group>
      </Group>

      <Group justify="space-between">
        <Group gap={4}>
          <ActionIcon variant="default" onClick={() => shift(-1)} aria-label="prev"><IconChevronLeft size={16} /></ActionIcon>
          <Text fw={600} w={140} ta="center" tt="capitalize">{dayjs(`${month}-01`).format('MMMM YYYY')}</Text>
          <ActionIcon variant="default" onClick={() => shift(1)} disabled={month >= dayjs().format('YYYY-MM')} aria-label="next"><IconChevronRight size={16} /></ActionIcon>
        </Group>
        <Group>
          <SegmentedControl size="xs" value={by} onChange={(v) => setBy(v as typeof by)} data={[{ value: 'user', label: t('compute.byPerson') }, { value: 'account', label: t('compute.byAccount') }]} />
          <Button size="xs" variant="default" component="a" href={`/api/compute/usage.csv?resource_id=${id}&month=${month}`} leftSection={<IconDownload size={14} />}>CSV</Button>
        </Group>
      </Group>

      {u && (
        <SimpleGrid cols={{ base: 1, md: 2 }}>
          <Paper withBorder p="md">
            <Group justify="space-between" mb="xs">
              <Text fw={600}>{t('compute.total')}</Text>
              <Text fw={700} style={{ fontVariantNumeric: 'tabular-nums' }}>{h(u.total_core_hours)} {t('compute.coreHoursShort')}{u.total_gpu_hours > 0 && ` · ${h(u.total_gpu_hours)} GPU-h`}</Text>
            </Group>
            {u.allocation && <Meter used={u.total_core_hours} total={u.allocation} label={t('compute.allocation')} />}
            <Table mt="sm" fz="sm" verticalSpacing={6}>
              <Table.Tbody>
                {u.rows.map((x) => (
                  <Table.Tr key={x.key}>
                    <Table.Td w="40%"><Text size="sm" fw={x.user_id === user?.id ? 700 : 400}>{x.name}</Text><Text size="xs" c="dimmed">{t('compute.jobsN', { count: x.jobs })}</Text></Table.Td>
                    <Table.Td>
                      {x.quota_core_hours ? <Meter used={x.core_hours} total={x.quota_core_hours} label={t('compute.quota')} /> : (
                        <Text size="sm" ta="right" style={{ fontVariantNumeric: 'tabular-nums' }}>{h(x.core_hours)} {t('compute.coreHoursShort')}{x.gpu_hours > 0 && ` · ${h(x.gpu_hours)} GPU-h`}</Text>
                      )}
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
            {u.rows.length === 0 && <Text size="sm" c="dimmed">{t('compute.noUsage')}</Text>}
          </Paper>
          <Paper withBorder p="md">
            <Text fw={600} mb="xs">{t('compute.last12')}</Text>
            <MonthBars data={u.history} current={month} onPick={setMonth} />
          </Paper>
        </SimpleGrid>
      )}

      <section>
        <Title order={4} mb="xs">{t('compute.jobs')}</Title>
        <Table.ScrollContainer minWidth={760}>
          <Table fz="sm" verticalSpacing={4} striped>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('compute.job')}</Table.Th>
                <Table.Th>{t('compute.who')}</Table.Th>
                <Table.Th>{t('compute.when')}</Table.Th>
                <Table.Th ta="right">{t('compute.cores')}</Table.Th>
                <Table.Th ta="right">{t('compute.coreHoursShort')}</Table.Th>
                <Table.Th>{t('compute.state')}</Table.Th>
                <Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {jobs.data?.slice(0, 300).map((j) => (
                <Table.Tr key={j.id}>
                  <Table.Td>
                    <Text size="sm" fw={500}>{j.name || '—'}</Text>
                    <Text size="xs" c="dimmed" ff="monospace">{j.job_id ? `#${j.job_id}` : t('compute.typed')}{j.account && ` · ${j.account}`}{j.note && ` · ${j.note}`}</Text>
                  </Table.Td>
                  <Table.Td>{j.user?.name ?? <Text span c="orange" size="sm">{j.remote_user} (?)</Text>}</Table.Td>
                  <Table.Td style={{ whiteSpace: 'nowrap' }}>{dayjs(j.start).format('DD/MM HH:mm')} → {dayjs(j.end).format(dayjs(j.end).isSame(j.start, 'day') ? 'HH:mm' : 'DD/MM HH:mm')}</Table.Td>
                  <Table.Td ta="right">{j.cores}{j.gpus > 0 && ` + ${j.gpus} GPU`}</Table.Td>
                  <Table.Td ta="right" style={{ fontVariantNumeric: 'tabular-nums' }}>{h(j.core_hours)}</Table.Td>
                  <Table.Td><Badge size="xs" variant="light" color={j.state === 'COMPLETED' ? 'green' : j.state === 'FAILED' ? 'red' : 'gray'}>{j.state}</Badge></Table.Td>
                  <Table.Td>
                    {((j.source === 'manual' && j.user?.id === user?.id) || r.can_manage) && (
                      <ActionIcon size="sm" variant="subtle" color="gray" aria-label={t('labs.remove')} onClick={() => api(`/compute/jobs/${j.id}`, { method: 'DELETE' }).then(refresh)}>
                        <IconTrash size={14} />
                      </ActionIcon>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
        {jobs.data?.length === 0 && <Text size="sm" c="dimmed">{t('compute.noJobs')}</Text>}
      </section>

      <MyLogin r={r} onDone={refresh} />
      {r.can_manage && <Admin r={r} onChanged={refresh} />}
      <LogModal r={logOpen ? r : null} onClose={() => setLogOpen(false)} onDone={refresh} />
      <ResourceForm opened={editOpen} existing={r} onClose={() => setEditOpen(false)} />
    </Stack>
  )
}

/** 12 months of core-hours: one series, thin rounded bars, hover value, the picked month highlighted. */
function MonthBars({ data, current, onPick }: { data: Usage['history']; current: string; onPick: (m: string) => void }) {
  const { t } = useTranslation()
  const { ref, width } = useElementSize()
  const [hover, setHover] = useState<number | null>(null)
  const H = 180
  const pad = { l: 44, r: 8, t: 10, b: 22 }
  const w = Math.max(width, 260)
  const max = Math.max(1, ...data.map((d) => d.core_hours))
  const step = 10 ** Math.floor(Math.log10(max))
  const top = Math.ceil(max / step) * step
  const bw = (w - pad.l - pad.r) / data.length
  const Y = (v: number) => pad.t + (1 - v / top) * (H - pad.t - pad.b)
  return (
    <div ref={ref} style={{ position: 'relative' }}>
      <svg width={w} height={H} role="img" aria-label={t('compute.last12')}>
        {[0, top / 2, top].map((v) => (
          <g key={v}>
            <line x1={pad.l} x2={w - pad.r} y1={Y(v)} y2={Y(v)} stroke="var(--mantine-color-default-border)" strokeWidth={1} />
            <text x={pad.l - 6} y={Y(v)} dy="0.32em" textAnchor="end" fontSize={11} fill="var(--mantine-color-dimmed)">{h(v)}</text>
          </g>
        ))}
        {data.map((d, i) => {
          const x = pad.l + i * bw + bw * 0.2
          const bh = Y(0) - Y(d.core_hours)
          const sel = d.month === current
          return (
            <g key={d.month} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onClick={() => onPick(d.month)} style={{ cursor: 'pointer' }}>
              <rect x={pad.l + i * bw} y={pad.t} width={bw} height={H - pad.t - pad.b} fill="transparent" />
              {d.core_hours > 0 && (
                <path d={`M${x},${Y(0)} V${Y(d.core_hours) + Math.min(4, bh)} q0,-${Math.min(4, bh)} ${Math.min(4, bh)},-${Math.min(4, bh)} H${x + bw * 0.6 - Math.min(4, bh)} q${Math.min(4, bh)},0 ${Math.min(4, bh)},${Math.min(4, bh)} V${Y(0)} Z`}
                  fill={sel ? 'var(--mantine-primary-color-filled)' : 'var(--mantine-primary-color-light-color)'} opacity={sel || hover === i ? 1 : 0.55} />
              )}
              <text x={pad.l + i * bw + bw / 2} y={H - 6} textAnchor="middle" fontSize={10} fill="var(--mantine-color-dimmed)">{dayjs(`${d.month}-01`).format('MMM')}</text>
            </g>
          )
        })}
      </svg>
      {hover !== null && (
        <div className="chart-tooltip" style={{ left: Math.min(pad.l + hover * bw, w - 150), top: 0 }}>
          <div className="chart-tooltip-time">{dayjs(`${data[hover].month}-01`).format('MMMM YYYY')}</div>
          <div><b>{h(data[hover].core_hours)}</b> {t('compute.coreHoursShort')}{data[hover].gpu_hours > 0 && ` · ${h(data[hover].gpu_hours)} GPU-h`}</div>
        </div>
      )}
    </div>
  )
}

function MyLogin({ r, onDone }: { r: Resource; onDone: () => void }) {
  const { t } = useTranslation()
  const [login, setLogin] = useState('')
  if (r.scheduler === 'none') return null
  return (
    <Paper withBorder p="md">
      <Group justify="space-between" align="flex-end">
        <div>
          <Text fw={600}>{t('compute.myLogin')}</Text>
          <Text size="sm" c="dimmed">{r.me.remote_username ? t('compute.linkedAs', { login: r.me.remote_username }) : t('compute.linkHelp')}</Text>
        </div>
        <Group align="flex-end">
          <TextInput placeholder={t('compute.loginPlaceholder')} value={login} onChange={(e) => setLogin(e.currentTarget.value.trim())} />
          <Button variant="light" disabled={!login} onClick={async () => {
            try {
              await api(`/compute/resources/${r.id}/accounts`, { json: { remote_username: login } })
              setLogin('')
              onDone()
            } catch (e) {
              notifications.show({ color: 'red', message: (e as Error).message })
            }
          }}>{t('compute.link')}</Button>
        </Group>
      </Group>
    </Paper>
  )
}

// ================================================================ staff: import key, logins, quotas

function Admin({ r, onChanged }: { r: Resource; onChanged: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [token, setToken] = useState<string | null>(null)
  const accounts = useQuery({ queryKey: ['compute-accounts', r.id], queryFn: () => api<{ id: number; remote_username: string; user: { id: number; name: string } }[]>(`/compute/resources/${r.id}/accounts`) })
  const quotas = useQuery({ queryKey: ['compute-quotas', r.id], queryFn: () => api<{ user: { id: number; name: string }; core_hours: number | null; gpu_hours: number | null }[]>(`/compute/resources/${r.id}/quotas`) })
  const users = useQuery({ queryKey: ['users'], queryFn: () => api<{ id: number; username: string; full_name: string }[]>('/users') })
  const [qUser, setQUser] = useState<string | null>(null)
  const [qHours, setQHours] = useState<number | ''>('')
  const [aUser, setAUser] = useState<string | null>(null)
  const [aLogin, setALogin] = useState('')
  const origin = window.location.origin
  const script = `#!/bin/sh
# Envia ao Quanta os jobs terminados nos últimos 2 dias (rode de hora em hora pelo cron):
#   0 * * * *  /usr/local/bin/quanta-sacct.sh
sacct -a -X -P -n -S now-2days -E now \\
  --format=JobID,User,JobName,Account,Start,End,AllocCPUS,AllocTRES,State \\
| curl -sS --fail --data-binary @- -H "Content-Type: text/plain" \\
  -H "Authorization: Bearer ${token ?? 'SUA_CHAVE'}" \\
  ${origin}/api/compute/ingest/sacct`
  const userOpts = (users.data ?? []).map((u) => ({ value: String(u.id), label: u.full_name || u.username }))
  const reloadQ = () => qc.invalidateQueries({ queryKey: ['compute-quotas', r.id] })
  return (
    <Paper withBorder p="md">
      <Title order={4} mb="sm">{t('compute.admin')}</Title>
      <Tabs defaultValue={r.scheduler === 'none' ? 'quotas' : 'import'}>
        <Tabs.List>
          {r.scheduler !== 'none' && <Tabs.Tab value="import">{t('compute.autoImport')}</Tabs.Tab>}
          {r.scheduler !== 'none' && <Tabs.Tab value="logins">{t('compute.logins')}</Tabs.Tab>}
          <Tabs.Tab value="quotas">{t('compute.quotas')}</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="import" pt="md">
          <Stack>
            <Text size="sm">{t('compute.importHelp')}</Text>
            {r.scheduler !== 'slurm' && <Alert color="gray" variant="light">{t('compute.otherSchedulers')}</Alert>}
            {token ? (
              <Alert color="yellow" variant="light">{t('maintenance.tokenHelp')}</Alert>
            ) : (
              <Button variant="light" w="fit-content" onClick={async () => {
                if (r.has_token && !confirm(t('compute.confirmNewKey'))) return
                const out = await api<Resource>(`/compute/resources/${r.id}/token`, { method: 'POST' })
                setToken(out.token)
                onChanged()
              }}>{r.has_token ? t('compute.newKey') : t('compute.createKey')}</Button>
            )}
            <Group gap="xs" align="flex-start" wrap="nowrap">
              <Code block style={{ flex: 1 }}>{script}</Code>
              <CopyButton value={script}>{({ copied, copy }) => <ActionIcon variant="default" onClick={copy} color={copied ? 'green' : undefined} aria-label="copy"><IconCopy size={14} /></ActionIcon>}</CopyButton>
            </Group>
          </Stack>
        </Tabs.Panel>
        <Tabs.Panel value="logins" pt="md">
          <Stack gap="xs">
            {accounts.data?.map((a) => (
              <Group key={a.id} justify="space-between">
                <Text size="sm"><Code>{a.remote_username}</Code> → {a.user.name}</Text>
                <Anchor size="xs" c="red" onClick={() => api(`/compute/accounts/${a.id}`, { method: 'DELETE' }).then(() => accounts.refetch())}>{t('labs.remove')}</Anchor>
              </Group>
            ))}
            <Group align="flex-end">
              <TextInput label={t('compute.clusterLogin')} value={aLogin} onChange={(e) => setALogin(e.currentTarget.value.trim())} />
              <Select label={t('compute.person')} searchable data={userOpts} value={aUser} onChange={setAUser} />
              <Button disabled={!aLogin || !aUser} onClick={async () => {
                await api(`/compute/resources/${r.id}/accounts`, { json: { remote_username: aLogin, user_id: Number(aUser) } })
                setALogin('')
                accounts.refetch()
                onChanged()
              }}>{t('compute.link')}</Button>
            </Group>
          </Stack>
        </Tabs.Panel>
        <Tabs.Panel value="quotas" pt="md">
          <Stack gap="xs">
            <Text size="sm" c="dimmed">{t('compute.quotaHelp')}</Text>
            {quotas.data?.map((q) => (
              <Group key={q.user.id} justify="space-between">
                <Text size="sm">{q.user.name}: <b>{q.core_hours !== null ? h(q.core_hours) : '—'}</b> {t('compute.coreHoursMonth')}</Text>
                <Anchor size="xs" c="red" onClick={() => api(`/compute/resources/${r.id}/quotas`, { method: 'PUT', json: { user_id: q.user.id, core_hours: null, gpu_hours: null } }).then(reloadQ)}>{t('labs.remove')}</Anchor>
              </Group>
            ))}
            <Group align="flex-end">
              <Select label={t('compute.person')} searchable data={userOpts} value={qUser} onChange={setQUser} />
              <NumberInput label={t('compute.coreHoursMonth')} value={qHours} onChange={(v) => setQHours(v === '' ? '' : Number(v))} min={0} thousandSeparator="." decimalSeparator="," />
              <Button disabled={!qUser || qHours === ''} onClick={async () => {
                await api(`/compute/resources/${r.id}/quotas`, { method: 'PUT', json: { user_id: Number(qUser), core_hours: qHours } })
                setQHours('')
                reloadQ()
                onChanged()
              }}>{t('common.save')}</Button>
            </Group>
          </Stack>
        </Tabs.Panel>
      </Tabs>
    </Paper>
  )
}

// ================================================================ typing usage in

function LogModal({ r, onClose, onDone }: { r: Resource | null; onClose: () => void; onDone?: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [mode, setMode] = useState<'duration' | 'interval'>('duration')
  const [v, setV] = useState({ name: '', cores: 1 as number | '', gpus: 0 as number | '', days: 0 as number | '', hours: 1 as number | '', start: null as string | null, end: null as string | null, account: '', note: '' })
  useEffect(() => { if (r) setV({ name: '', cores: r.cores && r.cores <= 64 ? r.cores : 1, gpus: 0, days: 0, hours: 1, start: null, end: null, account: '', note: '' }) }, [r])
  if (!r) return null
  const totalH = mode === 'duration' ? Number(v.days || 0) * 24 + Number(v.hours || 0) : v.start && v.end ? dayjs(v.end).diff(dayjs(v.start), 'minute') / 60 : 0
  const save = async () => {
    try {
      const body = mode === 'duration'
        ? { name: v.name, cores: v.cores, gpus: v.gpus || 0, hours: totalH, account: v.account, note: v.note }
        : { name: v.name, cores: v.cores, gpus: v.gpus || 0, start: dayjs(v.start).toISOString(), end: dayjs(v.end).toISOString(), account: v.account, note: v.note }
      await api(`/compute/resources/${r.id}/jobs`, { json: body })
      notifications.show({ color: 'green', message: t('compute.logged', { n: h(Number(v.cores) * totalH) }) })
      qc.invalidateQueries({ queryKey: ['compute'] })
      onDone?.()
      onClose()
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  return (
    <Modal opened onClose={onClose} title={`${t('compute.logUsage')} · ${r.name}`}>
      <Stack>
        <Text size="sm" c="dimmed">{t('compute.logHelp')}</Text>
        <TextInput label={t('compute.whatRan')} placeholder="relaxação Fe3O4 (QE), MC Ising 3D L=64…" value={v.name} onChange={(e) => setV({ ...v, name: e.currentTarget.value })} data-autofocus />
        <Group grow>
          <NumberInput label={t('compute.cores')} value={v.cores} onChange={(x) => setV({ ...v, cores: x === '' ? '' : Number(x) })} min={1} />
          <NumberInput label="GPUs" value={v.gpus} onChange={(x) => setV({ ...v, gpus: x === '' ? '' : Number(x) })} min={0} />
        </Group>
        <SegmentedControl value={mode} onChange={(m) => setMode(m as typeof mode)} data={[{ value: 'duration', label: t('compute.duration') }, { value: 'interval', label: t('compute.interval') }]} />
        {mode === 'duration' ? (
          <Group grow>
            <NumberInput label={t('compute.days')} value={v.days} onChange={(x) => setV({ ...v, days: x === '' ? '' : Number(x) })} min={0} />
            <NumberInput label={t('compute.hours')} value={v.hours} onChange={(x) => setV({ ...v, hours: x === '' ? '' : Number(x) })} min={0} decimalScale={2} />
          </Group>
        ) : (
          <Group grow>
            <DateTimePicker label={t('compute.start')} value={v.start} onChange={(x) => setV({ ...v, start: x })} valueFormat="DD/MM/YYYY HH:mm" />
            <DateTimePicker label={t('compute.end')} value={v.end} onChange={(x) => setV({ ...v, end: x })} valueFormat="DD/MM/YYYY HH:mm" />
          </Group>
        )}
        <TextInput label={t('compute.account')} placeholder={t('compute.accountPlaceholder')} value={v.account} onChange={(e) => setV({ ...v, account: e.currentTarget.value })} />
        <Textarea label={t('inventory.note')} value={v.note} onChange={(e) => setV({ ...v, note: e.currentTarget.value })} autosize />
        <Text size="sm">{t('compute.equals', { n: h(Number(v.cores || 0) * totalH) })}{Number(v.gpus) > 0 && ` · ${h(Number(v.gpus) * totalH)} GPU-h`}</Text>
        <Button onClick={save} disabled={!v.cores || totalH <= 0}>{t('common.save')}</Button>
      </Stack>
    </Modal>
  )
}

function ResourceForm({ opened, existing, onClose }: { opened: boolean; existing?: Resource; onClose: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const labs = useLabs()
  const staff = (labs.data ?? []).filter((l) => l.my_role === 'head' || l.my_role === 'technician')
  const blank = { lab_id: null as number | null, name: '', kind: 'cluster', hostname: '', scheduler: 'slurm', cores: null as number | null, gpus: null as number | null, gpu_model: '', memory_gb: null as number | null, monthly_core_hours: null as number | null, allocation_ends: null as string | null, equipment_id: null as number | null, description: '', active: true }
  const [v, setV] = useState(blank)
  useEffect(() => {
    if (!opened) return
    setV(existing ? { ...blank, ...existing } : { ...blank, lab_id: staff[0]?.id ?? null })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened])
  const set = (k: keyof typeof blank, x: unknown) => setV((o) => ({ ...o, [k]: x }))
  const num = (k: 'cores' | 'gpus' | 'memory_gb' | 'monthly_core_hours', label: string) => (
    <NumberInput label={label} value={v[k] ?? ''} onChange={(x) => set(k, x === '' ? null : Number(x))} min={0} />
  )
  const save = async () => {
    try {
      const body = { ...v, allocation_ends: v.allocation_ends ? dayjs(v.allocation_ends).toISOString() : null }
      const out = existing ? await api<Resource>(`/compute/resources/${existing.id}`, { method: 'PUT', json: body }) : await api<Resource>('/compute/resources', { json: body })
      qc.invalidateQueries({ queryKey: ['compute'] })
      onClose()
      if (!existing) navigate(`/compute/${out.id}`)
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  return (
    <Modal opened={opened} onClose={onClose} title={existing ? t('common.edit') : t('compute.new')} size="lg">
      <Stack>
        <SegmentedControl value={v.kind} onChange={(k) => setV((o) => ({ ...o, kind: k, scheduler: k === 'workstation' || k === 'external' ? 'none' : o.scheduler }))}
          data={(['cluster', 'server', 'workstation', 'gpu', 'cloud', 'external'] as const).map((k) => ({ value: k, label: t(`compute.kinds.${k}`) }))} />
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <TextInput label={t('common.name')} required placeholder="Cluster Dirac, SDumont (proj. X), Workstation do grupo" value={v.name} onChange={(e) => set('name', e.currentTarget.value)} />
          <Select label={t('equipment.lab')} data={staff.map((l) => ({ value: String(l.id), label: `${l.code} · ${l.name}` }))} value={v.lab_id ? String(v.lab_id) : null} onChange={(x) => set('lab_id', Number(x))} disabled={!!existing} allowDeselect={false} />
          <TextInput label={t('compute.hostname')} placeholder="dirac.fis.ufx.br" value={v.hostname} onChange={(e) => set('hostname', e.currentTarget.value)} />
          <Select label={t('compute.scheduler')} data={[{ value: 'slurm', label: 'Slurm' }, { value: 'pbs', label: 'PBS / Torque' }, { value: 'sge', label: 'SGE' }, { value: 'lsf', label: 'LSF' }, { value: 'none', label: t('compute.noScheduler') }]} value={v.scheduler} onChange={(x) => set('scheduler', x)} allowDeselect={false} />
          {num('cores', t('compute.cores'))}
          {num('gpus', 'GPUs')}
          <TextInput label={t('compute.gpuModel')} placeholder="A100 80GB, RTX 4090" value={v.gpu_model} onChange={(e) => set('gpu_model', e.currentTarget.value)} />
          {num('memory_gb', t('compute.memory'))}
          {num('monthly_core_hours', t('compute.monthlyAllocation'))}
          {v.kind === 'external' && <DateTimePicker label={t('compute.allocationEnds')} value={v.allocation_ends} onChange={(x) => set('allocation_ends', x)} clearable valueFormat="DD/MM/YYYY" />}
        </SimpleGrid>
        <Textarea label={t('common.description')} value={v.description} onChange={(e) => set('description', e.currentTarget.value)} autosize minRows={2} />
        {existing && <Switch label={t('compute.active')} checked={v.active} onChange={(e) => set('active', e.currentTarget.checked)} />}
        <Button onClick={save} disabled={!v.name || !v.lab_id}>{t('common.save')}</Button>
      </Stack>
    </Modal>
  )
}
