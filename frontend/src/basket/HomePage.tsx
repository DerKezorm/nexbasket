/**
 * The start: put something on a list at once (typed, or a tap on what is bought often or again), what is open and new
 * across the lists, what was bought this month and when last, then the lists as cards with their people, who does the
 * shopping and what happened lately. The numbers come from the statistics of every list over the last months
 * (`GET /api/stats`), loaded anew when a list changes.
 */
import { BarChart3, ChevronRight, MoreHorizontal, Plus, Search } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router-dom'

import { Avatar } from '../components/Avatar'
import { useTitle } from '../lib/title'
import { basketApi, newId, useLearned, useLive, type Entry, type Stats } from './api'
import { freeDraft, suggest, view, type Draft } from './engine'
import { ListDialog } from './ListDialog'
import { useListMenu } from './ListMenu'
import { bought, change, dated, doings, inMonth, PERSON_COLORS, thingKey, things } from './stats'
import { reloadLists, useLists } from './store'
import { FoodIcon, ListMark, People } from './ui'
import { amountText, useLang, useLocale, when } from './util'

const TARGET = 'nexbasket.home.target'
/** How far back the start looks: this month and the one before, for comparing. */
const MONTHS_BACK = 2
const QUICK = 8
const AGAIN = 6
const LATELY = 5

type Thing = Pick<Draft, 'item' | 'variant' | 'label' | 'own_label' | 'icon' | 'cat'>

function draftOf(thing: Thing): Draft {
  return { item: thing.item, variant: thing.variant, label: thing.label, own_label: thing.own_label, icon: thing.icon, cat: thing.cat, how: 'exact', qty: null, unit: '', store: '' }
}

function sameThing(a: Thing, b: Thing): boolean {
  return a.item === b.item && a.variant.toLowerCase() === b.variant.toLowerCase() && a.label.toLowerCase() === b.label.toLowerCase()
}

