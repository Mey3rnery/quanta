import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Group,
  Menu,
  Modal,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Tabs,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core'
import { DateTimePicker } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { IconClockExclamation, IconDots, IconPencilPlus, IconTrendingDown, IconTrendingUp } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useEffect, useState } from 'react'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import { api, type Sensor } from '../api'
import { SensorStateBadge, TokenModal } from '../pages/maintenance/parts'
import SensorChart, { fmtNum, type Reading } from './SensorChart'

const MONO = { input: { fontFamily: 'var(--mantine-font-family-monospace)' } }

/** "2,5e-6" / "1.2E3" / "45" → number (or null) */
export function parseSci(raw: string): number | null {
  const s = raw.trim().replace(/\s/g, '').replace(',', '.')
  if (!s) return null
  const n = Number(s)
  return Number.isFinite(n) ? n : null
}

/**
 * One measured quantity (vacuum, He level, cylinder pressure…) with its chart, trend, and both ways
 * of feeding it: readings typed by a person and readings pushed by an instrument.
 */
export default function SensorCard({ sensor, canManage, canRecord, onChanged }: { sensor: Sensor; canManage: boolean; canRecord: boolean; onChanged: () => void }) {
  const { t } = useTranslation()
  const [days, setDays] = useState(sensor.read_every_hours && sensor.read_every_hours >= 24 ? '30' : '7')
  const [table, setTable] = useState(false)
  const [editOpen, setEditOpen] = useState(false)
  const [recordOpen, setRecordOpen] = useState(false)
  const [token, setToken] = useState<Sensor | null>(null)
  const q = useQuery({
    queryKey: ['readings', sensor.id, days],
    queryFn: () => api<{ sensor: Sensor; readings: Reading[] }>(`/maintenance/sensors/${sensor.id}/readings?days=${days}`),
    refetchInterval: 60_000,
  })
  const s = q.data?.sensor ?? sensor
  const etaDays = s.eta ? Math.max(0, dayjs(s.eta).diff(dayjs(), 'day', true)) : null
  const changed = () => {
    q.refetch()
    onChanged()
  }

  return (
    <Paper withBorder p="md">
      <Group justify="space-between" align="flex-start" mb="xs" wrap="nowrap">
        <div>
          <Group gap="xs">
            <Text fw={600}>{s.name}</Text>
            <SensorStateBadge state={s.state} />
            {s.late && (
              <Badge color="orange" variant="light" leftSection={<IconClockExclamation size={12} />}>
                {t('maintenance.lateReading')}
              </Badge>
            )}
          </Group>
          <Text size="sm">
            <Text span fw={700} size="lg" style={{ fontVariantNumeric: 'tabular-nums' }}>
              {fmtNum(s.last_value)}
            </Text>{' '}
            {s.unit}
            {s.last_at && (
              <Text span size="xs" c="dimmed">
                {' '}
                · {t('maintenance.lastReading', { date: dayjs(s.last_at).format('DD/MM HH:mm') })}
              </Text>
            )}
          </Text>
          {s.read_every_hours && (
            <Text size="xs" c="dimmed">
              {t('maintenance.routine', { every: hoursLabel(t, s.read_every_hours) })}
            </Text>
          )}
        </div>
        <Group gap={6} wrap="nowrap">
          {canRecord && (
            <Button size="xs" variant="light" leftSection={<IconPencilPlus size={14} />} onClick={() => setRecordOpen(true)}>
              {t('maintenance.record')}
            </Button>
          )}
          <SegmentedControl size="xs" value={days} onChange={setDays} data={['1', '7', '30', '365'].map((d) => ({ value: d, label: t(`maintenance.range.${d}`) }))} />
          <Menu position="bottom-end">
            <Menu.Target>
              <ActionIcon variant="subtle" color="gray" aria-label="menu">
                <IconDots size={16} />
              </ActionIcon>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Item onClick={() => setTable((x) => !x)}>{table ? t('maintenance.showChart') : t('maintenance.showTable')}</Menu.Item>
              {canManage && <Menu.Item onClick={() => setEditOpen(true)}>{t('maintenance.configure')}</Menu.Item>}
              {canManage && (
                <Menu.Item onClick={async () => setToken(await api<Sensor>(`/maintenance/sensors/${sensor.id}/token`, { method: 'POST' }))}>
                  {t('maintenance.connectInstrument')}
                </Menu.Item>
              )}
              {canManage && (
                <Menu.Item
                  color="red"
                  onClick={async () => {
                    if (!confirm(t('maintenance.confirmDeleteSensor', { name: s.name }))) return
                    await api(`/maintenance/sensors/${sensor.id}`, { method: 'DELETE' })
                    onChanged()
                  }}
                >
                  {t('labs.remove')}
                </Menu.Item>
              )}
            </Menu.Dropdown>
          </Menu>
        </Group>
      </Group>

      <SensorChart
        sensor={s}
        readings={q.data?.readings ?? []}
        showTable={table}
        onDelete={async (r) => {
          try {
            await api(`/maintenance/readings/${r.id}`, { method: 'DELETE' })
            changed()
          } catch (e) {
            notifications.show({ color: 'red', message: (e as Error).message })
          }
        }}
      />

      {s.slope_per_day !== null && (
        <Group gap={6} mt="xs" wrap="nowrap" align="flex-start">
          {s.slope_per_day < 0 ? <IconTrendingDown size={16} style={{ flexShrink: 0, marginTop: 2 }} /> : <IconTrendingUp size={16} style={{ flexShrink: 0, marginTop: 2 }} />}
          <Text size="sm" c={s.eta ? 'orange' : 'dimmed'}>
            {s.eta && etaDays !== null
              ? t('maintenance.trendEta', {
                  limit: `${fmtNum(s.eta_limit)} ${s.unit}`,
                  days: etaDays < 1 ? etaDays.toFixed(1) : Math.round(etaDays),
                  date: dayjs(s.eta).format('DD/MM HH:mm'),
                })
              : `${t('maintenance.trendStable')} (${s.slope_per_day > 0 ? '+' : ''}${fmtNum(s.slope_per_day)} ${s.log_scale ? t('maintenance.decades') : s.unit}/${t('maintenance.day')})`}
          </Text>
        </Group>
      )}
      <SensorModal opened={editOpen} onClose={() => setEditOpen(false)} sensor={s} onSaved={changed} />
      <RecordModal opened={recordOpen} onClose={() => setRecordOpen(false)} sensor={s} onSaved={changed} />
      {token && <TokenModal sensor={token} onClose={() => setToken(null)} />}
    </Paper>
  )
}

