"""The API for programs (``/api/v1``) with an API key: what it gives, what a reading key may not, what stays invisible,
and its walls (off by default, no web page, a brake)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models import Account
from app.services import apitokens, settings_service

from .conftest import make_account, new_client
from .test_mcp import a_list, both_on, everything, make_key, program, put_on  # noqa: F401


def api(secret: str) -> TestClient:
    client = program()
    client.headers["Authorization"] = f"Bearer {secret}"
    return client


def code(response: Any) -> str:
    return str(response.json()["detail"]["code"])


def test_me_and_the_lists(client: TestClient, account: Account) -> None:
    home = a_list(client, "Home")
    put_on(client, home, "Milk", item="milk")
    reads = api(make_key(client, "api", right="read"))
    me = reads.get("/api/v1/me").json()
    assert (me["id"], me["name"], me["level"], me["features"]) == (account.id, "tester", "read", ["lists", "entries"])
    assert me["expires_at"], "a new key runs out"
    found = reads.get("/api/v1/lists").json()
    assert found["open"] == 1 and found["lists"][0] == {
        "id": home, "name": "Home", "icon": "shopping-cart", "color": "", "role": "owner", "writable": True,
        "shared": False, "open": 1, "new": 0}
    assert reads.get(f"/api/v1/lists/{home}").json() == found["lists"][0]


def test_an_entry_from_the_first_word_to_its_end(client: TestClient, account: Account) -> None:
    home, party = a_list(client, "Home"), a_list(client, "Party")
    writes = api(make_key(client, "api", right="write"))
    body = {"text": "2l milk @Lidl", "id": "11111111-aaaa"}
    made = writes.post(f"/api/v1/lists/{home}/entries", json=body).json()
    entry = made["entry"]
    assert (entry["item"], entry["quantity"], entry["unit"], entry["store"]) == ("milk", 2, "l", "Lidl")
    assert writes.post(f"/api/v1/lists/{home}/entries", json=body).json()["repeated"] is True
    assert len(everything()) == 1
    assert writes.get(f"/api/v1/entries/{entry['id']}").json() == entry
    done = writes.patch(f"/api/v1/entries/{entry['id']}", json={"note": "fresh", "bought": True}).json()
    assert done["bought"] is True and done["note"] == "fresh" and done["bought_by"] == account.shown_name
    moved = writes.patch(f"/api/v1/entries/{entry['id']}", json={"list_id": party})
    assert (moved.status_code, code(moved)) == (409, "entry_bought")
    moved = writes.patch(f"/api/v1/entries/{entry['id']}", json={"list_id": party, "bought": False}).json()
    assert moved["list_id"] == party and moved["bought"] is False
    assert writes.get("/api/v1/entries", params={"list_id": party}).json()["total"] == 1
    assert writes.delete(f"/api/v1/entries/{moved['id']}").status_code == 204
    assert everything() == {}


def test_a_reading_key_changes_nothing(client: TestClient, account: Account) -> None:
    home = a_list(client, "Home")
    milk = put_on(client, home, "Milk", item="milk")
    reads = api(make_key(client, "api", right="read"))
    before = everything()
    for answer in (reads.post(f"/api/v1/lists/{home}/entries", json={"text": "Bread"}),
                   reads.patch(f"/api/v1/entries/{milk}", json={"bought": True}),
                   reads.delete(f"/api/v1/entries/{milk}")):
        assert (answer.status_code, code(answer)) == (403, "token_reads_only")
    assert everything() == before


def test_lists_of_others_and_lists_not_given_answer_like_none(client: TestClient, account: Account) -> None:
    home, hidden = a_list(client, "Home"), a_list(client, "Presents")
    ring = put_on(client, hidden, "A ring")
    with new_client(make_account("ben")) as ben:
        foreign = a_list(ben, "Ben's")
        wish = put_on(ben, foreign, "A wish")
    writes = api(make_key(client, "api", right="write", areas=[home]))
    assert [row["id"] for row in writes.get("/api/v1/lists").json()["lists"]] == [home]
    before = everything()
    for list_id, entry in ((hidden, ring), (foreign, wish), (99999, "no-such-entry")):
        for answer in (writes.get(f"/api/v1/lists/{list_id}"), writes.get("/api/v1/entries", params={"list_id": list_id}),
                       writes.post(f"/api/v1/lists/{list_id}/entries", json={"text": "Milk"}),
                       writes.get(f"/api/v1/entries/{entry}"), writes.delete(f"/api/v1/entries/{entry}"),
                       writes.patch(f"/api/v1/entries/{entry}", json={"bought": True})):
            assert (answer.status_code, answer.json()["detail"]) == (404, {"code": "not_found", "message": "Not found."})
    # An id already used on a list the key does not see gives nothing of it away.
    taken = writes.post(f"/api/v1/lists/{home}/entries", json={"text": "Milk", "id": ring})
    assert (taken.status_code, code(taken)) == (404, "not_found")
    assert everything() == before


def test_the_walls_before_the_api(client: TestClient, account: Account, monkeypatch: pytest.MonkeyPatch) -> None:
    secret = make_key(client, "api")
    assert code(api("nbak_wrong").get("/api/v1/me")) == "token_invalid"
    assert client.get("/api/v1/me").status_code == 401, "the session of a browser counts for nothing here"
    page = api(secret).get("/api/v1/me", headers={"Origin": "https://example.com"})
    assert (page.status_code, code(page)) == (403, "origin_refused")
    monkeypatch.setattr(apitokens, "PER_MINUTE", 2)
    apitokens.forget()
    answers = [api(secret).get("/api/v1/me") for _ in range(3)]
    assert [answer.status_code for answer in answers] == [200, 200, 429]
    assert answers[2].headers["Retry-After"] == "60" and code(answers[2]) == "slow_down"
    with SessionLocal() as db:
        settings_service.save(db, {"api_tokens_allowed": False})
    off = api(secret).get("/api/v1/me")
    assert (off.status_code, code(off)) == (401, "api_off")
