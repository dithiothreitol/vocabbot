"""The starter course and the checks of course entries."""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path
from typing import Any

from conftest import COURSES, entry_of

from vocabbot import courses
from vocabbot.courses import Catalog, presentation, question, question_details


def test_fixture_course_passes(catalog: Catalog) -> None:
    result = courses.check(catalog)
    assert result["errors"] == []
    assert result["warnings"] == []
    for lang in ("en", "de", "es", "fr"):
        assert result["counts"][lang] == {"a1": 40, "a2": 20}


def test_packaged_course_passes(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.delenv("VOCABBOT_COURSES")
    result = courses.check(Catalog())
    assert result["ok"], result["errors"][:5]


def test_families_join_four_languages(catalog: Catalog) -> None:
    family = catalog.family("c90002")
    assert sorted(e["lang"] for e in family) == ["de", "en", "es", "fr"]


def test_question_never_holds_the_answer(catalog: Catalog) -> None:
    for entry in catalog.entries():
        q = courses.question(entry, "p")
        text = " ".join(str(v) for v in q.values())
        assert entry["display"] not in text, entry["id"]


def test_entry_problems_are_found(catalog: Catalog) -> None:
    good = entry_of(catalog, "de", 2)
    assert courses.entry_problems(good) == []
    cases = {
        "gender": ("gender", "x"),
        "article": ("display", "die Hund"),
        "capital": ("display", "der hund"),
        "gap": ("example", {"text": "Ein Hund.", "gap": "Katze", "pl": "Pies."}),
        "ipa": ("ipa", "hʊnt"),
        "pos": ("pos", "noun-ish"),
    }
    for name, (key, value) in cases.items():
        bad = copy.deepcopy(good)
        bad[key] = value
        assert courses.entry_problems(bad), name


def test_spanish_feminine_el(catalog: Catalog) -> None:
    assert courses.entry_problems(entry_of(catalog, "es", 4)) == []


def test_duplicate_meaning_needs_hints(catalog: Catalog) -> None:
    extra = copy.deepcopy(entry_of(catalog, "de", 2))
    extra.update(
        {
            "id": "de-c91000",
            "concept": "c91000",
            "rank": 99,
            "display": "der Köter",
            "lemma": "Köter",
        }
    )
    extra["example"] = {"text": "Der Köter bellt.", "gap": "Der Köter", "pl": "Kundel szczeka."}
    catalog.load()
    catalog._add(extra, own=False)
    result = courses.check(catalog)
    assert any("share the meaning" in e for e in result["errors"])


def test_plural_and_bare_nouns(catalog: Catalog) -> None:
    good = entry_of(catalog, "de", 2)
    plural = {**copy.deepcopy(good), "display": "die Eltern", "lemma": "Eltern", "gender": "pl"}
    plural.pop("example", None)
    assert courses.entry_problems(plural) == []
    assert courses.entry_problems({**plural, "display": "der Eltern"})
    month = {**plural, "lang": "es", "id": "es-" + plural["concept"], "display": "enero"}
    month.update({"lemma": "enero", "gender": "m", "bare": True})
    assert courses.entry_problems(month) == []
    assert not courses.needs_article(month)
    assert courses.entry_problems({**month, "display": "el enero"})


def test_a_recording_is_a_commons_file_played_as_mp3(catalog: Catalog) -> None:
    entry = copy.deepcopy(entry_of(catalog, "de", 1))
    assert "audio" not in courses.presentation(entry)
    entry["audio"] = "De-Hund.ogg"
    assert courses.entry_problems(entry) == []
    assert courses.presentation(entry)["audio"] == (
        "https://upload.wikimedia.org/wikipedia/commons/transcoded/a/aa/De-Hund.ogg/De-Hund.ogg.mp3"
    )
    spanish = "LL-Q1321 (spa)-Noaius Paticus-(American Spanish) Ciudad de Cebú.wav"
    assert courses.audio_url(spanish) == (
        "https://upload.wikimedia.org/wikipedia/commons/transcoded/c/c3/"
        "LL-Q1321_%28spa%29-Noaius_Paticus-%28American_Spanish%29_Ciudad_de_Ceb%C3%BA.wav/"
        "LL-Q1321_%28spa%29-Noaius_Paticus-%28American_Spanish%29_Ciudad_de_Ceb%C3%BA.wav.mp3"
    )
    assert courses.audio_url("en-us-word.mp3").endswith("/En-us-word.mp3")
    for wrong in ("../etc/passwd.ogg", "De-Hund.exe", "https://example.com/a.ogg", 7):
        entry["audio"] = wrong
        assert courses.entry_problems(entry) == [
            "audio must be the file name of a recording on Wikimedia Commons"
        ]
        assert "audio" not in courses.presentation(entry)


# ---------------------------------------------------------------- the gap of a sentence


def with_sentence(entry: dict[str, Any], text: str, gap: str) -> dict[str, Any]:
    return {**entry, "example": {"text": text, "gap": gap, "pl": "Zdanie."}}


def test_the_gap_covers_the_article_right_before_it(catalog: Catalog) -> None:
    dog = entry_of(catalog, "de", 1)
    noun = {**dog, "pos": "noun", "lemma": "Trend", "display": "der Trend", "gender": "m"}
    noun.pop("bare", None)
    for text, gap, shown, base_form in (
        ("Der Trend geht zu kleinen Autos.", "Trend", "___ geht zu kleinen Autos.", False),
        ("Das ist der Trend.", "der Trend", "Das ist ___.", False),
        # the sentence has another form than the card asks for
        ("Sie folgen dem Trend.", "Trend", "Sie folgen ___.", True),
        ("Der neue Trend geht schnell.", "Trend", "Der neue ___ geht schnell.", True),
        ("Ein Trend, zwei Trends.", "Trends", "Ein Trend, zwei ___.", True),
    ):
        q = question(with_sentence(noun, text, gap), "p")
        if "Ein Trend" in shown:
            # the word itself would stand beside the gap
            assert "sentence" not in q and "sentence_pl" not in q
            continue
        assert q["sentence"] == shown
        assert q.get("base_form", False) is base_form
        assert question_details(q)[1:] == [
            "forma podstawowa z rodzajnikiem" if base_form else "z rodzajnikiem"
        ]
    verb = {**dog, "pos": "verb", "lemma": "gehen", "display": "gehen"}
    verb.pop("gender", None)
    q = question(with_sentence(verb, "Ich gehe nach Hause.", "gehe"), "p")
    assert q["sentence"] == "Ich ___ nach Hause." and q["base_form"] is True
    assert question_details(q)[1:] == ["forma podstawowa"]
    assert "base_form" not in question(with_sentence(verb, "Wir gehen.", "gehen"), "p")


def test_an_elided_article_belongs_to_the_gap(catalog: Catalog) -> None:
    french = entry_of(catalog, "fr", 1)
    noun = {**french, "pos": "noun", "lemma": "orge", "display": "l'orge", "gender": "f"}
    noun.pop("bare", None)
    for text, shown in (
        ("Il cultive de l'orge ici.", "Il cultive de ___ ici."),
        ("Il cultive de l’orge ici.", "Il cultive de ___ ici."),
        ("Il cultive cette orge ici.", "Il cultive cette ___ ici."),
        ("Il parle d'orge.", "Il parle d'___."),
    ):
        assert question(with_sentence(noun, text, "orge"), "p")["sentence"] == shown


def test_an_answer_lists_the_other_right_spellings(catalog: Catalog) -> None:
    english = entry_of(catalog, "en", 1)
    entry = {**english, "pos": "noun", "lemma": "color", "display": "color", "accept": []}
    assert presentation(entry)["also"] == ["colour"]


def test_a_course_is_read_when_something_asks_for_it(tmp_path: Path) -> None:
    learner = Catalog(COURSES, learner=tmp_path)
    assert learner.base is not None
    assert "de" in learner.installed()
    assert learner.base._read == set()
    assert learner.card("de-c90002#p") is not None
    assert learner.base._read == {"de"}
    assert [e["lang"] for e in learner.family("c90002", ["es", "de"])] == ["de", "es"]
    assert learner.base._read == {"de", "es"}
    assert learner.entry("xx-c90002") is None
    everything = Catalog(COURSES)
    everything.load()
    assert everything._read == set(everything.installed())


def test_a_damaged_line_leaves_the_rest_of_a_course(tmp_path: Path) -> None:
    folder = tmp_path / "de"
    shutil.copytree(COURSES / "de", folder)
    path = folder / "a1.jsonl"
    lines = path.read_text("utf-8").splitlines()
    whole = Catalog(tmp_path).course("de", ["a1"])
    path.write_text("\n".join([lines[0], lines[1][:40], *lines[2:]]) + "\n", "utf-8")
    catalog = Catalog(tmp_path)
    assert catalog.course("de", ["a1"]) == [e for e in whole if e != json.loads(lines[1])]
    assert catalog.problems == ["de/a1 line 2 is damaged"]
