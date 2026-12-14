import { Alert, Button, Loader, Select, Text, UnstyledButton } from '@mantine/core'
import { IconArrowRight, IconArrowsVertical, IconChevronLeft } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, type Revision } from '../../api'
import Markdown from '../../components/Markdown'
import { fmtDate } from '../../i18n'
import { decode, encode, Ink, type Paper } from '../../ink/sheet'
import { SheetView } from '../../ink/tools'
import { TopBar } from './NotebookShell'
import { useTitle } from './tree'

interface Drawing { id: string; ink: string; paper: string; bg: string; height: number; title: string; links: string[]; missing: boolean }
interface Side { html: string; drawing: Drawing | null }
interface Row { kind: 'same' | 'changed' | 'removed' | 'added'; left: Side | null; right: Side | null }
interface Look { id: string; text: string; changes: { what: string; old: string; new: string }[] }
interface Result { old: Revision; new: Revision; rows: Row[]; looks: Look[]; other: boolean }

const GONE = '#e03131', NEW = '#2b8a3e', MOVED = '#1c7ed6'

// the same stroke somewhere else: everything but where it starts
const shape = (s: string) => s.replace(/"d":"\S+ \S+ /, '"d":"')

const shown = (t: TFunction, what: string, v: string) => (what === 'place' ? t(`compare.where.${v || 'out'}`) : !v || v === 'default' ? t('compare.none') : v.length > 60 ? `${v.slice(0, 60)}…` : v)

/** A drawing with the strokes the other version doesn't have in one color. */
function Sketched({ d, other, color }: { d: Drawing; other: Drawing | null; color?: string }) {
  const { t } = useTranslation()
  const ink = useMemo(() => {
    const there = (other ? decode(other.ink) : []).map((s) => encode([s])), mine = decode(d.ink).map((s) => ({ s, key: encode([s]) }))
    const same = new Set(there), here = new Set(mine.map((m) => m.key))
    const loose = new Set(there.filter((k) => !here.has(k)).map(shape)) // strokes that only the other one has
    const strokes = mine.map(({ s, key }) => (!color || same.has(key) ? s : { ...s, color: loose.has(shape(key)) ? MOVED : color }))
    return new Ink(strokes, d.height, d.paper as Paper, d.bg)
  }, [d, other, color])
  return (
    <div>
      {d.title && <Text size="sm" fw={600} mb={4}>{d.title}</Text>}
      {d.missing ? <Text size="sm" c="dimmed">{t('compare.missing')}</Text> : <div className="ink-frame"><SheetView data={ink} editable={false} grows /></div>}
      {d.links.length > 0 && <Text size="xs" c="dimmed" mt={4}>{d.links.join(' · ')}</Text>}
    </div>
  )
}

function Cell({ side, other, color }: { side: Side | null; other: Side | null; color?: string }) {
  if (!side) return <div className="cmp-cell" data-empty />
  return (
    <div className="cmp-cell" data-tone={color === GONE ? 'gone' : color === NEW ? 'new' : undefined}>
      {side.drawing ? <Sketched d={side.drawing} other={other?.drawing ?? null} color={color} /> : <Markdown html={side.html} />}
    </div>
  )
}

/** Two versions of a page side by side: red is what left, green is what came in. */
export default function ComparePage() {
  const { t } = useTranslation()
  const { entryId, old, rev } = useParams()
  const id = Number(entryId)
  const navigate = useNavigate()
  const name = useTitle()
  const [open, setOpen] = useState<Set<string>>(new Set())
  const revisions = useQuery({ queryKey: ['revisions', id], queryFn: () => api<Revision[]>(`/entries/${id}/revisions`) })
  const q = useQuery({ queryKey: ['compare', id, old, rev], queryFn: () => api<Result>(`/entries/${id}/compare/${old}/${rev}`), staleTime: Infinity })
  const r = q.data

  // long stretches without changes are folded, keeping one piece around each change
  const parts = useMemo(() => {
    const rows = r?.rows ?? [], near = rows.map((_, i) => [i - 1, i, i + 1].some((j) => rows[j] && rows[j].kind !== 'same'))
    const out: ({ row: Row; i: number } | { from: number; to: number })[] = []
    for (let i = 0; i < rows.length; i++) {
      let to = i
      while (to < rows.length && !near[to]) to++
      if (to - i > 1) { out.push({ from: i, to }); i = to - 1 } else out.push({ row: rows[i], i })
    }
    return out
  }, [r])
  const show = (row: Row, i: number) => (row.kind === 'same'
    ? <div key={i} className="cmp-same"><Cell side={row.left} other={row.left} /></div>
    : <div key={i} className="cmp-row"><Cell side={row.left} other={row.right} color={GONE} /><Cell side={row.right} other={row.left} color={NEW} /></div>)
  const pick = (value: string | undefined, label: string, go: (v: string) => void) => (
    <Select size="xs" w={230} allowDeselect={false} aria-label={label} value={value ?? null} onChange={(v) => v && go(v)}
      data={[...(revisions.data ?? [])].reverse().map((x) => ({ value: String(x.number), label: `${t('notebook.rev', { n: x.number })} · ${fmtDate(x.created_at)}` }))} />
  )
  const changes = r?.rows.filter((x) => x.kind !== 'same').length ?? 0

  return (
    <>
      <TopBar pageId={id} />
      <div className="cmp">
        <div className="cmp-head">
          <Button size="xs" variant="default" component={Link} to={`/notebook/entries/${id}`} leftSection={<IconChevronLeft size={14} />}>{t('compare.back')}</Button>
          {pick(old, t('compare.old'), (v) => navigate(`/notebook/entries/${id}/compare/${v}/${rev}`, { replace: true }))}
          <IconArrowRight size={16} />
          {pick(rev, t('compare.new'), (v) => navigate(`/notebook/entries/${id}/compare/${old}/${v}`, { replace: true }))}
          {r && <Text size="xs" c="dimmed">{t('compare.changes', { count: changes })} · <del className="cmp-key">{t('compare.gone')}</del> <ins className="cmp-key">{t('compare.came')}</ins> <span className="cmp-key cmp-moved">{t('compare.moved')}</span></Text>}
        </div>
        {q.isPending && <Loader size="sm" />}
        {q.error && <Alert color="red">{q.error.message}</Alert>}
        {r && (
          <>
            {r.old.title === r.new.title
              ? <h1 className="nb-title">{name(r.new.title)}</h1>
              : <div className="cmp-row"><div className="cmp-cell" data-tone="gone"><h1 className="nb-title"><del>{name(r.old.title)}</del></h1></div><div className="cmp-cell" data-tone="new"><h1 className="nb-title"><ins>{name(r.new.title)}</ins></h1></div></div>}
            {changes === 0 && <Alert color="gray" my="md">{t(r.looks.length || r.other ? 'compare.look' : 'compare.same')}</Alert>}
            {r.looks.length > 0 && (
              <div className="cmp-looks">
                <Text size="sm" fw={600} mb={4}>{t('compare.looks')}</Text>
                {r.looks.map((l) => (
                  <div key={l.id}><Text size="sm" lineClamp={1}>{l.text || t('compare.noText')}</Text>
                    {l.changes.map((c) => <Text key={c.what} size="xs" c="dimmed">{t(`compare.what.${c.what}`, { defaultValue: c.what })}: <del>{shown(t, c.what, c.old)}</del> → <ins>{shown(t, c.what, c.new)}</ins></Text>)}</div>
                ))}
              </div>
            )}
            {parts.map((p) => {
              if ('row' in p) return show(p.row, p.i)
              const key = `${old}-${rev}-${p.from}`
              if (open.has(key)) return r.rows.slice(p.from, p.to).map((row, k) => show(row, p.from + k))
              return <UnstyledButton key={key} className="cmp-fold" onClick={() => setOpen((s) => new Set(s).add(key))}><IconArrowsVertical size={14} /> {t('compare.fold', { n: p.to - p.from })}</UnstyledButton>
            })}
          </>
        )}
      </div>
    </>
  )
}
