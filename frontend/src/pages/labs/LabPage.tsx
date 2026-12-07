import {
  ActionIcon,
  Anchor,
  Breadcrumbs,
  Button,
  Group,
  Modal,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Table,
  Text,
  Title,
  Tooltip,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconPencil, IconPlus, IconTrash } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { api, type Equipment, type Lab, type LabRole } from '../../api'
import { useAuth } from '../../auth'
import { EquipmentBadge, useUsers } from '../../components/common'
import { LabModal } from './Labs'

const ROLES: LabRole[] = ['head', 'technician', 'member']

export default function LabPage() {
  const { t } = useTranslation()
  const { can } = useAuth()
  const qc = useQueryClient()
  const id = Number(useParams().labId)
  const lab = useQuery({ queryKey: ['lab', id], queryFn: () => api<Lab>(`/labs/${id}`) })
  const equipment = useQuery({ queryKey: ['equipment', { lab_id: id }], queryFn: () => api<Equipment[]>(`/equipment?lab_id=${id}`) })
  const users = useUsers()
  const [editOpen, edit] = useDisclosure()
  const [addOpen, add] = useDisclosure()
  const [newUser, setNewUser] = useState<string | null>(null)
  const [newRole, setNewRole] = useState<LabRole>('member')

  if (!lab.data) return null
  const l = lab.data
  const manage = can('admin') || l.my_role === 'head'
  const roleOptions = ROLES.map((r) => ({ value: r, label: t(`labs.roles.${r}`) }))

  const setMember = async (user_id: number, role: LabRole) => {
    try {
      const updated = await api<Lab>(`/labs/${id}/members`, { method: 'PUT', json: { user_id, role } })
      qc.setQueryData(['lab', id], updated)
      qc.invalidateQueries({ queryKey: ['labs'] })
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  const removeMember = async (user_id: number) => {
    try {
      const updated = await api<Lab>(`/labs/${id}/members/${user_id}`, { method: 'DELETE' })
      qc.setQueryData(['lab', id], updated)
      qc.invalidateQueries({ queryKey: ['labs'] })
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }

  const candidates = (users.data ?? [])
    .filter((u) => u.active && !l.members.some((m) => m.user_id === u.id))
    .map((u) => ({ value: String(u.id), label: `${u.full_name || u.username} (@${u.username})` }))

  return (
    <Stack gap="lg">
      <Breadcrumbs>
        <Anchor component={Link} to="/labs" size="sm">
          {t('labs.title')}
        </Anchor>
        <Text size="sm">{l.code}</Text>
      </Breadcrumbs>

      <Group justify="space-between" align="flex-start">
        <div>
          <Group gap="sm">
            <Text fw={700} ff="monospace" c="indigo" size="xl">
              {l.code}
            </Text>
            <Title order={2}>{l.name}</Title>
          </Group>
          <Text c="dimmed" size="sm">
            {[l.location, l.email].filter(Boolean).join(' · ')}
          </Text>
          {l.description && <Text mt="xs">{l.description}</Text>}
        </div>
        {manage && (
          <Button variant="default" leftSection={<IconPencil size={16} />} onClick={edit.open}>
            {t('common.edit')}
          </Button>
        )}
      </Group>

      <Paper withBorder p="md">
        <Group justify="space-between" mb="sm">
          <Title order={4}>{t('labs.members')}</Title>
          {manage && (
            <Button size="xs" variant="light" leftSection={<IconPlus size={14} />} onClick={add.open}>
              {t('labs.addMember')}
            </Button>
          )}
        </Group>
        <Table.ScrollContainer minWidth={520}>
          <Table verticalSpacing="xs">
            <Table.Tbody>
              {l.members.map((m) => (
                <Table.Tr key={m.user_id}>
                  <Table.Td>
                    <Text fw={500}>{m.name}</Text>
                    <Text size="xs" c="dimmed">
                      @{m.username} {m.email && `· ${m.email}`}
                    </Text>
                  </Table.Td>
                  <Table.Td w={200}>
                    {manage ? (
                      <Select size="xs" data={roleOptions} value={m.role} allowDeselect={false} onChange={(r) => r && setMember(m.user_id, r as LabRole)} />
                    ) : (
                      <Text size="sm">{t(`labs.roles.${m.role}`)}</Text>
                    )}
                  </Table.Td>
                  <Table.Td w={40}>
                    {manage && (
                      <Tooltip label={t('labs.remove')}>
                        <ActionIcon variant="subtle" color="red" onClick={() => removeMember(m.user_id)}>
                          <IconTrash size={16} />
                        </ActionIcon>
                      </Tooltip>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Paper>

      <section>
        <Group justify="space-between" mb="sm">
          <Title order={4}>{t('equipment.title')}</Title>
          {(manage || l.my_role === 'technician') && (
            <Button size="xs" component={Link} to={`/equipment/new?lab=${l.id}`} leftSection={<IconPlus size={14} />}>
              {t('equipment.new')}
            </Button>
          )}
        </Group>
        <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
          {equipment.data?.map((e) => (
            <Paper key={e.id} withBorder p="sm" component={Link} to={`/equipment/${e.id}`} className="card-link">
              <Group justify="space-between" wrap="nowrap">
                <Text fw={600} truncate>
                  {e.name}
                </Text>
                <EquipmentBadge status={e.status} />
              </Group>
              <Text size="xs" c="dimmed">
                {[e.category, e.manufacturer, e.model].filter(Boolean).join(' · ')}
              </Text>
            </Paper>
          ))}
        </SimpleGrid>
        {equipment.data?.length === 0 && <Text c="dimmed">{t('equipment.none')}</Text>}
      </section>

      <LabModal key={l.id + l.name + l.code} opened={editOpen} onClose={edit.close} lab={l} />
      <Modal opened={addOpen} onClose={add.close} title={t('labs.addMember')}>
        <Stack>
          <Select label={t('labs.user')} data={candidates} value={newUser} onChange={setNewUser} searchable data-autofocus />
          <Select
            label={t('users.role')}
            data={roleOptions}
            value={newRole}
            allowDeselect={false}
            onChange={(r) => r && setNewRole(r as LabRole)}
            description={t(`labs.roleHelp.${newRole}`)}
          />
          <Button
            disabled={!newUser}
            onClick={async () => {
              await setMember(Number(newUser), newRole)
              setNewUser(null)
              add.close()
            }}
          >
            {t('labs.addMember')}
          </Button>
        </Stack>
      </Modal>
    </Stack>
  )
}
