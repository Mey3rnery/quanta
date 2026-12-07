import {
  Alert,
  Badge,
  Button,
  Checkbox,
  Code,
  CopyButton,
  Group,
  Modal,
  NumberInput,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
} from '@mantine/core'
import { DateInput, DateTimePicker } from '@mantine/dates'
import { useForm } from '@mantine/form'
import { notifications } from '@mantine/notifications'
import {
  IconAlertTriangle,
  IconCheck,
  IconCircleCheck,
  IconClock,
  IconCopy,
  IconExclamationCircle,
  IconMinus,
} from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useEffect, useState } from 'react'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import { api, type Lab, type MaintPlan, type PlanState, type Sensor, type SensorState, type Severity, type TicketStatus } from '../../api'

// ---------------------------------------------------------------- badges (status color + icon + text)

const STATE_COLOR: Record<PlanState, string> = { ok: 'green', due_soon: 'yellow', overdue: 'red' }
const STATE_ICON = { ok: IconCircleCheck, due_soon: IconClock, overdue: IconAlertTriangle }

export function PlanStateBadge({ state }: { state: PlanState }) {
  const { t } = useTranslation()
  const Icon = STATE_ICON[state]
  return (
    <Badge color={STATE_COLOR[state]} variant="light" leftSection={<Icon size={12} />}>
      {t(`maintenance.states.${state}`)}
    </Badge>
  )
}

export const SEVERITY_COLOR: Record<Severity, string> = { low: 'gray', medium: 'blue', high: 'orange', critical: 'red' }

export function SeverityBadge({ severity }: { severity: Severity }) {
  const { t } = useTranslation()
  return (
    <Badge color={SEVERITY_COLOR[severity]} variant={severity === 'critical' ? 'filled' : 'light'}>
      {t(`maintenance.severities.${severity}`)}
    </Badge>
  )
}

const TICKET_COLOR: Record<TicketStatus, string> = {
  open: 'red',
  in_progress: 'blue',
  waiting_parts: 'yellow',
  resolved: 'green',
  closed: 'gray',
}

export function TicketStatusBadge({ status }: { status: TicketStatus }) {
  const { t } = useTranslation()
  return (
    <Badge color={TICKET_COLOR[status]} variant="dot">
      {t(`maintenance.statuses.${status}`)}
    </Badge>
  )
}

const SENSOR_COLOR: Record<SensorState, string> = { ok: 'green', warn: 'yellow', alarm: 'red', nodata: 'gray' }
const SENSOR_ICON = { ok: IconCircleCheck, warn: IconAlertTriangle, alarm: IconExclamationCircle, nodata: IconMinus }

export function SensorStateBadge({ state }: { state: SensorState }) {
  const { t } = useTranslation()
  const Icon = SENSOR_ICON[state]
  return (
    <Badge color={SENSOR_COLOR[state]} variant={state === 'alarm' ? 'filled' : 'light'} leftSection={<Icon size={12} />}>
      {t(`maintenance.sensorStates.${state}`)}
    </Badge>
  )
}

export function planDueText(t: TFunction, p: MaintPlan): string {
  const parts: string[] = []
  if (p.days_left !== null) {
    const n = Math.abs(Math.round(p.days_left))
    parts.push((p.days_left >= 0 ? t('maintenance.dueIn', { n }) : t('maintenance.overdueBy', { n })) as string)
  }
  if (p.hours_left !== null) {
    const n = Math.abs(p.hours_left)
    parts.push((p.hours_left >= 0 ? t('maintenance.hoursLeft', { n }) : t('maintenance.hoursOver', { n })) as string)
  }
  return parts.join(' · ')
}

function invalidate(qc: ReturnType<typeof useQueryClient>, equipmentId: number) {
  qc.invalidateQueries({ queryKey: ['maintenance', equipmentId] })
  qc.invalidateQueries({ queryKey: ['maintenance-overview'] })
  qc.invalidateQueries({ queryKey: ['equipment', equipmentId] })
  qc.invalidateQueries({ queryKey: ['tickets'] })
}

// ---------------------------------------------------------------- plan modal

