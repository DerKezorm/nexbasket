/**
 * Recognition: from what somebody types to an entry with item, variant, icon, quantity and store.
 *
 * 1. Split off quantity and unit ("2x", "500g", "x2", "1,5 kg") and the store ("@Lidl").
 * 2. Fold: lower case, ä → ae, ß → ss, punctuation gone.
 * 3. Learned words of this server win.
 * 4. Exact: name, synonym or variant, also as a plural (-n, -en, -e, -s, -er).
 * 5. Several words: one word is the item, the rest its variant; an item word before a variant word ("Paprika rot").
 * 6. Compound: the longest known word at the end ("Schimmel|käse"); the front part looks for a variant, else it is
 *    the person's own variant ("Ziegenkäse").
 * 7. Typo: Damerau-Levenshtein, distance 1 up to 6 letters, 2 from 7.
 * 8. Else free text with the question-mark bag.
 */
import { CATEGORIES, ITEMS, type Item, type Variant } from './catalog'

export type Lang = 'de' | 'en'
export type How = 'exact' | 'plural' | 'compound' | 'typo' | 'words' | 'learned' | 'prefix' | 'free' | 'list'
export type Learned = Record<string, { item: string; variant: string; icon: string; cat: string }>

type Match = { it: Item; v: number; how: How; custom?: boolean; icon?: string }

/** What an input would put on the list. */
export type Draft = {
  item: string
  variant: string
  label: string
  own_label: boolean
  icon: string
  cat: string
  how: How
  qty: number | null
  unit: string
  store: string
}

/** The fields of an entry the view needs. */
export type EntryLike = { item: string; variant: string; label: string; own_label: boolean; icon: string; cat: string; qty?: number | null; unit?: string }

type Key = { k: string; it: Item; v: number }

const BY_ID: Record<string, Item> = {}
const EXACT: Record<string, { it: Item; v: number }> = {}
const KEYS: Key[] = []

export function norm(text: string): string {
  return String(text || '')
    .toLowerCase()
    .replace(/ß/g, 'ss')
    .replace(/ä/g, 'ae')
    .replace(/ö/g, 'oe')
    .replace(/ü/g, 'ue')
    .replace(/[éè]/g, 'e')
    .replace(/[^a-z0-9 ]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

function index() {
  if (KEYS.length) return
  const add = (word: string, it: Item, v: number) => {
    const k = norm(word)
    if (!k) return
    if (!(k in EXACT)) EXACT[k] = { it, v }
    KEYS.push({ k, it, v })
  }
  ITEMS.forEach((it) => {
    BY_ID[it.id] = it
    ;[it.de, it.en, ...it.syn].forEach((w) => add(w, it, -1))
  })
  ITEMS.forEach((it) => it.v.forEach((v, j) => [v.de, v.en, ...v.syn].forEach((w) => add(w, it, j))))
}

export function item(id: string): Item {
  index()
  return BY_ID[id] || BY_ID.other
}

export function variantOf(it: Item, key: string): Variant | undefined {
  return key ? it.v.find((v) => v.de === key) : undefined
}

function stems(w: string): string[] {
  const out = [w]
  for (const suffix of ['en', 'er', 'n', 'e', 's']) if (w.length > suffix.length + 2 && w.endsWith(suffix)) out.push(w.slice(0, -suffix.length))
  return out
}

function dist(a: string, b: string, max: number): number {
  if (Math.abs(a.length - b.length) > max) return max + 1
  const d: number[][] = []
  for (let i = 0; i <= a.length; i++) d[i] = [i]
  for (let j = 1; j <= b.length; j++) d[0][j] = j
  for (let i = 1; i <= a.length; i++) {
    let best = 99
    for (let j = 1; j <= b.length; j++) {
      const c = a[i - 1] === b[j - 1] ? 0 : 1
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + c)
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1)
      best = Math.min(best, d[i][j])
    }
    if (best > max) return max + 1
  }
  return d[a.length][b.length]
}

function variantWords(v: Variant): string[] {
  return [v.de, v.en, ...v.syn].map(norm)
}

