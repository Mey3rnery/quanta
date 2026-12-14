// What public bodies paid: find the material in the government's catalogue, then choose the purchases that count.
import { Alert, Anchor, Badge, Button, Checkbox, Group, Loader, Modal, Select, Stack, Table, Text, TextInput, UnstyledButton } from '@mantine/core'
import { IconArrowLeft, IconSearch } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, qs } from '../../api'
import { brl, type BItem, type Budget, changed, type Named, type Paid, UFS } from './model'

export default function Official({ item, onClose, onDone }: { item: BItem; onClose: () => void; onDone: (b: Budget) => void }) {
  const { t } = useTranslation()
  const [text, setText] = useState(item.name), [q, setQ] = useState(item.catmat ? '' : item.name), [kind, setKind] = useState<Named | null>(null)
  const [what, setWhat] = useState<{ code: number; by_kind: boolean; name: string } | null>(item.catmat ? { code: item.catmat, by_kind: false, name: `CATMAT ${item.catmat}` } : null)
  const [filter, setFilter] = useState('')
  const kinds = useQuery({ queryKey: ['catmat', q], queryFn: () => api<Named[]>(`/budgets/catalog${qs({ q })}`), enabled: !!q, staleTime: Infinity, retry: false })
  const items = useQuery({ queryKey: ['catmat-items', kind?.code], queryFn: () => api<Named[]>(`/budgets/catalog/${kind!.code}/items`), enabled: !!kind, staleTime: Infinity, retry: false })
  const trouble = kinds.error ?? items.error
  const words = filter.toLowerCase().split(/\s+/)
  return (
    <Modal opened onClose={onClose} size="xl" title={`${t('budget.official')} · ${item.name}`}>
      {what ? <Purchases key={what.code} item={item} what={what} onBack={() => { setWhat(null); if (!q) setQ(item.name) }} onDone={onDone} /> : (
        <Stack>
          <form onSubmit={(e) => { e.preventDefault(); setKind(null); setQ(text) }}><Group align="flex-end"><TextInput style={{ flex: 1 }} label={t('budget.whatIs')} value={text} onChange={(e) => setText(e.currentTarget.value)} data-autofocus /><Button type="submit" leftSection={<IconSearch size={16} />}>{t('common.search')}</Button></Group></form>
          {trouble && <Alert color="orange">{trouble.message}</Alert>}
          {kinds.isFetching && <Group gap="xs"><Loader size="sm" /><Text size="sm" c="dimmed">{t('budget.firstTime')}</Text></Group>}
          {kinds.data?.length === 0 && <Text size="sm" c="dimmed">{t('budget.notInCatalog')}</Text>}
          {!kind ? kinds.data?.map((k) => <UnstyledButton key={k.code} onClick={() => { setKind(k); setFilter('') }} className="budget-pick"><Text size="sm" fw={600}>{k.name}</Text><Text size="xs" c="dimmed">{k.of}</Text></UnstyledButton>) : <>
            <Group justify="space-between"><Anchor component="button" size="sm" onClick={() => setKind(null)}><Group gap={4}><IconArrowLeft size={14} />{t('common.back')}</Group></Anchor><Button size="xs" variant="light" onClick={() => setWhat({ code: kind.code, by_kind: true, name: kind.name })}>{t('budget.allKind', { name: kind.name })}</Button></Group>
            {items.isFetching && <Loader size="sm" />}
            {(items.data?.length ?? 0) > 8 && <TextInput placeholder={t('budget.filter')} aria-label={t('budget.filter')} value={filter} onChange={(e) => setFilter(e.currentTarget.value)} />}
            {items.data?.filter((x) => words.every((w) => x.name.toLowerCase().includes(w))).slice(0, 80).map((x) => <UnstyledButton key={x.code} className="budget-pick" onClick={() => setWhat({ code: x.code, by_kind: false, name: x.name })}><Text size="sm">{x.name}</Text><Text size="xs" c="dimmed">CATMAT {x.code}</Text></UnstyledButton>)}
          </>}
        </Stack>
      )}
    </Modal>
  )
}

