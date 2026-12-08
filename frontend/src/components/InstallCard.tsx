// "Install the app" (Profile): Quanta as an app on the phone or computer (PWA, public/manifest.webmanifest + sw.js).
import { Alert, Button, List, Paper, Stack, Text, Title } from '@mantine/core'
import { IconDeviceMobile } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

type Prompt = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: string }> }

export default function InstallCard() {
  const { t } = useTranslation()
  const w = window as unknown as { quantaInstall?: Prompt }
  const [offer, setOffer] = useState<Prompt | undefined>(w.quantaInstall)
  const installed = window.matchMedia('(display-mode: standalone)').matches
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent)
  const install = async () => {
    if (!offer) return
    await offer.prompt()
    await offer.userChoice
    w.quantaInstall = undefined
    setOffer(undefined)
  }
  return (
    <Paper withBorder p="lg">
      <Stack gap="xs">
        <Title order={4}>{t('pwa.title')}</Title>
        <Text size="sm" c="dimmed">{t('pwa.help')}</Text>
        {installed ? <Text size="sm" c="green">{t('pwa.installed')}</Text> : (
          <>
            {!window.isSecureContext && <Alert color="orange" p="xs"><Text size="sm">{t('pwa.https')}</Text></Alert>}
            {offer && <Button w="fit-content" leftSection={<IconDeviceMobile size={16} />} onClick={install}>{t('pwa.install')}</Button>}
            {!offer && (
              <List size="sm" spacing={2}>
                {ios ? <List.Item>{t('pwa.ios')}</List.Item> : <>
                  <List.Item>{t('pwa.android')}</List.Item>
                  <List.Item>{t('pwa.desktop')}</List.Item>
                </>}
              </List>
            )}
          </>
        )}
      </Stack>
    </Paper>
  )
}
