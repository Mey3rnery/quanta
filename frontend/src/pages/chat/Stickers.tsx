import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Group,
  List,
  Menu,
  Modal,
  Popover,
  ScrollArea,
  Stack,
  Switch,
  Tabs,
  Text,
  TextInput,
  Tooltip,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconMoodSmile, IconPlayerPlay, IconPlus, IconSettings, IconTrash, IconUpload, IconVolume } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'

export interface StickerItem {
  id: number
  kind: 'image' | 'animated' | 'video' | 'audio'
  media_type: string
  name: string
  emojis: string
  url: string
}
export interface Pack {
  id: number
  name: string
  author: string
  shared: boolean
  owner: string
  can_edit: boolean
  stickers: StickerItem[]
}

export function usePacks() {
  return useQuery({ queryKey: ['sticker-packs'], queryFn: () => api<Pack[]>('/stickers/packs') })
}

/** A sticker as shown in a message or in the picker. Audio stickers play on click. */
export function StickerView({ s, size = 160 }: { s: { kind: string; media_type: string; name: string; url: string }; size?: number }) {
  const audio = useRef<HTMLAudioElement>(null)
  if (s.kind === 'audio')
    return (
      <button type="button" className="sticker-audio" onClick={(e) => { e.stopPropagation(); audio.current && (audio.current.currentTime = 0); audio.current?.play() }} style={{ border: 0, cursor: 'pointer' }}>
        <IconVolume size={18} />
        <Text size="sm" fw={600} truncate maw={size}>
          {s.name || '♪'}
        </Text>
        <audio ref={audio} src={s.url} preload="none" />
      </button>
    )
  if (s.kind === 'video')
    return <video className="sticker" src={s.url} autoPlay loop muted playsInline style={{ maxWidth: size, maxHeight: size }} />
  return <img className="sticker" src={s.url} alt={s.name} loading="lazy" style={{ maxWidth: size, maxHeight: size }} />
}

/** 🙂 button in the composer: pick a sticker to send. */
export function StickerPicker({ onPick, disabled }: { onPick: (id: number) => void; disabled?: boolean }) {
  const { t } = useTranslation()
  const packs = usePacks()
  const [opened, setOpened] = useState(false)
  const [manage, setManage] = useState(false)
  const [q, setQ] = useState('')
  const all = packs.data ?? []
  const filtered = (p: Pack) => p.stickers.filter((s) => !q || `${s.name} ${s.emojis}`.toLowerCase().includes(q.toLowerCase()))

  return (
    <>
      <Popover opened={opened} onChange={setOpened} position="top-start" width={380} shadow="md" withinPortal>
        <Popover.Target>
          <Tooltip label={t('stickers.title')}>
            <ActionIcon variant="subtle" color="gray" size="lg" onClick={() => setOpened((o) => !o)} disabled={disabled} aria-label={t('stickers.title')}>
              <IconMoodSmile size={20} />
            </ActionIcon>
          </Tooltip>
        </Popover.Target>
        <Popover.Dropdown p="xs">
          <Group gap={6} mb={6} wrap="nowrap">
            <TextInput size="xs" placeholder={t('stickers.search')} value={q} onChange={(e) => setQ(e.currentTarget.value)} style={{ flex: 1 }} />
            <Tooltip label={t('stickers.manage')}>
              <ActionIcon variant="default" onClick={() => { setOpened(false); setManage(true) }} aria-label={t('stickers.manage')}>
                <IconSettings size={16} />
              </ActionIcon>
            </Tooltip>
          </Group>
          {all.length === 0 ? (
            <Stack align="center" py="md" gap="xs">
              <Text size="sm" c="dimmed" ta="center">
                {t('stickers.none')}
              </Text>
              <Button size="xs" leftSection={<IconUpload size={14} />} onClick={() => { setOpened(false); setManage(true) }}>
                {t('stickers.import')}
              </Button>
            </Stack>
          ) : (
            <Tabs defaultValue={String(all[0].id)} variant="pills">
              <ScrollArea type="auto" offsetScrollbars>
                <Tabs.List style={{ flexWrap: 'nowrap' }}>
                  {all.map((p) => (
                    <Tabs.Tab key={p.id} value={String(p.id)} px={8} py={4}>
                      <Text size="xs" truncate maw={110}>{p.name}</Text>
                    </Tabs.Tab>
                  ))}
                </Tabs.List>
              </ScrollArea>
              {all.map((p) => (
                <Tabs.Panel key={p.id} value={String(p.id)} pt={6}>
                  <ScrollArea.Autosize mah={300}>
                    <div className="sticker-grid">
                      {filtered(p).map((s) => (
                        <div key={s.id} className="sticker-cell" title={s.name} onClick={() => { onPick(s.id); setOpened(false) }}>
                          {s.kind === 'audio' ? (
                            <Stack gap={0} align="center"><IconVolume size={22} /><Text size="10px" lineClamp={2} ta="center">{s.name}</Text></Stack>
                          ) : (
                            <StickerView s={s} size={72} />
                          )}
                        </div>
                      ))}
                    </div>
                  </ScrollArea.Autosize>
                </Tabs.Panel>
              ))}
            </Tabs>
          )}
        </Popover.Dropdown>
      </Popover>
      <StickerManager opened={manage} onClose={() => setManage(false)} />
    </>
  )
}

