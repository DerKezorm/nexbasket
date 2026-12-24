"""API keys: programs such as n8n, Home Assistant or a script use nexbasket over ``/api/v1`` (``routers/v1.py``).

The keys are the shared module's (``vendor/nexschluessel``): made, listed and revoked under My account › Connections
(``routers/connections.py``), kept in ``api_tokens`` (``services/schluessel_store.py``), closed until the operator
opens them (``api_tokens_allowed``). A key acts as its account and never sees more; the operator's key has no more than
any other. This is what stands between a request and a route: the check of the key, and a brake per minute.

The key itself is shown once; only its SHA-256 is stored, with its first characters to tell keys apart. It travels in
``Authorization: Bearer``, never in an address, and never reaches the log.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from ..models import Account
from ..vendor import nexschluessel
from . import program_lists
from .schluessel_store import CONFIG, SchluesselStore

#: Requests one key may make per minute.
PER_MINUTE = 600


@dataclass(frozen=True)
class Caller:
    """Who calls ``/api/v1``: the account with the lists its key was given, and the key's level."""

    reach: program_lists.Reach
    key_id: int
    level: str
    #: When the key runs out (None: never).
    expires_at: datetime | None

    @property
    def writes(self) -> bool:
        return self.level == "write"


def authenticate(db: Session, token: str | None) -> Caller:
    """The caller behind a key. ``KeyRefused`` for anything else: the API is off, no such key, run out, blocked, its
    account out or owing its second factor."""
    found = nexschluessel.authenticate(SchluesselStore(db), CONFIG, token, ("api",))
    account = db.get(Account, int(found.key.account_id))
    assert account is not None
    db.expunge(account)
    return Caller(reach=program_lists.reach(account, found.key.areas), key_id=int(found.key.id),
                  level=found.key.right, expires_at=found.key.expires_at)


_calls_lock = threading.Lock()
_calls: dict[int, deque[float]] = defaultdict(deque)


def brake(key_id: int, now: float | None = None) -> bool:
    """True while the key stays under ``PER_MINUTE`` requests in the last minute; counts this one."""
    now = time.monotonic() if now is None else now
    with _calls_lock:
        seen = _calls[key_id]
        while seen and now - seen[0] > 60:
            seen.popleft()
        if len(seen) >= PER_MINUTE:
            return False
        seen.append(now)
        return True


def forget() -> None:
    with _calls_lock:
        _calls.clear()
