"""Where the widgets of a paired device hear that something changed (``services/widget_push.py``; the rows of the
shared module geraete, ``GeraeteStore``)."""

from __future__ import annotations

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base


class WidgetPush(Base):
    """The relay's ticket for the widgets of one device (WidgetKit has a push token of its own, apart from the one for
    notifications). It goes with the device: disconnected, or its account gone, there is no row."""

    __tablename__ = "widget_push"

    device_id: Mapped[int] = mapped_column(ForeignKey("app_devices.id", ondelete="CASCADE"), primary_key=True,
                                           autoincrement=False)
    account_id: Mapped[int] = mapped_column(Integer, index=True)
    ticket: Mapped[str] = mapped_column(String(2000))
    #: What the widgets show since they last heard of a change (the mark of ``widget_push.picture``); empty: not known.
    shown: Mapped[str] = mapped_column(String(64), default="")
