// Says so when the hub stops answering. In the notebook the work goes on; the rest of the lab has to wait.
import { Anchor, Loader, Paper, Text } from '@mantine/core'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation } from 'react-router-dom'
import { offline, waitingCount } from '../../offline/offline'

export const useAway = () => useSyncExternalStore(offline.subscribe, offline.away)

export default function Away() {
  const { t } = useTranslation(), away = useAway(), writing = useLocation().pathname.startsWith('/notebook')
  const [n, setN] = useState(0)
  useEffect(() => {
    if (!away) return
    const count = () => { waitingCount().then(setN, () => {}) }
    count()
    return offline.subscribe(count)
  }, [away])
  if (!away) return null
  return (
    <Paper shadow="md" withBorder role="status" px="md" py={8} radius="xl" className="no-print" style={{ position: 'fixed', bottom: 14, left: '50%', transform: 'translateX(-50%)', zIndex: 1000, display: 'flex', gap: 10, alignItems: 'center', width: 'max-content', maxWidth: '94vw' }}>
      <Loader size="xs" color="orange" />
      {writing || !offline.user()
        ? <Text size="sm">{writing ? t(n ? 'hub.outWaiting' : 'hub.outNotebook', { count: n }) : t('hub.out')}</Text>
        : <Text size="sm">{t('hub.out')} <Anchor component={Link} to="/notebook" size="sm">{t('hub.outGo')}</Anchor></Text>}
    </Paper>
  )
}
