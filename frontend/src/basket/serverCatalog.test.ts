/**
 * The server recognises too (`backend/app/services/recognition.py`), for programs that put something on a list: it
 * reads the same catalog from `backend/app/catalog.json`. This file writes that catalog and what the interface makes
 * of some hundred inputs (`backend/tests/recognition_cases.json`, asked of the server by `test_recognition.py`), and
 * fails while one of the two is older than `catalog.ts` or `engine.ts`. After a change there:
 *
 *     npx vitest run src/basket/serverCatalog.test.ts -u
 */
import { describe, expect, it } from 'vitest'

import { CATEGORIES, ITEMS } from './catalog'
import { freeDraft, parse, suggest, view, type Learned } from './engine'

/** One row per line: a change of the catalog stays readable in a diff. */
const rows = (list: unknown[]) => '[\n' + list.map((row) => JSON.stringify(row)).join(',\n') + '\n]'

const LEARNED: Learned = {
  kinderriegel: { item: 'chocolate', variant: '', icon: 'chocolate', cat: 'sweets' },
  'gute butter': { item: 'butter', variant: '', icon: 'butter', cat: 'dairy' },
  hafi: { item: 'milk', variant: 'Hafermilch', icon: 'milk', cat: 'dairy' },
  weg: { item: 'gone', variant: '', icon: 'other', cat: 'other' },
}

const TYPED = [
  'Schimmelkäse', 'Ziegenkäse', 'Toastbrot', 'Brot Toast', 'Joghurd', '3 Paprika rot', '2l Hafermilch @Lidl', '500 g Hack',
  'Kinderriegel', '2 Kinderriegel', 'Hafi', 'gute Butter', 'Gute  Butter', 'weg', 'blue cheese', 'Katzenfutter', 'Waschmittel color',
  'Batterien AA', 'Batterien AAA', 'Hundefutter trocken', 'Deo Roller', 'Pommes', 'Protein Pudding Schoko', 'Proteinpudding',
  'Sandwich Käse', 'Margerine', 'x', '2x', '2 x', '2x Milch', 'Milch x2', 'Milch 2', 'Milch 1,5 l', 'Milch 1.5l', '1,5 kg Kartoffeln',
  '3 Dosen Tomaten', 'Tomaten 3 Dosen', 'Tomaten 3 Eimer', '3 Eimer Tomaten', '0 Milch', '6 Eier @Aldi @Rewe', '@Lidl', '@lidl Brot', 'Brot@Lidl',
  'Brot (dunkel), 2 kg', '2 Fl. Wein', '1 Glas Honig', '1 Bund Petersilie', '4 Stk. Brezeln', 'Netz Zitronen', '2 Netz Zitronen',
  'Semmeln', 'weckle', 'Äpfel', 'APFEL', 'apfelsinen', 'Apfelsaft', 'Käsekuchen', 'Erdbeerkuchen', 'Crème fraîche', 'Café', 'Zewa',
  'Geschenk für Oma', 'Glühbirne E27', 'Milch ohne Laktose', 'Bio Vollmilch', 'roter Paprika', 'Eier Freiland', 'Freilandeier', '???', '!!! Milch !!!',
  'Kirschtomaten 500g', 'Handcreme', '7up', '4711', '10 Rollen Klopapier', 'toilet paper', 'oat milk 2l', 'dog food dry', 'Brott', 'Mlich', 'Butterr',
]

/** Every word of the catalog as it is, and in turn with a quantity, in front of a word, behind one, joined to one,
 * with two letters changed over, one missing. */
function fromCatalog(): string[] {
  const words = ITEMS.flatMap((it) => [it.de, it.en, ...it.syn, ...it.v.flatMap((v) => [v.de, v.en, ...v.syn])])
  return words.map((word, i) => {
    const at = Math.floor(word.length / 2)
    return [
      word,
      `${i % 9}x ${word}`,
      `${word} Bio`,
      `frische ${word}`,
      `Land${word.toLowerCase()}`,
      word.slice(0, at) + (word[at + 1] ?? '') + word[at] + word.slice(at + 2),
      word.slice(0, at) + word.slice(at + 1),
      `${word}n 250 g`,
    ][i % 8]
  })
}

describe('the catalog of the server', () => {
  it('is the one of the interface', async () => {
    const catalog = `{"items": ${rows(ITEMS)},\n"departments": ${rows(CATEGORIES)}}\n`
    expect(JSON.parse(catalog).items).toHaveLength(ITEMS.length)
    await expect(catalog).toMatchFileSnapshot('../../../backend/app/catalog.json')
  })

  it('is recognised as the interface does it', async () => {
    const cases = [...new Set([...TYPED, ...fromCatalog()])].map((q) => {
      const s = suggest(q, LEARNED)
      if (!parse(q).name) return { q, draft: null }
      const { how: _how, ...draft } = s.list.length && !s.free ? s.list[0] : freeDraft(s.p)
      const [de, en] = (['de', 'en'] as const).map((lang) => { const v = view(draft, lang); return [v.label, v.sub] })
      return { q, draft, de, en }
    })
    expect(cases.length).toBeGreaterThan(500)
    await expect(`{"learned": ${JSON.stringify(LEARNED)},\n"cases": ${rows(cases)}}\n`)
      .toMatchFileSnapshot('../../../backend/tests/recognition_cases.json')
  })
})
