/**
 * The statistics of one list (`/l/<id>/stats`) or of every list this account sees (`/stats`): what was bought how
 * often, per year and per month, who put on, bought and took off how much, and a look back at the year. Only the
 * members of a list see it (the server answers like for the list). Counted in the reader's time zone from the chosen
 * year and the year before (for comparing and for what is new).
 */
import { ArrowLeft, BarChart3, CalendarDays, Crown, Flame, HeartHandshake, PauseCircle, Sparkles, Trophy } from 'lucide-react'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { Avatar } from '../components/Avatar'
import { useTitle } from '../lib/title'
import { basketApi, type Stats } from './api'
import { categoryName, view } from './engine'
import { bought, change, countBy, dated, daysOf, doings, inMonth, inYear, niceTop, perDay, perMonth, perWeekday, PERSON_COLORS, review, sameSpanBefore, things, totals, weekdaysBy, type Bought, type Thing } from './stats'
import { useLists } from './store'
import { FoodIcon, ListMark } from './ui'
import { amountText, useLang, useLocale } from './util'

const TOP = 10

export function StatsPage() {
  const { t } = useTranslation()
  const lang = useLang()
  const locale = useLocale()
  const asked = useParams().listId
  const listId = asked === undefined ? null : Number(asked)
  const navigate = useNavigate()
  const lists = useLists()
  const list = listId === null ? undefined : lists?.find((one) => one.id === listId)
  const now = useMemo(() => new Date(), [])
  const [year, setYear] = useState(now.getFullYear())
  const [month, setMonth] = useState<number | null>(null)
  const [stats, setStats] = useState<Stats | null>(null)
  const [failed, setFailed] = useState(false)
  useTitle(list ? `${t('stats.title')} · ${list.name}` : t('stats.title'))

  useEffect(() => {
    let live = true
    basketApi
      .stats(listId, new Date(year - 1, 0, 1).toISOString(), new Date(year + 1, 0, 1).toISOString())
      .then((answer) => live && (setStats(answer), setFailed(false)))
      .catch(() => live && setFailed(true))
    return () => {
      live = false
    }
  }, [listId, year])

  const all = useMemo(() => bought(stats?.purchases ?? []), [stats])
  const years = useMemo(() => {
    const first = stats?.first ? new Date(stats.first).getFullYear() : now.getFullYear()
    const out: number[] = []
    for (let y = now.getFullYear(); y >= Math.min(first, year); y--) out.push(y)
    return out
  }, [stats, now, year])

  const fmt = useMemo(() => new Intl.NumberFormat(locale), [locale])
  const monthName = (m: number, style: 'long' | 'short' = 'long') => new Intl.DateTimeFormat(locale, { month: style }).format(new Date(2000, m, 1))

  const header = (
    <div className="mb-4 flex flex-wrap items-center gap-2">
      {listId !== null && (
        <Link to={`/l/${listId}`} className="nb-ib" aria-label={t('stats.back')} title={t('stats.back')}>
          <ArrowLeft className="h-5 w-5" />
        </Link>
      )}
      {list && <ListMark icon={list.icon} color={list.color} size={22} />}
      <div className="min-w-0 flex-1">
        <h1 className="m-0 truncate text-[22px] font-extrabold tracking-tight">{t('stats.title')}</h1>
        <div className="truncate text-xs text-mist-500">{list ? list.name : t('stats.everyList')}</div>
      </div>
      {lists && lists.length > 1 && (
        <select
          className="nn-field h-10 w-auto max-w-[240px] pr-8 text-sm"
          aria-label={t('stats.which')}
          value={listId ?? ''}
          onChange={(event) => {
            setStats(null)
            navigate(event.target.value ? `/l/${event.target.value}/stats` : '/stats')
          }}
          data-testid="stats-which"
        >
          <option value="">{t('stats.allLists')}</option>
          {lists.map((one) => (
            <option key={one.id} value={one.id}>
              {one.name}
            </option>
          ))}
        </select>
      )}
    </div>
  )

  if (failed) {
    return (
      <Shell>
        {header}
        <p className="text-mist-500">{t('basket.error')}</p>
      </Shell>
    )
  }
  if (!stats) {
    return (
      <Shell>
        {header}
        <p className="text-mist-500">{t('stats.loading')}</p>
      </Shell>
    )
  }
  if (!stats.total) {
    return (
      <Shell>
        {header}
        <div className="nn-card flex flex-col items-center gap-2 px-6 py-12 text-center" data-testid="stats-empty">
          <BarChart3 className="h-10 w-10 text-mist-500" aria-hidden />
          <div className="text-lg font-bold">{t('stats.emptyTitle')}</div>
          <p className="m-0 max-w-[420px] text-sm text-mist-500">{t('stats.empty')}</p>
        </div>
      </Shell>
    )
  }

  const current = month === null ? inYear(all, year) : inMonth(all, year, month)
  const before = sameSpanBefore(all, year, month, now)
  const sum = totals(current)
  const prev = totals(before)
  const running = month === null ? year === now.getFullYear() : year === now.getFullYear() && month === now.getMonth()
  const spanStart = month === null ? new Date(year, 0, 1) : new Date(year, month, 1)
  const spanEnd = month === null ? new Date(year + 1, 0, 1) : new Date(year, month + 1, 1)
  const weeks = daysOf(spanStart, spanEnd, now) / 7
  const compareWith = month === null ? t('stats.vsYear', { year: year - 1 }) : t('stats.vsMonth', { month: monthName(month === 0 ? 11 : month - 1) })
  const ranked = things(current)
  const future = (m: number) => year === now.getFullYear() && m > now.getMonth()
  const inSpan = <T extends { when: Date }>(things: T[]) => (month === null ? inYear(things, year) : inMonth(things, year, month))
  const people = doings(current, inSpan(dated(stats.added ?? [])), inSpan(dated(stats.removed ?? [])))
  const shopping = people.filter((p) => p.bought > 0)
  const personName = (key: string) => {
    const person = stats.people[key]
    return person ? person.display_name || person.name : t('stats.former')
  }
  const personLead = (key: string) => {
    const person = stats.people[key]
    return person ? <Avatar accountId={person.id} name={person.display_name} stamp={person.avatar_at} size={22} /> : undefined
  }
  const byWeekday = shopping.length > 1 ? weekdaysBy(current, shopping.map((p) => p.key)) : null
  const departments = countBy(current, (p) => p.cat)
  const weekdays = perWeekday(current)
  const weekdayName = (d: number, style: 'long' | 'short' = 'short') => new Intl.DateTimeFormat(locale, { weekday: style }).format(new Date(2024, 0, 1 + d))

  return (
    <Shell>
      {header}

      {/* The span: one row of filters above everything it changes. */}
      <div className="sticky top-0 z-10 -mx-3 mb-4 flex flex-col gap-2 bg-[var(--bg)] px-3 py-2 md:-mx-6 md:px-6">
        <div className="nb-scroll flex gap-1.5 overflow-x-auto" role="group" aria-label={t('stats.year')}>
          {years.map((y) => (
            <button
              key={y}
              type="button"
              className="nb-chip shrink-0"
              aria-pressed={y === year}
              onClick={() => {
                setYear(y)
                setStats(null)
                if (month !== null && y === now.getFullYear() && month > now.getMonth()) setMonth(null)
              }}
            >
              {y}
            </button>
          ))}
        </div>
        <div className="nb-scroll flex gap-1.5 overflow-x-auto" role="group" aria-label={t('stats.month')}>
          <button type="button" className="nb-chip shrink-0" aria-pressed={month === null} onClick={() => setMonth(null)} data-testid="stats-whole-year">
            {t('stats.wholeYear')}
          </button>
          {Array.from({ length: 12 }, (_, m) => (
            <button key={m} type="button" className="nb-chip shrink-0" aria-pressed={month === m} disabled={future(m)} onClick={() => setMonth(m)}>
              {monthName(m, 'short')}
            </button>
          ))}
        </div>
      </div>

      {month === null && current.length > 0 && <YearReview year={year} running={running} list={current} before={inYear(all, year - 1)} now={now} monthName={monthName} weekdayName={weekdayName} />}

      <div className="mb-5 grid grid-cols-2 gap-2.5 md:grid-cols-4">
        <Tile label={t('stats.purchases')} value={fmt.format(sum.count)} delta={change(sum.count, prev.count)} compare={compareWith} />
        <Tile label={t('stats.things')} value={fmt.format(sum.things)} delta={change(sum.things, prev.things)} compare={compareWith} />
        <Tile label={t('stats.days')} value={fmt.format(sum.days)} delta={change(sum.days, prev.days)} compare={compareWith} />
        <Tile label={t('stats.perWeek')} value={new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(sum.count / Math.max(weeks, 1))} sub={running ? t('stats.soFar') : undefined} />
      </div>

      {current.length === 0 ? (
        <div className="nn-card px-6 py-10 text-center text-mist-500">{month === null ? t(listId === null ? 'stats.noneYearAll' : 'stats.noneYear', { year }) : t('stats.noneMonth', { month: monthName(month), year })}</div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {people.length > 0 && (
            <Card title={t('stats.whoDid')} wide>
              <People rows={people} name={personName} lead={personLead} />
            </Card>
          )}

          <Card title={month === null ? t('stats.perMonth') : t('stats.perDay')} wide>
            {month === null ? (
              <Columns
                values={perMonth(current)}
                labels={Array.from({ length: 12 }, (_, m) => monthName(m, 'short'))}
                titles={Array.from({ length: 12 }, (_, m) => `${monthName(m)} ${year}`)}
                unit={(n) => t('stats.purchasesCount', { count: n })}
                reference={avgReference(inYear(all, year - 1), t('stats.avgYear', { year: year - 1 }))}
                onPick={(m) => !future(m) && setMonth(m)}
                pickHint={t('stats.pickMonth')}
                testId="stats-months"
              />
            ) : (
              <Columns
                values={perDay(current, new Date(year, month + 1, 0).getDate())}
                labels={Array.from({ length: new Date(year, month + 1, 0).getDate() }, (_, d) => ([0, 4, 9, 14, 19, 24, 29].includes(d) ? String(d + 1) : ''))}
                titles={Array.from({ length: new Date(year, month + 1, 0).getDate() }, (_, d) => new Intl.DateTimeFormat(locale, { weekday: 'short', day: 'numeric', month: 'long' }).format(new Date(year, month, d + 1)))}
                unit={(n) => t('stats.purchasesCount', { count: n })}
                testId="stats-days"
              />
            )}
          </Card>

          <Card title={t('stats.top')} aside={ranked.length > TOP ? t('stats.ofThings', { count: ranked.length }) : undefined}>
            <TopThings ranked={ranked} />
          </Card>

          <div className="flex flex-col gap-4">
            <Card title={t('stats.departments')}>
              <Bars rows={departments.map((d) => ({ key: d.key, label: categoryName(d.key, lang), value: d.count }))} total={current.length} />
            </Card>
          </div>

          <Card title={t('stats.weekdays')}>
            <Columns
              values={weekdays}
              labels={weekdays.map((_, d) => weekdayName(d))}
              titles={weekdays.map((_, d) => weekdayName(d, 'long'))}
              unit={(n) => t('stats.purchasesCount', { count: n })}
              parts={byWeekday ?? undefined}
              short
              testId="stats-weekdays"
            />
            {byWeekday && (
              <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-mist-500" data-testid="stats-weekdays-legend">
                {shopping.map((p, i) => (
                  <span key={p.key} className="inline-flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-[3px]" style={{ background: PERSON_COLORS[i % PERSON_COLORS.length] }} aria-hidden />
                    {personName(p.key)}
                  </span>
                ))}
              </div>
            )}
          </Card>

          {shopping.length > 1 && (
            <Card title={t('stats.favourites')} wide>
              <div className="flex flex-col" data-testid="stats-favourites">
                {shopping.map((p, i) => (
                  <div key={p.key} className={'flex flex-wrap items-center gap-x-4 gap-y-1.5 py-2.5 ' + (i ? 'border-t border-ink-700' : '')}>
                    <span className="flex w-[150px] min-w-0 items-center gap-2 text-sm font-semibold">
                      {personLead(p.key)}
                      <span className="truncate">{personName(p.key)}</span>
                    </span>
                    {things(current.filter((one) => String(one.by ?? '') === p.key))
                      .slice(0, 3)
                      .map((thing) => (
                        <span key={thing.key} className="inline-flex items-center gap-1.5 text-[13px]">
                          <FoodIcon name={thing.sample.icon} size={22} />
                          {view(thing.sample, lang).label}
                          <span className="text-mist-500">{t('stats.times', { count: thing.count })}</span>
                        </span>
                      ))}
                  </div>
                ))}
              </div>
            </Card>
          )}
        </div>
      )}
    </Shell>
  )
}

