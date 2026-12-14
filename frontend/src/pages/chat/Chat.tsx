import {
  ActionIcon,
  Avatar,
  Badge,
  Button,
  CloseButton,
  CopyButton,
  Group,
  Indicator,
  Menu,
  Modal,
  MultiSelect,
  Paper,
  Popover,
  ScrollArea,
  SegmentedControl,
  Select,
  Stack,
  Text,
  Textarea,
  TextInput,
  Tooltip,
  UnstyledButton,
} from '@mantine/core'
import { useDebouncedValue, useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import {
  IconArrowBackUp,
  IconArrowLeft,
  IconCheck,
  IconCode,
  IconCopy,
  IconDots,
  IconDownload,
  IconFile,
  IconFileTypePdf,
  IconMoodSmile,
  IconPaperclip,
  IconPin,
  IconPinnedOff,
  IconPlus,
  IconSearch,
  IconSend,
  IconSettings,
  IconUsersGroup,
  IconX,
  IconChartBar,
  IconCalendarEvent,
} from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import dayjs from 'dayjs'
import { createContext, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, type ChatAttachment, type ChatMessage, type Conversation } from '../../api'
import { useAuth } from '../../auth'
import { putMessage } from '../../chatSocket'
import CodeView, { LANGUAGE_OPTIONS, languageFor } from '../../components/CodeView'
import { useUsers } from '../../components/common'
import Markdown from '../../components/Markdown'
import { fmtSize } from '../../i18n'
import GroupSettings from './GroupSettings'
import { EventCard, EventModal, PollCard, PollModal, VoicePlayer, VoiceRecorder } from './RichMessages'
import { MathPreview, SlashHint, SnippetMenu } from '../../components/MathTools'
import { useChatLook } from './appearance'
import { StickerPicker, StickerView } from './Stickers'

const LayoutCtx = createContext<'bubbles' | 'list'>('bubbles')

const REACTIONS = ['👍', '❤️', '😂', '🎉', '👀', '✅', '🙏', '😮', '😢', '🔥']

interface Found { id: number; conversation_id: number; conversation: string; author: string; created_at: string; text: string }

const initials = (name: string) =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]!.toUpperCase())
    .join('')

export function useConversations() {
  return useQuery({ queryKey: ['chat-conversations'], queryFn: () => api<Conversation[]>('/chat/conversations') })
}

export function useChatUnread() {
  return useQuery({ queryKey: ['chat-unread'], queryFn: () => api<{ count: number }>('/chat/unread') })
}

// ================================================================ page

export default function Chat() {
  const { t } = useTranslation()
  const params = useParams()
  const navigate = useNavigate()
  const activeId = params.conversationId ? Number(params.conversationId) : null
  const convs = useConversations()
  const [q, setQ] = useState('')
  const [newOpen, newModal] = useDisclosure()

  const list = (convs.data ?? []).filter((c) => !q || c.title.toLowerCase().includes(q.toLowerCase()))
  const [typed] = useDebouncedValue(q.trim(), 300)
  const found = useQuery({ queryKey: ['chat-search', typed], queryFn: () => api<Found[]>(`/chat/search?q=${encodeURIComponent(typed)}`), enabled: typed.length >= 2 })
  const active = convs.data?.find((c) => c.id === activeId)

  return (
    <div className="chat" data-thread={activeId ? '' : undefined}>
      <div className="chat-list">
        <Group p="sm" gap="xs" wrap="nowrap">
          <TextInput size="sm" leftSection={<IconSearch size={14} />} placeholder={t('chat.search')} value={q} onChange={(e) => setQ(e.currentTarget.value)} style={{ flex: 1 }} />
          <Tooltip label={t('chat.new')}>
            <ActionIcon size="lg" onClick={newModal.open} aria-label={t('chat.new')}>
              <IconPlus size={18} />
            </ActionIcon>
          </Tooltip>
        </Group>
        <ScrollArea style={{ flex: 1 }}>
          {convs.data?.length === 0 && (
            <Text c="dimmed" size="sm" ta="center" p="lg">
              {t('chat.empty')}
            </Text>
          )}
          {list.map((c) => (
            <ConversationItem key={c.id} c={c} active={c.id === activeId} onClick={() => navigate(`/chat/${c.id}`)} />
          ))}
          {q.trim().length >= 2 && (
            <>
              <Text size="xs" fw={600} c="dimmed" px="sm" pt="sm" pb={4}>{t('chat.foundMessages')}</Text>
              {found.data?.length === 0 && <Text size="sm" c="dimmed" px="sm">{t('chat.foundNone')}</Text>}
              {found.data?.map((f) => (
                <UnstyledButton key={f.id} className="chat-item" onClick={() => navigate(`/chat/${f.conversation_id}?at=${f.id}`)}>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <Group justify="space-between" wrap="nowrap" gap={4}>
                      <Text size="xs" c="dimmed" truncate>{f.author}{f.author !== f.conversation && ` · ${f.conversation}`}</Text>
                      <Text size="xs" c="dimmed" style={{ flexShrink: 0 }}>{dayjs(f.created_at).format('DD/MM/YY')}</Text>
                    </Group>
                    <Text size="sm" lineClamp={2}>{f.text}</Text>
                  </div>
                </UnstyledButton>
              ))}
            </>
          )}
        </ScrollArea>
      </div>

      <div className="chat-thread">
        {activeId && active ? (
          <Thread key={activeId} conv={active} onBack={() => navigate('/chat')} />
        ) : (
          <Stack align="center" justify="center" h="100%" c="dimmed" gap="xs">
            <IconUsersGroup size={42} stroke={1.2} />
            <Text>{t('chat.pickConversation')}</Text>
            <Button variant="light" onClick={newModal.open} leftSection={<IconPlus size={16} />}>
              {t('chat.new')}
            </Button>
          </Stack>
        )}
      </div>

      <NewConversation opened={newOpen} onClose={newModal.close} onCreated={(id) => navigate(`/chat/${id}`)} />
    </div>
  )
}

