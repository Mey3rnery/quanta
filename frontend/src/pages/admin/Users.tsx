import {
  ActionIcon,
  Badge,
  Button,
  Group,
  Menu,
  Modal,
  PasswordInput,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core'
import { useForm } from '@mantine/form'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconDots, IconPlus } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Role, type User } from '../../api'
import { useAuth } from '../../auth'

const ROLES: Role[] = ['admin', 'manager', 'member', 'guest']
const ROLE_COLOR: Record<Role, string> = { admin: 'red', manager: 'orange', member: 'indigo', guest: 'gray' }

export default function Users() {
  const { t } = useTranslation()
  const { user: me } = useAuth()
  const qc = useQueryClient()
  const users = useQuery({ queryKey: ['users'], queryFn: () => api<User[]>('/users') })
  const [createOpen, createModal] = useDisclosure()
  const [resetFor, setResetFor] = useState<User | null>(null)

  const update = useMutation({
    mutationFn: ({ id, ...data }: Partial<User> & { id: number; password?: string }) =>
      api<User>(`/users/${id}`, { method: 'PATCH', json: data }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['users'] }),
    onError: (e) => notifications.show({ color: 'red', message: e.message }),
  })

  const roleOptions = ROLES.map((r) => ({ value: r, label: t(`roles.${r}`) }))

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>{t('users.title')}</Title>
        <Button leftSection={<IconPlus size={16} />} onClick={createModal.open}>
          {t('users.new')}
        </Button>
      </Group>

      <Table.ScrollContainer minWidth={640}>
        <Table verticalSpacing="sm" highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('common.name')}</Table.Th>
              <Table.Th>{t('auth.email')}</Table.Th>
              <Table.Th>{t('users.role')}</Table.Th>
              <Table.Th />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {users.data?.map((u) => (
              <Table.Tr key={u.id} opacity={u.active ? 1 : 0.5}>
                <Table.Td>
                  <Text fw={500}>{u.full_name || u.username}</Text>
                  <Text size="xs" c="dimmed" ff="monospace">
                    @{u.username} {!u.active && `· ${t('users.inactive')}`}
                  </Text>
                </Table.Td>
                <Table.Td>{u.email}</Table.Td>
                <Table.Td>
                  {u.id === me.id ? (
                    <Badge color={ROLE_COLOR[u.role]} variant="light">
                      {t(`roles.${u.role}`)}
                    </Badge>
                  ) : (
                    <Select
                      size="xs"
                      w={180}
                      data={roleOptions}
                      value={u.role}
                      allowDeselect={false}
                      onChange={(role) => role && update.mutate({ id: u.id, role: role as Role })}
                    />
                  )}
                </Table.Td>
                <Table.Td>
                  {u.id !== me.id && (
                    <Menu position="bottom-end">
                      <Menu.Target>
                        <ActionIcon variant="subtle" color="gray">
                          <IconDots size={16} />
                        </ActionIcon>
                      </Menu.Target>
                      <Menu.Dropdown>
                        <Menu.Item onClick={() => setResetFor(u)}>{t('users.resetPassword')}</Menu.Item>
                        {u.totp_enabled && (
                          <Menu.Item onClick={async () => {
                            await api(`/users/${u.id}/2fa/reset`, { method: 'POST' })
                            qc.invalidateQueries({ queryKey: ['users'] })
                            notifications.show({ message: t('twofa.resetDone') })
                          }}>{t('twofa.reset')}</Menu.Item>
                        )}
                        <Menu.Item
                          color={u.active ? 'red' : undefined}
                          onClick={() => update.mutate({ id: u.id, active: !u.active })}
                        >
                          {u.active ? t('users.deactivate') : t('users.activate')}
                        </Menu.Item>
                      </Menu.Dropdown>
                    </Menu>
                  )}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>

      <CreateUserModal opened={createOpen} onClose={createModal.close} roleOptions={roleOptions} />

      <Modal opened={!!resetFor} onClose={() => setResetFor(null)} title={`${t('users.resetPassword')}: @${resetFor?.username}`}>
        <ResetPasswordForm
          onSubmit={(password) => {
            update.mutate({ id: resetFor!.id, password }, { onSuccess: () => setResetFor(null) })
          }}
        />
      </Modal>
    </Stack>
  )
}

function ResetPasswordForm({ onSubmit }: { onSubmit: (pw: string) => void }) {
  const { t } = useTranslation()
  const form = useForm({
    initialValues: { password: '' },
    validate: { password: (v) => (v.length < 8 ? t('auth.passwordHint') : null) },
  })
  return (
    <form onSubmit={form.onSubmit((v) => onSubmit(v.password))}>
      <Stack>
        <PasswordInput label={t('profile.newPassword')} description={t('auth.passwordHint')} data-autofocus {...form.getInputProps('password')} />
        <Button type="submit">{t('common.save')}</Button>
      </Stack>
    </form>
  )
}

function CreateUserModal({
  opened,
  onClose,
  roleOptions,
}: {
  opened: boolean
  onClose: () => void
  roleOptions: { value: string; label: string }[]
}) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const form = useForm({
    initialValues: { username: '', full_name: '', email: '', password: '', role: 'member' as Role },
    validate: { password: (v) => (v.length < 8 ? t('auth.passwordHint') : null) },
  })

  const submit = form.onSubmit(async (values) => {
    try {
      await api('/users', { json: values })
      qc.invalidateQueries({ queryKey: ['users'] })
      notifications.show({ color: 'green', message: t('users.created') })
      form.reset()
      onClose()
    } catch (e) {
      form.setFieldError('username', (e as Error).message)
    }
  })

  return (
    <Modal opened={opened} onClose={onClose} title={t('users.new')}>
      <form onSubmit={submit}>
        <Stack>
          <TextInput label={t('auth.fullName')} data-autofocus {...form.getInputProps('full_name')} />
          <TextInput label={t('auth.username')} required {...form.getInputProps('username')} />
          <TextInput label={t('auth.email')} type="email" {...form.getInputProps('email')} />
          <PasswordInput label={t('auth.password')} description={t('auth.passwordHint')} required {...form.getInputProps('password')} />
          <Select
            label={t('users.role')}
            data={roleOptions}
            allowDeselect={false}
            description={t(`roleHelp.${form.values.role}`)}
            {...form.getInputProps('role')}
          />
          <Button type="submit" loading={form.submitting}>
            {t('common.create')}
          </Button>
        </Stack>
      </form>
    </Modal>
  )
}
