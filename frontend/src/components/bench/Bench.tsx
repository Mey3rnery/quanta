// The bench calculator: what to weigh, how to dilute, what to mix, and the error of the result. The same component is a tab of
// the tools and a window of the notebook; there, the result goes into the page with the reagents it used.
import { ActionIcon, Alert, Button, Group, Paper, SegmentedControl, Select, SimpleGrid, Stack, Switch, Table, Text, TextInput, Tooltip } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconCopy, IconPlus, IconRowInsertBottom, IconX } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import i18next from 'i18next'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import type { InvItem } from '../../pages/inventory/Inventory'
import { calc, FUNCS, type Measure, measure, show, showMeasure, spread } from '../base/formula'
import { type RefHit, RefSelect } from '../links'
import { atoms, batch, CONC, fraction, gramsPerL, MASS, molarMass, nice, VOLUME } from './chem'
import { usedProp } from './Used'

type Piece = string | { type: 'ref'; props: { kind: string; id: number; label: string; used: string } }
interface Mode { onInsert?: (content: Piece[]) => void }
const n = (s: string) => measure(s).v
const cut = (v: number, digits = 4) => Number(v.toPrecision(digits))
const say = (v: number, digits = 4) => show(cut(v, digits), i18next.language)
const TABS = ['solution', 'dilution', 'series', 'synthesis', 'errors'] as const

export default function Bench({ onInsert }: Mode) {
  const { t } = useTranslation()
  const [tab, setTab] = useState<(typeof TABS)[number]>('solution')
  const Tab = { solution: Solution, dilution: Dilution, series: Series, synthesis: Synthesis, errors: Errors }[tab]
  return (
    <Stack>
      <div style={{ overflowX: 'auto' }}><SegmentedControl value={tab} onChange={(v) => setTab(v as typeof tab)} data={TABS.map((v) => ({ value: v, label: t(`bench.tabs.${v}`) }))} /></div>
      <Text size="sm" c="dimmed">{t(`bench.help.${tab}`)}</Text>
      <Tab onInsert={onInsert} />
    </Stack>
  )
}

function Num({ label, value, set, unit, units, setUnit, hint }: { label: string; value: string; set: (v: string) => void; unit?: string; units?: string[]; setUnit?: (u: string) => void; hint?: string }) {
  const wrong = !!value.trim() && Number.isNaN(n(value))
  return (
    <Group gap={6} wrap="nowrap" align="flex-end">
      <TextInput label={label} value={value} onChange={(e) => set(e.currentTarget.value)} inputMode="decimal" placeholder={hint} error={wrong} style={{ flex: 1 }} rightSectionWidth={60} rightSection={units || !unit ? undefined : <Text size="xs" c="dimmed">{unit}</Text>} />
      {units && <Select aria-label={label} w={104} allowDeselect={false} value={unit} data={units} onChange={(u) => u && setUnit?.(u)} />}
    </Group>
  )
}

/** The answer, with the button that fits where the calculator is. `pieces` is what goes into the page. */
function Answer({ children, pieces, onInsert, extra }: { children: ReactNode; pieces: Piece[]; extra?: ReactNode } & Mode) {
  const { t } = useTranslation()
  const words = pieces.map((p) => (typeof p === 'string' ? p : p.props.label)).join('')
  return (
    <Paper withBorder p="md" className="bench-answer">
      {children}
      <Group mt="sm" gap="sm">
        {onInsert
          ? <Button size="xs" leftSection={<IconRowInsertBottom size={15} />} onClick={() => onInsert(pieces)}>{t('bench.insert')}</Button>
          : <Button size="xs" variant="light" leftSection={<IconCopy size={15} />} onClick={() => navigator.clipboard?.writeText(words).then(() => notifications.show({ message: t('bench.copied') }))}>{t('bench.copy')}</Button>}
        {extra}
      </Group>
    </Paper>
  )
}

const mention = (r: RefHit, used: string): Piece => ({ type: 'ref', props: { kind: 'item', id: r.id, label: r.label, used } })

/** Only asks when the result goes to a page: there the mention can take from the stock. */
function Take({ on, set }: { on: boolean; set: (v: boolean) => void }) {
  const { t } = useTranslation()
  return <Switch size="xs" label={t('bench.take')} checked={on} onChange={(e) => set(e.currentTarget.checked)} />
}

