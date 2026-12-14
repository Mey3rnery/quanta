// One budget: the things to buy, the prices of each with their proof, what is still missing and the documents.
import { ActionIcon, Alert, Anchor, Badge, Button, Checkbox, Collapse, FileInput, Group, Loader, Menu, Modal, NumberInput, Paper, Select, SimpleGrid, Stack, Table, Text, Textarea, TextInput, Title, Tooltip } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconArrowDown, IconArrowMerge, IconArrowUp, IconBuildingBank, IconChevronDown, IconChevronRight, IconDots, IconDownload, IconFile, IconFileTypePdf, IconPlus, IconShoppingCart, IconTrash, IconWorldSearch } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, qs } from '../../api'
import { fmtDate } from '../../i18n'
import { useSuppliers } from './Suppliers'
import { type Ata, type Before, type BItem, brl, type Budget, changed, FORM, type Kind, type Method, type Page, PAPERS, pncp, type Price, STORES } from './model'
import Official from './Official'
import Requests from './Requests'
import SendPdf from './SendPdf'
import { hasShots, hasStore, openStore } from './store'

type Save = (p: Promise<Budget>) => Promise<boolean>
const num = (v: number) => v.toLocaleString('pt-BR', { maximumFractionDigits: 6 })

export default function BudgetPage() {
  const { t } = useTranslation(), id = Number(useParams().id), qc = useQueryClient(), go = useNavigate()
  const q = useQuery({ queryKey: ['budget', id], queryFn: () => api<Budget>(`/budgets/${id}`), retry: false })
  const [sending, setSending] = useState(false), [adding, setAdding] = useState(false), [form, setForm] = useState(false)
  const b = q.data
  const save: Save = (p) => p.then((x) => { qc.setQueryData(['budget', id], x); qc.invalidateQueries({ queryKey: ['budgets'] }); return true }, (e) => { notifications.show({ color: 'red', message: e.message }); return false })
  if (q.isError) return <Alert color="orange">{q.error.message}</Alert>
  if (!b) return <Loader />
  const missing = b.items.filter((i) => i.missing.length).length, over = b.limit != null && b.total > b.limit
  const put = (c: Partial<Budget>) => save(changed(`/${id}`, 'PUT', { lab_id: b.lab_id, title: b.title, uasg: b.uasg, form: b.form, done: b.done, ...c }))
  const move = (n: number, by: number) => { const ids = b.items.map((i) => i.id); [ids[n], ids[n + by]] = [ids[n + by], ids[n]]; save(changed(`/${id}/order`, 'PUT', { ids })) }
  return (
    <Stack gap="lg">
      <div><Anchor component={Link} to="/budgets" size="sm">{t('budget.title')}</Anchor>
        <Group justify="space-between" align="flex-start"><div><Title order={2}>{b.title}</Title><Text size="sm" c="dimmed">{b.lab_code} · {b.created_by} · {fmtDate(b.updated_at)}</Text></div>
          <Group gap="xs">
            {b.can_edit && <Button leftSection={<IconFileTypePdf size={17} />} disabled={!b.items.length} onClick={() => setSending(true)}>{t('budget.send.button')}</Button>}
            <Menu position="bottom-end"><Menu.Target><Button variant="default" leftSection={<IconDownload size={16} />} disabled={!b.items.length}>{t('budget.papers')}</Button></Menu.Target><Menu.Dropdown>
              {(['request.docx', 'survey.docx', 'survey.xlsx', 'proofs.zip'] as const).map((p) => <Menu.Item key={p} component="a" href={`/api/budgets/${id}/paper/${p}`} download leftSection={<IconFile size={15} />}><Text size="sm">{t(`budget.paper.${p.replace('.', '_')}` as 'budget.paper.request_docx')}</Text><Text size="xs" c="dimmed">{t(`budget.paperSub.${p.replace('.', '_')}` as 'budget.paperSub.request_docx')}</Text></Menu.Item>)}</Menu.Dropdown></Menu>
            {b.can_edit && <Button variant="default" onClick={() => setForm(true)}>{t('budget.form')}</Button>}
            {b.can_delete && <ActionIcon variant="subtle" color="red" size="lg" aria-label={t('common.delete')} onClick={() => { if (window.confirm(t('budget.deleteSure'))) api(`/budgets/${id}`, { method: 'DELETE' }).then(() => { qc.invalidateQueries({ queryKey: ['budgets'] }); go('/budgets') }) }}><IconTrash size={18} /></ActionIcon>}
          </Group></Group></div>
      {b.items.length > 0 && <Paper withBorder p="md"><Group justify="space-between"><div><Text size="xs" c="dimmed">{t('budget.total')}</Text><Text fz={26} fw={700} style={{ fontVariantNumeric: 'tabular-nums' }}>{brl(b.total)}</Text></div>
        <div style={{ textAlign: 'right' }}><Text size="sm" c={missing ? 'orange' : 'teal'} fw={600}>{missing ? t('budget.stillMissing', { n: missing }) : t('budget.allReady')}</Text><Text size="xs" c="dimmed">{b.limit == null ? t('budget.noLimit') : t(over ? 'budget.overLimit' : 'budget.underLimit', { limit: brl(b.limit) })}</Text></div></Group></Paper>}
      {b.items.length === 0 && <Paper withBorder p="xl" ta="center"><Text fw={600}>{t('budget.empty')}</Text><Text size="sm" c="dimmed">{t('budget.emptyHelp')}</Text></Paper>}
      {b.can_edit && b.alike.map((g) => <Alike key={g.join()} b={b} ids={g} save={save} />)}
      <Stack gap="sm">{b.items.map((i, n) => <ItemCard key={i.id} b={b} i={i} n={n} save={save} onMove={(by) => move(n, by)} start={b.items.length === 1} />)}</Stack>
      {b.can_edit && <Group><Button leftSection={<IconPlus size={16} />} variant={b.items.length ? 'light' : 'filled'} onClick={() => setAdding(true)}>{t('budget.addItems')}</Button>{hasStore() && <Stores budget={b.id} />}
        <Button variant="subtle" onClick={async () => { const had = b.items.length; if (await save(changed(`/${id}/items`, 'POST', { low_stock: true })) && qc.getQueryData<Budget>(['budget', id])?.items.length === had) notifications.show({ message: t('budget.noLow') }) }}>{t('budget.lowStock')}</Button></Group>}
      {b.buy && <WhereToBuy buy={b.buy} />}
      {b.items.length > 0 && <Requests b={b} save={save} />}
      {b.items.length > 0 && <Paper withBorder p="md"><Text fw={600}>{t('budget.process')}</Text><Text size="xs" c="dimmed" mb="sm">{t('budget.processHelp')}</Text><Stack gap={8}>{PAPERS.map((p) => <Checkbox key={p} label={t(`budget.needs.${p}`)} checked={b.done.includes(p)} disabled={!b.can_edit} onChange={(e) => put({ done: e.currentTarget.checked ? [...b.done, p] : b.done.filter((x) => x !== p) })} />)}</Stack></Paper>}
      {adding && <AddItems onClose={() => setAdding(false)} onSave={async (text) => {
        const lines = text.split('\n'), link = (l: string) => /^\s*https?:\/\/\S+\s*$/.test(l), urls = lines.filter(link).map((l) => l.trim()), rest = lines.filter((l) => !link(l)).join('\n')
        if (rest.trim() && !(await save(changed(`/${id}/items`, 'POST', { text: rest })))) return
        if (urls.length) {
          const p = api<Budget & { failed: { url: string; error: string }[] }>(`/budgets/${id}/links`, { json: { urls } })
          if (!(await save(p))) return
          for (const f of (await p).failed) notifications.show({ color: 'orange', title: f.url.slice(0, 80), message: f.error, autoClose: 12000 })
        }
        setAdding(false)
      }} />}
      {sending && <SendPdf b={b} onClose={() => setSending(false)} onSave={put} />}
      {form && <FormModal b={b} onClose={() => setForm(false)} onSave={async (c) => { if (await put(c)) setForm(false) }} />}
    </Stack>
  )
}

