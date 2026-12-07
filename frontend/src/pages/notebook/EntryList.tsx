import { Badge, Card, Group, Skeleton, Stack, Text } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type EntrySummary, type Project } from '../../api'
import { fmtDate } from '../../i18n'

export function useProjects() {
  return useQuery({ queryKey: ['projects'], queryFn: () => api<Project[]>('/projects') })
}

export const KIND_COLOR = { experimental: 'orange', computational: 'grape', mixed: 'teal' } as const

export default function EntryList({
  entries,
  loading,
  emptyText,
  showProject = true,
}: {
  entries?: EntrySummary[]
  loading?: boolean
  emptyText?: string
  showProject?: boolean
}) {
  const { t } = useTranslation()
  const projects = useProjects()
  const projectName = (id: number) => projects.data?.find((p) => p.id === id)?.name

  if (loading)
    return (
      <Stack gap="xs">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} h={72} radius="md" />
        ))}
      </Stack>
    )
  if (!entries?.length)
    return (
      <Text c="dimmed" ta="center" py="xl">
        {emptyText ?? t('notebook.noEntries')}
      </Text>
    )

  return (
    <Stack gap="xs">
      {entries.map((e) => (
        <Card key={e.id} withBorder padding="sm" component={Link} to={`/notebook/entries/${e.id}`} className="card-link">
          <Text fw={600}>{e.title}</Text>
          <Group gap={8} mt={4}>
            {showProject && (
              <Text size="xs" c="dimmed">
                {projectName(e.project_id)} ·
              </Text>
            )}
            <Text size="xs" c="dimmed">
              {e.author_name} · {fmtDate(e.updated_at)} · {t('notebook.rev', { n: e.revision })}
            </Text>
            {e.tags.map((tag) => (
              <Badge key={tag} size="xs" variant="light">
                #{tag}
              </Badge>
            ))}
          </Group>
          {e.snippet && (
            <Text size="sm" c="dimmed" mt={6} lineClamp={2}>
              {/* snippet is HTML-escaped by the server, with <mark> around matches */}
              <span dangerouslySetInnerHTML={{ __html: e.snippet }} />
            </Text>
          )}
        </Card>
      ))}
    </Stack>
  )
}