function word(w: string, learned: Learned): Match | null {
  index()
  const known = learned[w]
  if (known && BY_ID[known.item]) {
    const it = BY_ID[known.item]
    return { it, v: it.v.findIndex((v) => v.de === known.variant), how: 'learned', icon: known.icon }
  }
  for (const s of stems(w)) if (EXACT[s]) return { it: EXACT[s].it, v: EXACT[s].v, how: s === w ? 'exact' : 'plural' }
  let best: { k: string; it: Item; pre: string } | null = null
  for (const e of KEYS) {
    if (e.v !== -1 || e.k.length < 3 || e.k.includes(' ')) continue
    for (const s of stems(w)) if (s.length > e.k.length + 1 && s.endsWith(e.k) && (!best || e.k.length > best.k.length)) best = { k: e.k, it: e.it, pre: s.slice(0, -e.k.length) }
  }
  if (best) {
    const pre = best.pre.replace(/s$/, '')
    const found = best.it.v.findIndex((v) => variantWords(v).some((k) => k.length >= 3 && (k === pre || k.startsWith(pre) || pre.startsWith(k))))
    return { it: best.it, v: found, how: 'compound', custom: found < 0 }
  }
  if (w.length >= 4) {
    let f: { d: number; it: Item; v: number } | null = null
    const max = w.length <= 6 ? 1 : 2
    for (const e of KEYS) {
      if (e.k.length < 3) continue
      const d = dist(w, e.k, max)
      if (d <= max && (!f || d < f.d)) f = { d, it: e.it, v: e.v }
    }
    if (f) return { it: f.it, v: f.v, how: 'typo' }
  }
  return null
}

function resolve(text: string, learned: Learned): Match | null {
  index()
  const n = norm(text)
  if (!n) return null
  if (learned[n] && BY_ID[learned[n].item]) return word(n, learned)
  if (!n.includes(' ')) return word(n, learned)
  if (EXACT[n]) return { it: EXACT[n].it, v: EXACT[n].v, how: 'exact' }
  const tokens = n.split(' ')
  for (const pass of [1, 2]) {
    for (let i = tokens.length - 1; i >= 0; i--) {
      const r = word(tokens[i], learned)
      if (!r || (pass === 1 && r.v >= 0)) continue
      const rest = tokens.filter((_, j) => j !== i).join(' ')
      let v = r.v
      if (rest) r.it.v.forEach((vv, j) => { if (variantWords(vv).some((k) => k === rest || k.startsWith(rest) || rest.startsWith(k))) v = j })
      return { it: r.it, v, how: r.how === 'exact' ? 'words' : r.how, custom: v < 0 && !!rest, icon: r.icon }
    }
  }
  return null
}

const UNITS: Record<string, string> = {
  stk: 'pc', stueck: 'pc', st: 'pc', x: 'pc', pcs: 'pc', g: 'g', gr: 'g', gramm: 'g', kg: 'kg', ml: 'ml', l: 'l', liter: 'l',
  pack: 'pack', packung: 'pack', packungen: 'pack', pck: 'pack', pk: 'pack', dose: 'can', dosen: 'can', can: 'can', cans: 'can',
  fl: 'bottle', flasche: 'bottle', flaschen: 'bottle', bottle: 'bottle', bottles: 'bottle', bund: 'bunch', bunch: 'bunch',
  becher: 'cup', glas: 'jar', glaeser: 'jar', jar: 'jar', kiste: 'crate', kasten: 'crate', crate: 'crate', netz: 'net',
}

export type Parsed = { name: string; qty: number | null; unit: string; store: string }

export function parse(input: string): Parsed {
  let s = String(input || '').trim()
  let store = ''
  s = s.replace(/(?:^|\s)@(\S+)/, (_m, st: string) => { store = st.charAt(0).toUpperCase() + st.slice(1); return '' }).trim()
  let qty: number | null = null
  let unit = ''
  const num = (x: string) => parseFloat(x.replace(',', '.'))
  let m = s.match(/^(\d+(?:[.,]\d+)?)\s*(?:x|×)?\s*(.*)$/i)
  if (m && m[2]) {
    qty = num(m[1])
    s = m[2]
    const u = s.match(/^([a-zA-ZäöüÄÖÜ]+)\.?\s+(.+)$/)
    if (u && UNITS[norm(u[1])]) { unit = UNITS[norm(u[1])]; s = u[2] }
  } else {
    m = s.match(/^(.+?)\s+(?:x\s*)?(\d+(?:[.,]\d+)?)\s*([a-zA-ZäöüÄÖÜ]*)\.?$/i)
    if (m && (!m[3] || UNITS[norm(m[3])])) { s = m[1]; qty = num(m[2]); unit = m[3] ? UNITS[norm(m[3])] : '' }
  }
  if (unit === 'pc') unit = ''
  s = s.replace(/[,:()]+/g, ' ').replace(/\s+/g, ' ').trim()
  return { name: s, qty: qty && qty > 0 ? qty : null, unit, store }
}

const cap = (s: string) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s)

