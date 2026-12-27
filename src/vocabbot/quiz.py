"""A short placement test from the course: questions without answers, graded without the log.

`questions` picks words spread evenly over each level, which the courses keep
in order of frequency, and prefers words with an example sentence. `check`
grades typed answers with the rules of a session, says what to ask next and
suggests the levels to start from. Nothing is written anywhere.

A level is asked in steps of eight words. After a step the answers either decide
the level or the test asks more of it, up to three steps: a sequential test
between a learner who knows 70% of the level and one who knows 90%. The first
passes a level with a probability of 13% (with six words and a mark of 80% it was
42%) and the second with 89%, for about 8 questions on a level known well and 15
on one close to the mark.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from vocabbot import answers, assets, store
from vocabbot.courses import (
    Catalog,
    card_id,
    hide_other_answers,
    presentation,
    question,
    split_card,
)
from vocabbot.errors import VocabError

KNOWN_SHARE = 0.8  # a level counts as known from this share of right answers
ALMOST_WEIGHT = 0.5  # an answer graded "almost" counts as half a right answer
MAX_PER_LEVEL = 20  # questions of a level in one call
STEP = 8  # questions of a level before the answers are weighed
MOST = 3 * STEP  # after these the share alone decides
# what one right and one wrong answer say about knowing 90% of the level against 70%
RIGHT = math.log(0.9 / 0.7)
WRONG = math.log((1 - 0.9) / (1 - 0.7))
PASSED, FAILED = 1.5, -1.0
GOLDEN = (math.sqrt(5) - 1) / 2


def spread(course: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The words of a level in the order the test asks them, MOST and MAX_PER_LEVEL at least.

    Any first part of the list covers the whole level evenly (steps of the golden
    ratio), so a test that goes on asks between the words it has asked already.
    """
    wanted = [entry for entry in course if entry.get("example")]
    wanted = wanted if len(wanted) >= MOST + MAX_PER_LEVEL else list(course)
    if len(wanted) <= MOST + MAX_PER_LEVEL:
        ranked = sorted(range(len(wanted)), key=lambda k: (k * GOLDEN + 0.5) % 1)
        # the same steps over a short list: every word once
        order = sorted(range(len(wanted)), key=lambda place: ranked[place])
        return [wanted[place] for place in order]
    out: dict[int, dict[str, Any]] = {}
    step = 0
    while len(out) < MOST + MAX_PER_LEVEL:
        place = int((step * GOLDEN + 0.5) % 1 * len(wanted))
        out.setdefault(place, wanted[place])
        step += 1
    return list(out.values())


def questions(
    catalog: Catalog, lang: str, levels: list[str], count: int = STEP, skip: int = 0
) -> dict[str, Any]:
    """`count` questions of each level, after the `skip` already asked in this test."""
    installed = catalog.installed()
    if lang not in installed:
        raise VocabError("no_course", lang=lang)
    if not 1 <= count <= MAX_PER_LEVEL or not 0 <= skip <= MOST:
        raise VocabError("bad_count")
    items = []
    for level in levels:
        for entry in spread(catalog.course(lang, [level]))[skip : skip + count]:
            items.append(
                {
                    "card": card_id(str(entry["id"]), "p"),
                    "lang": lang,
                    "level": level,
                    "question": question(entry, "p"),
                }
            )
    hide_other_answers(catalog, items)
    return {
        "lang": lang,
        "levels": [lvl for lvl in levels if lvl in installed[lang]],
        "items": items,
    }