function AddItems({ onClose, onSave }: { onClose: () => void; onSave: (t: string) => Promise<void> }) {
  const { t } = useTranslation(), [text, setText] = useState(''), [busy, setBusy] = useState(false)
  return <Modal opened onClose={onClose} title={t('budget.addItems')}><Stack><Textarea label={t('budget.onePerLine')} description={t('budget.pasteHelp')} placeholder={t('budget.listPlaceholder')} autosize minRows={6} maxRows={16} value={text} onChange={(e) => setText(e.currentTarget.value)} data-autofocus
    onKeyDown={(e) => { if (e.key === 'Tab') { e.preventDefault(); const a = e.currentTarget; a.setRangeText('\t', a.selectionStart, a.selectionEnd, 'end'); setText(a.value) } }} /><Button loading={busy} disabled={!text.trim()} onClick={async () => { setBusy(true); await onSave(text); setBusy(false) }}>{t('common.add')}</Button></Stack></Modal>
}

function FormModal({ b, onClose, onSave }: { b: Budget; onClose: () => void; onSave: (c: Partial<Budget>) => void }) {
  const { t } = useTranslation(), [title, setTitle] = useState(b.title), [uasg, setUasg] = useState(b.uasg), [form, setForm] = useState(b.form)
  return <Modal opened onClose={onClose} size="lg" title={t('budget.form')}><Stack><Text size="sm" c="dimmed">{t('budget.formHelp')}</Text><TextInput label={t('budget.name')} value={title} onChange={(e) => setTitle(e.currentTarget.value)} />
    <SimpleGrid cols={{ base: 1, sm: 2 }}>{FORM.filter((k) => k !== 'purpose' && k !== 'conditions').map((k) => <TextInput key={k} label={t(`budget.fields.${k}`)} value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.currentTarget.value })} />)}<TextInput label={t('budget.uasg')} description={t('budget.uasgHelp')} value={uasg} onChange={(e) => setUasg(e.currentTarget.value.trim())} /></SimpleGrid>
    {(['purpose', 'conditions'] as const).map((k) => <Textarea key={k} autosize minRows={2} label={t(`budget.fields.${k}`)} value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.currentTarget.value })} />)}
    <Button disabled={!title.trim()} onClick={() => onSave({ title, uasg, form })}>{t('common.save')}</Button></Stack></Modal>
}