export function HomePage() {
  const { t } = useTranslation()
  const lang = useLang()
  const locale = useLocale()
  useTitle(t('basket.shopping'))
  const navigate = useNavigate()
  const lists = useLists()
  const { map: learned } = useLearned()
  const [creating, setCreating] = useState(false)
  const menu = useListMenu()
  const open = lists?.reduce((sum, list) => sum + list.open, 0) ?? 0
  const fresh = lists?.reduce((sum, list) => sum + list.new, 0) ?? 0
  const writable = useMemo(() => lists?.filter((list) => list.role !== 'view') ?? [], [lists])
  const [chosen, setChosen] = useState<number | null>(() => Number(localStorage.getItem(TARGET)) || null)
  const target = writable.find((list) => list.id === chosen) ?? writable[0]
  const [onTarget, setOnTarget] = useState<Entry[]>([])
  const [stats, setStats] = useState<Stats | null>(null)
  const [q, setQ] = useState('')
  const [note, setNote] = useState('')
  const noteTimer = useRef(0)
  const now = useMemo(() => new Date(), [])

  const loadStats = () => {
    const from = new Date(now.getFullYear(), now.getMonth() - (MONTHS_BACK - 1), 1)
    basketApi.stats(null, from.toISOString()).then(setStats, () => setStats(null))
  }
  const loadTarget = (id: number | undefined) => {
    if (id === undefined) return setOnTarget([])
    basketApi.list(id).then((list) => setOnTarget(list.entries), () => setOnTarget([]))
  }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(loadStats, [])
  useEffect(() => loadTarget(target?.id), [target?.id])
  const soon = useRef(0)
  useLive((event) => {
    window.clearTimeout(soon.current)
    soon.current = window.setTimeout(() => {
      loadStats()
      if (event.list === target?.id) loadTarget(target.id)
    }, 400)
  })
  useEffect(() => () => window.clearTimeout(noteTimer.current), [])

  const all = useMemo(() => bought(stats?.purchases ?? []), [stats])
  const thisMonth = inMonth(all, now.getFullYear(), now.getMonth())
  const lastMonth = inMonth(all, now.getMonth() ? now.getFullYear() : now.getFullYear() - 1, now.getMonth() ? now.getMonth() - 1 : 11).filter((p) => p.when.getDate() <= now.getDate())
  const quick = useMemo(() => things(all).slice(0, QUICK).map((thing) => thing.sample), [all])
  const again = useMemo(() => {
    const seen = new Set<string>()
    const out: typeof all = []
    for (const p of [...all].reverse()) {
      const key = thingKey(p)
      if (seen.has(key)) continue
      seen.add(key)
      if (!onTarget.some((entry) => sameThing(entry, p))) out.push(p)
      if (out.length >= AGAIN) break
    }
    return out
  }, [all, onTarget])
  const last = all.length ? all[all.length - 1] : null
  const lastDay = last ? all.filter((p) => p.when.toDateString() === last.when.toDateString()).length : 0
  const people = doings(thisMonth, inMonth(dated(stats?.added ?? []), now.getFullYear(), now.getMonth()), []).filter((p) => p.bought > 0)
  const name = (id: number | null | undefined) => {
    const person = id == null ? undefined : stats?.people[String(id)]
    return person ? person.display_name || person.name : t('basket.someone')
  }
  const lately = useMemo(() => {
    if (!stats) return []
    const rows: { key: string; at: string; by: number | null; icon: string; text: string }[] = [
      ...stats.purchases.map((p, i) => ({ key: 'b' + i, at: p.at, by: p.by, icon: p.icon, text: 'home.didBuy', label: view(p, lang).label })),
      ...(stats.added ?? []).map((a, i) => ({ key: 'a' + i, at: a.at, by: a.by, icon: a.icon, text: 'home.didAdd', label: view({ ...a, cat: '' }, lang).label })),
      ...(stats.removed ?? []).map((r, i) => ({ key: 'r' + i, at: r.at, by: r.by, icon: r.icon, text: 'home.didRemove', label: view({ ...r, cat: '' }, lang).label })),
    ].map((row) => ({ ...row, text: t(row.text, { name: name(row.by), thing: row.label }) }))
    return rows.sort((a, b) => b.at.localeCompare(a.at)).slice(0, LATELY)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stats, lang])

  const say = (text: string) => {
    window.clearTimeout(noteTimer.current)
    setNote(text)
    noteTimer.current = window.setTimeout(() => setNote(''), 3500)
  }
  const put = async (draft: Draft) => {
    if (!target) return
    const label = view(draft, lang).label
    setQ('')
    try {
      const answer = await basketApi.add(target.id, { ...draft, id: newId() })
      say(t(answer.merged ? 'home.countedUp' : 'home.putOn', { thing: label, list: target.name }))
      loadTarget(target.id)
      void reloadLists()
    } catch {
      say(t('basket.error'))
    }
  }
  const found = useMemo(() => suggest(q, learned), [q, learned])
  const enter = () => {
    if (!found.p.name) return
    void put(found.list.length && !found.free ? found.list[0] : freeDraft(found.p))
  }
  const choose = (id: number) => {
    setChosen(id)
    localStorage.setItem(TARGET, String(id))
  }
  const monthDelta = change(thisMonth.length, lastMonth.length)

  return (
    <div className="nb mx-auto w-full max-w-[1180px] px-4 pt-5 pb-10 md:px-8 md:pt-8" data-testid="home">
      <h1 className="m-0 text-[28px] font-extrabold tracking-[-0.02em] text-mist-100 md:text-[32px]">{t('basket.shopping')}</h1>
      <p className="m-0 mt-1 mb-5 text-sm text-mist-500">
        {new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long' }).format(now)}
        {lists && lists.length > 0 ? ' · ' + t('home.summary', { count: open, lists: lists.filter((list) => list.open > 0).length }) : ''}
      </p>

      {target && (
        <section className="nn-card mb-4 p-4" aria-labelledby="home-quick" data-testid="home-quick">
          <h2 id="home-quick" className="sr-only">{t('home.quickTitle')}</h2>
          <div className="flex flex-wrap items-center gap-2.5">
            <label className="flex h-12 min-w-0 flex-[1_1_320px] items-center gap-2.5 rounded-[12px] border border-edge bg-ink-950 px-3.5 focus-within:border-accent-700">
              <Search className="h-[18px] w-[18px] shrink-0 text-mist-500" aria-hidden />
              <span className="sr-only">{t('home.what')}</span>
              <input
                className="h-full min-w-0 flex-1 border-0 bg-transparent text-[16px] text-mist-100 outline-none"
                placeholder={t('home.whatPh')}
                value={q}
                maxLength={120}
                onChange={(event) => setQ(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') {
                    event.preventDefault()
                    enter()
                  }
                  if (event.key === 'Escape') setQ('')
                }}
                data-testid="home-input"
              />
            </label>
            {writable.length > 1 ? (
              <label className="flex items-center gap-2 text-sm text-mist-500">
                {t('home.onto')}
                <select className="nn-field h-12 w-auto max-w-[220px] pr-8 text-sm text-mist-100" value={target.id} onChange={(event) => choose(Number(event.target.value))} data-testid="home-target">
                  {writable.map((list) => (
                    <option key={list.id} value={list.id}>
                      {list.name}
                    </option>
                  ))}
                </select>
              </label>
            ) : (
              <span className="flex items-center gap-2 text-sm text-mist-500">
                <ListMark icon={target.icon} color={target.color} size={16} />
                {t('home.ontoOne', { list: target.name })}
              </span>
            )}
            <button type="button" className="nn-btn nn-btn-accent h-12 px-5" disabled={!found.p.name} onClick={enter} data-testid="home-add">
              <Plus className="h-4 w-4" aria-hidden /> {t('home.add')}
            </button>
          </div>
          {found.p.name && found.list.length > 0 && (
            <div className="mt-2.5 flex flex-wrap gap-1.5" data-testid="home-suggestions">
              {found.list.map((draft) => (
                <button key={draft.item + draft.variant + draft.label} type="button" className="nb-chip flex items-center gap-1.5 pl-1.5" onClick={() => void put(draft)}>
                  <FoodIcon name={draft.icon} size={22} />
                  {view(draft, lang).label}
                  {amountText(draft, lang) && <span className="text-[var(--act)]">{amountText(draft, lang)}</span>}
                </button>
              ))}
            </div>
          )}
          <div className="min-h-[20px] pt-1.5 text-[13px] text-[var(--act)]" role="status" data-testid="home-note">
            {note}
          </div>

          {quick.length > 0 && (
            <>
              <div className="mb-2 flex items-baseline justify-between gap-2">
                <h3 className="nb-sec m-0">
                  {t('home.often')} <span className="font-normal tracking-normal normal-case">· {t('home.oftenHint')}</span>
                </h3>
              </div>
              <div className="grid grid-cols-4 gap-2 sm:grid-cols-6 lg:grid-cols-8" data-testid="home-often">
                {quick.map((thing) => {
                  const there = onTarget.some((entry) => sameThing(entry, thing))
                  const label = view(thing, lang).label
                  return (
                    <button
                      key={thingKey(thing)}
                      type="button"
                      className="nb-quick"
                      aria-pressed={there}
                      aria-label={there ? t('home.alreadyOn', { thing: label, list: target.name }) : t('home.putOnLabel', { thing: label, list: target.name })}
                      title={there ? t('home.alreadyOn', { thing: label, list: target.name }) : undefined}
                      onClick={() => void put(draftOf(thing))}
                    >
                      <FoodIcon name={thing.icon} size={32} />
                      <span className="max-w-full truncate">{label}</span>
                    </button>
                  )
                })}
              </div>
            </>
          )}

          {again.length > 0 && (
            <>
              <h3 className="nb-sec mt-4 mb-2">{t('home.again')}</h3>
              <div className="flex flex-wrap gap-1.5" data-testid="home-again">
                {again.map((p) => (
                  <button key={thingKey(p)} type="button" className="nb-chip flex items-center gap-1.5 pl-1.5" onClick={() => void put(draftOf(p))}>
                    <FoodIcon name={p.icon} size={22} />
                    {view(p, lang).label}
                    <span className="text-xs text-mist-500">{when(p.at)}</span>
                  </button>
                ))}
              </div>
            </>
          )}
        </section>
      )}

      <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4" data-testid="home-tiles">
        <Tile value={String(open)} accent label={t('basket.open')} sub={t('basket.openSub')} />
        <Tile value={String(fresh)} label={t('basket.news')} sub={t('basket.newsSub')} />
        <Tile
          value={String(thisMonth.length)}
          label={t('home.boughtMonth', { month: new Intl.DateTimeFormat(locale, { month: 'long' }).format(now) })}
          sub={lastMonth.length ? t('home.vsLastMonth', { count: lastMonth.length }) : t('home.noneBefore')}
          delta={monthDelta}
        />
        <Tile value={last ? when(last.at) : '–'} label={t('home.lastShopped')} sub={last ? t('home.thingsThatDay', { count: lastDay }) : t('home.notYet')} small />
      </div>

      <div className="mt-6 flex flex-wrap items-start gap-6">
        <div className="min-w-0 flex-[999_1_420px]">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="nb-sec">{t('basket.lists')}</h2>
          <button type="button" className="nn-btn nn-btn-ghost" onClick={() => setCreating(true)} data-testid="new-list">
            <Plus className="h-4 w-4" aria-hidden /> {t('lists.new')}
          </button>
        </div>
        {lists && lists.length === 0 && (
          <div className="flex flex-col items-center gap-3 rounded-[16px] border-[1.5px] border-dashed border-ink-600 px-6 py-10 text-center">
            <FoodIcon name="apple" size={56} />
            <p className="m-0 text-sm text-mist-500">{t('basket.noLists')}</p>
            <button type="button" className="nn-btn nn-btn-accent" onClick={() => setCreating(true)}>
              <Plus className="h-4 w-4" aria-hidden /> {t('basket.firstList')}
            </button>
          </div>
        )}
        {lists && lists.length > 0 && (
          <div className="grid gap-2.5 sm:grid-cols-2">
            {lists.map((list) => (
              <div
                key={list.id}
                className="group relative"
                onContextMenu={(event) => {
                  event.preventDefault()
                  menu.open(list, { x: event.clientX, y: event.clientY })
                }}
              >
              <Link to={`/l/${list.id}`} className="nn-card flex h-full flex-col gap-3 p-3.5 pr-11 no-underline transition-colors hover:bg-ink-800" data-testid="list-card">
                <div className="flex items-center gap-3">
                  <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-[12px] bg-ink-950">
                    <ListMark icon={list.icon} color={list.color} size={22} />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-semibold text-mist-100">{list.name}</span>
                    {/* Longer languages (French) wrap before the news instead of cutting it off. */}
                    <span className="block text-[13px] text-mist-500">
                      {t('basket.openCount', { count: list.open })}{' '}
                      {list.new > 0 && <span className="whitespace-nowrap font-semibold text-accent-400">· {t('basket.newFrom', { count: list.new })}</span>}
                    </span>
                  </span>
                  {list.members.length > 1 && <People members={list.members} />}
                </div>
                {list.preview.length > 0 && (
                  <div className="flex gap-1.5" aria-hidden>
                    {list.preview.map((icon, i) => (
                      <FoodIcon key={i} name={icon} size={28} />
                    ))}
                  </div>
                )}
              </Link>
                <button
                  type="button"
                  aria-label={t('lists.menu', { name: list.name })}
                  title={t('lists.menu', { name: list.name })}
                  onClick={(event) => menu.open(list, event.currentTarget)}
                  className="absolute top-2.5 right-2.5 rounded-lg p-1.5 text-mist-400 hover:bg-ink-700 hover:text-mist-100"
                  data-testid="list-card-more"
                >
                  <MoreHorizontal className="h-4 w-4" aria-hidden />
                </button>
              </div>
            ))}
          </div>
        )}
        </div>
        {stats && (people.length > 0 || lately.length > 0) && (
          <aside className="flex min-w-0 flex-[1_1_300px] flex-col gap-4" aria-label={t('home.aside')}>
            {people.length > 0 && (
              <section className="nn-card p-4" data-testid="home-who">
                <h2 className="nb-sec mt-0 mb-3">
                  {t('home.who')} <span className="font-normal tracking-normal normal-case">· {new Intl.DateTimeFormat(locale, { month: 'long' }).format(now)}</span>
                </h2>
                <ol className="m-0 flex list-none flex-col gap-3 p-0">
                  {people.map((p, i) => {
                    const person = stats.people[p.key]
                    const max = people[0].bought
                    return (
                      <li key={p.key} className="flex items-center gap-2.5">
                        {person ? <Avatar accountId={person.id} name={person.display_name} stamp={person.avatar_at} size={26} /> : <span className="h-[26px] w-[26px]" />}
                        <div className="min-w-0 flex-1">
                          <div className="flex justify-between gap-2 text-[13px]">
                            <span className="truncate font-semibold">{name(Number(p.key) || null)}</span>
                            <span className="text-mist-500 tabular-nums">{p.bought}</span>
                          </div>
                          <div className="mt-1 h-2 rounded bg-ink-800">
                            <div className="h-2 rounded" style={{ width: `${(p.bought / max) * 100}%`, background: PERSON_COLORS[i % PERSON_COLORS.length] }} />
                          </div>
                        </div>
                      </li>
                    )
                  })}
                </ol>
                <Link to="/stats" className="mt-3.5 inline-flex items-center gap-1 text-[13px] font-semibold text-accent-400 no-underline hover:underline" data-testid="home-to-stats">
                  <BarChart3 className="h-3.5 w-3.5" aria-hidden />
                  {t('home.allStats')}
                  <ChevronRight className="h-3.5 w-3.5" aria-hidden />
                </Link>
              </section>
            )}
            {lately.length > 0 && (
              <section className="nn-card p-4" data-testid="home-lately">
                <h2 className="nb-sec mt-0 mb-1">{t('home.lately')}</h2>
                <ul className="m-0 list-none p-0">
                  {lately.map((row, i) => (
                    <li key={row.key} className={'flex items-center gap-2.5 py-2 ' + (i ? 'border-t border-ink-700' : '')}>
                      <FoodIcon name={row.icon} size={24} />
                      <span className="min-w-0 flex-1 text-[13px] leading-snug">{row.text}</span>
                      <span className="shrink-0 text-xs text-mist-500" title={new Date(row.at).toLocaleString(locale)}>
                        {when(row.at)}
                      </span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </aside>
        )}
      </div>
      {menu.node}
      {creating && (
        <ListDialog
          onClose={() => setCreating(false)}
          onSaved={(list) => {
            setCreating(false)
            void reloadLists()
            navigate(`/l/${list.id}`)
          }}
        />
      )}
    </div>
  )
}

function Tile({ value, label, sub, accent = false, small = false, delta }: { value: string; label: string; sub: string; accent?: boolean; small?: boolean; delta?: number | null }) {
  const { t } = useTranslation()
  let extra: ReactNode = null
  if (delta != null && delta !== 0) {
    extra = <span className={'ml-2 text-[13px] font-semibold ' + (delta > 0 ? 'text-ok-500' : 'text-mist-500')}>{t('home.delta', { sign: delta > 0 ? '+' : '−', value: Math.abs(delta) })}</span>
  }
  return (
    <div className="nn-card min-w-0 p-3.5">
      <div className={'truncate font-extrabold ' + (small ? 'text-[22px] leading-[32px]' : 'text-[26px] leading-[32px]') + (accent ? ' text-accent-400' : ' text-mist-100')}>
        {value}
        {extra}
      </div>
      <div className="mt-0.5 text-sm leading-snug font-semibold text-mist-100">{label}</div>
      <div className="mt-0.5 text-xs leading-snug text-mist-500">{sub}</div>
    </div>
  )
}