function Shell({ children }: { children: ReactNode }) {
  return (
    <div className="nb mx-auto h-full w-full max-w-[1100px] overflow-y-auto px-3 pt-3 pb-10 md:px-6 md:pt-6" data-testid="stats-page">
      {children}
    </div>
  )
}

function avgReference(list: Bought[], label: string): { value: number; label: string } | undefined {
  if (!list.length) return undefined
  return { value: list.length / 12, label }
}

function Card({ title, aside, wide = false, children }: { title: string; aside?: string; wide?: boolean; children: ReactNode }) {
  return (
    <section className={'nn-card p-4 ' + (wide ? 'md:col-span-2' : '')}>
      <div className="mb-3 flex items-baseline gap-2">
        <h2 className="m-0 text-[15px] font-bold">{title}</h2>
        <span className="flex-1" />
        {aside && <span className="text-xs text-mist-500">{aside}</span>}
      </div>
      {children}
    </section>
  )
}

function Tile({ label, value, delta, compare, sub }: { label: string; value: string; delta?: number | null; compare?: string; sub?: string }) {
  const { t } = useTranslation()
  return (
    <div className="nn-card flex flex-col gap-0.5 px-3.5 py-3">
      <span className="text-xs font-semibold text-mist-500">{label}</span>
      <span className="text-[26px] leading-8 font-bold">{value}</span>
      {delta != null ? (
        <span className="text-xs text-mist-500">{t('stats.delta', { sign: delta > 0 ? '+' : delta < 0 ? '−' : '±', value: Math.abs(delta), compare })}</span>
      ) : (
        <span className="text-xs text-mist-500">{sub ?? ' '}</span>
      )}
    </div>
  )
}

