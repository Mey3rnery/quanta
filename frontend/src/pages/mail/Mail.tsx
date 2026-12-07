import {
  ActionIcon,
  Alert,
  Anchor,
  Badge,
  Button,
  Checkbox,
  Collapse,
  Drawer,
  FileButton,
  Group,
  Loader,
  Modal,
  NumberInput,
  Paper,
  PasswordInput,
  ScrollArea,
  Select,
  SimpleGrid,
  Stack,
  Switch,
  Text,
  Textarea,
  TextInput,
  Title,
  Tooltip,
  UnstyledButton,
} from '@mantine/core'
import { useDebouncedValue, useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import {
  IconArchive,
  IconArrowBackUp,
  IconArrowForwardUp,
  IconChevronLeft,
  IconChevronRight,
  IconFolder,
  IconInbox,
  IconMail,
  IconMailOpened,
  IconMessageForward,
  IconPaperclip,
  IconPencil,
  IconSearch,
  IconSend,
  IconSettings,
  IconStar,
  IconStarFilled,
  IconTrash,
  IconX,
} from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError } from '../../api'
import { useUsers } from '../../components/common'
import { fmtSize } from '../../i18n'
import { useConversations } from '../chat/Chat'

// ---------------------------------------------------------------- types & hooks

interface Addr {
  name: string
  email: string
}
interface Folder {
  name: string
  label: string
  special: string | null
  unseen?: number
}
interface ListItem {
  uid: number
  subject: string
  from: Addr[]
  to: Addr[]
  date: string | null
  seen: boolean
  flagged: boolean
  size: number
  has_attachments: boolean
}
interface FullMessage {
  uid: number
  folder: string
  subject: string
  from: Addr[]
  to: Addr[]
  cc: Addr[]
  reply_to: Addr[]
  date: string | null
  message_id: string
  text: string
  html: string
  remote_images: boolean
  attachments: { index: number; filename: string; content_type: string; size: number }[]
}
interface Account {
  email: string
  display_name: string
  username: string
  imap_host: string
  imap_port: number
  imap_security: string
  smtp_host: string
  smtp_port: number
  smtp_security: string
  save_sent: boolean
  last_error: string
}

export function useMailUnread() {
  return useQuery({
    queryKey: ['mail-unread'],
    queryFn: () => api<{ count: number | null }>('/mail/unread'),
    refetchInterval: 120_000,
    retry: false,
  })
}

const who = (a: Addr[]) => a.map((x) => x.name || x.email).join(', ')
const FOLDER_ICON: Record<string, typeof IconInbox> = { inbox: IconInbox, sent: IconSend, trash: IconTrash, archive: IconArchive, drafts: IconPencil }

// ================================================================ page

export default function Mail() {
  const { t } = useTranslation()
  const account = useQuery({ queryKey: ['mail-account'], queryFn: () => api<Account | null>('/mail/account') })
  const [settingsOpen, settings] = useDisclosure()

  if (account.isPending) return <Loader />
  if (!account.data) return <AccountForm />

  return (
    <>
      <Mailbox account={account.data} onSettings={settings.open} />
      <Drawer opened={settingsOpen} onClose={settings.close} position="right" size="lg" title={<Title order={4}>{t('mail.settings')}</Title>}>
        <AccountForm existing={account.data} onDone={settings.close} />
      </Drawer>
    </>
  )
}

// ================================================================ account setup