function ConversationItem({ c, active, onClick }: { c: Conversation; active: boolean; onClick: () => void }) {
  const { t } = useTranslation()
  const { user } = useAuth()
  const other = c.kind === 'direct' ? c.members.find((m) => m.id !== user.id) : null
  const when = dayjs(c.last_message_at)
  return (
    <UnstyledButton className="chat-item" data-active={active || undefined} onClick={onClick}>
      <Indicator disabled={!other?.online} color="green" position="bottom-end" size={10} offset={4} withBorder>
        <Avatar radius="xl" color={c.kind === 'group' ? 'grape' : 'indigo'}>
          {c.kind === 'group' ? <IconUsersGroup size={18} /> : initials(c.title)}
        </Avatar>
      </Indicator>
      <div style={{ flex: 1, minWidth: 0 }}>
        <Group justify="space-between" wrap="nowrap" gap={4}>
          <Text fw={c.unread ? 700 : 500} size="sm" truncate>
            {c.title}
          </Text>
          <Text size="xs" c="dimmed" style={{ flexShrink: 0 }}>
            {when.isSame(dayjs(), 'day') ? when.format('HH:mm') : when.format('DD/MM')}
          </Text>
        </Group>
        <Group justify="space-between" wrap="nowrap" gap={4}>
          <Text size="xs" c="dimmed" truncate>
            {c.muted ? `🔕 ${t('chat.muted')} · ` : ''}
            {c.last_message || ' '}
          </Text>
          {c.unread > 0 && (
            <Badge size="sm" circle color={c.muted ? 'gray' : 'indigo'}>
              {c.unread}
            </Badge>
          )}
        </Group>
      </div>
    </UnstyledButton>
  )
}

// ================================================================ thread

