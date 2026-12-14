// Electronic signatures on a notebook entry (notebook/signing.py): the author signs a revision, a colleague
// witnesses it. Signing asks for the password again (and the 2FA code when the person uses it).
import { ActionIcon, Alert, Badge, Button, Group, Modal, PasswordInput, Select, Stack, Text, Textarea, TextInput, Tooltip } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconClockCheck, IconSignature, IconUserCheck } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type User } from '../api'
import { useAuth } from '../auth'
import { fmtDate } from '../i18n'

export interface Sig {
  id: number; revision: number; role: 'author' | 'witness'; status: 'pending' | 'signed' | 'declined'
  user_id: number | null; username: string; name: string; meaning: string; note: string
  signed_at: string | null; created_at: string; sig_hash: string; timestamped: boolean; tsa_time: string | null; warning?: string | null
}

function SignModal({ opened, onClose, title, onSign }: { opened: boolean; onClose: () => void; title: string; onSign: (body: { password: string; code: string; meaning: string }) => Promise<void> }) {
  const { t } = useTranslation()
  const { user } = useAuth()
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [meaning, setMeaning] = useState('')
  const [busy, setBusy] = useState(false)
  const go = async () => {
    setBusy(true)
    try { await onSign({ password, code, meaning }); setPassword(''); setCode(''); setMeaning(''); onClose() }
    catch (e) { notifications.show({ color: 'red', message: (e as Error).message }) }
    finally { setBusy(false) }
  }
  return (
    <Modal opened={opened} onClose={onClose} title={title}>
      <Stack>
        <Text size="sm" c="dimmed">{t('sign.help')}</Text>
        <TextInput label={t('sign.meaning')} description={t('sign.meaningHelp')} value={meaning} onChange={(e) => setMeaning(e.currentTarget.value)} maxLength={200} />
        <PasswordInput label={t('sign.password')} value={password} onChange={(e) => setPassword(e.currentTarget.value)} autoComplete="current-password" data-autofocus />
        {user.totp_enabled && <TextInput label={t('auth.code')} value={code} onChange={(e) => setCode(e.currentTarget.value)} inputMode="numeric" autoComplete="one-time-code" />}
        <Button leftSection={<IconSignature size={16} />} onClick={go} loading={busy} disabled={!password}>{t('sign.confirm')}</Button>
      </Stack>
    </Modal>
  )
}