function AccountForm({ existing, onDone }: { existing?: Account; onDone?: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [v, setV] = useState({
    email: existing?.email ?? '',
    display_name: existing?.display_name ?? '',
    username: existing && existing.username !== existing.email ? existing.username : '',
    password: '',
    imap_host: existing?.imap_host ?? '',
    imap_port: existing?.imap_port ?? 993,
    imap_security: existing?.imap_security ?? 'ssl',
    smtp_host: existing?.smtp_host ?? '',
    smtp_port: existing?.smtp_port ?? 587,
    smtp_security: existing?.smtp_security ?? 'starttls',
    save_sent: existing?.save_sent ?? true,
  })
  const [advanced, { toggle }] = useDisclosure(!!existing)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const set = (k: keyof typeof v, val: unknown) => setV((o) => ({ ...o, [k]: val }))
  const [debouncedEmail] = useDebouncedValue(v.email, 400)

  // fill server settings from the address (Gmail, Outlook, iCloud, imap.<domain>…)
  useEffect(() => {
    if (existing || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(debouncedEmail)) return
    api<Record<string, string | number | boolean>>(`/mail/suggest?email=${encodeURIComponent(debouncedEmail)}`).then((s) =>
      setV((o) => ({ ...o, imap_host: String(s.imap_host), imap_port: Number(s.imap_port), imap_security: String(s.imap_security), smtp_host: String(s.smtp_host), smtp_port: Number(s.smtp_port), smtp_security: String(s.smtp_security), save_sent: Boolean(s.save_sent) })),
    )
  }, [debouncedEmail, existing])

  const submit = async () => {
    setBusy(true)
    setError(null)
    try {
      await api('/mail/account', { method: 'PUT', json: { ...v, password: v.password || (existing ? null : ''), username: v.username || v.email } })
      notifications.show({ color: 'green', message: t('mail.connected') })
      qc.invalidateQueries({ queryKey: ['mail-account'] })
      qc.invalidateQueries({ queryKey: ['mail-unread'] })
      onDone?.()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const sec = [
    { value: 'ssl', label: 'SSL/TLS' },
    { value: 'starttls', label: 'STARTTLS' },
    { value: 'none', label: '—' },
  ]
  const gmail = /@(gmail|googlemail)\.com$/i.test(v.email)

  return (
    <Stack maw={existing ? undefined : 620} gap="md">
      {!existing && (
        <>
          <Group gap="xs">
            <IconMail size={26} />
            <Title order={2}>{t('mail.connectTitle')}</Title>
          </Group>
          <Text c="dimmed">{t('mail.connectText')}</Text>
        </>
      )}
      <Paper withBorder p="lg">
        <Stack>
          <TextInput label={t('mail.address')} placeholder="nome@universidade.br" value={v.email} onChange={(e) => set('email', e.currentTarget.value.trim())} disabled={!!existing} />
          <TextInput label={t('mail.name')} value={v.display_name} onChange={(e) => set('display_name', e.currentTarget.value)} />
          <PasswordInput label={t('mail.password')} description={existing ? t('mail.passwordKeep') : undefined} value={v.password} onChange={(e) => set('password', e.currentTarget.value)} autoComplete="new-password" />
          {gmail && <Alert variant="light" color="blue" p="xs">{t('mail.gmailHelp')}</Alert>}
          <Anchor component="button" size="sm" onClick={toggle} w="fit-content">
            {t('mail.advanced')}
          </Anchor>
          <Collapse expanded={advanced}>
            <Stack>
              {(['imap', 'smtp'] as const).map((p) => (
                <div key={p}>
                  <Text size="sm" fw={600} mb={4}>
                    {t(`mail.${p}`)}
                  </Text>
                  <SimpleGrid cols={{ base: 1, sm: 3 }}>
                    <TextInput label={t('mail.host')} value={v[`${p}_host`]} onChange={(e) => set(`${p}_host`, e.currentTarget.value.trim())} />
                    <NumberInput label={t('mail.port')} value={v[`${p}_port`]} onChange={(x) => set(`${p}_port`, Number(x))} min={1} max={65535} />
                    <Select label={t('mail.security')} data={sec} value={v[`${p}_security`]} onChange={(x) => x && set(`${p}_security`, x)} allowDeselect={false} />
                  </SimpleGrid>
                </div>
              ))}
              <TextInput label={t('mail.username')} value={v.username} onChange={(e) => set('username', e.currentTarget.value.trim())} />
              <Switch label={t('mail.saveSent')} checked={v.save_sent} onChange={(e) => set('save_sent', e.currentTarget.checked)} />
            </Stack>
          </Collapse>
          {error && <Alert color="red">{error}</Alert>}
          <Group justify="space-between">
            <Button onClick={submit} loading={busy} disabled={!v.email || !v.imap_host || !v.smtp_host || (!existing && !v.password)}>
              {busy ? t('mail.testing') : existing ? t('common.save') : t('mail.connect')}
            </Button>
            {existing && (
              <Button
                color="red"
                variant="subtle"
                onClick={async () => {
                  await api('/mail/account', { method: 'DELETE' })
                  qc.invalidateQueries({ queryKey: ['mail-account'] })
                  qc.invalidateQueries({ queryKey: ['mail-unread'] })
                  onDone?.()
                }}
              >
                {t('mail.disconnect')}
              </Button>
            )}
          </Group>
        </Stack>
      </Paper>
    </Stack>
  )
}

// ================================================================ mailbox

function Mailbox({ account, onSettings }: { account: Account; onSettings: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [folder, setFolder] = useState('INBOX')
  const [page, setPage] = useState(1)
  const [q, setQ] = useState('')
  const [debouncedQ] = useDebouncedValue(q, 400)
  const [selected, setSelected] = useState<number | null>(null)
  const [compose, setCompose] = useState<ComposeInit | null>(null)

  const folders = useQuery({ queryKey: ['mail-folders'], queryFn: () => api<Folder[]>('/mail/folders'), retry: false })
  const list = useQuery({
    queryKey: ['mail-list', folder, page, debouncedQ],
    queryFn: () => api<{ total: number; page: number; page_size: number; messages: ListItem[] }>(`/mail/messages?folder=${encodeURIComponent(folder)}&page=${page}${debouncedQ ? `&q=${encodeURIComponent(debouncedQ)}` : ''}`),
    retry: false,
    placeholderData: (p) => p,
  })
  useEffect(() => {
    setSelected(null)
    setPage(1)
  }, [folder, debouncedQ])

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['mail-list'] })
    qc.invalidateQueries({ queryKey: ['mail-folders'] })
    qc.invalidateQueries({ queryKey: ['mail-unread'] })
  }
  const err = (folders.error ?? list.error) as ApiError | null

  return (
    <div className="mail">
      <div className="mail-folders">
        <Button leftSection={<IconPencil size={16} />} m="sm" onClick={() => setCompose({})}>
          {t('mail.compose')}
        </Button>
        <ScrollArea style={{ flex: 1 }}>
          {folders.data?.map((f) => {
            const Icon = (f.special && FOLDER_ICON[f.special]) || IconFolder
            return (
              <UnstyledButton key={f.name} className="mail-folder" data-active={f.name === folder || undefined} onClick={() => setFolder(f.name)}>
                <Icon size={16} />
                <Text size="sm" style={{ flex: 1 }} truncate>
                  {f.special ? t(`mail.folders.${f.special}`, { defaultValue: f.label }) : f.label}
                </Text>
                {!!f.unseen && <Badge size="sm" circle>{f.unseen}</Badge>}
              </UnstyledButton>
            )
          })}
        </ScrollArea>
        <Group p="xs" gap={4} wrap="nowrap" style={{ borderTop: '1px solid var(--mantine-color-default-border)' }}>
          <Text size="xs" c="dimmed" truncate style={{ flex: 1 }}>
            {account.email}
          </Text>
          <ActionIcon variant="subtle" color="gray" onClick={onSettings} aria-label={t('mail.settings')}>
            <IconSettings size={16} />
          </ActionIcon>
        </Group>
      </div>

      <div className="mail-list">
        <TextInput m="sm" size="sm" leftSection={<IconSearch size={14} />} placeholder={t('mail.search')} value={q} onChange={(e) => setQ(e.currentTarget.value)} />
        {err && (
          <Alert color="red" mx="sm" title={t('mail.error')}>
            {err.message}
          </Alert>
        )}
        <ScrollArea style={{ flex: 1 }}>
          {list.isFetching && !list.data && <Loader size="sm" m="md" />}
          {list.data?.messages.length === 0 && (
            <Text c="dimmed" ta="center" p="lg" size="sm">
              {t('mail.empty')}
            </Text>
          )}
          {list.data?.messages.map((m) => (
            <UnstyledButton key={m.uid} className="mail-item" data-active={m.uid === selected || undefined} data-unread={!m.seen || undefined} onClick={() => setSelected(m.uid)}>
              <Group justify="space-between" wrap="nowrap" gap={4}>
                <Text size="sm" fw={m.seen ? 400 : 700} truncate>
                  {folder.toLowerCase().includes('sent') || folder.toLowerCase().includes('enviad') ? who(m.to) : who(m.from)}
                </Text>
                <Text size="xs" c="dimmed" style={{ flexShrink: 0 }}>
                  {m.date ? (dayjs(m.date).isSame(dayjs(), 'day') ? dayjs(m.date).format('HH:mm') : dayjs(m.date).format('DD/MM')) : ''}
                </Text>
              </Group>
              <Group gap={4} wrap="nowrap">
                {m.flagged && <IconStarFilled size={12} color="var(--mantine-color-yellow-filled)" />}
                {m.has_attachments && <IconPaperclip size={12} />}
                <Text size="sm" c={m.seen ? 'dimmed' : undefined} fw={m.seen ? 400 : 600} truncate>
                  {m.subject || t('mail.noSubject')}
                </Text>
              </Group>
            </UnstyledButton>
          ))}
        </ScrollArea>
        {list.data && list.data.total > list.data.page_size && (
          <Group justify="space-between" p="xs" style={{ borderTop: '1px solid var(--mantine-color-default-border)' }}>
            <Text size="xs" c="dimmed">
              {t('mail.page', { from: (page - 1) * list.data.page_size + 1, to: Math.min(page * list.data.page_size, list.data.total), total: list.data.total })}
            </Text>
            <Group gap={4}>
              <ActionIcon variant="subtle" disabled={page === 1} onClick={() => setPage(page - 1)} aria-label={t('mail.newer')}>
                <IconChevronLeft size={16} />
              </ActionIcon>
              <ActionIcon variant="subtle" disabled={page * list.data.page_size >= list.data.total} onClick={() => setPage(page + 1)} aria-label={t('mail.older')}>
                <IconChevronRight size={16} />
              </ActionIcon>
            </Group>
          </Group>
        )}
      </div>

      <div className="mail-reader">
        {selected ? (
          <Reader key={`${folder}-${selected}`} uid={selected} folder={folder} onChanged={refresh} onClose={() => setSelected(null)} onCompose={setCompose} />
        ) : (
          <Stack align="center" justify="center" h="100%" c="dimmed">
            <IconMailOpened size={40} stroke={1.2} />
            <Text>{t('mail.pick')}</Text>
          </Stack>
        )}
      </div>

      <Compose init={compose} onClose={() => setCompose(null)} onSent={refresh} />
    </div>
  )
}

// ================================================================ reader

function Reader({ uid, folder, onChanged, onClose, onCompose }: { uid: number; folder: string; onChanged: () => void; onClose: () => void; onCompose: (c: ComposeInit) => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [showImages, setShowImages] = useState(false)
  const [chatOpen, chat] = useDisclosure()
  const msg = useQuery({ queryKey: ['mail-msg', folder, uid], queryFn: () => api<FullMessage>(`/mail/messages/${uid}?folder=${encodeURIComponent(folder)}`) })

  // reading marks as seen on the server
  useEffect(() => {
    if (msg.data) {
      qc.invalidateQueries({ queryKey: ['mail-list'] })
      qc.invalidateQueries({ queryKey: ['mail-unread'] })
    }
  }, [msg.data, qc])

  const srcdoc = useMemo(() => {
    if (!msg.data) return ''
    let body = msg.data.html
      ? msg.data.html
      : `<pre style="white-space:pre-wrap;font-family:inherit">${msg.data.text.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c]!)}</pre>`
    if (showImages) body = body.replace(/src="" data-remote-src="([^"]*)"/g, 'src="$1"')
    const dark = document.documentElement.getAttribute('data-mantine-color-scheme') === 'dark'
    // no scripts can run in the frame (sandbox without allow-scripts) and the CSP blocks
    // network loads except images the user asked for
    return `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data: ${showImages ? 'https: http:' : ''}; font-src data:">
<base target="_blank"><style>body{font-family:system-ui,sans-serif;font-size:14px;line-height:1.5;margin:12px;color:${dark ? '#e6e7ea' : '#1d1f24'};background:${dark ? '#242424' : '#fff'};word-wrap:break-word}img{max-width:100%;height:auto}blockquote{border-left:3px solid #ccc;margin:0;padding-left:10px;color:#777}</style>
</head><body>${body}</body></html>`
  }, [msg.data, showImages])

  if (msg.isPending) return <Loader m="lg" />
  if (msg.isError) return <Alert color="red" m="md">{(msg.error as Error).message}</Alert>
  const m = msg.data

  const act = async (fn: () => Promise<unknown>, close = false) => {
    try {
      await fn()
      onChanged()
      if (close) onClose()
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  const header = m.date ? t('mail.wrote', { date: dayjs(m.date).format('DD/MM/YYYY HH:mm'), name: who(m.from) }) : `${who(m.from)}:`
  const quoted = `\n\n${header}\n${m.text
    .split('\n')
    .map((l) => '> ' + l)
    .join('\n')}`
  const re = (s: string) => (/^re:/i.test(s) ? s : `Re: ${s}`)

  return (
    <Stack gap={0} h="100%">
      <Group p="sm" gap={4} style={{ borderBottom: '1px solid var(--mantine-color-default-border)' }} wrap="wrap">
        <Button size="xs" variant="light" leftSection={<IconArrowBackUp size={14} />} onClick={() => onCompose({ to: (m.reply_to.length ? m.reply_to : m.from).map((a) => a.email).join(', '), subject: re(m.subject), body: quoted, replyUid: uid, replyFolder: folder })}>
          {t('mail.reply')}
        </Button>
        <Button size="xs" variant="subtle" onClick={() => onCompose({ to: [...m.from, ...m.to].map((a) => a.email).join(', '), cc: m.cc.map((a) => a.email).join(', '), subject: re(m.subject), body: quoted, replyUid: uid, replyFolder: folder })}>
          {t('mail.replyAll')}
        </Button>
        <Button size="xs" variant="subtle" leftSection={<IconArrowForwardUp size={14} />} onClick={() => onCompose({ subject: `Fwd: ${m.subject}`, body: `\n\n${t('mail.forwarded')}\n${t('mail.from')}: ${who(m.from)}\n${t('mail.subject')}: ${m.subject}\n\n${m.text}`, replyUid: uid, replyFolder: folder, forward: m.attachments.length > 0 })}>
          {t('mail.forward')}
        </Button>
        <div style={{ flex: 1 }} />
        <Tooltip label={t('mail.toChat')}>
          <ActionIcon variant="subtle" onClick={chat.open} aria-label={t('mail.toChat')}>
            <IconMessageForward size={18} />
          </ActionIcon>
        </Tooltip>
        <Tooltip label={t('mail.star')}>
          <ActionIcon variant="subtle" color="yellow" onClick={() => act(() => api(`/mail/messages/${uid}/flags?folder=${encodeURIComponent(folder)}`, { json: { flagged: true } }))} aria-label={t('mail.star')}>
            <IconStar size={18} />
          </ActionIcon>
        </Tooltip>
        <Tooltip label={t('mail.markUnread')}>
          <ActionIcon variant="subtle" color="gray" onClick={() => act(() => api(`/mail/messages/${uid}/flags?folder=${encodeURIComponent(folder)}`, { json: { seen: false } }), true)} aria-label={t('mail.markUnread')}>
            <IconMail size={18} />
          </ActionIcon>
        </Tooltip>
        <Tooltip label={t('mail.archive')}>
          <ActionIcon variant="subtle" color="gray" onClick={() => act(() => api(`/mail/messages/${uid}/move?folder=${encodeURIComponent(folder)}`, { json: { to: 'archive' } }), true)} aria-label={t('mail.archive')}>
            <IconArchive size={18} />
          </ActionIcon>
        </Tooltip>
        <Tooltip label={t('mail.trash')}>
          <ActionIcon variant="subtle" color="red" onClick={() => act(() => api(`/mail/messages/${uid}/move?folder=${encodeURIComponent(folder)}`, { json: { to: 'trash' } }), true)} aria-label={t('mail.trash')}>
            <IconTrash size={18} />
          </ActionIcon>
        </Tooltip>
      </Group>

      <div style={{ padding: '12px 16px 4px' }}>
        <Title order={4}>{m.subject || t('mail.noSubject')}</Title>
        <Text size="sm" mt={4}>
          <b>{who(m.from)}</b>{' '}
          <Text span c="dimmed" size="xs">
            &lt;{m.from.map((a) => a.email).join(', ')}&gt; · {m.date ? dayjs(m.date).format('DD/MM/YYYY HH:mm') : ''}
          </Text>
        </Text>
        <Text size="xs" c="dimmed">
          {t('mail.to')}: {who(m.to)}
          {m.cc.length > 0 && ` · ${t('mail.cc')}: ${who(m.cc)}`}
        </Text>
        {m.remote_images && !showImages && (
          <Alert variant="light" color="gray" p={6} mt="xs">
            <Group justify="space-between" gap="xs">
              <Text size="xs">{t('mail.remoteBlocked')}</Text>
              <Button size="compact-xs" variant="default" onClick={() => setShowImages(true)}>
                {t('mail.showImages')}
              </Button>
            </Group>
          </Alert>
        )}
        {m.attachments.length > 0 && (
          <Group gap={6} mt="xs">
            {m.attachments.map((a) => (
              <Button key={a.index} size="compact-sm" variant="default" component="a" href={`/api/mail/messages/${uid}/attachments/${a.index}?folder=${encodeURIComponent(folder)}`} leftSection={<IconPaperclip size={12} />}>
                {a.filename} <Text span size="xs" c="dimmed" ml={4}>{fmtSize(a.size)}</Text>
              </Button>
            ))}
          </Group>
        )}
      </div>
      <iframe className="mail-frame" title={m.subject} sandbox="allow-popups allow-popups-to-escape-sandbox" srcDoc={srcdoc} />
      <ToChat uid={uid} folder={folder} opened={chatOpen} onClose={chat.close} />
    </Stack>
  )
}

function ToChat({ uid, folder, opened, onClose }: { uid: number; folder: string; opened: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  const convs = useConversations()
  const [conv, setConv] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <Modal opened={opened} onClose={onClose} title={t('mail.toChat')}>
      <Stack>
        <Select label={t('mail.toChatPick')} data={(convs.data ?? []).map((c) => ({ value: String(c.id), label: c.title }))} value={conv} onChange={setConv} searchable />
        <Textarea label={t('mail.note')} value={note} onChange={(e) => setNote(e.currentTarget.value)} autosize minRows={2} />
        <Button
          disabled={!conv}
          loading={busy}
          onClick={async () => {
            setBusy(true)
            try {
              await api(`/mail/messages/${uid}/to-chat?folder=${encodeURIComponent(folder)}`, { json: { conversation_id: Number(conv), note } })
              notifications.show({ color: 'green', message: t('mail.shared') })
              onClose()
            } catch (e) {
              notifications.show({ color: 'red', message: (e as Error).message })
            } finally {
              setBusy(false)
            }
          }}
        >
          {t('chat.send')}
        </Button>
      </Stack>
    </Modal>
  )
}

// ================================================================ compose

interface ComposeInit {
  to?: string
  cc?: string
  subject?: string
  body?: string
  replyUid?: number
  replyFolder?: string
  forward?: boolean
}

function Compose({ init, onClose, onSent }: { init: ComposeInit | null; onClose: () => void; onSent: () => void }) {
  const { t } = useTranslation()
  const users = useUsers()
  const [to, setTo] = useState('')
  const [cc, setCc] = useState('')
  const [bcc, setBcc] = useState('')
  const [showCc, setShowCc] = useState(false)
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [keepAtt, setKeepAtt] = useState(true)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!init) return
    setTo(init.to ?? '')
    setCc(init.cc ?? '')
    setBcc('')
    setShowCc(!!init.cc)
    setSubject(init.subject ?? '')
    setBody(init.body ?? '')
    setFiles([])
    setKeepAtt(true)
  }, [init])

  // lab colleagues' addresses as suggestions
  const known = (users.data ?? []).filter((u) => u.email).map((u) => `${u.full_name || u.username} <${u.email}>`)

  const send = async () => {
    setBusy(true)
    try {
      const form = new FormData()
      form.append('to', to)
      form.append('cc', cc)
      form.append('bcc', bcc)
      form.append('subject', subject)
      form.append('body', body)
      if (init?.replyUid) {
        form.append('reply_uid', String(init.replyUid))
        form.append('reply_folder', init.replyFolder ?? 'INBOX')
        form.append('forward_attachments', String(!!init.forward && keepAtt))
      }
      files.forEach((f) => form.append('files', f))
      await api('/mail/send', { body: form })
      notifications.show({ color: 'green', message: t('mail.sent') })
      onSent()
      onClose()
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal opened={!!init} onClose={onClose} title={init?.replyUid ? init.subject : t('mail.compose')} size="xl">
      <Stack gap="xs">
        <TextInput label={t('mail.to')} value={to} onChange={(e) => setTo(e.currentTarget.value)} list="quanta-known-addresses" data-autofocus
          rightSection={!showCc && <Anchor size="xs" onClick={() => setShowCc(true)}>Cc/Cco</Anchor>} rightSectionWidth={60} />
        <datalist id="quanta-known-addresses">
          {known.map((k) => <option key={k} value={k} />)}
        </datalist>
        {showCc && (
          <Group grow>
            <TextInput label={t('mail.cc')} value={cc} onChange={(e) => setCc(e.currentTarget.value)} />
            <TextInput label={t('mail.bcc')} value={bcc} onChange={(e) => setBcc(e.currentTarget.value)} />
          </Group>
        )}
        <TextInput label={t('mail.subject')} value={subject} onChange={(e) => setSubject(e.currentTarget.value)} />
        <Textarea label={t('mail.body')} value={body} onChange={(e) => setBody(e.currentTarget.value)} autosize minRows={10} maxRows={22} />
        {init?.forward && <Checkbox label={t('mail.keepAttachments')} checked={keepAtt} onChange={(e) => setKeepAtt(e.currentTarget.checked)} />}
        {files.length > 0 && (
          <Group gap={6}>
            {files.map((f, i) => (
              <Badge key={i} variant="light" size="lg" rightSection={<IconX size={12} style={{ cursor: 'pointer' }} onClick={() => setFiles(files.filter((_, j) => j !== i))} />}>
                {f.name} · {fmtSize(f.size)}
              </Badge>
            ))}
          </Group>
        )}
        <Group justify="space-between">
          <FileButton multiple onChange={(fs) => setFiles([...files, ...fs])}>
            {(props) => (
              <Button {...props} variant="default" leftSection={<IconPaperclip size={16} />}>
                {t('mail.attach')}
              </Button>
            )}
          </FileButton>
          <Button leftSection={<IconSend size={16} />} onClick={send} loading={busy} disabled={!to.trim()}>
            {t('mail.send')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}
