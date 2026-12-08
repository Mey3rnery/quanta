// Printable QR label for a page (equipment): scanning it with the phone opens that page in Quanta.
import { Button, Modal, Stack, Text } from '@mantine/core'
import { IconPrinter } from '@tabler/icons-react'
import QRCode from 'qrcode'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

export default function QrLabel({ opened, onClose, path, title, lines }: { opened: boolean; onClose: () => void; path: string; title: string; lines: string[] }) {
  const { t } = useTranslation()
  const [svg, setSvg] = useState('')
  const url = `${location.origin}${path}`
  useEffect(() => {
    if (opened) QRCode.toString(url, { type: 'svg', margin: 0, errorCorrectionLevel: 'M' }).then(setSvg)
  }, [opened, url])
  return (
    <Modal opened={opened} onClose={onClose} title={t('inventory.label')} size="auto">
      <Stack align="center">
        {/* same id as the inventory label: styles.css prints only this element */}
        <div className="inv-label" id="inv-label">
          <div className="qr" dangerouslySetInnerHTML={{ __html: svg }} />
          <div className="txt">
            <div className="name">{title}</div>
            {lines.filter(Boolean).map((l) => <div key={l}>{l}</div>)}
            <div className="code">{url.replace(/^https?:\/\//, '')}</div>
          </div>
        </div>
        <Text size="xs" c="dimmed" maw={360} ta="center">{t('equipment.labelHelp')}</Text>
        <Button leftSection={<IconPrinter size={16} />} onClick={() => window.print()}>{t('inventory.print')}</Button>
      </Stack>
    </Modal>
  )
}
