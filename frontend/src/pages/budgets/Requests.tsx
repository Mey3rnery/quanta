// Asking suppliers for prices: choose who, read the message, send; then who answered, and the proposal written down.
import { ActionIcon, Alert, Anchor, Badge, Button, Checkbox, Collapse, FileButton, Group, Menu, Modal, NumberInput, Paper, SimpleGrid, Stack, Table, Text, Textarea, TextInput } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconDots, IconMail, IconPaperclip, IconPlus, IconRefresh, IconStarFilled } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { useAuth } from '../../auth'
import { fmtDate } from '../../i18n'
import { brl, type Budget, changed, type Found, type Request } from './model'
import { SupplierForm, useSuppliers } from './Suppliers'

type Save = (p: Promise<Budget>) => Promise<boolean>
const oops = (e: Error) => notifications.show({ color: 'red', message: e.message, autoClose: 8000 })
const day = (d: string) => dayjs(d).format('DD/MM/YYYY')

export default function Requests({ b, save }: { b: Budget; save: Save }) {
  const { t } = useTranslation(), { user } = useAuth(), [asking, setAsking] = useState(false), [busy, setBusy] = useState(false), [answer, setAnswer] = useState<Request | null>(null), [remind, setRemind] = useState<Request | null>(null)
  const can = b.can_edit, answered = b.requests.filter((r) => r.state === 'answered').length
  const check = () => {
    setBusy(true)
    const p = api<Budget & { new: number }>(`/budgets/${b.id}/requests/check`, { method: 'POST' })
    save(p).then(async (ok) => { if (ok) notifications.show({ message: t('quote.found', { count: (await p).new }) }) }).finally(() => setBusy(false))
  }
  const mine = b.requests.some((r) => r.state === 'waiting' && r.how === 'mail' && r.sent_by_id === user.id)
  return (
    <Paper withBorder p="md"><Group justify="space-between"><div><Text fw={600}>{t('quote.title')}</Text><Text size="xs" c="dimmed">{b.requests.length ? t('quote.count', { n: b.requests.length, answered }) : t('quote.help')}</Text></div>
      {can && <Group gap="xs">{mine && <Button size="xs" variant="default" loading={busy} leftSection={<IconRefresh size={15} />} onClick={check}>{t('quote.check')}</Button>}<Button size="xs" variant="light" leftSection={<IconMail size={15} />} onClick={() => setAsking(true)}>{t('quote.ask')}</Button></Group>}</Group>
      <Stack gap="xs" mt={b.requests.length ? 'sm' : 0}>{b.requests.map((r) => <Row key={r.id} r={r} can={can} me={user.id} save={save} onAnswer={() => setAnswer(r)} onRemind={() => setRemind(r)} />)}</Stack>
      {asking && <Ask b={b} save={save} onClose={() => setAsking(false)} />}
      {answer && <Answer b={b} r={b.requests.find((x) => x.id === answer.id) ?? answer} me={user.id} save={save} onClose={() => setAnswer(null)} />}
      {remind && <Remind r={remind} save={save} onClose={() => setRemind(null)} />}
    </Paper>
  )
}

