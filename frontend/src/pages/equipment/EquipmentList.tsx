import { Badge, Button, Card, Group, Select, SimpleGrid, Stack, Text, TextInput, Title } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconPlus, IconSearch, IconShieldCheck } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router-dom'
import { api, qs, type Equipment } from '../../api'
import { useAuth } from '../../auth'
import { EquipmentBadge, useLabs } from '../../components/common'

export default function EquipmentList() {
  const { t } = useTranslation()
  const { can } = useAuth()
  const [params, setParams] = useSearchParams()
  const q = params.get('q') ?? ''
  const labId = params.get('lab')
  const [debouncedQ] = useDebouncedValue(q, 250)
  const labs = useLabs()
  const list = useQuery({
    queryKey: ['equipment', { q: debouncedQ, lab_id: labId }],
    queryFn: () => api<Equipment[]>('/equipment' + qs({ q: debouncedQ, lab_id: labId })),
  })
  const canAdd = can('admin') || labs.data?.some((l) => l.my_role === 'head' || l.my_role === 'technician')

  const setParam = (k: string, v: string | null) => {
    const next = new URLSearchParams(params)
    if (v) next.set(k, v)
    else next.delete(k)
    setParams(next, { replace: true })
  }

  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <div>
          <Title order={2}>{t('equipment.title')}</Title>
          <Text c="dimmed" size="sm">
            {t('equipment.subtitle')}
          </Text>
        </div>
        {canAdd && (
          <Button component={Link} to="/equipment/new" leftSection={<IconPlus size={16} />}>
            {t('equipment.new')}
          </Button>
        )}
      </Group>

      <Group grow preventGrowOverflow={false} wrap="wrap">
        <TextInput
          leftSection={<IconSearch size={16} />}
          placeholder={t('equipment.search')}
          value={q}
          onChange={(e) => setParam('q', e.currentTarget.value)}
          style={{ flex: 3, minWidth: 240 }}
        />
        <Select
          placeholder={t('equipment.allLabs')}
          data={(labs.data ?? []).map((l) => ({ value: String(l.id), label: `${l.code} · ${l.name}` }))}
          value={labId}
          onChange={(v) => setParam('lab', v)}
          clearable
          style={{ flex: 1, minWidth: 200 }}
        />
      </Group>

      {list.data?.length === 0 && (
        <Text c="dimmed" ta="center" py="xl">
          {t('equipment.none')}
        </Text>
      )}

      <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
        {list.data?.map((e) => (
          <Card key={e.id} withBorder component={Link} to={`/equipment/${e.id}`} className="card-link">
            <Group justify="space-between" wrap="nowrap" mb={4}>
              <Badge variant="light">
                {e.lab_code}
              </Badge>
              <EquipmentBadge status={e.status} />
            </Group>
            <Text fw={600}>{e.name}</Text>
            <Text size="sm" c="dimmed" lineClamp={1}>
              {[e.category, e.manufacturer, e.model].filter(Boolean).join(' · ') || ' '}
            </Text>
            <Group gap="xs" mt="sm">
              <Badge size="sm" variant="outline" color={e.approval_policy === 'none' ? 'teal' : 'gray'}>
                {t(`equipment.policies.${e.approval_policy}`)}
              </Badge>
              {e.requires_training && (
                <Badge size="sm" variant="outline" color={e.i_am_trained ? 'green' : 'orange'} leftSection={<IconShieldCheck size={12} />}>
                  {e.i_am_trained ? t('equipment.youAreTrained') : t('equipment.requiresTraining')}
                </Badge>
              )}
            </Group>
          </Card>
        ))}
      </SimpleGrid>
    </Stack>
  )
}
