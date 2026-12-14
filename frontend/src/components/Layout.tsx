import { ActionIcon, AppShell, Avatar, Burger, Group, Menu, ScrollArea, Text, UnstyledButton } from '@mantine/core'
import { useDisclosure, useHotkeys } from '@mantine/hooks'
import { IconChevronDown, IconDeviceLaptop, IconFlask, IconLogout, IconSearch, IconUser } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { Link, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../auth'
import { useChatSocket } from '../chatSocket'
import AppNav from './AppNav'
import Finder from './Finder'
import NotificationBell from './NotificationBell'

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
  const { user, logout } = useAuth()
  const [opened, { toggle, close }] = useDisclosure()
  const [finding, find] = useDisclosure()
  const { pathname } = useLocation()
  useChatSocket() // real-time chat for the whole app
  useHotkeys([['mod+K', find.open]], [], true)
  const displayName = user.full_name || user.username

  return (
    <AppShell
      header={{ height: 56 }}
      navbar={{ width: 248, breakpoint: 'sm', collapsed: { mobile: !opened } }}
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
          <ActionIcon hiddenFrom="sm" variant="subtle" color="gray" size="lg" aria-label={t('nav.find')} onClick={find.open}><IconSearch size={20} /></ActionIcon>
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
              <Menu.Item component={Link} to="/devices" leftSection={<IconDeviceLaptop size={16} />}>
                {t('hub.title')}
              </Menu.Item>
              <Menu.Item color="red" leftSection={<IconLogout size={16} />} onClick={logout}>
                {t('auth.logout')}
              </Menu.Item>
            </Menu.Dropdown>
          </Menu>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar>
        <ScrollArea type="auto" scrollbarSize={8}><AppNav onNavigate={close} onSearch={() => { close(); find.open() }} /></ScrollArea>
      </AppShell.Navbar>

      <AppShell.Main>
        <div className={pathname.startsWith('/chat') || pathname.startsWith('/mail') || /^\/projects\/\d/.test(pathname) ? 'page page-wide' : 'page'}>
          <Outlet />
        </div>
      </AppShell.Main>
      <Finder opened={finding} onClose={find.close} />
    </AppShell>
  )
}
