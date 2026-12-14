import {
  Alert,
  Badge,
  Button,
  CopyButton,
  Group,
  Paper,
  SimpleGrid,
  Stack,
  Text,
  Textarea,
  TextInput,
  Title,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconCheck, IconCopy, IconLink, IconPlugConnected, IconShare } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type InstanceInfo, type Invite, type Peer } from '../../api'

export default function Network() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const me = useQuery({ queryKey: ['instance'], queryFn: () => api<InstanceInfo>('/federation/instance') })
  const peers = useQuery({ queryKey: ['peers'], queryFn: () => api<Peer[]>('/peers') })
  const invites = useQuery({ queryKey: ['invites'], queryFn: () => api<Invite[]>('/federation/invites') })

  const [name, setName] = useState('')
  const [note, setNote] = useState('')
  const [newCode, setNewCode] = useState<string | null>(null)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (me.data) setName(me.data.name)
  }, [me.data])

  const rename = async () => {
    qc.setQueryData(['instance'], await api<InstanceInfo>('/federation/instance', { method: 'PUT', json: { name } }))
    notifications.show({ color: 'green', message: t('common.saved') })
  }

  const generate = async () => {
    const inv = await api<Invite>('/federation/invites', { json: { note } })
    setNewCode(inv.code)
    setNote('')
    qc.invalidateQueries({ queryKey: ['invites'] })
  }

  const connect = async () => {
    setBusy(true)
    setError(null)
    try {
      const p = await api<Peer>('/federation/connect', { json: { code } })
      notifications.show({ color: 'green', message: t('network.connected', { name: p.name }) })
      setCode('')
      qc.invalidateQueries({ queryKey: ['peers'] })
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const setStatus = async (p: Peer, status: Peer['status']) => {
    await api(`/peers/${p.id}`, { method: 'PATCH', json: { status } })
    qc.invalidateQueries({ queryKey: ['peers'] })
  }

  const now = dayjs()

  return (
    <Stack gap="lg" maw={980}>
      <div>
        <Title order={2}>{t('network.title')}</Title>
        <Text c="dimmed" size="sm">
          {t('network.subtitle')}
        </Text>
      </div>

      {me.data && !me.data.public_url.startsWith('https://') && (
        <Alert color="yellow" variant="light">
          {t('network.httpWarning')}
        </Alert>
      )}

      <Paper withBorder p="lg">
        <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb="xs">
          {t('network.thisServer')}
        </Text>
        <Group align="flex-end">
          <TextInput label={t('network.serverName')} value={name} onChange={(e) => setName(e.currentTarget.value)} style={{ flex: 1 }} />
          <Button variant="default" onClick={rename} disabled={!name || name === me.data?.name}>
            {t('common.save')}
          </Button>
        </Group>
        <Text size="xs" c="dimmed" mt={6} ff="monospace">
          {me.data?.public_url}
        </Text>
      </Paper>

      <SimpleGrid cols={{ base: 1, md: 2 }}>
        <Paper withBorder p="lg">
          <Stack gap="sm">
            <Group gap="xs">
              <IconShare size={20} />
              <Title order={4}>{t('network.invite')}</Title>
            </Group>
            <Text size="sm" c="dimmed">
              {t('network.inviteHelp')}
            </Text>
            {newCode ? (
              <>
                <Alert color="green" variant="light">
                  {t('network.codeReady')}
                </Alert>
                <Textarea value={newCode} readOnly autosize minRows={3} ff="monospace" styles={{ input: { fontSize: 12 } }} onFocus={(e) => e.currentTarget.select()} />
                <Group>
                  <CopyButton value={newCode}>
                    {({ copied, copy }) => (
                      <Button onClick={copy} color={copied ? 'green' : undefined} leftSection={copied ? <IconCheck size={16} /> : <IconCopy size={16} />}>
                        {copied ? t('calendarLink.copied') : t('calendarLink.copy')}
                      </Button>
                    )}
                  </CopyButton>
                  <Button variant="subtle" color="gray" onClick={() => setNewCode(null)}>
                    OK
                  </Button>
                </Group>
              </>
            ) : (
              <>
                <TextInput label={t('network.inviteNote')} placeholder={t('network.inviteNotePlaceholder')} value={note} onChange={(e) => setNote(e.currentTarget.value)} />
                <Button onClick={generate} w="fit-content">
                  {t('network.generate')}
                </Button>
              </>
            )}
          </Stack>
        </Paper>

        <Paper withBorder p="lg">
          <Stack gap="sm">
            <Group gap="xs">
              <IconLink size={20} />
              <Title order={4}>{t('network.connect')}</Title>
            </Group>
            <Text size="sm" c="dimmed">
              {t('network.connectHelp')}
            </Text>
            <Textarea
              placeholder={t('network.codePlaceholder')}
              value={code}
              onChange={(e) => setCode(e.currentTarget.value)}
              autosize
              minRows={3}
              ff="monospace"
              styles={{ input: { fontSize: 12 } }}
            />
            {error && <Alert color="red">{error}</Alert>}
            <Button onClick={connect} loading={busy} disabled={!code.trim()} leftSection={<IconPlugConnected size={16} />} w="fit-content">
              {t('network.connect')}
            </Button>
          </Stack>
        </Paper>
      </SimpleGrid>

      <Paper withBorder p="lg">
        <Title order={4} mb="sm">
          {t('network.partners')}
        </Title>
        {peers.data?.length === 0 && <Text c="dimmed">{t('network.noPartners')}</Text>}
        <Stack gap="xs">
          {peers.data?.map((p) => (
            <Group key={p.id} justify="space-between" wrap="nowrap" p="xs" style={{ borderBottom: '1px solid var(--mantine-color-default-border)' }}>
              <div style={{ minWidth: 0 }}>
                <Group gap="xs">
                  <Text fw={600}>{p.name}</Text>
                  <Badge size="sm" color={p.status === 'active' ? 'green' : 'gray'} variant="light">
                    {t(`network.${p.status}`)}
                  </Badge>
                </Group>
                <Text size="xs" c="dimmed" ff="monospace" truncate>
                  {p.url}
                </Text>
                <Text size="xs" c="dimmed">
                  {p.last_seen_at ? t('network.lastSeen', { date: dayjs(p.last_seen_at).format('DD/MM HH:mm') }) : t('network.neverSeen')}
                </Text>
                {p.last_error && (
                  <Text size="xs" c="red">
                    {p.last_error}
                  </Text>
                )}
              </div>
              <Button size="xs" variant="default" onClick={() => setStatus(p, p.status === 'active' ? 'suspended' : 'active')}>
                {p.status === 'active' ? t('network.suspend') : t('network.reactivate')}
              </Button>
            </Group>
          ))}
        </Stack>
      </Paper>

      {invites.data && invites.data.length > 0 && (
        <Paper withBorder p="lg">
          <Title order={4} mb="sm">
            {t('network.invites')}
          </Title>
          <Stack gap={6}>
            {invites.data.map((inv) => {
              const expired = dayjs(inv.expires_at).isBefore(now)
              return (
                <Group key={inv.id} justify="space-between">
                  <Text size="sm">
                    {inv.note || `#${inv.id}`}{' '}
                    <Text span size="xs" c="dimmed">
                      · {dayjs(inv.created_at).format('DD/MM HH:mm')} ·{' '}
                      {inv.used_at ? t('network.used') : expired ? t('network.expired') : t('network.validUntil', { date: dayjs(inv.expires_at).format('DD/MM') })}
                    </Text>
                  </Text>
                  {!inv.used_at && !expired && (
                    <Button
                      size="compact-xs"
                      variant="subtle"
                      color="red"
                      onClick={async () => {
                        await api(`/federation/invites/${inv.id}`, { method: 'DELETE' })
                        qc.invalidateQueries({ queryKey: ['invites'] })
                      }}
                    >
                      {t('network.revoke')}
                    </Button>
                  )}
                </Group>
              )
            })}
          </Stack>
        </Paper>
      )}
    </Stack>
  )
}
