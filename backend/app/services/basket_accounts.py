"""What the shopping lists tell the accounts side (``account_cleanup``).

Counting: the lists an account owns, the open entries on them and how many of them are shared. When an account is
removed for good (30 days after deleting), its own lists go with their entries, members, things and statistics, and it
leaves the lists of others; its favourites go. Its entries on the lists of others stay; "added by" then names nobody.
"""

from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..models_basket import Announcement, BasketList, Entry, Favorite, ListItem, ListMember, Purchase, Removal
from . import account_cleanup, schluessel_store


def _count(db: Session, account_id: int) -> account_cleanup.Counts:
    own = select(BasketList.id).where(BasketList.owner_id == account_id)
    lists = db.scalar(select(func.count()).select_from(own.subquery())) or 0
    entries = db.scalar(select(func.count()).select_from(Entry).where(Entry.list_id.in_(own), Entry.done_at.is_(None)))
    shared = db.scalar(select(func.count(func.distinct(ListMember.list_id))).where(ListMember.list_id.in_(own)))
    return account_cleanup.Counts(lists=lists, entries=entries or 0, shared=shared or 0)


def _purged(db: Session, account_id: int) -> None:
    own = [row.id for row in db.scalars(select(BasketList).where(BasketList.owner_id == account_id))]
    if own:
        db.execute(delete(Announcement).where(Announcement.list_id.in_(own)))
        db.execute(delete(Entry).where(Entry.list_id.in_(own)))
        db.execute(delete(ListMember).where(ListMember.list_id.in_(own)))
        db.execute(delete(ListItem).where(ListItem.list_id.in_(own)))
        db.execute(delete(Purchase).where(Purchase.list_id.in_(own)))
        db.execute(delete(Removal).where(Removal.list_id.in_(own)))
        db.execute(delete(Favorite).where(Favorite.list_id.in_(own)))
        schluessel_store.forget_lists(db, own)
        db.execute(delete(BasketList).where(BasketList.id.in_(own)))
    db.execute(delete(Announcement).where(Announcement.by == account_id))
    db.execute(delete(ListMember).where(ListMember.account_id == account_id))
    db.execute(delete(Favorite).where(Favorite.account_id == account_id))


_registered = False


def register() -> None:
    global _registered
    if _registered:
        return
    _registered = True
    account_cleanup.register_counter(_count)
    account_cleanup.on_purged(_purged)
