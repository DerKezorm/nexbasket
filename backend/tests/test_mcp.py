"""The AI tools of nexbasket (MCP, shared module ``nexmcp``, mcp 1.1.7): what is nexbasket's own beside the contract
tests in ``tests/nexmcp``. Its six tools, a reading key that changes nothing whatever it calls, lists of others that
answer like lists that do not exist, a key given only some lists, the role on a shared list, the same merging and news
as in the browser, and what ends a key: blocking, "Disconnect all", a deleted list."""

from __future__ import annotations

import base64
import hashlib
import secrets
from email.message import EmailMessage
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app
from app.models import Account
from app.models_basket import BasketList, Entry, LearnedWord
from app.models_mcp import McpKey, McpRequest
from app.services import live, settings_service
from app.vendor.nexmcp.arguments import check

from .conftest import PASSWORD, make_account, new_client, share_list
from .test_mail_language import sent  # noqa: F401

READ = {"list_lists", "list_entries", "request_status"}
WRITE = {"add_entry", "update_entry", "check_entry", "remove_entry"}
REDIRECT = "http://127.0.0.1:33418/callback"


@pytest.fixture(autouse=True)
def both_on(client: TestClient) -> None:
    with SessionLocal() as db:
        settings_service.save(db, {"mcp_enabled": True, "api_tokens_allowed": True})


def program() -> TestClient:
    """A program: no cookie, no tab header."""
    return TestClient(app, base_url="http://testserver")


def make_key(owner: TestClient, kind: str = "mcp", **body: Any) -> str:
    made = owner.post("/api/connections/keys", json={"kind": kind, "name": "Assistant", "areas": "all", **body})
    assert made.status_code == 201, made.text
    return str(made.json()["secret"])


