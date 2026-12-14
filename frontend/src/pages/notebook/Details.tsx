import { ActionIcon, Alert, Anchor, Button, FileButton, Group, Stack, Text, Timeline, Tooltip } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconAlertTriangle, IconCopy, IconPaperclip, IconShieldCheck, IconUpload } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type Attachment, type Entry, type Revision, type VerifyResult } from '../../api'
import Comments from '../../components/Comments'
import { Backlinks } from '../../components/links'
import { PageWork } from '../research/Reviews'
import { Signatures } from '../../components/Signatures'
import { fmtDate, fmtSize } from '../../i18n'

function mdLink(a: Attachment) {
  const url = `/api/attachments/${a.id}`
  return a.media_type.startsWith('image/') ? `![${a.filename}](${url})` : `[${a.filename}](${url})`
}

/** The side panel of a page: comments, files, signatures, history. */
export default function Details({ entry: e, rev, canEdit, isAuthor, beforeSign }: { entry: Entry; rev: number; canEdit: boolean; isAuthor: boolean; beforeSign?: () => Promise<unknown> }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const id = e.id
  const [verify, setVerify] = useState<VerifyResult | null>(null)
  const revisions = useQuery({ queryKey: ['revisions', id], queryFn: () => api<Revision[]>(`/entries/${id}/revisions`) })
  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      for (const f of files) {
        const fd = new FormData()
        fd.append('file', f)
        await api(`/entries/${id}/attachments`, { body: fd })
      }
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ['entry', id] }),
    onError: (err) => notifications.show({ color: 'red', message: err.message }),
  })
  const label = (text: string) => <Text size="xs" tt="uppercase" fw={600} c="dimmed" mb={6}>{text}</Text>
  return (
    <Stack gap="xl" pb="xl">
      {!e.trashed_at && <PageWork id={id} canAsk={canEdit} before={beforeSign} />}
      {!e.trashed_at && <Comments entryId={id} />}

      <section>
        {label(t('notebook.attachments'))}
        <Stack gap={6}>
          {e.attachments.length === 0 && <Text size="sm" c="dimmed">{t('common.none')}</Text>}
          {e.attachments.map((a) => (
            <Group key={a.id} gap={6} wrap="nowrap" align="flex-start">
              <IconPaperclip size={14} style={{ marginTop: 4, flexShrink: 0 }} />
              <div style={{ minWidth: 0, flex: 1 }}>
                <Anchor href={`/api/attachments/${a.id}`} size="sm" display="block" truncate>{a.filename}</Anchor>
                <Text className="hash" title={a.sha256}>{fmtSize(a.size)} · sha256 {a.sha256.slice(0, 10)}…</Text>
              </div>
              <Tooltip label={t('notebook.copyMd')}>
                <ActionIcon variant="subtle" size="sm" color="gray" aria-label={t('notebook.copyMd')} onClick={async () => { await navigator.clipboard?.writeText(mdLink(a)); notifications.show({ message: t('notebook.copied') }) }}><IconCopy size={14} /></ActionIcon>
              </Tooltip>
            </Group>
          ))}
          {canEdit && (
            <FileButton multiple onChange={(files) => files.length && upload.mutate(files)}>
              {(props) => <Button {...props} variant="default" size="xs" leftSection={<IconUpload size={14} />} loading={upload.isPending} mt={4} w="fit-content">{t('notebook.upload')}</Button>}
            </FileButton>
          )}
        </Stack>
      </section>

      <Signatures entryId={id} head={e.revision} isAuthor={isAuthor} beforeSign={beforeSign} />
      <Backlinks kind="entry" id={id} title={t('links.title')} />

      <section>
        {label(t('notebook.integrity'))}
        <Button variant="light" size="xs" leftSection={<IconShieldCheck size={16} />} onClick={async () => setVerify(await api<VerifyResult>(`/entries/${id}/verify`))}>{t('notebook.verify')}</Button>
        {verify && (verify.ok
          ? <Text size="sm" c="green" mt={6}>✓ {t('notebook.verifyOk', { n: verify.revisions })}</Text>
          : <Alert color="red" mt={6} p="xs" icon={<IconAlertTriangle size={16} />} title={t('notebook.verifyBad')}>{verify.problems.map((p) => <Text key={p} size="xs">{p}</Text>)}</Alert>)}
      </section>

      <section>
        {label(t('notebook.history'))}
        <Timeline active={0} bulletSize={14} lineWidth={2}>
          {[...(revisions.data ?? [])].reverse().map((r) => (
            <Timeline.Item key={r.number} title={<Anchor component={Link} to={`/notebook/entries/${id}/rev/${r.number}`} size="sm" fw={rev === r.number ? 700 : 400}>{t('notebook.rev', { n: r.number })}</Anchor>}>
              <Text size="xs" c="dimmed">{fmtDate(r.created_at)} · @{r.author}</Text>
              {r.number > 1 && <Anchor component={Link} to={`/notebook/entries/${id}/compare/${r.number - 1}/${r.number}`} size="xs">{t('compare.open')}</Anchor>}
              <Text className="hash" title={r.hash}>{r.hash.slice(0, 16)}…</Text>
            </Timeline.Item>
          ))}
        </Timeline>
      </section>
    </Stack>
  )
}
