"""nexbasket's side of the shared key module ``vendor/nexschluessel`` (schluessel 1.2.3) and of the AI tools
``vendor/nexmcp`` (mcp 1.1.7): the ``AppConfig`` and one ``Store`` for both, over nexbasket's own tables.

**API keys** (``nbak_``) stand in ``api_tokens``; they open ``/api/v1`` (``services/apitokens.py``). **MCP keys**
(``nbam_``) stand in ``mcp_keys`` (``models_mcp.py``): made by hand, or a program's after the account's consent
(OAuth). They open ``/api/mcp``. An API key keeps its number as its id, an MCP key is ``mcp-<number>``, so the module's
routes tell the two tables apart. Paired iPhones (``app_devices``) are no keys of the module.

The areas of a key are the lists it may see: chosen ones, or all its account may open. A list that goes for good goes
from every key too (``forget_lists``): SQLite gives the number of a deleted list to the next new one, and a key must
never reach a list nobody chose for it.

The operator's switches: ``api`` is ``api_tokens_allowed`` and ``mcp`` is ``mcp_enabled`` (both off from the start,
MCP decision 5), ``app`` is ``app_enabled`` and ``pairing`` is ``app_pairing_allowed`` (both on).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from ..models import OPERATOR, TOKEN_API, Account, ApiToken
from ..models_basket import BasketList
from ..models_mcp import McpClient, McpCode, McpKey, McpRequest, McpSpent, McpToolRight
from ..security import account_out
from ..vendor import nexschluessel
from ..vendor.nexmcp import Caller, Client, Code, Grant, Program
from ..vendor.nexmcp import Request as McpCall
from ..vendor.nexschluessel import ALL_AREAS, Area, Holder, Key, KeyChange, KeyKind, NewKey
from . import settings_service, totp

#: The module's names of the operator's switches, under nexbasket's own settings.
SWITCHES = {"api": "api_tokens_allowed", "mcp": "mcp_enabled", "app": "app_enabled", "pairing": "app_pairing_allowed"}
#: The settings of nexmcp under nexbasket's names (``programs``, ``max_level``, ``blocked_tools``).
MCP_SETTINGS = {"programs": "mcp_programs", "max_level": "mcp_max_level", "blocked_tools": "mcp_blocked_tools"}

#: An API key; an MCP key made by hand and a program's access token have the same prefix, so one check knows both.
API_PREFIX = "nbak_"
MCP_PREFIX = "nbam_"
#: A program's refresh token and the code of a consent.
REFRESH_PREFIX = "nbamr_"
CODE_PREFIX = "nbamc_"
#: The id of an MCP key in the module's routes: ``mcp-12``.
MCP_ID = "mcp-"

CONFIG = nexschluessel.AppConfig(
    app_name="nexbasket",
    kinds=(
        KeyKind(id="api", prefix=API_PREFIX, areas=True),
        # Made by hand (MCP decision 6) or by a program's consent; read or write, lists as API keys.
        KeyKind(id="mcp", prefix=MCP_PREFIX, areas=True, switch="mcp", programs_count=True),
    ),
    switches=("api", "mcp", "app", "pairing"),
    programs=True,
    mcp_path="/api/mcp",
    # API keys keep their numbers, MCP keys are "mcp-<number>".
    key_id=str,
    # "The API is off" is 401 on /api/v1, as in every nex app.
    error_status={"api_off": 401},
)


def split(key_id: Any) -> tuple[str, int] | None:
    """``12`` or ``"12"``: the API key 12; ``"mcp-12"``: the MCP key 12; anything else: none."""
    if isinstance(key_id, int) and not isinstance(key_id, bool):
        return "api", key_id
    text = str(key_id)
    if text.isdigit() and len(text) <= 18:
        return "api", int(text)
    number = text[len(MCP_ID):]
    if text.startswith(MCP_ID) and number.isdigit() and len(number) <= 18:
        return "mcp", int(number)
    return None


def mcp_id(number: int) -> str:
    return f"{MCP_ID}{number}"


def _numbers(areas: Any) -> list[int] | None:
    """The ids of the chosen lists as the tables keep them; None: all."""
    return None if areas is None else sorted({int(area) for area in areas})


def forget_lists(db: Session, list_ids: Iterable[int]) -> None:
    """These lists are gone for good: no key names them any more, or the next list with the same number would belong
    to it. A key left without a list sees none (never all). Saved with the caller's own ``commit``."""
    gone = set(list_ids)
    for table in (ApiToken, McpKey, McpCode):
        for row in db.scalars(select(table).where(table.lists.is_not(None))):
            if row.lists is not None and gone & set(row.lists):
                row.lists = [number for number in row.lists if number not in gone]
    db.flush()


