"""Learning by families (Stage 14b): the plan's `together` on the starter course.

The starter course has the same 60 concepts in German, English, Spanish and
French, so every family of Spanish and French is complete. Its Spanish and
French pairs cover the shapes of two forms: "grande" and "grand" (near),
"dormir" (identical) and "el perro" and "le chien" (distinct).
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from itertools import groupby
from pathlib import Path
from typing import Any

import pytest
from conftest import card_of, correct, make_learner, moment

import vocabbot
from vocabbot import assets, families, gate, plans, progress, session, store
from vocabbot import words as own_words
from vocabbot.answers import normalize
from vocabbot.courses import Catalog, split_card
from vocabbot.errors import VocabError
from vocabbot.queue import compute

MONDAY = date(2026, 11, 16)
SET = ["es:a1-a2", "fr:a1-a2"]


def concept(catalog: Catalog, card: str) -> str:
    entry = catalog.card(card)
    assert entry is not None
    return str(entry["concept"])


def learn_day(
    learner: store.Learner,
    catalog: Catalog,
    day: date,
    *,
    wrong_every: int = 0,
    stop_after: int | None = None,
) -> list[dict[str, Any]]:
    """Answer the day's cards in order: right, or wrong every `wrong_every` answers."""
    results = []
    second = 0
    dp = compute(learner, catalog, day)
    while dp.sequence and (stop_after is None or second < stop_after):
        item = dp.sequence[0]
        second += 1
        wrong = wrong_every and second % wrong_every == 0 and item.phase != "drill"
        given = "xyz" if wrong else correct(catalog, item.card)
        results.append(session.answer(learner, catalog, day, moment(day, second), item.card, given))
        dp = compute(learner, catalog, day)
    return results


def change(learner: store.Learner, catalog: Catalog, day: date, *settings: str) -> dict[str, Any]:
    now = moment(day, 0)
    preview = plans.set_preview(learner, catalog, list(settings), now)
    gate.commit(preview["token"], [learner.path(store.PENDING)], now, via="token")
    learner.forget()
    return preview


# ---------------------------------------------------------------- the module


def test_the_shape_and_the_parts_of_two_forms() -> None:
    assert families.shape("grande", "grand") == "near"
    assert families.shape("fácil", "facil") == "identical"
    assert families.shape("dormir", "dormir") == "identical"
    assert families.shape("la mano", "la main") == "near"
    assert families.shape("el perro", "le chien") == "distinct"
    assert families.shape("universidad", "université") == "near"  # a shared start
    assert families.split("grande", "grand") == [["grand", True], ["e", False]]
    assert families.split("grand", "grande") == [["grand", True]]
    assert families.split("fácil", "facile") == [["fácil", True]]
    # distinct words differ as a whole, without letters matched by chance
    assert families.parts("la maison", "la casa") == [["la maison", False]]


def test_every_rule_of_endings_fits_ten_concepts_of_the_courses() -> None:
    root = Path(vocabbot.__file__).parent / "data" / "courses"
    lemmas: dict[str, dict[str, str]] = defaultdict(dict)
    for lang in ("es", "pt", "it", "fr"):
        for level in store.LEVELS:
            for line in (root / lang / f"{level}.jsonl").read_text("utf-8").splitlines():
                entry = json.loads(line)
                lemmas[entry["concept"]].setdefault(lang, entry["lemma"])
    found: Counter[str] = Counter()
    for words in lemmas.values():
        if len(words) == 4:
            fitting = families.rule(words)
            if fitting:
                found[json.dumps(fitting, sort_keys=True)] += 1
    patterns = families.correspondences()
    assert len(patterns) >= 10
    for endings in patterns:
        assert found[json.dumps(endings, sort_keys=True)] >= 10, endings
    # a rule needs near stems
    assert families.rule({"es": "hablar", "it": "parlare", "fr": "parler"}) is None
    assert families.rule({"es": "información", "fr": "information"}) == {
        "es": "ción",
        "fr": "tion",
    }
    assert families.rule({"es": "información", "pt": "informação"}) == {"es": "ción", "pt": "ção"}
    assert families.rule({"es": "información"}) is None


