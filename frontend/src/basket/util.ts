/** Helpers of the shopping pages that are no components. */
import i18next from 'i18next'
import { useTranslation } from 'react-i18next'

import { qtyText, type Lang } from './engine'

export function useLang(): Lang {
  const { i18n } = useTranslation()
  return i18n.language?.startsWith('de') ? 'de' : 'en'
}

/** The reader's language for dates and numbers: any language of the page (an added one too, such as `fr`),
 * not only the two the catalogue speaks. `useLang` stays the language of the item names. */
export function currentLocale(): string {
  return usable(i18next.language)
}

export function useLocale(): string {
  const { i18n } = useTranslation()
  return usable(i18n.language)
}

/** A code the browser's Intl accepts; an operator's file with an odd code falls back to English. */
function usable(code: string | undefined): string {
  try {
    return Intl.getCanonicalLocales(code || 'en')[0] ?? 'en'
  } catch {
    return 'en'
  }
}

/** The decimal mark of a language: "," in German or French, "." in English. */
export function decimalMark(locale: string): string {
  return new Intl.NumberFormat(locale).formatToParts(1.5).find((part) => part.type === 'decimal')?.value ?? '.'
}

/** A quantity as an entry shows it: the unit in the catalogue's words, the number as the page writes numbers. */
export function amountText(e: { qty?: number | null; unit?: string }, lang: Lang): string {
  return qtyText(e, lang, decimalMark(currentLocale()))
}

/** "gerade eben", "vor 5 Min.", "gestern" … in the reader's language. */
export function when(iso: string): string {
  const locale = currentLocale()
  const then = new Date(iso).getTime()
  const seconds = Math.max(0, (Date.now() - then) / 1000)
  const format = new Intl.RelativeTimeFormat(locale, { numeric: 'auto', style: 'short' })
  if (seconds < 60) return i18next.t('basket.justNow')
  if (seconds < 3600) return format.format(-Math.round(seconds / 60), 'minute')
  if (seconds < 86400) return format.format(-Math.round(seconds / 3600), 'hour')
  if (seconds < 86400 * 7) return format.format(-Math.round(seconds / 86400), 'day')
  return new Date(iso).toLocaleDateString(locale, { day: 'numeric', month: 'short' })
}

