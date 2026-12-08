// Links between the notebook and the rest of the lab: `@` references, "cited in" lists and link pickers.
// The server keeps what each entry cites (notebook/refs.py); these components only show and create links.
import { Anchor, Button, Group, Loader, Modal, Paper, Select, Stack, Text } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconCalendarEvent, IconChartLine, IconFlask, IconMicroscope, IconNotebook, IconPencilPlus, IconUser } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { fmtDate } from '../i18n'
import { useProjects } from '../pages/notebook/EntryList'

export type RefKind = 'item' | 'equipment' | 'dataset' | 'booking' | 'entry' | 'user'
export interface RefHit { kind: RefKind; id: number; label: string; sub?: string; item_kind?: string; data_kind?: string; username?: string }

export const refUrl = (kind: string, id: number) =>
  ({ item: `/inventory/${id}`, equipment: `/equipment/${id}`, dataset: `/data/${id}`, booking: `/bookings/${id}`, entry: `/notebook/entries/${id}` } as Record<string, string>)[kind] ?? '#'

export const REF_ICON: Record<RefKind, typeof IconFlask> = { item: IconFlask, equipment: IconMicroscope, dataset: IconChartLine, booking: IconCalendarEvent, entry: IconNotebook, user: IconUser }

export function RefIcon({ kind, size = 14 }: { kind: string; size?: number }) {
  const I = REF_ICON[kind as RefKind] ?? IconNotebook
  return <I size={size} stroke={1.8} />
}

/** The chip an `@` reference shows in an entry. A link when reading; plain while editing (no navigating away). */
export function RefChip({ kind, id, label, link = true }: { kind: string; id: number; label: string; link?: boolean }) {
  const inner = <><RefIcon kind={kind} size={13} />{label}</>
  return link
    ? <Link to={refUrl(kind, id)} className="ref-chip" data-kind={kind}>{inner}</Link>
    : <span className="ref-chip" data-kind={kind}>{inner}</span>
}

export const searchRefs = (q: string) => api<RefHit[]>(`/refs/search?q=${encodeURIComponent(q)}`)

interface Backlinks {
  entries: { id: number; title: string; author: string; updated_at: string }[]
  datasets: { id: number; title: string; kind: string; filename: string; created_at: string }[]
}

/** "Cited in the notebook" and "linked data" for a sample, equipment, booking, dataset or entry. */
export function Backlinks({ kind, id, showData = true, title }: { kind: RefKind; id: number; showData?: boolean; title?: string }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['backlinks', kind, id], queryFn: () => api<Backlinks>(`/refs/${kind}/${id}`) })
  const entries = q.data?.entries ?? []
  const datasets = showData ? q.data?.datasets ?? [] : []
  return (
    <Paper withBorder p="md">
      <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb={6}>{title ?? t('links.title')}</Text>
      {q.isPending ? <Loader size="xs" /> : (
        <Stack gap={8}>
          <div>
            <Text size="sm" fw={600}>{t('links.citedIn', { n: entries.length })}</Text>
            {entries.length === 0 && <Text size="xs" c="dimmed">{t('links.noneCited')}</Text>}
            {entries.map((e) => (
              <Group key={e.id} gap={6} wrap="nowrap">
                <RefIcon kind="entry" />
                <Anchor component={Link} to={`/notebook/entries/${e.id}`} size="sm" truncate style={{ flex: 1 }}>{e.title}</Anchor>
                <Text size="xs" c="dimmed" style={{ whiteSpace: 'nowrap' }}>{e.author} · {fmtDate(e.updated_at)}</Text>
              </Group>
            ))}
          </div>
          {showData && (
            <div>
              <Text size="sm" fw={600}>{t('links.data', { n: datasets.length })}</Text>
              {datasets.length === 0 && <Text size="xs" c="dimmed">{t('links.noData')}</Text>}
              {datasets.map((d) => (
                <Group key={d.id} gap={6} wrap="nowrap">
                  <RefIcon kind="dataset" />
                  <Anchor component={Link} to={`/data/${d.id}`} size="sm" truncate style={{ flex: 1 }}>{d.title}</Anchor>
                  <Text size="xs" c="dimmed" style={{ whiteSpace: 'nowrap' }}>{t(`data.kinds.${d.kind}`)} · {fmtDate(d.created_at)}</Text>
                </Group>
              ))}
            </div>
          )}
        </Stack>
      )}
    </Paper>
  )
}

/** Pick one thing of a kind (searching as you type), e.g. the sample a dataset was measured on. */
export function RefSelect({ kind, value, onChange, label, disabled }: { kind: RefKind; value: RefHit | null; onChange: (v: RefHit | null) => void; label: string; disabled?: boolean }) {
  const { t } = useTranslation()
  const [search, setSearch] = useState('')
  const [q] = useDebouncedValue(search, 250)
  const [open, setOpen] = useState(false)
  const hits = useQuery({ queryKey: ['ref-search', q], queryFn: () => searchRefs(q), enabled: open, staleTime: 30_000 })
  const options = [...(value ? [value] : []), ...(hits.data ?? []).filter((h) => h.kind === kind && h.id !== value?.id)]
  return (
    <Select label={label} searchable clearable disabled={disabled} placeholder={t('links.pick')} leftSection={<RefIcon kind={kind} />}
      data={options.map((h) => ({ value: String(h.id), label: h.sub ? `${h.label} · ${h.sub}` : h.label }))}
      value={value ? String(value.id) : null} onDropdownOpen={() => setOpen(true)}
      searchValue={search} onSearchChange={setSearch} filter={({ options: o }) => o}
      nothingFoundMessage={hits.isFetching ? '…' : t('links.nothing')}
      onChange={(v) => onChange(v ? options.find((h) => String(h.id) === v) ?? null : null)} />
  )
}

/** "Write it down in the notebook": a new entry that already cites the booking, equipment or sample. */
export function NewEntryButton({ refs, title, projectId }: { refs: RefHit[]; title: string; projectId?: number | null }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const projects = useProjects()
  const [open, setOpen] = useState(false)
  const [pid, setPid] = useState<string | null>(projectId ? String(projectId) : null)
  const go = (p: string) => navigate(`/notebook/projects/${p}/new`, { state: { prefill: { title, refs } } })
  return (
    <>
      <Button variant="default" leftSection={<IconPencilPlus size={16} />} onClick={() => (projectId ? go(String(projectId)) : setOpen(true))}>
        {t('links.newEntry')}
      </Button>
      <Modal opened={open} onClose={() => setOpen(false)} title={t('links.newEntry')}>
        <Stack>
          <Text size="sm" c="dimmed">{t('links.newEntryHelp')}</Text>
          <Select label={t('links.project')} data={(projects.data ?? []).map((p) => ({ value: String(p.id), label: p.name }))} value={pid} onChange={setPid} searchable data-autofocus />
          {projects.data?.length === 0 && <Text size="sm" c="orange">{t('links.noProjects')}</Text>}
          <Button disabled={!pid} onClick={() => pid && go(pid)}>{t('links.continue')}</Button>
        </Stack>
      </Modal>
    </>
  )
}