function Row({ r, can, me, save, onAnswer, onRemind }: { r: Request; can: boolean; me: number; save: Save; onAnswer: () => void; onRemind: () => void }) {
  const { t } = useTranslation(), [why, setWhy] = useState<string | null>(null)
  const state = r.state === 'answered' ? 'answered' : r.state === 'declined' ? 'declined' : r.reply ? 'replied' : r.late ? 'late' : 'waiting'
  const color = { answered: 'teal', declined: 'gray', replied: 'blue', late: 'orange', waiting: 'gray' }[state]
  return (
    <div className="quote-row"><Group justify="space-between" wrap="nowrap" align="flex-start"><div style={{ minWidth: 0 }}>
      <Group gap={6}><Text size="sm" fw={600}>{r.name}</Text><Badge size="sm" color={color} variant="light">{t(`quote.states.${state}`)}</Badge>{r.missing.map((m) => <Badge key={m} size="sm" color="orange" variant="light">{t(`quote.missing.${m}`)}</Badge>)}</Group>
      <Text size="xs" c="dimmed">{t(r.how === 'mail' ? 'quote.sentMail' : 'quote.sentOther', { day: day(r.sent_at), who: r.sent_by, email: r.email })}{r.due && r.state === 'waiting' && ` · ${t('quote.until', { day: day(r.due) })}`}{r.reminded_at && ` · ${t('quote.reminded', { day: day(r.reminded_at) })}`}</Text>
      {r.state === 'waiting' && r.reply && <Text size="xs" lineClamp={2} mt={2}>“{r.reply.text || r.reply.subject}”{r.reply.files.length > 0 && ` · ${r.reply.files.map((f) => f.filename).join(', ')}`}</Text>}
      {r.filename && <Anchor href={`/api/budgets/requests/${r.id}/file`} target="_blank" size="xs">{r.filename}</Anchor>}</div>
      <Group gap={4} wrap="nowrap">{r.state === 'answered' && <Text size="sm" fw={600} style={{ whiteSpace: 'nowrap' }}>{brl(r.total)}</Text>}{can && r.state !== 'declined' && <Button size="compact-sm" variant={r.state === 'waiting' && r.reply ? 'filled' : 'light'} onClick={onAnswer}>{t(r.state === 'answered' ? 'common.edit' : 'quote.write')}</Button>}
        {can && <Menu position="bottom-end"><Menu.Target><ActionIcon variant="subtle" color="gray" aria-label={t('inst.more')}><IconDots size={17} /></ActionIcon></Menu.Target><Menu.Dropdown>
          {r.state === 'waiting' && r.how === 'mail' && r.sent_by_id === me && <Menu.Item onClick={onRemind}>{t('quote.remind')}</Menu.Item>}
          {r.state === 'waiting' && <Menu.Item onClick={() => save(changed(`/requests/${r.id}`, 'PUT', { state: 'declined' }))}>{t('quote.decline')}</Menu.Item>}
          {r.state === 'declined' && <Menu.Item onClick={() => save(changed(`/requests/${r.id}`, 'PUT', { state: 'waiting' }))}>{t('quote.waitAgain')}</Menu.Item>}
          <Menu.Item onClick={() => setWhy(r.reason)}>{t('budget.reason')}</Menu.Item>
          {r.sent_file && <Menu.Item component="a" href={`/api/budgets/requests/${r.id}/sent`}>{t('quote.sentCopy')}</Menu.Item>}
          <Menu.Item color="red" onClick={() => { if (window.confirm(t('quote.deleteSure'))) save(changed(`/requests/${r.id}`, 'DELETE')) }}>{t('common.delete')}</Menu.Item></Menu.Dropdown></Menu>}</Group></Group>
      {why !== null && <Modal opened onClose={() => setWhy(null)} title={r.name}><Stack><Textarea label={t('budget.reason')} description={t('budget.reasonHelp')} autosize minRows={2} value={why} onChange={(e) => setWhy(e.currentTarget.value)} data-autofocus /><Button onClick={async () => { if (await save(changed(`/requests/${r.id}`, 'PUT', { reason: why }))) setWhy(null) }}>{t('common.save')}</Button></Stack></Modal>}</div>
  )
}

interface Letter { subject: string; body: string; due: string; from: string | null }

