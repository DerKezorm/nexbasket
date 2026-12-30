/**
 * One list. In the middle what is on it, the departments side by side, and its history below; adding has a place of
 * its own: on a wide screen a column on the right, on a phone a sheet from below, opened by the field or "+". There
 * the field "Was brauchst du?" with suggestions, the bar after adding and the quick selection. Tap a tile = bought,
 * hold it = details, right click (or the context menu key) = the entry's menu (`EntryMenu`); rows show edit and delete
 * under the mouse.
 */
import { BarChart3, ChevronLeft, LayoutGrid, List, CornerDownLeft, MessageSquare, Minus, MoreHorizontal, Pencil, Plus, Search, Send, UserPlus, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type CSSProperties, type KeyboardEvent, type PointerEvent as ReactPointerEvent } from 'react'
import { flushSync } from 'react-dom'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { ApiError } from '../api/client'
import { useTitle } from '../lib/title'
import { useAuth } from '../state/auth'
import { useShareTexts } from '../vendor/nexteilen'
import { basketApi, newId, useLearned, useLive, type Entry, type EntryChange, type ListFull } from './api'
import { CATEGORIES, freeDraft, item, norm, suggest, thingDraft, unitLabel, variantDraft, view, type Draft } from './engine'
import { EntryMenu, type SheetFocus } from './EntryMenu'
import { EntrySheet } from './EntrySheet'
import { ListDialog } from './ListDialog'
import { useListMenu } from './ListMenu'
import { reloadLists, useLists } from './store'
import type { MenuAnchor } from '../components/Menu'
import { EntryRows, History } from './EntryRows'
import { QuickPick } from './QuickPick'
import { ShareList } from './Share'
import { AddedBy, FoodIcon, ListMark, People, Section } from './ui'
import { amountText, decimalMark, useLang, useLocale } from './util'

const HOLD_MS = 450
const STRIP_MS = 9000
const UNDO_MS = 6000

type Strip = { id: string; dup: boolean }

/** Tiles or rows, as this browser chose last. */
const LAYOUT_KEY = 'nexbasket.layout'

/** From this width adding gets its own column beside the list; below it opens as a sheet. */
const WIDE = '(min-width: 1024px)'
const wideNow = () => typeof window.matchMedia === 'function' && window.matchMedia(WIDE).matches
const onWide = (change: () => void) => {
  if (typeof window.matchMedia !== 'function') return () => undefined
  const query = window.matchMedia(WIDE)
  query.addEventListener('change', change)
  return () => query.removeEventListener('change', change)
}

