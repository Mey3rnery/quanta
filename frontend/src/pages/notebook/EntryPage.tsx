import { ActionIcon, Alert, Anchor, Button, Drawer, Group, Loader, Menu, Stack, TagsInput, Text, Textarea, Tooltip } from '@mantine/core'
import { ProjectStrip } from '../research/Reviews'
import { useHotkeys } from '@mantine/hooks'
import {
  IconArrowRight, IconBookmark, IconDeviceFloppy, IconDots, IconDownload, IconInfoCircle, IconLock, IconMessageCircle, IconPlus, IconScribble, IconStar, IconStarFilled, IconTrash, IconBriefcase,
} from '@tabler/icons-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { api, type Entry, type RevisionDetail } from '../../api'
import { emptyBook, isBook } from '../../ink/book'
import { useAuth } from '../../auth'
import { realId } from '../../offline/offline'
import ExportItems from '../../components/ExportMenu'
import Markdown from '../../components/Markdown'
import type { Sig } from '../../components/Signatures'
import { fmtDate } from '../../i18n'
import Details from './Details'
import PageHead from './look'
import { MoveModal } from './MovePage'
import { TopBar } from './NotebookShell'
import SharePopover from './SharePopover'
import { SaveTemplateModal, Templates } from './templates'
import { childrenOf, PageIcon, useNotebookActions, useTitle, useTree } from './tree'
import { useDraft } from './useDraft'

const BookView = lazy(() => import('../../ink/BookView'))
const BlockEditor = lazy(() => import('../../components/blocks/BlockEditor'))

export default function EntryPage() {
  const { t } = useTranslation()
  const params = useParams()
  // a page made without the hub keeps the number it was opened with; requests translate it (offline/offline.ts)
  const id = useMemo(() => realId(Number(params.entryId)), [params.entryId])
  const entry = useQuery({ queryKey: ['entry', id], queryFn: () => api<Entry>(`/entries/${id}`) })
  const signatures = useQuery({ queryKey: ['signatures', id], queryFn: () => api<Sig[]>(`/entries/${id}/signatures`), enabled: !!entry.data })
  if (entry.isPending || (entry.data && signatures.isPending)) return <TopBar pageId={id} />
  if (!entry.data) return <><TopBar /><Stack align="center" py={120} gap={4}><IconLock size={36} stroke={1.3} /><Text fw={600}>{t('nb.notFound')}</Text><Text c="dimmed" size="sm">{t('nb.notFoundHelp')}</Text></Stack></>
  const rev = params.rev ? Number(params.rev) : null
  if (rev !== null && rev !== entry.data.revision) return <OldRevision key={`${id}-${rev}`} entry={entry.data} rev={rev} />
  return <Page key={id} id={id} entry={entry.data} sigs={signatures.data ?? []} />
}

