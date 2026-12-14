// The family of a sample: what it came from, what was made from it, and the data and pages of every step.
import { ActionIcon, Anchor, Autocomplete, Badge, Button, Group, Modal, NumberInput, Paper, Stack, Switch, Text, Textarea, TextInput } from '@mantine/core'
import { DateInput } from '@mantine/dates'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconChartLine, IconGitBranch, IconNotebook, IconX } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { type RefHit, RefSelect } from '../../components/links'
import type { InvItem } from './Inventory'

interface Node {
  id: number; parents: number[]; made_from: { id: number; code: string; name: string }[]; code: string; name: string; kind: string; quantity: number; unit: string; status: string; step: string; details: string; date: string
  data: { id: number; title: string; kind: string }[]; pages: { id: number; title: string }[]
}
interface Tree { nodes: Node[]; more: boolean }

/** `under`: the piece above this one in the drawing. What was made from several pieces is drawn in full under the first and mentioned under the others. */
function Branch({ n, under, kidsOf, names, here }: { n: Node; under?: number; kidsOf: Map<number, Node[]>; names: Map<number, string>; here: number }) {
  const { t } = useTranslation()
  if (under !== undefined && n.parents[0] !== under) {
    return <li><div className="fam-node"><Text size="xs" c="dimmed">{n.step && <b>{n.step} · </b>}<Anchor component={Link} to={`/inventory/${n.id}`} size="sm">{n.name}</Anchor> · {t('samples.drawn', { name: names.get(n.parents[0]) })}</Text></div></li>
  }
  const kids = kidsOf.get(n.id) ?? []
  const others = [...n.parents.filter((p) => p !== under).map((id) => ({ id, name: names.get(id)! })), ...n.made_from]
  const gone = n.status === 'disposed' ? 'disposed' : n.quantity <= 0 ? 'used' : null
  return (
    <li>
      <div className="fam-node" data-here={n.id === here || undefined} data-gone={gone || undefined}>
        {n.step && <Text size="xs" c="dimmed"><b>{n.step}</b>{n.date && ` · ${dayjs(n.date).format('DD/MM/YYYY')}`}{n.details && ` · ${n.details}`}</Text>}
        <Group gap={8}>
          {n.id === here ? <Text size="sm" fw={700}>{n.name}</Text> : <Anchor component={Link} to={`/inventory/${n.id}`} size="sm" fw={500}>{n.name}</Anchor>}
          <Text size="xs" c="dimmed" ff="monospace">{n.code}</Text>
          {gone && <Badge size="xs" color="gray" variant="light">{t(`samples.${gone}`)}</Badge>}
        </Group>
        {others.length > 0 && <Text size="xs" c="dimmed">{t(under === undefined ? 'samples.from' : 'samples.with')} {others.map((o, i) => <span key={o.id}>{i > 0 && ', '}<Anchor component={Link} to={`/inventory/${o.id}`} size="xs">{o.name}</Anchor></span>)}</Text>}
        {(n.data.length > 0 || n.pages.length > 0) && (
          <div className="fam-links">
            {n.data.map((d) => <Link key={`d${d.id}`} to={`/data/${d.id}`} title={d.title}><IconChartLine size={13} /><span>{t(`data.kinds.${d.kind}`)}: {d.title}</span></Link>)}
            {n.pages.map((p) => <Link key={`p${p.id}`} to={`/notebook/entries/${p.id}`} title={p.title}><IconNotebook size={13} /><span>{p.title || t('nb.untitled')}</span></Link>)}
          </div>
        )}
      </div>
      {kids.length > 0 && <ul>{kids.map((k) => <Branch key={k.id} n={k} under={n.id} kidsOf={kidsOf} names={names} here={here} />)}</ul>}
    </li>
  )
}

/** Data of the same kind measured on more than one piece: worth one chart. */
function Comparisons({ nodes }: { nodes: Node[] }) {
  const { t } = useTranslation()
  const kinds = new Map<string, { ids: number[]; pieces: Set<number> }>()
  for (const n of nodes) for (const d of n.data) {
    const k = kinds.get(d.kind) ?? { ids: [], pieces: new Set<number>() }
    k.ids.push(d.id)
    k.pieces.add(n.id)
    kinds.set(d.kind, k)
  }
  return <>{[...kinds].filter(([, k]) => k.pieces.size > 1).map(([kind, k]) => (
    <Button key={kind} size="compact-sm" variant="light" leftSection={<IconChartLine size={14} />} component={Link} to={`/data/compare?ids=${k.ids.join(',')}`}>{t('samples.compare', { kind: t(`data.kinds.${kind}`) })}</Button>
  ))}</>
}

