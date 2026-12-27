"""A session in one language, and the learner's own grade after the answer was shown."""

from __future__ import annotations

import io
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from conftest import correct, make_learner, moment

from vocabbot import assets, cli, drill, gate, plans, session, store
from vocabbot.courses import Catalog
from vocabbot.errors import VocabError
from vocabbot.queue import compute

MONDAY = date(2026, 11, 16)


def answer_all(learner: store.Learner, catalog: Catalog, day: date, lang: str | None) -> list[str]:
    """Answer the cards of a session until none comes; the languages it asked about."""
    asked = []
    for second in range(1, 200):
        items = session.next_items(learner, catalog, day, count=1, lang=lang)["items"]
        if not items:
            return asked
        card = items[0]["card"]
        asked.append(items[0]["lang"])
        session.answer(learner, catalog, day, moment(day, second), card, correct(catalog, card))
    raise AssertionError("the session does not end")


# ---------------------------------------------------------------- one language


def test_a_session_in_one_language_asks_only_about_it(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2", "es:a1-a2"], new_per_day=6)
    whole = session.next_items(learner, catalog, MONDAY, count=50)
    german = session.next_items(learner, catalog, MONDAY, count=50, lang="DE")
    assert {item["lang"] for item in whole["items"]} == {"de", "es"} and "language" not in whole
    assert [i["card"] for i in german["items"]] == [
        i["card"] for i in whole["items"] if i["lang"] == "de"
    ]
    assert german["left"] == {"reviews": 0, "new": 3, "drill": 0}
    assert german["language"] == {"code": "de", "name": "niemiecki", "elsewhere": 3}
    assert german["counter"].startswith("Postęp (niemiecki): 0/3")
    assert german["more"]["new"] < whole["more"]["new"]

    assert answer_all(learner, catalog, MONDAY, "de") == ["de"] * 3
    done = session.next_items(learner, catalog, MONDAY, lang="de")
    assert not done["items"] and not any(done["left"].values())
    assert done["language"]["elsewhere"] == 3 and done["counter"].startswith(
        "Postęp (niemiecki): 3/3"
    )
    # the other language is where it was, and the whole day counts both
    rest = session.next_items(learner, catalog, MONDAY, count=50)
    assert {item["lang"] for item in rest["items"]} == {"es"} and rest["done"]["new"] == 3
    day = session.summary(learner, catalog, compute(learner, catalog, MONDAY), "es")
    assert day["left"]["new"] == 3 and day["done"]["new"] == 0 and day["language"]["elsewhere"] == 0


def test_a_language_outside_the_plan_is_refused(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2", "es:a1-a2"])
    with pytest.raises(VocabError) as refused:
        session.next_items(learner, catalog, MONDAY, lang="fr")
    assert refused.value.code == "lang_outside_plan"
    assert "niemiecki, hiszpański" in str(refused.value)


def test_words_and_reviews_can_join_one_language(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2", "es:a1-a2"], new_per_day=2)
    before = compute(learner, catalog, MONDAY).new
    out = session.add_extra(learner, catalog, MONDAY, count=4, lang="de")
    assert out["added"] == {"new": 4, "reviews": 0} and out["language"]["code"] == "de"
    after = compute(learner, catalog, MONDAY).new
    assert set(before) < set(after)
    joined = [card for card in after if card not in before]
    assert len(joined) == 4 and all(card.startswith("de-") for card in joined)
    assert learner.added(MONDAY) == {"extra_new_de": 4}
    # more words of the whole plan, or a word known before, never take one of them away
    session.add_extra(learner, catalog, MONDAY, count=3)
    grown = compute(learner, catalog, MONDAY).new
    assert set(after) < set(grown) and len(grown) == len(after) + 3
    known = grown[0]
    session.self_grade(learner, catalog, MONDAY, moment(MONDAY, 1), known, "known")
    assert set(grown) < set(compute(learner, catalog, MONDAY).new)

    # tomorrow nothing is due, so the added reviews are the nearest later cards of the language
    answer_all(learner, catalog, MONDAY, None)
    tuesday = MONDAY + timedelta(days=1)
    plan = compute(learner, catalog, tuesday)
    due = [card for card in plan.reviews if card.startswith("es-")]
    out = session.add_extra(learner, catalog, tuesday, reviews=2, lang="es")
    assert out["added"]["reviews"] == 2
    cards = compute(learner, catalog, tuesday).cards("es")
    assert [i.phase for i in cards if i.phase != "new"] == ["review"] * len(due) + ["ahead"] * 2
    assert learner.added(tuesday) == {"extra_reviews_es": 2}


def test_added_words_of_one_language_hold_during_the_whole_day(
    tmp_path: Path, catalog: Catalog
) -> None:
    """Whatever joins the other languages meanwhile, a word on the list stays there."""
    learner = make_learner(tmp_path, ["de:a1-a2", "es:a1-a2", "fr:a1-a2"], new_per_day=3)
    seen: set[str] = set()
    for step in range(1, 13):
        lang = ("de", "es", None, "fr")[step % 4]
        session.add_extra(learner, catalog, MONDAY, count=1 + step % 3, lang=lang)
        now = set(compute(learner, catalog, MONDAY).new)
        assert seen <= now
        seen = now
        waiting = compute(learner, catalog, MONDAY).cards(None)
        card = waiting[step % len(waiting)].card
        grade = "known" if step % 2 else "dont_know"
        session.self_grade(learner, catalog, MONDAY, moment(MONDAY, step), card, grade)
        now = set(compute(learner, catalog, MONDAY).new)
        assert seen <= now
        seen = now


def test_the_settings_of_a_day_know_every_course_language() -> None:
    assert assets.known_languages() == store.DAY_LANGUAGES


def test_the_terminal_and_the_commands_keep_to_one_language(
    tmp_path: Path,
    catalog: Catalog,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = tmp_path / "nauka"
    learner = make_learner(folder, ["de:a1-a2", "es:a1-a2"], new_per_day=4)

    def run(*argv: str, text: str = "") -> dict[str, object]:
        monkeypatch.setattr("sys.stdin", io.StringIO(text))
        code = cli.main([*argv, "--learner", str(folder), "--today", MONDAY.isoformat(), "--json"])
        out = json.loads(capsys.readouterr().out)
        assert code == 0 or out["ok"] is False, out
        return out

    first = run("next", "--lang", "es", "--count", "5")
    assert {item["lang"] for item in first["items"]} == {"es"}
    line = json.dumps({"card": first["items"][0]["card"], "answer": "x"})
    out = run("answer", "--batch", "--stdin", "--next", "--lang", "es", text=line)
    assert out["next"]["items"][0]["lang"] == "es" and out["language"]["elsewhere"] == 2
    assert out["counter"].startswith("Postęp (hiszpański): 1/2")
    more = run("today", "--extra", "2", "--next", "--lang", "es")
    assert more["added"]["new"] == 2 and more["next"]["items"][0]["lang"] == "es"
    assert run("today", "--lang", "fr")["error"]["code"] == "lang_outside_plan"
    assert run("today", "--lang", "de")["left"]["new"] == 2
    with pytest.raises(VocabError):
        drill.Drill(learner, catalog, MONDAY, drill.make_screen(True), session.now_utc, 0, "fr")


# ---------------------------------------------------------------- the learner's own grade


def test_an_own_grade_needs_the_answer_on_screen(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"], new_per_day=3, answer_mode="self")
    card, other, third = compute(learner, catalog, MONDAY).new

    def grade(name: str, which: str = card, second: int = 1, **more: object) -> dict[str, object]:
        return session.self_grade(
            learner, catalog, MONDAY, moment(MONDAY, second), which, name, **more
        )

    for name in ("know", "almost"):
        with pytest.raises(VocabError) as refused:
            grade(name)
        assert refused.value.code == "reveal_first" and card in str(refused.value)
    assert learner.rows()[0] == []
    session.reveal(catalog, card, learner, MONDAY)
    assert grade("almost")["grade"] == "almost"
    # the drill asks again, so the answer shown before the first grade does not count
    with pytest.raises(VocabError) as refused:
        grade("know", second=2)
    assert refused.value.code == "reveal_first"
    session.reveal(catalog, card, learner, MONDAY)
    assert grade("know", second=3)["kind"] == "drill"

    # "I do not know" and "I knew it before" need no answer; a program that shows it says so
    assert grade("dont_know", other, 4)["grade"] == "dont_know"
    assert grade("known", third, 5)["grade"] == "known"
    learner.note_shown(MONDAY - timedelta(days=1), other, 1)
    with pytest.raises(VocabError):
        grade("know", other, 6)
    assert grade("know", other, 7, seen=True)["grade"] == "know"


def test_the_commands_remember_what_was_shown(
    tmp_path: Path, catalog: Catalog, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "nauka"
    learner = make_learner(folder, ["de:a1-a2"], new_per_day=2, answer_mode="self")
    card = compute(learner, catalog, MONDAY).new[0]

    def run(*argv: str) -> dict[str, object]:
        cli.main([*argv, "--learner", str(folder), "--today", MONDAY.isoformat(), "--json"])
        out: dict[str, object] = json.loads(capsys.readouterr().out)
        return out

    refused = run("grade", "--card", card, "--grade", "know")
    assert refused["error"]["code"] == "reveal_first"
    assert run("reveal", "--card", card)["ok"] is True
    assert run("grade", "--card", card, "--grade", "know", "--next")["grade"] == "know"
    assert (folder / store.SHOWN).is_file()


# ---------------------------------------------------------------- a preview before its save


def test_a_waiting_preview_can_be_read(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"])
    preview = plans.set_preview(learner, catalog, ["new_per_day=20"], moment(MONDAY))
    folders = [learner.path(store.PENDING)]
    path, record = gate.pending(preview["token"], folders, moment(MONDAY, 5))
    assert path.is_file() and record["lines"] == preview["preview"]
    assert learner.plan()["new_per_day"] == 15
    with pytest.raises(VocabError) as late:
        gate.pending(preview["token"], folders, moment(MONDAY, 31 * 60))
    assert late.value.code == "token_expired"