/** Sidebar section of the entry page: who signed which revision, and the buttons to sign / ask a witness. */
export function Signatures({ entryId, head, isAuthor, beforeSign }: { entryId: number; head: number; isAuthor: boolean; beforeSign?: () => Promise<unknown> }) {
  const { t } = useTranslation()
  const { user } = useAuth()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['signatures', entryId], queryFn: () => api<Sig[]>(`/entries/${entryId}/signatures`) })
  const users = useQuery({ queryKey: ['users'], queryFn: () => api<User[]>('/users'), enabled: isAuthor })
  const [signing, setSigning] = useState<'author' | number | null>(null)
  const [asking, setAsking] = useState(false)
  const [witness, setWitness] = useState<string | null>(null)
  const sigs = q.data ?? []
  const refresh = () => { qc.invalidateQueries({ queryKey: ['signatures', entryId] }); qc.invalidateQueries({ queryKey: ['signatures-pending'] }) }
  const done = (s: Sig) => {
    notifications.show({ color: s.warning ? 'yellow' : 'green', message: s.warning || t('sign.done') })
    refresh()
  }
  const headSigned = sigs.some((s) => s.role === 'author' && s.status === 'signed' && s.revision === head)
  const lastSigned = Math.max(0, ...sigs.filter((s) => s.role === 'author' && s.status === 'signed').map((s) => s.revision))
  const mine = sigs.find((s) => s.status === 'pending' && s.user_id === user.id)
  const signRevs = [...new Set(sigs.map((s) => s.revision))].sort((a, b) => b - a)

  const [declining, setDeclining] = useState<Sig | null>(null)
  const [why, setWhy] = useState('')
  const decline = async () => {
    await api(`/signatures/${declining!.id}/decline`, { json: { note: why } })
    setDeclining(null); setWhy(''); refresh()
  }

  return (
    <section>
      <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb={6}>{t('sign.title')}</Text>
      <Stack gap={8}>
        {mine && (
          <Alert color="blue" p="xs" icon={<IconUserCheck size={16} />}>
            <Text size="sm">{t('sign.asked', { n: mine.revision })}</Text>
            <Group gap="xs" mt={6}>
              <Button size="xs" onClick={() => setSigning(mine.id)}>{t('sign.witnessSign')}</Button>
              <Button size="xs" variant="subtle" color="red" onClick={() => setDeclining(mine)}>{t('sign.decline')}</Button>
            </Group>
          </Alert>
        )}
        {sigs.length === 0 && <Text size="sm" c="dimmed">{t('sign.none')}</Text>}
        {signRevs.map((rev) => (
          <div key={rev}>
            <Text size="xs" c="dimmed">{t('notebook.rev', { n: rev })}</Text>
            {sigs.filter((s) => s.revision === rev).map((s) => (
              <Group key={s.id} gap={6} wrap="nowrap" align="flex-start">
                <Badge size="xs" variant="light" color={s.status === 'signed' ? (s.role === 'author' ? 'blue' : 'teal') : s.status === 'pending' ? 'gray' : 'red'} mt={3}>
                  {t(`sign.roles.${s.role}`)}
                </Badge>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <Text size="sm">{s.name} {s.status !== 'signed' && <Text span size="xs" c="dimmed">· {t(`sign.status.${s.status}`)}</Text>}</Text>
                  {s.status === 'signed' && <Text size="xs" c="dimmed">{fmtDate(s.signed_at!)} · {s.meaning}</Text>}
                  {s.status === 'declined' && s.note && <Text size="xs" c="red">{s.note}</Text>}
                  {s.status === 'signed' && <Text className="hash" title={s.sig_hash}>{s.sig_hash.slice(0, 16)}…</Text>}
                </div>
                {s.timestamped && (
                  <Tooltip label={t('sign.stamped', { date: fmtDate(s.tsa_time!) })}>
                    <ActionIcon variant="subtle" size="sm" color="green" component="a" href={`/api/signatures/${s.id}/tsr`}>
                      <IconClockCheck size={15} />
                    </ActionIcon>
                  </Tooltip>
                )}
              </Group>
            ))}
          </div>
        ))}
        {lastSigned > 0 && lastSigned < head && <Text size="xs" c="orange">{t('sign.newerRev', { signed: lastSigned, head })}</Text>}
        {isAuthor && !headSigned && (
          <Button size="xs" variant="light" leftSection={<IconSignature size={14} />} onClick={async () => { if ((await beforeSign?.()) !== false) setSigning('author') }}>{t('sign.sign', { n: head })}</Button>
        )}
        {isAuthor && headSigned && (
          <Button size="xs" variant="default" leftSection={<IconUserCheck size={14} />} onClick={() => setAsking(true)}>{t('sign.askWitness')}</Button>
        )}
        {sigs.some((s) => s.timestamped) && (
          <Text size="xs" c="dimmed">{t('sign.verifyHint')}</Text>
        )}
      </Stack>

      <SignModal opened={signing !== null} onClose={() => setSigning(null)} title={signing === 'author' ? t('sign.sign', { n: head }) : t('sign.witnessSign')}
        onSign={async (body) => done(await api<Sig>(signing === 'author' ? `/entries/${entryId}/sign` : `/signatures/${signing}/sign`, { json: body }))} />
      <Modal opened={declining !== null} onClose={() => setDeclining(null)} title={t('sign.decline')}>
        <Stack>
          <Textarea label={t('sign.declineWhy')} value={why} onChange={(e) => setWhy(e.currentTarget.value)} autosize minRows={2} maxLength={500} data-autofocus />
          <Button color="red" variant="light" onClick={decline}>{t('sign.decline')}</Button>
        </Stack>
      </Modal>
      <Modal opened={asking} onClose={() => setAsking(false)} title={t('sign.askWitness')}>
        <Stack>
          <Text size="sm" c="dimmed">{t('sign.askHelp')}</Text>
          <Select searchable label={t('sign.witness')} value={witness} onChange={setWitness} data-autofocus
            data={(users.data ?? []).filter((u) => u.id !== user.id && u.active && u.role !== 'guest').map((u) => ({ value: String(u.id), label: `${u.full_name || u.username} (@${u.username})` }))} />
          <Button disabled={!witness} onClick={async () => {
            try {
              await api(`/entries/${entryId}/witnesses`, { json: { user_id: Number(witness) } })
              notifications.show({ color: 'green', message: t('sign.asked_ok') })
              setAsking(false); setWitness(null); refresh()
            } catch (e) { notifications.show({ color: 'red', message: (e as Error).message }) }
          }}>{t('sign.send')}</Button>
        </Stack>
      </Modal>
    </section>
  )
}