/** A reagent of the stock or just its formula. */
function useReagent() {
  const qc = useQueryClient()
  const [ref, setRef] = useState<RefHit | null>(null)
  const [item, setItem] = useState<InvItem | null>(null)
  const pick = async (r: RefHit | null, then?: (i: InvItem) => void) => {
    setRef(r)
    if (!r) return setItem(null)
    const i = await qc.fetchQuery({ queryKey: ['inv-item', r.id], queryFn: () => api<InvItem>(`/inventory/items/${r.id}`) })
    setItem(i)
    then?.(i)
  }
  return { ref, item, pick }
}

// ---------------------------------------------------------------- solution: what to weigh

function Solution({ onInsert }: Mode) {
  const { t } = useTranslation()
  const r = useReagent()
  const [f, setF] = useState(''), [mm, setMm] = useState(''), [c, setC] = useState('0,1'), [cu, setCu] = useState('mol/L')
  const [v, setV] = useState('100'), [vu, setVu] = useState('mL'), [p, setP] = useState(''), [d, setD] = useState(''), [take, setTake] = useState(true)
  const M = mm.trim() ? n(mm) : molarMass(f), pure = p.trim() ? fraction(p) : 1, volume = n(v) * VOLUME[vu as keyof typeof VOLUME], rho = n(d)
  const g = gramsPerL(n(c), cu, M) * volume / pure
  const mass = nice(g, { g: 1, mg: 1e-3 }), vol = nice(g / rho, { mL: 1, µL: 1e-3 })
  const liquid = rho > 0 // weighed or measured by volume
  const out = liquid ? vol : mass, needs = CONC[cu].per === 'mol' && !(M > 0)
  const what = r.ref?.label || f
  // the stock of a liquid may be kept by mass and the other way round: take it in the unit of the bottle
  const inMass = !!r.item && r.item.unit in MASS, used = !r.ref || !take ? '' : liquid && !inMass ? usedProp(cut(vol.v), vol.unit) : usedProp(cut(mass.v), mass.unit)
  return (
    <Stack>
      <SimpleGrid cols={{ base: 1, sm: 2 }}>
        <RefSelect kind="item" label={t('bench.reagent')} value={r.ref} onChange={(x) => r.pick(x, (i) => { setF(i.formula || String(i.extra.composition ?? '')); setMm(i.molar_mass ? show(i.molar_mass, i18next.language) : ''); setP(Number.isNaN(fraction(i.purity)) ? '' : i.purity) })} />
        <Group gap={6} wrap="nowrap" align="flex-end">
          <TextInput label={t('inventory.formula')} placeholder="CuSO4·5H2O" value={f} onChange={(e) => { setF(e.currentTarget.value); setMm('') }} error={!!f.trim() && !atoms(f) && !mm.trim()} style={{ flex: 1 }} />
          <Num label={t('bench.molar')} value={mm} set={setMm} hint={molarMass(f) > 0 ? show(molarMass(f), i18next.language) : ''} unit="g/mol" />
        </Group>
        <Num label={t('bench.conc')} value={c} set={setC} unit={cu} units={Object.keys(CONC)} setUnit={setCu} />
        <Num label={t('bench.volume')} value={v} set={setV} unit={vu} units={Object.keys(VOLUME)} setUnit={setVu} />
        <TextInput label={t('bench.purity')} description={t('bench.purityHelp')} placeholder="100 %" value={p} onChange={(e) => setP(e.currentTarget.value)} error={!!p.trim() && Number.isNaN(pure)} />
        <TextInput label={t('bench.density')} description={t('bench.densityHelp')} placeholder="—" value={d} onChange={(e) => setD(e.currentTarget.value)} inputMode="decimal" error={!!d.trim() && !(rho > 0)} rightSectionWidth={56} rightSection={<Text size="xs" c="dimmed">g/mL</Text>} />
      </SimpleGrid>
      {needs ? <Text size="sm" c="dimmed">{t('bench.needsMolar')}</Text> : g > 0 && Number.isFinite(g) && (
        <Answer onInsert={onInsert} extra={onInsert && r.ref && <Take on={take} set={setTake} />}
          pieces={[`${t('bench.solutionOf', { what, c: say(n(c)), cu, v: say(n(v)), vu })} ${(liquid ? t('bench.measureOut') : t('bench.weigh')).toLowerCase()} ${say(out.v)} ${out.unit}${liquid ? ` (${say(mass.v)} ${mass.unit})` : ''} ${t('bench.of')} `, ...(r.ref ? [mention(r.ref, used)] : [what || t('bench.reagent')]), t('bench.fill', { v: say(n(v)), vu })]}>
          <Text size="sm" c="dimmed">{liquid ? t('bench.measureOut') : t('bench.weigh')}</Text>
          <Text className="bench-big">{say(out.v)} {out.unit}</Text>
          {liquid && <Text size="sm" c="dimmed">= {say(mass.v)} {mass.unit}</Text>}
          <Text size="sm">{t('bench.fill', { v: say(n(v)), vu })}</Text>
        </Answer>
      )}
    </Stack>
  )
}

