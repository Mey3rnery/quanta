import { Button, FileButton, Group, Popover, SimpleGrid, TextInput, UnstyledButton } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconMoodSmile, IconPhoto, IconUpload } from '@tabler/icons-react'
import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { useRefreshNotebook } from './tree'

const EMOJIS = '🧪 🔬 🧲 ⚛️ 🔭 🧫 ⚗️ 💎 🧬 📡 🌡️ ❄️ 🔥 ⚡ 💡 🔋 ☢️ ⚠️ 🧯 🥽 💻 🖥️ 📈 📊 🧮 📐 📏 ⚖️ 🔧 🛠️ ⚙️ 🧰 📓 📒 📕 📗 📘 📝 📄 📚 🗂️ 📁 📌 ✅ 🎯 🚀 ⭐ 🌊 🌀 🪐 🌙 🔴 🟠 🟡 🟢 🔵 🟣 💬 👥 🎓'.split(' ')
const COVERS = ['c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7', 'c8']

export function coverProps(cover: string): { className: string; style?: React.CSSProperties } {
  return cover.startsWith('/') ? { className: 'nb-cover', style: { backgroundImage: `url("${cover}")` } } : { className: `nb-cover nb-${cover}` }
}

function EmojiGrid({ value, onPick }: { value: string; onPick: (v: string) => void }) {
  const { t } = useTranslation()
  return (
    <>
      <div className="nb-emojis emoji">
        {EMOJIS.map((e) => <UnstyledButton key={e} aria-label={e} data-active={e === value || undefined} onClick={() => onPick(e)}>{e}</UnstyledButton>)}
      </div>
      <Group mt={6} gap="xs" wrap="nowrap">
        <TextInput size="xs" placeholder={t('nb.otherEmoji')} maxLength={16} style={{ flex: 1 }}
          onChange={(e) => { const v = e.currentTarget.value.trim(); if (/\p{Extended_Pictographic}/u.test(v)) onPick(v) }} />
        {value && <Button size="xs" variant="subtle" color="gray" onClick={() => onPick('')}>{t('nb.remove')}</Button>}
      </Group>
    </>
  )
}

/** Cover, icon and title of a page. Looks are saved at once: they are not part of the signed record. */
export default function PageHead({ id, icon, cover, canEdit, children }: { id: number; icon: string; cover: string; canEdit: boolean; children: ReactNode }) {
  const { t } = useTranslation()
  const refresh = useRefreshNotebook()
  const [iconOpen, setIconOpen] = useState(false)
  const [coverOpen, setCoverOpen] = useState(false)

  const save = async (v: { icon?: string; cover?: string }) => {
    setIconOpen(false)
    setCoverOpen(false)
    try {
      await api(`/entries/${id}/look`, { method: 'PUT', json: { icon, cover, ...v } })
      await refresh()
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  const upload = async (file: File | null) => {
    if (!file) return
    const body = new FormData()
    body.append('file', file)
    try {
      await save({ cover: (await api<{ url: string }>('/notebook-files', { body })).url })
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }

  const iconPicker = (target: React.ReactNode) => (
    <Popover opened={iconOpen} onChange={setIconOpen} width={300} position="bottom-start" withinPortal>
      <Popover.Target>{target}</Popover.Target>
      <Popover.Dropdown><EmojiGrid value={icon} onPick={(v) => save({ icon: v })} /></Popover.Dropdown>
    </Popover>
  )
  const coverPicker = (
    <Popover opened={coverOpen} onChange={setCoverOpen} width={300} position="bottom-end" withinPortal>
      <Popover.Target>
        <Button size="compact-sm" variant={cover ? 'default' : 'subtle'} color="gray" leftSection={<IconPhoto size={15} />} onClick={() => setCoverOpen((o) => !o)}>
          {cover ? t('nb.changeCover') : t('nb.addCover')}
        </Button>
      </Popover.Target>
      <Popover.Dropdown>
        <SimpleGrid cols={4} spacing={6}>
          {COVERS.map((c) => <UnstyledButton key={c} aria-label={c} className={`nb-swatch nb-${c}`} data-active={c === cover || undefined} onClick={() => save({ cover: c })} />)}
        </SimpleGrid>
        <Group mt="xs" gap="xs">
          <FileButton accept="image/png,image/jpeg,image/webp" onChange={upload}>
            {(p) => <Button {...p} size="xs" variant="default" leftSection={<IconUpload size={14} />}>{t('nb.ownImage')}</Button>}
          </FileButton>
          {cover && <Button size="xs" variant="subtle" color="gray" onClick={() => save({ cover: '' })}>{t('nb.remove')}</Button>}
        </Group>
      </Popover.Dropdown>
    </Popover>
  )

  return (
    <div className="nb-head">
      {cover && <div {...coverProps(cover)}>{canEdit && <div className="nb-cover-btn no-print">{coverPicker}</div>}</div>}
      <div className="nb-col">
        {icon && (
          <div className="nb-icon" data-over={cover ? true : undefined}>
            {canEdit
              ? iconPicker(<UnstyledButton className="nb-emoji emoji" aria-label={t('nb.changeIcon')} title={t('nb.changeIcon')} onClick={() => setIconOpen((o) => !o)}>{icon}</UnstyledButton>)
              : <span className="nb-emoji emoji">{icon}</span>}
          </div>
        )}
        <div className="nb-add no-print" data-top={!icon && !cover ? true : undefined} data-open={iconOpen || coverOpen || undefined}>
          {canEdit && !icon && iconPicker(<Button size="compact-sm" variant="subtle" color="gray" leftSection={<IconMoodSmile size={15} />} onClick={() => setIconOpen((o) => !o)}>{t('nb.addIcon')}</Button>)}
          {canEdit && !cover && coverPicker}
        </div>
        {children}
      </div>
    </div>
  )
}
