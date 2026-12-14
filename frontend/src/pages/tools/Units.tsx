import { Group, NumberInput, Paper, SegmentedControl, Select, SimpleGrid, Stack, Table, Text, Title } from '@mantine/core'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

/** A unit: factor to the base unit of its group, or a pair of functions for affine / inverse scales. */
interface Unit { id: string; label: string; to?: (v: number) => number; from?: (v: number) => number; f?: number }

const EV_NM = 1239.841984 // E(eV) · λ(nm)
const BOHR = 0.529177210903
const MU0 = 4e-7 * Math.PI
const NA = 6.02214076e23
const MUB = 9.2740100783e-24 // J/T

// base: eV
const ENERGY: Unit[] = [
  { id: 'eV', label: 'eV', f: 1 },
  { id: 'meV', label: 'meV', f: 1e-3 },
  { id: 'Ry', label: 'Ry', f: 13.605693122994 },
  { id: 'Ha', label: 'Hartree', f: 27.211386245988 },
  { id: 'cm-1', label: 'cm⁻¹', f: 1 / 8065.543937 },
  { id: 'THz', label: 'THz', f: 1 / 241.7989242 },
  { id: 'K', label: 'K (k_B·T)', f: 1 / 11604.51812 },
  { id: 'nm', label: 'nm (λ = hc/E)', to: (v) => EV_NM / v, from: (v) => EV_NM / v },
  { id: 'kJmol', label: 'kJ/mol', f: 1 / 96.48533212 },
  { id: 'kcalmol', label: 'kcal/mol', f: 1 / 23.0605478 },
  { id: 'J', label: 'J', f: 1 / 1.602176634e-19 },
]
// base: Å
const LENGTH: Unit[] = [
  { id: 'A', label: 'Å', f: 1 },
  { id: 'bohr', label: 'bohr (a₀)', f: BOHR },
  { id: 'nm', label: 'nm', f: 10 },
  { id: 'pm', label: 'pm', f: 0.01 },
  { id: 'um', label: 'µm', f: 1e4 },
  { id: 'm', label: 'm', f: 1e10 },
]
// base: GPa
const PRESSURE: Unit[] = [
  { id: 'GPa', label: 'GPa', f: 1 },
  { id: 'kbar', label: 'kbar', f: 0.1 },
  { id: 'bar', label: 'bar', f: 1e-4 },
  { id: 'atm', label: 'atm', f: 1.01325e-4 },
  { id: 'Torr', label: 'Torr (mmHg)', f: 1.01325e-4 / 760 },
  { id: 'mbar', label: 'mbar', f: 1e-7 },
  { id: 'Pa', label: 'Pa', f: 1e-9 },
  { id: 'eVA3', label: 'eV/Å³', f: 160.21766208 },
  { id: 'Rybohr3', label: 'Ry/bohr³', f: 14710.507848 },
]
// base: T (flux density in vacuum, B = µ₀H)
const FIELD: Unit[] = [
  { id: 'T', label: 'T', f: 1 },
  { id: 'mT', label: 'mT', f: 1e-3 },
  { id: 'Oe', label: 'Oe (µ₀H)', f: 1e-4 },
  { id: 'G', label: 'G', f: 1e-4 },
  { id: 'kOe', label: 'kOe', f: 0.1 },
  { id: 'Am', label: 'A/m (µ₀H)', f: MU0 },
]
// base: µB per formula unit (moment per mole ↔ per formula unit)
const MOMENT: Unit[] = [
  { id: 'muB', label: 'µB/f.u.', f: 1 },
  { id: 'emumol', label: 'emu/mol', f: 1e-3 / (MUB * NA) },
  { id: 'Am2mol', label: 'A·m²/mol', f: 1 / (MUB * NA) },
  { id: 'emu', label: 'emu (1 f.u.)', f: 1e-3 / MUB },
  { id: 'J/T', label: 'J/T (1 f.u.)', f: 1 / MUB },
]
// base: g, L and Bq
const MASS: Unit[] = [{ id: 'g', label: 'g', f: 1 }, { id: 'mg', label: 'mg', f: 1e-3 }, { id: 'ug', label: 'µg', f: 1e-6 }, { id: 'kg', label: 'kg', f: 1e3 }, { id: 'lb', label: 'lb', f: 453.59237 }, { id: 'oz', label: 'oz', f: 28.349523125 }, { id: 'u', label: 'u (Da)', f: 1 / NA }]
const VOLUME: Unit[] = [{ id: 'mL', label: 'mL (cm³)', f: 1e-3 }, { id: 'L', label: 'L (dm³)', f: 1 }, { id: 'uL', label: 'µL (mm³)', f: 1e-6 }, { id: 'm3', label: 'm³', f: 1e3 }, { id: 'gal', label: 'gal (EUA)', f: 3.785411784 }, { id: 'A3', label: 'Å³', f: 1e-27 }]
const ACTIVITY: Unit[] = [{ id: 'Bq', label: 'Bq', f: 1 }, { id: 'kBq', label: 'kBq', f: 1e3 }, { id: 'MBq', label: 'MBq', f: 1e6 }, { id: 'GBq', label: 'GBq', f: 1e9 }, { id: 'uCi', label: 'µCi', f: 3.7e4 }, { id: 'mCi', label: 'mCi', f: 3.7e7 }, { id: 'Ci', label: 'Ci', f: 3.7e10 }]
// base: K
const TEMP: Unit[] = [
  { id: 'K', label: 'K', f: 1 },
  { id: 'C', label: '°C', to: (v) => v - 273.15, from: (v) => v + 273.15 },
  { id: 'F', label: '°F', to: (v) => (v - 273.15) * 9 / 5 + 32, from: (v) => (v - 32) * 5 / 9 + 273.15 },
  { id: 'meV', label: 'meV (k_B·T)', f: 11.60451812 },
]

