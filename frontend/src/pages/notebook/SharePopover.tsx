import { ActionIcon, Avatar, Button, Group, Popover, Select, Stack, Text } from '@mantine/core'
import { IconBuildingCommunity, IconLink, IconLock, IconSitemap, IconUsers, IconWorld, IconX } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { notifications } from '@mantine/notifications'
import { Link } from 'react-router-dom'
import { api, type User } from '../../api'
import { useAuth } from '../../auth'
import { useLabs } from '../../components/common'
import { useProjectList } from '../research/Projects'
import { useNotebookActions, useTitle } from './tree'

type Role = 'view' | 'edit'
interface Group1 { kind: 'lab' | 'project'; id: number; name: string; role: Role; n: number }
interface Person { id: number; name: string; username: string }
interface Access {
  scope: 'private' | 'server'; server_role: Role; inherited: boolean; from: { id: number; title: string } | null; has_parent: boolean
  owner: Person; author: Person; people: (Person & { role: Role })[]; can_share: boolean
  /** whole laboratories and project teams invited to it */
  groups: Group1[]
  /** projects around the page: their teams see it too */
  teams: { id: number; page_id: number; name: string; people: (Person & { role: 'lead' | 'member' | 'viewer' })[] }[]
}

/** Who can open the page. Everything takes effect at once; nothing is shared until someone is chosen here. */
export default function SharePopover({ id }: { id: number }) {
  const { t } = useTranslation()
  const { user } = useAuth()
  const { run } = useNotebookActions()
  const title = useTitle()
  const q = useQuery({ queryKey: ['access', id], queryFn: () => api<Access>(`/entries/${id}/access`) })
  const users = useQuery({ queryKey: ['users'], queryFn: () => api<User[]>('/users') })
  const labs = useLabs(), projects = useProjectList()
  const a = q.data
  if (!a) return null
  const save = (v: Partial<Pick<Access, 'server_role'>> & { scope?: 'inherit' | Access['scope']; people?: { id: number; role: Role }[]; groups?: { kind: Group1['kind']; id: number; role: Role }[] }) =>
    run(`/entries/${id}/access`, { method: 'PUT', json: { scope: v.scope ?? a.scope, server_role: v.server_role ?? a.server_role, people: (v.people ?? a.people).map((p) => ({ user_id: p.id, role: p.role })), groups: (v.groups ?? a.groups).map(({ kind, id, role }) => ({ kind, id, role })) } })
  const roles = [{ value: 'view', label: t('nb.canView') }, { value: 'edit', label: t('nb.canEdit') }]
  const same = (g: { kind: string; id: number }) => (x: { kind: string; id: number }) => x.kind === g.kind && x.id === g.id
  const free = (kind: Group1['kind'], id: number) => !a.groups.some(same({ kind, id }))
  const taken = new Set([a.owner.id, a.author.id, ...a.people.map((p) => p.id)])
  const general = a.scope === 'server' ? a.server_role : 'private'
  const StateIcon = a.scope === 'server' ? IconWorld : a.people.length + a.groups.length ? IconUsers : IconLock

  const person = (p: Person, right: React.ReactNode) => (
    <Group key={p.id} gap="sm" wrap="nowrap">
      <Avatar size={28} radius="xl" color="indigo">{p.name.slice(0, 2).toUpperCase()}</Avatar>
      <div style={{ flex: 1, minWidth: 0 }}>
        <Text size="sm" truncate>{p.name}{p.id === user.id && ` ${t('nb.you')}`}</Text>
        <Text size="xs" c="dimmed" truncate>@{p.username}</Text>
      </div>
      {right}
    </Group>
  )
  return (
    <Popover width={400} position="bottom-end" shadow="lg" radius="lg" withinPortal trapFocus={false}>
      <Popover.Target><Button size="compact-sm" variant="subtle" color="gray" leftSection={<StateIcon size={16} stroke={1.7} />}>{t('nb.share')}</Button></Popover.Target>
      <Popover.Dropdown p="md">
        <Stack gap="sm">
          {a.inherited && (
            <Text size="xs" c="dimmed">
              {t('nb.follows')} {a.from ? <Link to={`/notebook/entries/${a.from.id}`}>{title(a.from.title)}</Link> : t('nb.pageAbove')}. {a.can_share && t('nb.followsChange')}
            </Text>
          )}
          {a.can_share && (
            <Select searchable placeholder={t('nb.invite')} value={null} data-autofocus comboboxProps={{ withinPortal: false }} nothingFoundMessage={t('common.none')}
              data={[
                { group: t('nb.wholeLab'), items: (labs.data ?? []).filter((l) => free('lab', l.id)).map((l) => ({ value: `lab:${l.id}`, label: l.name })) },
                { group: t('nb.wholeTeam'), items: (projects.data ?? []).filter((p) => p.team.some((m) => m.id === user.id) && free('project', p.id)).map((p) => ({ value: `project:${p.id}`, label: title(p.name) })) },
                { group: t('nb.people'), items: (users.data ?? []).filter((u) => u.active && !taken.has(u.id)).map((u) => ({ value: `user:${u.id}`, label: u.full_name ? `${u.full_name} (@${u.username})` : `@${u.username}` })) },
              ].filter((g) => g.items.length)}
              onChange={(v) => {
                if (!v) return
                const [kind, n] = v.split(':')
                save(kind === 'user' ? { people: [...a.people, { id: Number(n), role: 'view' }] } : { groups: [...a.groups, { kind: kind as Group1['kind'], id: Number(n), role: 'view' }] })
              }} />
          )}
          <Stack gap={8} mah={240} style={{ overflowY: 'auto' }}>
            {person(a.owner, <Text size="xs" c="dimmed">{t('nb.owner')}</Text>)}
            {a.author.id !== a.owner.id && person(a.author, <Text size="xs" c="dimmed">{t('nb.author')}</Text>)}
            {a.groups.map((g) => (
              <Group key={g.kind + g.id} gap="sm" wrap="nowrap">
                <Avatar size={28} radius="xl" color={g.kind === 'lab' ? 'teal' : 'grape'}>{g.kind === 'lab' ? <IconBuildingCommunity size={16} /> : <IconSitemap size={16} />}</Avatar>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <Text size="sm" truncate>{g.name ? (g.kind === 'lab' ? g.name : title(g.name)) : t('nb.privateTeam')}</Text>
                  <Text size="xs" c="dimmed" truncate>{t(g.kind === 'lab' ? 'nb.labPeople' : 'nb.teamPeople', { count: g.n })}</Text>
                </div>
                {a.can_share ? (
                  <Group gap={2} wrap="nowrap">
                    <Select size="xs" w={122} variant="unstyled" data={roles} value={g.role} allowDeselect={false} aria-label={t('nb.access')} comboboxProps={{ withinPortal: false }}
                      onChange={(v) => v && save({ groups: a.groups.map((x) => (same(g)(x) ? { ...x, role: v as Role } : x)) })} />
                    <ActionIcon variant="subtle" color="gray" size="sm" aria-label={t('nb.remove')} onClick={() => save({ groups: a.groups.filter((x) => !same(g)(x)) })}><IconX size={14} /></ActionIcon>
                  </Group>
                ) : <Text size="xs" c="dimmed">{roles.find((r) => r.value === g.role)!.label}</Text>}
              </Group>
            ))}
            {a.people.filter((p) => p.id !== a.owner.id && p.id !== a.author.id).map((p) => person(p, a.can_share ? (
              <Group gap={2} wrap="nowrap">
                <Select size="xs" w={122} variant="unstyled" data={roles} value={p.role} allowDeselect={false} aria-label={t('nb.access')} comboboxProps={{ withinPortal: false }}
                  onChange={(v) => v && save({ people: a.people.map((x) => (x.id === p.id ? { ...x, role: v as Role } : x)) })} />
                <ActionIcon variant="subtle" color="gray" size="sm" aria-label={t('nb.remove')} onClick={() => save({ people: a.people.filter((x) => x.id !== p.id) })}><IconX size={14} /></ActionIcon>
              </Group>
            ) : <Text size="xs" c="dimmed">{roles.find((r) => r.value === p.role)!.label}</Text>))}
          </Stack>
          {a.teams.map((p) => (
            <div key={p.id}>
              <Text size="xs" c="dimmed" mb={4}>{t('proj.teamSees')} <Link to={`/projects/${p.id}`}>{title(p.name)}</Link>:</Text>
              <Text size="sm">{p.people.map((x) => x.name).join(', ')}</Text>
            </div>
          ))}
          <Group gap="sm" wrap="nowrap" className="nb-general">
            {a.scope === 'server' ? <IconWorld size={20} stroke={1.6} /> : <IconLock size={20} stroke={1.6} />}
            <Select flex={1} size="xs" label={t('nb.general')} allowDeselect={false} disabled={!a.can_share} value={general} comboboxProps={{ withinPortal: false }}
              data={[{ value: 'private', label: t('nb.onlyInvited') }, { value: 'view', label: t('nb.allView') }, { value: 'edit', label: t('nb.allEdit') }]}
              onChange={(v) => v && save(v === 'private' ? { scope: 'private' } : { scope: 'server', server_role: v as Role })} />
          </Group>
          <Group justify="space-between">
            <Button size="xs" variant="subtle" color="gray" leftSection={<IconLink size={14} />} onClick={async () => {
              await navigator.clipboard?.writeText(`${location.origin}/notebook/entries/${id}`)
              notifications.show({ message: t('nb.linkCopied') })
            }}>{t('nb.copyLink')}</Button>
            {a.can_share && a.has_parent && !a.inherited && <Button size="xs" variant="subtle" color="gray" onClick={() => save({ scope: 'inherit' })}>{t('nb.followAbove')}</Button>}
          </Group>
        </Stack>
      </Popover.Dropdown>
    </Popover>
  )
}
