import {
  Alert,
  Button,
  Divider,
  Group,
  NumberInput,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
  Title,
} from '@mantine/core'
import { useForm } from '@mantine/form'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, type Equipment, type EquipmentInput } from '../../api'
import { useAuth } from '../../auth'
import { useLabs } from '../../components/common'

const EMPTY: EquipmentInput = {
  lab_id: 0,
  name: '',
  category: '',
  manufacturer: '',
  model: '',
  serial_number: '',
  asset_tag: '',
  location: '',
  description: '',
  status: 'available',
  status_note: '',
  responsible_id: null,
  approval_policy: 'technician',
  requires_training: false,
  max_booking_hours: null,
  min_notice_hours: 0,
  shared_with_partners: false,
}

export default function EquipmentForm() {
  const { t } = useTranslation()
  const { can } = useAuth()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const id = useParams().equipmentId ? Number(useParams().equipmentId) : null
  const [params] = useSearchParams()
  const labs = useLabs()
  const existing = useQuery({ queryKey: ['equipment', id], queryFn: () => api<Equipment>(`/equipment/${id}`), enabled: id !== null })
  const form = useForm<EquipmentInput>({ initialValues: EMPTY })

  const manageable = (labs.data ?? []).filter((l) => can('admin') || l.my_role === 'head' || l.my_role === 'technician')

  useEffect(() => {
    if (existing.data) {
      const values = Object.fromEntries(Object.keys(EMPTY).map((k) => [k, existing.data[k as keyof EquipmentInput]]))
      form.setValues(values as unknown as EquipmentInput)
      form.resetDirty()
    } else if (!id && manageable.length && !form.values.lab_id) {
      const wanted = Number(params.get('lab'))
      form.setFieldValue('lab_id', manageable.some((l) => l.id === wanted) ? wanted : manageable[0].id)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [existing.data, labs.data])

  const lab = labs.data?.find((l) => l.id === form.values.lab_id)
  const staffOptions = (lab?.members ?? [])
    .filter((m) => m.role !== 'member')
    .map((m) => ({ value: String(m.user_id), label: `${m.name} (${t(`labs.roles.${m.role}`)})` }))

  const submit = form.onSubmit(async (values) => {
    try {
      const saved = id
        ? await api<Equipment>(`/equipment/${id}`, { method: 'PUT', json: values })
        : await api<Equipment>('/equipment', { json: values })
      qc.invalidateQueries({ queryKey: ['equipment'] })
      qc.setQueryData(['equipment', saved.id], saved)
      navigate(`/equipment/${saved.id}`)
    } catch (e) {
      form.setFieldError('name', (e as Error).message)
    }
  })

  if (labs.isPending || (id && existing.isPending)) return null
  if (!manageable.length) return <Alert color="yellow">{t('equipment.noLabsToManage')}</Alert>

  return (
    <form onSubmit={submit}>
      <Stack maw={860}>
        <Group justify="space-between">
          <Title order={2}>{id ? t('equipment.edit') : t('equipment.new')}</Title>
          <Group>
            <Button variant="default" component={Link} to={id ? `/equipment/${id}` : '/equipment'}>
              {t('common.cancel')}
            </Button>
            <Button type="submit" loading={form.submitting}>
              {t('common.save')}
            </Button>
          </Group>
        </Group>

        <Paper withBorder p="lg">
          <Stack>
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <TextInput label={t('common.name')} placeholder="Difratômetro de raios X" required {...form.getInputProps('name')} />
              <Select
                label={t('equipment.lab')}
                data={manageable.map((l) => ({ value: String(l.id), label: `${l.code} · ${l.name}` }))}
                value={String(form.values.lab_id || '')}
                onChange={(v) => {
                  form.setFieldValue('lab_id', Number(v))
                  form.setFieldValue('responsible_id', null)
                }}
                allowDeselect={false}
              />
              <TextInput label={t('equipment.category')} placeholder="Difração, Microscopia, Criogenia…" {...form.getInputProps('category')} />
              <TextInput label={t('equipment.location')} placeholder="Sala 104" {...form.getInputProps('location')} />
              <TextInput label={t('equipment.manufacturer')} placeholder="Bruker" {...form.getInputProps('manufacturer')} />
              <TextInput label={t('equipment.model')} placeholder="D8 Advance" {...form.getInputProps('model')} />
              <TextInput label={t('equipment.serial')} {...form.getInputProps('serial_number')} />
              <TextInput label={t('equipment.assetTag')} {...form.getInputProps('asset_tag')} />
            </SimpleGrid>
            <Textarea label={t('common.description')} autosize minRows={2} {...form.getInputProps('description')} />
            <Select
              label={t('equipment.responsible')}
              data={staffOptions}
              value={form.values.responsible_id ? String(form.values.responsible_id) : null}
              onChange={(v) => form.setFieldValue('responsible_id', v ? Number(v) : null)}
              placeholder={t('equipment.noResponsible')}
              clearable
            />
          </Stack>
        </Paper>

        <Paper withBorder p="lg">
          <Stack>
            <Text fw={600}>{t('equipment.status')}</Text>
            <SegmentedControl
              data={(['available', 'maintenance', 'out_of_service'] as const).map((s) => ({ value: s, label: t(`equipment.statuses.${s}`) }))}
              {...form.getInputProps('status')}
            />
            {form.values.status !== 'available' && (
              <TextInput label={t('equipment.statusNote')} placeholder="Ex.: troca do tubo de raios X, previsão 20/12" {...form.getInputProps('status_note')} />
            )}

            <Divider my="xs" />
            <Text fw={600}>{t('equipment.rules')}</Text>
            <div>
              <Text size="sm" fw={500} mb={4}>
                {t('equipment.approval')}
              </Text>
              <SegmentedControl
                data={(['technician', 'none'] as const).map((p) => ({ value: p, label: t(`equipment.policies.${p}`) }))}
                {...form.getInputProps('approval_policy')}
              />
              <Text size="xs" c="dimmed" mt={4}>
                {t(`equipment.policyHelp.${form.values.approval_policy}`)}
              </Text>
            </div>
            <Switch
              label={t('equipment.requiresTraining')}
              description={t('equipment.requiresTrainingHelp')}
              {...form.getInputProps('requires_training', { type: 'checkbox' })}
            />
            <Switch
              label={t('partners.shareLabel')}
              description={t('partners.shareHelp')}
              {...form.getInputProps('shared_with_partners', { type: 'checkbox' })}
            />
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              <NumberInput
                label={t('equipment.maxHours')}
                placeholder={t('equipment.noLimit')}
                min={0.25}
                step={0.5}
                value={form.values.max_booking_hours ?? ''}
                onChange={(v) => form.setFieldValue('max_booking_hours', v === '' ? null : Number(v))}
              />
              <NumberInput label={t('equipment.minNotice')} min={0} step={1} {...form.getInputProps('min_notice_hours')} />
            </SimpleGrid>
          </Stack>
        </Paper>
      </Stack>
    </form>
  )
}
