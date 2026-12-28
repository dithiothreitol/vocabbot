"""The learner's base language: the meanings, the translations and every text in English."""

from __future__ import annotations

import json
import string
import threading
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from conftest import moment

from vocabbot import answers, assets, cli, courses, plans, store
from vocabbot.courses import Catalog
from vocabbot.errors import VocabError

DAY = date(2026, 12, 28)

ROWS: dict[str, list[dict[str, Any]]] = {
    "de": [
        {"display": "der Hund", "gender": "m", "pl": "pies", "en": "dog"},
        {"display": "das Haus", "gender": "n", "pl": "dom (budynek)", "en": "house"},
    ],
    "en": [
        {"display": "dog", "pl": "pies"},
        {"display": "house", "pl": "dom (budynek)"},
    ],
    "nb": [
        {"display": "en hund", "gender": "m", "pl": "pies", "en": "dog"},
        {"display": "et hus", "gender": "n", "pl": "dom (budynek)", "en": "house"},
    ],
}
EXAMPLES = {
    "der Hund": ("Der Hund schläft.", "Pies śpi.", "The dog is sleeping."),
    "das Haus": ("Das Haus ist alt.", "Dom jest stary.", "The house is old."),
    "dog": ("The dog is sleeping.", "Pies śpi.", None),
    "house": ("The house is old.", "Dom jest stary.", None),
    "en hund": ("Jeg har en hund.", "Mam psa.", "I have a dog."),
    "et hus": ("De har et hus.", "Oni mają dom.", "They have a house."),
}


@pytest.fixture
def base_courses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Catalog:
    root = tmp_path / "courses"
    for lang, rows in ROWS.items():
        lines = []
        for number, row in enumerate(rows, start=1):
            text, polish, english = EXAMPLES[row["display"]]
            start = text.casefold().index(row["display"].casefold())
            gap = text[start : start + len(row["display"])]
            entry = {
                "id": f"{lang}-c{90000 + number}",
                "concept": f"c{90000 + number}",
                "lang": lang,
                "level": "a1",
                "rank": number,
                "pos": "noun",
                "lemma": row["display"].split()[-1],
                "display": row["display"],
                "gender": row.get("gender"),
                "gloss": {k: row[k] for k in ("pl", "en") if k in row},
                "example": {"text": text, "gap": gap, "pl": polish, "source": "vocabbot"},
                "sources": ["vocabbot"],
                "checked": True,
            }
            if english:
                entry["example"]["en"] = english
            lines.append(json.dumps({k: v for k, v in entry.items() if v is not None}))
        meta = {
            "lang": lang,
            "bases": ["pl"] if lang == "en" else ["pl", "en"],
            "title": "Test",
            "version": "1",
            "levels": {"a1": len(rows)},
            "license": "CC BY-SA 4.0",
            "sources": [{"id": "vocabbot", "name": "Test", "license": "CC BY-SA 4.0"}],
        }
        store.write_text(root / lang / "a1.jsonl", "\n".join(lines) + "\n")
        store.write_text(root / lang / "meta.json", store.dump_json(meta))
    monkeypatch.setenv("VOCABBOT_COURSES", str(root))
    return Catalog(root)


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> dict[str, Any]:
    cli.main([*argv, "--json"])
    data: dict[str, Any] = json.loads(capsys.readouterr().out)
    return data


@pytest.fixture
def learner(tmp_path: Path, base_courses: Catalog, capsys: pytest.CaptureFixture[str]) -> Path:
    root = tmp_path / "learner"
    made = run(capsys, "init", str(root), "--lang", "de:a1", "--base", "en")
    assert made["ok"], made
    done = run(capsys, "commit", "--confirm", made["token"], "--learner", str(root))
    assert done["ok"], done
    return root


# ---------------------------------------------------------------- the texts


