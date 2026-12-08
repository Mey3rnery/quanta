import { Alert, Button, Group, Paper, PasswordInput, Stack, Text, TextInput, Title } from '@mantine/core'
import { useForm } from '@mantine/form'
import { IconFlask } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError, type User } from '../api'

export default function Login() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [error, setError] = useState<string | null>(null)
  const form = useForm({ initialValues: { username: '', password: '', code: '' } })
  // with two-factor login on, the server answers "totp_required" and the page asks for the app's code
  const [needCode, setNeedCode] = useState(false)

  const submit = form.onSubmit(async (values) => {
    setError(null)
    try {
      const user = await api<User>('/auth/login', { json: values })
      qc.setQueryData(['me'], user)
    } catch (e) {
      if (e instanceof ApiError && e.message === 'totp_required') { setNeedCode(true); return }
      setError(e instanceof ApiError && e.status === 401 ? (needCode ? t('auth.badCode') : t('auth.invalid')) : e instanceof Error ? e.message : String(e))
    }
  })

  return (
    <div className="auth-bg">
      <Paper withBorder shadow="md" p="xl" w={380} radius="lg">
        <form onSubmit={submit}>
          <Stack>
            <Group gap={8} className="brand">
              <IconFlask size={28} />
              <Title order={2} ff="monospace">
                quanta
              </Title>
            </Group>
            <Text c="dimmed" size="sm" mt={-8}>
              {t('app.tagline')}
            </Text>
            {error && <Alert color="red">{error}</Alert>}
            <TextInput label={t('auth.username')} autoFocus autoComplete="username" required {...form.getInputProps('username')} />
            <PasswordInput label={t('auth.password')} autoComplete="current-password" required {...form.getInputProps('password')} />
            {needCode && (
              <TextInput label={t('auth.code')} description={t('auth.codeHelp')} autoFocus autoComplete="one-time-code" inputMode="numeric"
                required {...form.getInputProps('code')} />
            )}
            <Button type="submit" loading={form.submitting} fullWidth mt="xs">
              {t('auth.login')}
            </Button>
          </Stack>
        </form>
      </Paper>
    </div>
  )
}
