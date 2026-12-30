"""French in what the server says by itself: the notifications of the paired devices, the requests of AI programs and
their mail speak French to a French account, line for line as German and English, with the same placeholders; any
other language still reads English. The French says "vous" like the interface and uses typographic apostrophes.

The names of the catalogue (items, kinds, departments) are German and English only: a French account reads the English
ones."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from string import Formatter
from typing import Any

import pytest

from app.models import Account
from app.routers.auth import SHIPPED
from app.services import geraete, locales, mailer, mcp, recognition

APP = Path(__file__).resolve().parents[1] / "app"
FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "src"

#: Every table of words the server keeps by language.
TABLES: dict[str, dict[str, Any]] = {
    "geraete.WORDS": geraete.WORDS,
    "geraete.ADDED_KIND.title": dict(geraete.ADDED_KIND.title),
    "geraete.ADDED_KIND.hint": dict(geraete.ADDED_KIND.hint),
    "geraete.CHANGED_KIND.title": dict(geraete.CHANGED_KIND.title),
    "geraete.CHANGED_KIND.hint": dict(geraete.CHANGED_KIND.hint),
    "mcp.TOOL_WORDS": mcp.TOOL_WORDS,
    "mcp.WAITING_WORDS": mcp.WAITING_WORDS,
}


def _shape(value: Any) -> Any:
    """The form of a value with its placeholders in place of its words: two languages must have the same."""
    if isinstance(value, dict):
        return {key: _shape(inner) for key, inner in value.items()}
    return sorted(name for _, name, _, _ in Formatter().parse(value) if name)


def _words(value: Any) -> list[str]:
    return [word for inner in value.values() for word in _words(inner)] if isinstance(value, dict) else [value]


@pytest.mark.parametrize("name", list(TABLES))
def test_every_table_speaks_french_built_like_english(name: str) -> None:
    table = TABLES[name]
    assert set(table) == set(SHIPPED) == {"de", "en", "fr"}, name
    assert _shape(table["fr"]) == _shape(table["en"]) == _shape(table["de"]), name
    assert len({str(table[code]) for code in table}) == 3, "a copy of another language"


@pytest.mark.parametrize("name", list(TABLES))
def test_the_french_says_vous_with_typographic_apostrophes(name: str) -> None:
    for line in _words(TABLES[name]["fr"]):
        assert not re.search(r"\b(tu|te|toi|ton|ta|tes)\b", line, re.IGNORECASE), line
        assert "'" not in line, line


def test_french_is_chosen_for_french_and_english_stays_the_fallback() -> None:
    assert [geraete.language_of(Account(language=code)) for code in ("fr", "fr-CA", "de-AT", "en-GB", "es", "")] == \
        ["fr", "fr", "de", "en", "en", "en"]
    assert geraete.language_of(Account(language="", browser_language="fr-BE")) == "fr"
    assert mailer.OWN_LANGUAGES == ("de", "en", "fr")


def test_a_notification_of_one_or_many_things_reads_as_a_sentence() -> None:
    assert geraete.line("fr", "Mila", ["Lait"], "Courses") == "Mila a mis Lait sur Courses."
    assert geraete.line("fr", "Mila", ["Lait", "Pain"], "Courses") == "Mila a mis Lait et Pain sur Courses."
    assert geraete.line("fr", "Mila", ["Lait", "Pain", "Riz", "Sel", "Thé"], "Courses") == \
        "Mila a mis Lait, Pain, Riz et 2 autres sur Courses."


def test_the_catalogue_reads_english_for_a_french_account() -> None:
    assert recognition.department("dairy", "fr") == recognition.department("dairy", "en")
    assert recognition.catalog("fr") == recognition.catalog("en") != recognition.catalog("de")


# --- A table that is added later ---------------------------------------------------------------------------------------


def _tables_in(source: str) -> list[tuple[int, set[str]]]:
    """Every dictionary by language in a source: a literal with the keys ``de`` and ``en``, with its line and its
    languages."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Dict):
            keys = {key.value for key in node.keys if isinstance(key, ast.Constant) and isinstance(key.value, str)}
            if {"de", "en"} <= keys:
                found.append((node.lineno, keys))
    return found


def test_no_table_of_the_server_forgets_a_shipped_language() -> None:
    counted, missing = 0, []
    for path in sorted(APP.rglob("*.py")):
        if "vendor" in path.parts:
            continue
        for line, languages in _tables_in(path.read_text(encoding="utf-8")):
            counted += 1
            missing += [f"{path.relative_to(APP)}:{line}: {code}" for code in SHIPPED if code not in languages]
    assert missing == []
    # The reading finds them: the ones there were when this was written, not a handful by accident.
    assert counted >= 8
    assert _tables_in('A = {"de": "Kopie", "en": "Copy"}') == [(1, {"de", "en"})]


def test_the_shipped_languages_of_server_and_interface_agree() -> None:
    assert {path.stem for path in (FRONTEND / "i18n").glob("??.json")} == set(SHIPPED) == set(locales.BUILT_IN)
