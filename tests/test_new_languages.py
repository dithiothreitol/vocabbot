"""Norwegian, Greek and Ukrainian: how typed answers are graded and how a word is read."""

from __future__ import annotations

from typing import Any

import pytest

from vocabbot import alphabet, answers, assets, courses, store


def entry(lang: str, display: str, pos: str = "noun", **fields: Any) -> dict[str, Any]:
    return {
        "id": f"{lang}-c90001",
        "lang": lang,
        "display": display,
        "lemma": display.split()[-1],
        "pos": pos,
        "gloss": {"pl": "x", "en": "x"},
        **fields,
    }


HOUSE = entry("el", "το σπίτι", gender="n")
COME = entry("el", "έρχομαι", "verb")
WOMAN = entry("uk", "жінка", gender="f", stressed="жі́нка", forms={"plural": "жінки"})
WASH = entry("uk", "митися", "verb")
DISC = entry("uk", "CD-ROM", gender="m", accept=["компакт-диск"])
BOOK = entry("nb", "ei bok", gender="f", accept=["en bok"], forms={"definite": "boka"})
BEER = entry("nb", "et øl", gender="n")
DO = entry("nb", "gjøre", "verb")


@pytest.mark.parametrize(
    ("asked", "typed", "grade", "errors"),
    [
        (HOUSE, "το σπίτι", "know", ()),
        (HOUSE, "το σπιτι", "almost", ("diacritic",)),
        (HOUSE, "σπίτι", "dont_know", ("no_article",)),
        (HOUSE, "η σπίτι", "dont_know", ("gender",)),
        # Latin letters show that the word is known, so they are half right and named
        (HOUSE, "to spiti", "almost", ("script",)),
        (HOUSE, "i spiti", "dont_know", ("script", "gender")),
        (COME, "erchomai", "almost", ("script",)),
        (COME, "ερχομαι", "almost", ("diacritic",)),
        (WOMAN, "жінка", "know", ()),
        # the stress mark belongs to dictionaries, so it may be typed or left out
        (WOMAN, "жі́нка", "know", ()),
        (WOMAN, "żinka", "almost", ("script",)),
        (WOMAN, "zhinka", "almost", ("script",)),
        (WOMAN, "жінки", "almost", ("form",)),
        (WASH, "мити", "almost", ("reflexive",)),
        # a word the language writes in Latin letters is no word in another alphabet
        (DISC, "CD-ROM", "know", ()),
        (DISC, "kompakt-dysk", "almost", ("script",)),
        (BOOK, "ei bok", "know", ()),
        # Bokmål lets a feminine noun take the masculine article
        (BOOK, "en bok", "know", ()),
        (BOOK, "et bok", "dont_know", ("gender",)),
        (BOOK, "bok", "dont_know", ("no_article",)),
        (BOOK, "boka", "almost", ("form",)),
        (BEER, "et oel", "know", ()),
        (BEER, "et ol", "almost", ("diacritic",)),
        (DO, "å gjøre", "know", ()),
    ],
)
def test_typed_answers(
    asked: dict[str, Any], typed: str, grade: str, errors: tuple[str, ...]
) -> None:
    verdict = answers.grade(typed, asked)
    assert (verdict.grade, verdict.errors) == (grade, errors)


@pytest.mark.parametrize(
    ("lang", "word", "latin"),
    [
        ("el", "το σπίτι", "to spíti"),
        ("el", "ευχαριστώ", "efcharistó"),
        ("el", "ο άγγελος", "o ángelos"),
        ("uk", "кни́га", "knýha"),
        ("uk", "п'ять", "pjatʹ"),
        ("uk", "щастя", "ščastja"),
    ],
)
def test_a_word_of_another_alphabet_is_read_in_latin_letters(
    lang: str, word: str, latin: str
) -> None:
    assert alphabet.romanize(word, lang) == latin


def test_the_reading_goes_with_the_answer_and_never_with_the_question() -> None:
    assert courses.presentation(WOMAN)["stressed"] == "жі́нка"
    assert courses.presentation(WOMAN)["latin"] == "žínka"
    assert not {"stressed", "latin"} & set(courses.question(WOMAN, "p"))
    # the learner who gives the meaning sees the word, so its reading helps
    assert courses.question(WOMAN, "r")["latin"] == "žínka"
    assert "latin" not in courses.presentation(BOOK)


def test_every_language_has_what_a_course_needs() -> None:
    for code in ("nb", "el", "uk"):
        rules = assets.language(code)
        assert set(rules["name"]) == set(assets.BASES)
        assert code in store.DAY_LANGUAGES
