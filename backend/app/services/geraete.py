"""nexbasket's paired devices through the shared module geraete (``app/vendor/nexgeraete``): the app's ``AppConfig``
and the ``Store`` over its own tables ``app_devices``, ``app_pairings``, ``app_codes`` and ``app_gone_siblings``.

**A new app, no rows of before.** nexbasket never paired a device: there is no published app and no older form, so the
module's form ``nex`` is the only one, no kind is "legacy". Keys begin with ``nbd_``; only their SHA-256 is kept.

**Two switches** of the operator under Server › Connections: ``app_enabled`` ("Allow the iPhone app") and
``app_pairing_allowed`` ("Pair new devices"), both on from the start.

**Push.** nexbasket's own kinds: ``added``, somebody else put things on a list this account shares (collected and
told in one line once that person is done, ``services/announce.py``; never for a list the account keeps quiet,
``quiet_lists`` in its preferences), and the silent ``changed`` (``services/nudge.py``).
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import SessionLocal
from ..models import OPERATOR, Account, AppCode, AppDevice, AppGoneSibling, AppPairing
from ..models_widget import WidgetPush
from ..security import account_out
from ..vendor import nexgeraete
from ..vendor.nexgeraete import (
    VIA_ICLOUD,
    ConnectCode,
    Device,
    DeviceChange,
    Holder,
    NewDevice,
    NewPairing,
    Pairing,
    PushKind,
    PushState,
    WidgetTicket,
)
from . import settings_service, totp

logger = logging.getLogger("nexbasket.devices")

#: The start of a device key.
KEY_PREFIX = "nbd_"
#: The operator's switches, under nexbasket's settings.
SETTINGS = {nexgeraete.SWITCH_APP: "app_enabled", nexgeraete.SWITCH_PAIRING: "app_pairing_allowed"}
#: Used pairings and codes are kept a day, then they go at the next new one.
KEEP_USED = timedelta(days=1)

ADDED = "added"
#: Somebody else put something on a list this account shares (``services/announce.py``).
ADDED_KIND = PushKind(
    id=ADDED,
    title={"de": "Neues auf geteilten Listen", "en": "New on shared lists",
           "fr": "Nouveautés sur les listes partagées"},
    hint={"de": "Wenn jemand anderes etwas auf eine geteilte Liste setzt. Gesammelt in einer Mitteilung, ein paar "
                "Minuten nach dem letzten Artikel.",
          "en": "When somebody else puts something on a shared list. Collected into one notification, a few minutes "
                "after the last item.",
          "fr": "Quand quelqu’un d’autre met quelque chose sur une liste partagée. Regroupé en une notification, "
                "quelques minutes après le dernier article."},
)

CHANGED = "changed"
#: The silent nudge: something on a list the account sees changed, the app syncs in the background and its widgets
#: follow (``services/nudge.py``). Nothing shows on the device.
CHANGED_KIND = PushKind(
    id=CHANGED,
    title={"de": "Abgleich im Hintergrund", "en": "Background sync",
           "fr": "Synchronisation en arrière-plan"},
    hint={"de": "Holt Änderungen sofort aufs Gerät und in die Widgets, ohne etwas anzuzeigen.",
          "en": "Brings changes to the device and its widgets at once without showing anything.",
          "fr": "Apporte aussitôt les modifications à l’appareil et à ses widgets, sans rien afficher."},
)

#: How many things the line names; the rest is "and 12 more".
NAMED = 3

WORDS = {
    "de": {"one": "{name} hat {things} auf {list} gesetzt.", "and": " und ", "more": "{count} weitere"},
    "en": {"one": "{name} put {things} on {list}.", "and": " and ", "more": "{count} more"},
    "fr": {"one": "{name} a mis {things} sur {list}.", "and": " et ", "more": "{count} autres"},
}


class Hooks:
    """What the module's routes post to the relay with and what time they see. In production the relay itself and the
    clock; the contract tests put their recorder here and move the clock on (``tests/nexgeraete_adapter.py``)."""

    send: Callable[[str, dict[str, Any]], int] | None = None
    offset: timedelta = timedelta(0)
    #: Who else hears of every new device before the mail (the contract tests).
    listeners: ClassVar[list[Callable[[Holder, Device], None]]] = []


def send(url: str, body: dict[str, Any]) -> int:
    return (Hooks.send or nexgeraete.push.post)(url, body)


def clock() -> datetime:
    return datetime.now(UTC) + Hooks.offset


def relay_url() -> str:
    """The relay's address (``NEXBASKET_PUSH_RELAY``); empty: the operator wants nothing to go out."""
    return get_settings().push_relay.strip().rstrip("/")


