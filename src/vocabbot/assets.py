"""Data shipped inside the package: language rules, interface texts and courses.

Everything is read through importlib.resources, so the same code works from an
installed package and from vocabbot.pyz. VOCABBOT_COURSES points the engine at
another course folder (the tests use it).

The learner's base language is the language of the meanings, of the translated
sentences and of every text: `speaking` sets it for the calls inside, from the
plan (its `base`), and Polish is the default. data/i18n/<base>.json holds the
texts of one base language.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    if sys.version_info >= (3, 11):
        from importlib.resources.abc import Traversable
    else:
        from importlib.abc import Traversable

    Resource = Traversable | Path


# the languages a learner can learn from, the default first
BASES = ("pl", "en")

_base: ContextVar[str] = ContextVar("vocabbot_base", default=BASES[0])


def base() -> str:
    """The learner's base language for the present call."""
    return _base.get()


@contextmanager
def speaking(code: str | None) -> Iterator[None]:
    """The texts, meanings and translations inside come in this base language."""
    token = _base.set(code if code in BASES else BASES[0])
    try:
        yield
    finally:
        _base.reset(token)


def in_base(texts: Any) -> str:
    """The text of the base language from {"pl": ..., "en": ...}; another one when it is
    missing, as in a word the learner wrote down before changing the base language."""
    if not isinstance(texts, dict):
        return ""
    for code in dict.fromkeys((base(), *BASES)):
        text = texts.get(code)
        if isinstance(text, str) and text.strip():
            return text
    return ""


def data_root() -> Resource:
    return resources.files("vocabbot") / "data"


def course_root() -> Resource:
    override = os.environ.get("VOCABBOT_COURSES")
    if override:
        return Path(override)
    return data_root() / "courses"


def read_json(resource: Resource) -> Any:
    return json.loads(resource.read_text(encoding="utf-8"))


@cache
def language(code: str) -> dict[str, Any]:
    """Answer rules and display data of one language (data/lang/<code>.json)."""
    resource = data_root() / "lang" / f"{code}.json"
    if not resource.is_file():
        raise KeyError(code)
    data: dict[str, Any] = read_json(resource)
    return data


@cache
def known_languages() -> tuple[str, ...]:
    folder = data_root() / "lang"
    return tuple(sorted(item.name[:-5] for item in folder.iterdir() if item.name.endswith(".json")))


@cache
def _texts(code: str) -> dict[str, Any]:
    data: dict[str, Any] = read_json(data_root() / "i18n" / f"{code}.json")
    return data


def _node(name: str) -> Any:
    """What the texts of the base language hold under a name; Polish fills a gap."""
    for code in dict.fromkeys((base(), BASES[0])):
        node: Any = _texts(code)
        for part in name.split("."):
            node = node.get(part) if isinstance(node, dict) else None
        if node is not None:
            return node
    return None


def text(name: str, /, **values: Any) -> str:
    """Interface text in the base language, with {placeholders} filled in."""
    node = _node(name)
    if not isinstance(node, str):
        return name
    return (
        node.format(**{key: _written(value) for key, value in values.items()}) if values else node
    )


def _written(value: Any) -> Any:
    """A number with a fraction as the base language writes it: with a comma in Polish."""
    return str(value).replace(".", ",") if type(value) is float and base() == "pl" else value


def has(name: str, /) -> bool:
    """There is an interface text with this name."""
    return text(name) != name


def table(name: str, /) -> dict[str, str]:
    """The texts under one name by their codes, e.g. the parts of speech."""
    node = _node(name)
    return {str(k): v for k, v in node.items() if isinstance(v, str)} if node else {}


def paragraphs(name: str, /) -> list[str]:
    """A list of interface texts in the base language, e.g. the paragraphs of a page."""
    node = _node(name)
    return [str(item) for item in node] if isinstance(node, list) else []


def language_name(code: str) -> str:
    """The name of a course language or of a base language, in the learner's base language."""
    if code in BASES:
        return text(f"bases.{code}")
    try:
        return in_base(language(code)["name"]) or code
    except KeyError:
        return code