def _aware(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


class SchluesselStore:
    """``nexschluessel.Store`` over ``api_tokens`` and ``mcp_keys``, and ``nexmcp.Store`` over the tables of
    ``models_mcp``, inside one session."""

    def __init__(self, db: Session) -> None:
        self.db = db

    # --- keys (schluessel) ------------------------------------------------------------------------------------------

    @staticmethod
    def _api(row: ApiToken) -> Key:
        return Key(
            id=row.id, account_id=row.account_id, kind="api", name=row.name, right=row.level, prefix=row.prefix,
            created_at=row.created_at, last_used_at=row.last_used_at, expires_at=row.expires_at,
            blocked_at=row.blocked_at, areas=None if row.lists is None else list(row.lists),
        )

    @staticmethod
    def _mcp(row: McpKey) -> Key:
        return Key(
            id=mcp_id(row.id), account_id=row.account_id, kind="mcp", name=row.name, right=row.level,
            prefix=row.prefix, created_at=row.created_at, last_used_at=row.last_used_at, expires_at=row.expires_at,
            blocked_at=row.blocked_at, areas=None if row.lists is None else list(row.lists),
            program=row.client_id is not None,
        )

    def _row(self, key_id: Any) -> ApiToken | McpKey | None:
        found = split(key_id)
        if found is None:
            return None
        kind, number = found
        return self.db.get(ApiToken if kind == "api" else McpKey, number)

    def _as_key(self, row: ApiToken | McpKey) -> Key:
        return self._api(row) if isinstance(row, ApiToken) else self._mcp(row)

    def keys_of(self, account_id: int) -> list[Key]:
        api = self.db.scalars(select(ApiToken).where(ApiToken.kind == TOKEN_API,
                                                     ApiToken.account_id == int(account_id)))
        mcp = self.db.scalars(select(McpKey).where(McpKey.account_id == int(account_id)))
        found = [self._api(row) for row in api] + [self._mcp(row) for row in mcp]
        return sorted(found, key=lambda key: (_aware(key.created_at) or datetime.min.replace(tzinfo=UTC),
                                              str(key.id)), reverse=True)

    def all_keys(self) -> list[Key]:
        api = [self._api(row) for row in self.db.scalars(
            select(ApiToken).where(ApiToken.kind == TOKEN_API).order_by(ApiToken.account_id, ApiToken.id))]
        mcp = [self._mcp(row) for row in self.db.scalars(select(McpKey).order_by(McpKey.account_id, McpKey.id))]
        return api + mcp

    def key(self, key_id: Any) -> Key | None:
        row = self._row(key_id)
        return self._as_key(row) if row is not None else None

    def key_by_hash(self, token_hash: str) -> Key | None:
        row = self.db.scalar(select(ApiToken).where(ApiToken.kind == TOKEN_API, ApiToken.token_hash == token_hash))
        if row is not None:
            return self._api(row)
        other = self.db.scalar(select(McpKey).where(McpKey.token_hash == token_hash))
        return self._mcp(other) if other is not None else None

    def add_key(self, new: NewKey) -> Key:
        lists = _numbers(new.areas)
        if new.kind == "mcp":
            row: ApiToken | McpKey = McpKey(
                account_id=int(new.account_id), name=new.name, level=new.right, token_hash=new.token_hash,
                prefix=new.prefix, lists=lists, created_at=new.created_at, expires_at=new.expires_at,
            )
        else:
            row = ApiToken(kind=TOKEN_API, account_id=int(new.account_id), name=new.name, level=new.right,
                           token_hash=new.token_hash, prefix=new.prefix, lists=lists, created_at=new.created_at,
                           expires_at=new.expires_at)
        self.db.add(row)
        self.db.flush()
        return self._as_key(row)

    def change_key(self, key_id: Any, change: KeyChange) -> Key:
        row = self._row(key_id)
        assert row is not None
        if change.name is not None:
            row.name = change.name
        if change.right is not None:
            row.level = change.right
        if change.areas is not None:
            row.lists = None if change.areas == ALL_AREAS else _numbers(change.areas)
        self.db.flush()
        return self._as_key(row)

    def remove_key(self, key_id: Any) -> None:
        found = split(key_id)
        if found is None:
            return
        kind, number = found
        if kind == "mcp":
            self.end_program(mcp_id(number))
            return
        row = self.db.get(ApiToken, number)
        if row is not None:
            self.db.delete(row)
            self.db.flush()

    def set_blocked(self, key_id: Any, when: datetime | None) -> None:
        row = self._row(key_id)
        if row is not None:
            row.blocked_at = when
            self.db.flush()

    def touch(self, key_id: Any, when: datetime) -> None:
        row = self._row(key_id)
        if row is not None:
            row.last_used_at = when
            self.db.flush()

    def holder(self, account_id: int) -> Holder:
        row = self.db.get(Account, int(account_id))
        if row is None:
            return Holder(id=account_id, name="", out=True)
        return Holder(id=row.id, name=row.name, display_name=row.display_name or "", out=account_out(row))

    def areas_of(self, account_id: int, kind: str) -> list[Area]:
        """The lists this account may open, own and shared, by name. The operator has no more than any other."""
        from ..routers.lists import accessible

        found = self.db.scalars(select(BasketList).where(BasketList.id.in_(accessible(int(account_id)))))
        return sorted((Area(id=row.id, name=row.name) for row in found), key=lambda area: area.name.casefold())

    def keys_wait(self, account_id: int) -> bool:
        """Keys of a password account that owes its second factor wait (no session: ``setup_required``)."""
        row = self.db.get(Account, int(account_id))
        return row is not None and totp.setup_required(self.db, row)

    def switch(self, name: str) -> bool:
        return bool(settings_service.get(self.db, SWITCHES[name]))

    def set_switch(self, name: str, on: bool) -> None:
        settings_service.save(self.db, {SWITCHES[name]: on}, commit=False)

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    # --- who calls /api/mcp (nexmcp) --------------------------------------------------------------------------------

    def _caller(self, key: Key, holder: Holder) -> Caller:
        row = self.db.get(Account, int(key.account_id))
        return Caller(
            key_id=key.id, key_name=key.name or "", account_id=key.account_id, account_name=holder.name,
            level=key.right, areas=key.areas, options={}, rights=self.key_rights(key.id), program=key.program,
            admin=row is not None and row.role == OPERATOR, ai_allowed=True,
        )

    def caller(self, token: str) -> Caller | None:
        """An MCP key or a program's access token, by the key module's check (prefix, hash, locked, run out, account
        blocked or deleted, second factor owed). API keys never open MCP (no extra ``mcp``)."""
        try:
            found = nexschluessel.authenticate(self, CONFIG, token, ("mcp",))
        except nexschluessel.KeyRefused:
            return None
        return self._caller(found.key, found.holder)

    def caller_of_key(self, key_id: Any) -> Caller | None:
        key = self.key(key_id)
        if key is None or key.kind != "mcp" or key.blocked_at is not None:
            return None
        if not key.program and nexschluessel.keys.expired(key, datetime.now(UTC)):
            return None
        holder = self.holder(key.account_id)
        if holder.out or not self.account_may(key.account_id):
            return None
        return self._caller(key, holder)

    def count_keys(self, account_id: Any) -> int:
        return int(self.db.scalar(select(func.count()).select_from(McpKey)
                                  .where(McpKey.account_id == int(account_id))) or 0)

    def account_may(self, account_id: Any) -> bool:
        row = self.db.get(Account, int(account_id))
        return row is not None and not account_out(row) and not totp.setup_required(self.db, row)

    def ai_allowed(self, account_id: Any) -> bool:
        # nexbasket has no "KI erlaubt" per account.
        return True

    def key_areas(self, account_id: Any) -> list[dict[str, Any]]:
        return [{"id": area.id, "name": area.name} for area in self.areas_of(int(account_id), "mcp")]

    def mcp_on(self) -> bool:
        return self.switch("mcp")

    def setting(self, name: str) -> Any:
        return settings_service.get(self.db, MCP_SETTINGS[name])

    def set_setting(self, name: str, value: Any) -> None:
        settings_service.save(self.db, {MCP_SETTINGS[name]: value}, commit=False)

    def key_rights(self, key_id: Any) -> dict[str, str]:
        found = split(key_id)
        if found is None or found[0] != "mcp":
            return {}
        rows = self.db.scalars(select(McpToolRight).where(McpToolRight.key_id == found[1]))
        return {row.tool: row.value for row in rows}

    def set_key_rights(self, key_id: Any, rights: dict[str, str]) -> None:
        found = split(key_id)
        if found is None or found[0] != "mcp":
            return
        self.db.execute(delete(McpToolRight).where(McpToolRight.key_id == found[1]))
        for tool, value in rights.items():
            self.db.add(McpToolRight(key_id=found[1], tool=tool, value=value))
        self.db.flush()

    # --- programs (OAuth, nexmcp) -----------------------------------------------------------------------------------

    def _client(self, row: McpClient) -> Client:
        in_use = self.db.scalar(select(McpKey.id).where(McpKey.client_id == row.id).limit(1)) is not None
        return Client(id=row.id, name=row.name, redirect_uris=tuple(row.redirect_uris or ()),
                      created_at=_aware(row.created_at) or datetime.now(UTC), last_used_at=_aware(row.last_used_at),
                      in_use=in_use)

    def add_client(self, client: Client) -> None:
        self.db.add(McpClient(id=client.id, name=client.name, redirect_uris=list(client.redirect_uris),
                              created_at=client.created_at))
        self.db.flush()

    def client(self, client_id: str) -> Client | None:
        row = self.db.get(McpClient, client_id)
        return self._client(row) if row is not None else None

    def clients(self) -> list[Client]:
        return [self._client(row) for row in self.db.scalars(select(McpClient))]

    def remove_client(self, client_id: str) -> None:
        self.db.execute(delete(McpClient).where(McpClient.id == client_id))
        self.db.flush()

    def touch_client(self, client_id: str, when: datetime) -> None:
        self.db.execute(update(McpClient).where(McpClient.id == client_id).values(last_used_at=when))

    def add_code(self, code: Code) -> None:
        self.db.add(McpCode(code_hash=code.code_hash, client_id=code.client_id, account_id=int(code.account_id),
                            redirect_uri=code.redirect_uri, challenge=code.challenge, level=code.level,
                            lists=code.areas, extras=dict(code.options), expires_at=code.expires_at,
                            resource=code.resource))
        self.db.flush()

    def take_code(self, code_hash: str) -> Code | None:
        row = self.db.get(McpCode, code_hash)
        if row is None:
            return None
        found = Code(code_hash=row.code_hash, client_id=row.client_id, account_id=row.account_id,
                     redirect_uri=row.redirect_uri, challenge=row.challenge, level=row.level, areas=row.lists,
                     options=dict(row.extras or {}), expires_at=_aware(row.expires_at) or datetime.now(UTC),
                     resource=row.resource or "")
        gone = self.db.execute(delete(McpCode).where(McpCode.code_hash == code_hash)).rowcount
        self.db.flush()
        return found if gone == 1 else None

    def has_program(self, account_id: Any, client_id: str) -> bool:
        return self.db.scalar(select(McpKey.id).where(McpKey.account_id == int(account_id),
                                                       McpKey.client_id == client_id).limit(1)) is not None

    def program_signed_in(self, account_id: Any, client: Client, *, level: str, areas: Any, options: dict,
                          grant: Grant, now: datetime) -> Any:
        row = self.db.scalar(select(McpKey).where(McpKey.account_id == int(account_id),
                                                  McpKey.client_id == client.id))
        if row is None:
            row = McpKey(account_id=int(account_id), name=client.name[:200], client_id=client.id, created_at=now,
                         level=level, token_hash=grant.access_hash, prefix=grant.access_prefix)
            self.db.add(row)
        row.level = level
        row.lists = _numbers(areas)
        row.token_hash = grant.access_hash
        row.prefix = grant.access_prefix
        row.expires_at = grant.access_expires
        row.refresh_hash = grant.refresh_hash
        row.signed_in_at = now
        row.refreshed_at = now
        self.db.flush()
        return mcp_id(row.id)

    @staticmethod
    def _program(row: McpKey | None) -> Program | None:
        if row is None or row.client_id is None:
            return None
        signed = _aware(row.signed_in_at) or _aware(row.created_at) or datetime.now(UTC)
        return Program(key_id=mcp_id(row.id), account_id=row.account_id, client_id=row.client_id,
                       signed_in_at=signed, refreshed_at=_aware(row.refreshed_at) or signed)

    def program_by_refresh(self, refresh_hash: str) -> Program | None:
        return self._program(self.db.scalar(select(McpKey).where(McpKey.refresh_hash == refresh_hash,
                                                                  McpKey.client_id.is_not(None))))

    def program_of_token(self, token_hash: str) -> Program | None:
        return self._program(self.db.scalar(select(McpKey).where(
            McpKey.client_id.is_not(None), (McpKey.refresh_hash == token_hash) | (McpKey.token_hash == token_hash))))

    def program_refreshed(self, key_id: Any, grant: Grant, now: datetime) -> None:
        row = self._row(key_id)
        if isinstance(row, McpKey):
            row.token_hash = grant.access_hash
            row.prefix = grant.access_prefix
            row.expires_at = grant.access_expires
            row.refresh_hash = grant.refresh_hash
            row.refreshed_at = now
            self.db.flush()

    def spend(self, key_id: Any, token_hash: str, keep: int) -> None:
        found = split(key_id)
        if found is None or found[0] != "mcp":
            return
        number = found[1]
        self.db.merge(McpSpent(token_hash=token_hash, key_id=number, spent_at=datetime.now(UTC)))
        self.db.flush()
        kept = self.db.scalars(select(McpSpent.token_hash).where(McpSpent.key_id == number)
                               .order_by(McpSpent.spent_at.desc()).limit(keep)).all()
        self.db.execute(delete(McpSpent).where(McpSpent.key_id == number, McpSpent.token_hash.not_in(kept)))

    def spent_by(self, token_hash: str) -> Any:
        row = self.db.get(McpSpent, token_hash)
        return None if row is None else mcp_id(row.key_id)

    def end_program(self, key_id: Any) -> None:
        """The key is gone with what it spent and its rights per tool (an MCP key by hand too); what it wrote stays,
        and so do its requests (they tell what was asked)."""
        found = split(key_id)
        if found is None or found[0] != "mcp":
            return
        self.db.execute(delete(McpSpent).where(McpSpent.key_id == found[1]))
        self.db.execute(delete(McpToolRight).where(McpToolRight.key_id == found[1]))
        self.db.execute(delete(McpKey).where(McpKey.id == found[1]))
        self.db.flush()

    def end_programs_of(self, account_id: int) -> int:
        """Blocking or deleting an account disconnects its programs, as its sessions and devices (E42); its MCP keys
        made by hand rest instead (E41: they work again after unblocking)."""
        ids = list(self.db.scalars(select(McpKey.id).where(McpKey.account_id == int(account_id),
                                                           McpKey.client_id.is_not(None))))
        for number in ids:
            self.end_program(mcp_id(number))
        return len(ids)

    def end_mcp_keys_of(self, account_id: int) -> int:
        """Every MCP key and connected program of the account ("Disconnect all")."""
        ids = list(self.db.scalars(select(McpKey.id).where(McpKey.account_id == int(account_id))))
        for number in ids:
            self.end_program(mcp_id(number))
        return len(ids)

    # --- requests (nexmcp) ------------------------------------------------------------------------------------------

    @staticmethod
    def _request(row: McpRequest | None) -> McpCall | None:
        if row is None:
            return None
        return McpCall(
            id=row.id, account_id=row.account_id, key_id=row.key_id, key_name=row.key_name, tool=row.tool,
            arguments=row.arguments, digest=row.digest, status=row.status,
            created_at=_aware(row.created_at) or datetime.now(UTC),
            expires_at=_aware(row.expires_at) or datetime.now(UTC), decided_at=_aware(row.decided_at),
            decided_by=row.decided_by or "", result=row.result, summary=row.summary or "",
            dangerous=bool(row.dangerous),
        )

    def add_request(self, request: McpCall) -> McpCall:
        row = McpRequest(account_id=int(request.account_id), key_id=str(request.key_id), key_name=request.key_name,
                         tool=request.tool, arguments=request.arguments, digest=request.digest,
                         status=request.status, created_at=request.created_at, expires_at=request.expires_at,
                         summary=request.summary[:500], dangerous=request.dangerous)
        self.db.add(row)
        self.db.flush()
        made = self._request(row)
        assert made is not None
        return made

    def request(self, request_id: Any) -> McpCall | None:
        try:
            number = int(request_id)
        except (TypeError, ValueError):
            return None
        return self._request(self.db.get(McpRequest, number))

    def requests_of(self, account_id: Any) -> list[McpCall]:
        rows = self.db.scalars(select(McpRequest).where(McpRequest.account_id == int(account_id))
                               .order_by(McpRequest.id.desc()))
        return [found for row in rows if (found := self._request(row)) is not None]

    def count_waiting(self, account_id: Any, key_id: Any = None) -> int:
        query = select(func.count()).select_from(McpRequest).where(McpRequest.account_id == int(account_id),
                                                                    McpRequest.status == "waiting")
        if key_id is not None:
            query = query.where(McpRequest.key_id == str(key_id))
        return int(self.db.scalar(query) or 0)

    def claim(self, request_id: Any, status: str, *, now: datetime, by: str = "") -> bool:
        changed = self.db.execute(update(McpRequest).where(McpRequest.id == int(request_id),
                                                           McpRequest.status == "waiting")
                                  .values(status=status, decided_at=now, decided_by=by[:200]))
        return int(changed.rowcount or 0) == 1

    def finish(self, request_id: Any, status: str, result: str | None, now: datetime) -> None:
        self.db.execute(update(McpRequest).where(McpRequest.id == int(request_id))
                        .values(status=status, result=result, decided_at=now))

    def expire(self, now: datetime) -> int:
        changed = self.db.execute(update(McpRequest).where(McpRequest.status == "waiting",
                                                           McpRequest.expires_at <= now)
                                  .values(status="expired", decided_at=now))
        return int(changed.rowcount or 0)