// ---------------------------------------------------------------- dilution

function Dilution({ onInsert }: Mode) {
  const { t } = useTranslation()
  const r = useReagent()
  const [c1, setC1] = useState('1'), [u1, setU1] = useState('mol/L'), [c2, setC2] = useState('10'), [u2, setU2] = useState('mmol/L')
  const [v, setV] = useState('50'), [vu, setVu] = useState('mL'), [mm, setMm] = useState(''), [take, setTake] = useState(false)
  const mixed = CONC[u1].per !== CONC[u2].per, M = mixed ? n(mm) : 1
  const ratio = gramsPerL(n(c2), u2, M) / gramsPerL(n(c1), u1, M), total = n(v) * VOLUME[vu as keyof typeof VOLUME]
  const take1 = nice(total * ratio, VOLUME), rest = nice(total * (1 - ratio), VOLUME)
  return (
    <Stack>
      <SimpleGrid cols={{ base: 1, sm: 2 }}>
        <Num label={t('bench.from')} value={c1} set={setC1} unit={u1} units={Object.keys(CONC)} setUnit={setU1} />
        <Num label={t('bench.to')} value={c2} set={setC2} unit={u2} units={Object.keys(CONC)} setUnit={setU2} />
        <Num label={t('bench.volumeEnd')} value={v} set={setV} unit={vu} units={Object.keys(VOLUME)} setUnit={setVu} />
        <RefSelect kind="item" label={t('bench.stock')} value={r.ref} onChange={(x) => r.pick(x, (i) => i.molar_mass && setMm(show(i.molar_mass, i18next.language)))} />
        {mixed && <Num label={t('bench.molar')} value={mm} set={setMm} unit="g/mol" />}
      </SimpleGrid>
      {ratio > 1 ? <Alert color="orange" variant="light">{t('bench.stronger')}</Alert> : ratio > 0 && total > 0 && (
        <Answer onInsert={onInsert} extra={onInsert && r.ref && <Take on={take} set={setTake} />}
          pieces={[`${t('bench.dilute', { c1: say(n(c1)), u1, c2: say(n(c2)), u2 })} ${say(take1.v)} ${take1.unit} ${t('bench.of')} `, ...(r.ref ? [mention(r.ref, take ? usedProp(cut(take1.v), take1.unit) : '')] : [t('bench.stock').toLowerCase()]), t('bench.fill', { v: say(n(v)), vu })]}>
          <Text size="sm" c="dimmed">{t('bench.pipette')}</Text>
          <Text className="bench-big">{say(take1.v)} {take1.unit}</Text>
          <Text size="sm">{t('bench.fill', { v: say(n(v)), vu })} {t('bench.solvent', { v: say(rest.v), u: rest.unit, x: say(1 / ratio) })}</Text>
        </Answer>
      )}
    </Stack>
  )
}

function Series({ onInsert }: Mode) {
  const { t } = useTranslation()
  const [c, setC] = useState('1'), [cu, setCu] = useState('mg/mL'), [f, setF] = useState('10'), [k, setK] = useState('5'), [v, setV] = useState('1'), [vu, setVu] = useState('mL')
  const times = n(f), steps = Math.min(24, Math.round(n(k))), end = n(v) * VOLUME[vu as keyof typeof VOLUME]
  const ok = times > 1 && steps > 0 && n(c) > 0 && end > 0
  // every tube gives part of itself to the next one, so it starts with more than what is left in the end
  const total = nice(end * times / (times - 1), VOLUME), move = nice(end / (times - 1), VOLUME), solvent = nice(end, VOLUME)
  const list = ok ? Array.from({ length: steps }, (_, i) => n(c) / times ** (i + 1)) : []
  return (
    <Stack>
      <SimpleGrid cols={{ base: 1, sm: 2 }}>
        <Num label={t('bench.from')} value={c} set={setC} unit={cu} units={Object.keys(CONC)} setUnit={setCu} />
        <Num label={t('bench.factor')} value={f} set={setF} unit="×" />
        <Num label={t('bench.tubes')} value={k} set={setK} />
        <Num label={t('bench.each')} value={v} set={setV} unit={vu} units={Object.keys(VOLUME)} setUnit={setVu} />
      </SimpleGrid>
      {ok && (
        <Answer onInsert={onInsert} pieces={[`${t('bench.seriesOf', { c: say(n(c)), cu, f: say(times), n: steps })} ${t('bench.seriesHow', { s: say(solvent.v), su: solvent.unit, m: say(move.v), mu: move.unit })} ${list.map((x, i) => `${i + 1}) ${say(x)} ${cu}`).join('; ')}.`]}>
          <Text size="sm">{t('bench.seriesHow', { s: say(solvent.v), su: solvent.unit, m: say(move.v), mu: move.unit })} <Text span c="dimmed">{t('bench.seriesTotal', { v: say(total.v), u: total.unit })}</Text></Text>
          <Table fz="sm" verticalSpacing={3} mt="xs" maw={320}><Table.Tbody>{list.map((x, i) => <Table.Tr key={i}><Table.Td c="dimmed">{t('bench.tube', { n: i + 1 })}</Table.Td><Table.Td ta="right">{say(x)} {cu}</Table.Td></Table.Tr>)}</Table.Tbody></Table>
        </Answer>
      )}
    </Stack>
  )
}

