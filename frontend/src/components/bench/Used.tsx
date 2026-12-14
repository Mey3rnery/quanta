// "I used 2.5 g of this": the amount next to an item mentioned in a page. The server takes it from the stock when the page
// is saved (inventory/usage.py); here it is only written down, and what happened is shown.
import { Button, Group, Popover, Select, Text, TextInput, Tooltip, UnstyledButton } from '@mantine/core'
import { IconAlertTriangle, IconCheck, IconScale } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import i18next from 'i18next'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useParams } from 'react-router-dom'
import { api } from '../../api'
import type { InvItem } from '../../pages/inventory/Inventory'
import { measure, show } from '../base/formula'
import { alike } from './chem'

/** `2.5,g,ab12cd`: amount, unit and the id of this mention */
export const usedProp = (amount: number, unit: string) => `${Number(amount.toPrecision(6))},${encodeURIComponent(unit)},${Math.random().toString(36).slice(2, 10).padEnd(8, '0')}`
export function readUsed(used: string): { amount: number; unit: string; key: string } | null {
  const [a, u, key] = used.split(',')
  return key && Number(a) > 0 ? { amount: Number(a), unit: decodeURIComponent(u), key } : null
}
export const sayUsed = (used: string) => { const u = readUsed(used); return u ? `${show(u.amount, i18next.language)} ${u.unit}` : '' }

type Uses = Record<string, { taken: number; unit: string; problem: string }>

export default function Used({ item, used, editable, onChange }: { item: number; used: string; editable: boolean; onChange: (used: string) => void }) {
  const { t } = useTranslation()
  const entry = Number(useParams().entryId)
  const now = readUsed(used)
  const [open, setOpen] = useState(false)
  const uses = useQuery({ queryKey: ['uses', entry], queryFn: () => api<Uses>(`/inventory/uses?entry_id=${entry}`), enabled: !!now && !!entry, staleTime: 5000 })
  const mine = now && uses.data?.[now.key]
  const state = !now ? '' : !mine ? 'waiting' : mine.problem ? 'problem' : 'taken'
  const tip = !now ? t('bench.usedAdd') : state === 'problem' ? t('bench.usedProblem', { why: mine!.problem }) : state === 'taken' ? t('bench.usedTaken', { n: show(mine!.taken, i18next.language), unit: mine!.unit }) : t('bench.usedWaiting')
  const mark = state === 'problem' ? <IconAlertTriangle size={13} /> : state === 'taken' ? <IconCheck size={13} /> : <IconScale size={13} />
  if (!editable) return now ? <Tooltip label={tip} multiline maw={280}><span className="used-mark" data-state={state} contentEditable={false}>{mark}</span></Tooltip> : null
  return (
    <Popover opened={open} onChange={setOpen} position="bottom" withArrow withinPortal trapFocus>
      <Popover.Target>
        <Tooltip label={tip} multiline maw={280} disabled={open}><UnstyledButton component="span" role="button" contentEditable={false} className="used-mark no-print" data-state={state} aria-label={t('bench.usedAdd')} onClick={() => setOpen((v) => !v)}>{mark}</UnstyledButton></Tooltip>
      </Popover.Target>
      <Popover.Dropdown>{open && <Amount item={item} used={used} known={!!mine} problem={mine?.problem ?? ''} onDone={(u) => { setOpen(false); if (u !== used) onChange(u) }} />}</Popover.Dropdown>
    </Popover>
  )
}

function Amount({ item, used, known, problem, onDone }: { item: number; used: string; known: boolean; problem: string; onDone: (used: string) => void }) {
  const { t } = useTranslation()
  const now = readUsed(used)
  const q = useQuery({ queryKey: ['inv-item', item], queryFn: () => api<InvItem>(`/inventory/items/${item}`) })
  const [text, setText] = useState(now ? show(now.amount, i18next.language) : '')
  const [unit, setUnit] = useState(now?.unit ?? '')
  const it = q.data, u = unit || it?.unit || 'g', v = measure(text).v
  const save = () => {
    if (!(v > 0)) return
    // the same mention corrected keeps its id; one that came in a copied page starts its own
    const fresh = usedProp(v, u)
    onDone(now && known ? [...fresh.split(',').slice(0, 2), now.key].join(',') : fresh)
  }
  return (
    <div style={{ width: 240 }}>
      <Text size="xs" c="dimmed" mb={6}>{t('bench.usedHelp')}{it && ` ${t('bench.inStock', { n: show(it.quantity, i18next.language), unit: it.unit })}`}</Text>
      <Group gap={6} wrap="nowrap">
        <TextInput size="xs" autoFocus aria-label={t('inventory.quantity')} inputMode="decimal" value={text} onChange={(e) => setText(e.currentTarget.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); save() } }} style={{ flex: 1 }} />
        <Select size="xs" w={84} aria-label={t('inventory.unit')} allowDeselect={false} comboboxProps={{ withinPortal: false }} value={u} onChange={(x) => x && setUnit(x)} data={[...new Set([...(it ? alike(it.unit, !!it.molar_mass) : []), u])]} />
      </Group>
      {problem && <Text size="xs" c="orange" mt={6}>{problem}</Text>}
      <Group gap={6} mt={8}>
        <Button size="compact-xs" disabled={!(v > 0)} onClick={save}>{t('common.save')}</Button>
        {now && <Button size="compact-xs" variant="subtle" color="gray" onClick={() => onDone('')}>{t('bench.usedRemove')}</Button>}
      </Group>
    </div>
  )
}