function Thread({ conv, onBack }: { conv: Conversation; onBack: () => void }) {
  const { t } = useTranslation()
  const { user } = useAuth()
  const qc = useQueryClient()
  const [settingsOpen, settings] = useDisclosure()
  const [replyTo, setReplyTo] = useState<ChatMessage | null>(null)
  const [dragging, setDragging] = useState(false)
  const [dropped, setDropped] = useState<File[]>([])
  const scroller = useRef<HTMLDivElement>(null)
  const stick = useRef(true)

  // ?at=<message>: a window around an old message, until the person goes back to the latest
  const [params, setParams] = useSearchParams()
  const at = Number(params.get('at')) || null
  const key = at ? ['chat-messages', conv.id, at] : ['chat-messages', conv.id]
  const msgs = useQuery({
    queryKey: key,
    queryFn: () => api<ChatMessage[]>(`/chat/conversations/${conv.id}/messages?limit=50${at ? `&around=${at}` : ''}`),
  })
  const pinned = useQuery({ queryKey: ['chat-pinned', conv.id], queryFn: () => api<ChatMessage[]>(`/chat/conversations/${conv.id}/pinned`) })
  const [hasOlder, setHasOlder] = useState(true)
  const shown = useRef<number | null>(null)
  useEffect(() => {
    setHasOlder(true)
    if (!at) {
      shown.current = null
      stick.current = true
    }
  }, [at])
  const look = useChatLook(conv)

  // keep scrolled to the bottom unless the user scrolled up
  useLayoutEffect(() => {
    const el = scroller.current
    if (at) {
      stick.current = false
      if (msgs.data && shown.current !== at) {
        shown.current = at
        el?.querySelector(`[data-message="${at}"]`)?.scrollIntoView({ block: 'center' })
      }
      return
    }
    if (el && stick.current) el.scrollTop = el.scrollHeight
  }, [msgs.data, at])

  // mark as read
  const lastId = msgs.data?.length ? msgs.data[msgs.data.length - 1].id : 0
  useEffect(() => {
    if (!lastId || !conv.unread || at) return
    api(`/chat/conversations/${conv.id}/read`, { json: { message_id: lastId } }).then(() => {
      qc.invalidateQueries({ queryKey: ['chat-conversations'] })
      qc.invalidateQueries({ queryKey: ['chat-unread'] })
      qc.invalidateQueries({ queryKey: ['notifications'] })
    })
  }, [lastId, conv.id, conv.unread, qc, at])

  const loadOlder = async () => {
    const first = msgs.data?.[0]
    if (!first) return
    const older = await api<ChatMessage[]>(`/chat/conversations/${conv.id}/messages?before=${first.id}&limit=50`)
    if (older.length < 50) setHasOlder(false)
    stick.current = false
    qc.setQueryData<ChatMessage[]>(key, (old) => [...older, ...(old ?? [])])
  }
  const loadNewer = async () => {
    if (!lastId) return
    const newer = await api<ChatMessage[]>(`/chat/conversations/${conv.id}/messages?after=${lastId}&limit=50`)
    if (newer.length < 50) setParams({}, { replace: true }) // reached the latest
    else qc.setQueryData<ChatMessage[]>(key, (old) => [...(old ?? []), ...newer])
  }

  const other = conv.kind === 'direct' ? conv.members.find((m) => m.id !== user.id) : null
  const subtitle =
    conv.kind === 'direct'
      ? other?.online
        ? t('chat.online')
        : `@${other?.username}`
      : conv.members.map((m) => (m.id === user.id ? t('chat.you') : m.name.split(' ')[0])).join(', ')

  return (
    <>
      <Group px="md" py="xs" justify="space-between" style={{ borderBottom: '1px solid var(--mantine-color-default-border)' }} wrap="nowrap">
        <Group gap="sm" wrap="nowrap" style={{ minWidth: 0 }}>
          <ActionIcon variant="subtle" color="gray" onClick={onBack} hiddenFrom="sm" aria-label="back">
            <IconArrowLeft size={18} />
          </ActionIcon>
          <div style={{ minWidth: 0 }}>
            <Text fw={600} truncate>
              {conv.title}
            </Text>
            <Text size="xs" c={other?.online ? 'green' : 'dimmed'} truncate>
              {subtitle}
            </Text>
          </div>
        </Group>
        <ActionIcon variant="subtle" color="gray" onClick={settings.open} aria-label={t('chat.settings')}>
          <IconSettings size={18} />
        </ActionIcon>
      </Group>

      {!!pinned.data?.length && (
        <Group gap="xs" px="md" py={6} wrap="nowrap" style={{ borderBottom: '1px solid var(--mantine-color-default-border)' }}>
          <IconPin size={14} style={{ flexShrink: 0 }} />
          <UnstyledButton style={{ flex: 1, minWidth: 0 }} onClick={() => setParams({ at: String(pinned.data[0].id) })}>
            <Text size="sm" truncate>{said(pinned.data[0], t)}</Text>
          </UnstyledButton>
          {pinned.data.length > 1 && (
            <Menu position="bottom-end" width={320}>
              <Menu.Target><Button size="compact-xs" variant="subtle">{t('chat.pinnedAll', { n: pinned.data.length })}</Button></Menu.Target>
              <Menu.Dropdown>{pinned.data.map((m) => <Menu.Item key={m.id} onClick={() => setParams({ at: String(m.id) })}><Text size="sm" lineClamp={2}>{m.author?.name}: {said(m, t)}</Text></Menu.Item>)}</Menu.Dropdown>
            </Menu>
          )}
        </Group>
      )}
      <div
        className={`chat-messages ${look.className}`}
        style={look.style}
        data-layout={look.layout}
        ref={scroller}
        onScroll={(e) => {
          const el = e.currentTarget
          stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80
        }}
        onDragEnter={(e) => {
          if (e.dataTransfer.types.includes('Files')) setDragging(true)
        }}
        onDragOver={(e) => e.preventDefault()}
        onDragLeave={(e) => {
          if (e.currentTarget === e.target) setDragging(false)
        }}
        onDrop={(e) => {
          e.preventDefault()
          setDragging(false)
          if (e.dataTransfer.files.length) setDropped([...e.dataTransfer.files])
        }}
      >
        {msgs.data && msgs.data.length >= (at ? 25 : 50) && hasOlder && (
          <Button variant="subtle" size="xs" onClick={loadOlder} mx="auto" mb="xs">
            {t('chat.loadOlder')}
          </Button>
        )}
        {msgs.data?.length === 0 && (
          <Text c="dimmed" ta="center" my="xl">
            {t('chat.noMessages')}
          </Text>
        )}
        <LayoutCtx.Provider value={look.layout}>
          {msgs.data?.map((m, i) => (
            <MessageRow key={m.id} m={m} prev={msgs.data![i - 1]} onReply={() => setReplyTo(m)} lit={m.id === at} />
          ))}
        </LayoutCtx.Provider>
        {at && msgs.data && (
          <Button variant="subtle" size="xs" onClick={loadNewer} mx="auto" mt="xs">{t('chat.loadNewer')}</Button>
        )}
      </div>
      {at && (
        <Group justify="center" py={4} style={{ borderTop: '1px solid var(--mantine-color-default-border)' }}>
          <Text size="xs" c="dimmed">{t('chat.oldOnes')}</Text>
          <Button size="compact-xs" variant="light" onClick={() => setParams({}, { replace: true })}>{t('chat.goLatest')}</Button>
        </Group>
      )}
      {dragging && <div className="chat-drop">{t('chat.dropHere')}</div>}

      <Composer
        convId={conv.id}
        people={conv.kind === 'group' ? conv.members.filter((m) => m.id !== user.id) : []}
        replyTo={replyTo}
        clearReply={() => setReplyTo(null)}
        dropped={dropped}
        clearDropped={() => setDropped([])}
        onSent={() => {
          stick.current = true
          if (at) setParams({}, { replace: true })
        }}
      />
      <GroupSettings conv={conv} opened={settingsOpen} onClose={settings.close} />
    </>
  )
}

// ================================================================ one message

/** One line for a message, whatever it is. */
function said(m: ChatMessage, t: (k: string) => string) {
  return m.poll?.question || m.event?.title || m.code_filename || m.body.slice(0, 200) || m.attachments.map((a) => a.filename).join(', ') || t('chat.message')
}