def rpc(secret: str, method: str, params: dict[str, Any] | None = None) -> Any:
    return program().post("/api/mcp", headers={"Authorization": f"Bearer {secret}"},
                          json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


def call(secret: str, tool: str, **args: Any) -> dict[str, Any]:
    answer = rpc(secret, "tools/call", {"name": tool, "arguments": args})
    assert answer.status_code == 200, answer.text
    # A call out of the key's reach may be refused by the protocol instead of the tool.
    found = answer.json()
    return found["result"] if "result" in found else {"isError": True, "content": [{"text": found["error"]["message"]}]}


def data(result: dict[str, Any]) -> Any:
    assert not result.get("isError"), result
    return result["structuredContent"]


def refused(result: dict[str, Any]) -> str:
    assert result.get("isError"), result
    return str(result["content"][0]["text"])


def tools(secret: str) -> dict[str, dict[str, Any]]:
    return {tool["name"]: tool for tool in rpc(secret, "tools/list").json()["result"]["tools"]}


def a_list(owner: TestClient, name: str) -> int:
    made = owner.post("/api/lists", json={"name": name, "icon": "shopping-cart"})
    assert made.status_code == 201, made.text
    return int(made.json()["id"])


def put_on(owner: TestClient, list_id: int, label: str, **values: Any) -> str:
    made = owner.post(f"/api/lists/{list_id}/entries", json={"label": label, **values})
    assert made.status_code == 200, made.text
    return str(made.json()["entry"]["id"])


def everything() -> dict[str, tuple[Any, ...]]:
    """Every entry as it stands in the database."""
    with SessionLocal() as db:
        return {row.id: (row.list_id, row.label, row.item, row.qty, row.unit, row.store, row.comment, row.done_at)
                for row in db.scalars(select(Entry))}


# --- The tools --------------------------------------------------------------------------------------------------------


def test_the_tools_and_which_of_them_only_read(client: TestClient, account: Account) -> None:
    writes = tools(make_key(client, right="write"))
    assert set(writes) == READ | WRITE
    assert {name for name, tool in writes.items() if tool["annotations"]["readOnlyHint"]} == READ
    reads = tools(make_key(client, right="read"))
    assert set(reads) == READ and all(tool["annotations"]["readOnlyHint"] for tool in reads.values())


def test_a_reading_key_gives_the_lists_with_their_open_entries(client: TestClient, account: Account) -> None:
    home, party = a_list(client, "Home"), a_list(client, "Party")
    put_on(client, home, "Milk", item="milk")
    put_on(client, home, "Candles")
    bought = put_on(client, home, "Bread", item="bread")
    client.post(f"/api/entries/{bought}/done")
    put_on(client, party, "Balloons")
    found = data(call(make_key(client, right="read"), "list_lists"))
    assert [(row["id"], row["name"], row["open"], row["role"]) for row in found["lists"]] == [
        (home, "Home", 2, "owner"), (party, "Party", 1, "owner")]
    assert found["open"] == 3


def test_a_reading_key_changes_nothing_whatever_it_calls(client: TestClient, account: Account) -> None:
    home = a_list(client, "Home")
    milk = put_on(client, home, "Milk", item="milk", qty=2)
    secret = make_key(client, right="read")
    before = everything()
    refused(call(secret, "add_entry", list_id=home, text="Bread"))
    refused(call(secret, "update_entry", entry_id=milk, quantity=9))
    refused(call(secret, "check_entry", entry_id=milk))
    refused(call(secret, "remove_entry", entry_id=milk))
    assert everything() == before
    # The same calls do their work with a key that writes: it was the key that stood in the way.
    writes = make_key(client, right="write")
    data(call(writes, "update_entry", entry_id=milk, quantity=9))
    data(call(writes, "remove_entry", entry_id=milk))
    assert everything() == {}


def test_entries_come_as_the_tiles_show_them(client: TestClient, account: Account) -> None:
    home = a_list(client, "Home")
    secret = make_key(client, right="write")
    made = data(call(secret, "add_entry", list_id=home, text="2l oat milk @Lidl", note="the blue one"))
    entry = made["entry"]
    assert made["merged"] is False
    assert (entry["quantity"], entry["unit"], entry["store"], entry["note"]) == (2, "l", "Lidl", "the blue one")
    assert entry["item"] and entry["name"] and entry["department"] and entry["added_by"] == account.shown_name
    # The browser sees the very same entry.
    seen = client.get(f"/api/lists/{home}").json()["entries"]
    assert [(row["id"], row["item"], row["qty"], row["unit"]) for row in seen] == [(entry["id"], entry["item"], 2, "l")]
    # The same thing again counts up, as in the browser.
    again = data(call(secret, "add_entry", list_id=home, text="oat milk"))
    assert again["merged"] is True and again["entry"]["id"] == entry["id"] and len(everything()) == 1


def test_a_learned_word_and_a_lists_own_thing_are_recognised(client: TestClient, account: Account) -> None:
    home, other = a_list(client, "Home"), a_list(client, "Other")
    with SessionLocal() as db:
        db.add(LearnedWord(word="moo", item="milk", variant="", icon="milk"))
        db.commit()
    own = client.post(f"/api/lists/{home}/items", json={"name": "Grandma's jam", "icon": "honey", "cat": "breakfast"})
    assert own.status_code in (200, 201), own.text
    secret = make_key(client, right="write")
    assert data(call(secret, "add_entry", list_id=other, text="3 moo"))["entry"]["item"] == "milk"
    jam = data(call(secret, "add_entry", list_id=home, text="grandma's jam"))["entry"]
    assert jam["name"] == "Grandma's jam"
    with SessionLocal() as db:
        row = db.get(Entry, jam["id"])
        assert row is not None and row.own_label and row.icon == "honey"


def test_change_tick_off_open_again_move_and_remove(client: TestClient, account: Account) -> None:
    home, party = a_list(client, "Home"), a_list(client, "Party")
    secret = make_key(client, right="write")
    entry = data(call(secret, "add_entry", list_id=home, text="2 candles @Ikea"))["entry"]["id"]
    changed = data(call(secret, "update_entry", entry_id=entry, note="white"))
    assert (changed["quantity"], changed["store"], changed["note"]) == (2, "Ikea", "white"), "only what was named"
    cleared = data(call(secret, "update_entry", entry_id=entry, quantity=None, store=""))
    assert (cleared["quantity"], cleared["store"], cleared["note"]) == (None, "", "white")
    renamed = data(call(secret, "update_entry", entry_id=entry, name="500 g flour"))
    assert (renamed["quantity"], renamed["unit"], renamed["note"]) == (500, "g", "white")
    assert "Name at least one field" in refused(call(secret, "update_entry", entry_id=entry))

    assert data(call(secret, "check_entry", entry_id=entry))["bought"] is True
    assert data(call(secret, "list_entries", list_id=home))["entries"] == []
    assert [row["id"] for row in data(call(secret, "list_entries", state="bought"))["entries"]] == [entry]
    assert "Open it again" in refused(call(secret, "update_entry", entry_id=entry, list_id=party))
    assert data(call(secret, "check_entry", entry_id=entry, bought=False))["bought"] is False

    moved = data(call(secret, "update_entry", entry_id=entry, list_id=party))
    assert moved["list_id"] == party
    assert [row["id"] for row in data(call(secret, "list_entries"))["entries"]] == [moved["id"]]
    assert data(call(secret, "remove_entry", entry_id=moved["id"])) == {"id": moved["id"], "removed": True}
    assert everything() == {}


def test_the_pages_of_the_entries_and_wrong_arguments(client: TestClient, account: Account) -> None:
    home = a_list(client, "Home")
    ids = [put_on(client, home, f"Thing {number}") for number in range(5)]
    secret = make_key(client, right="write")
    first = data(call(secret, "list_entries", limit=2))
    last = data(call(secret, "list_entries", limit=2, offset=4))
    assert [row["id"] for row in first["entries"] + last["entries"]] == [*ids[:2], ids[4]]
    assert (first["total"], first["more"], last["more"]) == (5, True, False)
    before = everything()
    for wrong in ({"text": ""}, {"text": "x" * 121}, {"text": "Milk", "quantity": 0}, {"text": "Milk", "unit": "ton"},
                  {"text": "Milk", "colour": "red"}, {"text": "@Lidl"}):
        refused(call(secret, "add_entry", list_id=home, **wrong))
    assert everything() == before


def test_the_schemas_name_only_what_the_tools_take(client: TestClient, account: Account) -> None:
    for name, tool in tools(make_key(client, right="write")).items():
        schema = tool["inputSchema"]
        assert schema["additionalProperties"] is False, name
        assert check(schema, {"nonsense": 1}), name


# --- What a key sees --------------------------------------------------------------------------------------------------


def test_lists_of_others_stay_invisible(client: TestClient, account: Account) -> None:
    mine = a_list(client, "Home")
    with new_client(make_account("ben")) as ben:
        theirs = a_list(ben, "Presents")
        ring = put_on(ben, theirs, "A ring")
        # The operator's key too: it is no more than any other.
        secret = make_key(client, right="write")
        assert [row["id"] for row in data(call(secret, "list_lists"))["lists"]] == [mine]
        assert data(call(secret, "list_entries"))["entries"] == []
        before = everything()
        foreign = [
            call(secret, "list_entries", list_id=theirs), call(secret, "add_entry", list_id=theirs, text="Milk"),
            call(secret, "update_entry", entry_id=ring, note="seen"), call(secret, "check_entry", entry_id=ring),
            call(secret, "remove_entry", entry_id=ring),
        ]
        missing = [
            call(secret, "list_entries", list_id=99999), call(secret, "add_entry", list_id=99999, text="Milk"),
            call(secret, "update_entry", entry_id="no-such-one", note="seen"),
            call(secret, "check_entry", entry_id="no-such-one"), call(secret, "remove_entry", entry_id="no-such-one"),
        ]
        assert [refused(one) for one in foreign] == [refused(one) for one in missing], "both answer the same"
        own = put_on(client, mine, "Milk", item="milk")
        refused(call(secret, "update_entry", entry_id=own, list_id=theirs))
        assert {key: row for key, row in everything().items() if key != own} == before


def test_a_key_sees_only_the_lists_it_was_given(client: TestClient, account: Account) -> None:
    home, secret_list = a_list(client, "Home"), a_list(client, "Presents")
    ring = put_on(client, secret_list, "A ring")
    milk = put_on(client, home, "Milk", item="milk")
    secret = make_key(client, right="write", areas=[home])
    found = data(call(secret, "list_lists"))
    assert [row["id"] for row in found["lists"]] == [home] and found["open"] == 1
    assert [row["id"] for row in data(call(secret, "list_entries"))["entries"]] == [milk]
    before = everything()
    for result in (call(secret, "list_entries", list_id=secret_list), call(secret, "check_entry", entry_id=ring),
                   call(secret, "remove_entry", entry_id=ring),
                   call(secret, "add_entry", list_id=secret_list, text="Milk"),
                   call(secret, "update_entry", entry_id=milk, list_id=secret_list)):
        assert "Not found." in refused(result)
    assert everything() == before


def test_the_role_on_a_shared_list_counts_for_a_key_too(client: TestClient, account: Account) -> None:
    anna = make_account("anna")
    looks, edits = a_list(client, "Only look"), a_list(client, "Together")
    share_list(client, looks, anna, "read")
    share_list(client, edits, anna, "edit")
    bread = put_on(client, looks, "Bread", item="bread")
    with new_client(anna) as browser:
        secret = make_key(browser, right="write")
        roles = {row["id"]: (row["role"], row["writable"]) for row in data(call(secret, "list_lists"))["lists"]}
        assert roles == {looks: ("view", False), edits: ("edit", True)}
        assert [row["id"] for row in data(call(secret, "list_entries", list_id=looks))["entries"]] == [bread]
        before = everything()
        for result in (call(secret, "add_entry", list_id=looks, text="Milk"),
                       call(secret, "check_entry", entry_id=bread), call(secret, "remove_entry", entry_id=bread),
                       call(secret, "update_entry", entry_id=bread, note="x")):
            assert "Not found." not in refused(result), "it is seen, only not changed"
        assert everything() == before
        assert data(call(secret, "add_entry", list_id=edits, text="Milk"))["entry"]["added_by"] == anna.shown_name
        # No longer shared: gone for the key at once.
        client.delete(f"/api/sharing/list/{edits}/people/{anna.id}")
        assert [row["id"] for row in data(call(secret, "list_lists"))["lists"]] == [looks]


def test_a_change_by_a_key_reaches_everybody_on_the_list(client: TestClient, account: Account,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    anna = make_account("anna")
    home = a_list(client, "Home")
    share_list(client, home, anna)
    heard: list[tuple[set[int], int]] = []
    publish = live.publish

    def listen(accounts: Any, list_id: int, *rest: Any) -> None:
        heard.append((set(accounts), list_id))
        publish(accounts, list_id, *rest)

    monkeypatch.setattr(live, "publish", listen)
    data(call(make_key(client, right="write"), "add_entry", list_id=home, text="Milk"))
    assert heard == [({account.id, anna.id}, home)]


def test_no_key_keeps_the_number_of_a_deleted_list(client: TestClient, account: Account) -> None:
    """SQLite gives the number of the last list again: the next list must not fall to the old key."""
    home = a_list(client, "Home")
    party = a_list(client, "Party")
    secret = make_key(client, right="write", areas=[home, party])
    only = make_key(client, right="write", areas=[party])
    api = make_key(client, "api", right="read", areas=[party])
    assert client.delete(f"/api/lists/{party}").status_code == 204
    presents = a_list(client, "Presents")
    assert presents == party, "the case this test is about"
    assert [row["id"] for row in data(call(secret, "list_lists"))["lists"]] == [home]
    # A key left without any list sees none, not all.
    assert data(call(only, "list_lists"))["lists"] == []
    assert program().get("/api/v1/lists", headers={"Authorization": f"Bearer {api}"}).json()["lists"] == []


# --- What opens and ends a key ----------------------------------------------------------------------------------------


def test_mcp_is_off_until_the_operator_opens_it(client: TestClient, account: Account) -> None:
    secret = make_key(client)
    with SessionLocal() as db:
        assert settings_service.DEFAULTS["mcp_enabled"] is False
        assert settings_service.DEFAULTS["api_tokens_allowed"] is False
        settings_service.save(db, {"mcp_enabled": False})
    assert rpc(secret, "ping").status_code == 404
    with SessionLocal() as db:
        settings_service.save(db, {"mcp_enabled": True})
    assert rpc(secret, "ping").status_code == 200


def test_no_key_opens_another_door(client: TestClient, account: Account) -> None:
    home = a_list(client, "Home")
    mcp_secret, api_secret = make_key(client, right="write"), make_key(client, "api", right="write")
    assert mcp_secret.startswith("nbam_") and api_secret.startswith("nbak_")
    with_mcp, with_api = ({"Authorization": f"Bearer {secret}"} for secret in (mcp_secret, api_secret))
    assert program().get("/api/v1/lists", headers=with_api).status_code == 200
    assert program().get("/api/v1/lists", headers=with_mcp).status_code == 401
    assert rpc(api_secret, "ping").status_code == 401
    for headers in (with_mcp, with_api):
        for path in ("/api/lists", f"/api/lists/{home}", "/api/app/1/me", "/api/app/1/lists", "/api/connections/keys"):
            assert program().get(path, headers=headers).status_code in (401, 403), path


def _connect(owner: TestClient) -> dict[str, Any]:
    """A program registers and trades its code without a tab header; the account agrees in its browser."""
    registered = program().post("/api/oauth/register",
                                json={"client_name": "Probe program", "redirect_uris": [REDIRECT]})
    assert registered.status_code == 201, registered.text
    client_id = registered.json()["client_id"]
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    params = {"client_id": client_id, "redirect_uri": REDIRECT, "response_type": "code", "code_challenge": challenge,
              "code_challenge_method": "S256", "state": "s1"}
    assert owner.get("/api/oauth/authorize", params=params).status_code == 200
    agreed = owner.post("/api/oauth/authorize", json={**params, "allow": True, "level": "write"})
    assert agreed.status_code == 200, agreed.text
    code = parse_qs(urlsplit(agreed.json()["redirect"]).query)["code"][0]
    traded = program().post("/api/oauth/token", data={"grant_type": "authorization_code", "code": code,
                                                      "redirect_uri": REDIRECT, "client_id": client_id,
                                                      "code_verifier": verifier})
    assert traded.status_code == 200, traded.text
    return {"client_id": client_id, **traded.json()}


def test_a_program_connects_itself_and_works_with_the_lists(client: TestClient, account: Account) -> None:
    home = a_list(client, "Home")
    tokens = _connect(client)
    assert data(call(tokens["access_token"], "list_lists"))["lists"][0]["id"] == home
    found = program().get("/.well-known/oauth-authorization-server").json()
    assert found["token_endpoint"].endswith("/api/oauth/token")


def _block(operator: TestClient, account: Account, on: bool) -> None:
    answer = operator.post(f"/api/accounts/{account.id}/{'block' if on else 'unblock'}",
                           json={"current_password": PASSWORD})
    assert answer.status_code == 204, answer.text


def test_blocking_ends_programs_and_rests_keys_made_by_hand(client: TestClient, account: Account) -> None:
    anna = make_account("anna")
    with new_client(anna) as browser:
        a_list(browser, "Home")
        secret, api = make_key(browser), make_key(browser, "api")
        tokens = _connect(browser)
    headers = {"Authorization": f"Bearer {api}"}
    _block(client, anna, True)
    assert rpc(secret, "ping").status_code == rpc(tokens["access_token"], "ping").status_code == 401
    assert program().get("/api/v1/me", headers=headers).status_code == 401
    _block(client, anna, False)
    assert rpc(secret, "ping").status_code == 200 and program().get("/api/v1/me", headers=headers).status_code == 200
    assert rpc(tokens["access_token"], "ping").status_code == 401, "a program connects anew (E42)"


def test_disconnect_all_ends_every_key(client: TestClient, account: Account) -> None:
    a_list(client, "Home")
    secret, api = make_key(client), make_key(client, "api")
    tokens = _connect(client)
    kinds = [str(entry["id"]).split("-")[0] for entry in client.get("/api/auth/access").json()["access"]]
    assert (kinds.count("mcp"), kinds.count("token")) == (2, 1)
    assert client.post("/api/auth/access/disconnect").status_code == 200
    assert rpc(secret, "ping").status_code == rpc(tokens["access_token"], "ping").status_code == 401
    assert program().get("/api/v1/me", headers={"Authorization": f"Bearer {api}"}).status_code == 401
    with SessionLocal() as db:
        assert db.query(McpKey).count() == 0


# --- "Ask" ------------------------------------------------------------------------------------------------------------


def _ask(owner: TestClient, tool: str) -> None:
    key = next(key["id"] for key in owner.get("/api/connections/keys").json()["keys"] if key["kind"] == "mcp")
    answer = owner.put(f"/api/connections/mcp/keys/{key}/rights", json={"rights": {tool: "ask"}})
    assert answer.status_code == 200, answer.text


def test_a_tool_set_to_ask_waits_for_the_yes_and_tells_by_mail(
    client: TestClient, account: Account, sent: list[EmailMessage],  # noqa: F811
) -> None:
    with SessionLocal() as db:
        row = db.get(Account, account.id)
        assert row is not None
        row.email, row.email_confirmed, row.language = "tester@example.com", True, "en"
        settings_service.save(db, {"public_url": "https://basket.example.com"})
        db.commit()
    home = a_list(client, "Home")
    ring = put_on(client, home, "A ring")
    secret = make_key(client, right="write")
    _ask(client, "remove_entry")
    result = call(secret, "remove_entry", entry_id=ring)
    assert "waiting" in result["content"][0]["text"] and ring in everything()
    with SessionLocal() as db:
        request = db.scalars(select(McpRequest)).one()
        assert request.summary == "Take “A ring” off “Home”"
        number = request.id
    from app.services.post_store import PostStore
    from app.vendor import nexpost

    with SessionLocal() as db:
        nexpost.outbox.run_once(PostStore(db))
    nexpost.outbox.settle()
    told = [mail for mail in sent if "waits for your yes" in str(mail["Subject"])]
    assert len(told) == 1 and told[0]["To"] == "tester@example.com"
    text = told[0].get_body(("plain",)).get_content()  # type: ignore[union-attr]
    assert "Assistant" in text and "A ring" in text and f"https://basket.example.com/mcp/requests/{number}" in text
    approved = client.post(f"/api/connections/mcp/requests/{number}/approve", json={"confirm": True})
    assert approved.status_code == 200, approved.text
    assert everything() == {}


def test_the_line_of_a_request_names_nothing_the_key_may_not_see(client: TestClient, account: Account) -> None:
    home = a_list(client, "Home")
    with new_client(make_account("ben")) as ben:
        ring = put_on(ben, a_list(ben, "Presents"), "A ring")
    assert home
    secret = make_key(client, right="write")
    _ask(client, "remove_entry")
    call(secret, "remove_entry", entry_id=ring)
    with SessionLocal() as db:
        assert all("ring" not in (row.summary or "") for row in db.scalars(select(McpRequest)))
        assert db.query(BasketList).count() == 2
