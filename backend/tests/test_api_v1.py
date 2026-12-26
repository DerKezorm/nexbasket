"""The API for programs (``/api/v1``) with an API key: what it gives, what a reading key may not, what stays invisible,
and its walls (off by default, no web page, a brake)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models import Account
from app.services import apitokens, program_lists, recognition, settings_service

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
    assert (me["id"], me["name"], me["level"], me["features"]) == (account.id, "tester", "read", ["lists", "entries", "catalog"])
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


def test_a_request_sent_again_counts_up_once(client: TestClient, account: Account) -> None:
    """The answer got lost, the program asks once more with the same id: 2 and 2 are 4, not 6."""
    home = a_list(client, "Home")
    writes = api(make_key(client, "api", right="write"))
    there = writes.post(f"/api/v1/lists/{home}/entries", json={"text": "2l milk"}).json()["entry"]
    body = {"text": "2l milk", "id": "22222222-bbbb"}
    first = writes.post(f"/api/v1/lists/{home}/entries", json=body).json()
    assert (first["merged"], first["repeated"], first["entry"]["quantity"]) == (True, False, 4)
    again = writes.post(f"/api/v1/lists/{home}/entries", json=body)
    assert again.status_code == 200
    assert again.json() == {"entry": first["entry"], "merged": False, "repeated": True}
    assert again.json()["entry"]["id"] == there["id"] and len(everything()) == 1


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


# --- The catalog ------------------------------------------------------------------------------------------------------


def test_the_catalog_names_everything_in_the_language_of_the_account(client: TestClient, account: Account) -> None:
    reads = api(make_key(client, "api", right="read"))
    raw = json.loads(recognition.CATALOG.read_text(encoding="utf-8"))
    for language in ("de", "en"):
        with SessionLocal() as db:
            db.get(Account, account.id).language = language
            db.commit()
        found = reads.get("/api/v1/catalog").json()
        assert found["departments"] == [{"id": row["id"], "name": row[language]} for row in raw["departments"]]
        wanted = [row for row in raw["items"] if row["id"] != "other"]
        assert [(one["id"], one["name"], one["department"]) for one in found["items"]] == [
            (row["id"], row[language], row["cat"]) for row in wanted]
        assert [[(kind["name"], kind["detail"]) for kind in one["kinds"]] for one in found["items"]] == [
            [(row[language], kind[language]) if kind.get("a") else (kind[language], "") for kind in row["v"]]
            for row in wanted]


def test_every_drawing_the_catalog_names_is_there() -> None:
    drawings = Path(__file__).parents[2] / "frontend" / "public"
    for item in recognition.catalog("en")["items"]:
        for one in (item, *item["kinds"]):
            assert (drawings / one["picture"].lstrip("/")).is_file(), one["picture"]


def test_every_tile_of_the_catalog_puts_exactly_itself_on_a_list(client: TestClient, account: Account) -> None:
    home = a_list(client, "Home")
    writes = api(make_key(client, "api", right="write"))
    tiles = [(item["id"], one) for item in writes.get("/api/v1/catalog").json()["items"]
             for one in (item, *item["kinds"])]
    with SessionLocal() as db:
        who = program_lists.reach(db.get(Account, account.id), None)
        for item_id, one in tiles:
            made = program_lists.add(db, who, home, **one["add"])
            entry = made["entry"]
            assert (entry["item"], made["merged"], entry["icon"], entry["quantity"]) == (
                item_id, False, one["icon"], None), one
            assert (entry["name"], entry["detail"]) == (one["name"], one["detail"]), one
    assert len(everything()) == len(tiles)


def test_an_item_with_its_kind_goes_on_a_list_as_it_is(client: TestClient, account: Account) -> None:
    home = a_list(client, "Home")
    writes = api(make_key(client, "api", right="write"))
    path = f"/api/v1/lists/{home}/entries"
    done = writes.post(path, json={"item": "egg", "kind": "Freiland", "quantity": 10, "note": "small ones"}).json()
    entry = done["entry"]
    assert (entry["item"], entry["quantity"], entry["note"], entry["picture"]) == (
        "egg", 10, "small ones", "/food/egg.svg")
    # The browser's own tile of the same thing counts up there: it is the same thing.
    tile = {"item": "egg", "variant": "Freiland", "label": "Eier", "icon": "egg", "cat": "dairy"}
    assert client.post(f"/api/lists/{home}/entries", json=tile).json()["merged"] is True
    before = everything()
    for wrong in ({}, {"kind": "Freiland"}, {"text": "Eggs", "item": "egg"}, {"text": "Eggs", "kind": "Freiland"},
                  {"item": "egg", "kind": "purple"}, {"item": "nothing"}, {"item": "other"}, {"text": ""}):
        answer = writes.post(path, json=wrong)
        assert (answer.status_code, code(answer)) == (422, "invalid_input"), wrong
    assert everything() == before
    reads = api(make_key(client, "api", right="read"))
    assert reads.post(path, json={"item": "egg"}).status_code == 403


def test_the_picks_of_a_list_go_back_on_it_as_they_were(client: TestClient, account: Account) -> None:
    home, other = a_list(client, "Home"), a_list(client, "Other")
    client.post(f"/api/lists/{home}/items", json={"name": "Grandma's jam", "icon": "honey", "cat": "pantry"})
    client.post(f"/api/lists/{home}/items", json={"name": "Presents", "icon": "l:gift:berry", "cat": "gone"})
    writes = api(make_key(client, "api", right="write"))
    path = f"/api/v1/lists/{home}/entries"
    put = [{"item": "egg", "kind": "Freiland"}, {"item": "milk"}, {"text": "Blue cheese"}, {"text": "Xylophone"},
           {"text": "Grandma's jam"}]
    for body in put * 2:
        entry = writes.post(path, json=body).json()["entry"]
        writes.patch(f"/api/v1/entries/{entry['id']}", json={"bought": True})
    writes.post(path, json={"text": "Butter"})
    before = everything()
    found = writes.get(f"/api/v1/lists/{home}/picks").json()
    assert everything() == before
    assert found["own"] == [
        {"name": "Grandma's jam", "detail": "", "department": "pantry", "icon": "honey",
         "picture": "/food/honey.svg", "add": {"text": "Grandma's jam"}},
        {"name": "Presents", "detail": "", "department": "other", "icon": "l:gift:berry", "picture": None,
         "add": {"text": "Presents"}}]
    assert len(found["often"]) == len(put), "what was on it once is not often"
    assert {one["count"] for one in found["often"]} == {2}
    assert {"item": "egg", "kind": "Freiland"} in [one["add"] for one in found["often"]]
    same = ("name", "detail", "item", "icon", "picture")
    for one in found["often"]:
        entry = writes.post(path, json=one["add"]).json()["entry"]
        assert {key: entry[key] for key in same} == {key: one[key] for key in same}
    assert writes.get(f"/api/v1/lists/{other}/picks").json() == {"own": [], "often": []}


def test_the_picks_of_lists_the_key_does_not_see(client: TestClient, account: Account) -> None:
    home, hidden = a_list(client, "Home"), a_list(client, "Presents")
    with new_client(make_account("ben")) as ben:
        foreign = a_list(ben, "Ben's")
    reads = api(make_key(client, "api", right="read", areas=[home]))
    assert reads.get(f"/api/v1/lists/{home}/picks").status_code == 200
    for closed in (hidden, foreign, 999_999):
        answer = reads.get(f"/api/v1/lists/{closed}/picks")
        assert (answer.status_code, code(answer)) == (404, "not_found")
    assert program().get("/api/v1/catalog").status_code == 401
    assert reads.get("/api/v1/catalog", headers={"Origin": "https://example.com"}).status_code == 403
