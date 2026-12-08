import {
  ActionIcon,
  Alert,
  Anchor,
  Badge,
  Breadcrumbs,
  Button,
  FileButton,
  Grid,
  Group,
  Loader,
  Paper,
  Stack,
  Text,
  Timeline,
  Title,
  Tooltip,
} from '@mantine/core'
import { notifications } from '@mantine/notifications'
import {
  IconAlertTriangle,
  IconCopy,
  IconPaperclip,
  IconPencil,
  IconShieldCheck,
  IconUpload,
} from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Suspense, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import ExportMenu from '../../components/ExportMenu'
import { Backlinks } from '../../components/links'
import { Signatures } from '../../components/Signatures'
import Comments from '../../components/Comments'
import { api, type Attachment, type Entry, type Revision, type RevisionDetail, type VerifyResult } from '../../api'
import { useAuth } from '../../auth'
import Markdown from '../../components/Markdown'
import { fmtDate, fmtSize } from '../../i18n'
import { BlockEditor } from './EntryEditor'
import { useProjects } from './EntryList'

function mdLink(a: Attachment) {
  const url = `/api/attachments/${a.id}`
  return a.media_type.startsWith('image/') ? `![${a.filename}](${url})` : `[${a.filename}](${url})`
}

export default function EntryPage() {
  const { t } = useTranslation()
  const { user, can } = useAuth()
  const qc = useQueryClient()
  const params = useParams()
  const id = Number(params.entryId)
  const revNumber = params.rev ? Number(params.rev) : null
  const projects = useProjects()
  const [verify, setVerify] = useState<VerifyResult | null>(null)

  const entry = useQuery({ queryKey: ['entry', id], queryFn: () => api<Entry>(`/entries/${id}`) })
  const revisions = useQuery({ queryKey: ['revisions', id], queryFn: () => api<Revision[]>(`/entries/${id}/revisions`) })
  const oldRev = useQuery({
    queryKey: ['revision', id, revNumber],
    queryFn: () => api<RevisionDetail>(`/entries/${id}/revisions/${revNumber}`),
    enabled: revNumber !== null,
  })

  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      for (const f of files) {
        const fd = new FormData()
        fd.append('file', f)
        await api(`/entries/${id}/attachments`, { body: fd })
      }
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ['entry', id] }),
    onError: (e) => notifications.show({ color: 'red', message: e.message }),
  })

  if (entry.isPending) return null
  if (!entry.data) return <Text>{t('common.notFound')}</Text>
  const e = entry.data
  const project = projects.data?.find((p) => p.id === e.project_id)
  const viewingOld = revNumber !== null && revNumber !== e.revision && oldRev.data
  const canEdit = can('member') && (e.author === user.username || can('admin'))

  return (
    <Stack gap="md">
      <Breadcrumbs>
        <Anchor component={Link} to="/notebook" size="sm">
          {t('notebook.title')}
        </Anchor>
        {project && (
          <Anchor component={Link} to={`/notebook/projects/${project.id}`} size="sm">
            {project.name}
          </Anchor>
        )}
      </Breadcrumbs>

      {viewingOld && (
        <Alert color="yellow" variant="light">
          {t('notebook.viewingRevision', { n: revNumber, total: e.revision })}{' '}
          <Anchor component={Link} to={`/notebook/entries/${id}`}>
            {t('notebook.viewCurrent')} →
          </Anchor>
        </Alert>
      )}

      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <div>
          <Title order={2}>{viewingOld ? oldRev.data!.title : e.title}</Title>
          <Group gap={8} mt={6}>
            <Text size="sm" c="dimmed">
              {t('notebook.by', { name: e.author_name })} · {t('notebook.createdAt', { date: fmtDate(e.created_at) })}
            </Text>
            {e.tags.map((tag) => (
              <Badge key={tag} variant="light" size="sm" component={Link} to={`/notebook?tag=${encodeURIComponent(tag)}`} style={{ cursor: 'pointer' }}>
                #{tag}
              </Badge>
            ))}
          </Group>
        </div>
        <Group gap="xs" wrap="nowrap" className="no-print">
          {!viewingOld && <ExportMenu kind="entries" id={id} />}
          {canEdit && !viewingOld && (
            <Button variant="default" leftSection={<IconPencil size={16} />} component={Link} to={`/notebook/entries/${id}/edit`}>
              {t('common.edit')}
            </Button>
          )}
        </Group>
      </Group>

      <Grid gap="xl">
        <Grid.Col span={{ base: 12, md: 8.5 }}>
          {(viewingOld ? oldRev.data!.blocks : e.blocks) ? (
            <Paper withBorder py="lg" px={0} radius="md">
              <Suspense fallback={<Loader m="lg" />}>
                <BlockEditor key={viewingOld ? `r${revNumber}` : `h${e.revision}`} initial={viewingOld ? oldRev.data!.blocks : e.blocks} editable={false} />
              </Suspense>
            </Paper>
          ) : (
            <Paper withBorder p="lg" radius="md">
              <Markdown html={viewingOld ? oldRev.data!.html : e.html} />
            </Paper>
          )}
          {!viewingOld && <Comments entryId={id} />}
        </Grid.Col>

        <Grid.Col span={{ base: 12, md: 3.5 }}>
          <Stack gap="lg">
            <section>
              <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb={6}>
                {t('notebook.integrity')}
              </Text>
              <Button
                variant="light"
                size="xs"
                leftSection={<IconShieldCheck size={16} />}
                onClick={async () => setVerify(await api<VerifyResult>(`/entries/${id}/verify`))}
              >
                {t('notebook.verify')}
              </Button>
              {verify &&
                (verify.ok ? (
                  <Text size="sm" c="green" mt={6}>
                    ✓ {t('notebook.verifyOk', { n: verify.revisions })}
                  </Text>
                ) : (
                  <Alert color="red" mt={6} p="xs" icon={<IconAlertTriangle size={16} />} title={t('notebook.verifyBad')}>
                    {verify.problems.map((p) => (
                      <Text key={p} size="xs">
                        {p}
                      </Text>
                    ))}
                  </Alert>
                ))}
            </section>

            <section>
              <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb={6}>
                {t('notebook.attachments')}
              </Text>
              <Stack gap={6}>
                {e.attachments.length === 0 && (
                  <Text size="sm" c="dimmed">
                    {t('common.none')}
                  </Text>
                )}
                {e.attachments.map((a) => (
                  <Group key={a.id} gap={6} wrap="nowrap" align="flex-start">
                    <IconPaperclip size={14} style={{ marginTop: 4, flexShrink: 0 }} />
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <Anchor href={`/api/attachments/${a.id}`} size="sm" display="block" truncate>
                        {a.filename}
                      </Anchor>
                      <Text className="hash" title={a.sha256}>
                        {fmtSize(a.size)} · sha256 {a.sha256.slice(0, 10)}…
                      </Text>
                    </div>
                    <Tooltip label={t('notebook.copyMd')}>
                      <ActionIcon
                        variant="subtle"
                        size="sm"
                        color="gray"
                        onClick={async () => {
                          await navigator.clipboard.writeText(mdLink(a))
                          notifications.show({ message: t('notebook.copied') })
                        }}
                      >
                        <IconCopy size={14} />
                      </ActionIcon>
                    </Tooltip>
                  </Group>
                ))}
                {canEdit && !viewingOld && (
                  <FileButton multiple onChange={(files) => files.length && upload.mutate(files)}>
                    {(props) => (
                      <Button {...props} variant="default" size="xs" leftSection={<IconUpload size={14} />} loading={upload.isPending} mt={4}>
                        {t('notebook.upload')}
                      </Button>
                    )}
                  </FileButton>
                )}
              </Stack>
            </section>

            <Signatures entryId={id} head={e.revision} isAuthor={!!user && e.author === user.username} />

            <Backlinks kind="entry" id={id} title={t('links.title')} />

            <section>
              <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb={8}>
                {t('notebook.history')}
              </Text>
              <Timeline active={0} bulletSize={14} lineWidth={2}>
                {[...(revisions.data ?? [])].reverse().map((r) => (
                  <Timeline.Item
                    key={r.number}
                    title={
                      <Anchor component={Link} to={`/notebook/entries/${id}/rev/${r.number}`} size="sm" fw={(revNumber ?? e.revision) === r.number ? 700 : 400}>
                        {t('notebook.rev', { n: r.number })}
                      </Anchor>
                    }
                  >
                    <Text size="xs" c="dimmed">
                      {fmtDate(r.created_at)} · @{r.author}
                    </Text>
                    <Text className="hash" title={r.hash}>
                      {r.hash.slice(0, 16)}…
                    </Text>
                  </Timeline.Item>
                ))}
              </Timeline>
            </section>
          </Stack>
        </Grid.Col>
      </Grid>
    </Stack>
  )
}