// ---------------------------------------------------------------- solid-state synthesis

interface Powder { key: number; ref: RefHit | null; formula: string; purity: string; excess: string }
let keys = 0
const powder = (formula = ''): Powder => ({ key: ++keys, ref: null, formula, purity: '', excess: '' })

function Synthesis({ onInsert }: Mode) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [target, setTarget] = useState('La0.7Sr0.3MnO3'), [m, setM] = useState('5'), [list, setList] = useState(() => [powder('La2O3'), powder('SrCO3'), powder('MnO2')]), [take, setTake] = useState(true)
  const set = (key: number, p: Partial<Powder>) => setList((l) => l.map((x) => (x.key === key ? { ...x, ...p } : x)))
  const pick = async (key: number, ref: RefHit | null) => {
    set(key, { ref })
    if (!ref) return
    const i = await qc.fetchQuery({ queryKey: ['inv-item', ref.id], queryFn: () => api<InvItem>(`/inventory/items/${ref.id}`) })
    set(key, { formula: i.formula || String(i.extra.composition ?? ''), purity: Number.isNaN(fraction(i.purity)) ? '' : i.purity })
  }
  const filled = list.filter((p) => p.formula.trim())
  const out = batch(target, n(m), filled.map((p) => ({ formula: p.formula, purity: p.purity.trim() ? fraction(p.purity) : 1, excess: p.excess.trim() ? n(p.excess) : 0 })))
  const ok = !out.error && out.grams.length > 0 && out.grams.every((g) => Number.isFinite(g) && g >= 0) && n(m) > 0
  const grams = (i: number) => nice(out.grams[i], { g: 1, mg: 1e-3 })
  return (
    <Stack>
      <SimpleGrid cols={{ base: 1, sm: 2 }}>
        <TextInput label={t('bench.target')} value={target} onChange={(e) => setTarget(e.currentTarget.value)} error={!!target.trim() && !atoms(target)} rightSectionWidth={110} rightSection={molarMass(target) > 0 && <Text size="xs" c="dimmed">{say(molarMass(target))} g/mol</Text>} />
        <Num label={t('bench.targetMass')} value={m} set={setM} unit="g" />
      </SimpleGrid>
      {list.map((p) => (
        <Group key={p.key} gap={8} wrap="wrap" align="flex-end">
          <div style={{ flex: '2 1 170px' }}><RefSelect kind="item" label={t('bench.reagent')} value={p.ref} onChange={(r) => pick(p.key, r)} /></div>
          <TextInput style={{ flex: '1 1 110px' }} label={t('inventory.formula')} value={p.formula} onChange={(e) => set(p.key, { formula: e.currentTarget.value })} error={!!p.formula.trim() && !atoms(p.formula)} />
          <TextInput w={84} label={t('inventory.purity')} placeholder="100 %" value={p.purity} onChange={(e) => set(p.key, { purity: e.currentTarget.value })} />
          <Tooltip label={t('bench.excessHelp')} multiline maw={260}><TextInput w={84} label={t('bench.excess')} placeholder="0" value={p.excess} onChange={(e) => set(p.key, { excess: e.currentTarget.value })} rightSection={<Text size="xs" c="dimmed">%</Text>} /></Tooltip>
          <ActionIcon variant="subtle" color="gray" mb={4} aria-label={t('base.remove')} onClick={() => setList(list.filter((x) => x.key !== p.key))}><IconX size={16} /></ActionIcon>
        </Group>
      ))}
      <div><Button size="compact-sm" variant="subtle" leftSection={<IconPlus size={14} />} onClick={() => setList([...list, powder()])}>{t('bench.addPowder')}</Button></div>
      {out.error && filled.length > 0 && <Text size="sm" c="orange">{t(`bench.batch.${out.error}`, { el: out.element })}</Text>}
      {ok && (
        <Answer onInsert={onInsert} extra={onInsert && filled.some((p) => p.ref) && <Take on={take} set={setTake} />}
          pieces={[`${t('bench.batchOf', { m: say(n(m)), what: target })} `, ...filled.flatMap((p, i): Piece[] => [`${i ? '; ' : ''}${say(grams(i).v, 5)} ${grams(i).unit} ${t('bench.of')} `, p.ref ? mention(p.ref, take ? usedProp(cut(grams(i).v, 5), grams(i).unit) : '') : p.formula]), '.']}>
          <Table fz="sm" verticalSpacing={4} maw={420}><Table.Tbody>{filled.map((p, i) => <Table.Tr key={p.key}><Table.Td>{p.formula}</Table.Td><Table.Td ta="right" fw={600}>{say(grams(i).v, 5)} {grams(i).unit}</Table.Td></Table.Tr>)}</Table.Tbody></Table>
          <Text size="xs" c="dimmed" mt={4}>{t('bench.batchNote')}</Text>
        </Answer>
      )}
    </Stack>
  )
}