function MessageRow({ m, prev, onReply, lit }: { m: ChatMessage; prev?: ChatMessage; onReply: () => void; lit?: boolean }) {
  const { t } = useTranslation()
  const { user } = useAuth()
  const qc = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(m.body)
  const [picking, setPicking] = useState(false)
  const layout = useContext(LayoutCtx)

  if (m.kind === 'system') return <SystemLine m={m} />

  const mine = m.author?.id === user.id
  const compact =
    prev && prev.kind !== 'system' && prev.author?.id === m.author?.id && dayjs(m.created_at).diff(dayjs(prev.created_at), 'minute') < 5 && !m.reply_to

  const replace = (out: ChatMessage) => putMessage(qc, out)
  const react = async (emoji: string) => {
    setPicking(false)
    try {
      replace(await api<ChatMessage>(`/chat/messages/${m.id}/react`, { json: { emoji } }))
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  const pin = async () => {
    replace(await api<ChatMessage>(`/chat/messages/${m.id}/pin`, { method: 'PUT', json: { pinned: !m.pinned } }))
    qc.invalidateQueries({ queryKey: ['chat-pinned', m.conversation_id] })
  }

  const saveEdit = async () => {
    replace(await api<ChatMessage>(`/chat/messages/${m.id}`, { method: 'PATCH', json: { body: draft } }))
    setEditing(false)
  }

  const comment = async (line: number, body: string, attachment_id: number | null = null) => {
    replace(await api<ChatMessage>(`/chat/messages/${m.id}/comments`, { json: { line, body, attachment_id } }))
  }
  const deleteComment = async (id: number) => {
    await api(`/chat/comments/${id}`, { method: 'DELETE' })
    qc.invalidateQueries({ queryKey: ['chat-messages', m.conversation_id] })
  }

  return (
    <div className="chat-msg" data-mine={mine || undefined} data-message={m.id} data-lit={lit || undefined} data-open={picking || undefined} style={{ marginTop: compact ? 0 : 8 }}>
      <div className="avatar-space">
        {!compact && !(layout === 'bubbles' && mine) && (
          <Avatar size={34} radius="xl" color={mine ? 'indigo' : 'teal'}>
            {initials(m.author?.name ?? '?')}
          </Avatar>
        )}
      </div>
      <div className="msg-body" style={{ flex: 1, minWidth: 0 }}>
        {!compact && !(layout === 'bubbles' && mine) && (
          <Group gap={8}>
            <Text size="sm" fw={600}>
              {m.author?.name}
            </Text>
            <Text size="xs" c="dimmed">
              {dayjs(m.created_at).format(dayjs(m.created_at).isSame(dayjs(), 'day') ? 'HH:mm' : 'DD/MM HH:mm')}
            </Text>
          </Group>
        )}
        {m.reply_to && (
          <Text size="xs" c="dimmed" style={{ borderLeft: '3px solid var(--mantine-color-default-border)', paddingLeft: 8 }} lineClamp={1}>
            <IconArrowBackUp size={11} /> <b>{m.reply_to.author}</b>: {m.reply_to.excerpt}
          </Text>
        )}

        {m.deleted ? (
          <Text size="sm" c="dimmed" fs="italic">
            {t('chat.deleted')}
          </Text>
        ) : editing ? (
          <Stack gap={4}>
            <Textarea autosize minRows={1} value={draft} onChange={(e) => setDraft(e.currentTarget.value)} autoFocus
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); saveEdit() }
                if (e.key === 'Escape') setEditing(false)
              }} />
            <Group gap={4}>
              <Button size="compact-xs" onClick={saveEdit}>{t('common.save')}</Button>
              <Button size="compact-xs" variant="subtle" color="gray" onClick={() => setEditing(false)}>{t('common.cancel')}</Button>
            </Group>
          </Stack>
        ) : m.kind === 'code' ? (
          <CodeMessage m={m} onComment={comment} onDeleteComment={deleteComment} />
        ) : m.kind === 'poll' && m.poll ? (
          <PollCard m={m} />
        ) : m.kind === 'event' && m.event ? (
          <EventCard m={m} />
        ) : m.kind === 'voice' && m.attachments[0] ? (
          <VoicePlayer src={`/api/chat/attachments/${m.attachments[0].id}?inline=1`} duration={m.voice?.duration ?? 0} />
        ) : m.kind === 'sticker' && m.sticker ? (
          <div style={{ marginTop: 2 }}>
            <StickerView s={m.sticker} />
          </div>
        ) : (
          m.body &&
          (layout === 'bubbles' ? (
            <div className="bubble">
              <Markdown html={m.html} />
              <div className="meta-line" style={{ textAlign: 'right' }}>
                {m.edited_at && `${t('chat.edited')} · `}
                {dayjs(m.created_at).format('HH:mm')}
              </div>
            </div>
          ) : (
            <Markdown html={m.html} />
          ))
        )}

        {!m.deleted && m.kind !== 'voice' && m.attachments.length > 0 && <Attachments m={m} onComment={comment} onDeleteComment={deleteComment} />}
        {m.reactions.length > 0 && (
          <Group gap={4} mt={3}>
            {m.reactions.map((r) => (
              <Tooltip key={r.emoji} label={r.names.join(', ')} multiline maw={260}>
                <UnstyledButton className="chat-reaction" data-mine={r.mine || undefined} onClick={() => react(r.emoji)} aria-label={`${r.emoji} ${r.names.join(', ')}`}>{r.emoji} {r.names.length}</UnstyledButton>
              </Tooltip>
            ))}
          </Group>
        )}
        {m.edited_at && !m.deleted && layout !== 'bubbles' && (
          <Text size="xs" c="dimmed">
            ({t('chat.edited')})
          </Text>
        )}
      </div>

      {!m.deleted && !editing && (
        <Paper className="actions" shadow="xs" withBorder p={2} radius="md">
          <Group gap={0} wrap="nowrap">
            <Popover opened={picking} onChange={setPicking} position="top" shadow="md" withinPortal>
              <Popover.Target>
                <Tooltip label={t('chat.react')}>
                  <ActionIcon variant="subtle" color="gray" size="sm" onClick={() => setPicking((o) => !o)} aria-label={t('chat.react')}>
                    <IconMoodSmile size={14} />
                  </ActionIcon>
                </Tooltip>
              </Popover.Target>
              <Popover.Dropdown p={4}>
                <Group gap={2} maw={190}>{REACTIONS.map((e) => <UnstyledButton key={e} className="chat-emoji" onClick={() => react(e)} aria-label={e}>{e}</UnstyledButton>)}</Group>
              </Popover.Dropdown>
            </Popover>
            <Tooltip label={t(m.pinned ? 'chat.unpin' : 'chat.pin')}>
              <ActionIcon variant="subtle" color="gray" size="sm" onClick={pin} aria-label={t(m.pinned ? 'chat.unpin' : 'chat.pin')}>
                {m.pinned ? <IconPinnedOff size={14} /> : <IconPin size={14} />}
              </ActionIcon>
            </Tooltip>
            <Tooltip label={t('chat.reply')}>
              <ActionIcon variant="subtle" color="gray" size="sm" onClick={onReply} aria-label={t('chat.reply')}>
                <IconArrowBackUp size={14} />
              </ActionIcon>
            </Tooltip>
            {!mine && m.kind === 'sticker' && (
              <Tooltip label={t('stickers.save')}>
                <ActionIcon variant="subtle" color="gray" size="sm" aria-label={t('stickers.save')}
                  onClick={() => api('/stickers/save', { json: { message_id: m.id } }).then(() => { qc.invalidateQueries({ queryKey: ['sticker-packs'] }); notifications.show({ color: 'green', message: t('stickers.saved') }) })}>
                  <IconPlus size={14} />
                </ActionIcon>
              </Tooltip>
            )}
            {mine && (
              <Menu position="bottom-end">
                <Menu.Target>
                  <ActionIcon variant="subtle" color="gray" size="sm" aria-label="menu">
                    <IconDots size={14} />
                  </ActionIcon>
                </Menu.Target>
                <Menu.Dropdown>
                  {m.kind === 'text' && <Menu.Item onClick={() => { setDraft(m.body); setEditing(true) }}>{t('chat.edit')}</Menu.Item>}
                  <Menu.Item color="red" onClick={() => api(`/chat/messages/${m.id}`, { method: 'DELETE' }).then(() => qc.invalidateQueries({ queryKey: ['chat-messages', m.conversation_id] }))}>
                    {t('chat.delete')}
                  </Menu.Item>
                </Menu.Dropdown>
              </Menu>
            )}
          </Group>
        </Paper>
      )}
    </div>
  )
}

