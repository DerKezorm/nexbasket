"""Lists, their entries, learned words and the live stream.

Who may do what: the owner everything; a member with ``edit`` adds, changes, ticks off and removes entries; a member
with ``view`` only looks. Only the owner renames, deletes and shares a list; a member can leave it (sharing and leaving:
``routers/sharing.py``). A list somebody may not open answers like one that does not exist.

Programs with a key come through the same functions (``services/program_lists.py``), without a ``request``.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import threading
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from ..db import SessionLocal
from ..deps import Account, DbSession
from ..errors import error
from ..models import Account as AccountRow
from ..models import new_uuid, utcnow
from ..models_basket import (
    ROLE_VIEW,
    Announcement,
    BasketList,
    CountedStep,
    Entry,
    Favorite,
    LearnedWord,
    ListItem,
    ListMember,
    Purchase,
    Removal,
)
from ..services import announce, basket_accounts, live, schluessel_store

basket_accounts.register()

#: Without a prefix: ``main.py`` hangs it under ``/api`` for the browser and once more under ``/api/app/1`` for the
#: iPhone and iPad app (``routers/geraete.py``), where the account is the paired device's.
router = APIRouter(tags=["lists"])
logger = logging.getLogger("nexbasket.lists")

#: How many bought entries a list shows under "recently bought".
RECENT = 24
#: How many tiles "often" offers.
OFTEN = 24
#: Bought entries older than this go (they only fed "recently" and "often").
KEEP_DONE_DAYS = 120
#: More lists or open entries than a household needs means something runs wild.
MAX_LISTS = 200
MAX_OPEN = 1000
#: How many removed entries a list shows in its history.
REMOVED = 40
#: A list's own things.
MAX_ITEMS = 300
#: A tick taken back within this time was a slip: the purchase goes too. Later, "again" means bought and wanted anew.
UNDO_PURCHASE = timedelta(minutes=30)
#: So long the id of a step that only counted something up is remembered: a phone may send it again days later, once it
#: is online.
KEEP_STEPS = timedelta(days=30)
#: What one answer of the statistics carries at most.
MAX_PURCHASES = 50000


# --- shapes -----------------------------------------------------------------------------------------------------


#: The twelve fixed colours a list can carry, as nexnotes' folders (``frontend/src/basket/palette.ts`` has the same
#: keys; ``tests/test_lists.py`` compares).
LIST_COLORS = ("honey", "orange", "red", "berry", "violet", "blue", "sky", "teal", "green", "lime", "gray", "silver")
SYMBOL = r"^[a-z0-9]+(-[a-z0-9]+)*$"


def _color(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip().lower()
    if value == "" or value in LIST_COLORS or re.fullmatch(r"#[0-9a-f]{6}", value):
        return value
    raise ValueError("a colour is one of the twelve, #rrggbb or empty")


class ListIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    icon: str = Field(default="shopping-cart", max_length=40, pattern=SYMBOL)
    color: str = Field(default="", max_length=16)

    _check_color = field_validator("color")(_color)


class ListPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    icon: str | None = Field(default=None, max_length=40, pattern=SYMBOL)
    color: str | None = Field(default=None, max_length=16)

    _check_color = field_validator("color")(_color)


class EntryIn(BaseModel):
    id: str | None = Field(default=None, min_length=8, max_length=36, pattern=r"^[A-Za-z0-9-]+$")
    item: str = Field(default="", max_length=40)
    variant: str = Field(default="", max_length=80)
    label: str = Field(min_length=1, max_length=120)
    own_label: bool = False
    icon: str = Field(default="other", max_length=40)
    cat: str = Field(default="other", max_length=20)
    qty: float | None = Field(default=None, gt=0, le=100000)
    unit: str = Field(default="", max_length=8)
    store: str = Field(default="", max_length=40)
    comment: str = Field(default="", max_length=500)
    #: Put back from "recently bought" or "often": a bought entry of the same kind is opened again.
    again: bool = False


class EntryPatch(BaseModel):
    item: str | None = Field(default=None, max_length=40)
    variant: str | None = Field(default=None, max_length=80)
    label: str | None = Field(default=None, min_length=1, max_length=120)
    own_label: bool | None = None
    icon: str | None = Field(default=None, max_length=40)
    cat: str | None = Field(default=None, max_length=20)
    qty: float | None = Field(default=None, ge=0, le=100000)
    clear_qty: bool = False
    unit: str | None = Field(default=None, max_length=8)
    store: str | None = Field(default=None, max_length=40)
    comment: str | None = Field(default=None, max_length=500)


class FavoriteIn(BaseModel):
    item: str = Field(default="", max_length=40)
    variant: str = Field(default="", max_length=80)
    label: str = Field(min_length=1, max_length=120)
    own_label: bool = False
    icon: str = Field(default="other", max_length=40)
    cat: str = Field(default="other", max_length=20)
    #: A favourite of the list's own things: only there.
    list_id: int | None = None


class ListItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    icon: str = Field(default="other", max_length=40)
    cat: str = Field(default="other", max_length=20)


class ListItemPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    icon: str | None = Field(default=None, max_length=40)
    cat: str | None = Field(default=None, max_length=20)


#: How many favourites an account keeps.
MAX_FAVORITES = 60


class LearnIn(BaseModel):
    word: str = Field(min_length=1, max_length=80)
    item: str = Field(default="", max_length=40)
    variant: str = Field(default="", max_length=80)
    icon: str = Field(max_length=40)
    cat: str = Field(default="other", max_length=20)


# --- helpers ----------------------------------------------------------------------------------------------------


def _person(row: AccountRow | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "id": row.id,
        "name": row.name,
        "display_name": row.display_name or row.name,
        "avatar_at": row.avatar_at.isoformat() if row.avatar_at else None,
    }


def _role(db: Session, row: BasketList, account_id: int) -> str | None:
    """``owner``, ``edit``, ``view`` or None (may not open)."""
    if row.owner_id == account_id:
        return "owner"
    member = db.scalar(select(ListMember).where(ListMember.list_id == row.id, ListMember.account_id == account_id))
    return member.role if member else None


def open_list(db: Session, list_id: int, account_id: int, need: str = "view") -> tuple[BasketList, str]:
    row = db.get(BasketList, list_id)
    role = _role(db, row, account_id) if row is not None else None
    if row is None or role is None:
        raise error("not_found", "Not found.", 404)
    if need == "edit" and role == ROLE_VIEW:
        raise error("read_only", "You may only look at this list.", 403)
    if need == "owner" and role != "owner":
        raise error("owner_only", "Only the owner of the list can do this.", 403)
    return row, role


def _audience(db: Session, row: BasketList) -> set[int]:
    ids = set(db.scalars(select(ListMember.account_id).where(ListMember.list_id == row.id)))
    ids.add(row.owner_id)
    return ids


def _device(request: Request | None) -> int | None:
    """The paired device a request comes from (``routers/geraete.device_account``)."""
    return getattr(request.state, "device_id", None) if request is not None else None


def _tell(db: Session, row: BasketList, kind: str, by: int, request: Request | None = None) -> None:
    origin = request.headers.get("x-nexbasket-client", "")[:64] if request is not None else ""
    live.publish(_audience(db, row), row.id, kind, by, origin, _device(request))


def _entry_out(entry: Entry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "item": entry.item,
        "variant": entry.variant,
        "label": entry.label,
        "own_label": entry.own_label,
        "icon": entry.icon,
        "cat": entry.cat,
        "qty": entry.qty,
        "unit": entry.unit,
        "store": entry.store,
        "comment": entry.comment,
        "added_by": entry.added_by,
        "added_at": entry.added_at.isoformat(),
        "updated_at": entry.updated_at.isoformat(),
        "done_at": entry.done_at.isoformat() if entry.done_at else None,
        "done_by": entry.done_by,
    }


def _seen_at(db: Session, row: BasketList, account_id: int) -> Any:
    if row.owner_id == account_id:
        return row.owner_seen_at
    return db.scalar(
        select(ListMember.seen_at).where(ListMember.list_id == row.id, ListMember.account_id == account_id)
    )


def members(db: Session, row: BasketList) -> list[dict[str, Any]]:
    owner = _person(db.get(AccountRow, row.owner_id))
    people = [{**owner, "role": "owner"}] if owner else []
    for member, account in db.execute(
        select(ListMember, AccountRow)
        .join(AccountRow, AccountRow.id == ListMember.account_id)
        .where(ListMember.list_id == row.id)
        .order_by(ListMember.added_at)
    ):
        person = _person(account)
        if person:
            people.append({**person, "role": member.role})
    return people


def summary(db: Session, row: BasketList, account_id: int) -> dict[str, Any]:
    open_count = db.scalar(select(func.count()).where(Entry.list_id == row.id, Entry.done_at.is_(None))) or 0
    seen = _seen_at(db, row, account_id)
    new_query = select(func.count()).where(
        Entry.list_id == row.id, Entry.done_at.is_(None), or_(Entry.added_by.is_(None), Entry.added_by != account_id)
    )
    if seen is not None:
        new_query = new_query.where(Entry.added_at > seen)
    preview = list(
        db.scalars(
            select(Entry.icon).where(Entry.list_id == row.id, Entry.done_at.is_(None)).order_by(Entry.added_at.desc())
            .limit(6)
        )
    )
    return {
        "id": row.id,
        "name": row.name,
        "icon": row.icon,
        "color": row.color or "",
        "role": _role(db, row, account_id),
        "open": open_count,
        "new": db.scalar(new_query) or 0,
        "preview": preview,
        "members": members(db, row),
        "created_at": row.created_at.isoformat(),
    }


def _removal_out(gone: Removal) -> dict[str, Any]:
    return {
        "id": gone.id, "item": gone.item, "variant": gone.variant, "label": gone.label, "own_label": gone.own_label,
        "icon": gone.icon, "cat": gone.cat, "qty": gone.qty, "unit": gone.unit, "added_by": gone.added_by,
        "added_at": gone.added_at.isoformat(), "removed_by": gone.removed_by, "removed_at": gone.removed_at.isoformat(),
    }


def _items(db: Session, list_id: int) -> list[ListItem]:
    rows = db.scalars(select(ListItem).where(ListItem.list_id == list_id))
    return sorted(rows, key=lambda thing: thing.name.casefold())


def _item_out(thing: ListItem) -> dict[str, Any]:
    return {"id": thing.id, "name": thing.name, "icon": thing.icon, "cat": thing.cat}


def accessible(account_id: int) -> Any:
    """The ids of the lists an account may open, own and shared, as a subquery."""
    member_of = select(ListMember.list_id).where(ListMember.account_id == account_id)
    return select(BasketList.id).where(or_(BasketList.owner_id == account_id, BasketList.id.in_(member_of)))


def _same_kind(entry: Entry, body: EntryIn) -> bool:
    if body.item and entry.item != body.item:
        return False
    return entry.variant.casefold() == body.variant.casefold() and entry.label.casefold() == body.label.casefold()


def _prune(db: Session, list_id: int) -> None:
    cut = utcnow() - timedelta(days=KEEP_DONE_DAYS)
    db.execute(delete(Entry).where(Entry.list_id == list_id, Entry.done_at.is_not(None), Entry.done_at < cut))
    db.execute(delete(Removal).where(Removal.list_id == list_id, Removal.removed_at < cut))


# --- lists ------------------------------------------------------------------------------------------------------


@router.get("/lists", summary="The lists of this account: own and shared")
def lists(account: Account, db: DbSession) -> list[dict[str, Any]]:
    member_of = select(ListMember.list_id).where(ListMember.account_id == account.id)
    rows = db.scalars(
        select(BasketList).where(or_(BasketList.owner_id == account.id, BasketList.id.in_(member_of)))
        .order_by(BasketList.created_at)
    )
    return [summary(db, row, account.id) for row in rows]


@router.post("/lists", summary="A new list", status_code=201)
def create_list(body: ListIn, request: Request, account: Account, db: DbSession) -> dict[str, Any]:
    count = db.scalar(select(func.count()).where(BasketList.owner_id == account.id)) or 0
    if count >= MAX_LISTS:
        raise error("too_many_lists", "You have too many lists.", 409)
    row = BasketList(owner_id=account.id, name=body.name.strip() or "Liste", icon=body.icon, color=body.color,
                     owner_seen_at=utcnow())
    db.add(row)
    db.commit()
    _tell(db, row, "list", account.id, request)
    return summary(db, row, account.id)


@router.patch("/lists/{list_id}", summary="Rename a list or give it another symbol and colour")
def patch_list(list_id: int, body: ListPatch, request: Request, account: Account, db: DbSession) -> dict[str, Any]:
    row, _ = open_list(db, list_id, account.id, "owner")
    if body.name is not None:
        row.name = body.name.strip() or row.name
    if body.icon is not None:
        row.icon = body.icon
    if body.color is not None:
        row.color = body.color
    db.commit()
    _tell(db, row, "list", account.id, request)
    return summary(db, row, account.id)


@router.delete("/lists/{list_id}", summary="Delete a list for everybody", status_code=204)
def delete_list(list_id: int, request: Request, account: Account, db: DbSession) -> Response:
    row, _ = open_list(db, list_id, account.id, "owner")
    audience = _audience(db, row)
    for table in (Announcement, Entry, ListMember, ListItem, Purchase, Removal, Favorite):
        db.execute(delete(table).where(table.list_id == row.id))
    # No key keeps the number: the next list would get it.
    schluessel_store.forget_lists(db, [row.id])
    db.delete(row)
    db.commit()
    live.publish(audience, list_id, "gone", account.id, request.headers.get("x-nexbasket-client", "")[:64],
                 _device(request))
    return Response(status_code=204)


@router.get("/lists/{list_id}", summary="A list with its entries, recently bought and often bought")
def get_list(list_id: int, account: Account, db: DbSession) -> dict[str, Any]:
    row, _ = open_list(db, list_id, account.id)
    open_entries = db.scalars(
        select(Entry).where(Entry.list_id == row.id, Entry.done_at.is_(None)).order_by(Entry.added_at)
    )
    recent = db.scalars(
        select(Entry).where(Entry.list_id == row.id, Entry.done_at.is_not(None)).order_by(Entry.done_at.desc())
        .limit(RECENT * 3)
    )
    # Recently bought: one tile per kind, the newest.
    shown: set[tuple[str, str, str]] = set()
    recent_out = []
    for entry in recent:
        key = (entry.item, entry.variant.casefold(), entry.label.casefold())
        if key in shown:
            continue
        shown.add(key)
        recent_out.append(_entry_out(entry))
        if len(recent_out) >= RECENT:
            break
    often_rows = db.execute(
        select(Entry.item, Entry.variant, Entry.label, func.count().label("n"), func.max(Entry.added_at).label("last"))
        .where(Entry.list_id == row.id)
        .group_by(Entry.item, func.lower(Entry.variant), func.lower(Entry.label))
        .having(func.count() >= 2)
        .order_by(func.count().desc(), func.max(Entry.added_at).desc())
        .limit(OFTEN)
    ).all()
    often = []
    for item, variant, label, n, _last in often_rows:
        sample = db.scalar(
            select(Entry)
            .where(
                Entry.list_id == row.id,
                Entry.item == item,
                func.lower(Entry.variant) == variant.lower(),
                func.lower(Entry.label) == label.lower(),
            )
            .order_by(Entry.added_at.desc())
            .limit(1)
        )
        if sample is not None:
            often.append({**_entry_out(sample), "count": n})
    seen = _seen_at(db, row, account.id)
    return {
        **summary(db, row, account.id),
        "seen_at": seen.isoformat() if seen else None,
        "entries": [_entry_out(entry) for entry in open_entries],
        "recent": recent_out,
        "often": often,
        "items": [_item_out(thing) for thing in _items(db, row.id)],
        "removed": [
            _removal_out(gone)
            for gone in db.scalars(
                select(Removal).where(Removal.list_id == row.id).order_by(Removal.removed_at.desc()).limit(REMOVED)
            )
        ],
    }


@router.post("/lists/{list_id}/seen", summary="This account looked at the list now", status_code=204)
def seen_list(list_id: int, account: Account, db: DbSession) -> Response:
    row, role = open_list(db, list_id, account.id)
    now = utcnow()
    if role == "owner":
        row.owner_seen_at = now
    else:
        member = db.scalar(select(ListMember).where(ListMember.list_id == row.id, ListMember.account_id == account.id))
        if member is not None:
            member.seen_at = now
    db.commit()
    return Response(status_code=204)


# --- entries ----------------------------------------------------------------------------------------------------

#: One thing at a time goes on a list: a step sent again while the first one is still at work must find what that one
#: did. The server runs as one process (``--workers 1``).
_adding = threading.Lock()


def _known_step(db: Session, step_id: str) -> Entry | None:
    """What a step with this id did already: the entry it made, or the one it counted up."""
    step = db.get(CountedStep, step_id)
    return db.get(Entry, step.entry_id if step is not None else step_id)


@router.post("/lists/{list_id}/entries", summary="Put something on the list; the same thing again counts up")
def add_entry(list_id: int, body: EntryIn, request: Request, account: Account, db: DbSession) -> dict[str, Any]:
    with _adding:
        return _add_entry(list_id, body, request, account, db)


def _add_entry(list_id: int, body: EntryIn, request: Request | None, account: AccountRow,
               db: Session) -> dict[str, Any]:
    row, _ = open_list(db, list_id, account.id, "edit")
    if body.id:
        known = _known_step(db, body.id)
        if known is not None:
            if known.list_id != row.id:
                raise error("not_found", "Not found.", 404)
            # The same step once more (an answer that got lost): nothing twice.
            return {"entry": _entry_out(known), "merged": False, "repeated": True}
    now = utcnow()
    open_same = [
        entry
        for entry in db.scalars(select(Entry).where(Entry.list_id == row.id, Entry.done_at.is_(None)))
        if _same_kind(entry, body)
    ]
    if open_same:
        entry = open_same[0]
        add = body.qty if body.qty is not None else 1
        if entry.qty is None:
            entry.qty = 1 + add if not body.unit or body.unit == entry.unit else add
        elif not body.unit or body.unit == entry.unit:
            entry.qty = entry.qty + add
        if body.comment and not entry.comment:
            entry.comment = body.comment
        if body.store and not entry.store:
            entry.store = body.store
        entry.updated_at = now
        db.execute(delete(CountedStep).where(CountedStep.at < now - KEEP_STEPS))
        if body.id:
            db.add(CountedStep(id=body.id, entry_id=entry.id, at=now))
        db.commit()
        _tell(db, row, "entry", account.id, request)
        return {"entry": _entry_out(entry), "merged": True, "repeated": False}
    count = db.scalar(select(func.count()).where(Entry.list_id == row.id, Entry.done_at.is_(None))) or 0
    if count >= MAX_OPEN:
        raise error("too_many_entries", "This list is full.", 409)
    entry = Entry(
        list_id=row.id, item=body.item, variant=body.variant.strip(), label=body.label.strip(),
        own_label=body.own_label,
        icon=body.icon, cat=body.cat, qty=body.qty, unit=body.unit, store=body.store.strip(),
        comment=body.comment.strip(), added_by=account.id, added_at=now, updated_at=now,
    )
    entry.id = body.id or new_uuid()
    db.add(entry)
    _prune(db, row.id)
    # The others who share the list hear it on their iPhones once this person is done.
    announce.note(db, row, account.id, entry.id)
    db.commit()
    _tell(db, row, "entry", account.id, request)
    return {"entry": _entry_out(entry), "merged": False, "repeated": False}


def _entry(db: Session, entry_id: str, account_id: int, need: str = "edit") -> tuple[Entry, BasketList]:
    entry = db.get(Entry, entry_id)
    if entry is None:
        raise error("not_found", "Not found.", 404)
    row, _ = open_list(db, entry.list_id, account_id, need)
    return entry, row


@router.patch("/entries/{entry_id}", summary="Change an entry: quantity, variant, note, store, icon")
def patch_entry(entry_id: str, body: EntryPatch, request: Request, account: Account, db: DbSession) -> dict[str, Any]:
    entry, row = _entry(db, entry_id, account.id)
    for field in ("item", "variant", "label", "own_label", "icon", "cat", "unit", "store", "comment"):
        value = getattr(body, field)
        if value is not None:
            setattr(entry, field, value.strip() if isinstance(value, str) else value)
    if body.clear_qty:
        entry.qty = None
    elif body.qty is not None:
        entry.qty = body.qty or None
    entry.updated_at = utcnow()
    db.commit()
    _tell(db, row, "entry", account.id, request)
    return _entry_out(entry)


@router.post("/entries/{entry_id}/done", summary="Bought")
def done_entry(entry_id: str, request: Request, account: Account, db: DbSession) -> dict[str, Any]:
    entry, row = _entry(db, entry_id, account.id)
    if entry.done_at is None:
        entry.done_at = utcnow()
        entry.done_by = account.id
        db.add(Purchase(list_id=row.id, entry_id=entry.id, item=entry.item, variant=entry.variant, label=entry.label,
                        own_label=entry.own_label, icon=entry.icon, cat=entry.cat, qty=entry.qty, unit=entry.unit,
                        by=account.id, at=entry.done_at, added_by=entry.added_by, added_at=entry.added_at))
        db.commit()
        _tell(db, row, "entry", account.id, request)
    return _entry_out(entry)


@router.post("/entries/{entry_id}/undone", summary="Not bought after all, or wanted again")
def undone_entry(entry_id: str, request: Request, account: Account, db: DbSession) -> dict[str, Any]:
    entry, row = _entry(db, entry_id, account.id)
    if entry.done_at is not None:
        now = utcnow()
        if now - entry.done_at < UNDO_PURCHASE:
            db.execute(delete(Purchase).where(Purchase.entry_id == entry.id, Purchase.at >= entry.done_at))
        else:
            # Bought and wanted anew: for the others it is new on the list, put there by this person now.
            entry.added_by, entry.added_at = account.id, now
            announce.note(db, row, account.id, entry.id)
        entry.done_at = None
        entry.done_by = None
        entry.updated_at = now
        db.commit()
        _tell(db, row, "entry", account.id, request)
    return _entry_out(entry)


@router.delete("/entries/{entry_id}", summary="Take an entry off the list", status_code=204)
def delete_entry(entry_id: str, request: Request, account: Account, db: DbSession) -> Response:
    entry, row = _entry(db, entry_id, account.id)
    if entry.done_at is None:
        db.add(Removal(list_id=row.id, item=entry.item, variant=entry.variant, label=entry.label,
                       own_label=entry.own_label, icon=entry.icon, cat=entry.cat, qty=entry.qty, unit=entry.unit,
                       added_by=entry.added_by, added_at=entry.added_at, removed_by=account.id))
    db.delete(entry)
    db.commit()
    _tell(db, row, "entry", account.id, request)
    return Response(status_code=204)


class EntryMove(BaseModel):
    list_id: int


@router.post("/entries/{entry_id}/move", summary="Move an open entry to another list (the same thing there counts up)")
def move_entry(entry_id: str, body: EntryMove, request: Request, account: Account,
               db: DbSession) -> dict[str, Any]:
    entry, row = _entry(db, entry_id, account.id)
    target, _ = open_list(db, body.list_id, account.id, "edit")
    if target.id == row.id or entry.done_at is not None:
        return _entry_out(entry)
    same = [one for one in db.scalars(select(Entry).where(Entry.list_id == target.id, Entry.done_at.is_(None)))
            if one.item == entry.item and one.variant.casefold() == entry.variant.casefold()
            and one.label.casefold() == entry.label.casefold()]
    now = utcnow()
    if same:
        kept = same[0]
        if not entry.unit or entry.unit == kept.unit:
            kept.qty = (kept.qty or 1) + (entry.qty or 1)
        kept.comment = kept.comment or entry.comment
        kept.store = kept.store or entry.store
        kept.updated_at = now
        db.delete(entry)
    else:
        count = db.scalar(select(func.count()).where(Entry.list_id == target.id, Entry.done_at.is_(None))) or 0
        if count >= MAX_OPEN:
            raise error("too_many_entries", "This list is full.", 409)
        entry.list_id = target.id
        # For the others on that list it is new, put there by whoever moved it.
        entry.added_by, entry.added_at = account.id, now
        entry.updated_at = now
        announce.note(db, target, account.id, entry.id)
        kept = entry
    db.commit()
    _tell(db, row, "entry", account.id, request)
    _tell(db, target, "entry", account.id, request)
    return _entry_out(kept)


@router.post("/lists/{list_id}/done", summary="Clear the bought ones from 'recently bought'", status_code=204)
def clear_recent(list_id: int, request: Request, account: Account, db: DbSession) -> Response:
    row, _ = open_list(db, list_id, account.id, "edit")
    db.execute(delete(Entry).where(Entry.list_id == row.id, Entry.done_at.is_not(None)))
    db.commit()
    _tell(db, row, "entry", account.id, request)
    return Response(status_code=204)


# --- learned words ----------------------------------------------------------------------------------------------


def _learned_out(word: LearnedWord, db: Session) -> dict[str, Any]:
    by = db.get(AccountRow, word.by) if word.by else None
    return {"word": word.word, "item": word.item, "variant": word.variant, "icon": word.icon, "cat": word.cat,
            "by": _person(by), "at": word.at.isoformat()}


@router.get("/learned", summary="Words this server learned")
def learned(account: Account, db: DbSession) -> list[dict[str, Any]]:
    del account
    return [_learned_out(word, db) for word in db.scalars(select(LearnedWord).order_by(LearnedWord.at.desc()))]


@router.put("/learned", summary="Learn a word: from now on it gets this item and icon on every list")
def learn(body: LearnIn, account: Account, db: DbSession) -> dict[str, Any]:
    key = " ".join(body.word.casefold().split())
    word = db.get(LearnedWord, key)
    if word is None:
        word = LearnedWord(word=key)
        db.add(word)
    word.item, word.variant, word.icon, word.cat = body.item, body.variant, body.icon, body.cat
    word.by, word.at = account.id, utcnow()
    db.commit()
    return _learned_out(word, db)


@router.delete("/learned/{word}", summary="Forget a learned word", status_code=204)
def forget(word: str, account: Account, db: DbSession) -> Response:
    del account
    db.execute(delete(LearnedWord).where(LearnedWord.word == " ".join(word.casefold().split())))
    db.commit()
    return Response(status_code=204)


# --- a list's own things ------------------------------------------------------------------------------------------


def _taken(db: Session, list_id: int, name: str, but: int | None = None) -> bool:
    return any(
        thing.id != but and thing.name.casefold() == name.casefold()
        for thing in db.scalars(select(ListItem).where(ListItem.list_id == list_id))
    )


@router.post("/lists/{list_id}/items", summary="A thing of this list's own", status_code=201)
def add_item(list_id: int, body: ListItemIn, request: Request, account: Account, db: DbSession) -> dict[str, Any]:
    row, _ = open_list(db, list_id, account.id, "edit")
    name = " ".join(body.name.split())
    if _taken(db, row.id, name):
        raise error("item_exists", "This list has this thing already.", 409)
    if (db.scalar(select(func.count()).where(ListItem.list_id == row.id)) or 0) >= MAX_ITEMS:
        raise error("too_many_items", "This list has too many things of its own.", 409)
    thing = ListItem(list_id=row.id, name=name, icon=body.icon, cat=body.cat, made_by=account.id)
    db.add(thing)
    db.commit()
    _tell(db, row, "entry", account.id, request)
    return _item_out(thing)


def _thing(db: Session, item_id: int, account_id: int) -> tuple[ListItem, BasketList]:
    thing = db.get(ListItem, item_id)
    if thing is None:
        raise error("not_found", "Not found.", 404)
    row, _ = open_list(db, thing.list_id, account_id, "edit")
    return thing, row


@router.patch("/list-items/{item_id}", summary="Rename a thing of a list, or give it another icon or department")
def patch_item(item_id: int, body: ListItemPatch, request: Request, account: Account, db: DbSession) -> dict[str, Any]:
    thing, row = _thing(db, item_id, account.id)
    if body.name is not None:
        name = " ".join(body.name.split())
        if _taken(db, row.id, name, but=thing.id):
            raise error("item_exists", "This list has this thing already.", 409)
        thing.name = name
    if body.icon is not None:
        thing.icon = body.icon
    if body.cat is not None:
        thing.cat = body.cat
    db.commit()
    _tell(db, row, "entry", account.id, request)
    return _item_out(thing)


@router.delete("/list-items/{item_id}", summary="A thing of a list no more (its entries and statistics stay)",
               status_code=204)
def remove_item(item_id: int, request: Request, account: Account, db: DbSession) -> Response:
    thing, row = _thing(db, item_id, account.id)
    db.delete(thing)
    db.commit()
    _tell(db, row, "entry", account.id, request)
    return Response(status_code=204)


# --- statistics -------------------------------------------------------------------------------------------------


def _parse_time(value: str | None, field: str) -> datetime | None:
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        raise error("bad_time", f"{field} is no point in time.", 422) from None
    if moment.tzinfo is None:
        raise error("bad_time", f"{field} needs its offset.", 422)
    return moment


def _stats(db: Session, list_ids: list[int], since: datetime | None, until: datetime | None) -> dict[str, Any]:
    """What happened on these lists in a span: every purchase (with who put it on), every entry put on and every one
    taken off without being bought, and the people behind them. Put on counts open entries, purchases and removals by
    the time they were put on; an entry bought, put back and open again counts once."""

    def span(query: Any, column: Any) -> Any:
        if since is not None:
            query = query.where(column >= since)
        if until is not None:
            query = query.where(column < until)
        return query

    rows = list(db.scalars(span(select(Purchase).where(Purchase.list_id.in_(list_ids)), Purchase.at)
                           .order_by(Purchase.at).limit(MAX_PURCHASES)))
    first, last = db.execute(
        select(func.min(Purchase.at), func.max(Purchase.at)).where(Purchase.list_id.in_(list_ids))
    ).one()
    removed = list(db.scalars(span(select(Removal).where(Removal.list_id.in_(list_ids)), Removal.removed_at)
                              .order_by(Removal.removed_at).limit(MAX_PURCHASES)))
    added: list[dict[str, Any]] = []
    counted: set[str] = set()

    def put_on(at: datetime, by: int | None, list_id: int, thing: Any) -> None:
        added.append({"at": at.isoformat(), "by": by, "list_id": list_id, "item": thing.item, "label": thing.label,
                      "own_label": thing.own_label, "variant": thing.variant, "icon": thing.icon})

    for p in db.scalars(span(select(Purchase).where(Purchase.list_id.in_(list_ids), Purchase.added_at.is_not(None)),
                             Purchase.added_at).limit(MAX_PURCHASES)):
        counted.add(p.entry_id)
        put_on(p.added_at, p.added_by, p.list_id, p)
    for entry in db.scalars(span(select(Entry).where(Entry.list_id.in_(list_ids), Entry.done_at.is_(None)),
                                 Entry.added_at).limit(MAX_PURCHASES)):
        if entry.id not in counted:
            put_on(entry.added_at, entry.added_by, entry.list_id, entry)
    for r in db.scalars(span(select(Removal).where(Removal.list_id.in_(list_ids)), Removal.added_at)
                        .limit(MAX_PURCHASES)):
        put_on(r.added_at, r.added_by, r.list_id, r)
    added.sort(key=lambda one: one["at"])

    ids = {p.by for p in rows} | {p.added_by for p in rows} | {r.removed_by for r in removed}
    ids |= {one["by"] for one in added}
    people = {}
    for person_id in ids - {None}:
        person = _person(db.get(AccountRow, person_id))
        if person:
            people[str(person_id)] = person
    return {
        "first": first.isoformat() if first else None,
        "last": last.isoformat() if last else None,
        "total": db.scalar(select(func.count()).where(Purchase.list_id.in_(list_ids))) or 0,
        "people": people,
        "purchases": [
            {"at": p.at.isoformat(), "list_id": p.list_id, "item": p.item, "variant": p.variant, "label": p.label,
             "own_label": p.own_label, "icon": p.icon, "cat": p.cat, "qty": p.qty, "unit": p.unit, "by": p.by,
             "added_by": p.added_by}
            for p in rows
        ],
        "added": added,
        "removed": [
            {"at": r.removed_at.isoformat(), "list_id": r.list_id, "by": r.removed_by, "added_by": r.added_by,
             "item": r.item, "variant": r.variant, "label": r.label, "own_label": r.own_label, "icon": r.icon}
            for r in removed
        ],
    }


@router.get("/lists/{list_id}/stats", summary="What happened on a list: purchases, entries put on and taken off")
def stats(list_id: int, account: Account, db: DbSession, start: str | None = None,
          end: str | None = None) -> dict[str, Any]:
    """``start`` and ``end`` are points in time with their offset (the reader's year begins at its own midnight);
    without them, everything. The interface counts months, weekdays and the year in the reader's time zone."""
    row, _ = open_list(db, list_id, account.id)
    return _stats(db, [row.id], _parse_time(start, "start"), _parse_time(end, "end"))


@router.get("/stats", summary="The same over every list this account sees")
def all_stats(account: Account, db: DbSession, start: str | None = None, end: str | None = None) -> dict[str, Any]:
    since, until = _parse_time(start, "start"), _parse_time(end, "end")
    ids = list(db.scalars(accessible(account.id)))
    return _stats(db, ids, since, until)


# --- favourites -------------------------------------------------------------------------------------------------


def _favorite_out(row: Favorite) -> dict[str, Any]:
    return {"id": row.id, "list_id": row.list_id, "item": row.item, "variant": row.variant, "label": row.label,
            "own_label": row.own_label,
            "icon": row.icon, "cat": row.cat, "at": row.at.isoformat()}


@router.get("/favorites", summary="This account's favourites, the newest last")
def favorites(account: Account, db: DbSession) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(Favorite)
        .where(Favorite.account_id == account.id,
               or_(Favorite.list_id.is_(None), Favorite.list_id.in_(accessible(account.id))))
        .order_by(Favorite.at, Favorite.id)
    )
    return [_favorite_out(row) for row in rows]