def server_id() -> str:
    """A fixed mark of this server that every notification names, so that the app finds the account it belongs to: a
    keyed hash, nothing to learn from it."""
    secret = get_settings().resolved_secret_key().encode("utf-8")
    return hmac.new(secret, b"nexbasket-server-id", hashlib.sha256).hexdigest()[:16]


CONFIG = nexgeraete.AppConfig(
    app="nexbasket",
    scheme="nexbasket",
    token_prefix=KEY_PREFIX,
    form=nexgeraete.FORM_NEX,
    app_store_url="",
    relay_url=relay_url,
    push_info="nexbasket-push-v1",
    kinds=(ADDED_KIND, CHANGED_KIND),
    legacy_kinds=(),
    server_id=server_id,
)


def _kinds(raw: Any) -> dict[str, bool]:
    return {str(key): bool(value) for key, value in raw.items()} if isinstance(raw, dict) else {}


def device_of(row: AppDevice) -> Device:
    push = None
    if row.push_ticket and row.push_key:
        understands = tuple(row.push_understands) if isinstance(row.push_understands, list) else None
        push = PushState(row.push_ticket, row.push_key, understands)
    return Device(
        id=row.id,
        account_id=row.account_id,
        name=row.name,
        kind=row.kind or "ios",
        model=row.model,
        system=row.system,
        app_version=row.app_version,
        via=row.via,
        created_at=row.created_at,
        last_seen_at=row.last_seen_at,
        push=push,
        kinds=_kinds(row.push_kinds),
    )


def describe(row: AppDevice) -> str:
    """The device in one line for the account module's lists: "Kims iPhone (iPhone 17)"."""
    return nexgeraete.describe(device_of(row))


def _pairing(row: AppPairing | None) -> Pairing | None:
    if row is None:
        return None
    return Pairing(id=row.id, account_id=row.account_id, secret_hash=row.secret_hash, code_hash=row.code_hash,
                   created_at=row.created_at, expires_at=row.expires_at, used_at=row.used_at, device_id=row.device_id)


