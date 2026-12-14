// "Weigh": the number of the instrument, live, and one click to keep it. The same window serves the notebook (the reading goes
// into the page as a link to its record), the stock and the instruments page.
import { Alert, Button, Group, Loader, Modal, Paper, Select, Stack, Text, UnstyledButton } from '@mantine/core'
import { IconCheck, IconPlus, IconScale, IconX } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { type RefHit, RefSelect } from '../../components/links'
import { choosePort, type Instrument, letGo, type Measure, peek, portsHere, rememberPort, type Said, saying, take, tare, wire } from './wire'

const LAST = 'quanta.instrument'
export const useInstruments = () => useQuery({ queryKey: ['instruments'], queryFn: () => api<Instrument[]>('/instruments') })

export default function Read({ onClose, onDone, withItem, only, balances, use }: {
  onClose: () => void; onDone: (m: Measure[], item: RefHit | null) => void
  /** also ask what was weighed, to take it from the stock */ withItem?: boolean; only?: number; balances?: boolean; /** what the button says */ use: string
}) {
  const { t, i18n } = useTranslation()
  const q = useInstruments(), all = (q.data ?? []).filter((i) => i.active && (!balances || i.family === 'balance'))
  const [id, setId] = useState<number | null>(only ?? (Number(localStorage.getItem(LAST)) || null))
  const i = all.find((x) => x.id === id) ?? (only ? undefined : all[0])
  const [quantity, setQuantity] = useState(''), kind = i?.quantities.some((x) => x.name === quantity) ? quantity : i?.quantities[0]?.name ?? ''
  const [now, setNow] = useState<Said | null>(null), [trouble, setTrouble] = useState(''), [busy, setBusy] = useState(false)
  const [taken, setTaken] = useState<Measure[]>([]), [item, setItem] = useState<RefHit | null>(null), [again, setAgain] = useState(0)
  const ports = useQuery({ queryKey: ['ports-here'], queryFn: portsHere, enabled: i?.where === 'here' && wire() === 'app', refetchInterval: 4000 })
  const working = useRef(false)
  const here = i?.where === 'here', away = here && !wire()
  const lang = i18n.language

  // the live number: one question after the other, never two at once, and none while a reading is being taken
  useEffect(() => {
    if (!i || i.listens || away) return
    let stop = false, timer = 0
    const round = async () => {
      if (!working.current) {
        try { const s = await peek(i, kind); if (!stop) { setNow(s); setTrouble('') } } catch (e) { if (!stop) { setNow(null); setTrouble((e as Error).message) } }
      }
      if (!stop) timer = window.setTimeout(round, 350)
    }
    setNow(null); setTrouble('')
    round()
    return () => { stop = true; clearTimeout(timer) }
  }, [i?.id, kind, again, away]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => { letGo() }, [])

  const work = async <T,>(job: () => Promise<T>) => {
    working.current = true
    setBusy(true); setTrouble('')
    try { return await job() } catch (e) { setTrouble((e as Error).message) } finally { working.current = false; setBusy(false) }
  }
  const read = async (done: boolean) => {
    if (!i) return
    localStorage.setItem(LAST, String(i.id))
    const m = await work(() => take(i, kind))
    if (!m) return
    const list = [...taken, m]
    if (done) onDone(list, item); else setTaken(list)
  }
  const moving = now?.stable === false
  return (
    <Modal opened onClose={onClose} title={<Group gap="xs"><IconScale size={18} />{t('inst.read')}</Group>} size="md">
      {q.isPending ? <Loader /> : !i ? (
        <Stack><Text size="sm">{t(balances ? 'inst.noBalance' : 'inst.noneYet')}</Text><Button component={Link} to="/instruments" variant="light" onClick={onClose}>{t('inst.goAdd')}</Button></Stack>
      ) : (
        <Stack gap="sm">
          {(all.length > 1 && !only) && <Select aria-label={t('inst.title')} allowDeselect={false} value={String(i.id)} data={all.map((x) => ({ value: String(x.id), label: `${x.name} · ${x.lab_code}` }))} onChange={(v) => setId(Number(v))} />}
          {(all.length === 1 || only) && <Text size="sm" fw={600}>{i.name}</Text>}
          {i.quantities.length > 1 && <Select aria-label={t('inst.quantity')} allowDeselect={false} value={kind} data={i.quantities.map((x) => x.name)} onChange={(v) => setQuantity(v ?? '')} />}
          {away ? <Alert color="orange" variant="light">{t('inst.notFromHere')}</Alert> : <>
            {here && wire() === 'app' && (ports.data?.length ?? 0) > 1 && <Select label={t('inst.port')} value={localStorage.getItem(`quanta.port.${i.id}`)} data={ports.data!.map((p) => ({ value: p.port, label: [p.label, p.port].filter(Boolean).join(' · ') }))} onChange={(v) => { if (v) { rememberPort(i.id, v); setAgain((n) => n + 1) } }} />}
            <Paper withBorder py="lg" px="md" ta="center" className="inst-face" data-state={trouble || now?.error ? 'bad' : moving ? 'moving' : now ? 'still' : ''}>
              {i.listens ? <Text fw={600}>{busy ? t('inst.pressPrint') : t('inst.willListen')}</Text>
                : now && !now.error ? <><Text className="inst-number" data-testid="live">{saying(now, lang)}</Text><Text size="xs" c={moving ? 'orange' : 'dimmed'}>{now.stable === null ? t('inst.live') : t(moving ? 'inst.moving' : 'inst.still')}</Text></>
                  : now?.error ? <Text c="orange">{now.error}</Text> : trouble ? <Text size="sm" c="dimmed">—</Text> : <Loader size="sm" />}
            </Paper>
            {trouble && <Alert color="orange" variant="light"><Text size="sm">{trouble}</Text></Alert>}
            {here && wire() === 'browser' && trouble && <Button variant="light" onClick={async () => { if (await choosePort()) setAgain((n) => n + 1) }}>{t('inst.choosePort')}</Button>}
            {i.conn.kind === 'demo' && <Text size="xs" c="orange" ta="center">{t('inst.pretend')}</Text>}
            {taken.length > 0 && <Group gap={6}>{taken.map((m) => <Group key={m.id} gap={2} className="ref-chip" data-kind="measure">{saying(m, lang)}<UnstyledButton aria-label={t('inst.drop')} onClick={() => setTaken(taken.filter((x) => x !== m))} style={{ display: 'flex' }}><IconX size={12} /></UnstyledButton></Group>)}</Group>}
            {withItem && i.family === 'balance' && <div><RefSelect kind="item" value={item} onChange={setItem} label={t('inst.what')} /><Text size="xs" c="dimmed" mt={4}>{t('inst.whatHelp')}</Text></div>}
            <Group justify="space-between">
              <Group gap="xs">{i.can_tare && (!here || i.talk.tare) && <><Button size="xs" variant="default" disabled={busy} onClick={() => work(() => tare(i, 'tare'))}>{t('inst.tare')}</Button><Button size="xs" variant="default" disabled={busy} onClick={() => work(() => tare(i, 'zero'))}>{t('inst.zero')}</Button></>}</Group>
              <Group gap="xs">
                {!only && <Button variant="default" leftSection={<IconPlus size={15} />} disabled={busy} onClick={() => read(false)}>{t('inst.oneMore')}</Button>}
                <Button leftSection={<IconCheck size={16} />} loading={busy} onClick={() => read(true)}>{use}</Button>
              </Group>
            </Group>
            {taken.length > 0 && <Button variant="subtle" size="xs" onClick={() => onDone(taken, item)}>{t('inst.justThese', { n: taken.length })}</Button>}
          </>}
        </Stack>
      )}
    </Modal>
  )
}

/** On a page: the mean and the spread of the readings, when there is more than one. */
export function summary(ms: Measure[], lang: string): string {
  if (ms.length < 2 || new Set(ms.map((m) => m.unit)).size > 1) return ''
  const mean = ms.reduce((a, m) => a + m.value, 0) / ms.length, s = Math.sqrt(ms.reduce((a, m) => a + (m.value - mean) ** 2, 0) / (ms.length - 1))
  const places = Math.max(...ms.map((m) => /\.(\d+)/.exec(m.text)?.[1].length ?? 0))
  const f = (v: number) => (/e/i.test(ms[0].text) ? v.toPrecision(4) : v.toFixed(places)).replace('.', lang === 'pt-BR' ? ',' : '.')
  return ` (x̄ = ${f(mean)} ± ${f(s)}${ms[0].unit ? ` ${ms[0].unit}` : ''}, n = ${ms.length})`
}
