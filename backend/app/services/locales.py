"""The operator's own languages, from the shared module ``sprachen`` (``app/vendor/nexsprachen``, sprachen 1.0.0).

JSON files in ``<data_dir>/locales`` (or ``NEXBASKET_LOCALES_DIR``), as before: every file there stays valid. German,
English and French ship inside the frontend; a file for one of them lays its texts over the shipped ones, any other is
a language of its own, and what it leaves out appears in English. The checks (code, size, depth, texts only, nothing
outside the folder), the list, reading, saving and removing all live in the module now; this file only tells it what is
nexbasket's own and keeps the names every caller used (``from app.services import locales``).
"""

from __future__ import annotations

from pathlib import Path

from ..config import get_settings
from ..vendor import nexsprachen

# The names of the module, as nexbasket's callers know them.
from ..vendor.nexsprachen import *

#: The languages nexbasket ships, in its order, each named in itself.
BUILT_IN = {"de": "Deutsch", "en": "English", "fr": "Français"}


def locales_folder() -> Path:
    """The folder of the operator's files (``locales_dir`` of the settings, ``<data_dir>/locales`` by default)."""
    folder = get_settings().locales_dir
    if folder is None:
        raise RuntimeError("locales_dir is not set")
    return folder


def configure() -> None:
    """What the module needs of nexbasket: its name, the folder of before and the languages it ships. Done on import, so
    every caller (the start, the tests) finds it configured; the page makes the template from its English texts."""
    nexsprachen.configure(nexsprachen.AppConfig(app_name="nexbasket", folder=locales_folder, built_in=BUILT_IN))


configure()