function DeriveModal({ item, opened, onClose }: { item: InvItem; opened: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const solid = item.kind === 'sample' || item.kind === 'material'
  const [step, setStep] = useState('')
  const [count, setCount] = useState(1)
  const [names, setNames] = useState<string[]>([])
  const [details, setDetails] = useState('')
  const [date, setDate] = useState<string | null>(dayjs().format('YYYY-MM-DD'))
  const [used, setUsed] = useState(0)
  const [others, setOthers] = useState<{ hit: RefHit; used: number }[]>([])
  const [busy, setBusy] = useState(false)
  const all = Array.from({ length: count }, (_, i) => names[i] ?? `${item.name}${count > 1 ? `-${i < 26 ? String.fromCharCode(97 + i) : i + 1}` : step && solid ? ` (${step.toLowerCase()})` : ''}`)
  const save = async () => {
    setBusy(true)
    try {
      const made = await api<{ code: string }[]>(`/inventory/items/${item.id}/derive`, { json: { names: all, step, details, date, used, others: others.map((o) => ({ id: o.hit.id, used: o.used })) } })
      for (const key of [['inv-item'], ['inv-moves'], ['inv-items'], ['inv-summary'], ['inv-tree']]) qc.invalidateQueries({ queryKey: key })
      notifications.show({ color: 'green', message: t('samples.made', { codes: made.map((m) => m.code).join(', ') }) })
      setStep(''); setCount(1); setNames([]); setDetails(''); setUsed(0); setOthers([])
      onClose()
    } catch (e) { notifications.show({ color: 'red', message: (e as Error).message }) } finally { setBusy(false) }
  }
  return (
    <Modal opened={opened} onClose={onClose} title={`${t('samples.new')} · ${item.name}`}>
      <Stack gap="sm">
        <Autocomplete label={t('samples.step')} placeholder={t('samples.stepHint')} data={t('samples.steps').split('|')} value={step} onChange={setStep} data-autofocus required />
        <Textarea label={t('samples.details')} placeholder={t('samples.detailsHint')} value={details} onChange={(e) => setDetails(e.currentTarget.value)} autosize />
        <Group grow align="flex-start">
          <DateInput label={t('samples.date')} value={date} onChange={setDate} valueFormat="DD/MM/YYYY" />
          <NumberInput label={t('samples.count')} min={1} max={60} allowDecimal={false} value={count} onChange={(v) => setCount(Math.min(60, Math.max(1, Number(v) || 1)))} />
        </Group>
        <div>
          <Text size="sm" fw={500} mb={4}>{t('samples.names')}</Text>
          <Stack gap={4} mah={220} style={{ overflowY: 'auto' }}>{all.map((n, i) => <TextInput key={i} size="xs" value={n} aria-label={`${t('samples.names')} ${i + 1}`} onChange={(e) => { const v = e.currentTarget.value; setNames((o) => { const x = [...o]; x[i] = v; return x }) }} />)}</Stack>
        </div>
        {item.quantity > 0 && (item.quantity === 1 && item.unit === 'un'
          ? <Switch label={t('samples.whole')} description={t('samples.wholeHelp')} checked={used > 0} onChange={(e) => setUsed(e.currentTarget.checked ? 1 : 0)} />
          : <NumberInput label={t('samples.usedAmount', { name: item.name })} min={0} max={item.quantity} decimalScale={6} value={used} onChange={(v) => setUsed(Number(v) || 0)} rightSection={<Text size="sm" c="dimmed" pr="xs">{item.unit}</Text>} />)}
        <div>
          <RefSelect key={others.length} kind="item" label={t('samples.others')} value={null} onChange={(h) => h && h.id !== item.id && !others.some((o) => o.hit.id === h.id) && setOthers([...others, { hit: h, used: 0 }])} />
          {others.map((o) => (
            <Group key={o.hit.id} gap="xs" mt={6} wrap="nowrap">
              <Text size="sm" flex={1} truncate>{o.hit.label}</Text>
              <NumberInput size="xs" w={130} min={0} decimalScale={6} aria-label={t('samples.usedAmount', { name: o.hit.label })} title={t('samples.usedAmount', { name: o.hit.label })} value={o.used} onChange={(v) => setOthers((l) => l.map((x) => (x === o ? { ...x, used: Number(v) || 0 } : x)))} />
              <ActionIcon variant="subtle" color="gray" aria-label={t('samples.without')} onClick={() => setOthers((l) => l.filter((x) => x !== o))}><IconX size={14} /></ActionIcon>
            </Group>
          ))}
          {others.length > 0 && <Text size="xs" c="dimmed" mt={4}>{t('samples.othersHelp')}</Text>}
        </div>
        <Button onClick={save} loading={busy} disabled={!step.trim() || !date || all.some((n) => !n.trim())}>{t('samples.create', { count })}</Button>
      </Stack>
    </Modal>
  )
}

export default function SampleTree({ item }: { item: InvItem }) {
  const { t } = useTranslation()
  const [opened, modal] = useDisclosure()
  const q = useQuery({ queryKey: ['inv-tree', item.id], queryFn: () => api<Tree>(`/inventory/items/${item.id}/tree`) })
  const tree = q.data
  if (!tree) return null
  const kidsOf = new Map<number, Node[]>(), names = new Map(tree.nodes.map((n) => [n.id, n.name]))
  for (const n of tree.nodes) for (const p of n.parents) kidsOf.set(p, [...(kidsOf.get(p) ?? []), n])
  const tops = tree.nodes.filter((n) => !n.parents.length)
  const mine = tree.nodes.find((n) => n.id === item.id)
  return (
    <Paper withBorder p="lg" mt="md" className="fam">
      <Group justify="space-between" mb="xs">
        <Text size="xs" tt="uppercase" fw={600} c="dimmed">{t('samples.title')}</Text>
        <Group gap="xs">
          <Comparisons nodes={tree.nodes} />
          {item.status !== 'disposed' && <Button size="compact-sm" variant="light" leftSection={<IconGitBranch size={14} />} onClick={modal.open}>{t('samples.new')}</Button>}
        </Group>
      </Group>
      {tree.nodes.length > 1 || mine?.made_from.length ? <ul className="fam-top">{tops.map((n) => <Branch key={n.id} n={n} kidsOf={kidsOf} names={names} here={item.id} />)}</ul> : <Text size="sm" c="dimmed">{t('samples.none')}</Text>}
      {tree.more && <Text size="xs" c="dimmed" mt="xs">{t('samples.more', { n: tree.nodes.length })}</Text>}
      <DeriveModal item={item} opened={opened} onClose={modal.close} />
    </Paper>
  )
}