export function PlanModal({
  opened,
  onClose,
  equipmentId,
  lab,
  plan,
}: {
  opened: boolean
  onClose: () => void
  equipmentId: number
  lab?: Lab
  plan?: MaintPlan
}) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const form = useForm({
    initialValues: {
      kind: plan?.kind ?? ('preventive' as MaintPlan['kind']),
      title: plan?.title ?? '',
      description: plan?.description ?? '',
      checklist: (plan?.checklist ?? []).join('\n'),
      interval_days: plan?.interval_days ?? ('' as number | ''),
      interval_hours: plan?.interval_hours ?? ('' as number | ''),
      warn_days: plan?.warn_days ?? 14,
      assigned_to_id: plan?.assigned_to ? String(plan.assigned_to.id) : null,
      last_done_at: plan?.last_done_at ?? (null as string | null),
    },
  })
  useEffect(() => {
    if (opened && !plan) form.reset()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened])

  const staff = (lab?.members ?? []).filter((m) => m.role !== 'member').map((m) => ({ value: String(m.user_id), label: m.name }))

  const submit = form.onSubmit(async (v) => {
    const body = {
      ...v,
      checklist: v.checklist.split('\n'),
      interval_days: v.interval_days === '' ? null : v.interval_days,
      interval_hours: v.interval_hours === '' ? null : v.interval_hours,
      assigned_to_id: v.assigned_to_id ? Number(v.assigned_to_id) : null,
      last_done_at: v.last_done_at ? dayjs(v.last_done_at).toISOString() : null,
    }
    try {
      if (plan) await api(`/maintenance/plans/${plan.id}`, { method: 'PUT', json: body })
      else await api(`/equipment/${equipmentId}/plans`, { json: body })
      invalidate(qc, equipmentId)
      onClose()
    } catch (e) {
      form.setFieldError('title', (e as Error).message)
    }
  })

  return (
    <Modal opened={opened} onClose={onClose} title={plan ? t('maintenance.editPlan') : t('maintenance.newPlan')} size="lg">
      <form onSubmit={submit}>
        <Stack>
          <SegmentedControl
            data={(['preventive', 'calibration'] as const).map((k) => ({ value: k, label: t(`maintenance.kinds.${k}`) }))}
            {...form.getInputProps('kind')}
          />
          <TextInput label={t('maintenance.planTitle')} placeholder={t('maintenance.planTitlePlaceholder')} required data-autofocus {...form.getInputProps('title')} />
          <div>
            <Text size="sm" fw={500}>
              {t('maintenance.every')}
            </Text>
            <SimpleGrid cols={2} mt={4}>
              <NumberInput min={1} placeholder="180" rightSection={<Text size="xs" c="dimmed" pr="xs">{t('maintenance.intervalDays')}</Text>} rightSectionWidth={90} {...form.getInputProps('interval_days')} />
              <NumberInput min={1} placeholder="500" rightSection={<Text size="xs" c="dimmed" pr="xs">{t('maintenance.intervalHours')}</Text>} rightSectionWidth={110} {...form.getInputProps('interval_hours')} />
            </SimpleGrid>
            <Text size="xs" c="dimmed" mt={4}>
              {t('maintenance.intervalHelp')}
            </Text>
          </div>
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <NumberInput label={t('maintenance.warnDays')} min={0} {...form.getInputProps('warn_days')} />
            <Select label={t('maintenance.assignedTo')} data={staff} clearable placeholder={t('equipment.noResponsible')} {...form.getInputProps('assigned_to_id')} />
          </SimpleGrid>
          {!plan && (
            <DateInput label={t('maintenance.lastDone')} clearable maxDate={dayjs().format('YYYY-MM-DD')} valueFormat="DD/MM/YYYY" {...form.getInputProps('last_done_at')} />
          )}
          <Textarea label={t('maintenance.checklist')} autosize minRows={3} placeholder={'Desligar e ventilar\nDrenar o óleo\nCompletar até a marca'} {...form.getInputProps('checklist')} />
          <Textarea label={t('common.description')} autosize minRows={2} {...form.getInputProps('description')} />
          <Button type="submit" loading={form.submitting}>
            {t('common.save')}
          </Button>
        </Stack>
      </form>
    </Modal>
  )
}

// ---------------------------------------------------------------- complete plan modal

