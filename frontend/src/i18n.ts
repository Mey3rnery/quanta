import dayjs from 'dayjs'
import 'dayjs/locale/pt-br'
import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import type { Locale } from './api'
import en from './locales/en'
import ptBR from './locales/pt-BR'

const STORAGE_KEY = 'quanta.locale'

function initialLocale(): Locale {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved === 'en' || saved === 'pt-BR') return saved
  } catch {
    /* storage unavailable */
  }
  return navigator.language.toLowerCase().startsWith('pt') ? 'pt-BR' : 'en'
}

i18n.use(initReactI18next).init({
  resources: { 'pt-BR': { translation: ptBR }, en: { translation: en } },
  lng: initialLocale(),
  fallbackLng: 'pt-BR',
  interpolation: { escapeValue: false },
})

export function setLocale(locale: Locale) {
  i18n.changeLanguage(locale)
  dayjs.locale(locale === 'pt-BR' ? 'pt-br' : 'en')
  document.documentElement.lang = locale
  try {
    localStorage.setItem(STORAGE_KEY, locale)
  } catch {
    /* ignore */
  }
}

setLocale(i18n.language as Locale)

export function fmtDate(iso: string, withTime = true) {
  const d = new Date(iso)
  return d.toLocaleString(i18n.language, withTime ? { dateStyle: 'short', timeStyle: 'short' } : { dateStyle: 'medium' })
}

export function fmtSize(n: number) {
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let i = 0
  while (n >= 1024 && i < units.length - 1) {
    n /= 1024
    i++
  }
  return `${n.toFixed(i ? 1 : 0)} ${units[i]}`
}

export default i18n
