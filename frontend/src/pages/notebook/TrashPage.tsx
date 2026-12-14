import { Button, Text } from '@mantine/core'
import { IconArrowBackUp } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type EntrySummary } from '../../api'
import { fmtDate } from '../../i18n'
import { TopBar } from './NotebookShell'
import { PageIcon, useNotebookActions, useTitle } from './tree'

export default function TrashPage() {
  const { t } = useTranslation()
  const name = useTitle()
  const { restore } = useNotebookActions()
  const rows = useQuery({ queryKey: ['notebook-trash'], queryFn: () => api<EntrySummary[]>('/notebook/trash') })
  return (
    <>
      <TopBar label={<span>{t('nb.trash')}</span>} />
      <div className="nb-col nb-home">
        <div><h1 className="nb-title">{t('nb.trash')}</h1><Text c="dimmed" size="sm" mt={4}>{t('nb.trashHelp')}</Text></div>
        {rows.data?.length === 0 && <Text c="dimmed" ta="center" py="xl">{t('nb.trashEmpty')}</Text>}
        <div className="nb-list">
          {rows.data?.map((e) => (
            <div key={e.id}>
              <PageIcon icon={e.icon} size={19} />
              <Link to={`/notebook/entries/${e.id}`} style={{ flex: 1, minWidth: 0 }}><Text size="sm" fw={500} truncate>{name(e.title)}</Text></Link>
              <Text size="xs" c="dimmed" className="nb-when">{t('nb.trashedAt', { date: fmtDate(e.trashed_at!) })}</Text>
              {e.level === 'full' && <Button variant="default" size="compact-sm" leftSection={<IconArrowBackUp size={15} />} onClick={() => restore(e.id)}>{t('nb.restore')}</Button>}
            </div>
          ))}
        </div>
      </div>
    </>
  )
}