class GeraeteStore:
    """The module's ``Store`` over nexbasket's tables and settings. One session, one transaction per request."""

    def __init__(self, db: Session) -> None:
        self.db = db

    # --- Devices ------------------------------------------------------------------------------------------------

    def _row(self, device_id: Any) -> AppDevice | None:
        return self.db.get(AppDevice, int(device_id)) if str(device_id).isdigit() else None

    def devices_of(self, account_id: Any) -> list[Device]:
        if not str(account_id).isdigit():
            return []
        rows = self.db.scalars(select(AppDevice).where(AppDevice.account_id == int(account_id))
                               .order_by(AppDevice.created_at.desc(), AppDevice.id.desc()))
        return [device_of(row) for row in rows]

    def device(self, device_id: Any) -> Device | None:
        row = self._row(device_id)
        return device_of(row) if row is not None else None

    def device_by_hash(self, token_hash: str) -> Device | None:
        row = self.db.scalar(select(AppDevice).where(AppDevice.key_hash == token_hash))
        return device_of(row) if row is not None else None

    def add_device(self, new: NewDevice) -> Device:
        row = AppDevice(account_id=int(new.account_id), name=new.name[: CONFIG.name_max], key_hash=new.token_hash,
                        created_at=new.created_at, kind=new.kind, model=new.model, system=new.system,
                        app_version=new.app_version, via=new.via)
        self.db.add(row)
        self.db.flush()
        return device_of(row)

    def change_device(self, device_id: Any, change: DeviceChange) -> Device:
        row = self._row(device_id)
        if row is None:
            raise nexgeraete.DeviceRefused("not_found")
        for name in ("name", "model", "system", "app_version"):
            value = getattr(change, name)
            if value is not None:
                setattr(row, name, value)
        self.db.flush()
        return device_of(row)

    def remove_device(self, device_id: Any) -> None:
        """A device that came in over iCloud leaves the moment it was made in ``app_gone_siblings`` (G33), for the
        limit of new devices per hour."""
        row = self._row(device_id)
        if row is None:
            return
        if row.via == VIA_ICLOUD and row.created_at is not None:
            self.db.execute(delete(AppGoneSibling).where(AppGoneSibling.created_at < clock() - timedelta(hours=1)))
            self.db.add(AppGoneSibling(account_id=row.account_id, created_at=row.created_at))
        self.db.execute(delete(AppDevice).where(AppDevice.id == row.id))
        self.db.flush()

    def sibling_times(self, account_id: Any, since: datetime) -> list[datetime]:
        """When each device of the account that came in over iCloud at or after ``since`` was made, the disconnected
        ones included (G33)."""
        if not str(account_id).isdigit():
            return []
        living = self.db.scalars(select(AppDevice.created_at).where(
            AppDevice.account_id == int(account_id), AppDevice.via == VIA_ICLOUD, AppDevice.created_at >= since))
        gone = self.db.scalars(select(AppGoneSibling.created_at).where(
            AppGoneSibling.account_id == int(account_id), AppGoneSibling.created_at >= since))
        return [*living, *gone]

    def touch(self, device_id: Any, when: datetime) -> None:
        if str(device_id).isdigit():
            self.db.execute(update(AppDevice).where(AppDevice.id == int(device_id)).values(last_seen_at=when))

    def idle_devices(self, before: datetime) -> list[Device]:
        rows = self.db.scalars(select(AppDevice).where(
            ((AppDevice.last_seen_at.is_not(None)) & (AppDevice.last_seen_at < before))
            | ((AppDevice.last_seen_at.is_(None)) & (AppDevice.created_at < before))
        ))
        return [device_of(row) for row in rows]

    def set_push(self, device_id: Any, state: PushState | None) -> None:
        row = self._row(device_id)
        if row is None:
            return
        row.push_ticket = state.ticket if state else None
        row.push_key = state.key if state else None
        row.push_understands = list(state.understands) if state and state.understands is not None else None
        self.db.flush()

    def set_kinds(self, device_id: Any, kinds: dict[str, bool]) -> None:
        row = self._row(device_id)
        if row is not None:
            row.push_kinds = dict(kinds)
            self.db.flush()

    # --- The tickets of the widgets (``WidgetStore``, ``services/widget_push.py``); they go with their device -------

    def widget_tickets(self, account_id: Any) -> list[WidgetTicket]:
        rows = self.db.execute(select(WidgetPush.device_id, WidgetPush.account_id, WidgetPush.ticket, WidgetPush.shown)
                               .where(WidgetPush.account_id == int(account_id)))
        return [WidgetTicket(*row) for row in rows]

    def widget_accounts(self) -> list[Any]:
        return list(self.db.scalars(select(WidgetPush.account_id).distinct()))

    def put_widget_ticket(self, new: WidgetTicket) -> None:
        self.drop_widget_ticket(new.device_id)
        self.db.add(WidgetPush(device_id=int(new.device_id), account_id=int(new.account_id), ticket=new.ticket,
                               shown=new.shown))
        self.db.flush()

    def drop_widget_ticket(self, device_id: Any, ticket: str | None = None) -> None:
        only = [WidgetPush.device_id == int(device_id)]
        if ticket is not None:
            only.append(WidgetPush.ticket == ticket)
        self.db.execute(delete(WidgetPush).where(*only))

    def keep_widget_shown(self, device_id: Any, ticket: str, shown: str) -> None:
        self.db.execute(update(WidgetPush).where(WidgetPush.device_id == int(device_id), WidgetPush.ticket == ticket)
                        .values(shown=shown))

    # --- Accounts -----------------------------------------------------------------------------------------------

    def holder(self, account_id: Any) -> Holder | None:
        """``None`` only when the account is gone for good; blocked or deleted within its 30 days it is ``out``. A
        device has no session: it waits for a second factor the operator asks for (``totp.setup_required``), as the
        token of before did."""
        if not str(account_id).isdigit():
            return None
        row = self.db.get(Account, int(account_id))
        if row is None:
            return None
        language = row.language or row.browser_language or "en"
        return Holder(
            id=row.id,
            name=row.shown_name,
            login=row.name,
            email=row.email or "",
            avatar=f"/api/avatars/{row.id}" if row.avatar_at else "",
            operator=row.role == OPERATOR,
            out=account_out(row),
            language=language[:2].lower(),
            factor_owed=totp.setup_required(self.db, row),
        )

    def operators(self) -> list[Any]:
        return list(self.db.scalars(select(Account.id).where(
            Account.role == OPERATOR, Account.blocked_at.is_(None), Account.deleted_at.is_(None))))

    # --- Pairings and one-time codes ----------------------------------------------------------------------------

    def add_pairing(self, new: NewPairing) -> Pairing:
        row = AppPairing(id=new.id, account_id=int(new.account_id), secret_hash=new.secret_hash,
                         code_hash=new.code_hash, created_at=new.created_at, expires_at=new.expires_at)
        self.db.add(row)
        self.db.flush()
        return _pairing(row)  # type: ignore[return-value]

    def pairing(self, pairing_id: str) -> Pairing | None:
        return _pairing(self.db.get(AppPairing, pairing_id[:32]))

    def pairing_by_code(self, code_hash: str) -> Pairing | None:
        return _pairing(self.db.scalars(select(AppPairing).where(AppPairing.code_hash == code_hash)
                                        .order_by(AppPairing.created_at.desc())).first())

    def open_pairings(self, account_id: Any, now: datetime) -> list[Pairing]:
        rows = self.db.scalars(select(AppPairing).where(
            AppPairing.account_id == int(account_id), AppPairing.used_at.is_(None), AppPairing.expires_at > now))
        return [found for row in rows if (found := _pairing(row)) is not None]

    def use_pairing(self, pairing_id: str, device_id: Any, when: datetime) -> bool:
        """One conditional UPDATE: of two pickups at the same moment exactly one hits."""
        hit = self.db.execute(
            update(AppPairing)
            .where(AppPairing.id == pairing_id, AppPairing.used_at.is_(None), AppPairing.expires_at > when)
            .values(used_at=when, device_id=int(device_id) if device_id is not None else None)
        ).rowcount  # type: ignore[attr-defined]
        return bool(hit)

    def remove_pairing(self, pairing_id: str) -> None:
        self.db.execute(delete(AppPairing).where(AppPairing.id == pairing_id))

    def add_connect_code(self, new: ConnectCode) -> None:
        # Old pairings and codes go once a day has passed; nobody can use them any more.
        self.db.execute(delete(AppCode).where(AppCode.expires_at < new.created_at - KEEP_USED))
        self.db.execute(delete(AppPairing).where(AppPairing.expires_at < new.created_at - KEEP_USED))
        self.db.add(AppCode(code_hash=new.code_hash, account_id=int(new.account_id), state=new.state,
                            challenge=new.challenge, created_at=new.created_at, expires_at=new.expires_at))
        self.db.flush()

    def take_connect_code(self, code_hash: str, when: datetime) -> ConnectCode | None:
        hit = self.db.execute(
            update(AppCode)
            .where(AppCode.code_hash == code_hash, AppCode.used_at.is_(None), AppCode.expires_at > when)
            .values(used_at=when)
        ).rowcount  # type: ignore[attr-defined]
        if not hit:
            return None
        row = self.db.get(AppCode, code_hash)
        if row is None:
            return None
        return ConnectCode(code_hash=row.code_hash, account_id=row.account_id, state=row.state,
                           challenge=row.challenge, created_at=row.created_at, expires_at=row.expires_at)

    # --- Switches and the transaction ---------------------------------------------------------------------------

    def switch(self, name: str) -> bool:
        setting = SETTINGS.get(name)
        return bool(settings_service.get(self.db, setting)) if setting else False

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()


