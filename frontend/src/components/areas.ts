// Where everything is. The menu shows only the areas; the screens of one appear when it is open. A new screen goes inside an
// area (at most five or six in each), with the words people would use to look for it in `nav.words` of the locales.
import { IconBook2, IconCalendarEvent, IconFlask2, IconHome, IconMessages, IconMicroscope, IconPackage, IconSettings, IconShoppingCart, IconUsersGroup, type Icon } from '@tabler/icons-react'

export type Screen = 'home' | 'notebook' | 'chat' | 'mail' | 'board' | 'calendar' | 'tasks' | 'seminars' | 'projects' | 'data' | 'tools' | 'advising' | 'equipment' | 'bookings' | 'maintenance' | 'instruments' | 'compute'
  | 'inventory' | 'gases' | 'waste' | 'loans' | 'orders' | 'budgets' | 'suppliers' | 'funds' | 'costs' | 'labs' | 'trainings' | 'safety' | 'arrivals' | 'users' | 'network' | 'hub' | 'backups'
export type AreaKey = 'home' | 'talk' | 'agenda' | 'notebook' | 'research' | 'equipment' | 'stock' | 'buying' | 'team' | 'admin'

/** Address of each screen; `also`: other pages that belong to it. */
export const SCREENS: Record<Screen, { to: string; also?: string[] }> = {
  home: { to: '/' }, notebook: { to: '/notebook' },
  chat: { to: '/chat' }, mail: { to: '/mail' }, board: { to: '/board' },
  calendar: { to: '/calendar' }, tasks: { to: '/tasks' }, seminars: { to: '/seminars' },
  projects: { to: '/projects' }, data: { to: '/data' }, tools: { to: '/tools' }, advising: { to: '/advising' },
  equipment: { to: '/equipment', also: ['/partners'] }, bookings: { to: '/bookings' }, maintenance: { to: '/maintenance' }, instruments: { to: '/instruments', also: ['/measures'] }, compute: { to: '/compute' },
  inventory: { to: '/inventory' }, gases: { to: '/gases' }, waste: { to: '/inventory/waste' }, loans: { to: '/loans' },
  orders: { to: '/inventory/orders' }, budgets: { to: '/budgets' }, suppliers: { to: '/suppliers' }, funds: { to: '/funds' }, costs: { to: '/inventory/costs' },
  labs: { to: '/labs' }, trainings: { to: '/trainings' }, safety: { to: '/safety' }, arrivals: { to: '/arrivals' },
  users: { to: '/admin/users' }, network: { to: '/admin/network' }, hub: { to: '/devices' }, backups: { to: '/admin/backups' },
}

/** In groups, with a little space between them: mine, the research, the laboratory, the server. */
export const AREAS: { key: AreaKey; icon: Icon; screens: Screen[] }[][] = [
  [{ key: 'home', icon: IconHome, screens: ['home'] }, { key: 'talk', icon: IconMessages, screens: ['chat', 'mail', 'board'] }, { key: 'agenda', icon: IconCalendarEvent, screens: ['calendar', 'tasks', 'seminars'] }],
  [{ key: 'notebook', icon: IconBook2, screens: ['notebook'] }, { key: 'research', icon: IconFlask2, screens: ['projects', 'data', 'tools', 'advising'] }],
  [{ key: 'equipment', icon: IconMicroscope, screens: ['equipment', 'bookings', 'maintenance', 'instruments', 'compute'] }, { key: 'stock', icon: IconPackage, screens: ['inventory', 'gases', 'waste', 'loans'] },
    { key: 'buying', icon: IconShoppingCart, screens: ['orders', 'budgets', 'suppliers', 'funds', 'costs'] }, { key: 'team', icon: IconUsersGroup, screens: ['labs', 'trainings', 'safety', 'arrivals'] }],
]
export const ADMIN = { key: 'admin' as const, icon: IconSettings, screens: ['users', 'network', 'hub', 'backups'] as Screen[] }

/** The screen an address belongs to: the longest one that fits (/inventory/orders is not the inventory). */
export function screenOf(path: string): Screen | null {
  let best: Screen | null = null, size = 0
  for (const [k, s] of Object.entries(SCREENS) as [Screen, { to: string; also?: string[] }][])
    for (const to of [s.to, ...(s.also ?? [])])
      if (to.length > size && (path === to || path.startsWith(`${to}/`))) { best = k; size = to.length }
  return best
}
