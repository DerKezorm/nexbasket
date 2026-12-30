/** Dates and numbers follow the page's language, an added one too; the names of the catalogue stay German or English. */
import i18next from 'i18next'

import { amountText, currentLocale, decimalMark, when } from './util'

const languages = ['de', 'en', 'fr', 'nl']

beforeAll(async () => {
  await i18next.init({ lng: 'en', resources: Object.fromEntries(languages.map((code) => [code, { translation: { basket: { justNow: `now-${code}` } } }])) })
})

afterEach(() => {
  vi.useRealTimers()
})

describe('dates and numbers', () => {
  it('write the decimal mark of the language', () => {
    expect(['de', 'fr', 'nl', 'en'].map(decimalMark)).toEqual([',', ',', ',', '.'])
  })

  it('write a quantity as the page writes numbers, with the unit of the catalogue', async () => {
    const said = async (code: string, lang: 'de' | 'en') => {
      await i18next.changeLanguage(code)
      return amountText({ qty: 0.5, unit: 'kg' }, lang)
    }
    expect([await said('de', 'de'), await said('en', 'en'), await said('fr', 'en')]).toEqual(['0,5 kg', '0.5 kg', '0,5 kg'])
  })

  it('say when something was in the language of the page', async () => {
    vi.useFakeTimers({ now: new Date('2026-12-30T12:00:00Z'), toFake: ['Date'] })
    const said = async (code: string) => {
      await i18next.changeLanguage(code)
      return [when('2026-12-30T11:59:30Z'), when('2026-12-29T12:00:00Z'), when('2026-08-15T12:00:00Z')]
    }
    expect(await said('de')).toEqual(['now-de', 'gestern', '15. Aug.'])
    expect(await said('en')).toEqual(['now-en', 'yesterday', 'Aug 15'])
    expect(await said('fr')).toEqual(['now-fr', 'hier', '15 août'])
    expect(await said('nl')).toEqual(['now-nl', 'gisteren', '15 aug'])
  })

  it('fall back to English for a code the browser does not know', async () => {
    await i18next.changeLanguage('x_y')
    expect(currentLocale()).toBe('en')
  })
})