export function ListPage() {
  const { t } = useTranslation()
  const { terms } = useShareTexts()
  const lang = useLang()
  const navigate = useNavigate()
  const { me } = useAuth()
  const listId = Number(useParams().listId)
  const { map: learned } = useLearned()
  const [data, setData] = useState<ListFull | null>(null)
  const [missing, setMissing] = useState(false)
  const [q, setQ] = useState('')
  const wide = useSyncExternalStore(onWide, wideNow, () => false)
  const [adding, setAdding] = useState(false)
  const [strip, setStrip] = useState<Strip | null>(null)
  const [undo, setUndo] = useState<Entry | null>(null)
  const [sheet, setSheet] = useState<string | null>(null)
  const [sheetFocus, setSheetFocus] = useState<SheetFocus | undefined>(undefined)
  const [entryMenu, setEntryMenu] = useState<{ id: string; anchor: MenuAnchor } | null>(null)
  const allLists = useLists()
  const [layout, setLayout] = useState<'tiles' | 'list'>(() => (localStorage.getItem(LAYOUT_KEY) === 'list' ? 'list' : 'tiles'))
  const switchLayout = () => {
    const next = layout === 'tiles' ? 'list' : 'tiles'
    localStorage.setItem(LAYOUT_KEY, next)
    setLayout(next)
  }
  const [sharing, setSharing] = useState(false)
  const menu = useListMenu()
  const [editing, setEditing] = useState(false)
  const [failed, setFailed] = useState(false)
  const firstSeen = useRef<string | null | undefined>(undefined)
  const stripTimer = useRef<number>(0)
  const undoTimer = useRef<number>(0)
  const input = useRef<HTMLInputElement>(null)
  useTitle(data?.name ?? t('basket.lists'))

  const load = useCallback(() => {
    basketApi
      .list(listId)
      .then((full) => {
        if (firstSeen.current === undefined) firstSeen.current = full.seen_at
        setData(full)
        setMissing(false)
      })
      .catch((error) => {
        if (error instanceof ApiError && error.status === 404) setMissing(true)
      })
  }, [listId])

  useEffect(() => {
    firstSeen.current = undefined
    load()
    void basketApi.seen(listId).catch(() => undefined)
    return () => {
      void basketApi.seen(listId).catch(() => undefined)
    }
  }, [listId, load])

  // Changes of others arrive at once; a list deleted by its owner sends everybody home.
  const reloadSoon = useRef<number>(0)
  useLive((event) => {
    if (event.list !== listId) return
    if (event.kind === 'gone') {
      navigate('/', { replace: true })
      return
    }
    window.clearTimeout(reloadSoon.current)
    reloadSoon.current = window.setTimeout(load, event.origin === 'self' ? 400 : 60)
  })

  useEffect(() => () => {
    window.clearTimeout(stripTimer.current)
    window.clearTimeout(undoTimer.current)
  }, [])

  const canEdit = data?.role !== 'view'
  const showStrip = (next: Strip | null) => {
    window.clearTimeout(stripTimer.current)
    setStrip(next)
    if (next) stripTimer.current = window.setTimeout(() => setStrip(null), STRIP_MS)
  }
  const oops = () => {
    setFailed(true)
    window.setTimeout(() => setFailed(false), 4000)
    load()
  }

  // --- changes ---------------------------------------------------------------------------------------------------

  const add = async (draft: Draft & { comment?: string }) => {
    if (!data || !canEdit) return
    const id = newId()
    const now = new Date().toISOString()
    const same = data.entries.find((e) => e.item === draft.item && e.variant.toLowerCase() === draft.variant.toLowerCase() && e.label.toLowerCase() === draft.label.toLowerCase())
    if (!same) {
      const pending: Entry = { ...draft, comment: draft.comment ?? '', id, added_by: me?.id ?? null, added_at: now, updated_at: now, done_at: null, done_by: null }
      setData({ ...data, entries: [...data.entries, pending] })
    }
    setQ('')
    setUndo(null)
    try {
      const answer = await basketApi.add(listId, { ...draft, id })
      setData((old) => {
        if (!old) return old
        const entries = answer.merged ? old.entries.map((e) => (e.id === answer.entry.id ? answer.entry : e)) : old.entries.map((e) => (e.id === id ? answer.entry : e))
        return { ...old, entries }
      })
      showStrip({ id: answer.entry.id, dup: answer.merged })
    } catch {
      oops()
    }
  }

  const patch = async (entry: Entry, change: EntryChange) => {
    setData((old) => (old ? { ...old, entries: old.entries.map((e) => (e.id === entry.id ? { ...e, ...change, qty: change.clear_qty ? null : change.qty !== undefined ? change.qty : e.qty } : e)) } : old))
    try {
      await basketApi.patch(entry.id, change)
    } catch {
      oops()
    }
  }

  const markBought = async (entry: Entry) => {
    if (!data || !canEdit) return
    setData({ ...data, entries: data.entries.filter((e) => e.id !== entry.id), recent: [{ ...entry, done_at: new Date().toISOString() }, ...data.recent] })
    setSheet(null)
    showStrip(null)
    window.clearTimeout(undoTimer.current)
    setUndo(entry)
    undoTimer.current = window.setTimeout(() => setUndo(null), UNDO_MS)
    try {
      await basketApi.done(entry.id)
    } catch {
      oops()
    }
  }

  const undoBought = async () => {
    const entry = undo
    if (!entry || !data) return
    setUndo(null)
    setData({ ...data, entries: [...data.entries, entry], recent: data.recent.filter((e) => e.id !== entry.id) })
    try {
      await basketApi.undone(entry.id)
    } catch {
      oops()
    }
  }

  const remove = async (entry: Entry) => {
    if (!data) return
    setSheet(null)
    setData({ ...data, entries: data.entries.filter((e) => e.id !== entry.id) })
    try {
      await basketApi.remove(entry.id)
    } catch {
      oops()
    }
  }

  const move = async (entry: Entry, target: { id: number; name: string }) => {
    if (!data) return
    setData({ ...data, entries: data.entries.filter((e) => e.id !== entry.id) })
    try {
      await basketApi.move(entry.id, target.id)
      void reloadLists()
    } catch {
      oops()
    }
  }

  const openSheet = (entry: Entry, focus?: SheetFocus) => {
    setSheetFocus(focus)
    setSheet(entry.id)
  }

  const again = (entry: Entry) => {
    const { item: it, variant, label, own_label, icon, cat, qty, unit, store, comment } = entry
    void add({ item: it, variant, label, own_label, icon, cat, qty, unit, store, comment, how: 'exact' })
  }

  // --- input -----------------------------------------------------------------------------------------------------

  const found = useMemo(() => suggest(q, learned), [q, learned])
  // The list's own things come first when the typed words are in their name.
  const s = useMemo(() => {
    const words = norm(found.p.name)
    if (!words || !data) return found
    const own = data.items
      .filter((thing) => norm(thing.name).includes(words))
      .slice(0, 3)
      .map((thing) => ({ ...thingDraft(thing), qty: found.p.qty ?? null, unit: found.p.unit ?? '', store: found.p.store ?? '' }))
    if (!own.length) return found
    const names = new Set(own.map((d) => d.label.toLowerCase()))
    return { ...found, free: false, list: [...own, ...found.list.filter((d) => !names.has(d.label.toLowerCase()))] }
  }, [found, data])
  const hasQ = !!s.p.name
  const top = s.list[0]
  const topItem = top && top.item ? item(top.item) : null
  const enter = () => {
    if (!hasQ) return
    void add(s.list.length && !s.free ? s.list[0] : freeDraft(s.p))
  }
  const onKey = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter' && hasQ) {
      event.preventDefault()
      enter()
    }
    if (event.key === 'Escape') {
      if (q) setQ('')
      else if (!wide) setAdding(false)
      else input.current?.blur()
    }
  }
  const onPaste = (text: string): boolean => {
    const lines = text.split(/\r?\n/).map((line) => line.replace(/^[-*•\s]+/, '').trim()).filter(Boolean)
    if (lines.length < 2) return false
    void (async () => {
      for (const line of lines) {
        const one = suggest(line, learned)
        await add(one.list.length && !one.free ? one.list[0] : freeDraft(one.p))
      }
    })()
    return true
  }

  // --- tiles -----------------------------------------------------------------------------------------------------

  const press = useRef<{ id: string; timer: number; fired: boolean; x: number; y: number } | null>(null)
  const tileHandlers = (entry: Entry) => ({
    onPointerDown: (event: ReactPointerEvent) => {
      if (event.button !== 0) return
      const current = { id: entry.id, timer: 0, fired: false, x: event.clientX, y: event.clientY }
      current.timer = window.setTimeout(() => {
        current.fired = true
        setSheet(entry.id)
        if (navigator.vibrate) navigator.vibrate(10)
      }, HOLD_MS)
      press.current = current
    },
    onPointerMove: (event: ReactPointerEvent) => {
      const current = press.current
      if (current && (Math.abs(event.clientX - current.x) > 10 || Math.abs(event.clientY - current.y) > 10)) {
        window.clearTimeout(current.timer)
        current.fired = true
      }
    },
    onPointerUp: () => {
      const current = press.current
      press.current = null
      if (!current || current.id !== entry.id) return
      window.clearTimeout(current.timer)
      if (!current.fired) void markBought(entry)
    },
    onPointerCancel: () => {
      if (press.current) window.clearTimeout(press.current.timer)
      press.current = null
    },
    onPointerLeave: () => {
      if (press.current) window.clearTimeout(press.current.timer)
      press.current = null
    },
    onContextMenu: (event: React.MouseEvent) => {
      event.preventDefault()
      const held = press.current?.fired
      if (press.current) window.clearTimeout(press.current.timer)
      press.current = null
      // A long press opened the details already.
      if (!held) setEntryMenu({ id: entry.id, anchor: { x: event.clientX, y: event.clientY } })
    },
    onKeyDown: (event: KeyboardEvent) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault()
        void markBought(entry)
      }
      if (event.key === 'ContextMenu' || (event.shiftKey && event.key === 'F10')) {
        event.preventDefault()
        setEntryMenu({ id: entry.id, anchor: event.currentTarget as HTMLElement })
      }
    },
  })

  if (missing)
    return (
      <div className="nb p-6 text-center">
        <p className="text-mist-500">{t('basket.notFound')}</p>
        <Link to="/" className="nn-btn">
          {t('basket.back')}
        </Link>
      </div>
    )
  if (!data) return null

  // On a shared list every entry shows who put it on.
  const addedBy = (entry: Entry) => (data.members.length > 1 ? data.members.find((m) => m.id === entry.added_by) : undefined)
  const fresh = (entry: Entry) => entry.added_by !== me?.id && (!firstSeen.current || entry.added_at > firstSeen.current)
  const groups = CATEGORIES.map((c) => ({ cat: c, entries: data.entries.filter((e) => (CATEGORIES.some((x) => x.id === e.cat) ? e.cat : 'other') === c.id) })).filter((g) => g.entries.length)
  const stripEntry = strip ? data.entries.find((e) => e.id === strip.id) : undefined
  const sheetEntry = sheet ? data.entries.find((e) => e.id === sheet) : undefined
  const menuEntry = entryMenu ? data.entries.find((e) => e.id === entryMenu.id) : undefined

  const close = () => setAdding(false)
  /** Opens the sheet; from the field with the keyboard at once (the focus must happen in the tap, for the phone). */
  const openAdding = (type: boolean) => {
    flushSync(() => setAdding(true))
    if (type) input.current?.focus()
  }

  const suggestions = (
    <div data-testid="suggestions">
      <h2 className="nb-sec" style={{ margin: '14px 2px 8px' }}>
        {t('basket.suggestions')}
      </h2>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        {s.list.map((d, i) => {
          const v = view(d, lang)
          const extra = i === 0 ? [amountText(s.p, lang), s.p.store ? '@' + s.p.store : ''].filter(Boolean).join(' ') : ''
          const sub = [v.label !== v.it[lang] && d.item ? v.it[lang] : '', v.v && v.v[lang] !== v.label ? v.v[lang] : ''].filter(Boolean).join(' · ') || CATEGORIES.find((c) => c.id === d.cat)?.[lang]
          return (
            <button
              key={d.item + d.variant + d.label}
              type="button"
              className="nb-row"
              style={{ border: '1px solid transparent', borderRadius: 12, padding: '8px 10px', minHeight: 60, ...(i === 0 ? { background: 'var(--wash)', borderColor: 'color-mix(in srgb, var(--ac) 45%, transparent)' } : {}) }}
              onClick={() => void add(i === 0 ? d : { ...d, qty: null, unit: '', store: '' })}
            >
              <FoodIcon name={d.icon} size={44} />
              <span style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: 1 }}>
                <span className="nb-clamp" style={{ fontWeight: 700, fontSize: 16 }}>{v.label}</span>
                <span className="nb-clamp" style={{ fontSize: 12, color: 'var(--mu)' }}>{sub}</span>
                {i === 0 && <span className="nb-clamp" style={{ fontSize: 11, color: 'var(--act)', fontWeight: 600 }}>{t(`basket.matched.${d.how}`)}</span>}
              </span>
              {extra && <span style={{ fontSize: 12, fontWeight: 700, padding: '4px 8px', borderRadius: 8, background: 'var(--sf)', border: '1px solid var(--ln)' }}>{extra}</span>}
              {i === 0 && <CornerDownLeft className="h-4 w-4" style={{ color: 'var(--mu)' }} aria-hidden />}
            </button>
          )
        })}
      </div>
      {topItem && !s.free && topItem.v.length > 0 && (
        <>
          <div style={{ margin: '10px 2px 6px', fontSize: 12, fontWeight: 600, color: 'var(--mu)' }}>{t('basket.variant')}</div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {topItem.v.map((vv, j) => (
              <button key={vv.de} type="button" className="nb-chip" aria-pressed={top.variant === vv.de} onClick={() => void add(variantDraft(topItem, j, s.p))}>
                {vv[lang]}
              </button>
            ))}
          </div>
        </>
      )}
      <button type="button" className="nb-row" style={{ minHeight: 48, padding: '8px 10px', marginTop: 6, color: 'var(--mu)', fontSize: 14 }} onClick={() => void add(freeDraft(s.p))}>
        <FoodIcon name="other" size={28} />
        <span className="nb-clamp">{t('basket.freeText', { text: s.p.name })}</span>
      </button>
    </div>
  )

  // The place for adding: the same in the column and in the sheet.
  const adder = (
    <>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '0 2px 10px' }}>
        <h2 className="nb-clamp" style={{ flex: 1, margin: 0, fontSize: 17, fontWeight: 800 }}>
          {t('basket.addTitle')}
          {!wide && <span style={{ fontWeight: 500, color: 'var(--mu)' }}> {t('basket.addTo', { name: data.name })}</span>}
        </h2>
        {!wide && (
          <button type="button" className="nb-chip" style={{ color: 'var(--act)', borderColor: 'transparent', background: 'transparent', fontWeight: 700, fontSize: 15, height: 44 }} onClick={close} data-testid="adding-done">
            {t('basket.done')}
          </button>
        )}
      </div>
      <div className="nb-dock">
        <Search className="h-5 w-5" style={{ color: 'var(--mu)', flex: 'none' }} aria-hidden />
        <input
          ref={input}
          aria-label={t('basket.placeholder')}
          placeholder={t('basket.placeholder')}
          value={q}
          onChange={(event) => {
            setQ(event.target.value)
            showStrip(null)
            setUndo(null)
          }}
          onKeyDown={onKey}
          onPaste={(event) => {
            if (onPaste(event.clipboardData.getData('text'))) event.preventDefault()
          }}
          style={{ flex: 1, minWidth: 0, height: '100%', border: 0, background: 'transparent', fontSize: 17 }}
          autoComplete="off"
          autoCorrect="off"
          spellCheck={false}
          enterKeyHint="done"
          data-testid="add-input"
        />
        {hasQ && (
          <button type="button" className="nb-ib" style={{ width: 42, height: 42, borderRadius: 12, background: 'var(--ac)', color: 'var(--on)' }} aria-label={t('basket.enter')} onClick={enter}>
            <Send className="h-5 w-5" />
          </button>
        )}
      </div>
      <div className="nb-scroll min-h-0 flex-1" style={{ paddingBottom: 24 }}>
        {stripEntry && !hasQ && (
          <div style={{ marginTop: 10 }}>
            <StripBar
              key={stripEntry.id}
              entry={stripEntry}
              dup={strip!.dup}
              onPatch={(change) => void patch(stripEntry, change)}
              onDetails={() => {
                setSheet(stripEntry.id)
                showStrip(null)
              }}
              onClose={() => showStrip(null)}
              onTouch={() => window.clearTimeout(stripTimer.current)}
            />
          </div>
        )}
        {hasQ ? suggestions : <QuickPick list={data} onAdd={(draft) => void add(draft)} onChanged={load} />}
      </div>
    </>
  )

  return (
    <div className="nb flex h-full w-full" data-testid="list-page">
      {menu.node}
      <div className="mx-auto flex h-full w-full max-w-[1100px] min-w-0 flex-1 flex-col">
        <div className="flex flex-none items-center gap-1 px-2 pt-3 md:px-6 md:pt-6">
          <Link to="/" className="nb-ib md:hidden" aria-label={t('basket.back')}>
            <ChevronLeft className="h-6 w-6" />
          </Link>
          <button type="button" onClick={() => data.role === 'owner' && setEditing(true)} style={{ flex: 1, minWidth: 0, background: 'none', border: 0, padding: 0, textAlign: 'left', color: 'inherit', display: 'flex', alignItems: 'center', gap: 10 }} disabled={data.role !== 'owner'}>
            <span className="flex h-10 w-10 flex-none items-center justify-center rounded-[11px] border border-[var(--ln)] bg-[var(--sf)]" data-testid="list-mark">
              <ListMark icon={data.icon} color={data.color} size={22} />
            </span>
            <span style={{ minWidth: 0, flex: 1 }}>
              <span className="nb-clamp" style={{ fontSize: 22, fontWeight: 800, letterSpacing: '-.02em', display: 'flex', alignItems: 'center', gap: 6 }}>
                {data.name}
                {data.role === 'owner' && <Pencil className="h-3.5 w-3.5" style={{ color: 'var(--mu)', flex: 'none' }} />}
              </span>
              <span style={{ display: 'block', fontSize: 12, color: 'var(--mu)' }}>{t('basket.openCount', { count: data.entries.length })}</span>
            </span>
          </button>
          <People members={data.members} />
          <button type="button" className="nb-ib" aria-label={layout === 'tiles' ? t('basket.layoutList') : t('basket.layoutTiles')} title={layout === 'tiles' ? t('basket.layoutList') : t('basket.layoutTiles')} aria-pressed={layout === 'list'} onClick={switchLayout} data-testid="layout">
            {layout === 'tiles' ? <List className="h-5 w-5" /> : <LayoutGrid className="h-5 w-5" />}
          </button>
          <Link to={`/l/${listId}/stats`} className="nb-ib max-sm:hidden" aria-label={t('stats.title')} title={t('stats.title')} data-testid="stats-open">
            <BarChart3 className="h-5 w-5" />
          </Link>
          {data.role === 'owner' && (
            <button type="button" className="nb-ib max-sm:hidden" aria-label={terms.share} title={terms.share} onClick={() => setSharing(true)} data-testid="share">
              <UserPlus className="h-5 w-5" />
            </button>
          )}
          <button type="button" className="nb-ib" aria-label={t('lists.menu', { name: data.name })} title={t('lists.menu', { name: data.name })} onClick={(event) => menu.open(data, event.currentTarget)} data-testid="list-more">
            <MoreHorizontal className="h-5 w-5" />
          </button>
        </div>

        <div className="nb-scroll min-h-0 flex-1 px-3 pt-1 pb-6 md:px-6">
          {data.entries.length > 0 && canEdit && layout === 'tiles' && <div style={{ fontSize: 12, color: 'var(--mu)', textAlign: 'center', padding: '2px 0 0' }}>{t('basket.hint')}</div>}
          {!canEdit && <div style={{ fontSize: 13, color: 'var(--mu)', textAlign: 'center', padding: '6px 0' }}>{t('basket.readOnly')}</div>}
          {data.entries.length === 0 && <div style={{ padding: '28px 24px 4px', textAlign: 'center', color: 'var(--mu)', fontSize: 15 }}>{t('basket.emptyList')}</div>}
          {layout === 'list' ? (
            groups.map((group) => (
              <Section key={group.cat.id} title={group.cat[lang]} aside={<span style={{ fontSize: 12, color: 'var(--mu)' }}>{group.entries.length}</span>}>
                <EntryRows entries={group.entries} list={data} canEdit={canEdit} onBought={(entry) => void markBought(entry)} onOpen={(entry) => openSheet(entry)} onRemove={(entry) => void remove(entry)} onMenu={canEdit ? (entry, anchor) => setEntryMenu({ id: entry.id, anchor }) : undefined} />
              </Section>
            ))
          ) : (
            <div className="nb-groups">
              {groups.map((group) => (
                <section key={group.cat.id} className="nb-group" style={{ '--span': Math.min(group.entries.length, 3) } as CSSProperties} data-testid="group">
                  <div className="nb-group-head">
                    <h2 className="nb-sec" title={group.cat[lang]}>{group.cat[lang]}</h2>
                    <span style={{ fontSize: 12, color: 'var(--mu)', flex: 'none' }}>{group.entries.length}</span>
                  </div>
                  <div className="nb-tiles">
                    {group.entries.map((entry) => {
                      const v = view(entry, lang)
                      const bits = [v.sub, amountText(entry, lang)].filter(Boolean).join(' · ')
                      return (
                        <button key={entry.id} type="button" className="nb-tile" data-fresh={fresh(entry)} aria-label={[v.label, bits, entry.store, entry.comment].filter(Boolean).join(', ')} {...(canEdit ? tileHandlers(entry) : { onClick: () => setSheet(entry.id) })} data-testid="tile">
                          {entry.comment && <MessageSquare className="h-3.5 w-3.5" style={{ position: 'absolute', top: 7, left: 7, color: 'var(--act)' }} aria-hidden />}
                          {entry.store && (
                            <span style={{ position: 'absolute', top: 6, right: 6, fontSize: 10, fontWeight: 700, padding: '2px 6px', borderRadius: 6, background: 'var(--rs)', color: 'var(--mu)', maxWidth: '60%' }} className="nb-clamp">
                              {entry.store}
                            </span>
                          )}
                          <AddedBy member={addedBy(entry)} size={50}>
                            <FoodIcon name={entry.icon} size={50} />
                          </AddedBy>
                          <span className="nb-clamp" style={{ fontSize: 13, fontWeight: 600, lineHeight: '17px' }}>{v.label}</span>
                          {bits && <span className="nb-clamp" style={{ fontSize: 11, color: 'var(--mu)', lineHeight: '14px' }}>{bits}</span>}
                        </button>
                      )
                    })}
                  </div>
                </section>
              ))}
            </div>
          )}
          <History
            list={data}
            canEdit={canEdit}
            folded={!wide}
            onClear={canEdit ? () => void basketApi.clearRecent(listId).then(load) : undefined}
            onAgain={(thing) => again({ ...thing, store: 'store' in thing ? thing.store : '', comment: 'comment' in thing ? thing.comment : '' } as Entry)}
          />
        </div>

        {(undo || failed || (canEdit && !wide)) && (
          <div className="nb-safe-bottom flex flex-none flex-col gap-2 px-2.5 md:px-6">
            {undo && (
              <div style={{ background: 'var(--tx)', color: 'var(--bg)', borderRadius: 14, padding: '8px 8px 8px 12px', display: 'flex', alignItems: 'center', gap: 10 }} role="status">
                <FoodIcon name={undo.icon} size={28} />
                <span className="nb-clamp" style={{ flex: 1, fontSize: 14, fontWeight: 600 }}>{t('basket.bought', { name: view(undo, lang).label })}</span>
                <button type="button" className="nb-chip" style={{ background: 'transparent', color: 'var(--bg)', borderColor: 'var(--bg)', fontWeight: 700 }} onClick={() => void undoBought()}>
                  {t('basket.undo')}
                </button>
              </div>
            )}
            {failed && <div style={{ color: 'var(--bad)', fontSize: 13, textAlign: 'center' }}>{t('basket.error')}</div>}
            {canEdit && !wide && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <button type="button" className="nb-dock" style={{ flex: 1, minWidth: 0, color: 'var(--mu)', fontSize: 17, borderRadius: 27, textAlign: 'left' }} onClick={() => openAdding(true)} data-testid="add-open">
                  <Search className="h-5 w-5" style={{ flex: 'none' }} aria-hidden />
                  <span className="nb-clamp">{q || t('basket.placeholder')}</span>
                </button>
                <button type="button" className="nb-ib" style={{ width: 54, height: 54, borderRadius: 27, background: 'var(--ac)', color: 'var(--on)' }} aria-label={t('basket.addTitle')} title={t('basket.addTitle')} onClick={() => openAdding(false)} data-testid="add-plus">
                  <Plus className="h-6 w-6" strokeWidth={2.6} />
                </button>
              </div>
            )}
          </div>
        )}
      </div>

      {canEdit && wide && (
        <aside className="nb-add" aria-label={t('basket.addTitle')} data-testid="add-column">
          {adder}
        </aside>
      )}
      {canEdit && !wide && adding && (
        <div className="nb-veil" onPointerDown={(event) => event.target === event.currentTarget && close()}>
          <section className="nb-add nb-sheet" role="dialog" aria-modal="true" aria-label={t('basket.addTo', { name: data.name })} data-testid="add-sheet">
            <span className="nb-grip" aria-hidden />
            {adder}
          </section>
        </div>
      )}

      {menuEntry && entryMenu && (
        <EntryMenu
          entry={menuEntry}
          anchor={entryMenu.anchor}
          listId={data.id}
          lists={(allLists ?? []).filter((list) => list.id !== data.id && list.role !== 'view')}
          onClose={() => setEntryMenu(null)}
          onBought={() => void markBought(menuEntry)}
          onOpen={(focus) => openSheet(menuEntry, focus)}
          onMove={(target) => void move(menuEntry, target)}
          onRemove={() => void remove(menuEntry)}
        />
      )}
      {sheetEntry && (
        <EntrySheet
          key={sheetEntry.id + (sheetFocus ?? '')}
          focus={sheetFocus}
          entry={sheetEntry}
          list={data}
          canEdit={canEdit}
          onPatch={(change) => void patch(sheetEntry, change)}
          onBought={() => void markBought(sheetEntry)}
          onRemove={() => void remove(sheetEntry)}
          onClose={() => setSheet(null)}
          onChanged={load}
        />
      )}
      {sharing && <ShareList list={data} onClose={() => setSharing(false)} onChange={load} />}
      {editing && (
        <ListDialog
          list={data}
          onClose={() => setEditing(false)}
          onSaved={() => {
            setEditing(false)
            load()
          }}
          onDeleted={() => navigate('/', { replace: true })}
        />
      )}
    </div>
  )
}

