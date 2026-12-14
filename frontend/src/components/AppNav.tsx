// The menu: a few areas, and the screens of the one that is open.
import { Badge, UnstyledButton } from '@mantine/core'
import { IconChevronRight, IconSearch } from '@tabler/icons-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation } from 'react-router-dom'
import { useAuth } from '../auth'
import { useBookingsSummary } from '../pages/bookings/Bookings'
import { useChatUnread } from '../pages/chat/Chat'
import { useGasSummary } from '../pages/gases/Gases'
import { useInventorySummary } from '../pages/inventory/Inventory'
import { useMailUnread } from '../pages/mail/Mail'
import { useMaintenanceOverview } from '../pages/maintenance/MaintenanceOverview'
import { ADMIN, AREAS, type AreaKey, type Screen, screenOf, SCREENS } from './areas'

function useCounts(): Partial<Record<Screen, number>> {
  const b = useBookingsSummary().data, m = useMaintenanceOverview().data?.counts, i = useInventorySummary().data, g = useGasSummary().data
  return {
    chat: useChatUnread().data?.count, mail: useMailUnread().data?.count ?? 0, bookings: b?.to_approve, maintenance: m && m.overdue + m.open_tickets + m.sensor_alerts,
    inventory: i && i.low + i.expired, gases: g && g.attention + g.open_requests,
  }
}

export default function AppNav({ onNavigate, onSearch }: { onNavigate: () => void; onSearch: () => void }) {
  const { t } = useTranslation(), { can } = useAuth(), { pathname } = useLocation(), counts = useCounts()
  const here = screenOf(pathname), groups = can('admin') ? [...AREAS, [ADMIN]] : AREAS
  const area = groups.flat().find((a) => here && a.screens.includes(here))?.key ?? null
  const [open, setOpen] = useState<AreaKey | null>(area)
  useEffect(() => { if (area) setOpen(area) }, [area, pathname])
  const count = (n?: number) => (n ? <Badge size="sm" variant="light" color="red" className="side-count">{n > 99 ? '99+' : n}</Badge> : null)
  return (
    <nav className="side" aria-label={t('nav.menu')}>
      <UnstyledButton className="side-search" onClick={onSearch}><IconSearch size={16} stroke={1.7} /><span>{t('nav.find')}</span><kbd>Ctrl K</kbd></UnstyledButton>
      {groups.map((g, n) => (
        <div key={n} className="side-group">{g.map((a) => {
          const one = a.screens.length === 1, shown = open === a.key && !one
          return (
            <div key={a.key}>
              <Link to={SCREENS[a.screens[0]].to} className="side-area" data-active={area === a.key || undefined} aria-expanded={one ? undefined : shown}
                // already in it: only opens or closes, and nobody loses the page they are on
                onClick={(e) => { if (one) return onNavigate(); if (area === a.key) { e.preventDefault(); setOpen(shown ? null : a.key) } else setOpen(a.key) }}>
                <a.icon size={19} stroke={1.6} /><span>{t(`nav.areas.${a.key}`)}</span>
                {!shown && count(a.screens.reduce((s, k) => s + (counts[k] ?? 0), 0))}
                {!one && <IconChevronRight size={14} className="side-arrow" data-open={shown || undefined} />}
              </Link>
              {shown && <div className="side-screens">{a.screens.map((k) => (
                <Link key={k} to={SCREENS[k].to} className="side-screen" data-active={here === k || undefined} aria-current={here === k ? 'page' : undefined} onClick={onNavigate}><span>{t(`nav.screens.${k}`)}</span>{count(counts[k])}</Link>))}</div>}
            </div>
          )
        })}</div>
      ))}
    </nav>
  )
}