/** Columns from one baseline, the highest named on its cap, every one in its tooltip; a dashed line for a reference. */
function Columns({ values, labels, titles, unit, reference, onPick, pickHint, parts, short = false, testId }: { values: number[]; labels: string[]; titles: string[]; unit: (n: number) => string; reference?: { value: number; label: string }; onPick?: (i: number) => void; pickHint?: string; parts?: number[][]; short?: boolean; testId?: string }) {
  const { t } = useTranslation()
  const locale = useLocale()
  const top = niceTop(Math.max(...values, reference?.value ?? 0))
  const most = values.indexOf(Math.max(...values))
  const height = short ? 120 : 170
  const ticks = [top, top / 2, 0]
  const fmt = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 })
  return (
    <div data-testid={testId}>
      <div className="nb-plot" style={{ height }}>
        {ticks.map((tick) => (
          <div key={tick} className="nb-grid" style={{ bottom: `${(tick / top) * 100}%` }}>
            <span>{fmt.format(tick)}</span>
          </div>
        ))}
        {reference && (
          <div className="nb-ref" style={{ bottom: `${(reference.value / top) * 100}%` }}>
            <span>
              {reference.label} {fmt.format(reference.value)}
            </span>
          </div>
        )}
        <div className="nb-cols">
          {values.map((value, i) => {
            const label = `${titles[i]}: ${unit(value)}`
            const body = (
              <>
                <span className="nb-tip" role="presentation">
                  <strong>{titles[i]}</strong>
                  <span>{unit(value)}</span>
                </span>
                {i === most && value > 0 && <span className="nb-cap" style={{ bottom: `calc(${(value / top) * 100}% + 4px)` }}>{fmt.format(value)}</span>}
                {parts ? (
                  <span className="nb-col nb-col-parts" style={{ height: `${(value / top) * 100}%` }}>
                    {parts.map((part, j) =>
                      part[i] ? <span key={j} style={{ flexGrow: part[i], background: PERSON_COLORS[j % PERSON_COLORS.length] }} /> : null,
                    )}
                  </span>
                ) : (
                  <span className="nb-col" style={{ height: `${(value / top) * 100}%` }} />
                )}
              </>
            )
            return onPick ? (
              <button key={i} type="button" className="nb-slot" style={{ minWidth: 0 }} aria-label={`${label}. ${pickHint ?? ''}`} onClick={() => onPick(i)}>
                {body}
              </button>
            ) : (
              <span key={i} className="nb-slot" tabIndex={0} aria-label={label}>
                {body}
              </span>
            )
          })}
        </div>
      </div>
      <div className="nb-axis">
        {labels.map((label, i) => (
          <span key={i}>{label}</span>
        ))}
      </div>
      <details className="mt-3 text-[13px]">
        <summary className="cursor-pointer text-mist-500">{t('stats.asTable')}</summary>
        <table className="nb-table mt-2">
          <tbody>
            {values.map((value, i) => (
              <tr key={i}>
                <th scope="row">{titles[i]}</th>
                <td>{fmt.format(value)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  )
}

/** Who did what in the span: put on, bought, taken off without buying, and the share of what was bought. */
function People({ rows, name, lead }: { rows: { key: string; added: number; bought: number; removed: number }[]; name: (key: string) => string; lead: (key: string) => ReactNode }) {
  const { t } = useTranslation()
  const locale = useLocale()
  const fmt = new Intl.NumberFormat(locale)
  const pct = new Intl.NumberFormat(locale, { style: 'percent' })
  const all = rows.reduce((sum, row) => sum + row.bought, 0)
  const sum = (field: 'added' | 'bought' | 'removed') => rows.reduce((total, row) => total + row[field], 0)
  return (
    <div className="overflow-x-auto">
      <table className="nb-people" data-testid="stats-people">
        <thead>
          <tr>
            <th scope="col" style={{ width: '30%' }}>{t('stats.person')}</th>
            <th scope="col" className="nb-num" style={{ width: '14%' }}>{t('stats.putOn')}</th>
            <th scope="col" className="nb-num" style={{ width: '14%' }}>{t('stats.bought')}</th>
            <th scope="col" className="nb-num" style={{ width: '14%' }}>{t('stats.takenOff')}</th>
            <th scope="col" style={{ width: '28%' }}>{t('stats.shareOf')}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={row.key}>
              <th scope="row">
                <span className="flex items-center gap-2">
                  {lead(row.key)}
                  <span className="truncate">{name(row.key)}</span>
                </span>
              </th>
              <td className="nb-num">{fmt.format(row.added)}</td>
              <td className="nb-num font-bold">{fmt.format(row.bought)}</td>
              <td className="nb-num">{fmt.format(row.removed)}</td>
              <td>
                <span className="flex items-center gap-2">
                  <span className="h-2 min-w-0 flex-1 rounded bg-ink-800">
                    <span className="block h-2 rounded" style={{ width: `${all ? (row.bought / all) * 100 : 0}%`, background: PERSON_COLORS[i % PERSON_COLORS.length] }} />
                  </span>
                  <span className="w-11 text-right text-xs text-mist-500">{pct.format(all ? row.bought / all : 0)}</span>
                </span>
              </td>
            </tr>
          ))}
        </tbody>
        {rows.length > 1 && (
          <tfoot>
            <tr>
              <th scope="row">{t('stats.together')}</th>
              <td className="nb-num">{fmt.format(sum('added'))}</td>
              <td className="nb-num font-bold">{fmt.format(sum('bought'))}</td>
              <td className="nb-num">{fmt.format(sum('removed'))}</td>
              <td>
                <br />
              </td>
            </tr>
          </tfoot>
        )}
      </table>
      <p className="m-0 mt-2 text-xs text-mist-500">{t('stats.whoDidHint')}</p>
    </div>
  )
}

