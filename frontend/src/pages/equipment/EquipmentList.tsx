import { Badge, Button, Card, Group, Select, SimpleGrid, Stack, Tabs, Text, TextInput, Title } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconPlus, IconSearch, IconShieldCheck, IconWorld } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router-dom'
import { api, qs, type Equipment } from '../../api'
import { useAuth } from '../../auth'
import { EquipmentBadge, useLabs } from '../../components/common'
import PartnerEquipmentList, { usePeers } from '../partners/PartnerEquipmentList'

export default function EquipmentList() {
  const { t } = useTranslation()
  const { can } = useAuth()
  const [params, setParams] = useSearchParams()
  const q = params.get('q') ?? ''
  const labId = params.get('lab')
  const tab = params.get('tab') ?? 'local'
  const peers = usePeers()
  const hasPartners = (peers.data ?? []).some((p) => p.status === 'active')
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

      {hasPartners && (
        <Tabs value={tab} onChange={(v) => setParam('tab', v === 'local' ? null : v)}>
          <Tabs.List>
            <Tabs.Tab value="local">{t('partners.local')}</Tabs.Tab>
            <Tabs.Tab value="partners" leftSection={<IconWorld size={14} />}>
              {t('partners.tab')}
            </Tabs.Tab>
          </Tabs.List>
        </Tabs>
      )}

      <Group grow preventGrowOverflow={false} wrap="wrap">
        <TextInput
          leftSection={<IconSearch size={16} />}
          placeholder={t('equipment.search')}
          value={q}
          onChange={(e) => setParam('q', e.currentTarget.value)}
          style={{ flex: 3, minWidth: 240 }}
        />
        {tab === 'local' && (
        <Select
          placeholder={t('equipment.allLabs')}
          data={(labs.data ?? []).map((l) => ({ value: String(l.id), label: `${l.code} · ${l.name}` }))}
          value={labId}
          onChange={(v) => setParam('lab', v)}
          clearable
          style={{ flex: 1, minWidth: 200 }}
        />
        )}
      </Group>

      {tab === 'partners' && <PartnerEquipmentList q={q} />}

      {tab === 'local' && list.data?.length === 0 && (
        <Text c="dimmed" ta="center" py="xl">
          {t('equipment.none')}
        </Text>
      )}

      <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }} display={tab === 'local' ? undefined : 'none'}>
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
              {e.shared_with_partners && (
                <Badge size="sm" variant="outline" color="grape" leftSection={<IconWorld size={12} />}>
                  {t('partners.badge')}
                </Badge>
              )}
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