function SystemLine({ m }: { m: ChatMessage }) {
  const { t } = useTranslation()
  let text = ''
  try {
    const p = JSON.parse(m.body) as { event: string; [k: string]: string }
    text = `${m.author?.name ?? ''} ${t(`chat.sys.${p.event}`, p)}`
  } catch {
    text = m.body
  }
  return (
    <div className="chat-system">
      {text} · {dayjs(m.created_at).format('DD/MM HH:mm')}
    </div>
  )
}

function CodeMessage({ m, onComment, onDeleteComment }: { m: ChatMessage; onComment: (l: number, b: string) => Promise<void>; onDeleteComment: (id: number) => void }) {
  const { t } = useTranslation()
  const { user } = useAuth()
  const lang = LANGUAGE_OPTIONS.find((o) => o.value === m.code_language)?.label ?? m.code_language
  return (
    <Stack gap={4} mt={2} maw={900}>
      <Group gap="xs">
        <IconCode size={14} />
        <Text size="xs" fw={600}>
          {m.code_filename || lang}
        </Text>
        {m.code_filename && (
          <Badge size="xs" variant="light">
            {lang}
          </Badge>
        )}
        {m.comments.length > 0 && (
          <Badge size="xs" color="yellow" variant="light">
            {t('chat.comments', { count: m.comments.length })}
          </Badge>
        )}
        <CopyButton value={m.body}>
          {({ copied, copy }) => (
            <Button size="compact-xs" variant="subtle" color={copied ? 'green' : 'gray'} leftSection={copied ? <IconCheck size={12} /> : <IconCopy size={12} />} onClick={copy}>
              {copied ? t('chat.copied') : t('chat.copy')}
            </Button>
          )}
        </CopyButton>
        <Button size="compact-xs" variant="subtle" color="gray" component="a" href={`/api/chat/messages/${m.id}/download`} leftSection={<IconDownload size={12} />}>
          {t('chat.download')}
        </Button>
      </Group>
      <CodeView code={m.body} language={m.code_language} comments={m.comments} onComment={onComment} onDeleteComment={onDeleteComment} myId={user.id} />
    </Stack>
  )
}

function Attachments({
  m,
  onComment,
  onDeleteComment,
}: {
  m: ChatMessage
  onComment: (l: number, b: string, attachmentId: number) => Promise<void>
  onDeleteComment: (id: number) => void
}) {
  const { t } = useTranslation()
  const [zoom, setZoom] = useState<ChatAttachment | null>(null)
  const images = m.attachments.filter((a) => /^image\/(png|jpe?g|gif|webp)$/.test(a.media_type))
  const others = m.attachments.filter((a) => !images.includes(a))
  return (
    <>
      {images.length > 0 && (
        <div className="chat-images">
          {images.map((a) => (
            <img key={a.id} src={`/api/chat/attachments/${a.id}?inline=1`} alt={a.filename} loading="lazy" onClick={() => setZoom(a)} />
          ))}
        </div>
      )}
      <Stack gap={4} mt={4}>
        {others.map((a) => (
          <FileCard key={a.id} a={a} convId={m.conversation_id} comments={m.comments.filter((c) => c.attachment_id === a.id)} onComment={(l, b) => onComment(l, b, a.id)} onDeleteComment={onDeleteComment} />
        ))}
      </Stack>
      <Modal opened={!!zoom} onClose={() => setZoom(null)} size="auto" title={zoom?.filename} centered>
        {zoom && (
          <Stack align="center">
            <img src={`/api/chat/attachments/${zoom.id}?inline=1`} alt={zoom.filename} style={{ maxWidth: '85vw', maxHeight: '75vh' }} />
            <Button component="a" href={`/api/chat/attachments/${zoom.id}`} leftSection={<IconDownload size={16} />} variant="light">
              {t('chat.download')} ({fmtSize(zoom.size)})
            </Button>
          </Stack>
        )}
      </Modal>
    </>
  )
}

