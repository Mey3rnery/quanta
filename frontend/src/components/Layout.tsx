import {
  AppShell,
  Avatar,
  Badge,
  Burger,
  Group,
  Menu,
  NavLink,
  ScrollArea,
  Text,
  UnstyledButton,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import {
  IconAtom,
  IconBook2,
  IconCalendarEvent,
  IconChartDots,
  IconChevronDown,
  IconCpu,
  IconFlask,
  IconHome,
  IconLogout,
  IconMicroscope,
  IconPackage,
  IconTool,
  IconUser,
  IconUsers,
  IconCalendarTime,
  IconGasStation,
  IconBuildingCommunity,
  IconWorld,
  IconDatabaseExport,
  IconMessages,
  IconMail,
  type Icon,
  IconPresentation,
} from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { Link, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../auth'
import { useBookingsSummary } from '../pages/bookings/Bookings'
import { useMaintenanceOverview } from '../pages/maintenance/MaintenanceOverview'
import { useInventorySummary } from '../pages/inventory/Inventory'
import { useGasSummary } from '../pages/gases/Gases'
import NotificationBell from './NotificationBell'
import { useChatSocket } from '../chatSocket'
import { useChatUnread } from '../pages/chat/Chat'
import { useMailUnread } from '../pages/mail/Mail'

interface Item {
  to: string
  label: string
  icon: Icon
  soon?: boolean
  badge?: number
}

function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]!.toUpperCase())
    .join('')
}

export default function Layout() {
  const { t } = useTranslation()
  const { user, can, logout } = useAuth()
  const [opened, { toggle, close }] = useDisclosure()
  const { pathname } = useLocation()
  const summary = useBookingsSummary()
  const maint = useMaintenanceOverview()
  const inv = useInventorySummary()
  const gas = useGasSummary()
  const chatUnread = useChatUnread()
  const mailUnread = useMailUnread()
  useChatSocket() // real-time chat for the whole app

  const sections: { title?: string; items: Item[] }[] = [
    {
      items: [
        { to: '/', label: t('nav.home'), icon: IconHome },
        { to: '/chat', label: t('nav.chat'), icon: IconMessages, badge: chatUnread.data?.count },
        { to: '/mail', label: t('nav.mail'), icon: IconMail, badge: mailUnread.data?.count ?? undefined },
        { to: '/calendar', label: t('nav.myCalendar'), icon: IconCalendarEvent },
      ],
    },
    {
      title: t('nav.sections.science'),
      items: [
        { to: '/notebook', label: t('nav.notebook'), icon: IconBook2 },
        { to: '/data', label: t('nav.data'), icon: IconChartDots },
        { to: '/tools', label: t('nav.tools'), icon: IconAtom },
      ],
    },
    {
      title: t('nav.sections.lab'),
      items: [
        { to: '/labs', label: t('nav.labs'), icon: IconBuildingCommunity },
        { to: '/equipment', label: t('nav.equipment'), icon: IconMicroscope },
        { to: '/bookings', label: t('nav.bookings'), icon: IconCalendarTime, badge: summary.data?.to_approve },
        { to: '/maintenance', label: t('nav.maintenance'), icon: IconTool, badge: maint.data ? maint.data.counts.overdue + maint.data.counts.open_tickets + maint.data.counts.sensor_alerts : 0 },
        { to: '/inventory', label: t('nav.inventory'), icon: IconPackage, badge: inv.data ? inv.data.low + inv.data.expired : 0 },
        { to: '/gases', label: t('nav.gases'), icon: IconGasStation, badge: gas.data ? gas.data.attention + gas.data.open_requests : 0 },
        { to: '/compute', label: t('nav.computing'), icon: IconCpu },
        { to: '/seminars', label: t('nav.seminars'), icon: IconPresentation },

      ],
    },
  ]
  if (can('admin')) {
    sections.push({
      title: t('nav.sections.admin'),
      items: [
        { to: '/admin/users', label: t('nav.users'), icon: IconUsers },
        { to: '/admin/network', label: t('nav.network'), icon: IconWorld },
        { to: '/admin/backups', label: t('nav.backups'), icon: IconDatabaseExport },
      ],
    })
  }

  const isActive = (to: string) => (to === '/' ? pathname === '/' : pathname.startsWith(to))
  const displayName = user.full_name || user.username

  return (
    <AppShell
      header={{ height: 56 }}
      navbar={{ width: 280, breakpoint: 'sm', collapsed: { mobile: !opened } }}
      padding="lg"
    >
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between">
          <Group gap="sm">
            <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" />
            <UnstyledButton component={Link} to="/" className="brand">
              <IconFlask size={22} stroke={1.8} />
              <span>quanta</span>
            </UnstyledButton>
            <Text size="sm" c="dimmed" visibleFrom="md">
              {t('app.tagline')}
            </Text>
          </Group>
          <Group gap="xs">
          <NotificationBell />
          <Menu position="bottom-end" width={200}>
            <Menu.Target>
              <UnstyledButton>
                <Group gap={8}>
                  <Avatar size={30} radius="xl" color="indigo">
                    {initials(displayName)}
                  </Avatar>
                  <Text size="sm" visibleFrom="xs">
                    {displayName}
                  </Text>
                  <IconChevronDown size={14} />
                </Group>
              </UnstyledButton>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Label>{t(`roles.${user.role}`)}</Menu.Label>
              <Menu.Item component={Link} to="/profile" leftSection={<IconUser size={16} />}>
                {t('profile.title')}
              </Menu.Item>
              <Menu.Item color="red" leftSection={<IconLogout size={16} />} onClick={logout}>
                {t('auth.logout')}
              </Menu.Item>
            </Menu.Dropdown>
          </Menu>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar p="xs">
        <ScrollArea>
          {sections.map((s, i) => (
            <div key={i} className="nav-section">
              {s.title && (
                <Text size="xs" tt="uppercase" fw={600} c="dimmed" px="sm" mt="md" mb={4}>
                  {s.title}
                </Text>
              )}
              {s.items.map((item) => (
                <NavLink
                  key={item.to}
                  component={Link}
                  to={item.to}
                  label={item.label}
                  leftSection={<item.icon size={18} stroke={1.6} />}
                  rightSection={
                    item.badge ? (
                      <Badge size="sm" color="red" circle>
                        {item.badge}
                      </Badge>
                    ) : item.soon ? (
                      <Badge size="xs" variant="light" color="gray">
                        {t('nav.soon')}
                      </Badge>
                    ) : null
                  }
                  active={isActive(item.to)}
                  onClick={close}
                  style={{ borderRadius: 8 }}
                />
              ))}
            </div>
          ))}
        </ScrollArea>
      </AppShell.Navbar>

      <AppShell.Main>
        <div className={pathname.startsWith('/chat') || pathname.startsWith('/mail') ? 'page page-wide' : 'page'}>
          <Outlet />
        </div>
      </AppShell.Main>
    </AppShell>
  )
}
