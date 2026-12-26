"""The API for programs (``/api/v1``): Home Assistant, n8n, scripts. An API key in ``Authorization: Bearer``.

**The promise.** What is under ``/api/v1`` stays as it is: new fields may come, nothing is renamed or taken away. A
change that would break a program goes to ``/api/v2`` beside it. ``docs/api.md`` describes every route.

Walls, in this order: a request that carries an ``Origin`` is refused (browsers send one, programs do not; no web page
can use a key it found); the operator must have switched the API on; the key must be valid (not blocked, not run out,
its account neither blocked nor deleted); the key must stay under its rate. The session cookie counts for nothing here.

What a key sees and changes is ``services/program_lists.py``, the same as for the AI tools (``services/mcp.py``).
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from .. import __version__
from ..db import SessionLocal
from ..deps import DbSession
from ..errors import error
from ..services import apitokens, logs, program_lists
from ..services.apitokens import Caller
from ..vendor.nexschluessel.errors import KeyRefused

router = APIRouter(prefix="/api/v1", tags=["api v1"])

#: What this server's ``/api/v1`` offers; a program asks for a word before it uses it.
FEATURES = ["lists", "entries", "catalog"]


def caller(request: Request) -> Caller:
    if request.headers.get("origin"):
        raise error("origin_refused", "The API is for programs, not web pages.", 403)
    header = request.headers.get("authorization", "")
    with SessionLocal() as db:
        try:
            found = apitokens.authenticate(db, header[7:].strip() if header[:7].lower() == "bearer " else None)
        except KeyRefused as refusal:
            raise error(refusal.public_code, refusal.message, refusal.status) from None
    if not apitokens.brake(found.key_id):
        exc = error("slow_down", "Too many requests with this API key. Wait a minute.", 429)
        exc.headers = {"Retry-After": "60"}
        raise exc
    logs.set_actor(found.reach.account.name)
    return found


def writer(found: Annotated[Caller, Depends(caller)]) -> Caller:
    if not found.writes:
        raise error("token_reads_only", "This API key only reads. For changes, create one that writes under "
                                        "My account › Connections › API keys.", 403)
    return found


Reader = Annotated[Caller, Depends(caller)]
Writer = Annotated[Caller, Depends(writer)]


# --- What goes in and out (for the description under /api/docs) -------------------------------------------------------

Unit = Literal["", "g", "kg", "ml", "l", "pack", "can", "bottle", "bunch", "cup", "jar", "crate", "net"]


class MeOut(BaseModel):
    #: The account's fixed number: a program that remembers whom it speaks for keeps this, not the username.
    id: int
    name: str
    display_name: str
    #: ``read`` or ``write``.
    level: str
    version: str
    features: list[str]
    #: When the API key runs out (null: never).
    expires_at: str | None


class ListOut(BaseModel):
    id: int
    name: str
    #: A lucide name (``shopping-cart``).
    icon: str
    #: One of the twelve fixed colours, ``#rrggbb``, or empty.
    color: str
    #: ``owner``, ``edit`` or ``view``.
    role: str
    writable: bool
    #: Somebody else is on it too.
    shared: bool
    #: How many entries are still to buy.
    open: int
    #: How many of those others put on since the account last looked.
    new: int


class ListsOut(BaseModel):
    lists: list[ListOut]
    #: The open entries of all these lists together.
    open: int


class EntryOut(BaseModel):
    id: str
    list_id: int
    #: As its tile shows it, in the account's language.
    name: str
    #: The tile's second line ("free-range"), or empty.
    detail: str
    #: The item of the catalog (``milk``), null for free text.
    item: str | None
    quantity: float | None
    #: Empty: pieces.
    unit: str
    store: str
    note: str
    department: str
    #: The name of its drawing (``milk``), or a symbol with a colour (``l:gift:berry``).
    icon: str
    #: Where this server has the drawing (``/food/milk.svg``, no key needed), null for a symbol.
    picture: str | None
    #: Display names; null for somebody who is no longer on the list.
    added_by: str | None
    added_at: str
    bought: bool
    bought_by: str | None
    bought_at: str | None


class DepartmentOut(BaseModel):
    id: str
    name: str


class KindOut(BaseModel):
    #: Both as an entry shows them: "Toast", or "Eggs" with "Free-range" in the second line.
    name: str
    detail: str
    icon: str
    picture: str | None
    #: Send this as it is to ``POST /lists/{id}/entries`` to put exactly this on a list.
    add: dict[str, str]


class ItemOut(KindOut):
    id: str
    #: The id of its department.
    department: str
    kinds: list[KindOut]


class CatalogOut(BaseModel):
    #: In the order of a shop.
    departments: list[DepartmentOut]
    items: list[ItemOut]


class OwnOut(KindOut):
    department: str


class OftenOut(OwnOut):
    #: The item of the catalog, null for free text and a list's own things.
    item: str | None
    #: How many times it was on the list.
    count: int


class PicksOut(BaseModel):
    own: list[OwnOut]
    often: list[OftenOut]


class EntriesOut(BaseModel):
    entries: list[EntryOut]
    total: int
    more: bool


class AddIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: As a person types it: "2l oat milk @Lidl".
    text: str | None = Field(default=None, min_length=1, max_length=program_lists.TEXT)
    #: Instead of the text: something of the catalog, as ``add`` there has it.
    item: str | None = Field(default=None, min_length=1, max_length=40)
    kind: str | None = Field(default=None, min_length=1, max_length=80)
    #: These win over what the text says.
    quantity: float | None = Field(default=None, gt=0, le=100000)
    unit: Unit | None = None
    store: str | None = Field(default=None, max_length=40)
    note: str | None = Field(default=None, max_length=500)
    #: An id of the program's own: the same request sent twice then puts nothing on twice.
    id: str | None = Field(default=None, min_length=8, max_length=36, pattern=r"^[A-Za-z0-9-]+$")


class AddOut(BaseModel):
    entry: EntryOut
    #: It was on the list already and counts up.
    merged: bool
    #: The id was there already: nothing was done.
    repeated: bool


class ChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=program_lists.TEXT)
    #: null clears it.
    quantity: float | None = Field(default=None, gt=0, le=100000)
    unit: Unit | None = None
    store: str | None = Field(default=None, max_length=40)
    note: str | None = Field(default=None, max_length=500)
    bought: bool | None = None
    #: Moves an open entry to another list.
    list_id: int | None = None


# --- Routes -----------------------------------------------------------------------------------------------------------


@router.get("/me", summary="Whose key this is and what it may")
def me(found: Reader) -> MeOut:
    account = found.reach.account
    return MeOut(id=account.id, name=account.name, display_name=account.shown_name, level=found.level,
                 version=__version__, features=FEATURES,
                 expires_at=found.expires_at.isoformat() if found.expires_at else None)


@router.get("/lists", summary="The lists the key sees, with the number of open entries", response_model=ListsOut)
def lists(found: Reader, db: DbSession) -> dict[str, Any]:
    return program_lists.lists(db, found.reach)


@router.get("/lists/{list_id}", summary="One list", response_model=ListOut)
def one_list(list_id: int, found: Reader, db: DbSession) -> dict[str, Any]:
    return program_lists.one_list(db, found.reach, list_id)


@router.get("/lists/{list_id}/picks", summary="A list's own things and what is often on it", response_model=PicksOut)
def picks(list_id: int, found: Reader, db: DbSession) -> dict[str, Any]:
    return program_lists.picks(db, found.reach, list_id)


@router.get("/catalog", summary="Every department and item this server knows, with kinds and drawings",
            response_model=CatalogOut)
def catalog(found: Reader) -> dict[str, Any]:
    return program_lists.catalog(found.reach)


@router.get("/entries", summary="What is on a list, or on all the key sees", response_model=EntriesOut)
def entries(found: Reader, db: DbSession, list_id: int | None = None, state: Literal["open", "bought"] = "open",
            limit: Annotated[int, Query(ge=1, le=program_lists.MOST)] = program_lists.DEFAULT,
            offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0) -> dict[str, Any]:
    return program_lists.entries(db, found.reach, list_id=list_id, state=state, limit=limit, offset=offset)


@router.post("/lists/{list_id}/entries", summary="Put something on a list; the same thing again counts up",
             response_model=AddOut)
def add_entry(list_id: int, body: AddIn, found: Writer, db: DbSession) -> dict[str, Any]:
    if (body.text is None) == (body.item is None) or (body.kind is not None and body.item is None):
        raise error("invalid_input", "Name what goes on the list: either a text, or an item of the catalog.", 422,
                    fields=["text"])
    return program_lists.add(db, found.reach, list_id, body.text or "", item=body.item or "", kind=body.kind or "",
                             quantity=body.quantity, unit=body.unit, store=body.store, note=body.note, entry_id=body.id)


@router.get("/entries/{entry_id}", summary="One entry", response_model=EntryOut)
def one_entry(entry_id: str, found: Reader, db: DbSession) -> dict[str, Any]:
    return program_lists.one_entry(db, found.reach, entry_id)


@router.patch("/entries/{entry_id}", summary="Change an entry, tick it off, open it again or move it",
              response_model=EntryOut)
def change_entry(entry_id: str, body: ChangeIn, found: Writer, db: DbSession) -> dict[str, Any]:
    changes = body.model_dump(exclude_unset=True)
    bought = changes.pop("bought", None)
    if bought is False:
        # Open first: only an open entry moves.
        program_lists.check(db, found.reach, entry_id, False)
    done = program_lists.update(db, found.reach, entry_id, changes)
    if bought:
        done = program_lists.check(db, found.reach, done["id"], True)
    return done


@router.delete("/entries/{entry_id}", summary="Take an entry off its list without buying it", status_code=204)
def remove_entry(entry_id: str, found: Writer, db: DbSession) -> Response:
    program_lists.remove(db, found.reach, entry_id)
    return Response(status_code=204)
