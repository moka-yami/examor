import { createI18n } from 'vue-i18n'
import { useStorage } from '@vueuse/core'

import * as zh from './zh-CN'
import * as en from './en'
import { koKR } from './ko-KR'

export const normalizeLocale = (locale: string): 'en' | 'zh-CN' | 'ko-KR' => {
  const value = locale.toLowerCase().replace(/_/g, '-')
  if (value === 'cn' || value === 'zh' || value.startsWith('zh-')) return 'zh-CN'
  if (value === 'ko' || value.startsWith('ko-')) return 'ko-KR'
  return 'en'
}

const message = {
  'zh-CN': {
    ...zh.zhCN,
  },
  en: {
    ...en.en,
  },
  'ko-KR': koKR,
}

const lang = useStorage('local-lang', normalizeLocale(navigator.language))
lang.value = normalizeLocale(lang.value)

const i18n = createI18n({
  locale: lang.value,
  fallbackLocale: 'en',
  legacy: false,
  globalInjection: true,
  messages: message,
})

export default i18n
