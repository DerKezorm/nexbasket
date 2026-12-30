/**
 * Languages. English, German and French ship with the app; the operator can add more as JSON files, which the
 * server offers under `/api/locales` (the shared module `vendor/nexsprachen`: the list, the files, the choices of the
 * language menus).
 *
 * English is always loaded and is the fallback: an added language may be incomplete, and whatever it leaves out
 * appears in English instead of as a raw key. An added file for a shipped language is laid over the shipped texts, so a
 * wording can be changed without a release.
 *
 * Texts are rendered as text by React. No translation is ever put into the page as HTML, because an added file
 * comes from outside the code.
 *
 * The texts of sign-in through providers (`oidc.…`) come with the shared module `vendor/nexoidc`, the same words in
 * every nex app; they are merged in here, `{{app}}` says "nexbasket". So are those of accounts (`account.…`, the shared
 * module `vendor/nexkonten`) and of system mail (`mail.…`, `vendor/nexpost`).
 */

import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'

import { kontenVariables } from '../vendor/nexkonten/konten'
import kontenDe from '../vendor/nexkonten/konten.de.json'
import kontenEn from '../vendor/nexkonten/konten.en.json'
import kontenFr from '../vendor/nexkonten/konten.fr.json'
import { postVariables } from '../vendor/nexpost/post'
import postDe from '../vendor/nexpost/post.de.json'
import postEn from '../vendor/nexpost/post.en.json'
import postFr from '../vendor/nexpost/post.fr.json'
import { oidcVariables, oidcWording } from '../vendor/nexoidc/oidc'
import { ownLanguages, useLanguageOptions, type LanguageOption } from '../vendor/nexsprachen/languages'
import { CODE, languageForModules, SPRACHEN_TEXTS, withModules } from '../vendor/nexsprachen/sprachen'
import { DEVICE_TEXTS } from '../vendor/nexgeraete/geraete'
import { LOG_TEXTS } from '../vendor/nexlog/log'
import { MCP_TEXTS } from '../vendor/nexmcp/mcp'
import { POST_TEXTS } from '../vendor/nexpost/mailserver'
import { KEY_TEXTS } from '../vendor/nexschluessel/schluessel'
import { SICHERUNG_TEXTS } from '../vendor/nexsicherung/sicherung'
import { NEXUI_TEXTS } from '../vendor/nexui/texts'
import { SHARE_TEXTS } from '../vendor/nexteilen/teilen'
import { UPDATES_TEXTS } from '../vendor/nexupdates/updates'
import oidcDe from '../vendor/nexoidc/oidc.de.json'
import oidcEn from '../vendor/nexoidc/oidc.en.json'
import ownDe from './de.json'
import ownEn from './en.json'
import ownFr from './fr.json'
import oidcFr from './oidc.fr.json'

type Texts = Record<string, unknown>

/** nexbasket's own texts with the shared sign-in texts, the account texts and the mail texts. */
const en: Texts = { ...ownEn, ...oidcWording(oidcEn, { singleAccount: false, invitations: true }), ...kontenEn, ...postEn }
const de: Texts = { ...ownDe, ...oidcWording(oidcDe, { singleAccount: false, invitations: true }), ...kontenDe, ...postDe }
/** The shared sign-in module has no French yet: nexbasket keeps the French words of it next to its own, in the shape of
 * `oidc.en.json` (the file every nex app with French ships). */
const fr: Texts = { ...ownFr, ...oidcWording(oidcFr, { singleAccount: false, invitations: true }), ...kontenFr, ...postFr }
/** What `{{app}}` stands for in the shared texts. */
export const APP_NAME = 'nexbasket'

export const SHIPPED: Record<string, { name: string; texts: Texts }> = {
  en: { name: 'English', texts: en },
  de: { name: 'Deutsch', texts: de },
  fr: { name: 'Français', texts: fr },
}

/** The built-in languages for the language menus, as the server names them. */
export const BUILT_IN = [
  { code: 'de', name: 'Deutsch' },
  { code: 'en', name: 'English' },
  { code: 'fr', name: 'Français' },
] as const

/** nexbasket's English texts as i18next has them (without the modules' words, see `templateTexts`). */
export const ENGLISH = en

