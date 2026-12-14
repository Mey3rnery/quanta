// First visit of a device that entered with a code: logs in as who asked for it, or creates the account of somebody new.
import { Alert, Button, Loader, Paper, PasswordInput, SegmentedControl, Stack, Text, TextInput, Title } from '@mantine/core'
import { useForm } from '@mantine/form'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, type Locale, type User } from '../../api'
import i18n, { setLocale } from '../../i18n'

export default function Join() {
  const { t } = useTranslation(), qc = useQueryClient(), navigate = useNavigate()
  const [params] = useSearchParams(), ticket = params.get('ticket') ?? ''
  const [error, setError] = useState(''), sent = useRef(false)
  const q = useQuery({ queryKey: ['join', ticket], queryFn: () => api<{ kind: 'me' | 'person'; hub: string; lab: string; by: string }>(`/hub/join?ticket=${encodeURIComponent(ticket)}`), retry: false, staleTime: Infinity })
  const form = useForm({
    initialValues: { username: '', full_name: '', email: '', password: '', locale: i18n.language as Locale },
    validate: { password: (v) => (v.length < 8 ? t('auth.passwordHint') : null) },
  })
  const enter = useCallback(async (person?: object) => {
    setError('')
    try {
      const user = await api<User>('/hub/join', { json: { ticket, person } })
      qc.clear()
      qc.setQueryData(['me'], user)
      navigate('/', { replace: true })
    } catch (e) { setError((e as Error).message) }
  }, [ticket, qc, navigate])
  const kind = q.data?.kind
  useEffect(() => { if (kind === 'me' && !sent.current) { sent.current = true; enter() } }, [kind, enter])
  const wrong = error || (q.error as Error | null)?.message
  return (
    <div className="auth-bg">
      <Paper withBorder shadow="md" p="xl" w={440} radius="lg">
        <Stack>
          <Title order={2}>{q.data ? t('hub.welcome', { name: q.data.lab || q.data.hub }) : 'quanta'}</Title>
          {wrong && <Alert color="red">{wrong}</Alert>}
          {wrong && kind !== 'person' && <Button variant="light" onClick={() => navigate('/', { replace: true })}>{t('auth.login')}</Button>}
          {!wrong && kind !== 'person' && <Loader />}
          {kind === 'person' && (
            <form onSubmit={form.onSubmit((v) => enter(v))}><Stack>
              <Text c="dimmed" size="sm" mt={-8}>{t('hub.newAccount', { by: q.data!.by })}</Text>
              <SegmentedControl data={[{ label: 'Português', value: 'pt-BR' }, { label: 'English', value: 'en' }]} value={form.values.locale} onChange={(v) => { form.setFieldValue('locale', v as Locale); setLocale(v as Locale) }} />
              <TextInput label={t('auth.fullName')} required {...form.getInputProps('full_name')} />
              <TextInput label={t('auth.username')} required autoComplete="username" description="ex: maria.silva" {...form.getInputProps('username')} />
              <TextInput label={t('auth.email')} type="email" {...form.getInputProps('email')} />
              <PasswordInput label={t('auth.password')} description={t('auth.passwordHint')} required autoComplete="new-password" {...form.getInputProps('password')} />
              <Button type="submit" loading={form.submitting}>{t('hub.create')}</Button>
            </Stack></form>
          )}
        </Stack>
      </Paper>
    </div>
  )
}
