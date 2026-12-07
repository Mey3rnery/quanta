import { Badge, Button, Card, Group, SimpleGrid, Stack, Text, TextInput, Title } from '@mantine/core'
import { useDebouncedValue, useDisclosure } from '@mantine/hooks'
import { IconPlus, IconSearch } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router-dom'
import { api, qs, type EntrySummary } from '../../api'
import { useAuth } from '../../auth'
import EntryList, { KIND_COLOR, useProjects } from './EntryList'
import ProjectModal from './ProjectModal'

export default function NotebookHome() {
  const { t } = useTranslation()
  const { can } = useAuth()
  const [params, setParams] = useSearchParams()
  const q = params.get('q') ?? ''
  const tag = params.get('tag') ?? ''
  const [debouncedQ] = useDebouncedValue(q, 250)
  const [modalOpen, modal] = useDisclosure()
  const projects = useProjects()
  const entries = useQuery({
    queryKey: ['entries', { q: debouncedQ, tag }],
    queryFn: () => api<EntrySummary[]>('/entries' + qs({ q: debouncedQ, tag })),
  })

  const setParam = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <div>
          <Title order={2}>{t('notebook.title')}</Title>
          <Text c="dimmed" size="sm">
            {t('notebook.subtitle')}
          </Text>
        </div>
        {can('member') && (
          <Button leftSection={<IconPlus size={16} />} onClick={modal.open}>
            {t('notebook.newProject')}
          </Button>
        )}
      </Group>

      <section>
        <Title order={5} mb="xs">
          {t('notebook.projects')}
        </Title>
        {projects.data?.length === 0 ? (
          <Text c="dimmed">{t('notebook.noProjects')}</Text>
        ) : (
          <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
            {projects.data?.map((p) => (
              <Card key={p.id} withBorder padding="md" component={Link} to={`/notebook/projects/${p.id}`} className="card-link">
                <Group justify="space-between" wrap="nowrap">
                  <Text fw={600} truncate>
                    {p.name}
                  </Text>
                  <Badge size="xs" variant="outline" color={KIND_COLOR[p.kind]}>
                    {t(`notebook.kinds.${p.kind}`)}
                  </Badge>
                </Group>
                <Text size="sm" c="dimmed" lineClamp={2} mt={4} mih={20}>
                  {p.description}
                </Text>
                <Text size="xs" c="dimmed" mt="xs">
                  {t('notebook.entries', { count: p.entry_count })}
                </Text>
              </Card>
            ))}
          </SimpleGrid>
        )}
      </section>

      <section>
        <TextInput
          leftSection={<IconSearch size={16} />}
          placeholder={t('notebook.searchPlaceholder')}
          value={q}
          onChange={(e) => setParam('q', e.currentTarget.value)}
          mb="sm"
          size="md"
        />
        {tag && (
          <Badge size="lg" variant="light" mb="sm" rightSection={<span style={{ cursor: 'pointer' }} onClick={() => setParam('tag', '')}>×</span>}>
            #{tag}
          </Badge>
        )}
        {debouncedQ && (
          <Text size="sm" c="dimmed" mb="xs">
            {t('notebook.results', { count: entries.data?.length ?? 0, q: debouncedQ })}
          </Text>
        )}
        <EntryList entries={entries.data} loading={entries.isPending} />
      </section>

      <ProjectModal opened={modalOpen} onClose={modal.close} />
    </Stack>
  )
}
