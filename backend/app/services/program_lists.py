"""The shopping lists as programs see and change them: what ``/api/v1`` (``routers/v1.py``) and the AI tools
(``services/mcp.py``) have in common.

A key acts as its account and never sees more. Everything goes through the interface's own routes
(``routers/lists.py``): the same roles, the same merging of the same thing, the same history, statistics and news for
the others on the list. On top of that a key may be limited to some lists (``Reach.lists``); any other list, and every
entry on it, answers "Not found." like one that does not exist.

A program types as a person does ("2l oat milk @Lidl"); ``services/recognition.py`` finds item, icon and department.
Names come back in the account's language.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..errors import error
from ..models import Account
from ..models_basket import ROLE_VIEW, BasketList, Entry, LearnedWord, ListItem
from ..routers import lists as interface
from . import geraete, recognition

#: How long a text may be that goes on a list: as long as the name of an entry.
TEXT = 120
#: Entries in one answer.
MOST = 500
DEFAULT = 200
#: ``state`` of a question for entries.
OPEN, BOUGHT = "open", "bought"


@dataclass(frozen=True)
class Reach:
    """Whom a key acts as, detached, and the lists it was given (None: every list its account may open)."""

    account: Account
    lists: frozenset[int] | None = None

    @property
    def language(self) -> str:
        return geraete.language_of(self.account)


def reach(account: Account, areas: Any) -> Reach:
    return Reach(account=account, lists=None if areas is None else frozenset(int(area) for area in areas))


def _not_found() -> Exception:
    return error("not_found", "Not found.", 404)


def _list(db: Session, who: Reach, list_id: int, need: str = "view") -> tuple[BasketList, str]:
    """A list the key may see, and the account's role on it."""
    if who.lists is not None and list_id not in who.lists:
        raise _not_found()
    return interface.open_list(db, list_id, who.account.id, need)


def _entry(db: Session, who: Reach, entry_id: str, need: str = "view") -> tuple[Entry, BasketList]:
    entry = db.get(Entry, entry_id)
    if entry is None:
        raise _not_found()
    row, _role = _list(db, who, entry.list_id, need)
    return entry, row


def _rows(db: Session, who: Reach) -> list[BasketList]:
    query = select(BasketList).where(BasketList.id.in_(interface.accessible(who.account.id)))
    if who.lists is not None:
        query = query.where(BasketList.id.in_(who.lists))
    return list(db.scalars(query.order_by(BasketList.created_at, BasketList.id)))


# --- what an answer looks like --------------------------------------------------------------------------------------


def _list_out(db: Session, who: Reach, row: BasketList) -> dict[str, Any]:
    found = interface.summary(db, row, who.account.id)
    return {
        "id": found["id"], "name": found["name"], "icon": found["icon"], "color": found["color"],
        "role": found["role"], "writable": found["role"] != ROLE_VIEW, "shared": len(found["members"]) > 1,
        "open": found["open"], "new": found["new"],
    }