/** Create packs, import from WhatsApp, share, delete. */
export function StickerManager({ opened, onClose }: { opened: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const packs = usePacks()
  const [active, setActive] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const mine = (packs.data ?? []).filter((p) => p.can_edit)
  const current = mine.find((p) => p.id === active) ?? mine[0]
  const refresh = () => qc.invalidateQueries({ queryKey: ['sticker-packs'] })

  const importFiles = async (files: FileList | File[] | null) => {
    if (!files || !files.length) return
    setBusy(true)
    try {
      let pack = current
      if (!pack) pack = await api<Pack>('/stickers/packs', { json: { name: t('stickers.newPackName') } })
      const form = new FormData()
      ;[...files].forEach((f) => form.append('files', f))
      const r = await api<{ added: number; skipped: { name: string; reason: string }[]; pack: Pack }>(`/stickers/packs/${pack.id}/import`, { body: form })
      setActive(r.pack.id)
      notifications.show({
        color: r.added ? 'green' : 'yellow',
        message: t('stickers.imported', { count: r.added }) + (r.skipped.length ? ` · ${t('stickers.skipped', { count: r.skipped.length })}` : ''),
      })
      refresh()
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal opened={opened} onClose={onClose} title={t('stickers.manage')} size="xl">
      <Stack>
        <Alert variant="light" color="green" title={t('stickers.fromWhatsApp')}>
          <List size="sm" spacing={4}>
            <List.Item>{t('stickers.howWeb')}</List.Item>
            <List.Item>{t('stickers.howAndroid')}</List.Item>
            <List.Item>{t('stickers.howPacks')}</List.Item>
            <List.Item>{t('stickers.howOther')}</List.Item>
          </List>
        </Alert>
        <Group gap={6}>
          {mine.map((p) => (
            <Badge key={p.id} size="lg" variant={p.id === current?.id ? 'filled' : 'light'} style={{ cursor: 'pointer' }} onClick={() => setActive(p.id)}>
              {p.name} ({p.stickers.length})
            </Badge>
          ))}
          <Button size="compact-sm" variant="subtle" leftSection={<IconPlus size={14} />}
            onClick={async () => { const p = await api<Pack>('/stickers/packs', { json: { name: t('stickers.newPackName') } }); setActive(p.id); refresh() }}>
            {t('stickers.newPack')}
          </Button>
        </Group>
        {current && (
          <Group justify="space-between">
            <TextInput size="xs" defaultValue={current.name} key={current.id + current.name}
              onBlur={(e) => e.currentTarget.value.trim() && e.currentTarget.value !== current.name && api(`/stickers/packs/${current.id}`, { method: 'PATCH', json: { name: e.currentTarget.value.trim() } }).then(refresh)} />
            <Group gap="xs">
              <Switch size="xs" label={t('stickers.shared')} checked={current.shared}
                onChange={(e) => api(`/stickers/packs/${current.id}`, { method: 'PATCH', json: { shared: e.currentTarget.checked } }).then(refresh)} />
              <ActionIcon color="red" variant="subtle" onClick={() => api(`/stickers/packs/${current.id}`, { method: 'DELETE' }).then(() => { setActive(null); refresh() })} aria-label={t('chat.delete')}>
                <IconTrash size={16} />
              </ActionIcon>
            </Group>
          </Group>
        )}
        <div
          className="sticker-drop"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => { e.preventDefault(); importFiles(e.dataTransfer.files) }}
          style={{ border: '2px dashed var(--mantine-color-default-border)', borderRadius: 12, padding: 14, textAlign: 'center' }}
        >
          <Button leftSection={<IconUpload size={16} />} loading={busy} onClick={() => input.current?.click()}>
            {t('stickers.import')}
          </Button>
          <Text size="xs" c="dimmed" mt={6}>
            {t('stickers.dropHint')}
          </Text>
          <input ref={input} type="file" hidden multiple accept=".webp,.png,.gif,.jpg,.jpeg,.mp4,.webm,.mp3,.ogg,.opus,.m4a,.wav,.zip,.wastickers"
            onChange={(e) => { importFiles(e.currentTarget.files); e.currentTarget.value = '' }} />
        </div>
        {current && current.stickers.length > 0 && (
          <ScrollArea.Autosize mah={320}>
            <div className="sticker-grid">
              {current.stickers.map((s) => (
                <Menu key={s.id} position="bottom" withinPortal>
                  <Menu.Target>
                    <div className="sticker-cell" title={s.name}>
                      {s.kind === 'audio' ? <Stack gap={0} align="center"><IconPlayerPlay size={20} /><Text size="10px" lineClamp={2}>{s.name}</Text></Stack> : <StickerView s={s} size={72} />}
                    </div>
                  </Menu.Target>
                  <Menu.Dropdown>
                    <Menu.Item color="red" leftSection={<IconTrash size={14} />} onClick={() => api(`/stickers/${s.id}`, { method: 'DELETE' }).then(refresh)}>
                      {t('chat.delete')}
                    </Menu.Item>
                  </Menu.Dropdown>
                </Menu>
              ))}
            </div>
          </ScrollArea.Autosize>
        )}
      </Stack>
    </Modal>
  )
}
