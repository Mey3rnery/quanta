import { Button, Grid, Group, Paper, ScrollArea, Stack, TagsInput, Text, Textarea, TextInput, Title } from '@mantine/core'
import { useDebouncedValue, useHotkeys } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, type Entry } from '../../api'
import Markdown from '../../components/Markdown'
import { SlashHint, SnippetMenu } from '../../components/MathTools'
import { useProjects } from './EntryList'

export default function EntryEditor() {
  const { t } = useTranslation()
  const params = useParams()
  const entryId = params.entryId ? Number(params.entryId) : null
  const navigate = useNavigate()
  const qc = useQueryClient()
  const projects = useProjects()

  const existing = useQuery({
    queryKey: ['entry', entryId],
    queryFn: () => api<Entry>(`/entries/${entryId}`),
    enabled: entryId !== null,
  })

  const [title, setTitle] = useState('')
  const [body, setBody] = useState('')
  const [tags, setTags] = useState<string[]>([])
  const [saving, setSaving] = useState(false)
  const bodyRef = useRef<HTMLTextAreaElement>(null)
  const [loaded, setLoaded] = useState(entryId === null)

  useEffect(() => {
    if (existing.data && !loaded) {
      setTitle(existing.data.title)
      setBody(existing.data.body)
      setTags(existing.data.tags)
      setLoaded(true)
    }
  }, [existing.data, loaded])

  const [debouncedBody] = useDebouncedValue(body, 250)
  const preview = useQuery({
    queryKey: ['render', debouncedBody],
    queryFn: () => api<{ html: string }>('/render', { json: { body: debouncedBody } }),
    placeholderData: (prev) => prev,
    staleTime: Infinity,
  })

  const projectId = entryId === null ? Number(params.projectId) : existing.data?.project_id
  const project = projects.data?.find((p) => p.id === projectId)

  const save = async () => {
    if (!title.trim()) {
      notifications.show({ color: 'red', message: t('notebook.titleRequired') })
      return
    }
    setSaving(true)
    try {
      const payload = { title: title.trim(), body, tags }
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

  useHotkeys([['mod+S', save]], [])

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
          <Button variant="default" component={Link} to={cancelTo}>
            {t('common.cancel')}
          </Button>
          <Button onClick={save} loading={saving}>
            {t('common.save')}
          </Button>
        </Group>
      </Group>

      <TextInput
        placeholder={t('notebook.titleField')}
        size="lg"
        value={title}
        onChange={(e) => setTitle(e.currentTarget.value)}
        autoFocus={entryId === null}
      />
      <TagsInput placeholder={t('notebook.tagsPlaceholder')} value={tags} onChange={setTags} clearable splitChars={[',', ' ']} />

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
    </Stack>
  )
}
