// One cell of the database block, by type of column.
import { ActionIcon, Anchor, Checkbox, Loader, Popover, ScrollArea, Text, TextInput, UnstyledButton } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconPhotoPlus, IconX } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { type ClipboardEvent, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { RefChip, RefIcon, searchRefs } from '../links'
import { type Cell, COLORS, day, type Field, isLink, newId, num, type Option, text } from './model'

export const Tag = ({ o }: { o: Option }) => <span className="base-tag" style={{ background: `var(--mantine-color-${o.color}-light)`, color: `var(--mantine-color-${o.color}-light-color)` }}>{o.name}</span>

/** A cell as it is read. */
export function Shown({ cell, field, said }: { cell: Cell; field: Field; /** the result of a formula */ said?: string }) {
  if (field.type === 'formula') return <span className="base-result">{said}{said && field.unit ? ` ${field.unit}` : ''}</span>
  if (isLink(cell)) return <RefChip {...cell} />
  if (field.type === 'select') { const o = field.options?.find((x) => x.id === cell); return o ? <Tag o={o} /> : null }
  if (field.type === 'check') return <Checkbox size="xs" checked={cell === true} readOnly tabIndex={-1} aria-label={field.name} />
  const s = text(cell, field)
  if (field.type === 'image' && /^\/api\//.test(s)) return <img src={s} alt={field.name} className="base-img" draggable={false} />
  if (/^https?:\/\/\S+$/.test(s)) return <Anchor href={s} target="_blank" rel="noreferrer" size="sm">{s}</Anchor>
  return <span>{s}{field.type === 'number' && field.unit && !Number.isNaN(num(s)) ? ` ${field.unit}` : ''}</span>
}

interface Props { cell: Cell; field: Field; onChange: (c: Cell) => void; onField: (p: Partial<Field>) => void; onPaste?: (clip: string) => void; onEnter?: () => void; autoFocus?: boolean }

function Choice({ cell, field, onChange, onField }: Props) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const options = field.options ?? [], now = options.find((o) => o.id === cell)
  const found = options.filter((o) => o.name.toLowerCase().includes(q.trim().toLowerCase()))
  const set = (c: Cell) => { onChange(c); setOpen(false); setQ('') }
  const create = () => {
    const name = q.trim(), same = options.find((o) => o.name.toLowerCase() === name.toLowerCase())
    if (same || !name) { if (same) set(same.id); return }
    const o = { id: newId(), name, color: COLORS[options.length % COLORS.length] }
    onField({ options: [...options, o] })
    set(o.id)
  }
  return (
    <Popover opened={open} onChange={setOpen} position="bottom-start" withinPortal trapFocus shadow="md">
      <Popover.Target><UnstyledButton className="base-pick" aria-label={field.name} onClick={() => setOpen((v) => !v)}>{now ? <Tag o={now} /> : <span className="base-none">{t('base.choose')}</span>}</UnstyledButton></Popover.Target>
      <Popover.Dropdown p={6} w={220}>
        <TextInput size="xs" placeholder={t('base.findOrNew')} value={q} onChange={(e) => setQ(e.currentTarget.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); create() } }} mb={4} />
        <ScrollArea.Autosize mah={220}>
          {found.map((o) => <UnstyledButton key={o.id} className="base-opt" onClick={() => set(o.id)}><Tag o={o} /></UnstyledButton>)}
          {q.trim() && !options.some((o) => o.name.toLowerCase() === q.trim().toLowerCase()) && <UnstyledButton className="base-opt" onClick={create}>+ {q.trim()}</UnstyledButton>}
          {now && <UnstyledButton className="base-opt" onClick={() => set(undefined)}><Text size="xs" c="dimmed">{t('base.empty')}</Text></UnstyledButton>}
        </ScrollArea.Autosize>
      </Popover.Dropdown>
    </Popover>
  )
}

