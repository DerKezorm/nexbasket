"""The iPhone and iPad app's routes under ``/api/app/1``: the lists with a paired device's key, the account's own
things, a list kept quiet, the silent nudge (``routers/geraete.py``, ``services/geraete.py``, ``services/nudge.py``). The
notification "Anna put … on …": ``test_announce.py``."""

from __future__ import annotations

import secrets
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.models import Account, AppDevice
from app.services import geraete, nudge
from app.vendor.nexgeraete import tokens
from tests.conftest import make_account, new_client, share_list


def pair(account: Account, name: str = "Kims iPhone") -> str:
    """A paired device of ``account``, as the module writes it; gives its key."""
    key = geraete.KEY_PREFIX + secrets.token_urlsafe(32)
    with SessionLocal() as db:
        db.add(AppDevice(account_id=account.id, name=name, key_hash=tokens.digest(key), created_at=geraete.clock()))
        db.commit()
    return key


def app_client(key: str) -> TestClient:
    return TestClient(app, base_url="http://testserver", headers={"Authorization": f"Bearer {key}"})


def test_hello_names_what_the_server_offers() -> None:
    with TestClient(app) as client:
        found = client.get("/api/app/1/hello").json()
    assert found["app"] == "nexbasket"
    assert {"lists", "events", "quiet", "shares"} <= set(found["features"])
    assert found["pairing"] == ["qr", "code", "browser", "icloud"]


def test_a_device_reaches_its_lists_and_nothing_of_the_browser() -> None:
    kim = make_account("kim")
    key = pair(kim)
    with new_client(kim) as browser:
        made = browser.post("/api/lists", json={"name": "Groceries"}).json()
    with app_client(key) as device:
        me = device.get("/api/app/1/me").json()
        assert me["account"]["login"] == "kim"
        assert me["device"]["name"] == "Kims iPhone"
        assert me["limits"]["label"] == 120
        assert "shares" in me["features"]
        lists = device.get("/api/app/1/lists").json()
        assert [found["name"] for found in lists] == ["Groceries"]
        entry_id = "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0"
        body = {"id": entry_id, "label": "Milch", "item": "milk", "icon": "milk", "cat": "dairy"}
        assert device.post(f"/api/app/1/lists/{made['id']}/entries", json=body).json()["merged"] is False
        # The same step once more after a lost answer: nothing twice.
        assert device.post(f"/api/app/1/lists/{made['id']}/entries", json=body).json()["repeated"] is True
        assert device.post(f"/api/app/1/entries/{entry_id}/done").status_code == 200
        # The key opens only the app's routes.
        refused = device.get("/api/lists")
        assert refused.status_code == 403
        assert refused.json()["detail"]["code"] == "browser_only"
    # A browser's session does not open the app's routes.
    with new_client(kim) as browser:
        assert browser.get("/api/app/1/lists").status_code == 401


def test_a_device_that_sends_again_counts_up_once() -> None:
    kim = make_account("kim")
    key = pair(kim)
    with new_client(kim) as browser:
        made = browser.post("/api/lists", json={"name": "Groceries"}).json()
        there = browser.post(f"/api/lists/{made['id']}/entries", json={"label": "Milch", "item": "milk", "qty": 2}).json()
    with app_client(key) as device:
        body = {"id": "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0", "label": "Milch", "item": "milk", "qty": 2}
        path = f"/api/app/1/lists/{made['id']}/entries"
        assert device.post(path, json=body).json()["merged"] is True
        again = device.post(path, json=body).json()
        assert again["repeated"] is True
        assert (again["entry"]["id"], again["entry"]["qty"]) == (there["entry"]["id"], 4)


def test_a_disconnected_device_hears_why() -> None:
    kim = make_account("kim")
    key = pair(kim)
    with SessionLocal() as db:
        db.query(AppDevice).delete()
        db.commit()
    with app_client(key) as device:
        answer = device.get("/api/app/1/lists")
    assert answer.status_code == 401
    assert answer.json()["detail"]["code"] == "device_disconnected"


def test_another_accounts_list_does_not_exist_for_the_device() -> None:
    kim, mila = make_account("kim"), make_account("mila")
    with new_client(mila) as browser:
        made = browser.post("/api/lists", json={"name": "Milas"}).json()
    with app_client(pair(kim)) as device:
        assert device.get(f"/api/app/1/lists/{made['id']}").status_code == 404
        assert device.put(f"/api/app/1/lists/{made['id']}/quiet", json={"quiet": True}).status_code == 404