const GROUPS: Record<string, Unit[]> = { energy: ENERGY, length: LENGTH, pressure: PRESSURE, field: FIELD, moment: MOMENT, temperature: TEMP, mass: MASS, volume: VOLUME, activity: ACTIVITY }

const toBase = (u: Unit, v: number) => (u.from ? u.from(v) : v * (u.f ?? 1))
const fromBase = (u: Unit, v: number) => (u.to ? u.to(v) : v / (u.f ?? 1))

function fmt(v: number): string {
  if (!Number.isFinite(v)) return '—'
  if (v === 0) return '0'
  const a = Math.abs(v)
  return a >= 1e-3 && a < 1e7 ? Number(v.toPrecision(8)).toString() : v.toExponential(6)
}

export default function Units() {
  const { t } = useTranslation()
  const [group, setGroup] = useState('energy')
  const units = GROUPS[group]
  const [unit, setUnit] = useState('eV')
  const [value, setValue] = useState<number | ''>(1)
  const u = units.find((x) => x.id === unit) ?? units[0]
  const base = typeof value === 'number' ? toBase(u, value) : NaN
  return (
    <Stack gap="lg">
      <div>
        <Title order={2}>{t('tools.unitsTitle')}</Title>
        <Text c="dimmed" size="sm">{t('tools.unitsSubtitle')}</Text>
      </div>
      <SegmentedControl value={group} onChange={(g) => { setGroup(g); setUnit(GROUPS[g][0].id) }}
        data={Object.keys(GROUPS).map((g) => ({ value: g, label: t(`tools.unitGroups.${g}`) }))} />
      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="lg">
        <Paper withBorder p="md">
          <Group grow align="flex-end">
            <NumberInput label={t('tools.value')} value={value} onChange={(v) => setValue(v === '' ? '' : Number(v))} decimalScale={12} size="md" />
            <Select label={t('tools.unit')} data={units.map((x) => ({ value: x.id, label: x.label }))} value={u.id} onChange={(v) => v && setUnit(v)} allowDeselect={false} size="md" />
          </Group>
          {group === 'moment' && <Text size="xs" c="dimmed" mt="sm">{t('tools.momentHelp')}</Text>}
          {group === 'field' && <Text size="xs" c="dimmed" mt="sm">{t('tools.fieldHelp')}</Text>}
        </Paper>
        <Paper withBorder p="md">
          <Table fz="sm" verticalSpacing={4}>
            <Table.Tbody>
              {units.map((x) => (
                <Table.Tr key={x.id} bg={x.id === u.id ? 'var(--mantine-primary-color-light)' : undefined} style={{ cursor: 'pointer' }}
                  onClick={() => { if (Number.isFinite(base)) setValue(Number(fmt(fromBase(x, base)))); setUnit(x.id) }}>
                  <Table.Td ff="monospace" ta="right" w="60%">{Number.isFinite(base) ? fmt(fromBase(x, base)) : '—'}</Table.Td>
                  <Table.Td>{x.label}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Paper>
      </SimpleGrid>
    </Stack>
  )
}