function hoursLabel(t: TFunction, h: number) {
  if (h % 168 === 0) return t('maintenance.readEveryWeeks', { count: h / 168 })
  if (h % 24 === 0) return t('maintenance.readEveryDays', { count: h / 24 })
  return t('maintenance.readEveryHours', { count: h })
}

// ---------------------------------------------------------------- typing readings in

function RecordModal({ opened, onClose, sensor, onSaved }: { opened: boolean; onClose: () => void; sensor: Sensor; onSaved: () => void }) {
  const { t } = useTranslation()
  const [value, setValue] = useState('')
  const [at, setAt] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [paste, setPaste] = useState('')
  const [tab, setTab] = useState<string | null>('one')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (opened) {
      setValue('')
      setAt(null)
      setNote('')
      setPaste('')
    }
  }, [opened])

  const parsed = parseLines(paste)
  const v = parseSci(value)
  const save = async () => {
    setBusy(true)
    try {
      const body =
        tab === 'one'
          ? { value: v, at: at ? dayjs(at).toISOString() : null, note }
          : { readings: parsed.ok.map((r) => ({ value: r.value, at: r.at.toISOString(), note: r.note })) }
      await api(`/maintenance/sensors/${sensor.id}/readings`, { json: body })
      notifications.show({ color: 'green', message: t('maintenance.recorded') })
      onSaved()
      onClose()
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }
  const outOfRange =
    v !== null &&
    ((sensor.alarm_low !== null && v < sensor.alarm_low) || (sensor.alarm_high !== null && v > sensor.alarm_high))

  return (
    <Modal opened={opened} onClose={onClose} title={`${t('maintenance.record')} · ${sensor.name}`}>
      <Tabs value={tab} onChange={setTab}>
        <Tabs.List mb="md">
          <Tabs.Tab value="one">{t('maintenance.oneReading')}</Tabs.Tab>
          <Tabs.Tab value="many">{t('maintenance.pasteMany')}</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="one">
          <Stack>
            <TextInput
              label={`${t('maintenance.value')}${sensor.unit ? ` (${sensor.unit})` : ''}`}
              placeholder={sensor.log_scale ? '2.5e-6' : '45'}
              value={value}
              onChange={(e) => setValue(e.currentTarget.value)}
              error={value && v === null ? t('maintenance.notANumber') : undefined}
              styles={MONO}
              size="lg"
              data-autofocus
              onKeyDown={(e) => e.key === 'Enter' && v !== null && save()}
            />
            {outOfRange && <Alert color="red" variant="light">{t('maintenance.outOfRangeHint')}</Alert>}
            <DateTimePicker label={t('maintenance.readAt')} placeholder={t('maintenance.now')} value={at} onChange={setAt} clearable maxDate={new Date()} valueFormat="DD/MM/YYYY HH:mm" />
            <TextInput label={t('inventory.note')} placeholder={t('maintenance.readingNotePlaceholder')} value={note} onChange={(e) => setNote(e.currentTarget.value)} />
            <Button onClick={save} loading={busy} disabled={v === null}>
              {t('common.save')}
            </Button>
          </Stack>
        </Tabs.Panel>
        <Tabs.Panel value="many">
          <Stack>
            <Text size="sm" c="dimmed">{t('maintenance.pasteHelp')}</Text>
            <Textarea autosize minRows={6} maxRows={14} styles={MONO} placeholder={'03/12/2026 08:30; 72\n04/12/2026 08:45; 65,5\n05/12/2026 09:10; 58; troca do filtro'} value={paste} onChange={(e) => setPaste(e.currentTarget.value)} />
            {paste && (
              <Text size="sm" c={parsed.bad.length ? 'orange' : 'green'}>
                {t('maintenance.pasteResult', { ok: parsed.ok.length, bad: parsed.bad.length })}
                {parsed.bad.length > 0 && ` (${parsed.bad.slice(0, 3).join(', ')})`}
              </Text>
            )}
            <Button onClick={save} loading={busy} disabled={!parsed.ok.length}>
              {t('maintenance.importN', { count: parsed.ok.length })}
            </Button>
          </Stack>
        </Tabs.Panel>
      </Tabs>
    </Modal>
  )
}