/** The same thing under two names: the person says whether it is. */
function Alike({ b, ids, save }: { b: Budget; ids: number[]; save: Save }) {
  const { t } = useTranslation(), key = `quanta.notSame.${b.id}.${ids.join('-')}`, [gone, setGone] = useState(() => localStorage.getItem(key) === '1')
  if (gone) return null
  return <Alert color="blue" variant="light" icon={<IconArrowMerge size={18} />} title={t('budget.alike', { n: ids.length })}><Text size="sm">{t('budget.alikeHelp')}</Text>
    <Stack gap={2} my="xs">{b.items.filter((i) => ids.includes(i.id)).map((i) => <Text key={i.id} size="xs" c="dimmed">• {i.name}</Text>)}</Stack>
    <Group gap="xs"><Button size="xs" onClick={() => save(changed(`/${b.id}/merge`, 'POST', { ids }))}>{t('budget.merge')}</Button><Button size="xs" variant="subtle" onClick={() => { localStorage.setItem(key, '1'); setGone(true) }}>{t('budget.notSame')}</Button></Group></Alert>
}

function WhereToBuy({ buy }: { buy: NonNullable<Budget['buy']> }) {
  const { t } = useTranslation()
  return <Paper withBorder p="md"><Group justify="space-between" align="flex-start"><div><Text fw={600}>{t('budget.where.title')}</Text><Text size="xs" c="dimmed">{t('budget.where.help')}</Text></div><Text fw={700} fz="lg" style={{ fontVariantNumeric: 'tabular-nums' }}>{brl(buy.total)}</Text></Group>
    <Stack gap="xs" mt="sm">{buy.stores.map((s) => <div key={s.supplier + s.goods}><Group justify="space-between" wrap="nowrap" gap="xs"><Text size="sm" fw={600}>{s.supplier}</Text><Text size="sm" style={{ whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>{brl(s.goods)} {s.freight == null ? <Text span size="xs" c="orange">{t('budget.where.unknown')}</Text> : <Text span size="xs" c="dimmed">{s.freight ? t('budget.where.freight', { v: brl(s.freight) }) : t('budget.where.free')}</Text>}</Text></Group>
      {s.items.map((i) => <Text key={i.id} size="xs" c="dimmed">• {i.url ? <Anchor href={i.url} target="_blank" rel="noreferrer" size="xs">{i.name}</Anchor> : i.name} · {brl(i.total)}</Text>)}</div>)}</Stack>
    {buy.unknown > 0 && <Text size="xs" c="orange" mt="sm">{t('budget.where.fill')}</Text>}{buy.without.length > 0 && <Text size="xs" c="dimmed" mt={4}>{t('budget.where.without', { names: buy.without.join('; ') })}</Text>}</Paper>
}

/** The same thing in other price surveys and in what the laboratory bought. */
function Earlier({ i }: { i: BItem }) {
  const { t } = useTranslation(), q = useQuery({ queryKey: ['price-before', i.id, i.name, i.details], queryFn: () => api<Before[]>(`/budgets/items/${i.id}/before`), staleTime: 300_000 }), [all, setAll] = useState(false)
  if (!q.data?.length) return null
  return <div><Text size="sm" fw={600}>{t('budget.before.title')}</Text><Stack gap={2}>{q.data.slice(0, all ? 30 : 4).map((x, k) => <Text key={k} size="xs" c="dimmed"><b>{brl(x.price)}</b> / {x.unit} · {dayjs(x.day).format('DD/MM/YYYY')}{x.supplier && ` · ${x.supplier}`} · <Anchor component={Link} to={x.to} size="xs">{x.bought ? t('budget.before.bought') : x.where}</Anchor></Text>)}</Stack>
    {q.data.length > 4 && !all && <Anchor component="button" size="xs" onClick={() => setAll(true)}>{t('budget.before.more', { n: q.data.length - 4 })}</Anchor>}</div>
}

function MergeInto({ b, i, onClose, save }: { b: Budget; i: BItem; onClose: () => void; save: Save }) {
  const { t } = useTranslation(), [ids, setIds] = useState<number[]>([])
  return <Modal opened onClose={onClose} title={t('budget.mergeWith')}><Stack><Text size="sm" c="dimmed">{t('budget.mergeHelp')}</Text><Text size="sm" fw={600}>{i.name}</Text>
    {b.items.filter((x) => x.id !== i.id).map((x) => <Checkbox key={x.id} label={x.name} checked={ids.includes(x.id)} onChange={(e) => setIds(e.currentTarget.checked ? [...ids, x.id] : ids.filter((y) => y !== x.id))} />)}
    <Button disabled={!ids.length} onClick={async () => { if (await save(changed(`/${b.id}/merge`, 'POST', { ids: [i.id, ...ids] }))) onClose() }}>{t('budget.merge')}</Button></Stack></Modal>
}

/** Correcting what was read or typed. The page kept as proof is read again, to compare with. */
function FixPrice({ p, unit, onClose, save }: { p: Price; unit: string; onClose: () => void; save: Save }) {
  const { t } = useTranslation(), [v, setV] = useState({ supplier: p.supplier, cnpj: p.cnpj, price: p.price as number | string, freight: (p.freight ?? '') as number | string, day: p.day, about: p.about })
  const q = useQuery({ queryKey: ['price-page', p.id], queryFn: () => api<Page>(`/budgets/prices/${p.id}/page`), enabled: p.kind === 'site' && p.filename.endsWith('.html'), retry: false }), f = q.data
  return <Modal opened onClose={onClose} title={t('budget.fix')}><Stack>
    {f && <Alert color="blue" variant="light" p="xs"><Text size="sm">{t('budget.onPage', { seller: f.seller, price: f.price ? brl(f.price) : t('budget.noPrice') })}</Text>{f.full && <Text size="xs">{t('budget.onlyCash', { full: brl(f.full) })}</Text>}
      <Group gap="xs" mt={6}><Button size="compact-xs" variant="light" onClick={() => setV({ ...v, supplier: f.seller, cnpj: f.cnpj || (f.seller === p.supplier ? v.cnpj : ''), price: f.price ?? v.price })}>{t('budget.usePage')}</Button>
        {f.full && <Button size="compact-xs" variant="light" onClick={() => setV({ ...v, supplier: f.seller, cnpj: f.cnpj || (f.seller === p.supplier ? v.cnpj : ''), price: f.full! })}>{t('budget.useFull', { full: brl(f.full) })}</Button>}</Group></Alert>}
    <Group grow align="flex-start"><TextInput label={t('budget.supplier')} value={v.supplier} onChange={(e) => setV({ ...v, supplier: e.currentTarget.value })} /><TextInput label="CNPJ / CPF" value={v.cnpj} onChange={(e) => setV({ ...v, cnpj: e.currentTarget.value })} /></Group>
    {f?.market && !v.cnpj && <Text size="xs" c="orange">{t('budget.unsignedHelp')}</Text>}
    <Group grow align="flex-start"><NumberInput label={t('budget.priceOf', { unit })} prefix="R$ " decimalSeparator="," thousandSeparator="." decimalScale={4} min={0} hideControls value={v.price} onChange={(x) => setV({ ...v, price: x })} /><Freight value={v.freight} onChange={(freight) => setV({ ...v, freight })} /><TextInput type="date" label={t(p.kind === 'site' ? 'budget.visited' : 'budget.proposalDay')} value={v.day} max={dayjs().format('YYYY-MM-DD')} onChange={(e) => setV({ ...v, day: e.currentTarget.value })} /></Group>
    <Textarea label={t('budget.about')} autosize value={v.about} onChange={(e) => setV({ ...v, about: e.currentTarget.value })} />
    <Button disabled={!v.supplier.trim() || !Number(v.price) || !v.day} onClick={async () => { if (await save(changed(`/prices/${p.id}`, 'PUT', { ...v, price: Number(v.price), freight: v.freight === '' ? null : Number(v.freight) }))) onClose() }}>{t('common.save')}</Button></Stack></Modal>
}

function ItemCard({ b, i, n, save, onMove, start }: { b: Budget; i: BItem; n: number; save: Save; onMove: (by: number) => void; start: boolean }) {
  const { t } = useTranslation(), [open, setOpen] = useState(start), [what, setWhat] = useState<'official' | 'price' | 'edit' | 'merge' | null>(null), [fixing, setFixing] = useState<Price | null>(null), [leaving, setLeaving] = useState<Price | null>(null)
  const atas = useQuery({ queryKey: ['atas', b.uasg, i.name, i.catmat], queryFn: () => api<Ata[]>(`/budgets/atas${qs({ q: i.name, uasg: b.uasg, code: i.catmat ?? undefined })}`), enabled: open, staleTime: 3600_000, retry: false })
  const can = b.can_edit, s = i.stats
  const put = (c: Partial<BItem>) => save(changed(`/items/${i.id}`, 'PUT', { name: i.name, details: i.details, quantity: i.quantity, unit: i.unit, catmat: i.catmat, method: i.method, why: i.why, ...c }))
  return (
    <Paper withBorder p="md">
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <Group gap={8} wrap="nowrap" align="flex-start" style={{ flex: 1, minWidth: 0, cursor: 'pointer' }} onClick={() => setOpen(!open)}>
          <ActionIcon variant="subtle" color="gray" size="sm" aria-expanded={open} aria-label={i.name}>{open ? <IconChevronDown size={16} /> : <IconChevronRight size={16} />}</ActionIcon>
          <div style={{ minWidth: 0 }}><Text fw={600}>{n + 1}. {i.name}</Text><Text size="sm" c="dimmed">{num(i.quantity)} {i.unit}{i.details && ` · ${i.details}`}</Text>
            <Group gap={6} mt={4}>{i.missing.map((m) => <Badge key={m} size="sm" color="orange" variant="light">{t(`budget.missing.${m}`)}</Badge>)}{!i.missing.length && <Badge size="sm" color="teal" variant="light">{t('budget.ready')}</Badge>}{i.order_id && <Badge size="sm" variant="light">{t('budget.ordered')}</Badge>}</Group></div>
        </Group>
        <Group gap={4} wrap="nowrap" align="flex-start"><div style={{ textAlign: 'right' }}><Text fw={600} style={{ whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>{brl(i.total)}</Text>{s.value != null && <Text size="xs" c="dimmed" style={{ whiteSpace: 'nowrap' }}>{brl(s.value)} / {i.unit}</Text>}</div>
          {can && <Menu position="bottom-end"><Menu.Target><ActionIcon variant="subtle" color="gray" aria-label={t('inst.more')}><IconDots size={18} /></ActionIcon></Menu.Target><Menu.Dropdown>
            <Menu.Item onClick={() => setWhat('edit')}>{t('common.edit')}</Menu.Item>{b.items.length > 1 && <Menu.Item leftSection={<IconArrowMerge size={15} />} onClick={() => setWhat('merge')}>{t('budget.mergeWith')}</Menu.Item>}<Menu.Item disabled={n === 0} leftSection={<IconArrowUp size={15} />} onClick={() => onMove(-1)}>{t('budget.up')}</Menu.Item><Menu.Item disabled={n === b.items.length - 1} leftSection={<IconArrowDown size={15} />} onClick={() => onMove(1)}>{t('budget.down')}</Menu.Item>
            <Menu.Item leftSection={<IconShoppingCart size={15} />} disabled={!!i.order_id && i.order_status !== 'cancelled'} onClick={() => save(changed(`/items/${i.id}/buy`, 'POST')).then((ok) => ok && notifications.show({ color: 'teal', message: t('budget.bought') }))}>{t('budget.buy')}</Menu.Item>
            <Menu.Item color="red" leftSection={<IconTrash size={15} />} onClick={() => save(changed(`/items/${i.id}`, 'DELETE'))}>{t('common.delete')}</Menu.Item></Menu.Dropdown></Menu>}</Group>
      </Group>
      <Collapse expanded={open}><Stack gap="sm" mt="md">
        {i.stock.length > 0 && <Alert color="teal" variant="light" p="xs"><Text size="sm">{t('budget.inStock')} {i.stock.map((x, k) => <span key={x.id}>{k > 0 && '; '}<Anchor component={Link} to={`/inventory/${x.id}`} size="sm">{x.name}</Anchor> ({num(x.quantity)} {x.unit})</span>)}</Text></Alert>}
        {(atas.data?.length ?? 0) > 0 && <Alert color="blue" variant="light" p="xs"><Text size="sm" fw={600}>{t('budget.inAta', { n: atas.data!.length })}</Text><Stack gap={2} mt={4}>{atas.data!.slice(0, 5).map((a) => { const to = pncp(a); return <Text key={`${a.ata}${a.item}${a.supplier}`} size="xs">{brl(a.price)} · {a.name.slice(0, 110)} · {a.supplier} · {t('budget.ataUntil', { ata: a.ata, until: dayjs(a.until).format('DD/MM/YYYY'), left: num(Math.max(0, a.quantity - a.used)), n: num(a.quantity) })} {to && <Anchor href={to} target="_blank" rel="noreferrer" size="xs">PNCP</Anchor>}</Text> })}</Stack></Alert>}
        {i.prices.length > 0 && <Table.ScrollContainer minWidth={560}><Table verticalSpacing={6}><Table.Tbody>{i.prices.map((p) => (
          <Table.Tr key={p.id} style={p.left_out ? { opacity: 0.55 } : undefined}><Table.Td style={{ whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums', textDecoration: p.left_out ? 'line-through' : undefined }} fw={600}>{brl(p.price)}</Table.Td>
            <Table.Td><Text size="sm">{p.supplier}{p.freight != null && <Text span size="xs" c="dimmed"> · {p.freight ? t('budget.where.freight', { v: brl(p.freight) }) : t('budget.where.free')}</Text>}</Text><Text size="xs" c="dimmed" lineClamp={2} title={p.about}>{p.per && <b>{brl(p.per.price)} / {p.per.per} · </b>}{t(`budget.kinds.${p.kind}`)} · {dayjs(p.day).format('DD/MM/YYYY')}{p.about && ` · ${p.about}`}</Text>
              <Group gap={6}>{p.other && !p.left_out && <Tooltip multiline w={280} label={t('budget.otherHelp')}><Badge size="xs" color="orange" variant="light">{t('budget.other')}</Badge></Tooltip>}{p.unsigned && !p.left_out && <Tooltip multiline w={280} label={t('budget.unsignedHelp')}><Badge size="xs" color="orange" variant="light">{t('budget.unsigned')}</Badge></Tooltip>}{p.old && !p.left_out && <Badge size="xs" color="orange" variant="light">{t('budget.tooOld')}</Badge>}{p.far && <Badge size="xs" color="orange" variant="light">{t(p.far === 'high' ? 'budget.high' : 'budget.low')}</Badge>}{p.left_out && <Text size="xs" c="orange">{t('budget.leftOut')}: {p.left_out}</Text>}{p.reason && <Text size="xs" c="dimmed">{p.reason}</Text>}</Group></Table.Td>
            <Table.Td style={{ whiteSpace: 'nowrap' }}>{p.filename ? <Tooltip label={t('budget.seen', { when: fmtDate(p.seen_at), who: p.user })}><Anchor href={`/api/budgets/prices/${p.id}/file`} target="_blank" size="xs">{t('budget.proof')}</Anchor></Tooltip> : p.url ? <Anchor href={p.url} target="_blank" rel="noreferrer" size="xs">{t('budget.link')}</Anchor> : <Text size="xs" c="orange">{t('budget.missing.proof')}</Text>}</Table.Td>
            {can && <Table.Td w={36}><Menu position="bottom-end"><Menu.Target><ActionIcon variant="subtle" color="gray" size="sm" aria-label={t('inst.more')}><IconDots size={16} /></ActionIcon></Menu.Target><Menu.Dropdown>
              {p.kind !== 'official' && <Menu.Item onClick={() => setFixing(p)}>{t('budget.fix')}</Menu.Item>}
              {p.kind === 'site' && p.url && hasShots() && <Menu.Item onClick={() => openStore(p.url, b.id, i, p.id)}>{t(p.picture ? 'budget.shotAgain' : 'budget.shot')}</Menu.Item>}
              {i.prices.length > 1 && <Menu.Item onClick={() => save(changed(`/prices/${p.id}/split`, 'POST'))}>{t('budget.split')}</Menu.Item>}
              {p.left_out ? <Menu.Item onClick={() => save(changed(`/prices/${p.id}`, 'PUT', { left_out: '' }))}>{t('budget.useAgain')}</Menu.Item> : <Menu.Item onClick={() => setLeaving(p)}>{t('budget.leaveOut')}</Menu.Item>}
              {p.kind !== 'official' && <Menu.Item onClick={() => { const f = document.createElement('input'); f.type = 'file'; f.onchange = () => { if (f.files?.[0]) { const body = new FormData(); body.append('file', f.files[0]); save(api<Budget>(`/budgets/prices/${p.id}/file`, { body })) } }; f.click() }}>{t('budget.attach')}</Menu.Item>}
              <Menu.Item color="red" onClick={() => save(changed(`/prices/${p.id}`, 'DELETE'))}>{t('common.delete')}</Menu.Item></Menu.Dropdown></Menu></Table.Td>}</Table.Tr>))}</Table.Tbody></Table></Table.ScrollContainer>}
        {open && <Earlier i={i} />}
        {can && <Group gap="xs"><Button size="xs" variant="light" leftSection={<IconBuildingBank size={15} />} onClick={() => setWhat('official')}>{t('budget.official')}</Button><Button size="xs" variant="default" leftSection={<IconPlus size={15} />} onClick={() => setWhat('price')}>{t('budget.addPrice')}</Button><Stores budget={b.id} item={i} /></Group>}
        {s.n > 0 && <Group gap="lg" align="flex-end"><Select size="xs" w={250} label={t('budget.method')} allowDeselect={false} disabled={!can} value={i.method} data={(['auto', 'mean', 'median', 'lowest'] as const).map((m) => ({ value: m, label: m === 'auto' ? t('budget.auto', { what: t(`budget.methods.${s.suggested}`) }) : `${t(`budget.methods.${m}`)}: ${brl(s[m])}` }))} onChange={(v) => put({ method: v as Method })} />
          <Tooltip multiline w={300} label={t('budget.cvHelp')}><Text size="xs" c="dimmed">{t('budget.cv', { cv: num(s.cv ?? 0) })}</Text></Tooltip></Group>}
        {s.n > 0 && (s.n < 3 || i.why) && <Why value={i.why} disabled={!can} onSave={(why) => put({ why })} />}
      </Stack></Collapse>
      {what === 'official' && <Official item={i} onClose={() => setWhat(null)} onDone={(x) => { save(Promise.resolve(x)); setWhat(null) }} />}
      {what === 'price' && <AddPrice i={i} onClose={() => setWhat(null)} save={save} />}
      {what === 'edit' && <EditItem i={i} onClose={() => setWhat(null)} onSave={async (c) => { if (await put(c)) setWhat(null) }} />}
      {what === 'merge' && <MergeInto b={b} i={i} onClose={() => setWhat(null)} save={save} />}
      {fixing && <FixPrice p={fixing} unit={i.unit} onClose={() => setFixing(null)} save={save} />}
      {leaving && <LeaveOut p={leaving} onClose={() => setLeaving(null)} onSave={async (left_out) => { if (await save(changed(`/prices/${leaving.id}`, 'PUT', { left_out }))) setLeaving(null) }} />}
    </Paper>
  )
}

/** In the app the store opens in a window of its own, with the button that adds the product; in a browser, in another tab. */
function Stores({ budget, item }: { budget: number; item?: BItem }) {
  const { t } = useTranslation(), name = item?.name ?? '', q = encodeURIComponent(name), mine = (useSuppliers().data ?? []).filter((s) => s.site && s.star), inside = hasStore()
  const open = (to: string) => inside ? { onClick: () => openStore(to, budget, item) } : { component: 'a' as const, href: to, target: '_blank', rel: 'noreferrer' }
  const site = (to: string) => item ? `https://www.google.com/search?q=${encodeURIComponent(`site:${new URL(to).hostname} ${name}`)}` : to
  return <Menu position="bottom-start" width={270}><Menu.Target><Button size={item ? 'xs' : 'sm'} variant="default" leftSection={<IconWorldSearch size={15} />}>{t('budget.stores')}</Button></Menu.Target><Menu.Dropdown>
    <Text size="xs" c="dimmed" px="sm" py={6}>{t(inside ? 'budget.storesInside' : 'budget.storesHelp')}</Text>{STORES.map(([n, to]) => <Menu.Item key={n} {...open(item ? to(q) : new URL(to('')).origin)}>{n}</Menu.Item>)}
    {mine.length > 0 && <Menu.Label>{t('budget.mySuppliers')}</Menu.Label>}{mine.slice(0, 8).map((s) => <Menu.Item key={s.id} {...open(site(s.site))}>{s.name}</Menu.Item>)}</Menu.Dropdown></Menu>
}

function Freight({ value, onChange }: { value: number | string; onChange: (v: number | string) => void }) {
  const { t } = useTranslation()
  return <NumberInput label={t('budget.freight')} placeholder={t('budget.freightHelp')} prefix="R$ " decimalSeparator="," thousandSeparator="." decimalScale={2} min={0} hideControls value={value} onChange={onChange} />
}

function Why({ value, disabled, onSave }: { value: string; disabled: boolean; onSave: (v: string) => void }) {
  const { t } = useTranslation(), [v, setV] = useState(value)
  return <Textarea size="xs" autosize label={t('budget.why')} description={t('budget.whyHelp')} disabled={disabled} value={v} onChange={(e) => setV(e.currentTarget.value)} onBlur={() => v !== value && onSave(v)} />
}
function LeaveOut({ p, onClose, onSave }: { p: Price; onClose: () => void; onSave: (v: string) => void }) {
  const { t } = useTranslation(), [v, setV] = useState(p.far ? t(p.far === 'high' ? 'budget.whyHigh' : 'budget.whyLow') : '')
  return <Modal opened onClose={onClose} title={t('budget.leaveOut')}><Stack><Text size="sm">{p.supplier} · {brl(p.price)}</Text><Textarea label={t('budget.leaveWhy')} description={t('budget.leaveHelp')} autosize minRows={2} value={v} onChange={(e) => setV(e.currentTarget.value)} data-autofocus /><Button disabled={!v.trim()} onClick={() => onSave(v)}>{t('common.save')}</Button></Stack></Modal>
}
function EditItem({ i, onClose, onSave }: { i: BItem; onClose: () => void; onSave: (c: Partial<BItem>) => void }) {
  const { t } = useTranslation(), [v, setV] = useState({ name: i.name, details: i.details, quantity: i.quantity as number | string, unit: i.unit, catmat: (i.catmat ?? '') as number | string })
  return <Modal opened onClose={onClose} title={t('common.edit')}><Stack><TextInput label={t('budget.itemName')} value={v.name} onChange={(e) => setV({ ...v, name: e.currentTarget.value })} /><Textarea label={t('budget.details')} description={t('budget.detailsHelp')} autosize minRows={2} value={v.details} onChange={(e) => setV({ ...v, details: e.currentTarget.value })} />
    <Group grow><NumberInput label={t('budget.quantity')} min={0} decimalSeparator="," value={v.quantity} onChange={(x) => setV({ ...v, quantity: x })} /><TextInput label={t('inst.unit')} value={v.unit} onChange={(e) => setV({ ...v, unit: e.currentTarget.value })} /><NumberInput label="CATMAT" hideControls allowDecimal={false} value={v.catmat} onChange={(x) => setV({ ...v, catmat: x })} /></Group>
    <Button disabled={!v.name.trim() || !v.unit.trim() || !Number(v.quantity)} onClick={() => onSave({ ...v, quantity: Number(v.quantity), catmat: Number(v.catmat) || null })}>{t('common.save')}</Button></Stack></Modal>
}

function AddPrice({ i, onClose, save }: { i: BItem; onClose: () => void; save: Save }) {
  const { t } = useTranslation()
  const [kind, setKind] = useState<Kind>('site'), [supplier, setSupplier] = useState(''), [cnpj, setCnpj] = useState(''), [price, setPrice] = useState<number | string>(''), [freight, setFreight] = useState<number | string>(''), [day, setDay] = useState(dayjs().format('YYYY-MM-DD'))
  const [url, setUrl] = useState(''), [about, setAbout] = useState(''), [reason, setReason] = useState(''), [file, setFile] = useState<File | null>(null), [busy, setBusy] = useState(false)
  const [reading, setReading] = useState(false), [found, setFound] = useState<Page | null>(null), [wrong, setWrong] = useState('')
  const read = (v: string) => {
    setReading(true); setFound(null); setWrong('')
    api<Page>('/budgets/page', { json: { url: v } }).then((p) => {
      setFound(p); setUrl(p.url); setSupplier(p.seller); setCnpj(p.cnpj); setAbout(p.name)
      if (p.price) setPrice(p.price); else setWrong(t('budget.noPagePrice'))
    }, (e) => { setWrong(e.message); try { setSupplier((s) => s || new URL(v).hostname.replace(/^www\./, '')) } catch { /* not a link */ } }).finally(() => setReading(false))
  }
  const paste = (v: string) => { if (/^https?:\/\/[^\s/]+\.[^\s/]+\/\S*$/.test(v) && Math.abs(v.length - url.length) > 5) read(v); setUrl(v) }
  const add = async () => {
    const body = new FormData()
    for (const [k, v] of Object.entries({ kind, supplier, cnpj, price: String(price), day, url, about, reason: kind === 'supplier' ? reason : '' })) body.append(k, v)
    if (freight !== '') body.append('freight', String(freight))
    if (file) body.append('file', file)
    setBusy(true)
    if (await save(api<Budget>(`/budgets/items/${i.id}/prices`, { body }))) onClose()
    setBusy(false)
  }
  return (
    <Modal opened onClose={onClose} title={`${t('budget.addPrice')} · ${i.name}`}><Stack onPaste={(e) => { const f = [...e.clipboardData.files].find((x) => x.type.startsWith('image/')); if (f) { e.preventDefault(); setFile(new File([f], `print-${dayjs().format('YYYY-MM-DD-HHmm')}.png`, { type: f.type })) } }}>
      <Select label={t('budget.from')} allowDeselect={false} value={kind} data={(['site', 'supplier', 'invoice'] as const).map((k) => ({ value: k, label: t(`budget.kinds.${k}`) }))} onChange={(v) => setKind(v as Kind)} />
      {kind === 'site' && <TextInput label={t('budget.link')} placeholder="https://" value={url} onChange={(e) => paste(e.currentTarget.value)} data-autofocus description={t('budget.linkHelp')} rightSection={reading ? <Loader size="xs" /> : undefined} onKeyDown={(e) => e.key === 'Enter' && url && read(url.trim())} />}
      {kind === 'site' && wrong && <Alert color="orange" variant="light" p="xs">{wrong}</Alert>}
      {kind === 'site' && found && !wrong && <Alert color="blue" variant="light" p="xs"><Text size="sm">{t('budget.pageRead', { name: found.name })}</Text>{found.from && <Text size="xs">{t('budget.pageFrom')}</Text>}{found.available === false && <Text size="xs" c="orange">{t('budget.pageOut')}</Text>}{found.full && <Text size="xs" c="orange">{t('budget.onlyCash', { full: brl(found.full) })}</Text>}{!found.cnpj && <Text size="xs">{t(found.market ? 'budget.unsignedHelp' : 'budget.pageNoCnpj')}</Text>}</Alert>}
      <Group grow><TextInput label={t('budget.supplier')} value={supplier} onChange={(e) => setSupplier(e.currentTarget.value)} /><TextInput label="CNPJ / CPF" value={cnpj} onChange={(e) => setCnpj(e.currentTarget.value)} /></Group>
      <Group grow align="flex-start"><NumberInput label={t('budget.priceOf', { unit: i.unit })} description={t('budget.priceHelp')} prefix="R$ " decimalSeparator="," thousandSeparator="." decimalScale={4} min={0} hideControls value={price} onChange={setPrice} inputWrapperOrder={['label', 'input', 'description']} /><Freight value={freight} onChange={setFreight} /><TextInput type="date" label={t(kind === 'site' ? 'budget.visited' : 'budget.proposalDay')} value={day} max={dayjs().format('YYYY-MM-DD')} onChange={(e) => setDay(e.currentTarget.value)} /></Group>
      <TextInput label={t('budget.about')} value={about} onChange={(e) => setAbout(e.currentTarget.value)} />
      {kind === 'supplier' && <Textarea label={t('budget.reason')} description={t('budget.reasonHelp')} autosize value={reason} onChange={(e) => setReason(e.currentTarget.value)} />}
      <FileInput label={t('budget.proof')} description={t(kind === 'site' ? 'budget.proofSite' : 'budget.proofHelp')} clearable value={file} onChange={setFile} />
      <Button loading={busy} disabled={!supplier.trim() || !Number(price) || !day} onClick={add}>{t('common.add')}</Button>
    </Stack></Modal>
  )
}
