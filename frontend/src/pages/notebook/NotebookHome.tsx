import { Anchor, Button, Group, Text } from '@mantine/core'
import { IconX } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router-dom'
import { api, qs, type EntrySummary } from '../../api'
import { useAuth } from '../../auth'
import { fmtDate } from '../../i18n'
import EntryList from './EntryList'
import { coverProps } from './look'
import { TopBar } from './NotebookShell'
import { Templates } from './templates'
import { PageIcon, useNotebookActions, useTitle, useTree } from './tree'

export default function NotebookHome() {
  const { t } = useTranslation()
  const { user, can } = useAuth()
  const name = useTitle()
  const { create } = useNotebookActions()
  const tree = useTree().data
  const [params] = useSearchParams()
  const tag = params.get('tag') ?? undefined
  const q = params.get('q') ?? undefined
  const entries = useQuery({ queryKey: ['entries', { tag, q }], queryFn: () => api<EntrySummary[]>(`/entries${qs({ tag, q })}`) })
  const tags = useQuery({ queryKey: ['tags'], queryFn: () => api<string[]>('/tags') })
  const all = entries.data ?? []
  const recent = (tree?.recent ?? []).map((id) => all.find((e) => e.id === id)).filter((e) => !!e).slice(0, 6)
  const hour = new Date().getHours()
  const hello = t(hour < 5 || hour >= 18 ? 'nb.evening' : hour < 12 ? 'nb.morning' : 'nb.afternoon', { name: (user.full_name || user.username).split(' ')[0] })

  if (tag || q) {
    return (
      <>
        <TopBar label={<span>{t('nb.home')}</span>} />
        <div className="nb-col nb-home">
          <Group mb="lg"><h1 className="nb-title">{tag ? `#${tag}` : `“${q}”`}</h1><Button size="compact-sm" variant="default" component={Link} to="/notebook" leftSection={<IconX size={14} />}>{t('nb.clear')}</Button></Group>
          <EntryList entries={entries.data} loading={entries.isPending} />
        </div>
      </>
    )
  }
  return (
    <>
      <TopBar label={<span>{t('nb.home')}</span>} />
      <div className="nb-col nb-home">
        <h1 className="nb-hello">{hello}</h1>
        {can('member') && <Templates blank label={t('nb.newFrom')} onBook={() => create({ book: true })} onPick={(x) => create(x ? { title: '', blocks: x.blocks, tags: x.tags.map((v) => v.toLowerCase()) } : {})} />}
        {recent.length > 0 && (
          <section>
            <Text size="sm" c="dimmed" mb={8}>{t('nb.visited')}</Text>
            <div className="nb-cards">
              {recent.map((e) => {
                const c = e.cover ? coverProps(e.cover) : { className: 'nb-nocover' }
                return (
                  <Link key={e.id} to={`/notebook/entries/${e.id}`} className="nb-card">
                    <div {...c} className={`nb-card-top ${c.className.replace('nb-cover ', '')}`} />
                    <div className="nb-card-icon"><PageIcon icon={e.icon} size={26} /></div>
                    <Text fw={600} size="sm" lineClamp={2}>{name(e.title)}</Text>
                    <Text size="xs" c="dimmed" mt="auto" truncate>{e.author_name} · {fmtDate(e.updated_at)}</Text>
                  </Link>
                )
              })}
            </div>
          </section>
        )}
        <section>
          <Text size="sm" c="dimmed" mb={8}>{t('nb.latest')}</Text>
          <EntryList entries={entries.data?.slice(0, 12)} loading={entries.isPending} emptyText={t('nb.emptyHome')} />
        </section>
        {!!tags.data?.length && <Group gap={10}>{tags.data.map((x) => <Anchor key={x} size="sm" c="dimmed" component={Link} to={`/notebook?tag=${encodeURIComponent(x)}`}>#{x}</Anchor>)}</Group>}
      </div>
    </>
  )
}
