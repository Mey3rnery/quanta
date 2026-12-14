import { ActionIcon, Alert, Button, Group, Menu, Paper, Text, Tooltip } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconMathFunction, IconWand } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { fixSlashCommands, hasMath, insertSnippet, SNIPPETS } from '../latex'
import Markdown from './Markdown'

/** "/int" typed instead of "\int": explain and fix with one click. */
export function SlashHint({ text, onFix }: { text: string; onFix: (fixed: string) => void }) {
  const { t } = useTranslation()
  const fix = fixSlashCommands(text)
  if (!fix) return null
  return (
    <Alert color="yellow" variant="light" p="xs" mb={6} icon={<IconWand size={16} />}>
      <Group justify="space-between" gap="xs" wrap="nowrap">
        <Text size="xs">
          {t('latex.slashHint', { found: fix.found.map((c) => `/${c}`).join(', '), right: fix.found.map((c) => `\\${c}`).join(', ') })}
        </Text>
        <Button size="compact-xs" color="yellow" onClick={() => onFix(fix.fixed)}>
          {t('latex.fix')}
        </Button>
      </Group>
    </Alert>
  )
}

/** Rendered preview shown while typing math. */
export function MathPreview({ text }: { text: string }) {
  const { t } = useTranslation()
  const [debounced] = useDebouncedValue(text, 250)
  const show = hasMath(debounced)
  const q = useQuery({
    queryKey: ['render', debounced],
    queryFn: () => api<{ html: string }>('/render', { json: { body: debounced } }),
    enabled: show,
    staleTime: Infinity,
    placeholderData: (p) => p,
  })
  if (!show || !q.data) return null
  return (
    <Paper withBorder p="xs" mb={6} radius="md" bg="var(--mantine-color-default-hover)">
      <Text size="xs" c="dimmed" mb={2}>
        {t('latex.preview')}
      </Text>
      <div style={{ maxHeight: 160, overflow: 'auto' }}>
        <Markdown html={q.data.html} />
      </div>
    </Paper>
  )
}

/** Σ button with ready-made formulas. */
export function SnippetMenu({
  textarea,
  value,
  onChange,
}: {
  textarea: React.RefObject<HTMLTextAreaElement | null>
  value: string
  onChange: (v: string) => void
}) {
  const { t } = useTranslation()
  return (
    <Menu position="top-start" withinPortal>
      <Menu.Target>
        <Tooltip label={t('latex.formulas')}>
          <ActionIcon variant="subtle" color="gray" size="lg" aria-label={t('latex.formulas')}>
            <IconMathFunction size={20} />
          </ActionIcon>
        </Tooltip>
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Label>{t('latex.formulas')}</Menu.Label>
        {SNIPPETS.map((s) => (
          <Menu.Item
            key={s.label}
            onClick={() => {
              const el = textarea.current
              const start = el?.selectionStart ?? value.length
              const end = el?.selectionEnd ?? value.length
              const [next, caret] = insertSnippet(value, start, end, s.tex)
              onChange(next)
              requestAnimationFrame(() => {
                el?.focus()
                el?.setSelectionRange(caret, caret)
              })
            }}
          >
            <Group justify="space-between" gap="lg" wrap="nowrap">
              <Text size="sm">{t(`latex.snippets.${s.label}`, { defaultValue: s.label })}</Text>
              <Text size="xs" c="dimmed" ff="monospace">
                {s.tex.replace('|', '').slice(0, 26)}
              </Text>
            </Group>
          </Menu.Item>
        ))}
      </Menu.Dropdown>
    </Menu>
  )
}
