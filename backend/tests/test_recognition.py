"""The recognition of the server says what the interface's says (``services/recognition.py``): the cases are written by
``frontend/src/basket/serverCatalog.test.ts`` from the interface's own engine."""

from __future__ import annotations

import json
import time
from pathlib import Path

from app.services import recognition

CASES = json.loads((Path(__file__).parent / "recognition_cases.json").read_text(encoding="utf-8"))
LEARNED = {word: recognition.Learned(row["item"], row["variant"], row["icon"]) for word, row in CASES["learned"].items()}


def _said(q: str) -> dict | None:
    draft = recognition.recognise(q, LEARNED)
    if draft is None:
        return None
    return {**draft.fields(), "qty": draft.qty, "unit": draft.unit, "store": draft.store}


def test_the_server_recognises_what_the_interface_recognises() -> None:
    assert len(CASES["cases"]) > 500
    assert [(case["q"], _said(case["q"])) for case in CASES["cases"]] == [
        (case["q"], case["draft"]) for case in CASES["cases"]]


def test_an_entry_is_named_as_on_its_tile() -> None:
    wrong = []
    for case in CASES["cases"]:
        draft = case["draft"]
        if draft is None:
            continue
        for language in ("de", "en"):
            said = recognition.shown(draft["item"], draft["variant"], draft["label"], draft["own_label"], language)
            if list(said) != case[language]:
                wrong.append((case["q"], language, said, case[language]))
    assert wrong == []


def test_a_kind_the_catalog_no_longer_has_keeps_its_words() -> None:
    assert recognition.shown("petfood", "Katzenfutter", "Katzenfutter", False, "en") == ("Katzenfutter", "")
    assert recognition.shown("gone", "", "Something", True, "en") == ("Something", "")


def test_every_unit_and_department_has_its_place() -> None:
    assert recognition.department("cleaning", "en") == "Laundry & cleaning"
    assert recognition.department("nowhere", "de") == "Sonstiges"
    assert {recognition.parse(f"2 {word} Milch").unit for word in recognition._UNIT_WORDS} == {*recognition.UNITS, ""}


def test_a_long_line_of_unknown_words_is_answered_soon() -> None:
    line = " ".join(f"qwzrtp{i:02d}xk"[:9] for i in range(14))
    start = time.perf_counter()
    assert recognition.recognise(line) is not None
    assert time.perf_counter() - start < 3
