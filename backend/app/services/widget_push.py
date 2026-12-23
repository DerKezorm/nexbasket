"""The widgets of the iPhone and iPad app follow without the app being woken: WidgetKit's own push (iOS 26), through the
shared module geraete (``nexgeraete.WidgetPushes``: when, how often and to whom one goes, the ticket of a device at
``PUT /api/app/1/widgets/push``). nexbasket's own part is here: what its widgets show of an account (``picture``) and
where it hears that something changed (``live.CHANGED``). The rows are ``GeraeteStore``'s (``models_widget.py``).

It stands beside the silent nudge ``changed`` (``services/nudge.py``), which wakes the app: "Background sync" switched
off on a device counts for both.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any

from sqlalchemy import or_, select

from ..models_basket import ROLE_VIEW, BasketList, Entry, ListMember
from ..vendor import nexgeraete
from . import geraete, live

#: How many of the things bought last a widget shows ("Buy again").
RECENT = 8


def picture(store: geraete.GeraeteStore, account_id: Any) -> list[Any]:
    """What the widgets of this account show: what is open on its lists and was bought last, the lists' names, symbols
    and colours. Not a note, a shop, "seen" or a word learned: the widgets need not hear of those."""
    db = store.db
    member = {one.list_id: one.role for one in
              db.scalars(select(ListMember).where(ListMember.account_id == account_id))}
    lists = db.scalars(select(BasketList).where(or_(BasketList.owner_id == account_id, BasketList.id.in_(member)))
                       .order_by(BasketList.id)).all()

    def thing(entry: Entry) -> list[Any]:
        return [entry.id, entry.label, entry.own_label, entry.item, entry.variant, entry.icon, entry.cat, entry.qty,
                entry.unit]

    found = []
    for row in lists:
        there = db.scalars(select(Entry).where(Entry.list_id == row.id, Entry.done_at.is_(None))
                           .order_by(Entry.added_at, Entry.id))
        bought = db.scalars(select(Entry).where(Entry.list_id == row.id, Entry.done_at.is_not(None))
                            .order_by(Entry.done_at.desc(), Entry.id).limit(RECENT))
        found.append([row.id, row.name, row.icon, row.color, member.get(row.id) == ROLE_VIEW,
                      [thing(entry) for entry in there], [thing(entry) for entry in bought]])
    return found


#: The one of this server: its routes come with ``routers/geraete.py``, ``main`` starts its beat.
WIDGETS = nexgeraete.WidgetPushes(geraete.CONFIG, contextmanager(geraete.store), picture, send=geraete.send,
                                  kind=geraete.CHANGED)

#: Bound once: ``live`` calls it on every change with the accounts and the paired device that made it.
note = WIDGETS.note
if note not in live.CHANGED:
    live.CHANGED.append(note)


__all__ = ["RECENT", "WIDGETS", "note", "picture"]