function LinkTo({ cell, field, onChange }: Props) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const [late] = useDebouncedValue(q, 250)
  const hits = useQuery({ queryKey: ['ref-search', late], queryFn: () => searchRefs(late), enabled: open, staleTime: 30_000 })
  return (
    <span className="base-link">
      {isLink(cell) && <RefChip {...cell} />}
      <Popover opened={open} onChange={setOpen} position="bottom-start" withinPortal trapFocus shadow="md">
        <Popover.Target>
          {isLink(cell)
            ? <ActionIcon variant="subtle" color="gray" size="sm" aria-label={t('base.empty')} onClick={() => onChange(undefined)}><IconX size={12} /></ActionIcon>
            : <UnstyledButton className="base-pick" aria-label={field.name} onClick={() => setOpen((v) => !v)}>{cell ? text(cell, field) : <span className="base-none">{t('base.linkTo')}</span>}</UnstyledButton>}
        </Popover.Target>
        <Popover.Dropdown p={6} w={280}>
          <TextInput size="xs" placeholder={t('base.linkSearch')} value={q} onChange={(e) => setQ(e.currentTarget.value)} mb={4} />
          <ScrollArea.Autosize mah={240}>
            {hits.isPending && <Loader size="xs" />}
            {(hits.data ?? []).filter((h) => h.kind !== 'user').map((h) => (
              <UnstyledButton key={`${h.kind}${h.id}`} className="base-opt" onClick={() => { onChange({ kind: h.kind, id: h.id, label: h.label }); setOpen(false); setQ('') }}>
                <RefIcon kind={h.kind} /> <span>{h.label}</span> <Text span size="xs" c="dimmed">{h.sub}</Text>
              </UnstyledButton>
            ))}
          </ScrollArea.Autosize>
        </Popover.Dropdown>
      </Popover>
    </span>
  )
}

function Picture({ cell, field, onChange }: Props) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const pick = () => {
    const i = document.createElement('input')
    i.type = 'file'
    i.accept = 'image/*'
    i.onchange = async () => {
      const file = i.files?.[0]
      if (!file) return
      const body = new FormData()
      body.append('file', file)
      setBusy(true)
      try { onChange((await api<{ url: string }>('/notebook-files', { body })).url) } catch (e) { notifications.show({ color: 'red', message: (e as Error).message }) } finally { setBusy(false) }
    }
    i.click()
  }
  return (
    <span className="base-link">
      <UnstyledButton className="base-pick" onClick={pick} aria-label={t('base.picture')}>{busy ? <Loader size="xs" /> : cell ? <Shown cell={cell} field={field} /> : <IconPhotoPlus size={16} className="base-none" />}</UnstyledButton>
      {cell && <ActionIcon variant="subtle" color="gray" size="sm" aria-label={t('base.empty')} onClick={() => onChange(undefined)}><IconX size={12} /></ActionIcon>}
    </span>
  )
}

/** A cell that can be changed. */
export function Edited(p: Props) {
  const { cell, field, onChange } = p
  if (field.type === 'select') return <Choice {...p} />
  if (field.type === 'link' || isLink(cell)) return <LinkTo {...p} />
  if (field.type === 'image') return <Picture {...p} />
  if (field.type === 'check') return <Checkbox size="xs" checked={cell === true} onChange={(e) => onChange(e.currentTarget.checked)} aria-label={field.name} />
  const value = typeof cell === 'string' ? cell : ''
  const date = field.type === 'date' && (!value || day(value) === value)
  const wrong = !!value && ((field.type === 'number' && Number.isNaN(num(value))) || (field.type === 'date' && !day(value)))
  const clip = (e: ClipboardEvent) => {
    const s = e.clipboardData.getData('text/plain')
    if (p.onPaste && /[\t\n]/.test(s.replace(/\n$/, ''))) { e.preventDefault(); p.onPaste(s) }
  }
  return (
    <input className="base-input" data-autofocus={p.autoFocus || undefined} data-empty={!value || undefined} type={date ? 'date' : 'text'} inputMode={field.type === 'number' ? 'decimal' : undefined} data-type={field.type} data-wrong={wrong || undefined} aria-label={field.name}
      value={value} onChange={(e) => onChange(e.currentTarget.value || undefined)} onPaste={clip} onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); p.onEnter?.() } }} />
  )
}