function make(r: Match | null, typed: string, p?: Parsed): Draft {
  index()
  const it = r ? r.it : BY_ID.other
  const v = r && r.v >= 0 ? it.v[r.v] : undefined
  const tn = norm(typed)
  const named = (x?: { de: string; en: string }) => !!x && [x.de, x.en].map(norm).includes(tn)
  const typedOwn = !!tn && !tn.includes(' ') && tn.length > 3 && !named(it) && !named(v)
  const own = !r || !!r.custom || (typedOwn && r.how !== 'typo')
  const label = own ? cap(String(typed).trim()) : v && !v.a ? v.de : it.de
  return {
    item: r ? it.id : '',
    variant: v ? v.de : '',
    label,
    own_label: own,
    icon: r?.icon || v?.icon || it.icon,
    cat: it.cat,
    how: r ? r.how : 'free',
    qty: p?.qty ?? null,
    unit: p?.unit ?? '',
    store: p?.store ?? '',
  }
}

/** The free entry for a text the catalog does not know. */
export function freeDraft(p: Parsed): Draft {
  return make(null, p.name, p)
}

/** A thing of the list as it goes on it: in its own words. */
export function thingDraft(thing: { name: string; icon: string; cat: string }): Draft {
  return { item: '', variant: '', label: thing.name, own_label: true, icon: thing.icon, cat: thing.cat, how: 'list', qty: null, unit: '', store: '' }
}

/** A draft for an item as it is, without a kind (a tile of the quick selection). */
export function itemDraft(it: Item): Draft {
  return make({ it, v: -1, how: 'exact' }, '')
}

/** A draft for an item with one of its variants (a chip), with what was typed around it. */
export function variantDraft(it: Item, j: number, p?: Parsed): Draft {
  return make({ it, v: j, how: 'words' }, '', p)
}

export type Suggestions = { p: Parsed; list: Draft[]; free: boolean }

export function suggest(q: string, learned: Learned): Suggestions {
  index()
  const p = parse(q)
  if (!p.name) return { p, list: [], free: false }
  const list: Draft[] = []
  const seen = new Set<string>()
  const push = (d: Draft) => {
    const key = d.item + ':' + d.variant + ':' + norm(d.label)
    if (!seen.has(key)) { seen.add(key); list.push(d) }
  }
  const r = resolve(p.name, learned)
  if (r) push(make(r, p.name, p))
  const n = norm(p.name)
  for (const e of KEYS) {
    if (list.length >= 5) break
    if (e.k.startsWith(n) && e.k !== n) {
      const d = make({ it: e.it, v: e.v, how: 'prefix' }, '')
      if (!list.some((x) => x.item === d.item && x.variant === d.variant)) push(d)
    }
  }
  return { p, list: list.slice(0, 4), free: !r }
}

/** What a tile shows: the name in the reader's language unless the person's own words, and the second line. */
export function view(e: EntryLike, lang: Lang): { label: string; sub: string; it: Item; v?: Variant } {
  const it = item(e.item)
  const v = variantOf(it, e.variant)
  let label = e.item ? it[lang] : e.label
  let sub = ''
  // A kind the catalog no longer has (it moved to an item of its own): the words it went on the list with.
  if (!v && e.variant && e.label) label = e.label
  if (v) {
    if (v.a) sub = v[lang]
    else label = v[lang]
  }
  if (e.own_label && e.label) {
    label = e.label
    if (v && (!v.a || norm(e.label).includes(norm(v.de)))) sub = ''
  }
  return { label, sub, it, v }
}

export function unitLabel(unit: string, lang: Lang): string {
  const de: Record<string, string> = { pc: 'Stk.', g: 'g', kg: 'kg', ml: 'ml', l: 'l', pack: 'Pck.', can: 'Dose', bottle: 'Fl.', bunch: 'Bund', cup: 'Becher', jar: 'Glas', crate: 'Kasten', net: 'Netz' }
  const en: Record<string, string> = { pc: 'pcs', g: 'g', kg: 'kg', ml: 'ml', l: 'l', pack: 'pack', can: 'can', bottle: 'bottle', bunch: 'bunch', cup: 'pot', jar: 'jar', crate: 'crate', net: 'net' }
  return (lang === 'en' ? en : de)[unit] || unit
}

/** `mark`: the decimal mark, the catalogue language's unless the page has its own (`amountText`). */
export function qtyText(e: { qty?: number | null; unit?: string }, lang: Lang, mark = lang === 'de' ? ',' : '.'): string {
  if (!e.qty) return ''
  const n = String(Math.round(e.qty * 100) / 100).replace('.', mark)
  return e.unit && e.unit !== 'pc' ? n + ' ' + unitLabel(e.unit, lang) : n + '×'
}

export function categoryName(id: string, lang: Lang): string {
  const c = CATEGORIES.find((x) => x.id === id) || CATEGORIES[CATEGORIES.length - 1]
  return c[lang]
}

export { CATEGORIES, ITEMS }
