"""Lists, entries, sharing and learned words."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.models import Account

from .conftest import make_account, new_client, share_list


def _list(client: TestClient, name: str = "Zuhause") -> dict:
    response = client.post("/api/lists", json={"name": name, "icon": "home"})
    assert response.status_code == 201, response.text
    return response.json()


def _add(client: TestClient, list_id: int, **values: object) -> dict:
    body = {"label": "Milch", "item": "milk", "icon": "milk", "cat": "dairy", **values}
    response = client.post(f"/api/lists/{list_id}/entries", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_a_list_holds_entries_and_the_same_thing_twice_counts_up(client: TestClient, account: Account) -> None:
    row = _list(client)
    first = _add(client, row["id"], label="Toastbrot", item="bread", variant="toast", icon="toast", cat="bakery")
    assert first["merged"] is False
    again = _add(client, row["id"], label="toastbrot", item="bread", variant="toast", icon="toast", cat="bakery")
    assert again["merged"] is True and again["entry"]["qty"] == 2
    other = _add(client, row["id"], label="Graubrot", item="bread", variant="grey", icon="bread", cat="bakery")
    assert other["merged"] is False
    shown = client.get(f"/api/lists/{row['id']}").json()
    assert [entry["label"] for entry in shown["entries"]] == ["Toastbrot", "Graubrot"]
    assert client.get("/api/lists").json()[0]["open"] == 2


def test_the_same_step_twice_adds_nothing_twice(client: TestClient, account: Account) -> None:
    row = _list(client)
    _add(client, row["id"], id="11111111-aaaa")
    repeated = _add(client, row["id"], id="11111111-aaaa")
    assert repeated["repeated"] is True
    assert len(client.get(f"/api/lists/{row['id']}").json()["entries"]) == 1


def test_the_same_step_twice_counts_up_once(client: TestClient, account: Account) -> None:
    """0.4.0 forgot the id of a step that only counted something up: 2, and 2 more sent twice, made 6."""
    row = _list(client)
    there = _add(client, row["id"], qty=2)["entry"]
    first = _add(client, row["id"], id="22222222-bbbb", qty=2)
    assert first["merged"] is True and first["repeated"] is False and first["entry"]["qty"] == 4
    for _ in range(2):
        again = _add(client, row["id"], id="22222222-bbbb", qty=2)
        assert again == {"entry": first["entry"], "merged": False, "repeated": True}
    shown = client.get(f"/api/lists/{row['id']}").json()["entries"]
    assert [(entry["id"], entry["qty"]) for entry in shown] == [(there["id"], 4)]
    # Another step is another step, and one without an id always counts.
    assert _add(client, row["id"], id="33333333-cccc", qty=2)["entry"]["qty"] == 6
    assert _add(client, row["id"])["entry"]["qty"] == 7
    assert _add(client, row["id"])["entry"]["qty"] == 8


def test_a_step_that_counted_up_puts_nothing_on_again_once_it_is_bought(client: TestClient, account: Account) -> None:
    row = _list(client)
    there = _add(client, row["id"])["entry"]
    _add(client, row["id"], id="22222222-bbbb")
    client.post(f"/api/entries/{there['id']}/done")
    again = _add(client, row["id"], id="22222222-bbbb")
    assert again["repeated"] is True and again["entry"]["id"] == there["id"] and again["entry"]["done_at"]
    assert client.get(f"/api/lists/{row['id']}").json()["entries"] == []


def test_the_id_of_a_step_that_counted_up_opens_no_other_list(client: TestClient, account: Account) -> None:
    row = _list(client)
    _add(client, row["id"])
    _add(client, row["id"], id="22222222-bbbb")
    with new_client(make_account("anna")) as as_anna:
        hers = _list(as_anna, "Annas")
        answer = as_anna.post(f"/api/lists/{hers['id']}/entries", json={"label": "Milch", "id": "22222222-bbbb"})
        assert answer.status_code == 404 and answer.json()["detail"]["code"] == "not_found"


def test_steps_that_counted_up_are_forgotten_in_time_and_with_their_entry(client: TestClient, account: Account) -> None:
    from sqlalchemy import select, update

    from app.db import SessionLocal
    from app.models import utcnow
    from app.models_basket import CountedStep
    from app.routers.lists import KEEP_STEPS

    def known() -> set[str]:
        with SessionLocal() as db:
            return set(db.scalars(select(CountedStep.id)))

    row = _list(client)
    milk = _add(client, row["id"])["entry"]
    _add(client, row["id"], id="22222222-bbbb")
    _add(client, row["id"], id="33333333-cccc")
    with SessionLocal() as db:
        db.execute(update(CountedStep).where(CountedStep.id == "22222222-bbbb").values(at=utcnow() - KEEP_STEPS * 1.01))
        db.execute(update(CountedStep).where(CountedStep.id == "33333333-cccc").values(at=utcnow() - KEEP_STEPS * 0.99))
        db.commit()
    _add(client, row["id"], id="44444444-dddd")
    assert known() == {"33333333-cccc", "44444444-dddd"}
    assert client.delete(f"/api/entries/{milk['id']}").status_code == 204
    assert known() == set()
    # A list or an account that goes takes them along as well.
    _add(client, row["id"])
    _add(client, row["id"], id="55555555-eeee")
    assert known() == {"55555555-eeee"}
    assert client.delete(f"/api/lists/{row['id']}").status_code == 204
    assert known() == set()


def test_a_step_sent_again_while_the_first_is_at_work_counts_up_once(client: TestClient, account: Account,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """A program that gives up waiting sends again although the server is still busy with the first one."""
    import time
    from concurrent.futures import ThreadPoolExecutor

    from app.routers import lists as router

    row = _list(client)
    _add(client, row["id"], qty=2)
    real = router._same_kind

    def slow(entry: object, body: object) -> bool:
        time.sleep(0.1)
        return real(entry, body)  # type: ignore[arg-type]

    monkeypatch.setattr(router, "_same_kind", slow)
    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(lambda _: _add(client, row["id"], id="22222222-bbbb", qty=2), range(4)))
    assert sorted(answer["repeated"] for answer in answers) == [False, True, True, True]
    assert client.get(f"/api/lists/{row['id']}").json()["entries"][0]["qty"] == 4


def test_a_database_of_0_4_0_gets_the_table_at_the_start(client: TestClient, account: Account) -> None:
    from app.db import engine, init_db

    row = _list(client)
    _add(client, row["id"], qty=2)
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP TABLE counted_steps")
    init_db()
    for _ in range(2):
        assert _add(client, row["id"], id="22222222-bbbb", qty=2)["entry"]["qty"] == 4


def test_bought_goes_to_recent_and_comes_back(client: TestClient, account: Account) -> None:
    row = _list(client)
    entry = _add(client, row["id"], qty=2, unit="l", store="Lidl", comment="nur bei Lidl")["entry"]
    assert client.post(f"/api/entries/{entry['id']}/done").json()["done_at"]
    shown = client.get(f"/api/lists/{row['id']}").json()
    assert shown["entries"] == [] and shown["recent"][0]["comment"] == "nur bei Lidl"
    client.post(f"/api/entries/{entry['id']}/undone")
    assert len(client.get(f"/api/lists/{row['id']}").json()["entries"]) == 1
    patched = client.patch(f"/api/entries/{entry['id']}", json={"qty": 3, "comment": "Bio"}).json()
    assert patched["qty"] == 3 and patched["comment"] == "Bio"
    assert client.delete(f"/api/entries/{entry['id']}").status_code == 204


def test_sharing_lets_a_member_add_and_a_viewer_only_look(client: TestClient, account: Account) -> None:
    anna = make_account("anna")
    ben = make_account("ben")
    row = _list(client)
    share_list(client, row["id"], anna, "edit")
    share_list(client, row["id"], ben, "read")
    with new_client(anna) as as_anna, new_client(ben) as as_ben:
        assert [shown["id"] for shown in as_anna.get("/api/lists").json()] == [row["id"]]
        _add(as_anna, row["id"], label="Eier", item="egg", icon="egg")
        summary = client.get("/api/lists").json()[0]
        assert summary["new"] == 1
        assert as_ben.post(f"/api/lists/{row['id']}/entries", json={"label": "Bier"}).status_code == 403
        assert as_anna.delete(f"/api/lists/{row['id']}").status_code == 403
        assert as_anna.delete(f"/api/sharing/list/{row['id']}/people/{anna.id}").status_code == 204
        assert as_anna.get(f"/api/lists/{row['id']}").status_code == 404
    stranger = make_account("carl")
    with new_client(stranger) as as_carl:
        assert as_carl.get(f"/api/lists/{row['id']}").status_code == 404
        assert as_carl.post(f"/api/lists/{row['id']}/entries", json={"label": "x"}).status_code == 404


def test_often_counts_what_came_twice(client: TestClient, account: Account) -> None:
    row = _list(client)
    for _ in range(2):
        entry = _add(client, row["id"], label="Bananen", item="banana", icon="banana")["entry"]
        client.post(f"/api/entries/{entry['id']}/done")
    often = client.get(f"/api/lists/{row['id']}").json()["often"]
    assert often[0]["label"] == "Bananen" and often[0]["count"] == 2


def test_learned_words_count_for_everybody(client: TestClient, account: Account) -> None:
    client.put("/api/learned", json={"word": "Kinderriegel", "item": "chocolate", "icon": "chocolate", "cat": "sweets"})
    anna = make_account("anna")
    with new_client(anna) as as_anna:
        assert as_anna.get("/api/learned").json()[0]["word"] == "kinderriegel"
    assert client.delete("/api/learned/Kinderriegel").status_code == 204
    assert client.get("/api/learned").json() == []


def test_deleting_an_account_counts_its_lists_and_removing_it_for_good_takes_them(client: TestClient,
                                                                                account: Account) -> None:
    from app.db import SessionLocal
    from app.models_basket import BasketList, ListMember
    from app.services import account_cleanup

    anna = make_account("anna")
    row = _list(client)
    _add(client, row["id"])
    _add(client, row["id"], label="Brot", item="bread", icon="bread", cat="bakery")
    share_list(client, row["id"], anna)
    with SessionLocal() as db:
        found = account_cleanup.counts(db, account.id)
        assert (found.lists, found.entries, found.shared) == (1, 2, 1)
        account_cleanup.account_purged(db, account.id)
        db.commit()
        assert db.query(BasketList).count() == 0 and db.query(ListMember).count() == 0


def test_a_list_carries_a_symbol_and_a_colour(client: TestClient, account: Account) -> None:
    made = client.post("/api/lists", json={"name": "Drogerie", "icon": "spray-can", "color": "teal"}).json()
    assert (made["icon"], made["color"]) == ("spray-can", "teal")
    own = client.patch(f"/api/lists/{made['id']}", json={"color": "#A1B2C3"}).json()
    assert own["color"] == "#a1b2c3" and own["icon"] == "spray-can"
    assert client.patch(f"/api/lists/{made['id']}", json={"color": ""}).json()["color"] == ""
    assert client.patch(f"/api/lists/{made['id']}", json={"color": "red; x"}).status_code == 422
    assert client.patch(f"/api/lists/{made['id']}", json={"icon": "<svg>"}).status_code == 422


def test_the_twelve_colours_are_the_same_on_both_sides() -> None:
    import re
    from pathlib import Path

    from app.routers.lists import LIST_COLORS

    palette = (Path(__file__).parents[2] / "frontend" / "src" / "basket" / "palette.ts").read_text(encoding="utf-8")
    assert tuple(re.findall(r"key: '([a-z]+)'", palette)) == LIST_COLORS


def test_favourites_belong_to_one_account_and_come_once(client: TestClient, account: Account) -> None:
    body = {"item": "bread", "variant": "Toastbrot", "label": "Brot", "icon": "toast", "cat": "bakery"}
    first = client.put("/api/favorites", json=body).json()
    again = client.put("/api/favorites", json={**body, "label": "brot"}).json()
    assert first["id"] == again["id"]
    assert [row["variant"] for row in client.get("/api/favorites").json()] == ["Toastbrot"]
    anna = make_account("anna")
    other = new_client(anna)
    assert other.get("/api/favorites").json() == []
    assert other.delete(f"/api/favorites/{first['id']}").status_code == 404
    assert client.delete(f"/api/favorites/{first['id']}").status_code == 204
    assert client.get("/api/favorites").json() == []


def test_a_lists_own_things_stay_with_its_members(client: TestClient, account: Account) -> None:
    party = client.post("/api/lists", json={"name": "Party"}).json()
    food = client.post("/api/lists", json={"name": "Food"}).json()
    anna = make_account("anna")
    other = new_client(anna)
    share_list(client, food["id"], anna)
    thing = client.post(f"/api/lists/{party['id']}/items", json={"name": "Luftballons", "icon": "l:gift:berry"}).json()
    assert client.post(f"/api/lists/{party['id']}/items", json={"name": "luftballons "}).status_code == 409
    assert [t["name"] for t in client.get(f"/api/lists/{party['id']}").json()["items"]] == ["Luftballons"]
    assert client.get(f"/api/lists/{food['id']}").json()["items"] == []
    assert other.get(f"/api/lists/{party['id']}").status_code == 404
    assert other.patch(f"/api/list-items/{thing['id']}", json={"name": "x"}).status_code == 404
    # A favourite of the party's thing shows only where the party list can be opened.
    body = {"label": "Luftballons", "own_label": True, "icon": "l:gift:berry", "list_id": party["id"]}
    fav = client.put("/api/favorites", json=body).json()
    assert fav["list_id"] == party["id"]
    assert client.put("/api/favorites", json=body).json()["id"] == fav["id"]
    assert other.put("/api/favorites", json=body).status_code == 404
    assert client.patch(f"/api/list-items/{thing['id']}", json={"name": "Girlande"}).json()["name"] == "Girlande"
    assert client.delete(f"/api/list-items/{thing['id']}").status_code == 204
    client.delete(f"/api/lists/{party['id']}")
    assert client.get("/api/favorites").json() == []


def test_purchases_are_counted_and_a_slip_is_taken_back(client: TestClient, account: Account) -> None:
    lst = client.post("/api/lists", json={"name": "Food"}).json()
    milk = client.post(f"/api/lists/{lst['id']}/entries", json={"item": "milk", "label": "Milch", "qty": 2}).json()
    bread = client.post(f"/api/lists/{lst['id']}/entries", json={"item": "bread", "label": "Brot"}).json()
    client.post(f"/api/entries/{milk['entry']['id']}/done")
    client.post(f"/api/entries/{bread['entry']['id']}/done")
    client.post(f"/api/entries/{bread['entry']['id']}/undone")
    client.post(f"/api/lists/{lst['id']}/done")
    answer = client.get(f"/api/lists/{lst['id']}/stats").json()
    assert [(p["item"], p["qty"]) for p in answer["purchases"]] == [("milk", 2)]
    assert answer["total"] == 1
    assert str(account.id) in answer["people"]
    later = client.get(f"/api/lists/{lst['id']}/stats", params={"start": "2999-01-01T00:00:00+01:00"}).json()
    assert later["purchases"] == [] and later["total"] == 1
    assert client.get(f"/api/lists/{lst['id']}/stats", params={"start": "2026-01-01T00:00:00"}).status_code == 422


def test_a_removed_entry_is_remembered_with_who_and_when(client: TestClient, account: Account) -> None:
    lst = client.post("/api/lists", json={"name": "Food"}).json()
    milk = client.post(f"/api/lists/{lst['id']}/entries", json={"item": "milk", "label": "Milch"}).json()["entry"]
    bread = client.post(f"/api/lists/{lst['id']}/entries", json={"item": "bread", "label": "Brot"}).json()["entry"]
    client.post(f"/api/entries/{bread['id']}/done")
    client.delete(f"/api/entries/{milk['id']}")
    client.delete(f"/api/entries/{bread['id']}")
    removed = client.get(f"/api/lists/{lst['id']}").json()["removed"]
    assert [(r["label"], r["added_by"], r["removed_by"]) for r in removed] == [("Milch", account.id, account.id)]
    assert removed[0]["added_at"] == milk["added_at"]


def test_the_statistics_say_who_put_on_who_bought_and_who_took_off(client: TestClient, account: Account) -> None:
    anna = make_account("anna")
    food = _list(client, "Food")
    house = _list(client, "House")
    share_list(client, food["id"], anna, "edit")
    with new_client(anna) as as_anna:
        milk = _add(as_anna, food["id"])["entry"]
        eggs = _add(as_anna, food["id"], label="Eier", item="egg", icon="egg")["entry"]
        _add(as_anna, food["id"], label="Brot", item="bread", icon="bread")
        as_anna.delete(f"/api/entries/{eggs['id']}")
    soap = _add(client, house["id"], label="Seife", item="", icon="other")["entry"]
    client.post(f"/api/entries/{milk['id']}/done")
    client.post(f"/api/entries/{soap['id']}/done")

    one = client.get(f"/api/lists/{food['id']}/stats").json()
    assert [(p["label"], p["by"], p["added_by"]) for p in one["purchases"]] == [("Milch", account.id, anna.id)]
    assert sorted(a["label"] for a in one["added"]) == ["Brot", "Eier", "Milch"]
    assert [(r["label"], r["by"], r["added_by"]) for r in one["removed"]] == [("Eier", anna.id, anna.id)]
    assert {str(account.id), str(anna.id)} <= set(one["people"])

    every = client.get("/api/stats").json()
    assert sorted(p["list_id"] for p in every["purchases"]) == sorted([food["id"], house["id"]])
    assert len(every["added"]) == 4 and every["total"] == 2
    with new_client(anna) as as_anna:
        # Anna sees only the list she shares.
        assert {p["list_id"] for p in as_anna.get("/api/stats").json()["purchases"]} == {food["id"]}


def test_an_entry_moves_to_another_list_and_counts_up_there(client: TestClient, account: Account) -> None:
    food = _list(client, "Food")
    party = _list(client, "Party")
    milk = _add(client, food["id"], qty=2)["entry"]
    _add(client, party["id"])
    moved = client.post(f"/api/entries/{milk['id']}/move", json={"list_id": party["id"]})
    assert moved.status_code == 200, moved.text
    assert moved.json()["qty"] == 3
    assert client.get(f"/api/lists/{food['id']}").json()["entries"] == []
    assert [e["label"] for e in client.get(f"/api/lists/{party['id']}").json()["entries"]] == ["Milch"]
    bread = _add(client, food["id"], label="Brot", item="bread", icon="bread")["entry"]
    assert client.post(f"/api/entries/{bread['id']}/move", json={"list_id": party["id"]}).json()["id"] == bread["id"]
    stranger = make_account("carl")
    with new_client(stranger) as as_carl:
        theirs = as_carl.post("/api/lists", json={"name": "Carl"}).json()
        assert client.post(f"/api/entries/{bread['id']}/move", json={"list_id": theirs["id"]}).status_code == 404