/** Lines like "03/12/2026 08:30; 72; note" or "2026-12-03 08:30\t72" (from a spreadsheet or logbook). */
export function parseLines(text: string) {
  const ok: { at: Date; value: number; note: string }[] = []
  const bad: number[] = []
  text.split(/\r?\n/).forEach((line, i) => {
    if (!line.trim()) return
    const cols = line.split(/\t|;/).map((c) => c.trim())
    if (cols.length < 2) {
      // "03/12/2026 08:30 72" — split the last token off
      const m = line.trim().match(/^(.*\S)\s+(\S+)$/)
      if (m) cols.splice(0, cols.length, m[1], m[2])
    }
    const when = parseWhen(cols[0])
    const value = parseSci(cols[1] ?? '')
    if (!when || value === null) bad.push(i + 1)
    else ok.push({ at: when, value, note: cols.slice(2).join(' ').slice(0, 300) })
  })
  return { ok, bad }
}

function parseWhen(s: string): Date | null {
  let m = s.match(/^(\d{1,2})\/(\d{1,2})\/(\d{2,4})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$/)
  if (m) {
    const y = Number(m[3].length === 2 ? `20${m[3]}` : m[3])
    const d = new Date(y, Number(m[2]) - 1, Number(m[1]), Number(m[4] ?? 12), Number(m[5] ?? 0), Number(m[6] ?? 0))
    return Number.isNaN(d.getTime()) ? null : d
  }
  m = s.match(/^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$/)
  if (m) {
    const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4] ?? 12), Number(m[5] ?? 0), Number(m[6] ?? 0))
    return Number.isNaN(d.getTime()) ? null : d
  }
  return null
}

// ---------------------------------------------------------------- create / configure

const ROUTINES = [null, 8, 12, 24, 48, 168]

/**
 * What is measured, in which unit, axis and limits — and how values arrive (typed, automatic or both).
 * `createUrl` is the equipment's or the gas container's sensors endpoint.
 */
