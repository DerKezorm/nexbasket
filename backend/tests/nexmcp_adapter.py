"""nexmcp contract tests: nexbasket's adapter (from the module's ``tests-fuer-apps/adapter_template.py``).

The app as in production: MCP keys and programs in ``mcp_keys`` through the key module (``/api/connections``), the
module's routes (``routers/mcp.py``), the tools of ``services/mcp.py`` over the lists of the interface. nexbasket had
no MCP before (``legacy_keys`` empty, no program), has no "AI allowed" per account, and MCP is off on every
installation. The database is the test session's (``tests/conftest.py`` empties it before every test); ``start_older``
is the same start, since a database of 0.2.0 has nothing of MCP.
"""

from __future__ import annotations

import secrets
from typing import Any

from mcp_contract import LegacyKey, LegacyProgram, StandardAdapter


def _list(owner_id: int, name: str) -> int:
    from app.db import SessionLocal
    from app.models_basket import BasketList

    with SessionLocal() as db:
        row = BasketList(owner_id=owner_id, name=name)
        db.add(row)
        db.commit()
        return row.id


class Adapter(StandardAdapter):
    package = "app.vendor.nexmcp"
    keys_prefix = "/api/connections"
    prefix = "/api/connections/mcp"
    has_ai = False
    older_had_mcp_on = False

    def start(self) -> None:
        from app.models import MEMBER, OPERATOR
        from tests.conftest import make_account

        self._accounts = {
            "owner": make_account("owner", MEMBER, password=secrets.token_urlsafe(12)),
            "other": make_account("other", MEMBER, password=secrets.token_urlsafe(12)),
            "operator": make_account("boss", OPERATOR, password=secrets.token_urlsafe(12)),
        }
        self._own = _list(self._accounts["owner"].id, "Groceries")
        # Every call of the app's hook "a program waits" (MCP 14), recorded and passed on.
        from app.services import mcp

        self._notify = mcp.notify
        self._notified: list[tuple[str, Any]] = []

        def recorded(event: str, request: Any) -> None:
            self._notified.append((event, request.id))
            self._notify(event, request)

        mcp.notify = recorded
        self._foreign = _list(self._accounts["other"].id, "Presents")
        self._clients: dict[str, Any] = {}

    def start_older(self) -> None:
        # A database of 0.2.0 has no MCP at all: nothing to write before the start.
        self.start()

    def stop(self) -> None:
        from app.services import mcp

        mcp.notify = self._notify
        for client in self._clients.values():
            client.close()

    def client(self, role: str) -> Any:
        from tests.conftest import new_client

        if role not in self._clients:
            self._clients[role] = new_client(None if role == "anonymous" else self._accounts[role])
        return self._clients[role]

    def config(self) -> Any:
        from app.services import mcp

        return mcp.CONFIG

    def keys_config(self) -> Any:
        from app.services.schluessel_store import CONFIG

        return CONFIG

    def read_call(self) -> tuple[str, dict[str, Any]]:
        return "list_entries", {"list_id": self._own}

    def change_call(self) -> tuple[str, dict[str, Any]]:
        return "add_entry", {"list_id": self._own, "text": "2l milk"}

    def foreign_call(self) -> tuple[str, dict[str, Any]]:
        return "list_entries", {"list_id": self._foreign}

    def change_arguments(self, request_id: Any, arguments: str) -> None:
        from app.db import SessionLocal
        from app.models_mcp import McpRequest

        with SessionLocal() as db:
            row = db.get(McpRequest, int(request_id))
            assert row is not None
            row.arguments = arguments
            db.commit()

    def notified(self) -> list[tuple[str, Any]]:
        return list(self._notified)

    def legacy_keys(self) -> list[LegacyKey]:
        return []

    def legacy_program(self) -> LegacyProgram | None:
        return None
