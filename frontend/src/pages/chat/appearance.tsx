import { Button, ColorSwatch, FileButton, Group, SegmentedControl, Slider, Stack, Tabs, Text, Tooltip } from '@mantine/core'
import { IconCheck, IconPhotoUp } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Conversation } from '../../api'

export interface ChatSettings {
  email_mode: 'never' | 'offline' | 'always'
  layout: 'bubbles' | 'list'
  accent: string
  wallpaper: string
  wallpaper_dim: number
  font_size: number
}

export const ACCENTS = ['indigo', 'blue', 'cyan', 'teal', 'green', 'lime', 'yellow', 'orange', 'red', 'pink', 'grape', 'violet', 'gray']
export const WALLPAPERS = ['default', 'graph', 'notebook', 'blackboard', 'aurora', 'stars', 'waves', 'dots', 'plain']

export function useChatSettings() {
  return useQuery({ queryKey: ['chat-settings'], queryFn: () => api<ChatSettings>('/chat/settings') })
}

/** className + style for the message area, from my general settings and this conversation's overrides. */
export function useChatLook(conv?: Conversation) {
  const s = useChatSettings().data
  const wallpaper = conv?.wallpaper || s?.wallpaper || 'default'
  const accent = conv?.accent || s?.accent || 'indigo'
  const custom = wallpaper.startsWith('img:')
  return {
    layout: s?.layout ?? 'bubbles',
    className: custom ? 'wp-custom' : wallpaper === 'default' ? '' : `wp-${wallpaper}`,
    style: {
      '--chat-accent': `var(--mantine-color-${accent}-filled)`,
      '--chat-accent-light': `var(--mantine-color-${accent}-light)`,
      '--chat-font': `${s?.font_size ?? 15}px`,
      '--wp-dim': String((s?.wallpaper_dim ?? 0) / 100),
      ...(custom ? { backgroundImage: `url(/api/chat/wallpapers/${wallpaper.slice(4)})` } : {}),
    } as React.CSSProperties,
  }
}

function Swatch({ value, active, onClick }: { value: string; active: boolean; onClick: () => void }) {
  const { t } = useTranslation()
  return (
    <Tooltip label={t(`chat.wallpapers.${value}`)}>
      <div className={`wp-swatch ${value === 'default' ? '' : `wp-${value}`}`} data-active={active || undefined} onClick={onClick}
        style={value === 'default' ? { background: 'var(--mantine-color-body)', outline: '1px solid var(--mantine-color-default-border)' } : undefined} />
    </Tooltip>
  )
}

/** Appearance editor: for all conversations, or only for this one. */
export function AppearancePanel({ conv }: { conv: Conversation }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const s = useChatSettings().data
  const [scope, setScope] = useState<'all' | 'this'>('all')
  const [uploading, setUploading] = useState(false)
  if (!s) return null

  const saveAll = async (patch: Partial<ChatSettings>) => qc.setQueryData(['chat-settings'], await api('/chat/settings', { method: 'PUT', json: patch }))
  const saveThis = async (patch: { wallpaper?: string; accent?: string }) => {
    await api(`/chat/conversations/${conv.id}/me`, { method: 'PATCH', json: patch })
    qc.invalidateQueries({ queryKey: ['chat-conversations'] })
  }
  const save = (patch: { wallpaper?: string; accent?: string }) => (scope === 'all' ? saveAll(patch) : saveThis(patch))
  const wallpaper = scope === 'all' ? s.wallpaper : conv.wallpaper
  const accent = scope === 'all' ? s.accent : conv.accent

  const upload = async (file: File | null) => {
    if (!file) return
    setUploading(true)
    try {
      const form = new FormData()
      form.append('file', file)
      const out = await api<{ value: string }>('/chat/wallpapers', { body: form })
      await save({ wallpaper: out.value })
    } finally {
      setUploading(false)
    }
  }

  return (
    <Stack gap="sm">
      <Tabs value={scope} onChange={(v) => setScope((v as 'all' | 'this') ?? 'all')}>
        <Tabs.List grow>
          <Tabs.Tab value="all">{t('chat.lookAll')}</Tabs.Tab>
          <Tabs.Tab value="this">{t('chat.lookThis')}</Tabs.Tab>
        </Tabs.List>
      </Tabs>
      <Text size="sm" fw={500}>
        {t('chat.wallpaper')}
      </Text>
      <Group gap={8}>
        {scope === 'this' && (
          <Tooltip label={t('chat.useGeneral')}>
            <Button size="xs" variant={!wallpaper ? 'filled' : 'default'} h={44} onClick={() => save({ wallpaper: '' })}>
              {t('chat.general')}
            </Button>
          </Tooltip>
        )}
        {WALLPAPERS.map((w) => (
          <Swatch key={w} value={w} active={wallpaper === w} onClick={() => save({ wallpaper: w })} />
        ))}
        <FileButton accept="image/png,image/jpeg,image/webp,image/gif" onChange={upload}>
          {(props) => (
            <Tooltip label={t('chat.ownPicture')}>
              <Button {...props} variant={wallpaper?.startsWith('img:') ? 'filled' : 'default'} h={44} w={64} p={0} loading={uploading}>
                <IconPhotoUp size={20} />
              </Button>
            </Tooltip>
          )}
        </FileButton>
      </Group>
      {scope === 'all' && wallpaper !== 'default' && (
        <div>
          <Text size="xs" c="dimmed">
            {t('chat.dim')}
          </Text>
          <Slider value={s.wallpaper_dim} min={0} max={80} step={5} onChangeEnd={(v) => saveAll({ wallpaper_dim: v })} label={(v) => `${v}%`} />
        </div>
      )}
      <Text size="sm" fw={500}>
        {t('chat.color')}
      </Text>
      <Group gap={6}>
        {scope === 'this' && (
          <Button size="compact-xs" variant={!accent ? 'filled' : 'default'} onClick={() => save({ accent: '' })}>
            {t('chat.general')}
          </Button>
        )}
        {ACCENTS.map((c) => (
          <ColorSwatch key={c} component="button" color={`var(--mantine-color-${c}-filled)`} onClick={() => save({ accent: c })} style={{ cursor: 'pointer' }} size={26}>
            {accent === c && <IconCheck size={14} color="#fff" />}
          </ColorSwatch>
        ))}
      </Group>
      {scope === 'all' && (
        <>
          <Text size="sm" fw={500}>
            {t('chat.layout')}
          </Text>
          <SegmentedControl value={s.layout} onChange={(v) => saveAll({ layout: v as ChatSettings['layout'] })}
            data={[{ value: 'bubbles', label: t('chat.layoutBubbles') }, { value: 'list', label: t('chat.layoutList') }]} />
          <Text size="sm" fw={500}>
            {t('chat.fontSize')}
          </Text>
          <Slider value={s.font_size} min={12} max={20} step={1} marks={[{ value: 12, label: 'A' }, { value: 20, label: 'A+' }]} onChangeEnd={(v) => saveAll({ font_size: v })} mb="md" />
        </>
      )}
    </Stack>
  )
}