export function SensorModal({ opened, onClose, sensor, createUrl, onSaved }: { opened: boolean; onClose: () => void; sensor?: Sensor; createUrl?: string; onSaved: () => void }) {
  const { t } = useTranslation()
  const blank = { name: '', unit: '', axis_label: '', y_min: '', y_max: '', warn_low: '', warn_high: '', alarm_low: '', alarm_high: '', log_scale: false, read_every_hours: null as number | null }
  const [v, setV] = useState(blank)
  const [how, setHow] = useState<'manual' | 'auto' | 'both'>('manual')
  const [created, setCreated] = useState<Sensor | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (!opened) return
    setCreated(null)
    setError(null)
    const str = (x: number | null) => (x === null ? '' : String(x))
    if (sensor)
      setV({ name: sensor.name, unit: sensor.unit, axis_label: sensor.axis_label, y_min: str(sensor.y_min), y_max: str(sensor.y_max), warn_low: str(sensor.warn_low), warn_high: str(sensor.warn_high), alarm_low: str(sensor.alarm_low), alarm_high: str(sensor.alarm_high), log_scale: sensor.log_scale, read_every_hours: sensor.read_every_hours })
    else setV(blank)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened])
  if (created) return <TokenModal sensor={created} onClose={onClose} />

  const set = (k: keyof typeof blank, x: unknown) => setV((o) => ({ ...o, [k]: x }))
  const sci = (k: 'y_min' | 'y_max' | 'warn_low' | 'warn_high' | 'alarm_low' | 'alarm_high', label: string) => (
    <TextInput label={label} placeholder="—" value={v[k]} onChange={(e) => set(k, e.currentTarget.value)} error={v[k] && parseSci(v[k]) === null ? t('maintenance.notANumber') : undefined} styles={MONO} />
  )
  const save = async () => {
    setBusy(true)
    setError(null)
    const body = {
      ...v,
      ...Object.fromEntries((['y_min', 'y_max', 'warn_low', 'warn_high', 'alarm_low', 'alarm_high'] as const).map((k) => [k, parseSci(v[k])])),
      read_every_hours: how === 'auto' && !sensor ? null : v.read_every_hours,
    }
    try {
      if (sensor) {
        await api(`/maintenance/sensors/${sensor.id}`, { method: 'PUT', json: body })
        onSaved()
        onClose()
      } else {
        const s = await api<Sensor>(createUrl!, { json: body })
        onSaved()
        if (how === 'manual') onClose()
        else setCreated(s) // show the token to configure the instrument
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal opened={opened} onClose={onClose} title={sensor ? t('maintenance.configure') : t('maintenance.newSensor')} size="lg">
      <Stack>
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <TextInput label={t('maintenance.sensorName')} placeholder={t('maintenance.sensorNamePlaceholder')} required data-autofocus value={v.name} onChange={(e) => set('name', e.currentTarget.value)} />
          <TextInput label={t('maintenance.unit')} placeholder="mbar, K, %, bar, L, kg…" value={v.unit} onChange={(e) => set('unit', e.currentTarget.value)} />
        </SimpleGrid>
        {!sensor && (
          <div>
            <Text size="sm" fw={500} mb={4}>{t('maintenance.howReadings')}</Text>
            <SegmentedControl fullWidth value={how} onChange={(x) => setHow(x as typeof how)} data={[
              { value: 'manual', label: t('maintenance.how.manual') },
              { value: 'auto', label: t('maintenance.how.auto') },
              { value: 'both', label: t('maintenance.how.both') },
            ]} />
            <Text size="xs" c="dimmed" mt={4}>{t(`maintenance.howHelp.${how}`)}</Text>
          </div>
        )}
        {(how !== 'auto' || sensor) && (
          <Select
            label={t('maintenance.routineLabel')}
            description={t('maintenance.routineHelp')}
            data={ROUTINES.map((h) => ({ value: String(h), label: h ? hoursLabel(t, h) : t('maintenance.noRoutine') }))}
            value={String(v.read_every_hours)}
            onChange={(x) => set('read_every_hours', x === 'null' || !x ? null : Number(x))}
            allowDeselect={false}
          />
        )}
        <Text size="sm" fw={500} mb={-8}>{t('maintenance.limits')}</Text>
        <SimpleGrid cols={{ base: 2, sm: 4 }}>
          {sci('alarm_low', t('maintenance.alarmLow'))}
          {sci('warn_low', t('maintenance.warnLow'))}
          {sci('warn_high', t('maintenance.warnHigh'))}
          {sci('alarm_high', t('maintenance.alarmHigh'))}
        </SimpleGrid>
        <Text size="sm" fw={500} mb={-8}>{t('maintenance.axis')}</Text>
        <SimpleGrid cols={{ base: 1, sm: 3 }}>
          <TextInput label={t('maintenance.axisLabel')} placeholder={v.name || t('maintenance.sensorName')} value={v.axis_label} onChange={(e) => set('axis_label', e.currentTarget.value)} />
          {sci('y_min', t('maintenance.yMin'))}
          {sci('y_max', t('maintenance.yMax'))}
        </SimpleGrid>
        <Switch label={t('maintenance.logScale')} checked={v.log_scale} onChange={(e) => set('log_scale', e.currentTarget.checked)} />
        {error && <Alert color="red">{error}</Alert>}
        <Button onClick={save} loading={busy} disabled={!v.name.trim()}>{t('common.save')}</Button>
      </Stack>
    </Modal>
  )
}