function Ask({ b, save, onClose }: { b: Budget; save: Save; onClose: () => void }) {
  const { t } = useTranslation(), list = useSuppliers(), letter = useQuery({ queryKey: ['letter', b.id], queryFn: () => api<Letter>(`/budgets/${b.id}/letter`), staleTime: 0, gcTime: 0 })
  const [chosen, setChosen] = useState<Record<number, string>>({}), [step, setStep] = useState(0), [edit, setEdit] = useState<Partial<Letter>>({}), [adding, setAdding] = useState(false), [find, setFind] = useState(''), [busy, setBusy] = useState(false)
  const [items, setItems] = useState(() => new Set(b.items.map((i) => i.id)))
  const waiting = new Set(b.requests.filter((r) => r.state === 'waiting').map((r) => r.supplier_id)), ids = Object.keys(chosen).map(Number), who = (list.data ?? []).filter((s) => ids.includes(s.id))
  const l = { subject: '', body: '', due: '', from: null, ...letter.data, ...edit } as Letter, noMail = who.filter((s) => !s.email), total = new Set([...b.requests.map((r) => r.supplier_id), ...ids]).size
  const send = async (how: 'mail' | 'other') => {
    setBusy(true)
    const p = api<Budget & { failed: { name: string; error: string }[] }>(`/budgets/${b.id}/requests`, { json: { suppliers: ids.map((id) => ({ id, reason: chosen[id] })), how, subject: l.subject, body: l.body, due: l.due || null, item_ids: [...items] } })
    if (await save(p)) { const { failed } = await p; for (const f of failed) oops(new Error(`${f.name}: ${f.error}`)); if (failed.length < ids.length && how === 'mail') notifications.show({ color: 'teal', message: t('quote.sentOk', { count: ids.length - failed.length }) }); onClose() }
    setBusy(false)
  }
  const shown = (list.data ?? []).filter((s) => `${s.name} ${s.sells}`.toLowerCase().includes(find.toLowerCase()))
  return (
    <Modal opened onClose={onClose} size="lg" title={t(step ? 'quote.review' : 'quote.who')}>
      {step === 0 ? <Stack>
        <Text size="sm" c="dimmed">{t('quote.whoHelp')}</Text>
        {(list.data?.length ?? 0) > 6 && <TextInput placeholder={t('supplier.find')} value={find} onChange={(e) => setFind(e.currentTarget.value)} />}
        <Stack gap={8} mah={340} style={{ overflowY: 'auto' }}>{shown.map((s) => <div key={s.id}>
          <Checkbox checked={s.id in chosen} disabled={waiting.has(s.id)} label={<>{s.name}{s.star && <IconStarFilled size={12} color="var(--mantine-color-yellow-6)" style={{ marginLeft: 5 }} />}</>} description={waiting.has(s.id) ? t('quote.already') : s.sells || s.email}
            onChange={(e) => { const c = { ...chosen }; if (e.currentTarget.checked) c[s.id] = b.requests.find((r) => r.supplier_id === s.id)?.reason ?? ''; else delete c[s.id]; setChosen(c) }} />
          <Collapse expanded={s.id in chosen}><TextInput size="xs" ml={30} mt={4} placeholder={t('quote.reasonHint')} aria-label={t('budget.reason')} value={chosen[s.id] ?? ''} onChange={(e) => setChosen({ ...chosen, [s.id]: e.currentTarget.value })} /></Collapse></div>)}</Stack>
        <Group justify="space-between"><Button variant="subtle" leftSection={<IconPlus size={15} />} onClick={() => setAdding(true)}>{t('supplier.new')}</Button><Button disabled={!ids.length} onClick={() => setStep(1)}>{t('quote.next')}</Button></Group>
      </Stack> : <Stack>
        {total < 3 && <Alert color="orange" variant="light" p="xs">{t('quote.few', { n: total })}</Alert>}
        {ids.some((id) => !chosen[id].trim()) && <Alert color="orange" variant="light" p="xs">{t('quote.noReason')}</Alert>}
        {b.items.length > 1 && <details><summary><Text span size="sm">{t('quote.items', { n: items.size, all: b.items.length })}</Text></summary><Stack gap={6} mt="xs">{b.items.map((i) => <Checkbox key={i.id} size="xs" label={i.name} checked={items.has(i.id)} onChange={(e) => { const s = new Set(items); if (e.currentTarget.checked) s.add(i.id); else s.delete(i.id); setItems(s) }} />)}</Stack></details>}
        <TextInput type="date" label={t('quote.due')} value={l.due} min={dayjs().format('YYYY-MM-DD')} onChange={(e) => setEdit({ ...edit, due: e.currentTarget.value })} />
        <TextInput label={t('quote.subject')} value={l.subject} onChange={(e) => setEdit({ ...edit, subject: e.currentTarget.value })} />
        <Textarea label={t('quote.message')} description={t('quote.messageHelp')} autosize minRows={8} maxRows={18} value={l.body} onChange={(e) => setEdit({ ...edit, body: e.currentTarget.value })} />
        <Group gap={6}><IconPaperclip size={15} /><Text size="sm">{t('quote.paper')}</Text><Anchor size="sm" href={`/api/budgets/${b.id}/paper/request.docx`}>{t('quote.seePaper')}</Anchor></Group>
        <Paper withBorder p="sm"><Text size="sm" fw={600}>{t('quote.to')}</Text>{who.map((s) => <Text key={s.id} size="sm">{s.name}: {s.email || <Text span c="orange">{t('supplier.noMail')}</Text>}</Text>)}{l.from && <Text size="xs" c="dimmed" mt={4}>{t('quote.from', { email: l.from })}</Text>}</Paper>
        {letter.data && !l.from && <Alert color="blue" variant="light" p="xs"><Text size="sm">{t('quote.connect')} <Anchor component={Link} to="/mail" size="sm">{t('quote.connectLink')}</Anchor></Text></Alert>}
        <Group justify="space-between"><Button variant="subtle" onClick={() => setStep(0)}>{t('common.back')}</Button><Group gap="xs"><Button variant="default" disabled={busy || !items.size} onClick={() => send('other')}>{t('quote.byHand')}</Button><Button loading={busy} disabled={!l.from || noMail.length > 0 || !l.subject.trim() || !l.body.trim() || !items.size} leftSection={<IconMail size={16} />} onClick={() => send('mail')}>{t('quote.send', { count: ids.length })}</Button></Group></Group>
      </Stack>}
      {adding && <SupplierForm s={null} onClose={() => setAdding(false)} onDone={(id) => setChosen((c) => ({ ...c, [id]: '' }))} />}
    </Modal>
  )
}

