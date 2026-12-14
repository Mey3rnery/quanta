import { ActionIcon, Drawer } from '@mantine/core'
import { useDisclosure, useHotkeys, useLocalStorage } from '@mantine/hooks'
import { IconMenu2 } from '@tabler/icons-react'
import { Fragment, useEffect, useRef, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, Outlet, useLocation, useOutletContext } from 'react-router-dom'
import { useChatSocket } from '../../chatSocket'
import { realId } from '../../offline/offline'
import SearchModal from './SearchModal'
import Sidebar from './Sidebar'
import { chain, PageIcon, useTitle, useTree } from './tree'

interface Ctx { shown: boolean; show: () => void; drawer: () => void }

/** The notebook takes the whole window: its own side bar in place of the lab's menu. */
export default function NotebookShell() {
  const { t } = useTranslation()
  const [shown, setShown] = useLocalStorage({ key: 'quanta-nb-side', defaultValue: true, getInitialValueInEffect: false })
  const [drawer, d] = useDisclosure()
  const [search, s] = useDisclosure()
  const main = useRef<HTMLDivElement>(null)
  const { pathname } = useLocation()
  useChatSocket()
  useHotkeys([['mod+K', s.open], ['mod+P', s.open]], [], true)
  useEffect(() => { main.current?.scrollTo(0, 0) }, [pathname])
  return (
    <div className="nb-app">
      {shown && <aside className="nb-side no-print"><Sidebar onSearch={s.open} onHide={() => setShown(false)} /></aside>}
      <main className="nb-main" ref={main}><Outlet context={{ shown, show: () => setShown(true), drawer: d.open } satisfies Ctx} /></main>
      <Drawer opened={drawer} onClose={d.close} size={300} withCloseButton={false} padding={0} title={undefined} aria-label={t('notebook.title')}><div className="nb-drawer"><Sidebar onNavigate={d.close} onSearch={s.open} /></div></Drawer>
      <SearchModal opened={search} onClose={s.close} />
    </div>
  )
}

/** The thin bar above a page: where it is, on the left; what can be done, on the right. */
export function TopBar({ pageId, label, children }: { pageId?: number; label?: ReactNode; children?: ReactNode }) {
  const { t } = useTranslation()
  const { shown, show, drawer } = useOutletContext<Ctx>()
  const name = useTitle()
  const crumbs = chain(useTree().data, pageId === undefined ? null : realId(pageId))
  return (
    <header className="nb-bar no-print">
      {!shown && <ActionIcon visibleFrom="md" variant="subtle" color="gray" onClick={show} aria-label={t('nb.showTree')} title={t('nb.showTree')}><IconMenu2 size={18} /></ActionIcon>}
      <ActionIcon hiddenFrom="md" size="lg" variant="subtle" color="gray" onClick={drawer} aria-label={t('nb.showTree')}><IconMenu2 size={20} /></ActionIcon>
      <nav className="nb-crumbs">
        {label}
        {crumbs.map((p, i) => (
          <Fragment key={p.id}>
            {i > 0 && <span className="nb-sep">/</span>}
            <Link to={`/notebook/entries/${p.id}`} data-far={i < crumbs.length - 1 || undefined}><PageIcon icon={p.icon} size={16} /><span>{name(p.title)}</span></Link>
          </Fragment>
        ))}
      </nav>
      <div className="nb-acts">{children}</div>
    </header>
  )
}