function FileCard({
  a,
  convId,
  comments,
  onComment,
  onDeleteComment,
}: {
  a: ChatAttachment
  convId: number
  comments: ChatMessage['comments']
  onComment: (l: number, b: string) => Promise<void>
  onDeleteComment: (id: number) => void
}) {
  const { t } = useTranslation()
  const { user } = useAuth()
  const lang = languageFor(a.filename)
  const isPdf = a.media_type === 'application/pdf' || a.filename.toLowerCase().endsWith('.pdf')
  const [open, setOpen] = useState(comments.length > 0)
  const text = useQuery({
    queryKey: ['chat-file-text', a.id],
    queryFn: () => api<{ text: string; truncated: boolean }>(`/chat/attachments/${a.id}/text`),
    enabled: open && !!lang,
    staleTime: Infinity,
  })
  return (
    <Paper withBorder p="xs" radius="md" maw={900}>
      <Group justify="space-between" wrap="nowrap">
        <Group gap="xs" wrap="nowrap" style={{ minWidth: 0 }}>
          {isPdf ? <IconFileTypePdf size={22} color="var(--mantine-color-red-6)" /> : lang ? <IconCode size={22} /> : <IconFile size={22} />}
          <div style={{ minWidth: 0 }}>
            <Text size="sm" fw={500} truncate>
              {a.filename}
            </Text>
            <Text size="xs" c="dimmed">
              {fmtSize(a.size)}
              {comments.length > 0 && ` · ${t('chat.comments', { count: comments.length })}`}
            </Text>
          </div>
        </Group>
        <Group gap={4} wrap="nowrap">
          {lang && (
            <Button size="compact-xs" variant="light" onClick={() => setOpen((o) => !o)}>
              {open ? t('chat.hideCode') : t('chat.viewCode')}
            </Button>
          )}
          {isPdf && (
            <Button size="compact-xs" variant="filled" component={Link} to={`/chat/files/${a.id}/pdf?conv=${convId}&name=${encodeURIComponent(a.filename)}`}>
              {t('pdf.annotate')}
            </Button>
          )}
          <Tooltip label={t('chat.download')}>
            <ActionIcon variant="subtle" color="gray" component="a" href={`/api/chat/attachments/${a.id}`} aria-label={t('chat.download')}>
              <IconDownload size={16} />
            </ActionIcon>
          </Tooltip>
        </Group>
      </Group>
      {open && lang && text.data && (
        <div style={{ marginTop: 8 }}>
          <CodeView code={text.data.text} language={lang} comments={comments} onComment={onComment} onDeleteComment={onDeleteComment} myId={user.id} />
        </div>
      )}
    </Paper>
  )
}

// ================================================================ composer