def test_the_set_of_a_plan() -> None:
    def plan(together: list[str], paused: str = "") -> dict[str, Any]:
        languages = [
            {"code": code, "levels": ["a1"], "paused": code == paused}
            for code in ("es", "fr", "it")
        ]
        return {"languages": languages, "together": together}

    assert families.team(plan(["fr", "es"])) == ["es", "fr"]  # in the plan's order
    assert families.team(plan(["es", "fr"], paused="fr")) == []  # one language is no set
    assert families.team(plan(["es", "fr", "it"], paused="it")) == ["es", "fr"]
    assert families.team(plan(["es", "de"])) == []
    assert families.team(plan([])) == []


# ---------------------------------------------------------------- the setting


def test_the_setting_goes_through_a_preview(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, [*SET, "en:a1-a2"], new_per_day=6)
    preview = change(learner, catalog, MONDAY, "together=fr,es")
    assert preview["summary"].endswith(
        "Słowa w kilku językach: inne w każdym języku → te same (hiszpański, francuski)"
    )
    assert any(line.startswith("Prognoza na 28 dni") for line in preview["preview"])
    assert learner.plan()["together"] == ["es", "fr"]
    assert "Słowa w kilku językach: te same (hiszpański, francuski)" in plans.describe(
        learner.plan()
    )
    change(learner, catalog, MONDAY, "together=all")
    assert learner.plan()["together"] == ["es", "fr", "en"]
    # a language that leaves the plan leaves its families
    change(learner, catalog, MONDAY, "lang.en=off")
    assert learner.plan()["together"] == ["es", "fr"]
    change(learner, catalog, MONDAY, "lang.fr=off")
    assert learner.plan()["together"] == []
    for wrong, code in (
        ("together=es", "together_too_few"),
        ("together=es,de", "lang_not_in_plan"),
    ):
        with pytest.raises(VocabError) as refused:
            plans.set_preview(learner, catalog, [wrong], moment(MONDAY))
        assert refused.value.code == code
    rows = plans.history_rows(learner.root)
    assert any(row["set"].get("together") == ["es", "fr"] for row in rows)


def test_two_devices_join_their_changes_of_the_set() -> None:
    first = {
        "ts": "2026-11-16T10:00:00.000000Z",
        "set": {"languages": [{"code": c, "levels": ["a1"]} for c in ("es", "fr", "en")]},
    }
    laptop = {"ts": "2026-11-16T11:00:00.000000Z", "set": {"together": ["es", "fr"]}}
    phone = {"ts": "2026-11-16T11:05:00.000000Z", "set": {"new_per_day": 8}}
    assert all(plans.valid_history_row(row) for row in (first, laptop, phone))
    folded = plans.fold([phone, first, laptop])
    assert folded is not None
    assert folded["together"] == ["es", "fr"] and folded["new_per_day"] == 8
    assert not plans.valid_history_row({**laptop, "set": {"together": "es,fr"}})


# ---------------------------------------------------------------- new words


def test_new_words_come_as_whole_families(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, SET, new_per_day=6, together=["es", "fr"])
    for offset in range(5):
        day = MONDAY + timedelta(days=offset)
        dp = compute(learner, catalog, day)
        by_lang: dict[str, set[str]] = defaultdict(set)
        for card in dp.new:
            by_lang[card[:2]].add(concept(catalog, card))
        assert len(by_lang["es"]) == len(by_lang["fr"]) == 3
        assert by_lang["es"] == by_lang["fr"], day
        learn_day(learner, catalog, day)


