/**
 * The details of an entry (hold a tile): name, icon, kind, quantity and unit, a note ("nur bei Lidl"), the store,
 * who added it and when; bought or remove. "Icon ändern" gives the entry another item, and the server learns the
 * word for every list.
 */
import { Check, Minus, Plus, Star, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { Dialog } from '../components/Dialog'
import { basketApi, reloadLearned, type Entry, type EntryChange, type ListFull } from './api'
import { categoryName, ITEMS, item, norm, unitLabel, view } from './engine'
import { favoriteOf, scoped, toggleFavorite, useFavorites } from './favorites'
import { FoodIcon } from './ui'
import { decimalMark, useLang, useLocale, when } from './util'

const UNITS = ['', 'g', 'kg', 'ml', 'l', 'pack', 'can', 'bottle']
const STORES = ['Lidl', 'Aldi', 'Rewe', 'Edeka', 'Kaufland', 'dm']

/** `focus`: the field the entry's menu asked for ("Menge ändern", "Notiz"). */
export function EntrySheet({ entry, list, canEdit, focus, onPatch, onBought, onRemove, onClose, onChanged }: { entry: Entry; list: ListFull; canEdit: boolean; focus?: 'qty' | 'note'; onPatch: (change: EntryChange) => void; onBought: () => void; onRemove: () => void; onClose: () => void; onChanged?: () => void }) {
  const { t } = useTranslation()
  const lang = useLang()
  const locale = useLocale()
  const v = view(entry, lang)
  const it = entry.item ? item(entry.item) : null
  const [picking, setPicking] = useState(!entry.item)
  useFavorites()
  const mine = scoped(entry, list.id)
  const starred = !!favoriteOf(mine)
  const thing = !entry.item && list.items.some((x) => x.name.toLowerCase() === entry.label.toLowerCase())
  const [learnedNote, setLearnedNote] = useState('')
  const [name, setName] = useState(v.label)
  const [comment, setComment] = useState(entry.comment)
  const [ownStore, setOwnStore] = useState('')
  useEffect(() => setComment(entry.comment), [entry.comment])
  const more = useRef<HTMLButtonElement>(null)
  const note = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    if (!canEdit || !focus) return
    // After the dialog put its own focus on its first field.
    const timer = window.setTimeout(() => {
      const field = focus === 'qty' ? more.current : note.current
      field?.focus()
      field?.scrollIntoView({ block: 'center' })
    }, 60)
    return () => window.clearTimeout(timer)
  }, [focus, canEdit])

  const stores = useMemo(() => {
    const seen = new Set(STORES)
    for (const e of [...list.entries, ...list.recent]) if (e.store) seen.add(e.store)
    if (entry.store) seen.add(entry.store)
    return [...seen]
  }, [list, entry.store])
  const by = list.members.find((m) => m.id === entry.added_by)?.display_name ?? t('basket.someone')
  const step = entry.unit === 'g' || entry.unit === 'ml' ? 100 : 1

  const saveName = () => {
    const clean = name.trim()
    if (clean && clean !== v.label) onPatch({ label: clean, own_label: true })
  }

  const pickIcon = (id: string) => {
    const target = item(id)
    const word = norm(v.label)
    onPatch({ item: target.id, icon: target.icon, cat: target.cat, variant: '', own_label: true, label: v.label })
    setPicking(false)
    if (word) {
      void basketApi.learn(word, target.id, '', target.icon, target.cat).then(() => reloadLearned())
      setLearnedNote(t('basket.picked', { word: v.label, item: target[lang] }))
    }
  }

  return (
    <Dialog title={v.label} onClose={onClose} lead={<FoodIcon name={entry.icon} size={28} />}>
      <div className="nb flex flex-col gap-4">
        <div className="flex items-center gap-3">
          <FoodIcon name={entry.icon} size={56} />
          <div className="min-w-0 flex-1">
            {canEdit ? (
              <input className="nn-field" aria-label={t('basket.name')} value={name} onChange={(event) => setName(event.target.value)} onBlur={saveName} onKeyDown={(event) => {
                  if (event.key === 'Enter') event.currentTarget.blur()
                }} maxLength={120} />
            ) : (
              <div className="truncate text-lg font-bold text-mist-100">{v.label}</div>
            )}
            <div className="mt-1 truncate text-xs text-mist-500">
              {[it ? it[lang] : '', categoryName(entry.cat, lang)].filter(Boolean).join(' · ')}
            </div>
          </div>
          <button
            type="button"
            className="nb-chip px-2.5"
            aria-pressed={starred}
            aria-label={starred ? t('basket.unfavorite') : t('basket.favorite')}
            title={starred ? t('basket.unfavorite') : t('basket.favorite')}
            onClick={() => void toggleFavorite(mine)}
            data-testid="sheet-favorite"
          >
            <Star className={'h-4 w-4 ' + (starred ? 'fill-current text-accent-400' : '')} aria-hidden />
          </button>
          {canEdit && (
            <button type="button" className="nb-chip" aria-pressed={picking} onClick={() => setPicking(!picking)}>
              {t('basket.changeIcon')}
            </button>
          )}
        </div>

        {canEdit && !entry.item && !thing && (
          <button
            type="button"
            className="nb-chip self-start"
            onClick={() => void basketApi.addItem(list.id, { name: entry.label, icon: entry.icon, cat: entry.cat }).then(() => onChanged?.(), () => undefined)}
            data-testid="sheet-keep-item"
          >
            <Plus className="h-4 w-4" aria-hidden /> {t('basket.keepAsItem')}
          </button>
        )}
        {thing && <div className="text-[13px] text-mist-500">{t('basket.isItem')}</div>}

        {learnedNote && <div className="rounded-[9px] bg-accent-wash px-3 py-2 text-[13px] text-accent-400">{learnedNote}</div>}

        {picking && canEdit && (
          <div className="grid grid-cols-[repeat(auto-fill,minmax(64px,1fr))] gap-1.5" data-testid="icon-picker">
            {ITEMS.map((target) => (
              <button key={target.id} type="button" className="nb-chip flex h-[72px] flex-col items-center justify-center gap-0.5 px-1" aria-pressed={target.id === entry.item} onClick={() => pickIcon(target.id)}>
                <FoodIcon name={target.icon} size={34} />
                <span className="max-w-full truncate text-[10px]">{target[lang]}</span>
              </button>
            ))}
          </div>
        )}

        {it && it.v.length > 0 && (
          <div>
            <div className="mb-1.5 text-[13px] font-semibold text-mist-500">{t('basket.variant')}</div>
            <div className="flex flex-wrap gap-1.5">
              {it.v.map((vv) => (
                <button
                  key={vv.de}
                  type="button"
                  className="nb-chip"
                  disabled={!canEdit}
                  aria-pressed={entry.variant === vv.de}
                  onClick={() => onPatch(entry.variant === vv.de ? { variant: '', icon: it.icon } : { variant: vv.de, icon: vv.icon || it.icon, own_label: false, label: vv.a ? it.de : vv.de })}
                >
                  {vv[lang]}
                </button>
              ))}
            </div>
          </div>
        )}

        <div>
          <div className="mb-1.5 text-[13px] font-semibold text-mist-500">{t('basket.qty')}</div>
          <div className="flex flex-wrap items-center gap-1.5">
            <button type="button" className="nb-chip w-11 px-0" aria-label="−" disabled={!canEdit} onClick={() => onPatch(entry.qty && entry.qty > step ? { qty: entry.qty - step } : { clear_qty: true })}>
              <Minus className="mx-auto h-4 w-4" />
            </button>
            <span className="min-w-10 text-center text-lg font-bold tabular-nums text-mist-100">{String(entry.qty ?? 1).replace('.', decimalMark(locale))}</span>
            <button ref={more} type="button" className="nb-chip w-11 px-0" aria-label="+" disabled={!canEdit} onClick={() => onPatch({ qty: (entry.qty || (step === 1 ? 1 : 0)) + step })}>
              <Plus className="mx-auto h-4 w-4" />
            </button>
            <span className="w-2" />
            {UNITS.map((unit) => (
              <button key={unit || 'pc'} type="button" className="nb-chip" disabled={!canEdit} aria-pressed={(entry.unit || '') === unit} onClick={() => onPatch({ unit })}>
                {unit ? unitLabel(unit, lang) : unitLabel('pc', lang)}
              </button>
            ))}
          </div>
        </div>

        <div>
          <label className="mb-1.5 block text-[13px] font-semibold text-mist-500" htmlFor="nb-note">
            {t('basket.note')}
          </label>
          <textarea
            id="nb-note"
            ref={note}
            className="nn-field h-auto min-h-[72px] py-2"
            value={comment}
            disabled={!canEdit}
            placeholder={t('basket.notePh')}
            maxLength={500}
            onChange={(event) => setComment(event.target.value)}
            onBlur={() => comment !== entry.comment && onPatch({ comment })}
          />
        </div>

        <div>
          <div className="mb-1.5 text-[13px] font-semibold text-mist-500">{t('basket.store')}</div>
          <div className="flex flex-wrap gap-1.5">
            <button type="button" className="nb-chip" disabled={!canEdit} aria-pressed={!entry.store} onClick={() => onPatch({ store: '' })}>
              {t('basket.any')}
            </button>
            {stores.map((store) => (
              <button key={store} type="button" className="nb-chip" disabled={!canEdit} aria-pressed={entry.store === store} onClick={() => onPatch({ store })}>
                {store}
              </button>
            ))}
            {canEdit && (
              <input
                className="nn-field h-[34px] w-32 text-[13px]"
                value={ownStore}
                placeholder={t('basket.storePh')}
                maxLength={40}
                onChange={(event) => setOwnStore(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && ownStore.trim()) {
                    onPatch({ store: ownStore.trim() })
                    setOwnStore('')
                  }
                }}
              />
            )}
          </div>
        </div>

        <div className="text-xs text-mist-500">{t('basket.by', { name: by, when: when(entry.added_at) })}</div>

        {canEdit && (
          <div className="flex gap-2">
            <button type="button" className="nn-btn nn-btn-danger" onClick={onRemove}>
              <Trash2 className="h-4 w-4" aria-hidden /> {t('basket.remove')}
            </button>
            <span className="flex-1" />
            <button type="button" className="nn-btn nn-btn-accent" onClick={onBought} data-testid="sheet-bought">
              <Check className="h-4 w-4" aria-hidden /> {t('basket.boughtBtn')}
            </button>
          </div>
        )}
      </div>
    </Dialog>
  )
}