class _People:
    """The people on a list by their number, asked once per list. Who is no longer on it stays without a name."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.known: dict[int, dict[int, str]] = {}

    def name(self, row: BasketList, account_id: int | None) -> str | None:
        if account_id is None:
            return None
        if row.id not in self.known:
            self.known[row.id] = {one["id"]: one["display_name"] for one in interface.members(self.db, row)}
        return self.known[row.id].get(account_id)


def _entry_out(who: Reach, people: _People, row: BasketList, entry: Entry) -> dict[str, Any]:
    name, detail = recognition.shown(entry.item, entry.variant, entry.label, entry.own_label, who.language)
    return {
        "id": entry.id, "list_id": row.id, "name": name, "detail": detail, "item": entry.item or None,
        "quantity": entry.qty, "unit": entry.unit, "store": entry.store, "note": entry.comment,
        "department": recognition.department(entry.cat, who.language),
        "icon": entry.icon, "picture": recognition.picture(entry.icon),
        "added_by": people.name(row, entry.added_by), "added_at": entry.added_at.isoformat(),
        "bought": entry.done_at is not None, "bought_by": people.name(row, entry.done_by),
        "bought_at": entry.done_at.isoformat() if entry.done_at else None,
    }


# --- reading ---------------------------------------------------------------------------------------------------------


def lists(db: Session, who: Reach) -> dict[str, Any]:
    found = [_list_out(db, who, row) for row in _rows(db, who)]
    return {"lists": found, "open": sum(one["open"] for one in found)}


def one_list(db: Session, who: Reach, list_id: int) -> dict[str, Any]:
    row, _role = _list(db, who, list_id)
    return _list_out(db, who, row)


def entries(db: Session, who: Reach, *, list_id: int | None = None, state: str = OPEN, limit: int = DEFAULT,
            offset: int = 0) -> dict[str, Any]:
    """Of one list or of all the key sees: the open ones in the order they were put on, or the bought ones, the latest
    first (an entry is kept for 120 days after it was bought)."""
    rows = {row.id: row for row in ([_list(db, who, list_id)[0]] if list_id is not None else _rows(db, who))}
    wanted = select(Entry).where(Entry.list_id.in_(rows),
                                 Entry.done_at.is_(None) if state == OPEN else Entry.done_at.is_not(None))
    total = db.scalar(select(func.count()).select_from(wanted.subquery())) or 0
    order = (Entry.added_at, Entry.id) if state == OPEN else (Entry.done_at.desc(), Entry.id)
    people = _People(db)
    page = [_entry_out(who, people, rows[entry.list_id], entry)
            for entry in db.scalars(wanted.order_by(*order).offset(offset).limit(limit))]
    return {"entries": page, "total": total, "more": offset + len(page) < total}


def one_entry(db: Session, who: Reach, entry_id: str) -> dict[str, Any]:
    entry, row = _entry(db, who, entry_id)
    return _entry_out(who, _People(db), row, entry)


def catalog(who: Reach) -> dict[str, Any]:
    """What this server knows by name, for a program that offers things to tap: departments, items, their kinds."""
    return recognition.catalog(who.language)


def picks(db: Session, who: Reach, list_id: int) -> dict[str, Any]:
    """What a list offers beside the catalog, as the quick selection of the interface: its own things, and what was on
    it at least twice, the most frequent first."""
    row, _role = _list(db, who, list_id)
    found = interface.get_list(row.id, who.account, db)

    def one(name: str, detail: str, icon: str, cat: str, add: dict[str, str]) -> dict[str, Any]:
        return {"name": name, "detail": detail, "department": recognition.department_id(cat), "icon": icon,
                "picture": recognition.picture(icon), "add": add}

    often = []
    for entry in found["often"]:
        name, detail = recognition.shown(entry["item"], entry["variant"], entry["label"], entry["own_label"],
                                         who.language)
        exact = None if entry["own_label"] else recognition.exactly(entry["item"], entry["variant"])
        kind = {"kind": entry["variant"]} if entry["variant"] else {}
        add = {"item": entry["item"], **kind} if exact else {"text": entry["label"]}
        often.append({**one(name, detail, entry["icon"], entry["cat"], add), "item": entry["item"] or None,
                      "count": entry["count"]})
    return {"own": [one(thing["name"], "", thing["icon"], thing["cat"], {"text": thing["name"]})
                    for thing in found["items"]],
            "often": often}


# --- changing --------------------------------------------------------------------------------------------------------


def _recognised(db: Session, list_id: int, text: str) -> recognition.Draft:
    """What ``text`` is on this list: one of the list's own things by its name, else what the catalog and the learned
    words make of it."""
    learned = {word.word: recognition.Learned(word.item, word.variant, word.icon)
               for word in db.scalars(select(LearnedWord))}
    draft = recognition.recognise(text, learned)
    if draft is None:
        raise error("invalid_input", "Name what goes on the list, not only a quantity or a store.", 422,
                    fields=["text"])
    wanted = recognition.norm(recognition.parse(text).name)
    for thing in db.scalars(select(ListItem).where(ListItem.list_id == list_id)):
        if wanted and recognition.norm(thing.name) == wanted:
            return recognition.Draft(item="", variant="", label=thing.name, own_label=True, icon=thing.icon,
                                     cat=thing.cat, qty=draft.qty, unit=draft.unit, store=draft.store)
    return draft


#: The names of the fields in the interface's own bodies.
_NAMES = {"label": "text", "qty": "quantity", "comment": "note"}


def _checked(shape: type[Any], values: dict[str, Any]) -> Any:
    try:
        return shape(**values)
    except ValidationError as exc:
        fields = sorted({_NAMES.get(str(one["loc"][0]), str(one["loc"][0])) for one in exc.errors()})
        raise error("invalid_input", f"Not a valid value: {', '.join(fields)}.", 422, fields=fields) from None


def add(db: Session, who: Reach, list_id: int, text: str = "", *, item: str = "", kind: str = "",
        quantity: float | None = None, unit: str | None = None, store: str | None = None, note: str | None = None,
        entry_id: str | None = None) -> dict[str, Any]:
    """One thing on a list, typed as a person would, or an ``item`` of the catalog (with its ``kind``) as it is. The
    same thing again counts up (``merged``). ``quantity``, ``unit`` and ``store`` win over what the text says."""
    _list(db, who, list_id, "edit")
    draft = recognition.exactly(item, kind) if item else _recognised(db, list_id, text)
    if draft is None:
        raise error("invalid_input", "The catalog has no such item or kind.", 422, fields=["item", "kind"])
    body = _checked(interface.EntryIn, {
        **draft.fields(), "id": entry_id, "qty": draft.qty if quantity is None else quantity,
        "unit": draft.unit if unit is None else unit, "store": draft.store if store is None else store,
        "comment": note or "",
    })
    done = interface.add_entry(list_id, body, None, who.account, db)
    return {"entry": one_entry(db, who, done["entry"]["id"]), "merged": done["merged"], "repeated": done["repeated"]}


def update(db: Session, who: Reach, entry_id: str, changes: dict[str, Any]) -> dict[str, Any]:
    """Changes only the fields named: ``name`` (recognised anew, as typed), ``quantity`` (None: none), ``unit``,
    ``store``, ``note``, and ``list_id``, which moves an open entry to another list (the same thing there counts
    up)."""
    entry, row = _entry(db, who, entry_id, "edit")
    target = changes.get("list_id")
    if target is not None:
        _list(db, who, target, "edit")
        if entry.done_at is not None and target != row.id:
            raise error("entry_bought", "It is bought already. Open it again before moving it.", 409)
    values: dict[str, Any] = {}
    if changes.get("name") is not None:
        draft = _recognised(db, row.id, changes["name"])
        values = draft.fields()
        # "2 l oat milk" as a new name says how much as well; a name alone leaves that as it is.
        if draft.qty is not None:
            values.update(qty=draft.qty, unit=draft.unit)
        if draft.store:
            values["store"] = draft.store
    if "quantity" in changes:
        values["qty"] = changes["quantity"]
        values["clear_qty"] = changes["quantity"] is None
    for name, inside in (("unit", "unit"), ("store", "store"), ("note", "comment")):
        if name in changes:
            values[inside] = changes[name] or ""
    if values:
        interface.patch_entry(entry_id, _checked(interface.EntryPatch, values), None, who.account, db)
    if target is not None and target != row.id:
        entry_id = interface.move_entry(entry_id, interface.EntryMove(list_id=target), None, who.account, db)["id"]
    return one_entry(db, who, entry_id)


def check(db: Session, who: Reach, entry_id: str, bought: bool = True) -> dict[str, Any]:
    """Ticked off as bought, or open again."""
    _entry(db, who, entry_id, "edit")
    (interface.done_entry if bought else interface.undone_entry)(entry_id, None, who.account, db)
    return one_entry(db, who, entry_id)


def remove(db: Session, who: Reach, entry_id: str) -> None:
    """Taken off the list without being bought; the list's history keeps it."""
    _entry(db, who, entry_id, "edit")
    interface.delete_entry(entry_id, None, who.account, db)


__all__ = ["BOUGHT", "DEFAULT", "MOST", "OPEN", "TEXT", "Reach", "add", "catalog", "check", "entries", "lists",
           "one_entry", "one_list", "picks", "reach", "remove", "update"]
