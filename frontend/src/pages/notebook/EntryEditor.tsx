import { ActionIcon, Alert, Button, Card, Grid, Group, Loader, Modal, Paper, ScrollArea, SimpleGrid, Stack, Switch, TagsInput, Text, Textarea, TextInput, Title, Tooltip } from '@mantine/core'
import { useDebouncedValue, useHotkeys } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconBookmark, IconCpu, IconFile, IconFlask, IconListCheck, IconMicroscope, IconTrash, IconUsers, IconWand } from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { api, type Entry } from '../../api'
import type { BlockEditorHandle } from '../../components/blocks/BlockEditor'
import { builtinTemplates, type Template } from '../../components/blocks/templates'
import Markdown from '../../components/Markdown'
import { SlashHint, SnippetMenu } from '../../components/MathTools'
import type { RefHit } from '../../components/links'
import { useProjects } from './EntryList'

export const BlockEditor = lazy(() => import('../../components/blocks/BlockEditor'))

interface SavedTemplate { id: number; name: string; description: string; icon: string; blocks: string; tags: string[]; shared: boolean; author: string | null; mine: boolean }

export function useTemplates() {
  const { t } = useTranslation()
  const saved = useQuery({ queryKey: ['entry-templates'], queryFn: () => api<SavedTemplate[]>('/entry-templates') })
  const own: Template[] = (saved.data ?? []).map((s) => ({ id: `saved-${s.id}`, icon: s.icon || '📄', name: s.name, description: s.description, tags: s.tags, blocks: JSON.parse(s.blocks), mine: s.mine, shared: s.shared, author: s.author }))
  return { builtin: builtinTemplates(t), own }
}

const TPL_ICON: Record<string, typeof IconFile> = { measure: IconMicroscope, simulation: IconCpu, synthesis: IconFlask, meeting: IconUsers, sop: IconListCheck }
function TplIcon({ icon }: { icon?: string }) {
  const I = icon ? TPL_ICON[icon] : IconFile
  return I ? <I size={26} stroke={1.5} color="var(--mantine-primary-color-filled)" /> : <Text size="xl">{icon}</Text>
}

