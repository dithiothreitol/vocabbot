"""The placement test: questions without answers, grading without the log."""

from __future__ import annotations

from math import comb

import pytest
from conftest import correct, entry_of

from vocabbot import quiz
from vocabbot.courses import Catalog, hide_other_answers
from vocabbot.errors import VocabError

QUESTION_KEYS = {"ask", "meaning", "pos", "with_article", "hint", "sentence", "sentence_pl"}


def test_questions_spread_over_levels_without_answers(catalog: Catalog) -> None:
    data = quiz.questions(catalog, "de", ["a1", "a2"], 4)
    assert [item["level"] for item in data["items"]] == ["a1"] * 4 + ["a2"] * 4
    assert len({item["card"] for item in data["items"]}) == 8
    for item in data["items"]:
        assert item["card"].endswith("#p")
        assert set(item["question"]) <= QUESTION_KEYS
    assert quiz.questions(catalog, "de", ["a1", "a2"], 4) == data
    with pytest.raises(VocabError) as error:
        quiz.questions(catalog, "it", ["a1"], 4)
    assert error.value.code == "no_course"
    with pytest.raises(VocabError):
        quiz.questions(catalog, "de", ["a1"], 0)


def test_check_grades_levels_and_suggests_where_to_start(catalog: Catalog) -> None:
    items = quiz.questions(catalog, "de", ["a1", "a2"], 3)["items"]
    right = [{"card": i["card"], "answer": correct(catalog, i["card"])} for i in items[:3]]
    wrong = [{"card": i["card"], "answer": "xxx"} for i in items[3:]]
    result = quiz.check(catalog, right + wrong)
    assert result["levels"]["a1"] == {
        "asked": 3,
        "know": 3,
        "almost": 0,
        "share": 1.0,
        "known": True,
        "decided": False,
    }
    assert result["levels"]["a2"]["known"] is False
    assert result["suggested_levels"] == "a2-b2"
    assert all(r["word"]["word"] for r in result["results"])
    # every asked level known: start one level higher
    assert quiz.check(catalog, right)["suggested_levels"] == "a2-b2"
    # an answer graded "almost" counts as half
    almost = [{"card": items[0]["card"], "answer": correct(catalog, items[0]["card"]).upper()}]
    assert quiz.check(catalog, almost)["levels"]["a1"]["share"] in (0.5, 1.0)
    assert quiz.suggest({}) is None
    assert quiz.suggest({"b2": {"known": True}}) == "b2"


def test_a_test_that_goes_on_asks_between_its_first_words(catalog: Catalog) -> None:
    course = [{"id": f"x{n}", "example": {}} for n in range(1000)]
    order = [int(entry["id"][1:]) for entry in quiz.spread(course)]
    assert len(set(order)) == len(order) == quiz.MOST + quiz.MAX_PER_LEVEL
    for steps in (1, 2, 3):
        asked = sorted(order[: steps * quiz.STEP])
        gaps = [b - a for a, b in zip([0, *asked], [*asked, 1000], strict=True)]
        assert max(gaps) <= 2.2 * 1000 / len(asked)
    # a short course has every word once, and the steps do not repeat a word
    short = catalog.course("de", ["a1"])
    assert sorted(e["id"] for e in quiz.spread(short)) == sorted(e["id"] for e in short)
    first = quiz.questions(catalog, "de", ["a1"])["items"]
    second = quiz.questions(catalog, "de", ["a1"], skip=quiz.STEP)["items"]
    assert len(first) == len(second) == quiz.STEP
    assert not {i["card"] for i in first} & {i["card"] for i in second}


def test_the_mark_lets_few_learners_skip_a_level_they_do_not_know() -> None:
    def passes(knowing: float) -> tuple[float, float]:
        """The probability that a learner who knows this share passes, and the questions asked."""
        right, passed, questions, asked = {0: 1.0}, 0.0, 0.0, 0
        while right:
            asked += quiz.STEP
            after: dict[int, float] = {}
            for known, chance in right.items():
                for k in range(quiz.STEP + 1):
                    p = comb(quiz.STEP, k) * knowing**k * (1 - knowing) ** (quiz.STEP - k)
                    after[known + k] = after.get(known + k, 0.0) + chance * p
            right = {}
            for known, chance in after.items():
                result = quiz.decide(known, asked, quiz.MOST)
                if result["decided"]:
                    passed += chance * result["known"]
                    questions += chance * asked
                else:
                    right[known] = chance
        return passed, questions

    assert passes(0.7)[0] < 0.14 and passes(0.5)[0] < 0.01
    assert passes(0.9)[0] > 0.88 and passes(0.97)[0] > 0.99
    assert passes(0.97)[1] < 11 and passes(0.9)[1] < 15


def test_the_test_goes_down_from_a_level_that_is_too_high(catalog: Catalog) -> None:
    def answered(level: str, right: bool) -> list[dict[str, str]]:
        return [
            {"card": i["card"], "answer": correct(catalog, i["card"]) if right else ""}
            for i in quiz.questions(catalog, "de", [level])["items"]
        ]

    high = quiz.check(catalog, answered("a2", False))
    assert high["next"] == {"lang": "de", "level": "a1", "skip": 0, "count": quiz.STEP}
    both = quiz.check(catalog, [*answered("a2", False), *answered("a1", True)])
    assert "next" not in both and both["suggested_levels"] == "a2-b2"
    assert "next" not in quiz.check(catalog, answered("a1", False))
    # the same answer sent twice counts once, as the last one says
    twice = quiz.check(catalog, [*answered("a1", False), *answered("a1", True)])
    assert twice["levels"]["a1"]["asked"] == quiz.STEP and twice["levels"]["a1"]["known"]


def test_check_refuses_cards_it_cannot_grade(catalog: Catalog) -> None:
    for card, code in (
        ("nonsense", "bad_card"),
        ("de-c90001#r", "unknown_card"),
        ("de-c99999#p", "unknown_card"),
    ):
        with pytest.raises(VocabError) as error:
            quiz.check(catalog, [{"card": card, "answer": "x"}])
        assert error.value.code == code


def test_a_sentence_never_holds_another_answer(catalog: Catalog) -> None:
    data = quiz.questions(catalog, "de", ["a1", "a2"], 6)
    answers = {}
    for item in data["items"]:
        entry = catalog.card(item["card"])
        assert entry is not None
        answers[item["card"]] = [str(entry["display"]), str(entry["lemma"])]
    for item in data["items"]:
        sentence = item["question"].get("sentence", "")
        for card, forms in answers.items():
            if card != item["card"]:
                assert not any(f" {form} " in f" {sentence} " for form in forms), (item, card)


def test_a_batch_keeps_the_answers_of_other_cards_out_of_its_sentences(catalog: Catalog) -> None:
    asked, other, shown = (entry_of(catalog, "de", n) for n in (1, 2, 3))
    items = [
        {
            "card": f"{asked['id']}#p",
            "question": {
                "ask": "word",
                "sentence": f"Hier: {other['display']}.",
                "sentence_pl": "x",
            },
        },
        {
            "card": f"{other['id']}#p",
            "question": {
                "ask": "word",
                "sentence": f"___ und {shown['display']}.",
                "sentence_pl": "y",
            },
        },
        {"card": f"{shown['id']}#r", "question": {"ask": "meaning", "word": shown["display"]}},
    ]
    hide_other_answers(catalog, items)
    assert "sentence" not in items[0]["question"] and "sentence_pl" not in items[0]["question"]
    # a recognition card shows its word anyway, so a sentence with that word stays
    assert items[1]["question"]["sentence"] == f"___ und {shown['display']}."