function Composer({
  convId,
  people,
  replyTo,
  clearReply,
  dropped,
  clearDropped,
  onSent,
}: {
  convId: number
  people: { id: number; username: string; name: string }[]
  replyTo: ChatMessage | null
  clearReply: () => void
  dropped: File[]
  clearDropped: () => void
  onSent: () => void
}) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [text, setText] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [busy, setBusy] = useState(false)
  const [codeOpen, codeModal] = useDisclosure()
  const [pollOpen, pollModal] = useDisclosure()
  const [eventOpen, eventModal] = useDisclosure()
  const [recording, setRecording] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)
  const box = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    if (dropped.length) {
      setFiles((f) => [...f, ...dropped])
      clearDropped()
    }
  }, [dropped, clearDropped])
  useEffect(() => {
    if (replyTo) box.current?.focus()
  }, [replyTo])

  const post = async (form: FormData) => {
    setBusy(true)
    try {
      if (replyTo) form.append('reply_to_id', String(replyTo.id))
      const m = await api<ChatMessage>(`/chat/conversations/${convId}/messages`, { body: form })
      qc.setQueryData<ChatMessage[]>(['chat-messages', convId], (old) => (old && !old.some((x) => x.id === m.id) ? [...old, m] : old))
      qc.invalidateQueries({ queryKey: ['chat-conversations'] })
      clearReply()
      onSent()
      return true
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
      return false
    } finally {
      setBusy(false)
    }
  }

  // "@" in a group: the people who can be called
  const [call, setCall] = useState<{ from: number; word: string } | null>(null), [pick, setPick] = useState(0)
  const calls = useMemo(() => {
    if (!call || !people.length) return []
    const w = call.word.toLowerCase()
    return [...people.map((p) => ({ username: p.username, name: p.name })), { username: t('chat.everyoneWord'), name: t('chat.everyone') }].filter((p) => p.username.toLowerCase().startsWith(w) || p.name.toLowerCase().split(/\s+/).some((x) => x.startsWith(w))).slice(0, 6)
  }, [call, people, t])
  const look = (el: HTMLTextAreaElement) => {
    const m = /(?:^|[\s(])@([\p{L}\d_.-]*)$/u.exec(el.value.slice(0, el.selectionStart))
    setCall(m ? { from: el.selectionStart - m[1].length, word: m[1] } : null)
    setPick(0)
  }
  const callPerson = (username: string) => {
    if (!call) return
    const head = `${text.slice(0, call.from)}${username} `
    setText(head + text.slice(call.from + call.word.length))
    setCall(null)
    requestAnimationFrame(() => { box.current?.focus(); box.current?.setSelectionRange(head.length, head.length) })
  }

  const send = async () => {
    if (!text.trim() && !files.length) return
    const form = new FormData()
    form.append('body', text)
    files.forEach((f) => form.append('files', f))
    if (await post(form)) {
      setText('')
      setFiles([])
    }
  }

  const sendRich = async (kind: 'poll' | 'event', meta: object, close: () => void) => {
    const form = new FormData()
    form.append('kind', kind)
    form.append('meta', JSON.stringify(meta))
    if (await post(form)) close()
  }

  const sendVoice = async (blob: Blob, seconds: number) => {
    const ext = blob.type.includes('ogg') ? 'ogg' : blob.type.includes('mp4') ? 'm4a' : 'webm'
    const form = new FormData()
    form.append('kind', 'voice')
    form.append('meta', JSON.stringify({ duration: Math.min(seconds, 1800) }))
    form.append('files', new File([blob], `voz-${dayjs().format('YYYYMMDD-HHmmss')}.${ext}`, { type: blob.type || 'audio/webm' }))
    await post(form)
  }

  const sendSticker = async (stickerId: number) => {
    const form = new FormData()
    form.append('kind', 'sticker')
    form.append('meta', JSON.stringify({ sticker_id: stickerId }))
    await post(form)
  }

  const sendCode = async (code: string, language: string, filename: string) => {
    const form = new FormData()
    form.append('body', code)
    form.append('kind', 'code')
    form.append('code_language', language)
    form.append('code_filename', filename)
    if (await post(form)) codeModal.close()
  }

  return (
    <div className="chat-composer">
      {replyTo && (
        <Group justify="space-between" mb={6} gap={4} wrap="nowrap">
          <Text size="xs" c="dimmed" truncate>
            <IconArrowBackUp size={12} /> {t('chat.replyingTo', { name: replyTo.author?.name })}: {replyTo.code_filename || replyTo.body.slice(0, 80)}
          </Text>
          <CloseButton size="sm" onClick={clearReply} />
        </Group>
      )}
      {files.length > 0 && (
        <Group gap={6} mb={6}>
          {files.map((f, i) => (
            <Badge key={i} variant="light" size="lg" rightSection={<IconX size={12} style={{ cursor: 'pointer' }} onClick={() => setFiles(files.filter((_, j) => j !== i))} />}>
              {f.name} · {fmtSize(f.size)}
            </Badge>
          ))}
        </Group>
      )}
      {calls.length > 0 && (
        <Paper withBorder shadow="sm" p={4} mb={6} radius="md" role="listbox" aria-label={t('chat.members')}>
          {calls.map((p, i) => (
            <UnstyledButton key={p.username} className="chat-call" data-on={i === pick || undefined} role="option" aria-selected={i === pick} onMouseDown={(e) => { e.preventDefault(); callPerson(p.username) }}>
              <Text size="sm" span>{p.name}</Text> <Text size="xs" span c="dimmed">@{p.username}</Text>
            </UnstyledButton>
          ))}
        </Paper>
      )}
      <SlashHint text={text} onFix={setText} />
      <MathPreview text={text} />
      <Group gap="xs" align="flex-end" wrap="nowrap">
        {!recording && (
          <>
            <Menu position="top-start" withinPortal>
              <Menu.Target>
                <Tooltip label={t('chat.more')}>
                  <ActionIcon variant="subtle" color="gray" size="lg" aria-label={t('chat.more')}>
                    <IconPlus size={20} />
                  </ActionIcon>
                </Tooltip>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Item leftSection={<IconPaperclip size={16} />} onClick={() => fileInput.current?.click()}>{t('chat.attach')}</Menu.Item>
                <Menu.Item leftSection={<IconCode size={16} />} onClick={codeModal.open}>{t('chat.code')}</Menu.Item>
                <Menu.Item leftSection={<IconChartBar size={16} />} onClick={pollModal.open}>{t('chat.poll')}</Menu.Item>
                <Menu.Item leftSection={<IconCalendarEvent size={16} />} onClick={eventModal.open}>{t('chat.event')}</Menu.Item>
              </Menu.Dropdown>
            </Menu>
            <SnippetMenu textarea={box} value={text} onChange={setText} />
            <StickerPicker onPick={sendSticker} disabled={busy} />
          </>
        )}
        <input
          ref={fileInput}
          type="file"
          multiple
          hidden
          onChange={(e) => {
            setFiles((f) => [...f, ...(e.currentTarget.files ? [...e.currentTarget.files] : [])])
            e.currentTarget.value = ''
          }}
        />
        {!recording && (
        <Textarea
          ref={box}
          style={{ flex: 1 }}
          autosize
          minRows={1}
          maxRows={8}
          placeholder={t('chat.composer')}
          value={text}
          onChange={(e) => { setText(e.currentTarget.value); look(e.currentTarget) }}
          onBlur={() => setCall(null)}
          onKeyDown={(e) => {
            if (calls.length) {
              if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); setPick((pick + (e.key === 'ArrowDown' ? 1 : calls.length - 1)) % calls.length); return }
              if ((e.key === 'Enter' || e.key === 'Tab') && !e.nativeEvent.isComposing) { e.preventDefault(); callPerson(calls[pick].username); return }
              if (e.key === 'Escape') { setCall(null); return }
            }
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              send()
            }
          }}
          onPaste={(e) => {
            // paste screenshots straight from the clipboard
            const pasted = [...e.clipboardData.files]
            if (pasted.length) {
              e.preventDefault()
              setFiles((f) => [...f, ...pasted.map((p, i) => (p.name === 'image.png' ? new File([p], `print-${dayjs().format('YYYYMMDD-HHmmss')}${i ? `-${i}` : ''}.png`, { type: p.type }) : p))])
            }
          }}
        />
        )}
        {text.trim() || files.length ? (
          <ActionIcon size="lg" onClick={send} loading={busy} aria-label={t('chat.send')}>
            <IconSend size={18} />
          </ActionIcon>
        ) : (
          <VoiceRecorder onSend={sendVoice} disabled={busy} onRecordingChange={setRecording} />
        )}
      </Group>
      <CodeModal opened={codeOpen} onClose={codeModal.close} onSend={sendCode} busy={busy} />
      <PollModal opened={pollOpen} onClose={pollModal.close} busy={busy} onSend={(meta) => sendRich('poll', meta, pollModal.close)} />
      <EventModal opened={eventOpen} onClose={eventModal.close} busy={busy} onSend={(meta) => sendRich('event', meta, eventModal.close)} />
    </div>
  )
}

