"""The shopping lists: lists, who may use them, the entries on them and the words the server learned.

An entry keeps what the interface recognised when it was typed (item, variant, icon, department) next to the label
as typed, so the tile looks the same on every device and in every language; the catalog itself ships with the
interface. Bought entries stay (``done_at``) and feed "recently bought" and "often"; old ones are pruned.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, UtcDateTime, new_uuid, utcnow

#: Roles on a list. The owner is the account that made it; members edit or only look.
ROLE_EDIT = "edit"
ROLE_VIEW = "view"


class BasketList(Base):
    __tablename__ = "lists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    #: Its symbol: a lucide name of the ui kit's catalogue (``shopping-cart``, ``house`` ...). Lists of the first test
    #: days carry a food icon here; the interface shows the default for any name it does not know.
    icon: Mapped[str] = mapped_column(String(40), default="shopping-cart")
    #: Its colour: one of the twelve fixed ones (``LIST_COLORS``), an own one as ``#rrggbb``, or ``''`` for none.
    color: Mapped[str] = mapped_column(String(16), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    #: When the owner last opened it; members keep theirs in ``list_members``.
    owner_seen_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)


class ListMember(Base):
    __tablename__ = "list_members"
    __table_args__ = (UniqueConstraint("list_id", "account_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(8), default=ROLE_EDIT)
    added_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    seen_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)


class Entry(Base):
    __tablename__ = "entries"
    __table_args__ = (Index("ix_entries_list_done", "list_id", "done_at"),)

    #: Made by the device that typed it, so a step repeated after a lost answer adds nothing twice.
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"), index=True)
    #: Catalog key of the item ("cheese"), "" for free text.
    item: Mapped[str] = mapped_column(String(40), default="")
    #: Catalog key of the variant ("blue"), or the typed variant of the person ("Ziegen"), or "".
    variant: Mapped[str] = mapped_column(String(80), default="")
    label: Mapped[str] = mapped_column(String(120))
    #: The label is the person's own words ("Semmeln"); otherwise the reader's language names the item.
    own_label: Mapped[bool] = mapped_column(Boolean, default=False)
    icon: Mapped[str] = mapped_column(String(40), default="other")
    #: Department, for the order of the tiles.
    cat: Mapped[str] = mapped_column(String(20), default="other")
    qty: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(8), default="")
    store: Mapped[str] = mapped_column(String(40), default="")
    comment: Mapped[str] = mapped_column(String(500), default="")
    added_by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    added_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    done_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    done_by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)


class CountedStep(Base):
    """The id of a step that made no entry of its own because the same thing was on the list already and counted up.
    Without it, the same step sent again after a lost answer would count up once more. It goes with the entry it
    counted up, or after ``KEEP_STEPS`` (``routers/lists.py``)."""

    __tablename__ = "counted_steps"

    #: As the device or program sent it.
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    entry_id: Mapped[str] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class Announcement(Base):
    """Something put on a shared list that the others have not been told about yet (``services/announce.py``): who
    put it there and when. It waits here for the person to finish, so a restart loses nothing. ``entry_id`` is no
    foreign key: an entry taken off again still says when the person was last at it."""

    __tablename__ = "announcements"
    __table_args__ = (Index("ix_announcements_list_by", "list_id", "by"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"))
    by: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    entry_id: Mapped[str] = mapped_column(String(36))
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class LearnedWord(Base):
    """A word the catalog did not know, given an item by somebody: it counts for every list on this server."""

    __tablename__ = "learned_words"

    word: Mapped[str] = mapped_column(String(80), primary_key=True)
    item: Mapped[str] = mapped_column(String(40), default="")
    variant: Mapped[str] = mapped_column(String(80), default="")
    icon: Mapped[str] = mapped_column(String(40), default="other")
    cat: Mapped[str] = mapped_column(String(20), default="other")
    by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class Favorite(Base):
    """Something an account marked as a favourite: it stands first in the quick selection. A favourite of a
    catalogue item counts on every list of the account; one of the list's own things (``list_id``) only there, so
    nobody outside that list ever meets it, not even on a list shared with the same account."""

    __tablename__ = "favorites"
    __table_args__ = (
        UniqueConstraint("account_id", "list_id", "item", "variant", "label", name="uq_favorite_in_list"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    list_id: Mapped[int | None] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"), nullable=True, index=True)
    item: Mapped[str] = mapped_column(String(40), default="")
    variant: Mapped[str] = mapped_column(String(80), default="")
    label: Mapped[str] = mapped_column(String(120))
    own_label: Mapped[bool] = mapped_column(Boolean, default=False)
    icon: Mapped[str] = mapped_column(String(40), default="other")
    cat: Mapped[str] = mapped_column(String(20), default="other")
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class ListItem(Base):
    """A thing of one list's own ("Luftballons" on the party list): offered in its quick selection and found while
    typing there, seen by the members of that list only. ``icon`` is a food icon ("cheese") or a symbol of the kit
    with a colour ("l:gift:berry")."""

    __tablename__ = "list_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    icon: Mapped[str] = mapped_column(String(40), default="other")
    cat: Mapped[str] = mapped_column(String(20), default="other")
    made_by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class Purchase(Base):
    """One thing bought, for the statistics of its list. Written when an entry is ticked off and kept when the entry
    goes (cleared, pruned, put back later); taken back only when the tick was a slip (``UNDO_PURCHASE``)."""

    __tablename__ = "purchases"
    __table_args__ = (Index("ix_purchases_list_at", "list_id", "at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"))
    entry_id: Mapped[str] = mapped_column(String(36), default="", index=True)
    item: Mapped[str] = mapped_column(String(40), default="")
    variant: Mapped[str] = mapped_column(String(80), default="")
    label: Mapped[str] = mapped_column(String(120))
    own_label: Mapped[bool] = mapped_column(Boolean, default=False)
    icon: Mapped[str] = mapped_column(String(40), default="other")
    cat: Mapped[str] = mapped_column(String(20), default="other")
    qty: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(8), default="")
    by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    #: Who put it on the list and when; kept since 22.12.2026, empty for what was bought before.
    added_by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    added_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)


class Removal(Base):
    """An open entry taken off a list without being bought: who put it on and when, who took it off and when. Shown
    in the list's history; kept as long as bought entries (``KEEP_DONE_DAYS``)."""

    __tablename__ = "removals"
    __table_args__ = (Index("ix_removals_list_at", "list_id", "removed_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("lists.id", ondelete="CASCADE"))
    item: Mapped[str] = mapped_column(String(40), default="")
    variant: Mapped[str] = mapped_column(String(80), default="")
    label: Mapped[str] = mapped_column(String(120))
    own_label: Mapped[bool] = mapped_column(Boolean, default=False)
    icon: Mapped[str] = mapped_column(String(40), default="other")
    cat: Mapped[str] = mapped_column(String(20), default="other")
    qty: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(8), default="")
    added_by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    added_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    removed_by: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    removed_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