def store() -> Iterator[GeraeteStore]:
    """The dependency of the module's routes: one session per request."""
    with SessionLocal() as db:
        yield GeraeteStore(db)


def disconnect_all(db: Session, account_id: int) -> int:
    """Every paired device of the account goes ("sign out everywhere else", a password set by the operator)."""
    return nexgeraete.devices.disconnect_all(GeraeteStore(db), CONFIG, account_id)


def sweep() -> int:
    """The daily run (G27): devices unused for 365 days are disconnected."""
    with SessionLocal() as db:
        gone = nexgeraete.devices.sweep(GeraeteStore(db), CONFIG, clock())
    if gone:
        logger.info("Devices unused for a year disconnected count=%s", gone)
    return gone


def update_wanted() -> bool:
    """``updates.devices_want`` (G56, U24): whether a device of an operator understands and wants "a new version is
    out"."""
    with SessionLocal() as db:
        return nexgeraete.notices.update_wanted(GeraeteStore(db), CONFIG)


def newer(version: str, current: str, url: str) -> int:
    """``updates.on_devices``: operators whose app understands it hear "nexbasket <version> is out" on their devices,
    once per version (G56). Gives how many devices took it."""
    with SessionLocal() as db:
        told = nexgeraete.notices.newer(GeraeteStore(db), CONFIG, version, current, url, send=send)
    return told.sent