function Purchases({ item, what, onBack, onDone }: { item: BItem; what: { code: number; by_kind: boolean; name: string }; onBack: () => void; onDone: (b: Budget) => void }) {
  const { t } = useTranslation()
  const [uf, setUf] = useState(''), [pack, setPack] = useState<string | null>(null), [filter, setFilter] = useState(''), [chosen, setChosen] = useState<string[]>([]), [busy, setBusy] = useState(false), [trouble, setTrouble] = useState('')
  const q = useQuery({ queryKey: ['paid', what.code, what.by_kind, uf], queryFn: () => api<Paid[]>(`/budgets/paid${qs({ code: what.code, by_kind: String(what.by_kind), uf })}`), staleTime: 600_000, retry: false })
  const packs = useMemo(() => { const n = new Map<string, number>(); for (const r of q.data ?? []) n.set(r.pack, (n.get(r.pack) ?? 0) + 1); return [...n].sort((a, b) => b[1] - a[1]) }, [q.data])
  const use = pack ?? packs[0]?.[0] ?? '', words = filter.toLowerCase().split(/\s+/)
  const rows = (q.data ?? []).filter((r) => r.pack === use && words.every((w) => `${r.description} ${r.brand} ${r.supplier}`.toLowerCase().includes(w)))
  const had = new Set(item.prices.map((p) => p.ref))
  const sorted = [...rows].map((r) => r.price).sort((a, b) => a - b), mid = sorted[Math.floor(sorted.length / 2)]
  const add = () => { setBusy(true); changed(`/items/${item.id}/official`, 'POST', { ...what, uf, ids: chosen }).then(onDone, (e) => setTrouble(e.message)).finally(() => setBusy(false)) }
  return (
    <Stack>
      <Group justify="space-between" wrap="nowrap"><Text size="sm" lineClamp={2}>{what.name}</Text><Anchor component="button" size="sm" onClick={onBack} style={{ whiteSpace: 'nowrap' }}>{t('budget.otherMaterial')}</Anchor></Group>
      {(q.error || trouble) && <Alert color="orange">{q.error?.message ?? trouble}</Alert>}
      <Group grow align="flex-end"><Select label={t('budget.pack')} description={t('budget.packHelp')} allowDeselect={false} value={use} data={packs.map(([p, n]) => ({ value: p, label: `${p || t('budget.noPack')} (${n})` }))} onChange={(v) => { setPack(v); setChosen([]) }} />
        <Select label={t('budget.state')} clearable searchable placeholder={t('budget.allStates')} value={uf || null} data={UFS} onChange={(v) => { setUf(v ?? ''); setPack(null); setChosen([]) }} />
        <TextInput label={t('budget.filter')} value={filter} onChange={(e) => setFilter(e.currentTarget.value)} /></Group>
      {q.isFetching ? <Loader size="sm" /> : rows.length === 0 ? <Text size="sm" c="dimmed">{t('budget.noPaid')}</Text> : <Text size="sm">{t('budget.paidHelp', { n: rows.length, mid: brl(mid) })}</Text>}
      <Table.ScrollContainer minWidth={640} mah={420}><Table stickyHeader verticalSpacing={6}><Table.Thead><Table.Tr><Table.Th /><Table.Th>{t('budget.unitPrice')}</Table.Th><Table.Th>{t('budget.day')}</Table.Th><Table.Th>{t('budget.who')}</Table.Th><Table.Th>{t('budget.description')}</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>{rows.slice(0, 200).map((r) => (
          <Table.Tr key={r.id}><Table.Td><Checkbox aria-label={`${brl(r.price)} ${r.supplier}`} disabled={had.has(r.id)} checked={had.has(r.id) || chosen.includes(r.id)} onChange={(e) => setChosen(e.currentTarget.checked ? [...chosen, r.id] : chosen.filter((x) => x !== r.id))} /></Table.Td>
            <Table.Td style={{ whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>{brl(r.price)}{rows.length > 2 && (r.price > mid * 1.5 || r.price < mid * 0.5) && <><br /><Badge size="xs" color="orange" variant="light">{t(r.price > mid ? 'budget.high' : 'budget.low')}</Badge></>}</Table.Td>
            <Table.Td style={{ whiteSpace: 'nowrap' }}>{dayjs(r.date).format('DD/MM/YYYY')}</Table.Td><Table.Td><Text size="xs">{r.supplier}</Text><Text size="xs" c="dimmed">{r.org} · {r.uf}</Text></Table.Td><Table.Td><Text size="xs" lineClamp={3} title={r.description}>{r.brand && <b>{r.brand}. </b>}{r.description}</Text></Table.Td></Table.Tr>))}</Table.Tbody></Table></Table.ScrollContainer>
      <Button disabled={!chosen.length} loading={busy} onClick={add}>{t('budget.addChosen', { n: chosen.length })}</Button>
    </Stack>
  )
}
