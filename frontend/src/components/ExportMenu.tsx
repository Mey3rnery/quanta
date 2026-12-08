import { Button, Menu } from '@mantine/core'
import { IconChevronDown, IconDownload, IconFileTypePdf, IconPrinter } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api } from '../api'

/** Export an entry or a whole project: PDF (LaTeX on the server, or the browser's print), LaTeX, Markdown, ZIP, .eln. */
export default function ExportMenu({ kind, id }: { kind: 'entries' | 'projects'; id: number }) {
  const { t } = useTranslation()
  const caps = useQuery({ queryKey: ['export-caps'], queryFn: () => api<{ pdf: boolean }>('/export/capabilities'), staleTime: Infinity })
  const base = `/api/export/${kind}/${id}`
  return (
    <Menu position="bottom-end" width={290}>
      <Menu.Target>
        <Button variant="default" leftSection={<IconDownload size={16} />} rightSection={<IconChevronDown size={14} />} className="no-print">
          {t('export.button')}
        </Button>
      </Menu.Target>
      <Menu.Dropdown>
        {caps.data?.pdf && <Menu.Item component="a" href={`${base}.pdf`} leftSection={<IconFileTypePdf size={16} />}>{t('export.pdf')}</Menu.Item>}
        {kind === 'entries' && <Menu.Item leftSection={<IconPrinter size={16} />} onClick={() => window.print()}>{t('export.print')}</Menu.Item>}
        <Menu.Item component="a" href={`${base}.tex`}>{t('export.latex')}</Menu.Item>
        {kind === 'entries' && <Menu.Item component="a" href={`${base}.md`}>{t('export.markdown')}</Menu.Item>}
        {kind === 'entries' && <Menu.Item component="a" href={`${base}.zip`}>{t('export.zip')}</Menu.Item>}
        {kind === 'projects' && <Menu.Item component="a" href={`${base}.eln`}>{t('export.eln')}</Menu.Item>}
        {!caps.data?.pdf && <Menu.Label>{t('export.noLatex')}</Menu.Label>}
      </Menu.Dropdown>
    </Menu>
  )
}