/** A ranking: a bar per row from one baseline, its number at the tip. */
function Bars({ rows, total }: { rows: { key: string; lead?: ReactNode; label: string; sub?: string; value: number }[]; total: number }) {
  const locale = useLocale()
  const fmt = new Intl.NumberFormat(locale)
  const pct = new Intl.NumberFormat(locale, { style: 'percent' })
  const max = Math.max(...rows.map((row) => row.value), 1)
  return (
    <ol className="m-0 flex list-none flex-col gap-2.5 p-0">
      {rows.map((row) => (
        <li key={row.key} className="flex items-center gap-2.5" title={`${row.label}: ${fmt.format(row.value)} (${pct.format(row.value / Math.max(total, 1))})`}>
          {row.lead}
          <div className="min-w-0 flex-1">
            <div className="flex items-baseline gap-2 text-[13px]">
              <span className="truncate font-semibold">{row.label}</span>
              {row.sub && <span className="truncate text-xs text-mist-500">{row.sub}</span>}
            </div>
            <div className="mt-1 flex items-center gap-2">
              <span className="nb-bar" style={{ width: `calc(${(row.value / max) * 100}% - 44px)` }} />
              <span className="text-xs font-semibold tabular-nums">{fmt.format(row.value)}</span>
            </div>
          </div>
        </li>
      ))}
    </ol>
  )
}

