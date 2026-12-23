"""The iPhone, iPad and Mac app's pairing and devices: the routes of the shared module geraete (``vendor/nexgeraete``),
the same in every nex app, over nexbasket's tables (``services/geraete.py``), and nexbasket's own few routes of the app.

Browser (``/api``, sessions only; a device's key hears ``403 browser_only``): ``/app-pairing`` (QR code and the code to
type), ``/app-connect`` (the page the app opens to sign in), ``/app-devices`` (list, rename, disconnect, the kinds of
notification per device), ``/server/accounts/{id}/devices`` (the operator).

App (``/api/app/1``, a device key in ``Authorization``): from the module ``hello``, ``pairing/{id}/key``,
``pairing/code``, ``devices``, ``device``, ``push``, ``push/kinds`` and ``widgets/push``; here ``me``,
``avatars/{id}`` and ``lists/{id}/quiet``; the lists themselves are the browser's routes once more under ``/api/app/1``
(``routers/lists.py``, the account of the key in place of the session, ``deps.require_account``), and so is sharing them
(``routers/sharing.py``, the module teilen under ``/api/app/1/sharing``).

While ``app/1`` stands in the address, things are only added; what breaks becomes ``/api/app/2``. The contract is
``docs/vertrag-app1.md`` in nexbasket-ios.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from .. import __version__
from ..db import SessionLocal
from ..deps import Account, DbSession, client_ip, require_account, require_operator
from ..errors import error
from ..models import Account as AccountRow
from ..models_basket import BasketList, ListMember
from ..services import geraete, settings_service, widget_push
from ..services.oidc_store import SqlStore
from ..vendor import nexgeraete
from ..vendor.nexgeraete import api
from ..vendor.nexgeraete.model import Device as ModuleDevice
from ..vendor.nexgeraete.model import Holder
from ..vendor.nexkonten.brake import BRAKE
from ..vendor.nexoidc import providers
from ..vendor.nexteilen.api import FEATURE as SHARES
from .avatars import get_avatar

#: The address of the app's routes.
APP = "/api/app/1"
#: What nexbasket offers the app, the same in ``hello`` and ``me``: the lists with their entries, favourites and a
#: list's own things (``lists``), the live stream of changes (``events``), a list kept quiet on the devices
#: (``quiet``), sharing a list with other accounts (``shares``, module teilen); while a relay is named ``push`` and
#: ``widget_push`` (``services/widget_push.py``).
FEATURES = ("lists", "events", "quiet", SHARES)


def features() -> list[str]:
    return [*FEATURES, *(["push"] if geraete.relay_url() else []), *widget_push.WIDGETS.features()]


#: The check of a device key: the paired device and its account, or the module's refusal (``device_disconnected``,
#: ``account_blocked``, ``app_disabled`` …).
device = api.device(config=geraete.CONFIG, store=geraete.store, clock=geraete.clock)
Device = Annotated[nexgeraete.Caller, Depends(device)]


def device_account(request: Request) -> AccountRow:
    """The account of the device key a request under ``/api/app/1`` brings (``deps.require_account``), detached."""
    with SessionLocal() as db:
        caller = device(request, geraete.GeraeteStore(db))
        db.commit()
        request.state.device_id = int(caller.device.id)
        row = db.get(AccountRow, int(caller.holder.id))
        if row is None:
            raise error("account_blocked", "This account cannot be used.", 401)
        db.expunge(row)
    return row


def _address(_request: Request) -> str:
    """The public address from the settings wins: whoever opens nexbasket at home by its IP address still wants the
    app to know the one that works on the way."""
    with SessionLocal() as db:
        return settings_service.public_url(db)


def _on_paired(holder: Holder, found: ModuleDevice) -> None:
    geraete.on_paired(holder, found)


def hello() -> api.NexgeraeteHello:
    """What nexbasket answers at ``GET /api/app/1/hello`` (no sign-in) besides the module's ``pairing``."""
    with SessionLocal() as db:
        ways = []
        if settings_service.get(db, "password_login"):
            ways.append("password")
        if providers.public_list(SqlStore(db)):
            ways.append("oidc")
    return api.NexgeraeteHello(version=__version__, sign_in=ways, features=features())


router = APIRouter()
router.include_router(api.browser_router(
    config=geraete.CONFIG, store=geraete.store, account=require_account, operator=require_operator,
    address=_address, send=geraete.send, clock=geraete.clock,
))
router.include_router(api.app_router(
    config=geraete.CONFIG, store=geraete.store, brake=BRAKE, on_paired=_on_paired, sender=client_ip,
    send=geraete.send, clock=geraete.clock, hello=hello,
    widgets=widget_push.WIDGETS,
))

app = APIRouter(prefix=APP, tags=["app"], include_in_schema=False)

#: What the app checks before it sends.
LIMITS = {"list_name": 80, "label": 120, "comment": 500, "store": 40, "variant": 80, "lists": 200, "open": 1000}


@app.get("/me", summary="Who this device is, its account and what the server offers")
def me(caller: Device) -> dict[str, Any]:
    with SessionLocal() as db:
        row = db.get(AccountRow, int(caller.holder.id))
        if row is None:
            raise error("account_blocked", "This account cannot be used.", 401)
        return {
            **api.me_fields(geraete.CONFIG, caller),
            "version": __version__,
            "features": features(),
            "limits": LIMITS,
            "profile": {
                "display_name": row.shown_name,
                "avatar": row.avatar_at.isoformat() if row.avatar_at else None,
                "language": (row.language or row.browser_language or "").split("-")[0].lower(),
                "theme": row.theme or "system",
                "quiet_lists": sorted(geraete.quiet_lists(row)),
            },
        }


@app.get("/avatars/{account_id}", summary="A profile picture, for those who may see it")
def avatar(account_id: int, account: Account, db: DbSession) -> Response:
    return get_avatar(account_id, account, db)


class QuietIn(BaseModel):
    quiet: bool


@app.put("/lists/{list_id}/quiet", summary="Keep a list quiet on this account's devices, or not")
def set_quiet(list_id: int, payload: QuietIn, account: Account, db: DbSession) -> dict[str, Any]:
    found = db.get(BasketList, list_id)
    member = db.query(ListMember).filter_by(list_id=list_id, account_id=account.id).first() if found else None
    if found is None or (found.owner_id != account.id and member is None):
        raise error("not_found", "Not found.", 404)
    row = db.get(AccountRow, account.id)
    assert row is not None
    quiet = geraete.quiet_lists(row)
    if payload.quiet:
        quiet.add(list_id)
    else:
        quiet.discard(list_id)
    preferences = dict(row.preferences) if isinstance(row.preferences, dict) else {}
    preferences["quiet_lists"] = sorted(quiet)
    row.preferences = preferences
    db.commit()
    return {"quiet_lists": sorted(quiet)}
