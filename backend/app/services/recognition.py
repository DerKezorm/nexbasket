"""Recognition on the server: from what a program types ("2l Hafermilch @Lidl") to an entry with item, kind, icon,
department, quantity, unit and store.

The interface recognises while somebody types (``frontend/src/basket/engine.ts``), and so does the app. A program that
puts something on a list (``/api/v1``, the AI tools) has neither, so this is the same recognition once more, step by
step the interface's: an entry looks the same whoever made it, and the same thing twice counts up instead of standing
there twice.

One source: the catalog is ``frontend/src/basket/catalog.ts``; ``app/catalog.json`` is written from it, and
``frontend/src/basket/serverCatalog.test.ts`` fails when the two differ. The same test writes
``tests/recognition_cases.json``, what the interface makes of some hundred inputs; ``tests/test_recognition.py`` asks
this module the same.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote

CATALOG = Path(__file__).resolve().parents[1] / "catalog.json"

#: The units an entry may carry; none: pieces.
UNITS = ("g", "kg", "ml", "l", "pack", "can", "bottle", "bunch", "cup", "jar", "crate", "net")


@dataclass(frozen=True)
class Variant:
    de: str
    en: str
    icon: str = ""
    #: An attribute ("Freiland"), shown in the second line; otherwise a name of its own ("Toastbrot").
    attribute: bool = False
    words: tuple[str, ...] = ()

    def name(self, language: str) -> str:
        return self.de if language == "de" else self.en


@dataclass(frozen=True)
class Item:
    id: str
    icon: str
    cat: str
    de: str
    en: str
    variants: tuple[Variant, ...] = ()

    def name(self, language: str) -> str:
        return self.de if language == "de" else self.en


@dataclass(frozen=True)
class Learned:
    """A word this server learned (``learned_words``)."""

    item: str
    variant: str = ""
    icon: str = ""


@dataclass(frozen=True)
class Parsed:
    name: str
    qty: float | None = None
    unit: str = ""
    store: str = ""


@dataclass(frozen=True)
class Draft:
    """What an input puts on the list: the fields of ``Entry``. ``known``: the catalog or a learned word had it."""

    item: str
    variant: str
    label: str
    own_label: bool
    icon: str
    cat: str
    qty: float | None = None
    unit: str = ""
    store: str = ""
    known: bool = True

    def fields(self) -> dict[str, Any]:
        """What the entry is, without how much and where."""
        return {"item": self.item, "variant": self.variant, "label": self.label, "own_label": self.own_label,
                "icon": self.icon, "cat": self.cat}


@dataclass(frozen=True)
class _Match:
    item: Item
    #: The number of the kind, -1: none.
    v: int
    how: str
    custom: bool = False
    icon: str = ""


@dataclass(frozen=True)
class _Catalog:
    items: dict[str, Item]
    departments: dict[str, dict[str, str]]
    exact: dict[str, tuple[Item, int]] = field(default_factory=dict)
    keys: list[tuple[str, Item, int]] = field(default_factory=list)


def norm(text: str) -> str:
    """Folded: lower case, ä → ae, ß → ss, punctuation gone."""
    folded = str(text or "").lower()
    for sign, plain in (("ß", "ss"), ("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("é", "e"), ("è", "e")):
        folded = folded.replace(sign, plain)
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", folded).split())


@lru_cache(maxsize=1)
def _catalog() -> _Catalog:
    raw = json.loads(CATALOG.read_text(encoding="utf-8"))
    found = _Catalog(items={}, departments={row["id"]: row for row in raw["departments"]})
    synonyms: dict[str, list[str]] = {}
    for row in raw["items"]:
        variants = tuple(Variant(de=v["de"], en=v["en"], icon=v.get("icon", ""), attribute=bool(v.get("a")),
                                 words=tuple(norm(word) for word in (v["de"], v["en"], *v["syn"])))
                         for v in row["v"])
        found.items[row["id"]] = Item(id=row["id"], icon=row["icon"], cat=row["cat"], de=row["de"], en=row["en"],
                                      variants=variants)
        synonyms[row["id"]] = row["syn"]

    def add(key: str, item: Item, v: int) -> None:
        if key:
            found.exact.setdefault(key, (item, v))
            found.keys.append((key, item, v))

    # Items before kinds, as in the interface: the first word wins.
    for item in found.items.values():
        for word in (item.de, item.en, *synonyms[item.id]):
            add(norm(word), item, -1)
    for item in found.items.values():
        for number, variant in enumerate(item.variants):
            for key in variant.words:
                add(key, item, number)
    return found


def _item(item_id: str) -> Item:
    catalog = _catalog()
    return catalog.items.get(item_id) or catalog.items["other"]


def _variant_number(item: Item, key: str) -> int:
    return next((n for n, variant in enumerate(item.variants) if key and variant.de == key), -1)


def _stems(word: str) -> list[str]:
    out = [word]
    out += [word[: -len(end)] for end in ("en", "er", "n", "e", "s") if len(word) > len(end) + 2 and word.endswith(end)]
    return out


def _distance(a: str, b: str, most: int) -> int:
    """Damerau-Levenshtein, given up beyond ``most``."""
    if abs(len(a) - len(b)) > most:
        return most + 1
    rows = [list(range(len(b) + 1))]
    for i in range(1, len(a) + 1):
        row = [i]
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            value = min(rows[i - 1][j] + 1, row[j - 1] + 1, rows[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                value = min(value, rows[i - 2][j - 2] + 1)
            row.append(value)
        if min(row[1:], default=99) > most:
            return most + 1
        rows.append(row)
    return rows[-1][-1]


def _word(word: str, learned: Mapping[str, Learned]) -> _Match | None:
    catalog = _catalog()
    known = learned.get(word)
    if known is not None and known.item in catalog.items:
        item = catalog.items[known.item]
        return _Match(item, _variant_number(item, known.variant), "learned", icon=known.icon)
    stems = _stems(word)
    for stem in stems:
        if stem in catalog.exact:
            item, v = catalog.exact[stem]
            return _Match(item, v, "exact" if stem == word else "plural")
    best: tuple[str, Item, str] | None = None
    for key, item, v in catalog.keys:
        if v != -1 or len(key) < 3 or " " in key:
            continue
        for stem in stems:
            if len(stem) > len(key) + 1 and stem.endswith(key) and (best is None or len(key) > len(best[0])):
                best = (key, item, stem[: -len(key)])
    if best is not None:
        _key, item, front = best
        front = front.removesuffix("s")
        number = next((n for n, variant in enumerate(item.variants)
                       if any(len(k) >= 3 and (k.startswith(front) or front.startswith(k)) for k in variant.words)), -1)
        return _Match(item, number, "compound", custom=number < 0)
    if len(word) >= 4:
        nearest: tuple[int, Item, int] | None = None
        most = 1 if len(word) <= 6 else 2
        for key, item, v in catalog.keys:
            if len(key) < 3:
                continue
            distance = _distance(word, key, most)
            if distance <= most and (nearest is None or distance < nearest[0]):
                nearest = (distance, item, v)
        if nearest is not None:
            return _Match(nearest[1], nearest[2], "typo")
    return None


def _resolve(text: str, learned: Mapping[str, Learned]) -> _Match | None:
    catalog = _catalog()
    folded = norm(text)
    if not folded:
        return None
    if " " not in folded or (folded in learned and learned[folded].item in catalog.items):
        return _word(folded, learned)
    if folded in catalog.exact:
        item, v = catalog.exact[folded]
        return _Match(item, v, "exact")
    words = folded.split(" ")
    matches = [_word(word, learned) for word in words]
    # First a word that names an item, then one that names a kind; from the end, where German puts the noun.
    for items_only in (True, False):
        for i in range(len(words) - 1, -1, -1):
            match = matches[i]
            if match is None or (items_only and match.v >= 0):
                continue
            rest = " ".join(words[:i] + words[i + 1:])
            v = match.v
            for number, variant in enumerate(match.item.variants):
                if any(key.startswith(rest) or rest.startswith(key) for key in variant.words):
                    v = number
            return replace(match, v=v, how="words" if match.how == "exact" else match.how, custom=v < 0)
    return None


_UNIT_WORDS = {
    "stk": "pc", "stueck": "pc", "st": "pc", "x": "pc", "pcs": "pc", "g": "g", "gr": "g", "gramm": "g", "kg": "kg",
    "ml": "ml", "l": "l", "liter": "l", "pack": "pack", "packung": "pack", "packungen": "pack", "pck": "pack",
    "pk": "pack", "dose": "can", "dosen": "can", "can": "can", "cans": "can", "fl": "bottle", "flasche": "bottle",
    "flaschen": "bottle", "bottle": "bottle", "bottles": "bottle", "bund": "bunch", "bunch": "bunch", "becher": "cup",
    "glas": "jar", "glaeser": "jar", "jar": "jar", "kiste": "crate", "kasten": "crate", "crate": "crate", "netz": "net",
}
_STORE = re.compile(r"(?:^|\s)@(\S+)")
_FRONT = re.compile(r"^([0-9]+(?:[.,][0-9]+)?)\s*(?:x|×)?\s*(.*)$", re.IGNORECASE)
_UNIT = re.compile(r"^([a-zA-ZäöüÄÖÜ]+)\.?\s+(.+)$")
_BACK = re.compile(r"^(.+?)\s+(?:x\s*)?([0-9]+(?:[.,][0-9]+)?)\s*([a-zA-ZäöüÄÖÜ]*)\.?$", re.IGNORECASE)


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def parse(text: str) -> Parsed:
    """Quantity, unit and store split off ("2x", "500g", "x2", "1,5 kg", "@Lidl")."""
    rest = " ".join(str(text or "").split())
    store = ""
    found = _STORE.search(rest)
    if found:
        store = _cap(found.group(1))
        rest = (rest[: found.start()] + rest[found.end():]).strip()
    qty: float | None = None
    unit = ""
    front = _FRONT.match(rest)
    if front and front.group(2):
        qty = float(front.group(1).replace(",", "."))
        rest = front.group(2)
        named = _UNIT.match(rest)
        if named and norm(named.group(1)) in _UNIT_WORDS:
            unit = _UNIT_WORDS[norm(named.group(1))]
            rest = named.group(2)
    else:
        back = _BACK.match(rest)
        if back and (not back.group(3) or norm(back.group(3)) in _UNIT_WORDS):
            rest = back.group(1)
            qty = float(back.group(2).replace(",", "."))
            unit = _UNIT_WORDS[norm(back.group(3))] if back.group(3) else ""
    name = " ".join(re.sub(r"[,:()]+", " ", rest).split())
    return Parsed(name=name, qty=qty if qty and qty > 0 else None, unit="" if unit == "pc" else unit, store=store)


def _draft(match: _Match | None, typed: str, parsed: Parsed) -> Draft:
    item = match.item if match else _item("other")
    variant = item.variants[match.v] if match and match.v >= 0 else None
    folded = norm(typed)
    named = folded in {norm(item.de), norm(item.en)} or (
        variant is not None and folded in {norm(variant.de), norm(variant.en)})
    typed_own = bool(folded) and " " not in folded and len(folded) > 3 and not named
    own = match is None or match.custom or (typed_own and match.how != "typo")
    if own:
        label = _cap(typed.strip())
    else:
        label = variant.de if variant is not None and not variant.attribute else item.de
    icon = (match.icon if match else "") or (variant.icon if variant else "") or item.icon
    return Draft(item=item.id if match else "", variant=variant.de if variant else "", label=label, own_label=own,
                 icon=icon, cat=item.cat, qty=parsed.qty, unit=parsed.unit, store=parsed.store,
                 known=match is not None)


def recognise(text: str, learned: Mapping[str, Learned] | None = None) -> Draft | None:
    """What ``text`` puts on a list, as the interface does it with Enter; None when nothing is left of it but a
    quantity or a store."""
    parsed = parse(text)
    if not parsed.name:
        return None
    return _draft(_resolve(parsed.name, learned or {}), parsed.name, parsed)


def shown(item_id: str, variant: str, label: str, own_label: bool, language: str) -> tuple[str, str]:
    """What a tile shows, as the interface: the name in the reader's language unless the person's own words, and the
    second line ("Freiland")."""
    item = _item(item_id)
    number = _variant_number(item, variant)
    kind = item.variants[number] if number >= 0 else None
    name = item.name(language) if item_id else label
    detail = ""
    if kind is None and variant and label:
        # A kind the catalog no longer has (it moved to an item of its own): the words it went on the list with.
        name = label
    if kind is not None:
        if kind.attribute:
            detail = kind.name(language)
        else:
            name = kind.name(language)
    if own_label and label:
        name = label
        if kind is not None and (not kind.attribute or norm(kind.de) in norm(label)):
            detail = ""
    return name, detail


def department(cat: str, language: str) -> str:
    departments = _catalog().departments
    return (departments.get(cat) or departments["other"])["de" if language == "de" else "en"]


def department_id(cat: str) -> str:
    return cat if cat in _catalog().departments else "other"


def picture(icon: str) -> str | None:
    """Where this server has the drawing of an icon, without a sign-in; None for a symbol with a colour
    (``l:gift:berry``), which has none."""
    return None if icon.startswith("l:") else f"/food/{quote(icon or 'other', safe='')}.svg"


def exactly(item_id: str, variant: str = "") -> Draft | None:
    """An item of the catalog, or a kind of it by its key (its German name), as a tile puts it on a list; None when
    the catalog has no such thing."""
    item = _catalog().items.get(item_id)
    number = _variant_number(item, variant) if item else -1
    if item is None or item.id == "other" or (variant and number < 0):
        return None
    return _draft(_Match(item, number, "exact"), "", Parsed(name=""))


def catalog(language: str) -> dict[str, Any]:
    """Every department in the order of a shop, and every item with its kinds, in one language. ``name``
    and ``detail`` as an entry shows them; ``add`` is what a program sends to put exactly that on a list."""
    found = _catalog()

    def one(item: Item, kind: Variant | None = None) -> dict[str, Any]:
        icon = (kind.icon if kind else "") or item.icon
        name, detail = shown(item.id, kind.de if kind else "", "", False, language)
        return {"name": name, "detail": detail, "icon": icon, "picture": picture(icon),
                "add": {"item": item.id, "kind": kind.de} if kind else {"item": item.id}}

    return {
        "departments": [{"id": key, "name": department(key, language)} for key in found.departments],
        "items": [{"id": item.id, "department": item.cat, **one(item),
                   "kinds": [one(item, kind) for kind in item.variants]}
                  for item in found.items.values() if item.id != "other"],
    }


__all__ = ["CATALOG", "UNITS", "Draft", "Learned", "Parsed", "catalog", "department", "department_id", "exactly",
           "norm", "parse", "picture", "recognise", "shown"]
