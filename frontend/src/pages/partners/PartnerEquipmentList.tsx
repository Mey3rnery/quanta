import { Alert, Badge, Card, Group, SimpleGrid, Stack, Text } from '@mantine/core'
import { IconWorld } from '@tabler/icons-react'
import { useQueries, useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type PartnerEquipment, type Peer } from '../../api'
import { EquipmentBadge } from '../../components/common'

export function usePeers() {
  return useQuery({ queryKey: ['peers'], queryFn: () => api<Peer[]>('/peers') })
}

/** Shared equipment of every active partner server, fetched in parallel. */
export default function PartnerEquipmentList({ q }: { q: string }) {
  const { t } = useTranslation()
  const peers = usePeers()
  const active = (peers.data ?? []).filter((p) => p.status === 'active')
  const results = useQueries({
    queries: active.map((p) => ({
      queryKey: ['peer-equipment', p.id],
      queryFn: () => api<PartnerEquipment[]>(`/peers/${p.id}/equipment`),
      retry: false,
      staleTime: 60_000,
    })),
  })

  const needle = q.trim().toLowerCase()
  const items = results
    .flatMap((r) => r.data ?? [])
    .filter((e) => !needle || [e.name, e.category, e.model, e.manufacturer, e.lab_code, e.peer_name].join(' ').toLowerCase().includes(needle))
  const loading = results.some((r) => r.isPending)

  return (
    <Stack>
      {results.map((r, i) =>
        r.isError ? (
          <Alert key={active[i].id} color="orange" variant="light">
            {t('partners.unreachable', { name: active[i].name, error: (r.error as Error).message })}
          </Alert>
        ) : null,
      )}
      {!loading && items.length === 0 && (
        <Text c="dimmed" ta="center" py="xl">
          {t('partners.none')}
        </Text>
      )}
      <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
        {items.map((e) => (
          <Card key={`${e.peer_id}-${e.id}`} withBorder component={Link} to={`/partners/${e.peer_id}/equipment/${e.id}`} className="card-link">
            <Group justify="space-between" wrap="nowrap" mb={4}>
              <Badge variant="light" color="grape" leftSection={<IconWorld size={12} />}>
                {e.peer_name} · {e.lab_code}
              </Badge>
              <EquipmentBadge status={e.status} />
            </Group>
            <Text fw={600}>{e.name}</Text>
            <Text size="sm" c="dimmed" lineClamp={1}>
              {[e.category, e.manufacturer, e.model].filter(Boolean).join(' · ') || ' '}
            </Text>
          </Card>
        ))}
      </SimpleGrid>
    </Stack>
  )
}
