// The record of one reading: what the instrument sent, who took it, when. What a page's chip opens.
import { Alert, Anchor, Code, Paper, Stack, Table, Text, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { api } from '../../api'
import { Backlinks } from '../../components/links'
import { fmtDate } from '../../i18n'
import { type Measure, saying } from './wire'

export default function MeasurePage() {
  const { t, i18n } = useTranslation(), { id } = useParams()
  const q = useQuery({ queryKey: ['measure', id], queryFn: () => api<Measure>(`/measures/${id}`), retry: false })
  if (q.isError) return <Alert color="orange">{q.error.message}</Alert>
  const m = q.data
  if (!m) return null
  const rows: [string, React.ReactNode][] = [
    [t('inst.instrument'), m.instrument_id ? <Anchor component={Link} to="/instruments" size="sm">{m.instrument}</Anchor> : m.instrument], [t('inst.identity'), m.identity], [t('inst.quantity'), m.quantity],
    [t('inst.who'), m.user], [t('inst.when'), fmtDate(m.at)], [t('inst.stable'), m.stable === null ? t('inst.doesntSay') : t(m.stable ? 'inst.yes' : 'inst.no')],
    [t('inst.how'), t(`inst.vias.${m.via}` as 'inst.vias.server')],
  ]
  return (
    <Stack maw={640}>
      <div><Text size="sm" c="dimmed">{t('inst.reading')} #{m.id}</Text><Title order={1} style={{ fontVariantNumeric: 'tabular-nums' }}>{saying(m, i18n.language)}</Title></div>
      {m.via === 'demo' && <Alert color="orange" variant="light">{t('inst.pretend')}</Alert>}
      <Paper withBorder><Table verticalSpacing="xs"><Table.Tbody>{rows.filter(([, v]) => v).map(([k, v]) => <Table.Tr key={k}><Table.Td c="dimmed" w={190}>{k}</Table.Td><Table.Td>{v}</Table.Td></Table.Tr>)}</Table.Tbody></Table></Paper>
      <div><Text size="sm" fw={600} mb={4}>{t('inst.raw')}</Text><Code block>{m.raw.trim()}</Code><Text size="xs" c="dimmed" mt={4}>{t('inst.rawHelp')}</Text></div>
      <Backlinks kind="measure" id={m.id} showData={false} />
    </Stack>
  )
}
