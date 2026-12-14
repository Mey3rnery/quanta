import {
  Button,
  Paper,
  PasswordInput,
  SegmentedControl,
  Stack,
  Text,
  TextInput,
  Title,
  useMantineColorScheme,
  type MantineColorScheme,
} from '@mantine/core'
import { useForm } from '@mantine/form'
import { notifications } from '@mantine/notifications'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api, type Locale, type User } from '../api'
import { useAuth } from '../auth'
import CalendarLinkCard from '../components/CalendarLinkCard'
import ChatEmailCard from '../components/ChatEmailCard'
import TwoFactorCard from '../components/TwoFactorCard'
import GivePages from '../components/GivePages'
import InstallCard from '../components/InstallCard'

export default function Profile() {
  const { t } = useTranslation()
  const { user } = useAuth()
  const qc = useQueryClient()
  const { colorScheme, setColorScheme } = useMantineColorScheme()

  const profile = useForm({ initialValues: { full_name: user.full_name, email: user.email } })
  const pwd = useForm({
    initialValues: { current: '', new: '' },
    validate: { new: (v) => (v.length < 8 ? t('auth.passwordHint') : null) },
  })

  const patch = async (data: Partial<User>) => {
    const updated = await api<User>('/auth/me', { method: 'PATCH', json: data })
    qc.setQueryData(['me'], updated)
  }

  return (
    <Stack maw={560} gap="lg">
      <Title order={2}>{t('profile.title')}</Title>

      <Paper withBorder p="lg">
        <Stack>
          <div>
            <Text size="sm" fw={500} mb={4}>
              {t('profile.language')}
            </Text>
            <SegmentedControl
              data={[
                { label: 'Português', value: 'pt-BR' },
                { label: 'English', value: 'en' },
              ]}
              value={user.locale}
              onChange={(v) => patch({ locale: v as Locale })}
            />
          </div>
          <div>
            <Text size="sm" fw={500} mb={4}>
              {t('profile.theme')}
            </Text>
            <SegmentedControl
              data={[
                { label: t('profile.light'), value: 'light' },
                { label: t('profile.dark'), value: 'dark' },
                { label: t('profile.auto'), value: 'auto' },
              ]}
              value={colorScheme}
              onChange={(v) => setColorScheme(v as MantineColorScheme)}
            />
          </div>
        </Stack>
      </Paper>

      <CalendarLinkCard />

      <ChatEmailCard />

      <Paper withBorder p="lg">
        <form
          onSubmit={profile.onSubmit(async (v) => {
            await patch(v)
            notifications.show({ message: t('common.saved'), color: 'green' })
          })}
        >
          <Stack>
            <TextInput label={t('auth.username')} value={user.username} disabled />
            <TextInput label={t('auth.fullName')} {...profile.getInputProps('full_name')} />
            <TextInput label={t('auth.email')} type="email" {...profile.getInputProps('email')} />
            <Button type="submit" w="fit-content">
              {t('common.save')}
            </Button>
          </Stack>
        </form>
      </Paper>

      <Paper withBorder p="lg">
        <form
          onSubmit={pwd.onSubmit(async (v) => {
            try {
              await api('/auth/password', { json: v })
              pwd.reset()
              notifications.show({ message: t('profile.passwordChanged'), color: 'green' })
            } catch (e) {
              pwd.setFieldError('current', (e as Error).message)
            }
          })}
        >
          <Stack>
            <Title order={4}>{t('profile.changePassword')}</Title>
            <PasswordInput label={t('profile.currentPassword')} autoComplete="current-password" {...pwd.getInputProps('current')} />
            <PasswordInput label={t('profile.newPassword')} description={t('auth.passwordHint')} autoComplete="new-password" {...pwd.getInputProps('new')} />
            <Button type="submit" variant="default" w="fit-content">
              {t('profile.changePassword')}
            </Button>
          </Stack>
        </form>
      </Paper>

      <TwoFactorCard />

      {user.role !== 'guest' && (
        <Paper withBorder p="lg">
          <Stack>
            <Title order={4}>{t('give.title')}</Title>
            <Text size="sm" c="dimmed">{t('give.short')}</Text>
            <GivePages />
          </Stack>
        </Paper>
      )}

      <InstallCard />
    </Stack>
  )
}