// ---------------------------------------------------------------- any formula, with errors

const NAME = /[a-zA-ZÀ-ÿ_]\w*/g
function Errors({ onInsert }: Mode) {
  const { t } = useTranslation()
  const [expr, setExpr] = useState('4*pi^2*L/T^2'), [vals, setVals] = useState<Record<string, string>>({ L: '1,000 ± 0,002', T: '2,007 ± 0,005' })
  const words = (s: string) => s.replace(/(\d)e([+-]?\d)/gi, '$1 $2').match(NAME) ?? []
  const names = [...new Set(words(expr))].filter((w) => !(w.toLowerCase() in FUNCS) && !['pi', 'e', 'π'].includes(w))
  // numbers like 2e-3 keep their e; the other words become columns of the calculator in base/formula.ts
  const readable = expr.replace(/\d+(?:[.,]\d+)?(?:e[+-]?\d+)?|[a-zA-ZÀ-ÿ_]\w*/gi, (w) => (names.includes(w) ? `[${w}]` : w))
  const at = (x: Record<string, number>) => { try { return calc(readable, (k) => x[k] ?? NaN) } catch { return NaN } }
  const m: Record<string, Measure> = Object.fromEntries(names.map((k) => [k, measure(vals[k] ?? '')]))
  const center = Object.fromEntries(names.map((k) => [k, m[k].v]))
  const parts = names.map((k) => ({ k, d: m[k].e > 0 ? spread((x) => at({ ...center, [k]: x }), m[k]) : 0 }))
  const out = { v: at(center), e: Math.hypot(...parts.map((p) => p.d)) }
  let bad = false
  try { calc(readable, () => 1) } catch { bad = !!expr.trim() }
  return (
    <Stack>
      <TextInput label={t('bench.expr')} styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)' } }} value={expr} onChange={(e) => setExpr(e.currentTarget.value)} error={bad && t('base.formulaBad')} description={t('bench.exprHelp')} />
      <SimpleGrid cols={{ base: 1, sm: 2, md: 3 }}>
        {names.map((k) => <TextInput key={k} label={k} placeholder="10,5 ± 0,2" value={vals[k] ?? ''} onChange={(e) => { const x = e.currentTarget.value; setVals((o) => ({ ...o, [k]: x })) }} error={!!vals[k]?.trim() && Number.isNaN(m[k].v)} />)}
      </SimpleGrid>
      {Number.isFinite(out.v) && Number.isFinite(out.e) && !bad && (
        <Answer onInsert={onInsert} pieces={[`${expr} = ${showMeasure(out, i18next.language)}${names.length ? ` (${names.map((k) => `${k} = ${(vals[k] ?? '').trim()}`).join('; ')})` : ''}`]}>
          <Text className="bench-big">{showMeasure(out, i18next.language)}</Text>
          {out.e > 0 && <Text size="sm" c="dimmed">{t('bench.relative', { p: show(Number((100 * out.e / Math.abs(out.v)).toPrecision(2)), i18next.language) })} {t('bench.blame')} {parts.filter((p) => p.d > 0).sort((a, b) => b.d - a.d).map((p) => `${p.k} ${Math.round(100 * p.d ** 2 / out.e ** 2)} %`).join(' · ')}</Text>}
        </Answer>
      )}
    </Stack>
  )
}