function TopThings({ ranked }: { ranked: Thing[] }) {
  const { t } = useTranslation()
  const lang = useLang()
  const [all, setAll] = useState(false)
  const shown = all ? ranked : ranked.slice(0, TOP)
  return (
    <>
      <Bars
        rows={shown.map((thing) => {
          const v = view(thing.sample, lang)
          return {
            key: thing.key,
            lead: <FoodIcon name={thing.sample.icon} size={30} />,
            label: v.label,
            sub: [v.sub, thing.amount ? t('stats.amount', { amount: amountText(thing.amount, lang) }) : ''].filter(Boolean).join(' · '),
            value: thing.count,
          }
        })}
        total={ranked.reduce((sum, thing) => sum + thing.count, 0)}
      />
      {ranked.length > TOP && (
        <button type="button" className="mt-3 border-0 bg-transparent p-0 text-[13px] font-semibold text-accent-400 hover:underline" onClick={() => setAll(!all)}>
          {all ? t('stats.fewer') : t('stats.all', { count: ranked.length })}
        </button>
      )}
    </>
  )
}

/** The year at a glance: the number of the year, the favourite, the strongest month and what else stood out. */
function YearReview({ year, running, list, before, now, monthName, weekdayName }: { year: number; running: boolean; list: Bought[]; before: Bought[]; now: Date; monthName: (m: number) => string; weekdayName: (d: number, style?: 'long' | 'short') => string }) {
  const { t } = useTranslation()
  const lang = useLang()
  const locale = useLocale()
  const r = useMemo(() => review(year, list, before, now), [year, list, before, now])
  const fmt = new Intl.NumberFormat(locale)
  const date = (when: Date) => new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'long' }).format(when)
  const name = (thing: Thing) => view(thing.sample, lang).label
  return (
    <section className="nb-review mb-5" data-testid="stats-review">
      <div className="mb-1 flex items-center gap-2 text-xs font-bold tracking-wider text-[var(--act)] uppercase">
        <Sparkles className="h-4 w-4" aria-hidden />
        {running ? t('stats.reviewRunning', { year }) : t('stats.review', { year })}
      </div>
      <div className="flex flex-wrap items-end gap-x-6 gap-y-1">
        <div>
          <div className="text-[56px] leading-[60px] font-bold tracking-tight">{fmt.format(r.totals.count)}</div>
          <div className="text-sm text-mist-500">{t('stats.heroSub', { count: r.totals.count, days: r.totals.days, things: r.totals.things })}</div>
        </div>
      </div>
      <div className="mt-4 grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
        {r.top && (
          <Highlight icon={<Crown className="h-4 w-4" aria-hidden />} title={t('stats.hlTop')}>
            <div className="flex items-center gap-3">
              <FoodIcon name={r.top.sample.icon} size={44} />
              <div className="min-w-0">
                <div className="truncate text-lg font-bold">{name(r.top)}</div>
                <div className="text-[13px] text-mist-500">
                  {t('stats.times', { count: r.top.count })}
                  {r.every ? ' · ' + t('stats.every', { count: r.every }) : ''}
                  {r.top.amount ? ' · ' + t('stats.amount', { amount: amountText(r.top.amount, lang) }) : ''}
                </div>
              </div>
            </div>
          </Highlight>
        )}
        {r.bestMonth && (
          <Highlight icon={<Trophy className="h-4 w-4" aria-hidden />} title={t('stats.hlMonth')}>
            <div className="text-lg font-bold">{monthName(r.bestMonth.month)}</div>
            <div className="text-[13px] text-mist-500">{t('stats.purchasesCount', { count: r.bestMonth.count })}</div>
          </Highlight>
        )}
        {r.bestWeekday && (
          <Highlight icon={<CalendarDays className="h-4 w-4" aria-hidden />} title={t('stats.hlWeekday')}>
            <div className="text-lg font-bold">{weekdayName(r.bestWeekday.day, 'long')}</div>
            <div className="text-[13px] text-mist-500">{t('stats.share', { value: Math.round((r.bestWeekday.count / Math.max(r.totals.count, 1)) * 100) })}</div>
          </Highlight>
        )}
        {r.recordDay && (
          <Highlight icon={<Flame className="h-4 w-4" aria-hidden />} title={t('stats.hlRecord')}>
            <div className="text-lg font-bold">{date(r.recordDay.date)}</div>
            <div className="text-[13px] text-mist-500">{t('stats.thingsAtOnce', { count: r.recordDay.count })}</div>
          </Highlight>
        )}
        {r.loyal && (
          <Highlight icon={<HeartHandshake className="h-4 w-4" aria-hidden />} title={t('stats.hlLoyal')}>
            <div className="flex items-center gap-3">
              <FoodIcon name={r.loyal.sample.icon} size={36} />
              <div className="min-w-0">
                <div className="truncate text-lg font-bold">{name(r.loyal)}</div>
                <div className="text-[13px] text-mist-500">{t('stats.inMonths', { count: r.loyal.months })}</div>
              </div>
            </div>
          </Highlight>
        )}
        {r.newcomers.length > 0 && (
          <Highlight icon={<Sparkles className="h-4 w-4" aria-hidden />} title={t('stats.hlNew', { year: year - 1 })}>
            <div className="flex flex-wrap gap-x-3 gap-y-1.5">
              {r.newcomers.map((thing) => (
                <span key={thing.key} className="flex items-center gap-1.5 text-[14px] font-semibold">
                  <FoodIcon name={thing.sample.icon} size={24} />
                  {name(thing)}
                  <span className="text-xs font-normal text-mist-500">{t('stats.times', { count: thing.count })}</span>
                </span>
              ))}
            </div>
          </Highlight>
        )}
        {r.pause && r.pause.days >= 7 && (
          <Highlight icon={<PauseCircle className="h-4 w-4" aria-hidden />} title={t('stats.hlPause')}>
            <div className="text-lg font-bold">{t('stats.daysCount', { count: r.pause.days })}</div>
            <div className="text-[13px] text-mist-500">{t('stats.pauseFrom', { date: date(r.pause.from) })}</div>
          </Highlight>
        )}
      </div>
    </section>
  )
}

function Highlight({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <div className="rounded-[14px] border border-[var(--ln)] bg-[var(--sf)] px-3.5 py-3">
      <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-mist-500">
        <span className="text-[var(--act)]">{icon}</span>
        {title}
      </div>
      {children}
    </div>
  )
}