/** The English tables of every module that takes its words through `ownTexts` (ui 1.4.0, sprachen 1.1.0), by the
 * name the module gives there. Every such module belongs here: `nexsprachen.module.test.ts` looks through `vendor/`
 * and finds one that is missing. */
export function moduleTables(): Record<string, unknown> {
  return {
    ui: NEXUI_TEXTS.en,
    geraete: DEVICE_TEXTS.en,
    log: LOG_TEXTS.en,
    mcp: MCP_TEXTS.en,
    post: POST_TEXTS.en,
    schluessel: KEY_TEXTS.en,
    sicherung: SICHERUNG_TEXTS.en,
    sprachen: SPRACHEN_TEXTS.en,
    teilen: SHARE_TEXTS.en,
    updates: UPDATES_TEXTS.en,
  }
}

/** The template the card "Sprachen" hands out (the server has none): the English texts and, under `_module`, the
 * words of every module. Before sprachen 1.1.0 the modules were missing, and an added language showed their cards
 * (log, keys, backup, the kit's own words …) in English whatever the file said. */
export function templateTexts(): Record<string, unknown> {
  return withModules(en, moduleTables())
}

export type { LanguageOption }

const FALLBACK = 'en'
const STORAGE_KEY = 'nexbasket.language'

/** The operator's languages, asked for once per page load; the list needs no session. */
export const own = ownLanguages({ base: '/api/locales' })

/** Shipped texts first, the operator's file on top. False when there is nothing for this code at all. */
async function loadTexts(code: string): Promise<boolean> {
  const texts = await own.texts(code)
  if (texts) i18n.addResourceBundle(code, 'translation', texts, true, true)
  return code in SHIPPED || texts !== null
}

/** The choices of a language menu: the built-in ones at once, the operator's when the server answered, by name. */
export function useLanguages(): LanguageOption[] {
  return useLanguageOptions(own, BUILT_IN)
}

function storedLanguage(): string | null {
  try {
    const stored = localStorage.getItem(STORAGE_KEY)
    return stored && CODE.test(stored) ? stored : null
  } catch {
    return null
  }
}

/** The first of the browser's languages nexbasket ships (only the language part counts: `de-AT` is `de`); English
 * for any other. */
export function firstShipped(wanted: readonly string[]): string {
  for (const language of wanted) {
    const primary = language.toLowerCase().split(/[-_]/)[0]
    if (primary in SHIPPED) return primary
  }
  return FALLBACK
}

/** The browser's language as nexbasket speaks it: for the first visit, the sign-in, a read link. */
export function browserLanguage(): string {
  return firstShipped(navigator.languages ?? [navigator.language])
}

// The shipped languages at once, so the first picture is never raw keys; an added one follows from the server.
const first = storedLanguage() ?? browserLanguage()
// `<html lang>` follows every switch, however it comes: hyphenation (`.nn-wrap`) and the screen reader go by it.
// The modules take the operator's words of that language first (`_module` of its file, sprachen 1.1.0), so whatever
// draws anew already reads them.
i18n.on('languageChanged', (code: string) => {
  languageForModules(code, i18n.getResourceBundle(code, 'translation'))
  document.documentElement.lang = code
})
i18n.use(initReactI18next).init({
  // From the one list, so a shipped language is never offered without its texts.
  resources: Object.fromEntries(Object.entries(SHIPPED).map(([code, { texts }]) => [code, { translation: texts }])),
  lng: first in SHIPPED ? first : FALLBACK,
  fallbackLng: FALLBACK,
  interpolation: {
    escapeValue: false,
    defaultVariables: { ...oidcVariables(APP_NAME), ...postVariables(APP_NAME), ...kontenVariables(APP_NAME) },
  },
  returnNull: false,
})
document.documentElement.lang = i18n.language
if (!(first in SHIPPED)) void changeLanguage(first, false)
else void loadTexts(first).then(() => i18n.changeLanguage(first))

/** Switches the page to a language; false when nexbasket has none by that code. */
export async function changeLanguage(code: string, remember = true): Promise<boolean> {
  if (!(await loadTexts(code))) return false
  if (remember) {
    try {
      localStorage.setItem(STORAGE_KEY, code)
    } catch {
      // Then the choice only holds until the next reload.
    }
  }
  await i18n.changeLanguage(code)
  return true
}

export default i18n
