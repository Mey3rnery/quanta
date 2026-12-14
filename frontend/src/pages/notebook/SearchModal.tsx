import { Modal, Text, TextInput, UnstyledButton } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconSearch } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { api, type EntrySummary } from '../../api'
import { chain, find, PageIcon, useTitle, useTree } from './tree'

interface Hit { id: number; title: string; icon: string; snippet?: string | null }

export default function SearchModal({ opened, onClose }: { opened: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  return (
    <Modal opened={opened} onClose={onClose} withCloseButton={false} padding={0} size={620} yOffset="12vh" radius="lg" aria-label={t('nb.search')}>
      {opened && <Search onClose={onClose} />}
    </Modal>
  )
}

function Search({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const tree = useTree().data
  const name = useTitle()
  const [text, setText] = useState('')
  const [q] = useDebouncedValue(text.trim(), 180)
  const [at, setAt] = useState(0)
  const found = useQuery({ queryKey: ['entries', { q }], queryFn: () => api<EntrySummary[]>(`/entries?q=${encodeURIComponent(q)}`), enabled: !!q, placeholderData: (p) => p })
  const recent = (tree?.recent ?? []).map((id) => find(tree, id)).filter((p) => !!p)
  const hits: Hit[] = q ? found.data ?? [] : recent
  useEffect(() => setAt(0), [q])
  const open = (h?: Hit) => { if (h) { onClose(); navigate(`/notebook/entries/${h.id}`) } }
  return (
    <>
      <TextInput variant="unstyled" size="md" px="md" py={6} data-autofocus leftSection={<IconSearch size={19} />} leftSectionWidth={48} placeholder={t('notebook.searchPlaceholder')} value={text}
        onChange={(e) => setText(e.currentTarget.value)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') { e.preventDefault(); setAt((i) => Math.min(i + 1, hits.length - 1)) }
          if (e.key === 'ArrowUp') { e.preventDefault(); setAt((i) => Math.max(i - 1, 0)) }
          if (e.key === 'Enter') open(hits[at])
        }} />
      <div className="nb-hits">
        {!q && hits.length > 0 && <Text size="xs" c="dimmed" px="sm" py={4}>{t('nb.recent')}</Text>}
        {hits.map((h, i) => (
          <UnstyledButton key={h.id} className="nb-hit" data-active={i === at || undefined} onMouseEnter={() => setAt(i)} onClick={() => open(h)}>
            <PageIcon icon={h.icon} size={18} />
            <div style={{ minWidth: 0 }}>
              <Text size="sm" fw={500} truncate>{name(h.title)} <Text span size="xs" c="dimmed">{chain(tree, h.id).slice(0, -1).map((p) => name(p.title)).join(' / ')}</Text></Text>
              {/* escaped by the server, with <mark> around matches */}
              {h.snippet && <Text size="xs" c="dimmed" truncate><span dangerouslySetInnerHTML={{ __html: h.snippet }} /></Text>}
            </div>
          </UnstyledButton>
        ))}
        {q && found.data?.length === 0 && <Text c="dimmed" ta="center" py="lg" size="sm">{t('nb.nothingFound')}</Text>}
      </div>
    </>
  )
}
