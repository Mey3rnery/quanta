import { Alert, Button, Paper, PasswordInput, SegmentedControl, Stack, Text, TextInput, Title } from '@mantine/core'
import { useForm } from '@mantine/form'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Locale, type User } from '../api'
import i18n, { setLocale } from '../i18n'

export default function Setup() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [error, setError] = useState<string | null>(null)
  const form = useForm({
    initialValues: { username: '', full_name: '', email: '', password: '', locale: i18n.language as Locale },
    validate: { password: (v) => (v.length < 8 ? t('auth.passwordHint') : null) },
  })

  const submit = form.onSubmit(async (values) => {
    setError(null)
    try {
      const user = await api<User>('/auth/setup', { json: values })
      qc.setQueryData(['me'], user)
    } catch (e) {
      setError(String((e as Error).message))
    }
  })

  return (
    <div className="auth-bg">
      <Paper withBorder shadow="md" p="xl" w={440} radius="lg">
        <form onSubmit={submit}>
          <Stack>
            <Title order={2}>{t('auth.setupTitle')}</Title>
            <Text c="dimmed" size="sm" mt={-8}>
              {t('auth.setupText')}
            </Text>
            <SegmentedControl
              data={[
                { label: 'Português', value: 'pt-BR' },
                { label: 'English', value: 'en' },
              ]}
              value={form.values.locale}
              onChange={(v) => {
                form.setFieldValue('locale', v as Locale)
                setLocale(v as Locale)
              }}
            />
            {error && <Alert color="red">{error}</Alert>}
            <TextInput label={t('auth.fullName')} {...form.getInputProps('full_name')} />
            <TextInput label={t('auth.username')} required autoComplete="username" description="ex: maria.silva" {...form.getInputProps('username')} />
            <TextInput label={t('auth.email')} type="email" {...form.getInputProps('email')} />
            <PasswordInput label={t('auth.password')} description={t('auth.passwordHint')} required autoComplete="new-password" {...form.getInputProps('password')} />
            <Button type="submit" loading={form.submitting} mt="xs">
              {t('auth.setupButton')}
            </Button>
          </Stack>
        </form>
      </Paper>
    </div>
  )
}
