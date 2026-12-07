import { Button, Modal, SegmentedControl, Stack, Text, Textarea, TextInput } from '@mantine/core'
import { useForm } from '@mantine/form'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { api, type Project, type ProjectKind } from '../../api'

export default function ProjectModal({
  opened,
  onClose,
  project,
}: {
  opened: boolean
  onClose: () => void
  project?: Project
}) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const form = useForm({
    initialValues: {
      name: project?.name ?? '',
      description: project?.description ?? '',
      kind: (project?.kind ?? 'mixed') as ProjectKind,
    },
  })

  const submit = form.onSubmit(async (values) => {
    try {
      const saved = project
        ? await api<Project>(`/projects/${project.id}`, { method: 'PUT', json: values })
        : await api<Project>('/projects', { json: values })
      await qc.invalidateQueries({ queryKey: ['projects'] })
      onClose()
      if (!project) {
        form.reset()
        navigate(`/notebook/projects/${saved.id}`)
      }
    } catch (e) {
      form.setFieldError('name', (e as Error).message)
    }
  })

  return (
    <Modal opened={opened} onClose={onClose} title={project ? t('common.edit') : t('notebook.newProject')}>
      <form onSubmit={submit}>
        <Stack>
          <TextInput label={t('common.name')} required data-autofocus {...form.getInputProps('name')} />
          <div>
            <Text size="sm" fw={500} mb={4}>
              {t('notebook.kind')}
            </Text>
            <SegmentedControl
              fullWidth
              data={(['experimental', 'computational', 'mixed'] as const).map((k) => ({
                value: k,
                label: t(`notebook.kinds.${k}`),
              }))}
              {...form.getInputProps('kind')}
            />
          </div>
          <Textarea label={t('common.description')} autosize minRows={2} {...form.getInputProps('description')} />
          <Button type="submit" loading={form.submitting}>
            {project ? t('common.save') : t('common.create')}
          </Button>
        </Stack>
      </form>
    </Modal>
  )
}
