import { Menu } from '@mantine/core'
import { IconFileTypePdf, IconPrinter } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api } from '../api'

/** Menu items to export a page, alone or with the pages inside it: PDF (LaTeX on the server, or the browser's print), LaTeX, Markdown, ZIP, .eln. */
export default function ExportItems({ id, tree }: { id: number; tree: boolean }) {
  const { t } = useTranslation()
  const caps = useQuery({ queryKey: ['export-caps'], queryFn: () => api<{ pdf: boolean }>('/export/capabilities'), staleTime: Infinity })
  const one = `/api/export/entries/${id}`
  const all = `/api/export/pages/${id}`
  return (
    <>
      {caps.data?.pdf && <Menu.Item component="a" href={`${one}.pdf`} leftSection={<IconFileTypePdf size={16} />}>{t('export.pdf')}</Menu.Item>}
      <Menu.Item leftSection={<IconPrinter size={16} />} onClick={() => setTimeout(() => window.print(), 300)}>{t('export.print')}</Menu.Item>
      <Menu.Item component="a" href={`${one}.tex`}>{t('export.latex')}</Menu.Item>
      <Menu.Item component="a" href={`${one}.md`}>{t('export.markdown')}</Menu.Item>
      <Menu.Item component="a" href={`${one}.zip`}>{t('export.zip')}</Menu.Item>
      {!tree && <Menu.Item component="a" href={`${all}.eln`}>{t('export.eln')}</Menu.Item>}
      {tree && (
        <>
          <Menu.Label>{t('export.withInside')}</Menu.Label>
          {caps.data?.pdf && <Menu.Item component="a" href={`${all}.pdf`} leftSection={<IconFileTypePdf size={16} />}>{t('export.pdf')}</Menu.Item>}
          <Menu.Item component="a" href={`${all}.tex`}>{t('export.latex')}</Menu.Item>
          <Menu.Item component="a" href={`${all}.eln`}>{t('export.eln')}</Menu.Item>
        </>
      )}
      {caps.data && !caps.data.pdf && <Menu.Label>{t('export.noLatex')}</Menu.Label>}
    </>
  )
}