function TemplatePicker({ onPick }: { onPick: (tpl: Template | null) => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const { builtin, own } = useTemplates()
  const remove = async (tpl: Template) => {
    await api(`/entry-templates/${tpl.id.replace('saved-', '')}`, { method: 'DELETE' })
    qc.invalidateQueries({ queryKey: ['entry-templates'] })
  }
  const card = (tpl: Template | null) => (
    <Card key={tpl?.id ?? 'blank'} withBorder padding="md" className="card-link" style={{ cursor: 'pointer' }} onClick={() => onPick(tpl)}>
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <TplIcon icon={tpl?.icon} />
        {tpl?.mine && (
          <Tooltip label={t('notebook.tplDelete')}>
            <ActionIcon variant="subtle" color="gray" onClick={(e) => { e.stopPropagation(); remove(tpl) }}><IconTrash size={15} /></ActionIcon>
          </Tooltip>
        )}
      </Group>
      <Text fw={600} mt={4}>{tpl?.name ?? t('notebook.tplBlank')}</Text>
      <Text size="xs" c="dimmed">{tpl ? tpl.description || (tpl.shared ? t('notebook.tplSharedBy', { name: tpl.author ?? '' }) : t('notebook.tplMine')) : t('notebook.tplBlankDesc')}</Text>
    </Card>
  )
  return (
    <Stack>
      <Text c="dimmed">{t('notebook.tplChoose')}</Text>
      <SimpleGrid cols={{ base: 1, xs: 2, md: 3 }}>
        {card(null)}
        {builtin.map(card)}
      </SimpleGrid>
      {own.length > 0 && (
        <>
          <Title order={5} mt="sm">{t('notebook.tplOwn')}</Title>
          <SimpleGrid cols={{ base: 1, xs: 2, md: 3 }}>{own.map(card)}</SimpleGrid>
        </>
      )}
    </Stack>
  )
}

function SaveTemplateModal({ opened, onClose, handle, tags }: { opened: boolean; onClose: () => void; handle: BlockEditorHandle | null; tags: string[] }) {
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
    <Modal opened={opened} onClose={onClose} title={t('notebook.tplSaveTitle')}>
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

export default function EntryEditor() {
  const { t } = useTranslation()
  const params = useParams()
  const entryId = params.entryId ? Number(params.entryId) : null
  const navigate = useNavigate()
  const qc = useQueryClient()
  const projects = useProjects()
  // "Write it in the notebook" from a booking, equipment or sample page: title and @ references come ready
  const prefill = (useLocation().state as { prefill?: { title: string; refs: RefHit[] } } | null)?.prefill

  const existing = useQuery({
    queryKey: ['entry', entryId],
    queryFn: () => api<Entry>(`/entries/${entryId}`),
    enabled: entryId !== null,
  })

  const [title, setTitle] = useState(entryId === null ? prefill?.title ?? '' : '')
  const [body, setBody] = useState('')
  const [tags, setTags] = useState<string[]>([])
  const [saving, setSaving] = useState(false)
  const bodyRef = useRef<HTMLTextAreaElement>(null)
  const [loaded, setLoaded] = useState(entryId === null)
  // block editor: the starting document (JSON) and a handle to read it back when saving
  const [mode, setMode] = useState<'pick' | 'blocks' | 'markdown'>(entryId === null ? 'pick' : 'blocks')
  const [initialBlocks, setInitialBlocks] = useState<string>('')
  const handle = useRef<BlockEditorHandle | null>(null)
  const [tplOpen, setTplOpen] = useState(false)
  const [pendingMarkdown, setPendingMarkdown] = useState('')

  useEffect(() => {
    if (existing.data && !loaded) {
      setTitle(existing.data.title)
      setBody(existing.data.body)
      setTags(existing.data.tags)
      setInitialBlocks(existing.data.blocks)
      setMode(existing.data.blocks ? 'blocks' : 'markdown')
      setLoaded(true)
    }
  }, [existing.data, loaded])

  const [debouncedBody] = useDebouncedValue(body, 250)
  const preview = useQuery({
    queryKey: ['render', debouncedBody],
    queryFn: () => api<{ html: string }>('/render', { json: { body: debouncedBody } }),
    placeholderData: (prev) => prev,
    staleTime: Infinity,
    enabled: mode === 'markdown',
  })

  const projectId = entryId === null ? Number(params.projectId) : existing.data?.project_id
  const project = projects.data?.find((p) => p.id === projectId)

  const pick = (tpl: Template | null) => {
    const cites = entryId === null && prefill?.refs.length
      ? [{ type: 'paragraph', content: prefill.refs.flatMap((r) => [{ type: 'ref', props: { kind: r.kind, id: r.id, label: r.label } }, ' ']) }]
      : []
    const blocks = [...cites, ...(tpl ? tpl.blocks : [])]
    setInitialBlocks(blocks.length ? JSON.stringify(blocks) : '')
    if (tpl) setTags((old) => [...new Set([...old, ...tpl.tags.map((x) => x.toLowerCase())])])
    setMode('blocks')
  }

  const save = async () => {
    if (!title.trim()) {
      notifications.show({ color: 'red', message: t('notebook.titleRequired') })
      return
    }
    setSaving(true)
    try {
      const blocks = mode === 'blocks' && handle.current ? handle.current.blocks() : ''
      const payload = { title: title.trim(), body: blocks ? handle.current!.markdown() : body, blocks, tags }
      const saved =
        entryId === null
          ? await api<Entry>('/entries', { json: { ...payload, project_id: projectId } })
          : await api<Entry>(`/entries/${entryId}`, { method: 'PUT', json: payload })
      qc.invalidateQueries({ queryKey: ['entries'] })
      qc.invalidateQueries({ queryKey: ['projects'] })
      qc.invalidateQueries({ queryKey: ['revisions', saved.id] })
      qc.invalidateQueries({ queryKey: ['tags'] })
      qc.setQueryData(['entry', saved.id], saved)
      navigate(`/notebook/entries/${saved.id}`)
    } catch (e) {
      notifications.show({ color: 'red', message: (e as Error).message })
    } finally {
      setSaving(false)
    }
  }

  useHotkeys([['mod+S', save]], [], true)

  if (!loaded || (entryId === null && projects.isPending)) return null
  const cancelTo = entryId ? `/notebook/entries/${entryId}` : `/notebook/projects/${projectId}`

  return (
    <Stack gap="sm">
      <Group justify="space-between">
        <div>
          <Title order={2}>{entryId ? t('common.edit') : t('notebook.newEntry')}</Title>
          <Text size="sm" c="dimmed">
            {project?.name}
            {existing.data && ` · ${t('notebook.editHint', { n: existing.data.revision + 1 })}`}
          </Text>
        </div>
        <Group>
          <Text size="xs" c="dimmed" visibleFrom="sm">
            {t('notebook.shortcutSave')}
          </Text>
          {mode === 'blocks' && (
            <Button variant="subtle" leftSection={<IconBookmark size={16} />} onClick={() => setTplOpen(true)}>{t('notebook.tplSaveAs')}</Button>
          )}
          <Button variant="default" component={Link} to={cancelTo}>
            {t('common.cancel')}
          </Button>
          {mode !== 'pick' && (
            <Button onClick={save} loading={saving}>
              {t('common.save')}
            </Button>
          )}
        </Group>
      </Group>

      {mode === 'pick' ? (
        <TemplatePicker onPick={pick} />
      ) : (
        <>
          <TextInput
            placeholder={t('notebook.titleField')}
            size="lg"
            value={title}
            onChange={(e) => setTitle(e.currentTarget.value)}
            autoFocus={entryId === null}
          />
          <TagsInput placeholder={t('notebook.tagsPlaceholder')} value={tags} onChange={setTags} clearable splitChars={[',', ' ']} />
        </>
      )}

      {mode === 'blocks' && (
        <Paper withBorder py="md" px={0} mih={420}>
          <Text size="xs" c="dimmed" px="xl" mb={6}>{t('notebook.blocksHelp')}</Text>
          <Suspense fallback={<Loader m="xl" />}>
            <BlockEditor initial={initialBlocks} markdown={pendingMarkdown} onReady={(h) => { handle.current = h }} />
          </Suspense>
        </Paper>
      )}

      {mode === 'markdown' && (
        <>
          <Alert color="blue" variant="light" icon={<IconWand size={18} />}>
            <Group justify="space-between">
              <Text size="sm">{t('notebook.toBlocksHelp')}</Text>
              <Button size="xs" variant="light" onClick={() => { setInitialBlocks(''); setMode('blocks'); setPendingMarkdown(body) }}>{t('notebook.toBlocks')}</Button>
            </Group>
          </Alert>
          <Grid gap="md">
            <Grid.Col span={{ base: 12, md: 6 }}>
              <SlashHint text={body} onFix={setBody} />
              <Group justify="flex-end" mb={4}>
                <SnippetMenu textarea={bodyRef} value={body} onChange={setBody} />
              </Group>
              <Textarea
                ref={bodyRef}
                className="editor-text"
                placeholder={t('notebook.bodyPlaceholder')}
                value={body}
                onChange={(e) => setBody(e.currentTarget.value)}
                autosize
                minRows={22}
              />
            </Grid.Col>
            <Grid.Col span={{ base: 12, md: 6 }}>
              <Paper withBorder p="md" h="100%" mih={480}>
                <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb="xs">
                  {t('notebook.preview')}
                </Text>
                <ScrollArea.Autosize mah="70vh">
                  <Markdown html={preview.data?.html ?? ''} />
                </ScrollArea.Autosize>
              </Paper>
            </Grid.Col>
          </Grid>
        </>
      )}
      <SaveTemplateModal opened={tplOpen} onClose={() => setTplOpen(false)} handle={handle.current} tags={tags} />
    </Stack>
  )
}
