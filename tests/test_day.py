"""How long a day is: the usual minutes, the limits of the plan, the return after a break."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from conftest import correct, make_learner, moment

from vocabbot import assets, gate, plans, presence, progress, session, store
from vocabbot.courses import Catalog
from vocabbot.queue import KNOWN_ROOM, compute

MONDAY = date(2026, 11, 16)
ALL = ["de:a1-a2", "en:a1-a2", "fr:a1-a2"]


def write_rows(learner: store.Learner, rows: list[dict[str, Any]]) -> None:
    path = learner.root / store.REVIEWS
    path.parent.mkdir(exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as log:
        log.write("".join(json.dumps(row) + "\n" for row in rows))
    learner.cache.clear()


def learned(
    learner: store.Learner, cards: list[str], first: date, per_day: int, ms: int | None = None
) -> date:
    """`cards` learned `per_day` a day from `first`; returns the day after the last of them."""
    rows: list[dict[str, Any]] = []
    for index, card in enumerate(cards):
        day = first + timedelta(days=index // per_day)
        row: dict[str, Any] = {
            "ts": f"{day.isoformat()}T10:{index % per_day:02d}:00.000000Z",
            "day": day.isoformat(),
            "card": card,
            "lang": card[:2],
            "grade": "know",
            "kind": "learn",
            "source": "chat",
        }
        if ms is not None:
            row["ms"] = ms
        rows.append(row)
    write_rows(learner, rows)
    return date.fromisoformat(rows[-1]["day"]) + timedelta(days=1)


def course_cards(catalog: Catalog, count: int, langs: str = "de en fr") -> list[str]:
    cards = [
        f"{entry['id']}#p" for lang in langs.split() for entry in catalog.course(lang, ["a1", "a2"])
    ]
    assert len(cards) >= count
    return cards[:count]


def finish(learner: store.Learner, catalog: Catalog, day: date) -> dict[str, int]:
    """The whole day answered right; how many cards of each phase it had."""
    counts: dict[str, int] = {}
    second = 0
    while sequence := compute(learner, catalog, day).sequence:
        item = sequence[0]
        counts[item.phase] = counts.get(item.phase, 0) + 1
        second += 5
        now = moment(day, second)
        session.answer(learner, catalog, day, now, item.card, correct(catalog, item.card))
    return counts


# ---------------------------------------------------------------- the usual minutes


def test_only_days_with_measured_answers_count_as_usual_minutes(
    tmp_path: Path, catalog: Catalog
) -> None:
    learner = make_learner(tmp_path, ALL)
    cards = course_cards(catalog, 180)
    # six days in the terminal: 20 answers of 30 seconds, 10 minutes each
    after = learned(learner, cards[:120], MONDAY, 20, ms=30_000)
    # three days in a chat: 20 answers, of which two have a time
    for n in range(3):
        day = after + timedelta(days=n)
        learned(learner, cards[120 + 20 * n : 138 + 20 * n], day, 18)
        learned(learner, cards[138 + 20 * n : 140 + 20 * n], day, 2, ms=30_000)
    book = compute(learner, catalog, MONDAY + timedelta(days=20)).before
    found = presence.profile(book.rows, MONDAY + timedelta(days=20))
    assert found is not None and found.minutes == 10.0


def test_days_without_times_give_no_usual_minutes(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ALL)
    for n, start in enumerate(range(0, 120, 20)):
        day = MONDAY + timedelta(days=n)
        cards = course_cards(catalog, 180)[start : start + 20]
        learned(learner, cards[:15], day, 15)
        learned(learner, cards[15:], day, 5, ms=4_000)
    day = MONDAY + timedelta(days=20)
    dp = compute(learner, catalog, day)
    assert dp.presence is not None and dp.presence.minutes is None
    # nothing says that the day is short, so the plan's number of new words stays
    assert dp.paced_new is None


# ---------------------------------------------------------------- the limits of the plan


def test_a_limit_of_reviews_slows_the_new_words(tmp_path: Path, catalog: Catalog) -> None:
    for due, new, waiting in ((8, 10, 0), (12, 6, 2), (30, 0, 20)):
        learner = make_learner(tmp_path / str(due), ALL, new_per_day=10, review_limit=10)
        learned(learner, course_cards(catalog, due), MONDAY, due)
        dp = compute(learner, catalog, MONDAY + timedelta(days=60))
        assert (len(dp.reviews), len(dp.new)) == (min(due, 10), new)
        summary = session.summary(learner, catalog, dp)
        if not waiting:
            assert "paced" not in summary and summary["notes"] == []
            continue
        assert dp.held == "limit" and dp.overflow == waiting
        assert summary["paced"] == {
            "planned": 10,
            "today": new,
            "reason": "limit",
            "waiting": waiting,
        }
        assert [note["code"] for note in summary["notes"]] == ["paced_limit"]
        assert str(waiting) in summary["notes"][0]["text"]
        # the learner may still take the words of the plan
        session.add_extra(learner, catalog, MONDAY + timedelta(days=60), count=4)
        assert len(compute(learner, catalog, MONDAY + timedelta(days=60)).new) == new + 4


def test_the_minutes_of_the_plan_hold_the_day(tmp_path: Path, catalog: Catalog) -> None:
    # without timed answers a review takes 10 seconds and a new word 25
    for due, reviews, new in ((0, 0, 12), (18, 18, 4), (50, 30, 0)):
        learner = make_learner(tmp_path / str(due), ALL, new_per_day=20, day_minutes=5)
        if due:
            learned(learner, course_cards(catalog, due), MONDAY, due)
        dp = compute(learner, catalog, MONDAY + timedelta(days=60))
        assert (len(dp.reviews), len(dp.new)) == (reviews, new)
        summary = session.summary(learner, catalog, dp)
        assert summary["paced"]["reason"] == ("limit" if due == 50 else "budget")
        assert summary["minutes"] <= 5


def test_the_minutes_are_a_setting_of_the_plan(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"])
    assert learner.plan()["day_minutes"] is None
    for second, (raw, value) in enumerate((("15", 15), ("brak", None), ("20", 20))):
        now = moment(MONDAY, 10 * second)
        preview = plans.set_preview(learner, catalog, [f"day_minutes={raw}"], now)
        gate.commit(preview["token"], [learner.path(store.PENDING)], now, via="token")
        assert learner.plan()["day_minutes"] == value
    # every version of the plan stays in its history, also the one without a limit
    history = plans.history_rows(learner.root)
    assert [row["set"].get("day_minutes") for row in history] == [None, 15, None, 20]
    installed = catalog.installed()
    for value, good in ((None, True), (5, True), (240, True), (4, False), (241, False)):
        plan = {**learner.plan(), "day_minutes": value}
        assert (store.plan_problems(plan, installed) == []) is good
    lines = plans.describe({**learner.plan(), "day_minutes": 15})
    assert "Limit minut dziennie: 15" in lines


# ---------------------------------------------------------------- after a break


def test_reviews_left_behind_come_in_parts(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ALL, new_per_day=5)
    cards = course_cards(catalog, 150)
    last = learned(learner, cards, MONDAY, 15)
    day = last + timedelta(days=60)
    dp = compute(learner, catalog, day)
    # 20 minutes without a usual day to go by; new words wait
    assert (len(dp.due), len(dp.reviews), dp.new, dp.held) == (150, 120, [], "comeback")
    summary = session.summary(learner, catalog, dp)
    assert summary["comeback"] == {"due": 150, "today": 120, "days": dp.catch_up}
    assert [note["code"] for note in summary["notes"]] == ["comeback"]
    assert summary["warnings"] == [] and summary["more"]["reviews_due"] == 30
    # the learner may still do more
    session.add_extra(learner, catalog, day, count=3, reviews=10)
    dp = compute(learner, catalog, day)
    assert (len(dp.reviews), len(dp.new)) == (130, 3)

    # the forecast has the same days as the learner who comes every day
    forecast = progress.forecast(learner, catalog, day, days=6)["days"]
    done = finish(learner, catalog, day)
    assert done == {"review": 130, "new": 3}
    expected = session.summary(learner, catalog, compute(learner, catalog, day))["tomorrow"]
    following = compute(learner, catalog, day + timedelta(days=1))
    assert (expected["reviews"], expected["new"]) == (len(following.reviews), len(following.new))
    assert forecast[0]["reviews"] == 130
    # the backlog goes, and with it the hold on new words
    counts = []
    for n in range(1, 6):
        current = day + timedelta(days=n)
        dp = compute(learner, catalog, current)
        counts.append((len(dp.reviews), len(dp.new), dp.held))
        finish(learner, catalog, current)
    assert counts[0][2] is None and counts[0][1] == 5
    assert all(new == 5 for _, new, _ in counts)


def test_a_short_backlog_and_a_limit_have_no_return_plan(tmp_path: Path, catalog: Catalog) -> None:
    few = make_learner(tmp_path / "few", ALL, new_per_day=5)
    last = learned(few, course_cards(catalog, 60), MONDAY, 12)
    dp = compute(few, catalog, last + timedelta(days=40))
    assert (len(dp.reviews), len(dp.new), dp.held) == (60, 5, None)
    limited = make_learner(tmp_path / "limited", ALL, new_per_day=5, review_limit=150)
    last = learned(limited, course_cards(catalog, 170), MONDAY, 17)
    dp = compute(limited, catalog, last + timedelta(days=60))
    assert (len(dp.reviews), dp.held, dp.overflow) == (150, "limit", 20)


# ---------------------------------------------------------------- words known before


def test_a_day_of_known_words_has_an_end(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"], new_per_day=4, new_words="ask")
    shown = 0
    counters = []
    while sequence := compute(learner, catalog, MONDAY).sequence:
        now = moment(MONDAY, shown)
        card = sequence[0].card
        result = session.self_grade(learner, catalog, MONDAY, now, card, "know", seen=True)
        counters.append(result["counter"])
        shown += 1
    assert shown == 4 + KNOWN_ROOM * 4
    # the total does not grow with every word the learner knew
    assert counters[0] == "Postęp: 0/4 · nowe 0/4 · znane wcześniej 1"
    assert counters[7] == "Postęp: 0/4 · nowe 0/4 · znane wcześniej 8"
    summary = session.summary(learner, catalog, compute(learner, catalog, MONDAY))
    assert summary["left"] == {"reviews": 0, "new": 0, "drill": 0}


# ---------------------------------------------------------------- days off


def test_a_planned_day_off_does_not_end_the_row() -> None:
    saturday = MONDAY + timedelta(days=5)
    week = {MONDAY + timedelta(days=n) for n in range(6)}
    following = saturday + timedelta(days=2)
    # on Sunday, a day off, and on Monday before the session the row still stands
    for day in (saturday, saturday + timedelta(days=1), following):
        assert session.streak(week, day, ["sun"]) == 6
    assert session.streak({*week, following}, following, ["sun"]) == 7
    # without the day off in the plan Sunday was a day without learning
    assert session.streak({*week, following}, following, []) == 1
    # a second day without learning ends the row
    assert session.streak(week, following + timedelta(days=1), ["sun"]) == 0
    assert session.streak(set(), MONDAY, ["sun"]) == 0
    assert session.streak({MONDAY}, MONDAY, list(store.WEEKDAYS)) == 1


def test_the_day_before_a_day_off_and_the_day_off_say_so(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ALL, new_per_day=5, days_off=["sun"])
    friday = MONDAY + timedelta(days=4)
    saturday, sunday = friday + timedelta(days=1), friday + timedelta(days=2)
    learned(learner, course_cards(catalog, 20), friday, 20)
    summary = session.summary(learner, catalog, compute(learner, catalog, saturday))
    assert summary["tomorrow"] == {"day": sunday.isoformat(), "off": True}
    note = summary["notes"][-1]
    assert note["code"] == "ahead_day_off" and assets.text("weekdays.sun") in note["text"]
    # the cards answered ahead of their day leave the offer
    assert summary["ahead_hint"]["count"] == 20
    session.add_extra(learner, catalog, saturday, reviews=20)
    assert finish(learner, catalog, saturday) == {"new": 5, "ahead": 20}
    done = session.summary(learner, catalog, compute(learner, catalog, saturday))
    assert "ahead_hint" not in done and done["notes"] == []
    off = session.summary(learner, catalog, compute(learner, catalog, sunday))
    assert off["off"] is True and off["notes"][0]["code"] == "day_off"
    assert off["tomorrow"]["day"] == (sunday + timedelta(days=1)).isoformat()


# ---------------------------------------------------------------- the numbers of the progress


def test_a_word_shown_once_is_not_a_settled_word(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"], new_per_day=10, new_words="ask")
    for n, item in enumerate(compute(learner, catalog, MONDAY).sequence):
        answer = correct(catalog, item.card) if n < 2 else ""
        session.answer(learner, catalog, MONDAY, moment(MONDAY, n), item.card, answer)
    info = progress.status(learner, catalog, MONDAY)["languages"]["de"]
    assert (info["cards"], info["known_before"], info["settled"]) == (10, 2, 0)
    # a week later a part of them is still remembered, by the schedule
    later = progress.status(learner, catalog, MONDAY + timedelta(days=7))["languages"]["de"]
    assert 2 <= later["recalled_today"] < info["recalled_today"] == 10
    # a word met for the first time is no mistake
    assert info["errors_30"] == {}


def test_reviews_that_go_well_settle_a_word(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"], new_per_day=1)
    day = MONDAY
    for _ in range(6):
        dp = compute(learner, catalog, day)
        card = (dp.reviews or dp.new)[0]
        out = session.answer(learner, catalog, day, moment(day), card, correct(catalog, card))
        finish(learner, catalog, day)
        day = date.fromisoformat(out["next_due"])
    info = progress.status(learner, catalog, day)["languages"]["de"]
    assert info["settled"] >= 1 and info["settled"] < info["cards"]
    # a wrong answer at a review is a mistake, a remark beside a right one is not
    card = compute(learner, catalog, day).reviews[0]
    session.answer(learner, catalog, day, moment(day), card, "xxx")
    assert progress.status(learner, catalog, day)["languages"]["de"]["errors_30"] == {"wrong": 1}


def test_the_first_day_explains_the_first_question(tmp_path: Path, catalog: Catalog) -> None:
    def codes(learner: store.Learner, day: date) -> list[str]:
        data = session.summary(learner, catalog, compute(learner, catalog, day))
        return [note["code"] for note in data["notes"]]

    learner = make_learner(tmp_path / "ask", ["de:a1-a2"], new_per_day=3, new_words="ask")
    assert codes(learner, MONDAY) == ["first_day"]
    first = compute(learner, catalog, MONDAY).new[0]
    session.answer(learner, catalog, MONDAY, moment(MONDAY), first, "")
    assert "first_day" not in codes(learner, MONDAY)
    assert "first_day" not in codes(learner, MONDAY + timedelta(days=1))
    # a plan that shows new words before asking has nothing to explain
    shown = make_learner(tmp_path / "show", ["de:a1-a2"], new_per_day=3, new_words="show")
    assert "first_day" not in codes(shown, MONDAY)


def test_the_next_card_says_how_long_the_rest_takes(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path / "l", ["de:a1-a2"], new_per_day=30)
    before = session.next_items(learner, catalog, MONDAY, count=1)
    whole = session.summary(learner, catalog, compute(learner, catalog, MONDAY))
    assert before["minutes"] == whole["minutes"] > 0
    for card in compute(learner, catalog, MONDAY).new[:15]:
        session.answer(learner, catalog, MONDAY, moment(MONDAY), card, correct(catalog, card))
    after = session.next_items(learner, catalog, MONDAY, count=1)
    assert 0 < after["minutes"] < before["minutes"]


def test_a_new_plan_comes_with_its_time_in_a_few_lines(tmp_path: Path, catalog: Catalog) -> None:
    def overview(*settings: str, new: int = 15) -> list[str]:
        root = tmp_path / f"p{len(list(tmp_path.iterdir()))}"
        plan = ["de:a1-a2", "fr:a1:2"]
        now = moment(MONDAY)
        made = plans.init_preview(root, plan, new, catalog, now, assignments=list(settings))
        assert len(made["preview"]) > len(made["overview"])
        return list(made["overview"])

    lines = overview("days_off=sun")
    assert lines[0] == "Języki: niemiecki A1–A2, francuski A1"
    assert "15" in lines[1] and "niedziela" in lines[1]
    # whether the languages learn the same words is the learner's choice, so it stands here
    assert lines[2].startswith("Te same słowa we wszystkich językach")
    assert overview("together=none")[2] == "Inne słowa w każdym języku"
    assert "w pierwszym tygodniu około" in lines[3]
    # without new words there is no time and no end to promise
    assert len(overview(new=0)) == 3


def test_numbers_in_polish_texts_have_a_comma() -> None:
    line = assets.text("cli.forecast_avg", reviews=29.4, minutes=5.5, peak=35)
    assert "29,4" in line and "5,5" in line and "35" in line