def test_families_met_in_one_language_take_turns_with_new_ones(
    tmp_path: Path, catalog: Catalog
) -> None:
    learner = make_learner(tmp_path, SET, new_per_day=6)
    for offset in range(4):
        learn_day(learner, catalog, MONDAY + timedelta(days=offset))
    day = MONDAY + timedelta(days=4)
    change(learner, catalog, day, "together=es,fr")
    dp = compute(learner, catalog, day)
    first: dict[str, dict[str, date]] = defaultdict(dict)
    for card, state in dp.before.cards.items():
        first[concept(catalog, card)][card[:2]] = state.first_day
    waiting = sorted((min(days.values()), name) for name, days in first.items() if len(days) == 1)
    assert waiting
    chosen: dict[str, set[str]] = defaultdict(set)
    for card in dp.new:
        chosen[concept(catalog, card)].add(card[:2])
    completed = [name for name in chosen if name in first]
    fresh = [name for name in chosen if name not in first]
    # the oldest unfinished families come first, each with the language it misses
    assert set(completed) == {name for _, name in waiting[: len(completed)]}
    assert all(chosen[name] | set(first[name]) == {"es", "fr"} for name in completed)
    # and new words do not wait for the end of them: each comes in both languages
    assert completed and fresh and all(chosen[name] == {"es", "fr"} for name in fresh)
    # after enough days every word is met in both languages
    for offset in range(5, 14):
        learn_day(learner, catalog, MONDAY + timedelta(days=offset))
    book = compute(learner, catalog, MONDAY + timedelta(days=14)).before
    met: dict[str, set[str]] = defaultdict(set)
    for card in book.cards:
        met[concept(catalog, card)].add(card[:2])
    assert all(langs == {"es", "fr"} for langs in met.values())


def test_weights_levels_and_words_put_aside_lose_no_place(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ["es:a1-a2:2", "fr:a1"], new_per_day=8, together=["es", "fr"])
    # a French word put aside: its family waits for it no longer
    session.flag(learner, catalog, card_of("fr", 2), moment(MONDAY), skip=True)
    shared = alone = 0
    for offset in range(6):
        day = MONDAY + timedelta(days=offset)
        dp = compute(learner, catalog, day)
        counts = Counter(card[:2] for card in dp.new)
        # the weights do not divide words the languages share; the day keeps its places,
        # except one that a whole family does not fit
        assert 7 <= counts.total() <= 8, (day, counts)
        by_concept: dict[str, set[str]] = defaultdict(set)
        for card in dp.new:
            by_concept[concept(catalog, card)].add(card[:2])
            if card[:2] == "fr":
                entry = catalog.card(card)
                assert entry is not None and entry["level"] == "a1"
        shared += sum(langs == {"es", "fr"} for langs in by_concept.values())
        alone += sum(langs == {"es"} for langs in by_concept.values())
        learn_day(learner, catalog, day)
    # a word of a level only Spanish has, and the one put aside in French, come alone
    assert shared > 10 and alone > 0
    # French completes Spanish families of its own level only, the oldest first
    book = compute(learner, catalog, MONDAY + timedelta(days=6)).before
    french = {concept(catalog, card) for card in book.cards if card[:2] == "fr"}
    spanish = {concept(catalog, card) for card in book.cards if card[:2] == "es"}
    assert french <= spanish
    assert card_of("fr", 2) not in book.cards


def test_a_paused_language_ends_the_set_of_two(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, SET, new_per_day=6, together=["es", "fr"])
    learn_day(learner, catalog, MONDAY)
    change(learner, catalog, MONDAY, "lang.fr=paused")
    dp = compute(learner, catalog, MONDAY + timedelta(days=1))
    assert dp.team == [] and dp.companions == []
    assert all(card[:2] == "es" for card in dp.new) and len(dp.new) == 6