const STRIP_UNITS = ['', 'g', 'kg', 'l', 'pack']

/** After adding: the entry with its kind, quantity and unit, and a note, right there; touched, it stays until closed. */
function StripBar({ entry, dup, onPatch, onDetails, onClose, onTouch }: { entry: Entry; dup: boolean; onPatch: (change: EntryChange) => void; onDetails: () => void; onClose: () => void; onTouch: () => void }) {
  const { t } = useTranslation()
  const lang = useLang()
  const locale = useLocale()
  const v = view(entry, lang)
  const it = entry.item ? item(entry.item) : null
  const [note, setNote] = useState(entry.comment)
  const step = entry.unit === 'g' || entry.unit === 'ml' ? 100 : 1
  const qty = entry.qty ?? (step === 1 ? 1 : 0)
  const saveNote = () => {
    if (note.trim() !== entry.comment) onPatch({ comment: note.trim() })
  }
  return (
    <div
      style={{ background: 'var(--rs)', border: '1px solid var(--ln)', borderRadius: 16, padding: '10px 10px 10px 12px', boxShadow: '0 -8px 30px rgb(0 0 0 / .3)' }}
      role="status"
      onPointerDown={onTouch}
      onFocus={onTouch}
      data-testid="strip"
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        <FoodIcon name={entry.icon} size={36} />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="nb-clamp" style={{ fontWeight: 700, fontSize: 15 }}>
            {v.label}
            <span style={{ fontWeight: 500, color: 'var(--ok)', fontSize: 13, marginLeft: 6 }}>✓ {dup ? t('basket.dup') : t('basket.added')}</span>
          </div>
          {v.sub && <div className="nb-clamp" style={{ fontSize: 12, color: 'var(--mu)' }}>{v.sub}</div>}
        </div>
        <button type="button" className="nb-chip" style={{ fontWeight: 600 }} onClick={onDetails}>
          {t('basket.details')}
        </button>
        <button type="button" className="nb-ib" style={{ width: 34, height: 34, color: 'var(--mu)' }} aria-label={t('basket.close')} onClick={onClose}>
          <X className="h-4 w-4" />
        </button>
      </div>
      <div className="nb-scroll" style={{ display: 'flex', alignItems: 'center', gap: 6, overflowX: 'auto', marginTop: 8 }}>
        <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--mu)', flex: 'none' }}>{t('basket.qty')}</span>
        <button type="button" className="nb-chip" style={{ width: 36, padding: 0, flex: 'none' }} aria-label={t('basket.less')} onClick={() => onPatch(qty > step ? { qty: qty - step } : { clear_qty: true })}>
          <Minus className="mx-auto h-4 w-4" />
        </button>
        <span style={{ minWidth: 28, textAlign: 'center', fontWeight: 800, fontSize: 16, flex: 'none' }} className="tabular-nums" data-testid="strip-qty">
          {String(qty).replace('.', decimalMark(locale))}
        </span>
        <button type="button" className="nb-chip" style={{ width: 36, padding: 0, flex: 'none' }} aria-label={t('basket.more')} onClick={() => onPatch({ qty: qty + step })} data-testid="strip-plus">
          <Plus className="mx-auto h-4 w-4" />
        </button>
        {STRIP_UNITS.map((unit) => (
          <button key={unit || 'pc'} type="button" className="nb-chip" style={{ height: 30, flex: 'none' }} aria-pressed={(entry.unit || '') === unit} onClick={() => onPatch({ unit })}>
            {unitLabel(unit || 'pc', lang)}
          </button>
        ))}
      </div>
      {it && it.v.length > 0 && (
        <div className="nb-scroll" style={{ display: 'flex', gap: 6, overflowX: 'auto', marginTop: 8 }}>
          {it.v.map((vv) => (
            <button
              key={vv.de}
              type="button"
              className="nb-chip"
              style={{ height: 30, flex: 'none' }}
              aria-pressed={entry.variant === vv.de}
              onClick={() => onPatch(entry.variant === vv.de ? { variant: '', icon: it.icon } : { variant: vv.de, icon: vv.icon || it.icon, own_label: false, label: vv.a ? it.de : vv.de })}
            >
              {vv[lang]}
            </button>
          ))}
        </div>
      )}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 8 }}>
        <MessageSquare className="h-4 w-4" style={{ color: 'var(--mu)', flex: 'none' }} aria-hidden />
        <input
          className="nn-field"
          style={{ height: 36 }}
          value={note}
          maxLength={500}
          placeholder={t('basket.notePh')}
          aria-label={t('basket.note')}
          onChange={(event) => setNote(event.target.value)}
          onBlur={saveNote}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault()
              saveNote()
              onClose()
            }
          }}
          data-testid="strip-note"
        />
      </div>
    </div>
  )
}
