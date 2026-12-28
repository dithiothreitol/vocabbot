"""Words of a course written in another alphabet: Greek and Cyrillic in Latin letters.

A learner who cannot read the alphabet yet sees the word in Latin letters beside
it (`romanize`), and one without its keyboard may type an answer in Latin
letters (`typed_in_latin`): the engine compares it with the word however the
learner spells the sounds ("spiti", "żinka" and "zhinka" are all recognized)
and grades it "almost", since the spelling stays unchecked. The letters of a
language stand in data/lang/<code>.json under `romanization`.
"""

from __future__ import annotations

import re
import unicodedata
from functools import cache

from vocabbot import assets

STRESS = "\N{COMBINING ACUTE ACCENT}"
DIAERESIS = "\N{COMBINING DIAERESIS}"
_WORD = re.compile(rf"[\w'{STRESS}{DIAERESIS}]+")
_LATIN = re.compile(r"[a-z]", re.IGNORECASE)

# how the same sound is spelled by a Polish and an English reader, longest first
_FOLDS = (
    ("szcz", "sc"),
    ("shch", "sc"),
    ("sz", "s"),
    ("sh", "s"),
    ("cz", "c"),
    ("zh", "z"),
    ("kh", "h"),
    ("ph", "f"),
    ("th", "t"),
    ("ts", "c"),
    ("ks", "x"),
    ("ou", "u"),
    ("ei", "i"),
    ("oi", "i"),
    ("ai", "e"),
    ("w", "v"),
    ("j", "i"),
    ("y", "i"),
)


@cache
def _rules(code: str) -> tuple[str, tuple[tuple[re.Pattern[str], str], ...]] | None:
    try:
        data = assets.language(code).get("romanization")
    except KeyError:
        return None
    if not data:
        return None
    return str(data["form"]), tuple((re.compile(a), str(b)) for a, b in data["rules"])


def romanize(text: str, code: str) -> str | None:
    """The word in Latin letters with its accent: "το σπίτι" is "to spíti", "кни́га" "knýha".

    None for a language written in Latin letters.
    """
    found = _rules(code)
    if found is None:
        return None
    form, rules = found

    def word(match: re.Match[str]) -> str:
        given = match[0]
        out = unicodedata.normalize(form, given.lower())  # type: ignore[arg-type]
        for pattern, letters in rules:
            out = pattern.sub(letters, out)
        return out[:1].upper() + out[1:] if given[:1].isupper() else out

    straight = text.replace("\N{RIGHT SINGLE QUOTATION MARK}", "'")
    whole = _WORD.sub(word, unicodedata.normalize("NFC", straight))
    return unicodedata.normalize("NFC", whole)


def _keys(text: str) -> set[str]:
    """The sounds of a word typed in Latin letters, without accents and spelling habits."""
    decomposed = unicodedata.normalize("NFD", text.casefold())
    letters = "".join(c for c in decomposed if c.isalpha() or c == " ").replace("ʹ", "")
    out = set()
    for ch in ("h", "c"):  # "ch" is χ and х for a Polish reader, ч for an English one
        key = letters
        for spelled, sound in (*_FOLDS[:5], ("ch", ch), *_FOLDS[5:]):
            key = key.replace(spelled, sound)
        out.add(re.sub(r"(.)\1", r"\1", key.replace("g", "h")))
    return out


def typed_in_latin(given: str, code: str) -> bool:
    """The answer uses Latin letters although the language has another alphabet."""
    if _rules(code) is None or not _LATIN.search(given):
        return False
    return all(
        not c.isalpha() or unicodedata.name(c, "").startswith("LATIN")
        for c in unicodedata.normalize("NFC", given)
    )


def sounds_like(given: str, expected: str, code: str) -> bool:
    """An answer in Latin letters names the word written in the language's own alphabet."""
    latin = romanize(expected, code)
    return latin is not None and bool(_keys(given) & _keys(latin))