def test_more_words_and_known_words_only_append(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(
        tmp_path, [*SET, "en:a1-a2"], new_per_day=6, together=["es", "fr"], new_words="ask"
    )
    before = compute(learner, catalog, MONDAY).new
    session.add_extra(learner, catalog, MONDAY, count=5)
    after = compute(learner, catalog, MONDAY).new
    # a card once on the list never leaves it; an added place brings a whole family
    assert set(before) <= set(after) and len(before) + 5 <= len(after) <= len(before) + 6
    langs: dict[str, set[str]] = defaultdict(set)
    for card in after:
        if card[:2] != "en":
            langs[concept(catalog, card)].add(card[:2])
    assert all(found == {"es", "fr"} for found in langs.values())
    # a word known before the course brings one more word: its family when the set has it
    learn_day(learner, catalog, MONDAY, stop_after=1)
    final = compute(learner, catalog, MONDAY).new
    assert set(after) <= set(final) and len(after) <= len(final) <= len(after) + 2
    # places the learner adds one at a time never take a card back
    for _ in range(6):
        session.add_extra(learner, catalog, MONDAY, count=1)
        more = compute(learner, catalog, MONDAY).new
        assert set(final) <= set(more)
        final = more
    assert len(final) >= len(after) + 6


def test_a_word_put_aside_changes_no_other_card_of_the_day(
    tmp_path: Path, catalog: Catalog
) -> None:
    learner = make_learner(tmp_path, [*SET, "en:a1-a2"], new_per_day=9, together=["es", "fr"])
    learner_plan = learner.plan()
    assert families.team(learner_plan) == ["es", "fr"]
    before = [item.card for item in compute(learner, catalog, MONDAY).sequence]
    left = list(before)
    assert {card[:2] for card in left} == {"es", "fr", "en"}
    # one after another, every card is put aside, also in the language outside the set: the
    # rest stay as they were
    for turn, card in enumerate(left):
        session.flag(learner, catalog, card, moment(MONDAY, turn), skip=True, day=MONDAY)
        now = [item.card for item in compute(learner, catalog, MONDAY).sequence]
        assert sorted(now) == sorted(set(before) - set(left[: turn + 1]))
        # every family still stands together
        rest = [concept(catalog, c) for c in now if c[:2] != "en"]
        assert len([k for k, _ in groupby(rest)]) == len(set(rest))
    # the next day takes other words, and the ones brought back return
    tomorrow = compute(learner, catalog, MONDAY + timedelta(days=1)).new
    assert len(tomorrow) == 9 and not set(tomorrow) & set(left)
    for turn, card in enumerate(left):
        session.flag(learner, catalog, card, moment(MONDAY, 50 + turn), clear=True, day=MONDAY)
    assert [item.card for item in compute(learner, catalog, MONDAY).sequence] == before
    # a word put aside on Monday, brought back on Tuesday and put aside again keeps its place
    tuesday = MONDAY + timedelta(days=1)
    start = compute(learner, catalog, tuesday).new
    again, out = start[0], start[-1]
    session.flag(learner, catalog, again, moment(MONDAY, 90), skip=True, day=MONDAY)
    assert again not in compute(learner, catalog, tuesday).new
    session.flag(learner, catalog, again, moment(tuesday, 1), clear=True, day=tuesday)
    assert compute(learner, catalog, tuesday).new == start
    session.flag(learner, catalog, again, moment(tuesday, 2), skip=True, day=tuesday)
    assert compute(learner, catalog, tuesday).new == [card for card in start if card != again]
    # a word out of the queue since Monday takes no place when it is reported on Tuesday
    session.flag(learner, catalog, out, moment(MONDAY, 91), skip=True, day=MONDAY)
    without = compute(learner, catalog, tuesday).new
    assert out not in without
    session.flag(learner, catalog, out, moment(tuesday, 3), note="błąd", day=tuesday)
    assert compute(learner, catalog, tuesday).new == without


def test_a_review_put_aside_changes_no_new_word_of_the_day(
    tmp_path: Path, catalog: Catalog
) -> None:
    # other words for two days, then the same ones: families wait to be completed, and the
    # minutes of the day leave room for a part of the new words
    learner = make_learner(tmp_path, SET, new_per_day=9, day_minutes=5)
    for offset in range(5):
        day = MONDAY + timedelta(days=offset)
        if offset == 2:
            change(learner, catalog, day, "together=all")
        learn_day(learner, catalog, day, wrong_every=3)
    day = MONDAY + timedelta(days=5)
    start = compute(learner, catalog, day)
    assert start.paced_reason == "budget" and 0 < len(start.new) < 9
    aside = start.reviews[:4]
    assert len(aside) == 4
    for turn, card in enumerate(aside):
        session.flag(learner, catalog, card, moment(day, turn), skip=True, day=day)
        now = compute(learner, catalog, day)
        # with fewer reviews more new words would fit, and other families would come
        assert (now.new, now.paced_new, now.paced_reason) == (start.new, start.paced_new, "budget")
        assert not set(aside[: turn + 1]) & set(now.reviews)


def test_own_words_come_first_within_their_language(tmp_path: Path, catalog: Catalog) -> None:
    for lead in ("es", "fr"):
        learner = make_learner(tmp_path / lead, SET, new_per_day=6, together=["es", "fr"])
        lines = "\n".join(f"motzz{chr(97 + n)} = własne {n}" for n in range(8))
        preview = own_words.add_preview(
            learner, Catalog(learner=learner.root), lead, lines, moment(MONDAY)
        )
        gate.commit(preview["token"], [learner.path(store.PENDING)], moment(MONDAY), via="token")
        known = Catalog(learner=learner.root)
        own = {str(entry["id"]) for entry in known.own(lead)}
        assert len(own) == 8
        dp = compute(learner, known, MONDAY)
        mine = [card for card in dp.new if split_card(card)[0] in own]
        others = {card[:2] for card in dp.new if split_card(card)[0] not in own}
        # the language's own part of the day goes to them, the rest to the common words
        assert len(mine) == 3 and others == {"es", "fr"}, lead


def test_a_plan_smaller_than_the_set_still_takes_whole_families(
    tmp_path: Path, catalog: Catalog
) -> None:
    learner = make_learner(
        tmp_path, [*SET, "en:a1-a2", "de:a1-a2"], new_per_day=3, together=["es", "fr", "en", "de"]
    )
    seen: set[str] = set()
    for offset in range(4):
        day = MONDAY + timedelta(days=offset)
        dp = compute(learner, catalog, day)
        assert len(dp.new) == 4 and len({concept(catalog, card) for card in dp.new}) == 1
        assert not seen & set(dp.new)
        seen |= set(dp.new)
        learn_day(learner, catalog, day)


# ---------------------------------------------------------------- the same words from the start


def test_a_new_plan_of_several_languages_learns_the_same_words(
    tmp_path: Path, catalog: Catalog
) -> None:
    def started(name: str, languages: list[str], *settings: str) -> tuple[store.Learner, Any]:
        root = tmp_path / name
        now = moment(MONDAY)
        place = root / store.PENDING
        made = plans.init_preview(
            root, languages, 6, catalog, now, assignments=list(settings), pending=place
        )
        gate.commit(made["token"], [place], now, via="token")
        return store.Learner(root), made

    same, preview = started("same", SET)
    assert same.plan()["together"] == ["es", "fr"]
    assert "Te same słowa we wszystkich językach" in preview["overview"][2]
    assert "dziennie 3" in preview["overview"][2]
    other, preview = started("other", SET, "together=none")
    assert other.plan()["together"] == []
    assert preview["overview"][2] == "Inne słowa w każdym języku"
    # languages without a common level have no common words, and the preview says so
    apart, preview = started("apart", ["es:a1", "fr:a2"])
    assert apart.plan()["together"] == ["es", "fr"]
    assert "nie mają wspólnych słów" in preview["overview"][2]
    dp = compute(apart, catalog, MONDAY)
    assert Counter(card[:2] for card in dp.new) == {"es": 3, "fr": 3}
    one, preview = started("one", ["es:a1"])
    assert one.plan()["together"] == []
    assert not any("we wszystkich językach" in line for line in preview["overview"])

    # a language that joins one language, or a plan of common words, learns them too
    change(one, catalog, MONDAY, "lang.fr=a1")
    assert one.plan()["together"] == ["es", "fr"]
    change(one, catalog, MONDAY, "lang.en=a1")
    assert one.plan()["together"] == ["es", "fr", "en"]
    # the learner's own choice wins
    change(other, catalog, MONDAY, "lang.en=a1")
    assert other.plan()["together"] == []
    change(same, catalog, MONDAY, "lang.en=a1", "together=es,fr")
    assert same.plan()["together"] == ["es", "fr"]


# ---------------------------------------------------------------- the order of the day


def blocks_of(dp: Any, catalog: Catalog) -> list[list[str]]:
    """The runs of cards of one family in the set's languages, in the day's order."""
    out: list[list[str]] = []
    for item in dp.sequence:
        if item.lang not in dp.team or item.phase == "drill":
            continue
        key = families.key_of(item.card, item.entry)
        if out and families.key_of(out[-1][-1], catalog.card(out[-1][-1])) == key:
            out[-1].append(item.card)
        else:
            out.append([item.card])
    return out


def test_a_family_stands_as_one_block_and_its_first_language_turns(
    tmp_path: Path, catalog: Catalog
) -> None:
    learner = make_learner(tmp_path, [*SET, "en:a1-a2"], new_per_day=9, together=["es", "fr"])
    leaders: Counter[str] = Counter()
    for offset in range(10):
        day = MONDAY + timedelta(days=offset)
        dp = compute(learner, catalog, day)
        runs = blocks_of(dp, catalog)
        keys = [families.key_of(run[0], catalog.card(run[0])) for run in runs]
        # every family of the set appears once, as one block
        assert len(keys) == len(set(keys)), day
        for run in runs:
            if len(run) > 1:
                leaders[run[0][:2]] += 1
        learn_day(learner, catalog, day, wrong_every=6)
    assert leaders["es"] > 0 and leaders["fr"] > 0


def test_a_language_outside_the_set_keeps_its_gap(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, [*SET, "en:a1-a2"], new_per_day=9, together=["es", "fr"])
    for offset in range(12):
        learn_day(learner, catalog, MONDAY + timedelta(days=offset))
    book = compute(learner, catalog, MONDAY + timedelta(days=12)).before
    first: dict[str, dict[str, date]] = defaultdict(dict)
    for card, state in book.cards.items():
        first[concept(catalog, card)][card[:2]] = state.first_day
    checked = 0
    for days in first.values():
        if "en" in days:
            for code in ("es", "fr"):
                if code in days:
                    assert abs((days["en"] - days[code]).days) >= 3, days
                    checked += 1
        if "es" in days and "fr" in days:
            assert days["es"] == days["fr"]
    assert checked > 0


# ---------------------------------------------------------------- reviews by families


def test_a_due_card_brings_its_family_from_half_its_interval(
    tmp_path: Path, catalog: Catalog
) -> None:
    learner = make_learner(tmp_path, SET, new_per_day=6, together=["es", "fr"])
    joined = 0
    for offset in range(24):
        day = MONDAY + timedelta(days=offset)
        dp = compute(learner, catalog, day)
        anchors = {families.key_of(c, catalog.card(c)) for c in dp.reviews}
        for card, state in dp.before.cards.items():
            due = state.due(dp.scheduler_for(state.lang))
            elapsed = (day - state.last_day).days
            key = families.key_of(card, catalog.card(card))
            eligible = (
                key in anchors
                and card not in dp.reviews
                and due > day
                and elapsed >= 1
                and 2 * elapsed >= (due - state.last_day).days
            )
            assert (card in dp.companions) == eligible, (day, card)
        joined += len(dp.companions)
        ahead = {item.card for item in dp.sequence if item.phase == "ahead"}
        assert set(dp.companions) <= ahead
        learn_day(learner, catalog, day, wrong_every=5)
    assert joined > 0
    rows = learner.rows()[0]
    companions = [row for row in rows if row.get("ahead")]
    assert companions and all(row["kind"] == "review" for row in companions)
    # no card is reviewed twice on one day
    reviews = Counter((row["day"], row["card"]) for row in rows if row["kind"] == "review")
    assert max(reviews.values()) == 1


def test_the_limit_a_day_off_and_a_break_keep_the_order(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, SET, new_per_day=8, together=["es", "fr"], days_off=["sun"])
    for offset in range(9):
        learn_day(learner, catalog, MONDAY + timedelta(days=offset))
    sunday = MONDAY + timedelta(days=13)
    assert compute(learner, catalog, sunday).companions == []
    day = MONDAY + timedelta(days=9)
    dp = compute(learner, catalog, day)
    planned = [item.card for item in dp.sequence]
    learn_day(learner, catalog, day, stop_after=3)
    rest = [item.card for item in compute(learner, catalog, day).sequence if item.phase != "drill"]
    assert rest == [card for card in planned[3:] if card in rest]
    change(learner, catalog, day, "review_limit=10")
    limited = compute(learner, catalog, day + timedelta(days=1))
    assert len(limited.reviews) <= 10  # the companions come on top of the limit


# ---------------------------------------------------------------- the first answer


def test_the_second_card_of_a_family_is_learned_not_known(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, SET, new_per_day=6, together=["es", "fr"], new_words="ask")
    dp = compute(learner, catalog, MONDAY)
    first, second = dp.sequence[0], dp.sequence[1]
    assert families.key_of(first.card, first.entry) == families.key_of(second.card, second.entry)
    one = session.answer(
        learner, catalog, MONDAY, moment(MONDAY, 1), first.card, correct(catalog, first.card)
    )
    assert one["grade"] == "known"
    two = session.answer(
        learner, catalog, MONDAY, moment(MONDAY, 2), second.card, correct(catalog, second.card)
    )
    assert two["grade"] == "know"
    # "known" adds a word to the day, so its whole family; the neighbour's word adds none
    assert len(compute(learner, catalog, MONDAY).new) == len(dp.new) + 2


# ---------------------------------------------------------------- answers stay back


def test_no_question_and_no_table_answers_a_waiting_card(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(
        tmp_path, SET, new_per_day=10, together=["es", "fr"], new_words="ask", batch=3
    )
    tables = 0
    kinds: Counter[str] = Counter()
    for offset in range(6):
        day = MONDAY + timedelta(days=offset)
        second = 0
        while True:
            shown = session.next_items(learner, catalog, day, count=3)
            if not shown["items"]:
                break
            for item in shown["items"]:
                assert "word" not in item
            item = shown["items"][0]
            second += 1
            given = correct(catalog, item["card"]) if second % 4 else "xyz"
            result = session.answer(learner, catalog, day, moment(day, second), item["card"], given)
            # the answered card's own word is in the result anyway, also when it waits in
            # the drill; the table may not show the answer of any other waiting card
            left = {i.card for i in compute(learner, catalog, day).sequence} - {item["card"]}
            hidden = families.hidden_forms(left, catalog)
            for row in (result.get("family") or {}).get("rows", []):
                tables += 1
                if "word" in row:
                    kinds["word"] += 1
                    assert row["card"] not in left
                    assert row["word"].casefold() not in hidden, (row, item)
                elif row.get("waiting"):
                    # the row's own card still waits today
                    kinds["waiting"] += 1
                    assert row["card"] in left, (row, item)
                else:
                    # the row's card does not wait, but its word answers a card that does
                    kinds["hidden"] += 1
                    assert row == {"lang": row["lang"], "card": row["card"], "hidden": True}
                    assert row["card"] not in left, (row, item)
                    other = catalog.card(row["card"])
                    assert other is not None
                    assert normalize(str(other["display"])).casefold() in hidden, (row, item)
    assert tables > 20
    assert kinds["word"] and kinds["waiting"], kinds


def test_the_answer_on_screen_brings_the_words_asked_before(
    tmp_path: Path, catalog: Catalog
) -> None:
    learner = make_learner(tmp_path, [*SET, "en:a1-a2"], new_per_day=9, together=["es", "fr", "en"])
    shown = 0
    for offset in range(4):
        day = MONDAY + timedelta(days=offset)
        second = 0
        while True:
            dp = compute(learner, catalog, day)
            if not dp.sequence:
                break
            item = dp.sequence[0]
            second += 1
            answer = session.reveal(catalog, item.card, learner, day)
            waiting = {i.card for i in dp.sequence} - {item.card}
            hidden = families.hidden_forms(waiting, catalog)
            family = answer.get("family")
            for row in (family or {}).get("rows", []):
                # only words of this concept the session does not ask any more
                assert concept(catalog, row["card"]) == concept(catalog, item.card)
                if "word" in row:
                    shown += 1
                    assert row["card"] not in waiting
                    assert normalize(row["word"]).casefold() not in hidden
            # a table without a word tells nothing, so it does not come at all
            assert family is None or any("word" in row for row in family["rows"])
            if item.phase == "new" and day == MONDAY:
                asked = {
                    c for c in dp.today.seen if concept(catalog, c) == concept(catalog, item.card)
                }
                assert bool(family) == bool(asked - waiting)
            grade = (
                "dont_know" if second % 4 == 0 and item.phase != "drill" else answer["grades"][0]
            )
            session.self_grade(
                learner, catalog, day, moment(day, second), item.card, grade, seen=True
            )
    assert shown > 20


def test_the_table_names_the_rule_of_endings(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, SET, new_per_day=0, together=["es", "fr"])
    entry = catalog.card(card_of("es", 31))  # grande; French grand
    assert entry is not None
    table = families.table(
        learner.plan(),
        card_of("es", 31),
        entry,
        catalog,
        lambda card: card == card_of("fr", 31),
        set(),
        set(),
    )
    assert table is not None
    assert table["rows"] == [
        {"lang": "fr", "card": card_of("fr", 31), "word": "grand", "parts": [["grand", True]]}
    ]
    assert table["word_parts"] == [["grand", True], ["e", False]]
    waiting = families.table(
        learner.plan(),
        card_of("es", 31),
        entry,
        catalog,
        lambda card: True,
        {card_of("fr", 31)},
        set(),
    )
    assert waiting == {"rows": [{"lang": "fr", "card": card_of("fr", 31), "waiting": True}]}
    # a card answered before whose word answers another card waiting today
    hidden = families.table(
        learner.plan(),
        card_of("es", 31),
        entry,
        catalog,
        lambda card: True,
        set(),
        {"grand"},
    )
    assert hidden == {"rows": [{"lang": "fr", "card": card_of("fr", 31), "hidden": True}]}
    # a card that waits itself says so, also when its word answers another waiting card
    both = families.table(
        learner.plan(),
        card_of("es", 31),
        entry,
        catalog,
        lambda card: True,
        {card_of("fr", 31)},
        {"grand"},
    )
    assert both == waiting
    # the terminal, the card in the chat and the session page tell the two rows apart
    assert families.held_back(waiting["rows"][0]) == assets.text("family.waiting")
    assert families.held_back(hidden["rows"][0]) == assets.text("family.hidden")
    assert families.held_back(table["rows"][0]) is None
    assert assets.text("family.waiting") != assets.text("family.hidden")


# ---------------------------------------------------------------- measurement and forecast


def test_status_measures_learning_by_families(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, SET, new_per_day=6, together=["es", "fr"])
    for offset in range(14):
        learn_day(learner, catalog, MONDAY + timedelta(days=offset), wrong_every=4)
    day = MONDAY + timedelta(days=13)
    report = progress.status(learner, catalog, day)["families"]
    rows = learner.rows()[0]
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row["kind"] == "review":
            groups[(row["day"], concept(catalog, row["card"]) + split_card(row["card"])[1])].append(
                row
            )
    blocks = [sorted(g, key=lambda r: r["ts"]) for g in groups.values() if len(g) >= 2]
    first = [b[0]["grade"] != "dont_know" for b in blocks]
    following = [r["grade"] != "dont_know" for b in blocks for r in b[1:]]
    assert report["together"] == ["es", "fr"]
    assert report["blocks_30"] == len(blocks) > 0
    assert report["first_recall_30"] == round(sum(first) / len(first), 3)
    assert report["following_recall_30"] == round(sum(following) / len(following), 3)
    assert report["mixups_per_100"] == 0.0


@pytest.mark.parametrize("together", [[], ["es", "fr"]])
def test_the_forecast_of_the_first_day_is_the_day(
    tmp_path: Path, catalog: Catalog, together: list[str]
) -> None:
    learner = make_learner(tmp_path, SET, new_per_day=6, together=together)
    for offset in range(10):
        learn_day(learner, catalog, MONDAY + timedelta(days=offset), wrong_every=5)
    day = MONDAY + timedelta(days=10)
    dp = compute(learner, catalog, day)
    phases = Counter(item.phase for item in dp.sequence)
    first = progress.forecast(learner, catalog, day, 7)["days"][0]
    assert first["reviews"] == phases["review"] + phases["ahead"]
    assert first["new"] == phases["new"]
    if together:
        assert phases["ahead"] == len(dp.companions)


def test_the_preview_shows_the_load_before_and_after(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, SET, new_per_day=6)
    for offset in range(8):
        learn_day(learner, catalog, MONDAY + timedelta(days=offset))
    day = MONDAY + timedelta(days=8)
    preview = plans.set_preview(learner, catalog, ["together=es,fr"], moment(day))
    old = learner.plan()
    new = {**old, "together": ["es", "fr"]}
    before = progress.forecast(learner, catalog, day, 28, plan=old)
    after = progress.forecast(learner, catalog, day, 28, plan=new)
    line = next(line for line in preview["preview"] if line.startswith("Prognoza"))

    def written(number: float) -> str:
        return str(number).replace(".", ",")  # a Polish text writes a comma

    assert f"obecnie {written(before['average_reviews'])} powtórek" in line
    assert f"po zmianie {written(after['average_reviews'])} powtórek" in line
    assert after["joined_share"] > 0