function Page({ id, entry: e, sigs }: { id: number; entry: Entry; sigs: Sig[] }) {
  const { t } = useTranslation()
  const { user, can } = useAuth()
  const qc = useQueryClient()
  const tree = useTree().data
  const actions = useNotebookActions()
  const name = useTitle()
  const { hash } = useLocation()
  const mayEdit = e.level !== 'view' && !e.trashed_at && can('member')
  const signedBy = sigs.filter((s) => s.role === 'author' && s.status === 'signed' && s.revision === e.revision)
  const [unlocked, setUnlocked] = useState(false)
  const locked = mayEdit && signedBy.length > 0 && !unlocked
  const draft = useDraft(e, mayEdit)
  const editable = mayEdit && !locked && !draft.conflict
  const book = isBook(draft.start.blocks)
  const [details, setDetails] = useState(/^#c\d+$/.test(hash))
  const [moving, setMoving] = useState(false)
  const [tpl, setTpl] = useState(false)
  const [empty, setEmpty] = useState(false)
  const [cited, setCited] = useState<number[]>([])
  const titleRef = useRef<HTMLTextAreaElement>(null)
  const starred = tree?.favorites.includes(id) ?? false
  const kids = tree ? childrenOf(tree, id) : []
  const loose = kids.filter((k) => !cited.includes(k.id))

  useHotkeys([['mod+S', () => { draft.commit() }]], [], true)
  useEffect(() => { if (/^#c\d+$/.test(hash)) setDetails(true) }, [hash])
  useEffect(() => { document.title = `${name(draft.title)} · quanta`; return () => { document.title = 'quanta' } }, [draft.title]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (editable && !book && !e.title && !e.body) titleRef.current?.focus() }, []) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!e.trashed_at) api(`/entries/${id}/seen`, { method: 'POST' }).then(() => qc.invalidateQueries({ queryKey: ['notebook-tree'] })).catch(() => {})
  }, [id, e.trashed_at, qc])

  const look = () => {
    const h = draft.handle()
    if (h) { setEmpty(h.isEmpty()); setCited(h.pages()) }
  }
  /** An empty page becomes a handwriting notebook. */
  const toBook = async () => {
    await draft.commit()
    const now = qc.getQueryData<Entry>(['entry', id]) ?? e
    if (await actions.run(`/entries/${id}`, { method: 'PUT', json: { title: now.title, body: '', blocks: emptyBook(), base_revision: now.revision } }) && !e.icon) {
      await actions.run(`/entries/${id}/look`, { method: 'PUT', json: { icon: '📓', cover: e.cover } })
    }
  }
  const openDetails = async () => { await draft.commit(); setDetails(true) }
  const setTags = async (tags: string[]) => { await actions.run(`/entries/${id}/tags`, { method: 'PUT', json: { tags } }) }
  const editor = useMemo(() => (
    <BlockEditor key={draft.start.key} initial={draft.start.blocks} markdown={draft.start.blocks ? '' : draft.start.body} editable={editable}
      onReady={(h) => { draft.ready(h); look() }} onChange={() => { draft.edited(); look() }}
      onNewPage={async (asBook) => (await actions.create({ parent_id: id, book: asBook }, false))?.id ?? null} />
  ), [draft.start, editable]) // eslint-disable-line react-hooks/exhaustive-deps

  // put around the text, or above and below the sheets of a handwriting notebook
  const head = (
    <PageHead id={id} icon={e.icon} cover={e.cover} canEdit={editable}>
      {editable ? (
        <Textarea ref={titleRef} variant="unstyled" className="nb-title-input" placeholder={t('nb.untitled')} aria-label={t('notebook.titleField')} autosize minRows={1} maxLength={300} value={draft.title}
          onChange={(ev) => draft.setTitle(ev.currentTarget.value.replace(/\n/g, ' '))}
          onKeyDown={(ev) => { if ((ev.key === 'Enter' && !ev.nativeEvent.isComposing) || ev.key === 'ArrowDown') { ev.preventDefault(); draft.handle()?.focus() } }} />
      ) : <h1 className="nb-title">{name(draft.title)}</h1>}
    </PageHead>
  )
  const meta = (
    <>
      <Group gap={8} className="nb-meta">
        <ProjectStrip pageId={id} />
        <Text size="xs" c="dimmed">{e.author_name} · {t('nb.updated', { date: fmtDate(e.updated_at) })}</Text>
        {editable
          ? <TagsInput className="nb-tags no-print" variant="unstyled" size="xs" placeholder={e.tags.length ? '' : `+ ${t('notebook.tagsField')}`} value={e.tags} onChange={setTags} splitChars={[',', ' ']} aria-label={t('notebook.tagsField')} />
          : e.tags.map((tag) => <Anchor key={tag} component={Link} size="xs" to={`/notebook?tag=${encodeURIComponent(tag)}`}>#{tag}</Anchor>)}
      </Group>

      {draft.conflict && (
        <Alert color="orange" mb="md" title={t('nb.conflictTitle')}>
          <Text size="sm" mb="xs">{t('nb.conflictHelp')}</Text>
          <Group gap="xs"><Button size="xs" onClick={draft.keepMine}>{t('nb.keepMine')}</Button><Button size="xs" variant="default" onClick={draft.discardMine}>{t('nb.discardMine')}</Button></Group>
        </Alert>
      )}
      {locked && (
        <Alert color="teal" variant="light" mb="md" icon={<IconLock size={18} />} className="no-print">
          <Group justify="space-between"><Text size="sm">{t('nb.signedLock')}</Text><Button size="compact-sm" variant="light" color="teal" onClick={() => setUnlocked(true)}>{t('nb.editAnyway')}</Button></Group>
        </Alert>
      )}
    </>
  )
  const after = (
    <>
      {loose.length > 0 && (
        <div className="nb-kids">
          <Text size="xs" c="dimmed" fw={600} mb={4}>{t('nb.inside')}</Text>
          {loose.map((k) => <Link key={k.id} to={`/notebook/entries/${k.id}`} className="nb-sub"><PageIcon icon={k.icon} size={19} /><span>{name(k.title)}</span></Link>)}
        </div>
      )}
      {editable && <Button mt="sm" className="no-print" size="compact-sm" variant="subtle" color="gray" leftSection={<IconPlus size={15} />} onClick={() => actions.create({ parent_id: id })}>{t('nb.newInside')}</Button>}
      {editable && <Button mt="sm" className="no-print" size="compact-sm" variant="subtle" color="gray" leftSection={<IconScribble size={15} />} onClick={() => actions.create({ parent_id: id, book: true })}>{t('ink.bookInside')}</Button>}
    </>
  )

  return (
    <>
      <TopBar pageId={e.trashed_at ? undefined : id} label={e.trashed_at ? <span>{t('nb.trash')}</span> : undefined}>
        {editable && draft.status !== 'idle' && <Text size="xs" c={draft.status === 'error' ? 'red' : 'dimmed'} className="nb-status" aria-live="polite">{t(`nb.status.${draft.status}`)}</Text>}
        {!e.trashed_at && <SharePopover id={id} />}
        {!e.trashed_at && <Tooltip label={starred ? t('nb.unstar') : t('nb.star')}><ActionIcon variant="subtle" color={starred ? 'yellow' : 'gray'} aria-label={t('nb.star')} onClick={() => actions.favorite(id, !starred)}>{starred ? <IconStarFilled size={17} /> : <IconStar size={17} stroke={1.7} />}</ActionIcon></Tooltip>}
        <Tooltip label={t('nb.details')}><ActionIcon variant="subtle" color="gray" aria-label={t('nb.details')} onClick={openDetails}><IconMessageCircle size={17} stroke={1.7} /></ActionIcon></Tooltip>
        <Menu position="bottom-end" width={250} onOpen={() => { draft.commit() }}>
          <Menu.Target><ActionIcon variant="subtle" color="gray" aria-label={t('nb.actions')}><IconDots size={18} /></ActionIcon></Menu.Target>
          <Menu.Dropdown>
            {editable && <Menu.Item leftSection={<IconDeviceFloppy size={16} />} rightSection={<Text size="xs" c="dimmed">Ctrl+S</Text>} onClick={() => draft.commit()}>{t('nb.saveVersion')}</Menu.Item>}
            <Menu.Item leftSection={<IconInfoCircle size={16} />} onClick={openDetails}>{t('nb.details')}</Menu.Item>
            <Menu.Sub>
              <Menu.Sub.Target><Menu.Sub.Item leftSection={<IconDownload size={16} />}>{t('export.button')}</Menu.Sub.Item></Menu.Sub.Target>
              <Menu.Sub.Dropdown><ExportItems id={id} tree={kids.length > 0} /></Menu.Sub.Dropdown>
            </Menu.Sub>
            {mayEdit && !book && <Menu.Item leftSection={<IconBookmark size={16} />} onClick={() => setTpl(true)}>{t('notebook.tplSaveAs')}</Menu.Item>}
            {mayEdit && e.level === 'full' && <Menu.Item leftSection={<IconArrowRight size={16} />} onClick={() => setMoving(true)}>{t('nb.moveTo')}</Menu.Item>}
            {mayEdit && e.level === 'full' && (
              <Menu.Item leftSection={<IconBriefcase size={16} />} onClick={() => actions.run(`/entries/${id}/project`, { method: 'PUT', json: { on: !e.project_id } }, e.project_id ? undefined : t('nb.projectOn'))}>
                {e.project_id ? t('nb.projectStop') : t('nb.projectUse')}<Text size="xs" c="dimmed">{t('nb.projectHelp')}</Text>
              </Menu.Item>
            )}
            {mayEdit && e.level === 'full' && <><Menu.Divider /><Menu.Item color="red" leftSection={<IconTrash size={16} />} onClick={async () => { await draft.commit(); actions.trash(id) }}>{t('nb.toTrash')}</Menu.Item></>}
          </Menu.Dropdown>
        </Menu>
      </TopBar>

      {e.trashed_at && (
        <div className="nb-banner no-print"><Text size="sm">{t('nb.inTrash')}</Text>{e.level === 'full' && <Button size="compact-sm" variant="white" color="dark" onClick={() => actions.restore(id)}>{t('nb.restore')}</Button>}</div>
      )}
      {book ? (
        <Suspense fallback={<Loader size="sm" m="xl" />}>
          <BookView key={draft.start.key} initial={draft.start.blocks} editable={editable} pageId={id} onReady={draft.ready} onChange={draft.edited}
            head={<>{head}<div className="nb-col">{meta}</div></>} foot={<div className="nb-col">{after}</div>} />
        </Suspense>
      ) : (
        <>
          {head}
          <div className="nb-col">
            {meta}
            <div className="nb-body">
              {!mayEdit && !e.blocks ? <Markdown html={e.html} /> : <Suspense fallback={<Loader size="sm" my="md" />}>{editor}</Suspense>}
            </div>

            {editable && empty && kids.length === 0 && (
              <Templates label={t('nb.startFrom')} onBook={toBook} onPick={(x) => { if (x) { draft.handle()?.replace(x.blocks); if (x.tags.length) setTags([...new Set([...e.tags, ...x.tags.map((v) => v.toLowerCase())])]) } }} />
            )}
            {after}
          </div>
        </>
      )}

      <Drawer opened={details} onClose={() => setDetails(false)} position="right" size={420} title={t('nb.details')} withOverlay={false} lockScroll={false} trapFocus={false} className="no-print">
        <Details entry={e} rev={e.revision} canEdit={mayEdit} isAuthor={e.author === user.username && !e.trashed_at} beforeSign={draft.commit} />
      </Drawer>
      {moving && <MoveModal id={id} onClose={() => setMoving(false)} />}
      {tpl && <SaveTemplateModal onClose={() => setTpl(false)} handle={draft.handle()} tags={e.tags} />}
    </>
  )
}

/** An earlier revision: read only, with the option of going back to it (which makes a new revision). */
function OldRevision({ entry: e, rev }: { entry: Entry; rev: number }) {
  const { t } = useTranslation()
  const { can } = useAuth()
  const navigate = useNavigate()
  const name = useTitle()
  const actions = useNotebookActions()
  const old = useQuery({ queryKey: ['revision', e.id, rev], queryFn: () => api<RevisionDetail>(`/entries/${e.id}/revisions/${rev}`) })
  const [details, setDetails] = useState(false)
  const o = old.data
  return (
    <>
      <TopBar pageId={e.id}><ActionIcon variant="subtle" color="gray" aria-label={t('nb.details')} onClick={() => setDetails(true)}><IconInfoCircle size={18} /></ActionIcon></TopBar>
      <div className="nb-banner">
        <Text size="sm">{t('notebook.viewingRevision', { n: rev, total: e.revision })}</Text>
        <Button size="compact-sm" variant="white" color="dark" component={Link} to={`/notebook/entries/${e.id}`}>{t('notebook.viewCurrent')}</Button>
        <Button size="compact-sm" variant="white" color="dark" component={Link} to={`/notebook/entries/${e.id}/compare/${rev}/${e.revision}`}>{t('compare.withCurrent')}</Button>
        {o && e.level !== 'view' && !e.trashed_at && can('member') && (
          <Button size="compact-sm" variant="white" color="dark" onClick={async () => {
            if (await actions.run(`/entries/${e.id}`, { method: 'PUT', json: { title: o.title, body: o.body, blocks: o.blocks, base_revision: e.revision } }, t('nb.revisionBack'))) navigate(`/notebook/entries/${e.id}`)
          }}>{t('nb.useRevision')}</Button>
        )}
      </div>
      {o && isBook(o.blocks) && (
        <Suspense fallback={<Loader size="sm" />}><BookView initial={o.blocks} editable={false} pageId={e.id} head={<div className="nb-col"><h1 className="nb-title">{name(o.title)}</h1></div>} /></Suspense>
      )}
      {o && !isBook(o.blocks) && (
        <>
          <PageHead id={e.id} icon={e.icon} cover={e.cover} canEdit={false}><h1 className="nb-title">{name(o.title)}</h1></PageHead>
          <div className="nb-col"><div className="nb-body">
            {o.blocks ? <Suspense fallback={<Loader size="sm" />}><BlockEditor initial={o.blocks} editable={false} /></Suspense> : <Markdown html={o.html} />}
          </div></div>
        </>
      )}
      <Drawer opened={details} onClose={() => setDetails(false)} position="right" size={420} title={t('nb.details')} withOverlay={false} lockScroll={false} trapFocus={false}>
        <Details entry={e} rev={rev} canEdit={false} isAuthor={false} />
      </Drawer>
    </>
  )
}
