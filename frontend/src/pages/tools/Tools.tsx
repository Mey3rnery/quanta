import { Stack, Tabs } from '@mantine/core'
import { IconAtom, IconCalculator, IconChartDots, IconDice5, IconRuler2, IconTargetArrow } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useParams } from 'react-router-dom'
import Bench from '../../components/bench/Bench'
import Convergence from './Convergence'
import DftInput from './DftInput'
import Eos from './Eos'
import MonteCarlo from './MonteCarlo'
import Units from './Units'

/** Scientific tools, one tab each (the tab is in the URL: /tools, /tools/eos). */
export default function Tools() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const tab = useParams().tool ?? 'dft'
  return (
    <Stack gap="md">
      <Tabs value={tab} onChange={(v) => navigate(v === 'dft' ? '/tools' : `/tools/${v}`)}>
        <Tabs.List>
          <Tabs.Tab value="dft" leftSection={<IconAtom size={16} />}>{t('tools.tabDft')}</Tabs.Tab>
          <Tabs.Tab value="convergence" leftSection={<IconTargetArrow size={16} />}>{t('tools.tabConv')}</Tabs.Tab>
          <Tabs.Tab value="eos" leftSection={<IconChartDots size={16} />}>{t('tools.tabEos')}</Tabs.Tab>
          <Tabs.Tab value="montecarlo" leftSection={<IconDice5 size={16} />}>{t('tools.tabMc')}</Tabs.Tab>
          <Tabs.Tab value="bench" leftSection={<IconCalculator size={16} />}>{t('bench.title')}</Tabs.Tab>
          <Tabs.Tab value="units" leftSection={<IconRuler2 size={16} />}>{t('tools.tabUnits')}</Tabs.Tab>
        </Tabs.List>
      </Tabs>
      {tab === 'bench' ? <div style={{ maxWidth: 860 }}><Bench /></div> : tab === 'eos' ? <Eos /> : tab === 'convergence' ? <Convergence /> : tab === 'units' ? <Units /> : tab === 'montecarlo' ? <MonteCarlo /> : <DftInput />}
    </Stack>
  )
}