def on_paired(holder: Holder, device: Device) -> None:
    """After a new device (G29, G50): the mail "New sign-in", as after a sign-in from a new browser, unless the person
    switched these mails off; the device's name and model in place of the browser. Into the outbox: a slow mail
    server never holds the pairing up."""
    for listener in list(Hooks.listeners):
        listener(holder, device)
    try:
        _mail_paired(int(holder.id), device)
    except Exception:
        logger.exception("Mail about a new device failed")


def _mail_paired(account_id: int, device: Device) -> None:
    from ..vendor import nexpost
    from ..vendor.nexkonten import sessions as konten_sessions
    from . import kontenpost, mailer
    from .konten_store import KontenStore
    from .post_store import PostStore

    with SessionLocal() as db:
        row = db.get(Account, account_id)
        if row is None or account_out(row) or not mailer.configured(db):
            return
        konto = KontenStore(db).get_account(account_id)
        mail = konten_sessions.new_sign_in(konto, known=False, wanted=bool(row.new_sign_in_mail)) if konto else None
        if mail is None:
            return
        public = settings_service.public_url(db)
        try:
            letter = nexgeraete.notices.letter(
                nexpost.letters, mail, device, language=mailer.mail_language(db, account_id),
                link=f"{public}{kontenpost.SECURITY_PAGE}" if public else "")
        except (nexpost.MailError, ValueError) as exc:
            logger.warning("Mail about a new device not queued reason=%s", type(exc).__name__)
            return
        if letter is None:
            return
        nexpost.outbox.queue(PostStore(db), letter)
        db.commit()
        logger.info("Mail about a new device queued name=%s", row.name)


# --- nexbasket's own notifications --------------------------------------------------------------------------------


def language_of(account: Account) -> str:
    base = (account.language or account.browser_language or "en").split("-")[0].lower()
    return base if base in WORDS else "en"


def quiet_lists(account: Account) -> set[int]:
    """The lists the account keeps quiet on its devices (its preferences, ``quiet_lists``)."""
    found = account.preferences.get("quiet_lists") if isinstance(account.preferences, dict) else None
    return {int(value) for value in found if isinstance(value, int)} if isinstance(found, list) else set()


def line(language: str, name: str, things: list[str], list_name: str) -> str:
    """"Anna hat Milch, Eier und Brot auf Lebensmittel gesetzt." with ``NAMED`` things named and the rest
    counted; a single one more is named too ("and 1 more" says less and is no shorter)."""
    words = WORDS[language]
    named = things if len(things) == NAMED + 1 else things[:NAMED]
    rest = len(things) - len(named)
    if rest:
        named = [*named, words["more"].format(count=rest)]
    joined = named[0] if len(named) == 1 else ", ".join(named[:-1]) + words["and"] + named[-1]
    return words["one"].format(name=name, things=joined, list=list_name)


def tell(account_id: int, kind: str, body: dict[str, Any], *, collapse: str = "", quiet: bool = False) -> int:
    """A notification to the account's paired devices: only devices that understand ``kind`` and have it on, never to
    a blocked or deleted account, nothing while the operator's switch ``app`` is off or no relay is set. Gives how many
    devices took it; a failure is logged and touches nothing."""
    try:
        with SessionLocal() as db:
            told = nexgeraete.push.tell(GeraeteStore(db), CONFIG, account_id, kind, body, collapse=collapse,
                                        quiet=quiet, send=send)
    except Exception:
        logger.exception("A notification to the paired devices failed")
        return 0
    if told.sent:
        logger.info("Notification to paired devices kind=%s devices=%s", kind, told.sent)
    return told.sent


__all__ = [
    "ADDED",
    "CHANGED",
    "CONFIG",
    "KEY_PREFIX",
    "SETTINGS",
    "GeraeteStore",
    "Hooks",
    "clock",
    "describe",
    "device_of",
    "disconnect_all",
    "language_of",
    "line",
    "newer",
    "on_paired",
    "quiet_lists",
    "send",
    "store",
    "sweep",
    "tell",
    "update_wanted",
]