def test_a_list_kept_quiet() -> None:
    kim = make_account("kim")
    with new_client(kim) as browser:
        made = browser.post("/api/lists", json={"name": "Groceries"}).json()
    with app_client(pair(kim)) as device:
        assert device.put(f"/api/app/1/lists/{made['id']}/quiet", json={"quiet": True}).json() == {
            "quiet_lists": [made["id"]]}
        assert device.get("/api/app/1/me").json()["profile"]["quiet_lists"] == [made["id"]]
        assert device.put(f"/api/app/1/lists/{made['id']}/quiet", json={"quiet": False}).json() == {
            "quiet_lists": []}


def test_the_line_names_three_things_and_counts_the_rest() -> None:
    assert geraete.line("de", "Anna", ["Milch"], "Lebensmittel") == "Anna hat Milch auf Lebensmittel gesetzt."
    assert geraete.line("de", "Anna", ["Milch", "Eier", "Brot"], "Lebensmittel") == (
        "Anna hat Milch, Eier und Brot auf Lebensmittel gesetzt.")
    assert geraete.line("de", "Anna", ["Milch", "Eier", "Brot", "Tee"], "Lebensmittel") == (
        "Anna hat Milch, Eier, Brot und Tee auf Lebensmittel gesetzt.")
    assert geraete.line("en", "Anna", ["Milk", "Eggs", "Bread", "Butter", "Jam"], "Groceries") == (
        "Anna put Milk, Eggs, Bread and 2 more on Groceries.")


@pytest.fixture
def nudged(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, dict[str, Any], str, bool]]:
    found: list[tuple[int, dict[str, Any], str, bool]] = []
    monkeypatch.setattr(geraete, "tell", lambda account_id, kind, body, *, collapse="", quiet=False: found.append(
        (account_id, body, collapse, quiet)) or 1)
    monkeypatch.setattr(geraete, "relay_url", lambda: "https://relay.example")
    now = [1000.0]
    monkeypatch.setattr(nudge, "clock", lambda: now[0])
    nudge.forget()
    found.clear()
    yield found, now
    nudge.forget()


def test_everybody_who_sees_a_changed_list_gets_a_silent_nudge(nudged: Any) -> None:
    found, now = nudged
    kim, mila, olli = make_account("kim"), make_account("mila"), make_account("olli")
    with new_client(kim) as browser:
        made = browser.post("/api/lists", json={"name": "Groceries"}).json()
        share_list(browser, made["id"], mila)
        nudge.flush(now[0] + 100)
        found.clear()
        browser.post(f"/api/lists/{made['id']}/entries", json={"label": "Milk", "item": "milk"})
        browser.post(f"/api/lists/{made['id']}/entries", json={"label": "Eggs", "item": "eggs"})
    quiet = [entry for entry in found if entry[3]]
    assert quiet == [], "a nudge waits a little for more of the same burst"
    now[0] += 200
    assert nudge.flush() == 2
    quiet = [entry for entry in found if entry[3]]
    # Kim too: her phone shows her lists as well. One nudge per account for the burst, none for Olli.
    assert sorted(account_id for account_id, *_ in quiet) == sorted([kim.id, mila.id])
    assert olli.id not in {account_id for account_id, *_ in quiet}
    for account_id, body, collapse, _ in quiet:
        assert body["type"] == geraete.CHANGED and body["account"] == account_id
        assert body["server"] == geraete.server_id()
        assert collapse == nudge.collapse(account_id)
    assert nudge.flush(now[0] + 1000) == 0


def test_nudges_of_an_account_keep_their_distance(nudged: Any) -> None:
    _found, now = nudged
    nudge.note({7})
    assert nudge.flush(now[0] + nudge.DELAY) == 1
    nudge.note({7})
    assert nudge.flush(now[0] + nudge.DELAY + 1) == 0
    assert nudge.flush(now[0] + nudge.DELAY + nudge.GAP) == 1


def test_no_nudge_without_a_relay(nudged: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    found, now = nudged
    found.clear()
    monkeypatch.setattr(geraete, "relay_url", lambda: "")
    nudge.note({7})
    assert nudge.flush(now[0] + 1000) == 0
    assert found == []
