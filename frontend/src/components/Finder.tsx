// Ctrl+K: goes to any screen by the words people use ("pesar", "férias", "nitrogênio") and to the things of the lab by name.
// With nothing typed it is the map of the whole app.
import { Modal, Text, TextInput, UnstyledButton } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconSearch } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../auth'
import { ADMIN, AREAS, SCREENS } from './areas'
import { RefIcon, refUrl, searchRefs } from './links'

const plain = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()

export default function Finder({ opened, onClose }: { opened: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  return <Modal opened={opened} onClose={onClose} withCloseButton={false} padding={0} size={620} yOffset="10vh" radius="lg" aria-label={t('nav.find')}>{opened && <Find onClose={onClose} />}</Modal>
}

function Find({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation(), { can } = useAuth(), navigate = useNavigate()
  const [text, setText] = useState(''), [q] = useDebouncedValue(text.trim(), 200), [at, setAt] = useState(0)
  const all = useMemo(() => [...AREAS.flat(), ...(can('admin') ? [ADMIN] : [])].sort((a, b) => Number(a.screens.length > 1) - Number(b.screens.length > 1)).flatMap((a) => a.screens.map((k) => ({ key: k as string, to: SCREENS[k].to, label: t(`nav.screens.${k}`), area: t(`nav.areas.${a.key}`), icon: <a.icon size={18} stroke={1.6} />,
    name: plain(t(`nav.screens.${k}`)), words: plain(`${t(`nav.screens.${k}`)} ${t(`nav.areas.${a.key}`)} ${t(`nav.words.${k}`)}`) }))), [t, can])
  const things = useQuery({ queryKey: ['ref-search', q], queryFn: () => searchRefs(q), enabled: q.length > 1, staleTime: 30_000, placeholderData: (p) => p })
  const typed = plain(text.trim()).split(/\s+/).filter(Boolean)
  // each word has to begin some word of the screen; the ones with it in their own name come first
  const screens = all.filter((s) => typed.every((w) => ` ${s.words}`.includes(` ${w}`))).sort((a, b) => (typed.length ? Number(!` ${a.name}`.includes(` ${typed[0]}`)) - Number(!` ${b.name}`.includes(` ${typed[0]}`)) : 0))
  const refs = (text.trim().length > 1 ? things.data ?? [] : []).filter((h) => h.kind !== 'user').map((h) => ({ key: `${h.kind}${h.id}`, to: refUrl(h.kind, h.id), label: h.label || t('nb.untitled'), area: [t(`links.kinds.${h.kind}`), h.sub].filter(Boolean).join(' · '), icon: <RefIcon kind={h.kind} size={18} /> }))
  const hits = [...screens, ...refs]
  useEffect(() => setAt(0), [text])
  useEffect(() => { document.getElementById(`find-${at}`)?.scrollIntoView({ block: 'nearest' }) }, [at])
  const go = (h?: { to: string }) => { if (h) { onClose(); navigate(h.to) } }
  return (
    <>
      <TextInput variant="unstyled" size="md" px="md" py={6} data-autofocus leftSection={<IconSearch size={19} />} leftSectionWidth={48} placeholder={t('nav.findWhat')} aria-label={t('nav.findWhat')} value={text} onChange={(e) => setText(e.currentTarget.value)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') { e.preventDefault(); setAt((i) => Math.min(i + 1, hits.length - 1)) }
          if (e.key === 'ArrowUp') { e.preventDefault(); setAt((i) => Math.max(i - 1, 0)) }
          if (e.key === 'Enter') go(hits[at])
        }} />
      <div className="nb-hits find-hits">
        {hits.map((h, i) => {
          const head = i >= screens.length ? (i === screens.length ? t('nav.things') : '') : !typed.length && h.area !== hits[i - 1]?.area && h.area !== h.label ? h.area : ''
          return <div key={h.key}>{head && <Text size="xs" c="dimmed" fw={600} px="sm" pt={10} pb={4}>{head}</Text>}
            <UnstyledButton id={`find-${i}`} className="nb-hit" data-active={i === at || undefined} onMouseMove={() => setAt(i)} onClick={() => go(h)}>{h.icon}<Text size="sm" fw={500} truncate>{h.label}{(!!typed.length) && h.area !== h.label && <Text span size="xs" c="dimmed" ml={8}>{h.area}</Text>}</Text></UnstyledButton></div>
        })}
        {hits.length === 0 && !things.isFetching && <Text c="dimmed" ta="center" py="lg" size="sm">{t('nav.foundNothing')}</Text>}
      </div>
    </>
  )
}
