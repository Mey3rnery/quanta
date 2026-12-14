import { Button, Group, Modal, Stack, Switch, Text, TextInput } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconCpu, IconFileText, IconFlask, IconListCheck, IconMicroscope, IconScribble, IconUsers, IconX } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import type { BlockEditorHandle } from '../../components/blocks/BlockEditor'
import { builtinTemplates, type Template } from '../../components/blocks/templates'

interface SavedTemplate { id: number; name: string; description: string; icon: string; blocks: string; tags: string[]; shared: boolean; author: string | null; mine: boolean }

function useTemplates() {
  const { t } = useTranslation()
  const saved = useQuery({ queryKey: ['entry-templates'], queryFn: () => api<SavedTemplate[]>('/entry-templates') })
  const own: Template[] = (saved.data ?? []).map((s) => ({ ...s, id: `saved-${s.id}`, icon: s.icon || '📄', blocks: JSON.parse(s.blocks) }))
  return [...builtinTemplates(t), ...own]
}

const ICON: Record<string, typeof IconFlask> = { measure: IconMicroscope, simulation: IconCpu, synthesis: IconFlask, meeting: IconUsers, sop: IconListCheck }

/** Small buttons with the templates: on an empty page and on the notebook's home. */
export function Templates({ onPick, onBook, label, blank }: { onPick: (tpl: Template | null) => void; onBook: () => void; label: string; blank?: boolean }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const remove = async (tpl: Template) => {
    await api(`/entry-templates/${tpl.id.replace('saved-', '')}`, { method: 'DELETE' })
    qc.invalidateQueries({ queryKey: ['entry-templates'] })
  }
  const all = useTemplates()
  return (
    <div className="nb-tpls no-print">
      <Text size="sm" c="dimmed" mb={8}>{label}</Text>
      <Group gap={8}>
        {blank && <Button variant="default" radius="xl" size="sm" leftSection={<IconFileText size={16} stroke={1.6} />} onClick={() => onPick(null)}>{t('notebook.tplBlank')}</Button>}
        <Button variant="default" radius="xl" size="sm" title={t('ink.bookSub')} leftSection={<IconScribble size={16} stroke={1.6} />} onClick={onBook}>{t('ink.book')}</Button>
        {all.map((tpl) => {
          const I = ICON[tpl.icon]
          return (
            <Button key={tpl.id} variant="default" radius="xl" size="sm" title={tpl.description || (tpl.shared ? t('notebook.tplSharedBy', { name: tpl.author ?? '' }) : undefined)}
              leftSection={I ? <I size={16} stroke={1.6} /> : <span className="emoji">{tpl.icon}</span>}
              rightSection={tpl.mine && <IconX size={13} role="button" aria-label={t('notebook.tplDelete')} onClick={(e) => { e.stopPropagation(); remove(tpl) }} />}
              onClick={() => onPick(tpl)}>{tpl.name}</Button>
          )
        })}
      </Group>
    </div>
  )
}

export function SaveTemplateModal({ onClose, handle, tags }: { onClose: () => void; handle: BlockEditorHandle | null; tags: string[] }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [name, setName] = useState('')
  const [icon, setIcon] = useState('📄')
  const [description, setDescription] = useState('')
  const [shared, setShared] = useState(false)
  const save = async () => {
    if (!handle || !name.trim()) return
    try {
      await api('/entry-templates', { json: { name, icon, description, shared, tags, blocks: handle.blocks() } })
      qc.invalidateQueries({ queryKey: ['entry-templates'] })
      notifications.show({ color: 'green', message: t('notebook.tplSaved') })
      onClose()
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    }
  }
  return (
    <Modal opened onClose={onClose} title={t('notebook.tplSaveTitle')}>
      <Stack>
        <Text size="sm" c="dimmed">{t('notebook.tplSaveHelp')}</Text>
        <Group align="flex-end" wrap="nowrap">
          <TextInput label={t('notebook.tplIcon')} value={icon} onChange={(e) => setIcon(e.currentTarget.value)} w={70} maxLength={8} />
          <TextInput label={t('notebook.tplName')} value={name} onChange={(e) => setName(e.currentTarget.value)} style={{ flex: 1 }} data-autofocus />
        </Group>
        <TextInput label={t('notebook.tplDescription')} value={description} onChange={(e) => setDescription(e.currentTarget.value)} />
        <Switch label={t('notebook.tplShare')} description={t('notebook.tplShareHelp')} checked={shared} onChange={(e) => setShared(e.currentTarget.checked)} />
        <Button onClick={save} disabled={!name.trim()}>{t('common.save')}</Button>
      </Stack>
    </Modal>
  )
}
