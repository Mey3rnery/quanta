// Spending (orders received) and consumption (stock used × price paid) in a period.
import { Alert, Anchor, Group, Paper, Progress, Select, SimpleGrid, Stack, Table, Text, Title } from '@mantine/core'
import { DateInput } from '@mantine/dates'
import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, qs } from '../../api'
import { useLabs } from '../../components/common'
import { money, OrdersCsvLink } from './Orders'

interface Costs {
  spent: number; orders: number; committed: number; consumption_cost: number; unpriced: number; currency: string
  by_month: { month: string; total: number }[]; by_supplier: { name: string; total: number }[]; by_project: { name: string; total: number }[]
  consumption: { id: number; name: string; code: string; unit: string; used: number; uses: number; cost: number | null }[]
  by_person: { name: string; uses: number; cost: number }[]
}

function Bars({ rows, label }: { rows: { name: string; total: number }[]; label: string }) {
  const max = Math.max(1, ...rows.map((r) => r.total))
  return (
    <Paper withBorder p="md">
      <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb="xs">{label}</Text>
      <Stack gap={6}>
        {rows.length === 0 && <Text size="sm" c="dimmed">—</Text>}
        {rows.slice(0, 10).map((r) => (
          <div key={r.name}>
            <Group justify="space-between" gap={4}><Text size="sm" truncate maw="65%">{r.name}</Text><Text size="sm" fw={500}>{money(r.total)}</Text></Group>
            <Progress value={(100 * r.total) / max} size="sm" />
          </div>
        ))}
      </Stack>
    </Paper>
  )
}

export default function CostsPage() {
  const { t, i18n } = useTranslation()
  const labs = useLabs()
  const [labId, setLabId] = useState<string | null>(null)
  const [start, setStart] = useState<string | null>(dayjs().startOf('year').format('YYYY-MM-DD'))
  const [end, setEnd] = useState<string | null>(dayjs().format('YYYY-MM-DD'))
  const q = useQuery({ queryKey: ['inv-costs', labId, start, end], queryFn: () => api<Costs>('/inventory/costs' + qs({ lab_id: labId ?? undefined, start: start ?? undefined, end: end ?? undefined })) })
  const c = q.data
  const month = (m: string) => dayjs(`${m}-01`).toDate().toLocaleDateString(i18n.language, { month: 'short', year: 'numeric' })

  return (
    <Stack gap="lg">
      <Group justify="space-between" align="flex-end">
        <div>
          <Anchor component={Link} to="/inventory/orders" size="sm">{t('orders.title')}</Anchor>
          <Title order={2}>{t('costs.title')}</Title>
          <Text c="dimmed" size="sm">{t('costs.subtitle')}</Text>
        </div>
        <Group align="flex-end">
          {(labs.data ?? []).length > 1 && <Select label={t('equipment.lab')} placeholder={t('equipment.allLabs')} clearable w={140} data={(labs.data ?? []).map((l) => ({ value: String(l.id), label: l.code }))} value={labId} onChange={setLabId} />}
          <DateInput label={t('costs.from')} valueFormat="DD/MM/YYYY" w={130} value={start} onChange={setStart} />
          <DateInput label={t('costs.to')} valueFormat="DD/MM/YYYY" w={130} value={end} onChange={setEnd} />
          <OrdersCsvLink start={start ?? ''} end={end ?? ''} labId={labId} />
        </Group>
      </Group>
      {c && (
        <>
          <SimpleGrid cols={{ base: 2, md: 4 }}>
            {([['spent', money(c.spent), t('costs.ordersN', { n: c.orders })], ['committed', money(c.committed), t('costs.committedHelp')],
              ['consumed', money(c.consumption_cost), t('costs.consumedHelp')], ['items', String(c.consumption.length), t('costs.itemsHelp')]] as const).map(([k, v, h]) => (
              <Paper key={k} withBorder p="md">
                <Text size="xs" tt="uppercase" fw={600} c="dimmed">{t(`costs.cards.${k}`)}</Text>
                <Text fw={700} size="xl">{v}</Text>
                <Text size="xs" c="dimmed">{h}</Text>
              </Paper>
            ))}
          </SimpleGrid>
          {c.unpriced > 0 && <Alert color="yellow" p="xs"><Text size="sm">{t('costs.unpriced', { n: c.unpriced })}</Text></Alert>}
          <SimpleGrid cols={{ base: 1, md: 3 }}>
            <Bars label={t('costs.byMonth')} rows={c.by_month.map((m) => ({ name: month(m.month), total: m.total }))} />
            <Bars label={t('costs.bySupplier')} rows={c.by_supplier} />
            <Bars label={t('costs.byProject')} rows={c.by_project} />
          </SimpleGrid>
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <Paper withBorder p="md">
              <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb="xs">{t('costs.consumption')}</Text>
              <Table fz="sm" verticalSpacing={4}>
                <Table.Thead><Table.Tr><Table.Th>{t('orders.item')}</Table.Th><Table.Th>{t('costs.used')}</Table.Th><Table.Th>{t('costs.value')}</Table.Th></Table.Tr></Table.Thead>
                <Table.Tbody>
                  {c.consumption.map((r) => (
                    <Table.Tr key={r.id}>
                      <Table.Td><Anchor component={Link} to={`/inventory/${r.id}`} size="sm">{r.name}</Anchor></Table.Td>
                      <Table.Td>{+r.used.toFixed(3)} {r.unit} <Text span size="xs" c="dimmed">({t('costs.uses', { n: r.uses })})</Text></Table.Td>
                      <Table.Td>{r.cost == null ? <Text span size="xs" c="dimmed">{t('costs.noPrice')}</Text> : money(r.cost)}</Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
              {c.consumption.length === 0 && <Text size="sm" c="dimmed">—</Text>}
            </Paper>
            <Paper withBorder p="md">
              <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb="xs">{t('costs.byPerson')}</Text>
              <Table fz="sm" verticalSpacing={4}>
                <Table.Tbody>
                  {c.by_person.map((p) => (
                    <Table.Tr key={p.name}><Table.Td>{p.name}</Table.Td><Table.Td>{t('costs.uses', { n: p.uses })}</Table.Td><Table.Td>{money(p.cost)}</Table.Td></Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
              {c.by_person.length === 0 && <Text size="sm" c="dimmed">—</Text>}
            </Paper>
          </SimpleGrid>
        </>
      )}
    </Stack>
  )
}
