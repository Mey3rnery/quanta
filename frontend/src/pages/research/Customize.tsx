// Make the plan look and count the way this project works. What is chosen shows at once, for the whole team.
import { Accordion, ActionIcon, Button, Checkbox, Chip, ColorInput, Drawer, Group, Pill, SegmentedControl, Select, Stack, Switch, TagsInput, Text, TextInput } from '@mantine/core'
import { IconArrowBackUp, IconPlus, IconTrash } from '@tabler/icons-react'
import dayjs from 'dayjs'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { dayText, DayInput } from './bits'
import { COLUMNS, type Field, type Look, lookOf, SHOWS } from './model'
import { attempt, type PlanStore } from './usePlan'
import { Saved } from './TaskDrawer'

export default function Customize({ store, opened, onClose }: { store: PlanStore; opened: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  const { plan, settings } = store, s = plan.settings, look = lookOf(s)
  const set = (change: Partial<Look>) => settings({ look: { ...s.look, ...change } })
  const pick = <K extends 'box' | 'values' | 'dir' | 'line' | 'gap'>(k: K, options: readonly Look[K][]) => (
    <div>
      <Text size="sm" fw={500} mb={4}>{t(`plan.look.${k}` as 'plan.look.box')}</Text>
      <SegmentedControl size="xs" fullWidth value={look[k]} onChange={(v) => set({ [k]: v } as Partial<Look>)} data={options.map((o) => ({ value: o, label: t(`plan.look.${k}_${o}` as 'plan.look.box_card') }))} />
    </div>
  )
  const custom = s.fields.map((f) => ({ value: `f:${f.id}`, label: f.name }))
  const brazil = async () => {
    const end = dayjs(plan.project.due && plan.project.due > (plan.end ?? '') ? plan.project.due : plan.end ?? plan.today).year()
    const years = Array.from({ length: Math.min(8, end - dayjs(plan.project.start).year() + 2) }, (_, i) => dayjs(plan.project.start).year() + i)
    const all = await attempt(Promise.all(years.map((y) => api<string[]>(`/research/holidays/${y}`))))
    if (all) settings({ holidays: [...new Set([...s.holidays, ...all.flat()])].sort() })
  }
  const field = (id: string, change: Partial<Field>) => settings({ fields: s.fields.map((f) => (f.id === id ? { ...f, ...change } : f)) })
  return (
    <Drawer opened={opened} onClose={onClose} position="right" size={420} title={t('plan.customize')} overlayProps={{ backgroundOpacity: 0 }}>
      <Text size="xs" c="dimmed" mb="sm">{t('plan.customizeHelp')}</Text>
      <Accordion multiple defaultValue={['boxes', 'colors']} variant="separated">
        <Accordion.Item value="boxes">
          <Accordion.Control>{t('plan.look.boxes')}</Accordion.Control>
          <Accordion.Panel>
            <Stack gap="md">
              {pick('box', ['classic', 'card', 'compact'])}
              {look.box === 'classic' && pick('values', ['dates', 'days'])}
              <Checkbox.Group label={t('plan.look.shows')} value={look.shows} onChange={(shows) => set({ shows })}>
                <Stack gap={6} mt={6}>
                  {SHOWS.map((x) => <Checkbox key={x} size="xs" value={x} label={t(`plan.shows.${x}`)} disabled={look.box === 'compact'} />)}
                  {custom.map((c) => <Checkbox key={c.value} size="xs" value={c.value} label={c.label} disabled={look.box === 'compact'} />)}
                </Stack>
              </Checkbox.Group>
            </Stack>
          </Accordion.Panel>
        </Accordion.Item>
        <Accordion.Item value="colors">
          <Accordion.Control>{t('plan.look.colors')}</Accordion.Control>
          <Accordion.Panel>
            <Stack gap="md">
              <Select label={t('plan.look.color')} description={t('plan.look.colorHelp')} allowDeselect={false} value={look.color} onChange={(v) => set({ color: v as Look['color'] })} data={(['status', 'person', 'phase', 'own', 'none'] as const).map((c) => ({ value: c, label: t(`plan.look.color_${c}`) }))} />
              <ColorInput label={t('plan.look.critical')} value={look.critical} onChangeEnd={(critical) => /^#[0-9a-f]{6}$/i.test(critical) && set({ critical })} swatches={['#e03131', '#f08c00', '#9c36b5', '#c2255c', '#1971c2', '#212529']} format="hex" />
            </Stack>
          </Accordion.Panel>
        </Accordion.Item>
        <Accordion.Item value="diagram">
          <Accordion.Control>{t('plan.look.diagram')}</Accordion.Control>
          <Accordion.Panel>
            <Stack gap="md">
              {pick('dir', ['LR', 'TB'])}{pick('line', ['curve', 'step', 'straight'])}{pick('gap', ['tight', 'normal', 'wide'])}
              <Switch label={t('plan.look.phases')} checked={look.phases} onChange={(e) => set({ phases: e.currentTarget.checked })} />
              <Switch label={t('plan.look.grid')} checked={look.grid} onChange={(e) => set({ grid: e.currentTarget.checked })} />
            </Stack>
          </Accordion.Panel>
        </Accordion.Item>
        <Accordion.Item value="calendar">
          <Accordion.Control>{t('plan.look.calendar')}</Accordion.Control>
          <Accordion.Panel>
            <Stack gap="md">
              <div>
                <Text size="sm" fw={500} mb={6}>{t('plan.weekdays')}</Text>
                <Chip.Group multiple value={s.weekdays.map(String)} onChange={(v) => v.length && settings({ weekdays: v.map(Number).sort() })}>
                  <Group gap={4}>{[0, 1, 2, 3, 4, 5, 6].map((d) => <Chip key={d} size="xs" value={String(d)}>{dayjs('2026-03-02').add(d, 'day').format('ddd')}</Chip>)}</Group>
                </Chip.Group>
              </div>
              <div>
                <Text size="sm" fw={500}>{t('plan.holidays')} ({s.holidays.length})</Text>
                <Group gap="xs" my={6}><Button size="compact-sm" variant="light" onClick={brazil}>{t('plan.brazil')}</Button>{s.holidays.length > 0 && <Button size="compact-sm" variant="subtle" color="gray" onClick={() => settings({ holidays: [] })}>{t('plan.clear')}</Button>}</Group>
                <DayInput value={null} clearable={false} size="xs" onChange={(d) => d && !s.holidays.includes(d) && settings({ holidays: [...s.holidays, d].sort() })} description={t('plan.addHoliday')} />
                <Group gap={4} mt={8} style={{ maxHeight: 130, overflowY: 'auto' }}>{s.holidays.map((d) => <Pill key={d} withRemoveButton onRemove={() => settings({ holidays: s.holidays.filter((x) => x !== d) })}>{dayText(d, true)}</Pill>)}</Group>
              </div>
              <Switch label={t('plan.push')} description={t('plan.pushHelp')} checked={s.push} onChange={(e) => settings({ push: e.currentTarget.checked })} />
              <Switch label={t('plan.agenda')} description={t('plan.agendaHelp')} checked={s.agenda} onChange={(e) => settings({ agenda: e.currentTarget.checked })} />
            </Stack>
          </Accordion.Panel>
        </Accordion.Item>
        <Accordion.Item value="columns">
          <Accordion.Control>{t('plan.look.columns')}</Accordion.Control>
          <Accordion.Panel>
            <Checkbox.Group value={look.columns} onChange={(v) => { const all = [...COLUMNS, ...custom.map((c) => c.value)] as string[]; set({ columns: all.filter((c) => v.includes(c)) }) }}>
              <Stack gap={6}>{COLUMNS.map((c) => <Checkbox key={c} size="xs" value={c} label={t(`plan.columns.${c}`)} />)}{custom.map((c) => <Checkbox key={c.value} size="xs" value={c.value} label={c.label} />)}</Stack>
            </Checkbox.Group>
          </Accordion.Panel>
        </Accordion.Item>
        <Accordion.Item value="fields">
          <Accordion.Control>{t('plan.look.fields')}</Accordion.Control>
          <Accordion.Panel>
            <Stack gap="md">
              <Text size="xs" c="dimmed">{t('plan.fieldsHelp')}</Text>
              {s.fields.map((f) => (
                <Stack key={f.id} gap={6}>
                  <Group gap={6} wrap="nowrap">
                    <div style={{ flex: 1 }}><Saved size="xs" aria-label={t('common.name')} value={f.name} onSave={(name) => name.trim() && field(f.id, { name: name.trim() })} /></div>
                    <Select size="xs" w={120} allowDeselect={false} aria-label={t('plan.fieldType')} value={f.type} data={(['text', 'number', 'select', 'date'] as const).map((x) => ({ value: x, label: t(`plan.types.${x}`) }))} onChange={(v) => field(f.id, { type: v as Field['type'] })} />
                    <ActionIcon variant="subtle" color="red" aria-label={t('tasks.remove')} onClick={() => settings({ fields: s.fields.filter((x) => x.id !== f.id) })}><IconTrash size={15} /></ActionIcon>
                  </Group>
                  {f.type === 'select' && <TagsInput size="xs" placeholder={t('plan.optionsHint')} value={f.options} onChange={(options) => field(f.id, { options })} />}
                </Stack>
              ))}
              <TextInput size="xs" placeholder={t('plan.newField')} rightSection={<IconPlus size={14} />} onKeyDown={(e) => { const name = e.currentTarget.value.trim(); if (e.key === 'Enter' && name) { const id = Math.random().toString(36).slice(2, 8); settings({ fields: [...s.fields, { id, name, type: 'text', options: [] }], look: { ...s.look, shows: [...look.shows, `f:${id}`], columns: [...look.columns, `f:${id}`] } }); e.currentTarget.value = '' } }} />
            </Stack>
          </Accordion.Panel>
        </Accordion.Item>
      </Accordion>
      <Button mt="md" variant="subtle" color="gray" size="xs" leftSection={<IconArrowBackUp size={14} />} onClick={() => settings({ look: {} })}>{t('plan.defaultLook')}</Button>
    </Drawer>
  )
}
