"""nexschluessel contract tests: nexbasket's adapter (copied once from the module's template, now nexbasket's file).

The contract tests in ``backend/tests/nexschluessel/`` run the module against nexbasket's store over ``api_tokens`` and
``mcp_keys`` (``services/schluessel_store.py``), its routes under ``/api/connections`` and the real ways a key is used
(``GET /api/v1/me``, ``POST /api/mcp``). The database is the test session's (``tests/conftest.py`` empties it before every test).
"""

from __future__ import annotations

import secrets
from typing import Any

from schluessel_contract import LegacyKey, StandardAdapter


class Adapter(StandardAdapter):
    package = "app.vendor.nexschluessel"
    prefix = "/api/connections"

    def start(self) -> None:
        from fastapi.testclient import TestClient

        from app.db import SessionLocal
        from app.main import app
        from app.models import MEMBER, OPERATOR
        from app.models_basket import BasketList
        from app.services import settings_service
        from tests.conftest import TAB, make_account

        self._main = TestClient(app, base_url="http://testserver", headers=TAB)
        self._main.__enter__()
        self._accounts = {
            "owner": make_account("owner", MEMBER, password=secrets.token_urlsafe(12)),
            "other": make_account("other", MEMBER, password=secrets.token_urlsafe(12)),
            "operator": make_account("boss", OPERATOR, password=secrets.token_urlsafe(12)),
        }
        with SessionLocal() as db:
            # Keys are limited to lists: everybody has one.
            for account in self._accounts.values():
                db.add(BasketList(owner_id=account.id, name=f"Groceries of {account.name}"))
            db.commit()
            # Both are closed until the operator opens them; the contract asks with both open.
            settings_service.save(db, {"api_tokens_allowed": True, "mcp_enabled": True})
        self._clients: dict[str, Any] = {}

    def stop(self) -> None:
        for client in self._clients.values():
            client.close()
        self._main.__exit__(None, None, None)

    def config(self) -> Any:
        from app.services.schluessel_store import CONFIG

        return CONFIG

    def client(self, role: str) -> Any:
        from tests.conftest import new_client

        if role not in self._clients:
            self._clients[role] = new_client(None if role == "anonymous" else self._accounts[role])
        return self._clients[role]

    def legacy_keys(self) -> list[LegacyKey]:
        # nexbasket made no keys before the module (0.2.0 had none).
        return []

    def make_legacy(self, spec: LegacyKey, *, account: str = "owner", expired: bool = False) -> str:
        raise ValueError(spec)

    def probe(self, kind: str, secret: str) -> int:
        client = self.client("anonymous")
        headers = {"Authorization": f"Bearer {secret}"}
        if kind == "mcp":
            return client.post("/api/mcp", headers=headers,
                               json={"jsonrpc": "2.0", "id": 1, "method": "initialize"}).status_code
        return client.get("/api/v1/me", headers=headers).status_code

    def owe_factor(self) -> None:
        from app.db import SessionLocal
        from app.services import settings_service

        with SessionLocal() as db:
            settings_service.save(db, {"two_factor_required": True})

    def foreign_area(self) -> Any:
        from sqlalchemy import select

        from app.db import SessionLocal
        from app.models_basket import BasketList

        with SessionLocal() as db:
            return db.scalar(select(BasketList.id).where(BasketList.owner_id == self._accounts["other"].id))