function Remind({ r, save, onClose }: { r: Request; save: Save; onClose: () => void }) {
  const { t } = useTranslation(), [body, setBody] = useState(`Prezados,\n\nEnviamos em ${day(r.sent_at)} um pedido de orçamento e ainda não recebemos resposta. Conseguem nos enviar a proposta${r.due && !r.late ? ` até ${day(r.due)}` : ''}?\n\nSe não puderem fornecer, basta responder a este e-mail avisando.\n\nObrigado pela atenção.\n\n${r.sent_by}`), [busy, setBusy] = useState(false)
  return <Modal opened onClose={onClose} size="lg" title={t('quote.remindTitle', { name: r.name })}><Stack><Textarea autosize minRows={7} value={body} onChange={(e) => setBody(e.currentTarget.value)} /><Button loading={busy} disabled={!body.trim()} onClick={async () => { setBusy(true); if (await save(changed(`/requests/${r.id}/remind`, 'POST', { body }))) onClose(); setBusy(false) }}>{t('quote.sendTo', { email: r.email })}</Button></Stack></Modal>
}

function Answer({ b, r, me, save, onClose }: { b: Budget; r: Request; me: number; save: Save; onClose: () => void }) {
  const { t } = useTranslation(), p = r.proposal, sup = useSuppliers().data?.find((s) => s.id === r.supplier_id)
  const [v, setV] = useState({ cnpj: p?.cnpj ?? sup?.cnpj ?? '', day: p?.day ?? '', valid: p?.valid ?? '', person: p?.person ?? sup?.contact ?? '', phone: p?.phone ?? sup?.phone ?? '', address: p?.address ?? sup?.address ?? '', delivery: p?.delivery ?? '', notes: p?.notes ?? '' })
  const [total, setTotal] = useState<number | string>(p?.total ?? ''), [prices, setPrices] = useState<Record<number, number | string>>(r.prices), [file, setFile] = useState(r.filename), [read, setRead] = useState<Found | null>(null), [busy, setBusy] = useState(false)
  const items = b.items.filter((i) => r.item_ids.includes(i.id) || i.id in r.prices), sum = items.reduce((s, i) => s + Math.round(Number(prices[i.id] || 0) * i.quantity * 100) / 100, 0)
  const set = (k: keyof typeof v) => (e: { currentTarget: { value: string } }) => setV({ ...v, [k]: e.currentTarget.value })
  const take = (f: File | null, index?: number) => {
    const body = new FormData()
    if (f) body.append('file', f)
    setBusy(true)
    api<{ filename: string; found: Found }>(`/budgets/requests/${r.id}/file${index === undefined ? '' : `?index=${index}`}`, f ? { body } : { method: 'POST' }).then(({ filename, found }) => {
      setFile(filename); setRead(found)
      setV((o) => ({ ...o, cnpj: found.cnpj || o.cnpj, day: found.day || o.day, valid: found.valid || o.valid, phone: o.phone || found.phone }))
      if (found.total) setTotal(found.total)
      setPrices((o) => ({ ...o, ...found.prices }))
    }, oops).finally(() => setBusy(false))
  }
  const done = async () => {
    setBusy(true)
    const ps = Object.fromEntries(Object.entries(prices).filter(([, x]) => Number(x) > 0).map(([k, x]) => [k, Number(x)]))
    if (await save(changed(`/requests/${r.id}/proposal`, 'PUT', { ...v, valid: v.valid || null, total: Number(total) || null, prices: ps }))) onClose()
    setBusy(false)
  }
  const money = { prefix: 'R$ ', decimalSeparator: ',', thousandSeparator: '.', decimalScale: 4, min: 0, hideControls: true } as const
  const off = Number(total) > 0 && Math.abs(Number(total) - sum) > 0.05
  return (
    <Modal opened onClose={onClose} size="xl" title={`${t('quote.proposal')} · ${r.name}`}><Stack>
      <Paper withBorder p="sm"><Group justify="space-between"><Text size="sm">{file || t('quote.dropHelp')}</Text><Group gap="xs">{r.sent_by_id === me && r.reply?.files.map((f) => <Button key={f.index} size="xs" variant="light" loading={busy} leftSection={<IconMail size={14} />} onClick={() => take(null, f.index)}>{f.filename}</Button>)}
        <FileButton onChange={(f) => f && take(f)}>{(props) => <Button {...props} size="xs" variant="default" loading={busy} leftSection={<IconPaperclip size={14} />}>{t('quote.choose')}</Button>}</FileButton></Group></Group></Paper>
      {read && <Alert color={read.read ? 'blue' : 'orange'} variant="light" p="xs">{read.read ? t('quote.readOk', { n: Object.keys(read.prices).length, all: items.length }) : t('quote.readNothing')}</Alert>}
      <Table.ScrollContainer minWidth={480}><Table verticalSpacing={6}><Table.Thead><Table.Tr><Table.Th>{t('budget.itemName')}</Table.Th><Table.Th w={170}>{t('budget.unitPrice')}</Table.Th><Table.Th w={130} ta="right">{t('quote.lineTotal')}</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>{items.map((i) => <Table.Tr key={i.id}><Table.Td><Text size="sm">{i.name}</Text><Text size="xs" c="dimmed">{i.quantity.toLocaleString('pt-BR')} {i.unit}</Text></Table.Td><Table.Td><NumberInput size="xs" {...money} aria-label={`${t('budget.unitPrice')}: ${i.name}`} value={prices[i.id] ?? ''} onChange={(x) => setPrices({ ...prices, [i.id]: x })} /></Table.Td><Table.Td ta="right">{Number(prices[i.id]) > 0 ? brl(Number(prices[i.id]) * i.quantity) : '—'}</Table.Td></Table.Tr>)}
          <Table.Tr><Table.Td fw={600}>{t('quote.sum')}</Table.Td><Table.Td /><Table.Td ta="right" fw={600}>{brl(sum)}</Table.Td></Table.Tr></Table.Tbody></Table></Table.ScrollContainer>
      <SimpleGrid cols={{ base: 1, sm: 3 }}><NumberInput label={t('quote.declared')} {...money} value={total} onChange={setTotal} error={off ? t('quote.sumOff', { by: brl(Math.abs(Number(total) - sum)) }) : undefined} /><TextInput type="date" required label={t('budget.proposalDay')} max={dayjs().format('YYYY-MM-DD')} value={v.day} onChange={set('day')} /><TextInput type="date" label={t('quote.valid')} value={v.valid} onChange={set('valid')} />
        <TextInput label="CNPJ / CPF" value={v.cnpj} onChange={set('cnpj')} /><TextInput label={t('quote.person')} value={v.person} onChange={set('person')} /><TextInput label={t('supplier.phone')} value={v.phone} onChange={set('phone')} /></SimpleGrid>
      <SimpleGrid cols={{ base: 1, sm: 2 }}><TextInput label={t('supplier.address')} value={v.address} onChange={set('address')} /><TextInput label={t('quote.delivery')} value={v.delivery} onChange={set('delivery')} /></SimpleGrid>
      <TextInput label={t('quote.brand')} value={v.notes} onChange={set('notes')} />
      <Group justify="space-between">{r.answered_at ? <Text size="xs" c="dimmed">{fmtDate(r.answered_at)}</Text> : <span />}<Button loading={busy} disabled={!v.day || sum <= 0} onClick={done}>{t('common.save')}</Button></Group>
    </Stack></Modal>
  )
}