function CodeModal({ opened, onClose, onSend, busy }: { opened: boolean; onClose: () => void; onSend: (code: string, lang: string, name: string) => void; busy: boolean }) {
  const { t } = useTranslation()
  const [code, setCode] = useState('')
  const [lang, setLang] = useState<string | null>('python')
  const [name, setName] = useState('')
  useEffect(() => {
    if (opened) {
      setCode('')
      setName('')
    }
  }, [opened])
  // guess the language from the file name
  useEffect(() => {
    const guess = languageFor(name)
    if (guess) setLang(guess)
  }, [name])
  return (
    <Modal opened={opened} onClose={onClose} title={t('chat.codeTitle')} size="xl">
      <Stack>
        <Group grow>
          <TextInput label={t('chat.filename')} placeholder="ajuste.py, pw.scf.in, INCAR…" value={name} onChange={(e) => setName(e.currentTarget.value)} />
          <Select label={t('chat.language')} data={LANGUAGE_OPTIONS} value={lang} onChange={setLang} searchable allowDeselect={false} />
        </Group>
        <Textarea
          placeholder={t('chat.codePlaceholder')}
          value={code}
          onChange={(e) => setCode(e.currentTarget.value)}
          autosize
          minRows={12}
          maxRows={24}
          data-autofocus
          styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)', fontSize: 13 } }}
          onKeyDown={(e) => {
            // Tab inserts spaces instead of leaving the editor
            if (e.key === 'Tab') {
              e.preventDefault()
              const el = e.currentTarget
              const { selectionStart: s, selectionEnd: en } = el
              const next = code.slice(0, s) + '    ' + code.slice(en)
              setCode(next)
              requestAnimationFrame(() => el.setSelectionRange(s + 4, s + 4))
            }
          }}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button leftSection={<IconSend size={16} />} disabled={!code.trim()} loading={busy} onClick={() => onSend(code, lang ?? 'plaintext', name)}>
            {t('chat.send')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  )
}

// ================================================================ new conversation

function NewConversation({ opened, onClose, onCreated }: { opened: boolean; onClose: () => void; onCreated: (id: number) => void }) {
  const { t } = useTranslation()
  const { user } = useAuth()
  const qc = useQueryClient()
  const users = useUsers()
  const [mode, setMode] = useState<'direct' | 'group'>('direct')
  const [person, setPerson] = useState<string | null>(null)
  const [title, setTitle] = useState('')
  const [members, setMembers] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const options = useMemo(
    () => (users.data ?? []).filter((u) => u.active && u.id !== user.id).map((u) => ({ value: String(u.id), label: `${u.full_name || u.username} (@${u.username})` })),
    [users.data, user.id],
  )
  useEffect(() => {
    if (opened) {
      setPerson(null)
      setTitle('')
      setMembers([])
    }
  }, [opened])

  const create = async () => {
    setBusy(true)
    try {
      const c =
        mode === 'direct'
          ? await api<Conversation>('/chat/direct', { json: { user_id: Number(person) } })
          : await api<Conversation>('/chat/groups', { json: { title, member_ids: members.map(Number) } })
      qc.invalidateQueries({ queryKey: ['chat-conversations'] })
      onClose()
      onCreated(c.id)
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal opened={opened} onClose={onClose} title={t('chat.new')}>
      <Stack>
        <SegmentedControl
          value={mode}
          onChange={(v) => setMode(v as 'direct' | 'group')}
          data={[
            { value: 'direct', label: t('chat.direct') },
            { value: 'group', label: t('chat.group') },
          ]}
        />
        {mode === 'direct' ? (
          <Select label={t('chat.pickPerson')} data={options} value={person} onChange={setPerson} searchable data-autofocus />
        ) : (
          <>
            <TextInput label={t('chat.groupName')} placeholder={t('chat.groupNamePlaceholder')} value={title} onChange={(e) => setTitle(e.currentTarget.value)} data-autofocus />
            <MultiSelect label={t('chat.members')} data={options} value={members} onChange={setMembers} searchable />
          </>
        )}
        <Button onClick={create} loading={busy} disabled={mode === 'direct' ? !person : !title.trim()}>
          {mode === 'direct' ? t('chat.start') : t('chat.create')}
        </Button>
      </Stack>
    </Modal>
  )
}
