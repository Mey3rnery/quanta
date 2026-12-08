import { Anchor, Badge, Breadcrumbs, Button, Group, Stack, Text, Title } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { IconPencil, IconPlus } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import ExportMenu from '../../components/ExportMenu'
import { api, type EntrySummary } from '../../api'
import { useAuth } from '../../auth'
import EntryList, { KIND_COLOR, useProjects } from './EntryList'
import ProjectModal from './ProjectModal'

export default function ProjectPage() {
  const { t } = useTranslation()
  const { can } = useAuth()
  const projectId = Number(useParams().projectId)
  const projects = useProjects()
  const project = projects.data?.find((p) => p.id === projectId)
  const [editOpen, editModal] = useDisclosure()
  const entries = useQuery({
    queryKey: ['entries', { project_id: projectId }],
    queryFn: () => api<EntrySummary[]>(`/entries?project_id=${projectId}`),
  })

  if (projects.isPending) return null
  if (!project) return <Text>{t('common.notFound')}</Text>

  return (
    <Stack gap="lg">
      <Breadcrumbs>
        <Anchor component={Link} to="/notebook" size="sm">
          {t('notebook.title')}
        </Anchor>
        <Text size="sm">{project.name}</Text>
      </Breadcrumbs>
      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="sm">
            <Title order={2}>{project.name}</Title>
            <Badge variant="outline" color={KIND_COLOR[project.kind]}>
              {t(`notebook.kinds.${project.kind}`)}
            </Badge>
          </Group>
          {project.description && (
            <Text c="dimmed" mt={4}>
              {project.description}
            </Text>
          )}
        </div>
        {can('member') && (
          <Group>
            <ExportMenu kind="projects" id={project.id} />
            <Button variant="default" leftSection={<IconPencil size={16} />} onClick={editModal.open}>
              {t('common.edit')}
            </Button>
            <Button component={Link} to={`/notebook/projects/${project.id}/new`} leftSection={<IconPlus size={16} />}>
              {t('notebook.newEntry')}
            </Button>
          </Group>
        )}
      </Group>
      <EntryList entries={entries.data} loading={entries.isPending} showProject={false} />
      <ProjectModal key={project.id + project.name} opened={editOpen} onClose={editModal.close} project={project} />
    </Stack>
  )
}
