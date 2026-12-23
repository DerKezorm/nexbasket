"""The push to the app's widgets, nexbasket's part (``services/widget_push.py``): what its widgets show, who hears of a
change on a list, what goes with a device. When and how often one goes, and what happens when the relay refuses, is the
shared module's (``tests/nexgeraete``, and its own tests)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import Account, AppDevice, utcnow
from app.models_widget import WidgetPush
from app.services import geraete
from app.services.widget_push import WIDGETS
from tests.conftest import make_account, new_client, share_list
from tests.test_app1 import app_client, pair

#: Long enough for the next push to the same account.
NEXT = WIDGETS.gap + WIDGETS.quiet


class Relay:
    """What went out."""

    def __init__(self) -> None:
        self.posts: list[dict[str, Any]] = []
        self.now = 1000.0

    def send(self, url: str, body: dict[str, Any]) -> int:
        assert url == "https://push.nexapps.dev/v1/send"
        if body.get("widget"):
            self.posts.append(body)
        return 200

    def after(self, seconds: float) -> list[str]:
        """The tickets told once ``seconds`` have passed."""
        self.now += seconds
        self.posts.clear()
        WIDGETS.flush()
        return sorted(post["ticket"] for post in self.posts)


@pytest.fixture
def relay(monkeypatch: pytest.MonkeyPatch) -> Iterator[Relay]:
    found = Relay()
    monkeypatch.setattr(geraete.Hooks, "send", staticmethod(found.send))
    monkeypatch.setattr(WIDGETS, "clock", lambda: found.now)
    WIDGETS.forget()
    yield found
    WIDGETS.forget()


def phone(account: Account, ticket: str, name: str = "Kims iPhone") -> TestClient:
    device = app_client(pair(account, name))
    assert device.put("/api/app/1/widgets/push", json={"ticket": ticket}).status_code == 204
    return device


def new_list(client: TestClient, name: str = "Groceries") -> int:
    return client.post("/api/lists", json={"name": name}).json()["id"]


def put(client: TestClient, list_id: int, label: str, base: str = "/api") -> str:
    answer = client.post(f"{base}/lists/{list_id}/entries", json={"label": label, "icon": "other", "cat": "other"})
    assert answer.status_code == 200, answer.text
    return answer.json()["entry"]["id"]


def tickets_kept() -> dict[int, str]:
    with SessionLocal() as db:
        return {row.device_id: row.ticket for row in db.query(WidgetPush)}


def test_the_way_is_named_only_while_there_is_a_relay(monkeypatch: pytest.MonkeyPatch) -> None:
    kim = make_account("kim")
    with TestClient(app) as client, app_client(pair(kim)) as device:
        for relay, named in (("https://relay.example", True), ("", False)):
            monkeypatch.setattr(get_settings(), "push_relay", relay)
            assert ("widget_push" in client.get("/api/app/1/hello").json()["features"]) is named
            assert ("widget_push" in device.get("/api/app/1/me").json()["features"]) is named


def test_the_widgets_of_everybody_on_the_list_hear_nothing_but_that(relay: Relay) -> None:
    kim, anna, olli = make_account("kim"), make_account("anna"), make_account("olli")
    with new_client(anna) as browser, phone(kim, "w-kim"), phone(anna, "w-anna"), phone(olli, "w-olli"):
        shared = new_list(browser)
        share_list(browser, shared, kim)
        put(browser, shared, "Milch")
        assert relay.after(WIDGETS.quiet) == ["w-anna", "w-kim"]
        assert all(set(post) == {"ticket", "widget", "collapse"} for post in relay.posts)


def test_only_what_a_widget_shows_counts(relay: Relay) -> None:
    kim, anna = make_account("kim"), make_account("anna")
    with new_client(anna) as browser, new_client(kim) as other, phone(kim, "w-kim"):
        groceries = new_list(browser)
        share_list(browser, groceries, kim)
        milk = put(browser, groceries, "Milch")
        assert relay.after(WIDGETS.quiet) == ["w-kim"]

        def told(status: int) -> list[str]:
            assert status < 300
            return relay.after(NEXT)

        assert told(browser.patch(f"/api/entries/{milk}", json={"comment": "die grüne", "store": "Edeka"}).status_code) == []
        assert told(other.post(f"/api/lists/{groceries}/seen").status_code) == []
        thing = {"name": "Luftballons", "icon": "other", "cat": "other"}
        assert told(browser.post(f"/api/lists/{groceries}/items", json=thing).status_code) == []
        # Put on and taken off again before anybody was told: as before.
        slip = put(browser, groceries, "Versehen")
        assert told(browser.delete(f"/api/entries/{slip}").status_code) == []

        assert told(browser.patch(f"/api/entries/{milk}", json={"qty": 3}).status_code) == ["w-kim"]
        assert told(browser.post(f"/api/entries/{milk}/done").status_code) == ["w-kim"]
        look = {"name": "Lebensmittel", "icon": "house", "color": ""}
        assert told(browser.patch(f"/api/lists/{groceries}", json=look).status_code) == ["w-kim"]
        assert told(browser.delete(f"/api/lists/{groceries}").status_code) == ["w-kim"], "it goes from the widget too"


def test_the_device_that_did_it_knows_already(relay: Relay) -> None:
    kim = make_account("kim")
    with new_client(kim) as browser, phone(kim, "w-phone") as device, phone(kim, "w-pad", "Kims iPad"):
        groceries = new_list(browser)
        assert relay.after(WIDGETS.quiet) == ["w-pad", "w-phone"]
        put(device, groceries, "Milch", "/api/app/1")
        assert relay.after(NEXT) == ["w-pad"]
        # Somebody else at it in the same burst: both hear.
        put(device, groceries, "Eier", "/api/app/1")
        put(browser, groceries, "Brot")
        assert relay.after(NEXT) == ["w-pad", "w-phone"]


def test_it_goes_with_the_device(relay: Relay) -> None:
    kim = make_account("kim")
    with phone(kim, "w-kim") as device:
        assert device.delete("/api/app/1/device").status_code == 204
    assert tickets_kept() == {}
    with phone(kim, "w-kim"):
        with SessionLocal() as db:
            assert geraete.disconnect_all(db, kim.id) == 1
        assert tickets_kept() == {}
    with phone(kim, "w-kim"):
        with SessionLocal() as db:
            db.delete(db.get(Account, kim.id))
            db.commit()
        assert tickets_kept() == {}


@pytest.mark.parametrize("out", ["blocked_at", "deleted_at"])
def test_an_account_that_is_out_hears_nothing(relay: Relay, out: str) -> None:
    kim, anna = make_account("kim"), make_account("anna")
    with new_client(anna) as browser, phone(kim, "w-kim"):
        groceries = new_list(browser)
        share_list(browser, groceries, kim)
        with SessionLocal() as db:
            setattr(db.get(Account, kim.id), out, utcnow())
            db.commit()
        put(browser, groceries, "Milch")
        assert relay.after(WIDGETS.quiet) == []


def test_switched_off_background_sync_counts_for_widgets_and_refused_notifications_do_not(relay: Relay) -> None:
    kim = make_account("kim")
    with new_client(kim) as browser, phone(kim, "w-kim") as device:
        # Never a ticket for notifications (refused on the device): the widgets hear all the same.
        with SessionLocal() as db:
            assert db.query(AppDevice).one().push_ticket is None
        groceries = new_list(browser)
        assert relay.after(WIDGETS.quiet) == ["w-kim"]
        assert device.put("/api/app/1/push/kinds", json={"changed": False}).status_code == 200
        put(browser, groceries, "Milch")
        assert relay.after(NEXT) == []


def test_what_the_server_before_the_module_kept_costs_no_push(relay: Relay) -> None:
    """0.2.0 wrote the mark itself (SHA-256 of the same picture): an update draws no widget anew."""
    kim = make_account("kim")
    with new_client(kim) as browser, phone(kim, "w-kim"):
        put(browser, new_list(browser), "Milch")
        relay.after(WIDGETS.quiet)
        with SessionLocal() as db:
            [row] = db.query(WidgetPush)
            assert row.shown == before_the_module(db, kim.id)


def before_the_module(db: Any, account_id: int) -> str:
    import hashlib
    import json

    from app.services.widget_push import picture

    found = picture(geraete.GeraeteStore(db), account_id)
    return hashlib.sha256(json.dumps(found, ensure_ascii=False).encode("utf-8")).hexdigest()


def test_the_server_starts_the_beat(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without it no widget ever hears, and no other test would notice."""
    started: list[Any] = []

    async def beat(stop: Any) -> None:
        started.append(stop)

    monkeypatch.setattr(get_settings(), "disable_background", False)
    monkeypatch.setattr(WIDGETS, "run_forever", beat)
    with TestClient(app):
        pass
    assert len(started) == 1
