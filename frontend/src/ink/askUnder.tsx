import { notifications } from '@mantine/notifications'
import i18next from 'i18next'
import { fromFile, pickFile, type Under } from './under'

/** Asks for a photo or a PDF and gives its pages, telling how it is going. */
export async function askUnder(): Promise<Under[]> {
  const file = await pickFile()
  if (!file) return []
  const id = notifications.show({ loading: true, autoClose: false, withCloseButton: false, message: i18next.t('ink.underWait') })
  try {
    return await fromFile(file, (n, total) => notifications.update({ id, loading: true, message: `${i18next.t('ink.underWait')} ${n}/${total}` }))
  } catch {
    notifications.show({ color: 'red', message: i18next.t('ink.underError') })
    return []
  } finally { notifications.hide(id) }
}