@router.put("/favorites", summary="Mark something as a favourite (again: nothing changes)")
def add_favorite(body: FavoriteIn, account: Account, db: DbSession) -> dict[str, Any]:
    label = body.label.strip()
    if body.list_id is not None:
        open_list(db, body.list_id, account.id)
    found = db.scalar(
        select(Favorite).where(
            Favorite.account_id == account.id,
            Favorite.list_id.is_(None) if body.list_id is None else Favorite.list_id == body.list_id,
            Favorite.item == body.item,
            func.lower(Favorite.variant) == body.variant.strip().lower(),
            func.lower(Favorite.label) == label.lower(),
        )
    )
    if found is not None:
        return _favorite_out(found)
    count = db.scalar(select(func.count()).where(Favorite.account_id == account.id)) or 0
    if count >= MAX_FAVORITES:
        raise error("too_many_favorites", "You have too many favourites.", 409)
    row = Favorite(account_id=account.id, list_id=body.list_id, item=body.item, variant=body.variant.strip(),
                   label=label,
                   own_label=body.own_label, icon=body.icon, cat=body.cat)
    db.add(row)
    db.commit()
    return _favorite_out(row)


@router.delete("/favorites/{favorite_id}", summary="No longer a favourite", status_code=204)
def remove_favorite(favorite_id: int, account: Account, db: DbSession) -> Response:
    row = db.get(Favorite, favorite_id)
    if row is None or row.account_id != account.id:
        raise error("not_found", "Not found.", 404)
    db.delete(row)
    db.commit()
    return Response(status_code=204)


# --- live -------------------------------------------------------------------------------------------------------

#: A comment line this often keeps proxies from closing a quiet stream.
PING_SECONDS = 20


@router.get("/events", summary="Server-Sent Events: which list changed")
async def events(request: Request, account: Account) -> StreamingResponse:
    account_id = account.id

    async def stream() -> AsyncIterator[str]:
        pair = live.subscribe(account_id)
        _loop, queue = pair
        try:
            yield "retry: 3000\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    text = await asyncio.wait_for(queue.get(), PING_SECONDS)
                except TimeoutError:
                    # The account may have been blocked meanwhile: the stream ends with it.
                    with SessionLocal() as db:
                        row = db.get(AccountRow, account_id)
                        if row is None or row.blocked_at is not None or row.deleted_at is not None:
                            break
                    yield ": ping\n\n"
                    continue
                yield f"data: {text}\n\n"
        finally:
            with contextlib.suppress(Exception):
                live.unsubscribe(account_id, pair)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

