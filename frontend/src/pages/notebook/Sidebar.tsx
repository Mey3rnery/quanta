import { ActionIcon, Menu, ScrollArea, Text, Tooltip, UnstyledButton } from '@mantine/core'
import { useLocalStorage } from '@mantine/hooks'
import {
  IconArrowLeft, IconArrowRight, IconChevronRight, IconDots, IconEdit, IconFlask, IconHome, IconLayoutSidebarLeftCollapse, IconPlus, IconSearch, IconStar,
  IconStarOff, IconTrash, IconUsers, IconWorld,
} from '@tabler/icons-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation } from 'react-router-dom'
import { useAuth } from '../../auth'
import NotificationBell from '../../components/NotificationBell'
import { realId } from '../../offline/offline'
import { MoveModal, useMove } from './MovePage'
import { chain, childrenOf, find, PageIcon, planMove, useNotebookActions, useTitle, useTree, type PageNode, type Section, type Spot } from './tree'

export default function Sidebar({ onNavigate, onSearch, onHide }: { onNavigate?: () => void; onSearch: () => void; onHide?: () => void }) {
  const { t } = useTranslation()
  const { can } = useAuth()
  const { pathname } = useLocation()
  const tree = useTree().data
  const actions = useNotebookActions()
  const name = useTitle()
  const mover = useMove()
  const [open, setOpen] = useLocalStorage<number[]>({ key: 'quanta-nb-pages', defaultValue: [], getInitialValueInEffect: false })
  const [closed, setClosed] = useLocalStorage<string[]>({ key: 'quanta-nb-sections', defaultValue: [], getInitialValueInEffect: false })
  const [drag, setDrag] = useState<number | null>(null)
  const [over, setOver] = useState<{ key: string; at: string } | null>(null)
  const [moving, setMoving] = useState<number | null>(null)
  const writer = can('member')
  const current = realId(Number(pathname.match(/^\/notebook\/entries\/(-?\d+)/)?.[1])) || null

  // open the branches that lead to the page on screen
  useEffect(() => {
    const need = chain(tree, current).slice(0, -1).map((p) => p.id)
    if (need.length) setOpen((old) => (need.every((k) => old.includes(k)) ? old : [...new Set([...old, ...need])]))
  }, [current, !!tree]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!tree) return null
  const toggle = (id: number) => setOpen((old) => (old.includes(id) ? old.filter((x) => x !== id) : [...old, id]))
  const expand = (id: number) => setOpen((old) => [...new Set([...old, id])])
  const create = async (where: Parameters<typeof actions.create>[0]) => {
    if (where?.parent_id) expand(where.parent_id)
    if (await actions.create(where)) onNavigate?.()
  }

  const drop = (key: string, spotAt: (e: React.DragEvent) => Spot) => ({
    onDragOver: (e: React.DragEvent) => {
      if (drag === null) return
      e.stopPropagation()
      const spot = spotAt(e)
      if (planMove(tree, drag, spot)) { e.preventDefault(); setOver({ key, at: 'at' in spot ? spot.at : 'inside' }) } else setOver(null)
    },
    onDrop: async (e: React.DragEvent) => {
      e.preventDefault()
      e.stopPropagation()
      const spot = spotAt(e)
      const id = drag
      setOver(null)
      setDrag(null)
      if (id !== null && (await mover.go(id, spot)) && 'at' in spot && spot.at === 'inside') expand(spot.id)
    },
  })

  const row = (p: PageNode, depth: number, plain = false) => {
    const kids = plain ? [] : childrenOf(tree, p.id)
    const isOpen = !plain && open.includes(p.id)
    const starred = tree.favorites.includes(p.id)
    const key = String(p.id)
    const parent = find(tree, p.parent_id)
    const spotAt = (e: React.DragEvent): Spot => {
      const box = e.currentTarget.getBoundingClientRect()
      const y = (e.clientY - box.top) / box.height
      return { id: p.id, at: y < 0.28 ? 'before' : y > 0.72 ? 'after' : 'inside' }
    }
    return (
      <div key={p.id}>
        <div className="nb-row" data-active={current === p.id || undefined} data-drop={!plain && over?.key === key ? over.at : undefined} style={{ paddingLeft: 4 + depth * 12 }}
          draggable={writer && !plain} onDragEnd={() => { setDrag(null); setOver(null) }}
          onDragStart={(e) => { e.stopPropagation(); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', name(p.title)); setDrag(p.id) }}
          {...(plain ? {} : drop(key, spotAt))}>
          {/* like Notion: the icon turns into the open/close arrow when the mouse is over it */}
          {!plain && <button type="button" className="nb-twist" aria-expanded={isOpen} aria-label={t('nb.expand')} onClick={() => toggle(p.id)}><IconChevronRight size={15} /></button>}
          <Link draggable={false} to={`/notebook/entries/${p.id}`} title={name(p.title)} onClick={onNavigate}>
            <PageIcon icon={p.icon} /><span className="nb-name" data-empty={!p.title.trim() || undefined}>{name(p.title)}</span>
            {parent && parent.section !== p.section && p.section !== 'private' && (p.section === 'server' ? <IconWorld size={13} className="nb-mark" /> : <IconUsers size={13} className="nb-mark" />)}
          </Link>
          <Menu position="bottom-start" width={220} withinPortal>
            <Menu.Target><ActionIcon className="nb-dots" size={22} variant="subtle" color="gray" aria-label={t('nb.actions')}><IconDots size={15} /></ActionIcon></Menu.Target>
            <Menu.Dropdown>
              <Menu.Item leftSection={starred ? <IconStarOff size={15} /> : <IconStar size={15} />} onClick={() => actions.favorite(p.id, !starred)}>{starred ? t('nb.unstar') : t('nb.star')}</Menu.Item>
              {writer && p.level === 'full' && <Menu.Item leftSection={<IconArrowRight size={15} />} onClick={() => setMoving(p.id)}>{t('nb.moveTo')}</Menu.Item>}
              {writer && p.level === 'full' && <Menu.Item color="red" leftSection={<IconTrash size={15} />} onClick={() => actions.trash(p.id)}>{t('nb.toTrash')}</Menu.Item>}
            </Menu.Dropdown>
          </Menu>
          {writer && !plain && p.level !== 'view' && <ActionIcon className="nb-dots" size={22} variant="subtle" color="gray" aria-label={t('nb.newInside')} title={t('nb.newInside')} onClick={() => create({ parent_id: p.id })}><IconPlus size={15} /></ActionIcon>}
        </div>
        {isOpen && (kids.length ? kids.map((k) => row(k, depth + 1)) : <Text className="nb-none" style={{ paddingLeft: 32 + depth * 12 }}>{t('nb.noneInside')}</Text>)}
      </div>
    )
  }

  const section = (key: 'favorites' | Section, rows: PageNode[], opts: { add?: 'private' | 'server'; hint?: string } = {}) => {
    if (!rows.length && !opts.add) return null
    const shut = closed.includes(key)
    return (
      <section>
        <div className="nb-label" data-drop={over?.key === key ? 'inside' : undefined} {...(opts.add ? drop(key, () => ({ section: opts.add! })) : {})}>
          <button type="button" aria-expanded={!shut} onClick={() => setClosed((old) => (shut ? old.filter((x) => x !== key) : [...old, key]))}>{t(`nb.${key}`)}</button>
          {opts.add && writer && <ActionIcon className="nb-dots" size={20} variant="subtle" color="gray" aria-label={t('nb.newPage')} title={t('nb.newPage')} onClick={() => create({ scope: opts.add })}><IconPlus size={15} /></ActionIcon>}
        </div>
        {!shut && (rows.length ? rows.map((p) => row(p, 0, key === 'favorites')) : <Text className="nb-none" pl={10}>{opts.hint}</Text>)}
      </section>
    )
  }
  const tops = (s: Section) => childrenOf(tree, null).filter((p) => p.section === s)

  return (
    <nav className="nb-side-in" aria-label={t('notebook.title')}>
      <div className="nb-top">
        <Tooltip label={t('nb.backToLab')}><Link to="/" className="nb-brand"><IconArrowLeft size={15} className="nb-back" /><IconFlask size={19} stroke={1.8} /><span>quanta</span></Link></Tooltip>
        <NotificationBell />
        {onHide && <ActionIcon variant="subtle" color="gray" aria-label={t('nb.hideTree')} title={t('nb.hideTree')} onClick={onHide}><IconLayoutSidebarLeftCollapse size={18} stroke={1.6} /></ActionIcon>}
        {writer && <ActionIcon variant="subtle" color="gray" aria-label={t('nb.newPage')} title={t('nb.newPage')} onClick={() => create({})}><IconEdit size={18} stroke={1.6} /></ActionIcon>}
      </div>
      <UnstyledButton className="nb-item" onClick={() => { onSearch(); onNavigate?.() }}><IconSearch size={17} stroke={1.6} /><span>{t('nb.search')}</span><kbd>Ctrl K</kbd></UnstyledButton>
      <UnstyledButton component={Link} to="/notebook" className="nb-item" data-active={pathname === '/notebook' || undefined} onClick={onNavigate}><IconHome size={17} stroke={1.6} /><span>{t('nb.home')}</span></UnstyledButton>
      <ScrollArea style={{ flex: 1, minHeight: 0 }} type="auto" scrollbarSize={6}>
        {section('favorites', tree.favorites.map((id) => find(tree, id)).filter((p) => !!p))}
        {section('private', tops('private'), writer ? { add: 'private', hint: t('nb.privateHint') } : {})}
        {section('shared', tops('shared'))}
        {section('server', tops('server'), writer ? { add: 'server', hint: t('nb.serverHint') } : {})}
      </ScrollArea>
      <UnstyledButton component={Link} to="/notebook/trash" className="nb-item" data-active={pathname === '/notebook/trash' || undefined} onClick={onNavigate}>
        <IconTrash size={17} stroke={1.6} /><span>{t('nb.trash')}</span>{tree.trash > 0 && <small>{tree.trash}</small>}
      </UnstyledButton>
      {moving !== null && <MoveModal id={moving} onClose={() => setMoving(null)} />}
      {mover.dialog}
    </nav>
  )
}