def _flat(node: Any, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _flat(value, f"{path}.{key}" if path else key)
    elif isinstance(node, list):
        for number, value in enumerate(node):
            yield from _flat(value, f"{path}[{number}]")
    else:
        yield path, str(node)


def _fields(text: str) -> list[tuple[str, str]]:
    return sorted((name, spec or "") for _, name, spec, _ in string.Formatter().parse(text) if name)


def test_every_text_exists_in_every_base_language_with_the_same_fields() -> None:
    root = assets.data_root() / "i18n"
    polish = dict(_flat(assets.read_json(root / "pl.json")))
    for code in assets.BASES[1:]:
        texts = dict(_flat(assets.read_json(root / f"{code}.json")))
        assert list(texts) == list(polish), code
        for key, text in polish.items():
            assert _fields(texts[key]) == _fields(text), (code, key)


def test_english_texts_hold_no_polish() -> None:
    texts = dict(_flat(assets.read_json(assets.data_root() / "i18n" / "en.json")))
    polish = set("ąćęłńśźżĄĆĘŁŃŚŹŻ„”")
    # the languages' names are written in themselves
    odd = {k: v for k, v in texts.items() if polish & set(v.replace("”", ""))}
    assert not odd


def test_a_base_language_holds_for_its_block_and_its_thread() -> None:
    assert assets.base() == "pl"
    seen = []
    with assets.speaking("en"):
        assert assets.text("grades.know") == "I know it"
        assert assets.language_name("nb") == "Norwegian"
        thread = threading.Thread(target=lambda: seen.append(assets.base()))
        thread.start()
        thread.join()
    assert seen == ["pl"]  # another request of the server is not touched
    assert assets.text("grades.know") == "wiem"


# ---------------------------------------------------------------- the program


def test_a_learner_with_english_as_the_base_reads_english(
    learner: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    day = ("--learner", str(learner), "--today", str(DAY))
    item = run(capsys, "next", *day)["items"][0]
    question = item["question"]
    assert question["meaning"] == "dog" and question["sentence_pl"] == "The dog is sleeping."
    shown = run(capsys, "reveal", "--card", item["card"], *day)
    assert shown["word"]["meaning"] == "dog"
    saved = run(capsys, "grade", "--card", item["card"], "--grade", "dont_know", *day)
    assert saved["grade_pl"] == "I don't know"
    error = run(capsys, "grade", "--card", "xx", "--grade", "know", *day)["error"]
    assert error["message"].startswith("The card id")
    plan = run(capsys, "plan", "show", *day)
    assert plan["plan"]["base"] == "en"
    assert "Language of meanings and translations: English" in plan["lines"]


def test_the_plan_changes_the_base_language(
    learner: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = ("--learner", str(learner))
    preview = run(capsys, "plan", "set", "base=pl", *folder)
    assert preview["preview"] == ["Language of meanings and translations: English → Polish"]
    run(capsys, "commit", "--confirm", preview["token"], *folder)
    item = run(capsys, "next", *folder, "--today", str(DAY))["items"][0]
    assert item["question"]["meaning"] == "pies"


def test_nobody_learns_the_language_they_learn_from(
    learner: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    listed = run(capsys, "course", "list", "--learner", str(learner))["languages"]
    assert set(listed) == {"de", "nb"} and listed["nb"]["name"] == "Norwegian"
    refused = run(capsys, "plan", "set", "lang.en=a1", "--learner", str(learner))
    assert not refused["ok"] and "the language you learn from" in refused["error"]["message"]


def test_the_plan_takes_only_the_known_base_languages(learner: Path) -> None:
    root = store.Learner(learner)
    with pytest.raises(VocabError):
        plans.set_preview(root, Catalog(), ["base=fr"], moment(DAY))


def test_own_words_take_their_meaning_in_the_base_language(
    learner: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import io
    import sys

    class Input(io.BytesIO):
        def isatty(self) -> bool:
            return False

    given = io.TextIOWrapper(Input(b"die Katze = cat"), encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", given)
    preview = run(capsys, "words", "add", "--lang", "de", "--stdin", "--learner", str(learner))
    assert preview["ok"], preview
    run(capsys, "commit", "--confirm", preview["token"], "--learner", str(learner))
    own = [
        json.loads(line)
        for line in (learner / store.OWN.format(lang="de")).read_text("utf-8").splitlines()
    ]
    assert own[0]["gloss"] == {"en": "cat"}


# ---------------------------------------------------------------- the courses


def test_a_course_needs_a_meaning_in_each_of_its_bases(base_courses: Catalog) -> None:
    assert courses.check(base_courses)["errors"] == []
    entry = base_courses.entry("nb-c90001")
    assert entry is not None
    del entry["gloss"]["en"]
    del entry["example"]["en"]
    found = courses.check(base_courses)["errors"]
    assert any("nb-c90001: gloss.en is missing" in problem for problem in found)
    assert any("nb-c90001: example.en is missing" in problem for problem in found)


def test_the_answers_are_graded_alike_in_both_base_languages(base_courses: Catalog) -> None:
    entry = base_courses.entry("nb-c90002")
    assert entry is not None
    polish = answers.grade("en hus", entry)
    with assets.speaking("en"):
        english = answers.grade("en hus", entry)
    assert polish == english and polish.errors == ("gender",)
