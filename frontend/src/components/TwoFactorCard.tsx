// Two-factor login (Profile): scan the QR code with an authenticator app, type the first code, keep the recovery codes.
import { Alert, Badge, Button, Code, Group, Paper, PasswordInput, SimpleGrid, Stack, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconShieldLock } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import QRCode from 'qrcode'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { useAuth } from '../auth'

export default function TwoFactorCard() {
  const { t } = useTranslation()
  const { user } = useAuth()
  const qc = useQueryClient()
  const [setup, setSetup] = useState<{ secret: string; svg: string } | null>(null)
  const [code, setCode] = useState('')
  const [codes, setCodes] = useState<string[] | null>(null)
  const [pwd, setPwd] = useState('')
  const [busy, setBusy] = useState(false)
  const fail = (e: unknown) => notifications.show({ color: 'red', message: (e as Error).message })
  const refresh = () => qc.invalidateQueries({ queryKey: ['me'] })

  const start = async () => {
    try {
      const r = await api<{ secret: string; uri: string }>('/auth/2fa/setup', { method: 'POST' })
      setSetup({ secret: r.secret, svg: await QRCode.toString(r.uri, { type: 'svg', margin: 1, errorCorrectionLevel: 'M' }) })
    } catch (e) { fail(e) }
  }
  const enable = async () => {
    setBusy(true)
    try {
      const r = await api<{ recovery_codes: string[] }>('/auth/2fa/enable', { json: { code } })
      setCodes(r.recovery_codes); setSetup(null); setCode(''); refresh()
    } catch (e) { fail(e) } finally { setBusy(false) }
  }
  const disable = async () => {
    setBusy(true)
    try {
      await api('/auth/2fa/disable', { json: { password: pwd } })
      setPwd(''); setCodes(null); refresh()
      notifications.show({ message: t('twofa.off') })
    } catch (e) { fail(e) } finally { setBusy(false) }
  }

  return (
    <Paper withBorder p="lg">
      <Stack>
        <Group justify="space-between">
          <Title order={4}>{t('twofa.title')}</Title>
          <Badge color={user.totp_enabled ? 'green' : 'gray'} variant="light" leftSection={<IconShieldLock size={12} />}>
            {user.totp_enabled ? t('twofa.on') : t('twofa.offBadge')}
          </Badge>
        </Group>
        <Text size="sm" c="dimmed">{t('twofa.help')}</Text>

        {codes && (
          <Alert color="yellow" title={t('twofa.codesTitle')}>
            <Text size="sm" mb="xs">{t('twofa.codesHelp')}</Text>
            <SimpleGrid cols={2} spacing={4}>{codes.map((c) => <Code key={c}>{c}</Code>)}</SimpleGrid>
          </Alert>
        )}

        {!user.totp_enabled && !setup && <Button w="fit-content" onClick={start}>{t('twofa.turnOn')}</Button>}

        {setup && (
          <Stack gap="xs">
            <Text size="sm">{t('twofa.scan')}</Text>
            <div style={{ width: 180, height: 180, background: '#fff', padding: 6, borderRadius: 8 }} dangerouslySetInnerHTML={{ __html: setup.svg }} />
            <Text size="xs" c="dimmed">{t('twofa.manual')} <Code>{setup.secret}</Code></Text>
            <Group align="flex-end">
              <TextInput label={t('twofa.firstCode')} value={code} onChange={(e) => setCode(e.currentTarget.value)} inputMode="numeric" autoComplete="one-time-code" w={160} />
              <Button onClick={enable} loading={busy} disabled={code.replace(/\D/g, '').length !== 6}>{t('twofa.confirm')}</Button>
              <Button variant="subtle" onClick={() => setSetup(null)}>{t('common.cancel')}</Button>
            </Group>
          </Stack>
        )}

        {user.totp_enabled && (
          <Group align="flex-end">
            <PasswordInput label={t('twofa.disableWith')} value={pwd} onChange={(e) => setPwd(e.currentTarget.value)} autoComplete="current-password" w={240} />
            <Button variant="default" color="red" onClick={disable} loading={busy} disabled={!pwd}>{t('twofa.turnOff')}</Button>
          </Group>
        )}
      </Stack>
    </Paper>
  )
}
