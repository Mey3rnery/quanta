import { Skeleton, Stack, Text } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type EntrySummary, type Project } from '../../api'
import { fmtDate } from '../../i18n'
import { chain, PageIcon, useTitle, useTree } from './tree'

/** Pages marked as projects (⋯ › "Use as a project"): what bookings and purchases offer. */
export function useProjects() {
  return useQuery({ queryKey: ['projects'], queryFn: () => api<Project[]>('/projects') })
}

export default function EntryList({ entries, loading, emptyText }: { entries?: EntrySummary[]; loading?: boolean; emptyText?: string }) {
  const { t } = useTranslation()
  const name = useTitle()
  const tree = useTree().data
  if (loading) return <Stack gap={6}>{[0, 1, 2].map((i) => <Skeleton key={i} h={40} radius="md" />)}</Stack>
  if (!entries?.length) return <Text c="dimmed" ta="center" py="xl">{emptyText ?? t('notebook.noEntries')}</Text>
  return (
    <div className="nb-list">
      {entries.map((e) => (
        <Link key={e.id} to={`/notebook/entries/${e.id}`}>
          <PageIcon icon={e.icon} size={19} />
          <div style={{ minWidth: 0, flex: 1 }}>
            <Text size="sm" fw={500} truncate>{name(e.title)} <Text span size="xs" c="dimmed" fw={400}>{chain(tree, e.id).slice(0, -1).map((p) => name(p.title)).join(' / ')}</Text></Text>
            {/* escaped by the server, with <mark> around matches */}
            {e.snippet && <Text size="xs" c="dimmed" truncate><span dangerouslySetInnerHTML={{ __html: e.snippet }} /></Text>}
          </div>
          <Text size="xs" c="dimmed" className="nb-when">{e.author_name} · {fmtDate(e.updated_at)}</Text>
        </Link>
      ))}
    </div>
  )
}