def check(
    catalog: Catalog,
    lines: list[dict[str, Any]],
    *,
    lenient: bool = False,
    hidden: Callable[[dict[str, Any]], bool] | None = None,
) -> dict[str, Any]:
    """The grades of a test's answers, the levels known and the levels to start from.

    `lines` holds every answer given so far in the test; `next` says what to ask then: more
    words of a level the answers do not decide yet (`skip` counts those asked), the level
    above a known one, or the level below when the first one asked is not known. Without
    `next` the test is over.
    Another word of the course with the meaning asked for counts as a right answer.
    A word that `hidden` holds, because the learner's session asks for it today,
    comes back with its grade and `waiting_today`, without the word itself.
    """
    results = []
    by_level: dict[str, list[str]] = {}
    lang = ""
    # a card counts once, with the answer given last
    for line in {str(line.get("card", "")): line for line in lines}.values():
        card = str(line.get("card", ""))
        try:
            entry_id, direction = split_card(card)
        except ValueError:
            raise VocabError("bad_card", card=card) from None
        entry = catalog.entry(entry_id)
        if entry is None or direction != "p" or entry.get("level") not in store.LEVELS:
            raise VocabError("unknown_card", card=card)
        verdict = answers.grade(
            str(line.get("answer", "")),
            entry,
            lenient=lenient,
            synonyms=catalog.synonyms(entry),
        )
        grade = answers.KNOW if "synonym" in verdict.errors else verdict.grade
        result: dict[str, Any] = {
            "card": card,
            "level": entry["level"],
            "grade": grade,
            "grade_pl": assets.text(f"grades.{grade}"),
            "errors": list(verdict.errors),
            "errors_pl": [assets.text(f"error_classes.{e}") for e in verdict.errors],
        }
        if hidden is not None and hidden(entry):
            result["waiting_today"] = True
        else:
            result["word"] = presentation(entry)
        results.append(result)
        by_level.setdefault(str(entry["level"]), []).append(grade)
        lang = str(entry["lang"])
    levels: dict[str, dict[str, Any]] = {}
    for level in store.LEVELS:
        grades = by_level.get(level)
        if grades:
            know = grades.count(answers.KNOW)
            almost = grades.count(answers.ALMOST)
            words = len(spread(catalog.course(lang, [level])))
            levels[level] = {
                "asked": len(grades),
                "know": know,
                "almost": almost,
                **decide(know + ALMOST_WEIGHT * almost, len(grades), min(MOST, words)),
            }
    out: dict[str, Any] = {
        "results": results,
        "levels": levels,
        "suggested_levels": suggest(levels),
    }
    ahead = following(levels, catalog.installed().get(lang, []))
    if ahead is not None:
        out["next"] = {"lang": lang, **ahead, "count": STEP}
    return out


def decide(right: float, asked: int, most: int) -> dict[str, Any]:
    """What `right` answers out of `asked` say about a level: known, not known, or not yet."""
    share = right / asked
    weight = right * RIGHT + (asked - right) * WRONG
    decided = weight >= PASSED or weight <= FAILED or asked >= most
    known = share >= KNOWN_SHARE if FAILED < weight < PASSED else weight >= PASSED
    return {"share": round(share, 2), "known": known, "decided": decided}


def following(levels: dict[str, dict[str, Any]], installed: list[str]) -> dict[str, Any] | None:
    """The level the test asks about next and how many of its words it has asked already."""
    asked = [level for level in store.LEVELS if level in levels]
    course = [level for level in store.LEVELS if level in installed]
    if not asked or not course:
        return None
    for level in asked:
        if not levels[level]["decided"]:
            return {"level": level, "skip": levels[level]["asked"]}
    if not levels[asked[0]]["known"]:
        lower = [level for level in course if level < asked[0]]
        return {"level": lower[-1], "skip": 0} if lower else None
    if not all(levels[level]["known"] for level in asked):
        return None
    higher = [level for level in course if level > asked[-1]]
    return {"level": higher[0], "skip": 0} if higher else None


def suggest(levels: dict[str, dict[str, Any]]) -> str | None:
    """The levels to learn: from the first level below the threshold to B2."""
    if not levels:
        return None
    start = next((lvl for lvl in store.LEVELS if lvl in levels and not levels[lvl]["known"]), None)
    if start is None:
        highest = max(store.LEVELS.index(lvl) for lvl in levels)
        start = store.LEVELS[min(highest + 1, len(store.LEVELS) - 1)]
    return start if start == store.LEVELS[-1] else f"{start}-{store.LEVELS[-1]}"