export function CompleteModal({ plan, onClose }: { plan: MaintPlan | null; onClose: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const form = useForm({
    initialValues: {
      performed_at: dayjs().format('YYYY-MM-DD HH:mm:ss') as string | null,
      done: {} as Record<string, boolean>,
      notes: '',
      cost: '' as number | '',
      downtime_hours: '' as number | '',
      provider: '',
      certificate: '',
      valid_until: null as string | null,
    },
  })
  useEffect(() => {
    if (plan) form.setValues({ performed_at: dayjs().format('YYYY-MM-DD HH:mm:ss'), done: {}, notes: '', cost: '', downtime_hours: '', provider: '', certificate: '', valid_until: null })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [plan?.id])
  if (!plan) return null

  const submit = form.onSubmit(async (v) => {
    try {
      await api(`/maintenance/plans/${plan.id}/complete`, {
        json: {
          performed_at: v.performed_at ? dayjs(v.performed_at).toISOString() : null,
          checklist: plan.checklist.map((item) => ({ item, done: !!v.done[item] })),
          notes: v.notes,
          cost: v.cost === '' ? null : v.cost,
          downtime_hours: v.downtime_hours === '' ? null : v.downtime_hours,
          provider: v.provider,
          certificate: v.certificate,
          valid_until: v.valid_until ? dayjs(v.valid_until).toISOString() : null,
        },
      })
      invalidate(qc, plan.equipment.id)
      notifications.show({ color: 'green', message: t('common.saved') })
      onClose()
    } catch (e) {
      form.setFieldError('notes', (e as Error).message)
    }
  })

  return (
    <Modal opened onClose={onClose} title={t('maintenance.completeTitle', { title: plan.title })} size="lg">
      <form onSubmit={submit}>
        <Stack>
          <DateTimePicker label={t('maintenance.performedAt')} valueFormat="DD/MM/YYYY HH:mm" maxDate={dayjs().format('YYYY-MM-DD')} {...form.getInputProps('performed_at')} />
          {plan.checklist.length > 0 && (
            <Stack gap={6}>
              <Text size="sm" fw={500}>
                Checklist
              </Text>
              {plan.checklist.map((item) => (
                <Checkbox
                  key={item}
                  label={item}
                  checked={!!form.values.done[item]}
                  onChange={(e) => form.setFieldValue('done', { ...form.values.done, [item]: e.currentTarget.checked })}
                />
              ))}
            </Stack>
          )}
          <SimpleGrid cols={{ base: 1, sm: 3 }}>
            <NumberInput label={t('maintenance.cost')} min={0} decimalScale={2} {...form.getInputProps('cost')} />
            <NumberInput label={t('maintenance.downtime')} min={0} decimalScale={1} {...form.getInputProps('downtime_hours')} />
            <TextInput label={t('maintenance.provider')} {...form.getInputProps('provider')} />
          </SimpleGrid>
          {plan.kind === 'calibration' && (
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <TextInput label={t('maintenance.certificate')} {...form.getInputProps('certificate')} />
              <DateInput label={t('maintenance.validUntil')} valueFormat="DD/MM/YYYY" clearable {...form.getInputProps('valid_until')} />
            </SimpleGrid>
          )}
          <Textarea label={t('maintenance.notes')} autosize minRows={2} {...form.getInputProps('notes')} />
          <Button type="submit" color="green" leftSection={<IconCheck size={16} />} loading={form.submitting}>
            {t('maintenance.complete')}
          </Button>
        </Stack>
      </form>
    </Modal>
  )
}

// ---------------------------------------------------------------- report problem

export function ReportModal({
  opened,
  onClose,
  equipmentId,
  equipmentName,
  canTakeOffline,
  onDone,
}: {
  opened: boolean
  onClose: () => void
  equipmentId: number
  equipmentName: string
  canTakeOffline: boolean
  onDone?: (ticketId: number) => void
}) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const form = useForm({ initialValues: { title: '', description: '', severity: 'medium' as Severity, take_offline: false } })
  useEffect(() => {
    if (opened) form.reset()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened])

  const submit = form.onSubmit(async (v) => {
    try {
      const tk = await api<{ id: number }>(`/equipment/${equipmentId}/tickets`, { json: v })
      invalidate(qc, equipmentId)
      notifications.show({ color: 'green', message: t('maintenance.reported') })
      onClose()
      onDone?.(tk.id)
    } catch (e) {
      form.setFieldError('title', (e as Error).message)
    }
  })

  return (
    <Modal opened={opened} onClose={onClose} title={t('maintenance.reportTitle', { equipment: equipmentName })} size="lg">
      <form onSubmit={submit}>
        <Stack>
          <TextInput label={t('maintenance.problem')} placeholder={t('maintenance.problemPlaceholder')} required data-autofocus {...form.getInputProps('title')} />
          <Textarea label={t('maintenance.details')} autosize minRows={3} {...form.getInputProps('description')} />
          <div>
            <Text size="sm" fw={500} mb={4}>
              {t('maintenance.severity')}
            </Text>
            <SegmentedControl
              fullWidth
              data={(['low', 'medium', 'high', 'critical'] as const).map((s) => ({ value: s, label: t(`maintenance.severities.${s}`) }))}
              {...form.getInputProps('severity')}
            />
          </div>
          {canTakeOffline && (
            <Switch
              color="red"
              label={t('maintenance.takeOffline')}
              description={t('maintenance.takeOfflineHelp')}
              {...form.getInputProps('take_offline', { type: 'checkbox' })}
            />
          )}
          <Button type="submit" color="orange" loading={form.submitting}>
            {t('maintenance.report')}
          </Button>
        </Stack>
      </form>
    </Modal>
  )
}

// ---------------------------------------------------------------- sensor modal (+ token)

export function SensorModal({ opened, onClose, equipmentId, sensor }: { opened: boolean; onClose: () => void; equipmentId: number; sensor?: Sensor }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const num = (v: number | null | undefined) => (v === null || v === undefined ? '' : v)
  const form = useForm({
    initialValues: {
      name: sensor?.name ?? '',
      unit: sensor?.unit ?? '',
      warn_low: num(sensor?.warn_low) as number | '',
      warn_high: num(sensor?.warn_high) as number | '',
      alarm_low: num(sensor?.alarm_low) as number | '',
      alarm_high: num(sensor?.alarm_high) as number | '',
      log_scale: sensor?.log_scale ?? false,
    },
  })
  const [created, setCreated] = useState<Sensor | null>(null)
  useEffect(() => {
    if (opened && !sensor) {
      form.reset()
      setCreated(null)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [opened])

  const submit = form.onSubmit(async (v) => {
    const body = Object.fromEntries(Object.entries(v).map(([k, x]) => [k, x === '' ? null : x]))
    try {
      if (sensor) {
        await api(`/maintenance/sensors/${sensor.id}`, { method: 'PUT', json: body })
        onClose()
      } else {
        setCreated(await api<Sensor>(`/equipment/${equipmentId}/sensors`, { json: body }))
      }
      invalidate(qc, equipmentId)
    } catch (e) {
      form.setFieldError('name', (e as Error).message)
    }
  })

  if (created) return <TokenModal sensor={created} onClose={onClose} />

  // scientific notation input (1e-5) is easier than NumberInput for vacuum etc.
  const sci = (field: 'warn_low' | 'warn_high' | 'alarm_low' | 'alarm_high', label: string) => (
    <TextInput
      label={label}
      placeholder="—"
      value={form.values[field] === '' ? '' : String(form.values[field])}
      onChange={(e) => {
        const raw = e.currentTarget.value.trim().replace(',', '.')
        form.setFieldValue(field, raw === '' || Number.isNaN(Number(raw)) ? ('' as const) : (raw as unknown as number))
      }}
      ff="monospace"
    />
  )

  return (
    <Modal opened={opened} onClose={onClose} title={sensor ? t('common.edit') : t('maintenance.newSensor')} size="lg">
      <form onSubmit={submit}>
        <Stack>
          <SimpleGrid cols={{ base: 1, sm: 2 }}>
            <TextInput label={t('maintenance.sensorName')} placeholder={t('maintenance.sensorNamePlaceholder')} required data-autofocus {...form.getInputProps('name')} />
            <TextInput label={t('maintenance.unit')} placeholder="mbar, K, %, h…" {...form.getInputProps('unit')} />
          </SimpleGrid>
          <SimpleGrid cols={{ base: 2, sm: 4 }}>
            {sci('alarm_low', t('maintenance.alarmLow'))}
            {sci('warn_low', t('maintenance.warnLow'))}
            {sci('warn_high', t('maintenance.warnHigh'))}
            {sci('alarm_high', t('maintenance.alarmHigh'))}
          </SimpleGrid>
          <Switch label={t('maintenance.logScale')} {...form.getInputProps('log_scale', { type: 'checkbox' })} />
          <Button type="submit" loading={form.submitting}>
            {t('common.save')}
          </Button>
        </Stack>
      </form>
    </Modal>
  )
}

export function TokenModal({ sensor, onClose }: { sensor: Sensor; onClose: () => void }) {
  const { t } = useTranslation()
  const origin = window.location.origin
  const curl = `curl -X POST ${origin}/api/sensors/ingest \\\n  -H "Authorization: Bearer ${sensor.token}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"value": 2.3e-6}'`
  const py = `import requests\nrequests.post("${origin}/api/sensors/ingest",\n    headers={"Authorization": "Bearer ${sensor.token}"},\n    json={"value": leitura})`
  return (
    <Modal opened onClose={onClose} title={`${t('maintenance.tokenTitle')}: ${sensor.name}`} size="lg">
      <Stack>
        <Alert color="yellow" variant="light">
          {t('maintenance.tokenHelp')}
        </Alert>
        <Group gap="xs" wrap="nowrap">
          <Code style={{ flex: 1, overflowX: 'auto' }}>{sensor.token}</Code>
          <CopyButton value={sensor.token ?? ''}>
            {({ copied, copy }) => (
              <Button size="xs" onClick={copy} color={copied ? 'green' : undefined} leftSection={<IconCopy size={14} />}>
                {copied ? t('calendarLink.copied') : t('calendarLink.copy')}
              </Button>
            )}
          </CopyButton>
        </Group>
        <Code block>{curl}</Code>
        <Code block>{py}</Code>
        <Button onClick={onClose}>OK</Button>
      </Stack>
    </Modal>
  )
}
