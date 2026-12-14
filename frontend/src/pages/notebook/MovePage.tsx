import { Button, Group, Modal, Select, Stack, Text } from '@mantine/core'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { chain, exposes, find, planMove, useNotebookActions, useTitle, useTree, type Move, type Section, type Spot } from './tree'

/** Moves a page, asking first when more people would start to see it. Render `dialog` somewhere. */
export function useMove() {
  const { t } = useTranslation()
  const tree = useTree().data
  const name = useTitle()
  const actions = useNotebookActions()
  const [ask, setAsk] = useState<{ id: number; move: Move; to: Section; resolve: (ok: boolean) => void } | null>(null)
  const go = async (id: number, spot: Spot): Promise<boolean> => {
    const move = tree && planMove(tree, id, spot)
    if (!move) return false
    const to = exposes(tree, id, move)
    return to ? new Promise((resolve) => setAsk({ id, move, to, resolve })) : actions.move(id, move)
  }
  const answer = async (yes: boolean) => {
    const a = ask!
    setAsk(null)
    a.resolve(yes && (await actions.move(a.id, a.move)))
  }
  const dialog = ask && (
    <Modal opened onClose={() => answer(false)} title={t('nb.exposeTitle')} centered>
      <Text size="sm">{t(ask.to === 'server' ? 'nb.exposeServer' : 'nb.exposeShared', { title: name(find(tree, ask.id)?.title) })}</Text>
      <Group justify="flex-end" mt="lg">
        <Button variant="default" onClick={() => answer(false)}>{t('common.cancel')}</Button>
        <Button onClick={() => answer(true)} data-autofocus>{t('nb.move')}</Button>
      </Group>
    </Modal>
  )
  return { go, dialog }
}

/** The way to move pages without a mouse (phones and tablets). */
export function MoveModal({ id, onClose }: { id: number; onClose: () => void }) {
  const { t } = useTranslation()
  const tree = useTree().data
  const name = useTitle()
  const { go, dialog } = useMove()
  const [to, setTo] = useState<string | null>(null)
  if (!tree) return null
  const spot = (v: string): Spot => (v === 'private' || v === 'server' ? { section: v } : { id: Number(v), at: 'inside' })
  const data = [
    { value: 'private', label: `🔒 ${t('nb.private')}` }, { value: 'server', label: `🌐 ${t('nb.server')}` },
    ...tree.pages.map((p) => ({ value: String(p.id), label: chain(tree, p.id).map((x) => name(x.title)).join(' / ') })).sort((a, b) => a.label.localeCompare(b.label)),
  ].filter((o) => planMove(tree, id, spot(o.value)))
  return (
    <>
      <Modal opened onClose={onClose} title={t('nb.moveTo')}>
        <Stack>
          <Select data={data} value={to} onChange={setTo} searchable placeholder={t('nb.pickPlace')} nothingFoundMessage={t('nb.noPlace')} data-autofocus />
          <Button disabled={!to} onClick={async () => { if (await go(id, spot(to!))) onClose() }}>{t('nb.move')}</Button>
        </Stack>
      </Modal>
      {dialog}
    </>
  )
}
