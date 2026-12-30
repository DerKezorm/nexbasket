/**
 * The list as rows instead of tiles: every entry with who put it on and since when, ticked off by its box; with the
 * mouse over a row (or the focus in it) edit and delete take the place of "since when", the right mouse button opens
 * the entry's menu (`EntryMenu`). Below it
 * the history of the list, what was bought and what was taken off, by whom and when, and how long it had stood on
 * the list.
 */
import { Check, ChevronRight, History as HistoryIcon, PenLine, Plus, ShoppingBag, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { MenuAnchor } from '../components/Menu'
import type { Entry, ListFull, Removal } from './api'
import { view } from './engine'
import { AddedBy, FoodIcon } from './ui'
import { amountText, useLang, useLocale, when } from './util'

const MINUTE = 60_000
const HISTORY = 20

/** A duration as the texts say it: minutes, hours or days, `since…` (still there) or `stood…` (gone). */
function lasted(from: string, kind: 'since' | 'stood', to?: string): { key: string; count: number } {
  const ms = (to ? new Date(to).getTime() : Date.now()) - new Date(from).getTime()
  const minutes = Math.max(1, Math.round(ms / MINUTE))
  if (minutes < 60) return { key: `basket.${kind}Minutes`, count: minutes }
  const hours = Math.round(minutes / 60)
  if (hours < 24) return { key: `basket.${kind}Hours`, count: hours }
  return { key: `basket.${kind}Days`, count: Math.round(hours / 24) }
}

function useNames(list: ListFull) {
  const { t } = useTranslation()
  return (id: number | null) => (id == null ? t('basket.someone') : (list.members.find((m) => m.id === id)?.display_name ?? t('stats.former')))
}

export function EntryRows({ entries, list, canEdit, onBought, onOpen, onRemove, onMenu }: { entries: Entry[]; list: ListFull; canEdit: boolean; onBought: (entry: Entry) => void; onOpen: (entry: Entry) => void; onRemove?: (entry: Entry) => void; onMenu?: (entry: Entry, anchor: MenuAnchor) => void }) {
  const { t } = useTranslation()
  const lang = useLang()
  const locale = useLocale()
  const name = useNames(list)
  return (
    <div className="nb-rows">
      {entries.map((entry) => {
        const v = view(entry, lang)
        const amount = amountText(entry, lang)
        const stay = lasted(entry.added_at, 'since')
        return (
          <div
            key={entry.id}
            className="nb-lrow"
            data-testid="row"
            onContextMenu={
              onMenu &&
              ((event) => {
                event.preventDefault()
                onMenu(entry, { x: event.clientX, y: event.clientY })
              })
            }
            onKeyDown={
              onMenu &&
              ((event) => {
                if (event.key === 'ContextMenu' || (event.shiftKey && event.key === 'F10')) {
                  event.preventDefault()
                  onMenu(entry, event.currentTarget)
                }
              })
            }
          >
            {canEdit && (
              <button type="button" className="nb-check" aria-label={t('basket.markBought', { name: v.label })} title={t('basket.markBought', { name: v.label })} onClick={() => onBought(entry)} data-testid="row-check">
                <Check className="h-4 w-4" strokeWidth={3} aria-hidden />
              </button>
            )}
            <button type="button" className="nb-lrow-main" onClick={() => onOpen(entry)}>
              <AddedBy member={list.members.length > 1 ? list.members.find((m) => m.id === entry.added_by) : undefined} size={34}>
                <FoodIcon name={entry.icon} size={34} />
              </AddedBy>
              <span className="min-w-0 flex-1">
                <span className="flex items-baseline gap-2">
                  <span className="truncate font-semibold">{v.label}</span>
                  {amount && <span className="shrink-0 text-[13px] font-semibold text-[var(--act)]">{amount}</span>}
                  {v.sub && <span className="truncate text-xs text-mist-500">{v.sub}</span>}
                </span>
                <span className="block truncate text-xs text-mist-500" title={new Date(entry.added_at).toLocaleString(locale)}>
                  {t('basket.addedBy', { name: name(entry.added_by), when: when(entry.added_at) })}
                  {entry.store ? ` · @${entry.store}` : ''}
                </span>
                {entry.comment && <span className="block truncate text-xs text-[var(--act)]">{entry.comment}</span>}
              </span>
              <span className={'shrink-0 text-right text-[11px] text-mist-500 ' + (canEdit && onRemove ? 'nb-since min-w-[76px]' : '')}>{t(stay.key, { count: stay.count })}</span>
            </button>
            {canEdit && onRemove && (
              <span className="nb-row-tools">
                <button type="button" className="nb-row-tool" aria-label={t('entryMenu.editName', { name: v.label })} title={t('entryMenu.edit')} onClick={() => onOpen(entry)} data-testid="row-edit">
                  <PenLine className="h-4 w-4" aria-hidden />
                </button>
                <button type="button" className="nb-row-tool nb-row-tool-bad" aria-label={t('entryMenu.removeName', { name: v.label })} title={t('entryMenu.remove')} onClick={() => onRemove(entry)} data-testid="row-remove">
                  <Trash2 className="h-4 w-4" aria-hidden />
                </button>
              </span>
            )}
          </div>
        )
      })}
    </div>
  )
}

type Gone = { key: string; at: string; by: number | null; addedAt: string; addedBy: number | null; bought: boolean; thing: Entry | Removal }

/** Folded (on a phone) it is one line with the latest change until opened. */
export function History({ list, canEdit, folded = false, onClear, onAgain }: { list: ListFull; canEdit: boolean; folded?: boolean; onClear?: () => void; onAgain: (thing: Entry | Removal) => void }) {
  const { t } = useTranslation()
  const lang = useLang()
  const locale = useLocale()
  const name = useNames(list)
  const [all, setAll] = useState(false)
  const [opened, setOpened] = useState(false)
  const rows: Gone[] = [
    ...list.recent.map((e) => ({ key: 'b' + e.id, at: e.done_at ?? e.updated_at, by: e.done_by, addedAt: e.added_at, addedBy: e.added_by, bought: true, thing: e })),
    ...list.removed.map((r) => ({ key: 'r' + r.id, at: r.removed_at, by: r.removed_by, addedAt: r.added_at, addedBy: r.added_by, bought: false, thing: r })),
  ].sort((a, b) => b.at.localeCompare(a.at))
  if (!rows.length) return null
  const shown = all ? rows : rows.slice(0, HISTORY)
  if (folded && !opened) {
    const last = rows[0]
    return (
      <button type="button" className="nb-row nb-fold" onClick={() => setOpened(true)} aria-expanded={false} data-testid="history-open">
        <HistoryIcon className="h-[18px] w-[18px] shrink-0 text-mist-500" aria-hidden />
        <span className="min-w-0 flex-1 truncate">
          <span className="font-semibold">{t('basket.history')}</span>
          <span className="text-mist-500">
            {' · '}
            {view(last.thing, lang).label}, {t(last.bought ? 'basket.boughtBy' : 'basket.removedBy', { name: name(last.by), when: when(last.at) })}
          </span>
        </span>
        <ChevronRight className="h-4 w-4 shrink-0 text-mist-500" aria-hidden />
      </button>
    )
  }
  return (
    <section data-testid="history">
      <div className="mx-1 mt-[18px] mb-2 flex items-baseline gap-2">
        <h2 className="nb-sec">{t('basket.history')}</h2>
        <span className="flex-1 text-xs text-mist-500">{t('basket.historyHint')}</span>
        {onClear && list.recent.length > 0 && (
          <button type="button" className="nb-chip" style={{ height: 26, fontSize: 12, color: 'var(--mu)' }} onClick={onClear} data-testid="history-clear">
            {t('basket.clearRecent')}
          </button>
        )}
      </div>
      <div className="nb-rows">
        {shown.map((row) => {
          const v = view(row.thing, lang)
          const stood = lasted(row.addedAt, 'stood', row.at)
          return (
            <div key={row.key} className="nb-lrow" data-gone>
              <span className={'nb-check ' + (row.bought ? 'nb-check-done' : 'nb-check-gone')} aria-hidden>
                {row.bought ? <ShoppingBag className="h-3.5 w-3.5" /> : <Trash2 className="h-3.5 w-3.5" />}
              </span>
              <div className="nb-lrow-main" style={{ cursor: 'default' }}>
                <FoodIcon name={row.thing.icon} size={30} dim />
                <span className="min-w-0 flex-1">
                  <span className="flex items-baseline gap-2">
                    <span className={'truncate font-semibold ' + (row.bought ? '' : 'line-through decoration-1')}>{v.label}</span>
                    {amountText(row.thing, lang) && <span className="shrink-0 text-xs text-mist-500">{amountText(row.thing, lang)}</span>}
                  </span>
                  <span className="block truncate text-xs text-mist-500" title={new Date(row.at).toLocaleString(locale)}>
                    {t(row.bought ? 'basket.boughtBy' : 'basket.removedBy', { name: name(row.by), when: when(row.at) })} · {t(stood.key, { count: stood.count })}
                  </span>
                  <span className="block truncate text-[11px] text-mist-500" title={new Date(row.addedAt).toLocaleString(locale)}>
                    {t('basket.addedBy', { name: name(row.addedBy), when: when(row.addedAt) })}
                  </span>
                </span>
              </div>
              {canEdit && (
                <button type="button" className="nb-ib" style={{ width: 36, height: 36, color: 'var(--mu)' }} aria-label={t('basket.addAgain', { name: v.label })} title={t('basket.addAgain', { name: v.label })} onClick={() => onAgain(row.thing)}>
                  <Plus className="h-4 w-4" />
                </button>
              )}
            </div>
          )
        })}
      </div>
      {rows.length > HISTORY && (
        <button type="button" className="mt-2 ml-1 border-0 bg-transparent p-0 text-[13px] font-semibold text-accent-400 hover:underline" onClick={() => setAll(!all)}>
          {all ? t('stats.fewer') : t('stats.all', { count: rows.length })}
        </button>
      )}
    </section>
  )
}
