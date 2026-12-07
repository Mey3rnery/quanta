import { Avatar, Badge, Button, Card, Group, Modal, SimpleGrid, Stack, Text, Textarea, TextInput, Title, Tooltip } from '@mantine/core'
import { useForm } from '@mantine/form'
import { useDisclosure } from '@mantine/hooks'
import { IconPlus } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router-dom'
import { api, type Lab } from '../../api'
import { useAuth } from '../../auth'
import { useLabs } from '../../components/common'

export default function Labs() {
  const { t } = useTranslation()
  const { can } = useAuth()
  const labs = useLabs()
  const [opened, modal] = useDisclosure()

  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <div>
          <Title order={2}>{t('labs.title')}</Title>
          <Text c="dimmed" size="sm">
            {t('labs.subtitle')}
          </Text>
        </div>
        {can('admin') && (
          <Button leftSection={<IconPlus size={16} />} onClick={modal.open}>
            {t('labs.new')}
          </Button>
        )}
      </Group>

      {labs.data?.length === 0 && <Text c="dimmed">{can('admin') ? t('labs.noneAdmin') : t('labs.none')}</Text>}

      <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
        {labs.data?.map((lab) => {
          const heads = lab.members.filter((m) => m.role === 'head')
          return (
            <Card key={lab.id} withBorder component={Link} to={`/labs/${lab.id}`} className="card-link">
              <Group justify="space-between" wrap="nowrap">
                <Text fw={700} ff="monospace" c="indigo">
                  {lab.code}
                </Text>
                {lab.my_role && (
                  <Badge size="sm" variant="light">
                    {t(`labs.roles.${lab.my_role}`)}
                  </Badge>
                )}
              </Group>
              <Text fw={600} mt={4}>
                {lab.name}
              </Text>
              {lab.location && (
                <Text size="sm" c="dimmed">
                  {lab.location}
                </Text>
              )}
              <Group mt="sm" gap="xs">
                <Avatar.Group spacing="sm">
                  {lab.members.slice(0, 6).map((m) => (
                    <Tooltip key={m.user_id} label={`${m.name} · ${t(`labs.roles.${m.role}`)}`}>
                      <Avatar size="sm" radius="xl" color={m.role === 'head' ? 'red' : m.role === 'technician' ? 'orange' : 'indigo'}>
                        {m.name.slice(0, 2).toUpperCase()}
                      </Avatar>
                    </Tooltip>
                  ))}
                </Avatar.Group>
                {heads.length > 0 && (
                  <Text size="xs" c="dimmed">
                    {t('labs.roles.head')}: {heads.map((h) => h.name).join(', ')}
                  </Text>
                )}
              </Group>
            </Card>
          )
        })}
      </SimpleGrid>

      <LabModal opened={opened} onClose={modal.close} />
    </Stack>
  )
}

export function LabModal({ opened, onClose, lab }: { opened: boolean; onClose: () => void; lab?: Lab }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const form = useForm({
    initialValues: {
      name: lab?.name ?? '',
      code: lab?.code ?? '',
      location: lab?.location ?? '',
      email: lab?.email ?? '',
      description: lab?.description ?? '',
    },
  })

  const submit = form.onSubmit(async (values) => {
    try {
      const saved = lab
        ? await api<Lab>(`/labs/${lab.id}`, { method: 'PUT', json: values })
        : await api<Lab>('/labs', { json: values })
      await qc.invalidateQueries({ queryKey: ['labs'] })
      qc.invalidateQueries({ queryKey: ['lab', saved.id] })
      onClose()
      if (!lab) {
        form.reset()
        navigate(`/labs/${saved.id}`)
      }
    } catch (e) {
      form.setFieldError('name', (e as Error).message)
    }
  })

  return (
    <Modal opened={opened} onClose={onClose} title={lab ? t('common.edit') : t('labs.new')}>
      <form onSubmit={submit}>
        <Stack>
          <TextInput label={t('common.name')} placeholder="Laboratório de Materiais Magnéticos" required data-autofocus {...form.getInputProps('name')} />
          <TextInput label={t('labs.code')} placeholder="LMM" required maxLength={32} {...form.getInputProps('code')} />
          <TextInput label={t('labs.location')} placeholder="Bloco C, sala 104" {...form.getInputProps('location')} />
          <TextInput label={t('labs.email')} type="email" {...form.getInputProps('email')} />
          <Textarea label={t('common.description')} autosize minRows={2} {...form.getInputProps('description')} />
          <Button type="submit" loading={form.submitting}>
            {lab ? t('common.save') : t('common.create')}
          </Button>
        </Stack>
      </form>
    </Modal>
  )
}
