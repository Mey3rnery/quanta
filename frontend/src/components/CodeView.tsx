import { ActionIcon, Button, Group, Paper, Stack, Text, Textarea, Tooltip } from '@mantine/core'
import { IconMessagePlus, IconTrash } from '@tabler/icons-react'
import hljs from 'highlight.js/lib/core'
import bash from 'highlight.js/lib/languages/bash'
import c from 'highlight.js/lib/languages/c'
import cmake from 'highlight.js/lib/languages/cmake'
import cpp from 'highlight.js/lib/languages/cpp'
import fortran from 'highlight.js/lib/languages/fortran'
import go from 'highlight.js/lib/languages/go'
import ini from 'highlight.js/lib/languages/ini'
import java from 'highlight.js/lib/languages/java'
import javascript from 'highlight.js/lib/languages/javascript'
import json from 'highlight.js/lib/languages/json'
import julia from 'highlight.js/lib/languages/julia'
import latex from 'highlight.js/lib/languages/latex'
import makefile from 'highlight.js/lib/languages/makefile'
import matlab from 'highlight.js/lib/languages/matlab'
import plaintext from 'highlight.js/lib/languages/plaintext'
import python from 'highlight.js/lib/languages/python'
import r from 'highlight.js/lib/languages/r'
import rust from 'highlight.js/lib/languages/rust'
import typescript from 'highlight.js/lib/languages/typescript'
import yaml from 'highlight.js/lib/languages/yaml'
import dayjs from 'dayjs'
import { Fragment, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { LineComment } from '../api'

const LANGS = { python, c, cpp, fortran, julia, matlab, latex, bash, javascript, typescript, rust, go, r, java, json, yaml, ini, makefile, cmake, plaintext }
for (const [name, def] of Object.entries(LANGS)) hljs.registerLanguage(name, def)

export const LANGUAGE_OPTIONS = [
  ['python', 'Python'], ['c', 'C'], ['cpp', 'C++'], ['fortran', 'Fortran'], ['julia', 'Julia'], ['matlab', 'MATLAB / Octave'],
  ['latex', 'LaTeX'], ['bash', 'Shell / Bash'], ['r', 'R'], ['rust', 'Rust'], ['go', 'Go'], ['java', 'Java'],
  ['javascript', 'JavaScript'], ['typescript', 'TypeScript'], ['json', 'JSON'], ['yaml', 'YAML'], ['ini', 'INI / INCAR'],
  ['makefile', 'Makefile'], ['cmake', 'CMake'], ['plaintext', 'Texto'],
].map(([value, label]) => ({ value, label }))

const EXT: Record<string, string> = {
  py: 'python', ipynb: 'json', c: 'c', h: 'c', cpp: 'cpp', cc: 'cpp', cxx: 'cpp', hpp: 'cpp', cu: 'cpp',
  f: 'fortran', f90: 'fortran', f95: 'fortran', f03: 'fortran', f08: 'fortran', for: 'fortran',
  // Quantum ESPRESSO inputs are Fortran namelists
  in: 'fortran', pwi: 'fortran',
  jl: 'julia', m: 'matlab', tex: 'latex', bib: 'latex', sh: 'bash', bash: 'bash', slurm: 'bash', pbs: 'bash',
  r: 'r', rs: 'rust', go: 'go', java: 'java', js: 'javascript', ts: 'typescript', json: 'json', yml: 'yaml',
  yaml: 'yaml', ini: 'ini', cfg: 'ini', toml: 'ini', mk: 'makefile', cmake: 'cmake', txt: 'plaintext',
  out: 'plaintext', log: 'plaintext', dat: 'plaintext', csv: 'plaintext', xyz: 'plaintext', cif: 'plaintext',
}
const NAMES: Record<string, string> = { makefile: 'makefile', 'cmakelists.txt': 'cmake', incar: 'ini', kpoints: 'plaintext', poscar: 'plaintext', potcar: 'plaintext', outcar: 'plaintext' }

/** Language from a file name, or null if it doesn't look like text/code. */
export function languageFor(filename: string): string | null {
  const lower = filename.toLowerCase()
  if (NAMES[lower]) return NAMES[lower]
  const ext = lower.includes('.') ? lower.split('.').pop()! : ''
  return EXT[ext] ?? null
}

/** Highlight, then split into lines while keeping <span> nesting valid on every line. */
function highlightLines(code: string, language: string): string[] {
  const lang = hljs.getLanguage(language) ? language : 'plaintext'
  const html = hljs.highlight(code, { language: lang, ignoreIllegals: true }).value
  const lines: string[] = []
  const open: string[] = []
  let cur = ''
  const re = /(<span[^>]*>)|(<\/span>)|(\n)|([^<\n]+|<)/g
  for (const m of html.matchAll(re)) {
    if (m[1]) {
      open.push(m[1])
      cur += m[1]
    } else if (m[2]) {
      open.pop()
      cur += m[2]
    } else if (m[3]) {
      lines.push(cur + '</span>'.repeat(open.length))
      cur = open.join('')
    } else {
      cur += m[4]
    }
  }
  lines.push(cur + '</span>'.repeat(open.length))
  if (lines.length > 1 && lines[lines.length - 1] === '') lines.pop() // trailing newline
  return lines
}

/**
 * Highlighted code with line numbers. Click a line number to comment on that line; comments
 * show right under their line, like a code review.
 */
export default function CodeView({
  code,
  language,
  comments,
  onComment,
  onDeleteComment,
  myId,
  maxHeight = 480,
}: {
  code: string
  language: string
  comments: LineComment[]
  onComment?: (line: number, body: string) => Promise<void>
  onDeleteComment?: (id: number) => void
  myId?: number
  maxHeight?: number
}) {
  const { t } = useTranslation()
  const lines = useMemo(() => highlightLines(code, language), [code, language])
  const [editing, setEditing] = useState<number | null>(null)
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const byLine = useMemo(() => {
    const map = new Map<number, LineComment[]>()
    for (const c of comments) map.set(c.line, [...(map.get(c.line) ?? []), c])
    return map
  }, [comments])

  const submit = async () => {
    if (editing === null || !draft.trim() || !onComment) return
    setBusy(true)
    try {
      await onComment(editing, draft.trim())
      setEditing(null)
      setDraft('')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="code-view hljs" style={{ maxHeight, overflow: 'auto' }}>
      <table>
        <tbody>
          {lines.map((html, i) => {
            const n = i + 1
            const notes = byLine.get(n)
            return (
              <Fragment key={n}>
                <tr className={notes ? 'has-comments' : undefined}>
                  <td className="ln">
                    {onComment ? (
                      <Tooltip label={t('chat.commentLine', { n })} openDelay={400} withArrow>
                        <button type="button" onClick={() => { setEditing(n); setDraft('') }}>
                          <span className="num">{n}</span>
                          <IconMessagePlus size={12} className="plus" />
                        </button>
                      </Tooltip>
                    ) : (
                      <span className="num">{n}</span>
                    )}
                  </td>
                  <td className="src">
                    <code dangerouslySetInnerHTML={{ __html: html || '&nbsp;' }} />
                  </td>
                </tr>
                {(notes || editing === n) && (
                  <tr className="comments-row">
                    <td />
                    <td>
                      <Stack gap={6} p={6}>
                        {notes?.map((c) => (
                          <Paper key={c.id} withBorder p="xs" radius="sm">
                            <Group justify="space-between" gap={4} wrap="nowrap">
                              <Text size="xs" fw={600}>
                                {c.author?.name}{' '}
                                <Text span size="xs" c="dimmed" fw={400}>
                                  {dayjs(c.created_at).format('DD/MM HH:mm')}
                                </Text>
                              </Text>
                              {onDeleteComment && c.author?.id === myId && (
                                <ActionIcon size="xs" variant="subtle" color="gray" onClick={() => onDeleteComment(c.id)} aria-label={t('chat.delete')}>
                                  <IconTrash size={12} />
                                </ActionIcon>
                              )}
                            </Group>
                            <Text size="sm" style={{ whiteSpace: 'pre-wrap', fontFamily: 'var(--mantine-font-family)' }}>
                              {c.body}
                            </Text>
                          </Paper>
                        ))}
                        {editing === n && (
                          <Paper withBorder p="xs" radius="sm">
                            <Textarea
                              autoFocus
                              autosize
                              minRows={2}
                              placeholder={t('chat.commentPlaceholder')}
                              value={draft}
                              onChange={(e) => setDraft(e.currentTarget.value)}
                              onKeyDown={(e) => {
                                if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) submit()
                                if (e.key === 'Escape') setEditing(null)
                              }}
                              styles={{ input: { fontFamily: 'var(--mantine-font-family)' } }}
                            />
                            <Group justify="flex-end" gap="xs" mt={6}>
                              <Button size="compact-xs" variant="subtle" color="gray" onClick={() => setEditing(null)}>
                                {t('common.cancel')}
                              </Button>
                              <Button size="compact-xs" onClick={submit} loading={busy} disabled={!draft.trim()}>
                                {t('maintenance.comment')}
                              </Button>
                            </Group>
                          </Paper>
                        )}
                      </Stack>
                    </td>
                  </tr>
                )}
              </Fragment>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
