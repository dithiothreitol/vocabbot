"""What a session saves and what it does not: repeated calls, another right word, regrades."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import correct, make_learner, moment

from vocabbot import gate, plans, progress, quiz, session, store, words
from vocabbot.courses import Catalog
from vocabbot.errors import VocabError
from vocabbot.queue import compute

MONDAY = date(2026, 11, 16)
SPEAK = "en-c90024#p"  # speak = mówić


def with_own_words(learner: store.Learner, lang: str, text: str) -> Catalog:
    """The courses with words the learner added, approved as in a session."""
    preview = words.add_preview(learner, Catalog(learner=learner.root), lang, text, moment(MONDAY))
    gate.commit(preview["token"], [learner.path(store.PENDING)], moment(MONDAY, 1), via="token")
    return Catalog(learner=learner.root)


# ---------------------------------------------------------------- another right word


def test_another_right_word_is_asked_again_and_saves_nothing(tmp_path: Path) -> None:
    learner = make_learner(tmp_path, ["en:a1-a2"], new_per_day=60)
    catalog = with_own_words(learner, "en", "talk [verb] = mówić, rozmawiać")
    assert SPEAK in compute(learner, catalog, MONDAY).new
    again = session.answer(learner, catalog, MONDAY, moment(MONDAY, 2), SPEAK, "talk")
    assert again["again"] is True and "grade" not in again
    assert (again["other_word"], again["letter"], again["letters"]) == ("talk", "s", 5)
    assert "mówić" in again["message"] and "speak" not in json.dumps(again, ensure_ascii=False)
    assert again["question"]["meaning"] == "mówić" and again["left"]["new"] == 60
    assert learner.rows()[0] == []
    # the word itself is then graded as at a first answer
    result = session.answer(learner, catalog, MONDAY, moment(MONDAY, 3), SPEAK, "speak")
    assert (result["kind"], result["grade"]) == ("learn", "know")
    assert len(learner.rows()[0]) == 1


def test_a_level_test_counts_another_right_word(tmp_path: Path) -> None:
    learner = make_learner(tmp_path, ["en:a1-a2"])
    catalog = with_own_words(learner, "en", "talk [verb] = mówić, rozmawiać")
    checked = quiz.check(catalog, [{"card": SPEAK, "answer": "talk"}])
    assert checked["results"][0]["grade"] == "know"
    assert checked["results"][0]["errors"] == ["synonym"]
    assert quiz.check(catalog, [{"card": SPEAK, "answer": "say"}])["results"][0]["grade"] == (
        "dont_know"
    )


# ---------------------------------------------------------------- a call that comes twice


def test_a_repeated_answer_is_saved_once(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"], new_per_day=3)
    items = session.next_items(learner, catalog, MONDAY, count=3)["items"]
    assert [item["turn"] for item in items] == [0, 0, 0]
    right, wrong = items[0]["card"], items[1]["card"]

    for turn in (0, None):
        first = session.answer(
            learner, catalog, MONDAY, moment(MONDAY, 1), right, correct(catalog, right), turn=turn
        )
        again = session.answer(
            learner, catalog, MONDAY, moment(MONDAY, 2), right, correct(catalog, right), turn=turn
        )
        assert again["repeated"] is True and again["message"]
        for key in ("kind", "grade", "auto", "next_due", "interval_days", "back", "counter"):
            assert again[key] == first[key]
    assert len(learner.rows()[0]) == 1

    # a missed word waits in the drill: the same call again is still the first question
    missed = session.answer(learner, catalog, MONDAY, moment(MONDAY, 3), wrong, "xxx", turn=0)
    assert missed["grade"] == "dont_know" and "repeated" not in missed
    for turn in (0, None):
        again = session.answer(learner, catalog, MONDAY, moment(MONDAY, 4), wrong, "xxx", turn=turn)
        assert again["repeated"] is True and again["left"] == missed["left"]
    assert len(learner.rows()[0]) == 2
    drill = [
        item
        for item in session.next_items(learner, catalog, MONDAY, count=9)["items"]
        if item["phase"] == "drill"
    ]
    assert [(item["card"], item["turn"]) for item in drill] == [(wrong, 1)]
    # the same wrong text at the next question of the card is a new answer
    session.answer(learner, catalog, MONDAY, moment(MONDAY, 5), wrong, "xxx", turn=1)
    assert [row["kind"] for row in learner.rows()[0]] == ["learn", "learn", "drill"]
    # another text with an old number is an answer of the drill, so the card can leave it
    done = session.answer(
        learner, catalog, MONDAY, moment(MONDAY, 6), wrong, correct(catalog, wrong), turn=0
    )
    assert (done["kind"], done["grade"], done["left"]["drill"]) == ("drill", "know", 0)


def test_a_repeated_own_grade_is_saved_once(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(
        tmp_path, ["de:a1-a2"], new_per_day=3, new_words="ask", answer_mode="self"
    )
    known, missed = compute(learner, catalog, MONDAY).new[:2]
    session.reveal(catalog, known, learner, MONDAY)
    for card, grade, saved in ((known, "know", "known"), (missed, "dont_know", "dont_know")):
        for turn in (0, 0, None):
            result = session.self_grade(
                learner, catalog, MONDAY, moment(MONDAY, 1), card, grade, turn=turn
            )
            assert result["grade"] == saved
        assert result["repeated"] is True
    assert [row["grade"] for row in learner.rows()[0]] == ["known", "dont_know"]
    shown = session.reveal(catalog, missed, learner, MONDAY)
    assert shown["turn"] == 1
    for _ in range(2):
        session.self_grade(learner, catalog, MONDAY, moment(MONDAY, 2), missed, "know", turn=1)
    assert [row["kind"] for row in learner.rows()[0]] == ["learn", "learn", "drill"]


def test_a_card_answered_on_another_device_is_not_answered_twice(
    tmp_path: Path, catalog: Catalog
) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"], new_per_day=3)
    card = compute(learner, catalog, MONDAY).new[0]
    other = store.Learner(learner.root)
    session.answer(other, catalog, MONDAY, moment(MONDAY, 1), card, correct(catalog, card), turn=0)
    # the first device still shows the question, and its answer comes later
    late = session.answer(learner, catalog, MONDAY, moment(MONDAY, 2), card, "xxx", turn=0)
    assert late["repeated"] is True and late["grade"] == "know"
    assert late["given"] == correct(catalog, card)
    assert len(learner.rows()[0]) == 1


# ---------------------------------------------------------------- young words are typed


def _reviews(learner: store.Learner, card: str, days: list[int], *, grade: str = "know") -> None:
    """Rows of earlier days for one card, as the learner's own grades."""
    for index, before in enumerate(days):
        day = MONDAY - timedelta(days=before)
        row = {
            "ts": store.iso(moment(day)),
            "day": day.isoformat(),
            "card": card,
            "lang": card[:2],
            "kind": "learn" if index == 0 else "review",
            "grade": grade,
        }
        learner.append_review(row)


def test_a_new_or_young_word_is_typed_and_a_settled_one_may_be_shown(
    tmp_path: Path, catalog: Catalog
) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"], new_per_day=1, typed_until=21)
    young, settled = "de-c90001#p", "de-c90002#p"
    _reviews(learner, settled, [190, 187, 177, 145])
    _reviews(learner, young, [6])
    items = {i["card"]: i for i in session.next_items(learner, catalog, MONDAY)["items"]}
    new = compute(learner, catalog, MONDAY).new[0]
    assert set(items) == {young, settled, new}
    assert items[settled]["reveal"] is True
    assert "reveal" not in items[young] and "reveal" not in items[new]
    for card in (young, new):
        with pytest.raises(VocabError) as refused:
            session.reveal(catalog, card, learner, MONDAY)
        assert refused.value.code == "type_young"
        for grade in ("know", "almost"):
            with pytest.raises(VocabError) as refused:
                session.self_grade(learner, catalog, MONDAY, moment(MONDAY), card, grade, seen=True)
            assert refused.value.code == "type_young"
    # the settled word: shown, graded by the learner, and typed once it was forgotten
    shown = session.reveal(catalog, settled, learner, MONDAY)
    assert shown["word"]["word"] == correct(catalog, settled)
    session.self_grade(learner, catalog, MONDAY, moment(MONDAY, 1), settled, "dont_know")
    drill = session.next_items(learner, catalog, MONDAY, stage="drill")["items"][0]
    assert drill["card"] == settled and "reveal" not in drill
    # "nie wiem" and "znałem to" are no recall of a shown answer
    lost = session.self_grade(learner, catalog, MONDAY, moment(MONDAY, 2), young, "dont_know")
    assert (lost["kind"], lost["grade"]) == ("review", "dont_know")
    known = session.self_grade(learner, catalog, MONDAY, moment(MONDAY, 3), new, "known")
    assert known["grade"] == "known"


def test_the_plans_other_ways_of_answering_ignore_the_age_of_a_word(
    tmp_path: Path, catalog: Catalog
) -> None:
    typing = make_learner(tmp_path / "type", ["de:a1-a2"], new_per_day=1, answer_mode="type")
    card = compute(typing, catalog, MONDAY).new[0]
    assert "reveal" not in session.next_items(typing, catalog, MONDAY)["items"][0]
    with pytest.raises(VocabError) as refused:
        session.reveal(catalog, card, typing, MONDAY)
    assert refused.value.code == "reveal_production"
    with pytest.raises(VocabError) as refused:
        session.self_grade(typing, catalog, MONDAY, moment(MONDAY), card, "dont_know")
    assert refused.value.code == "production_needs_answer"
    free = make_learner(tmp_path / "free", ["de:a1-a2"], new_per_day=1, typed_until=0)
    assert session.next_items(free, catalog, MONDAY)["items"][0]["reveal"] is True
    assert session.reveal(catalog, card, free, MONDAY)["grades"]


def test_a_plan_without_the_setting_shows_every_answer(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"], new_per_day=1)
    plan = json.loads(learner.path(store.PLAN).read_text(encoding="utf-8"))
    del plan["typed_until"]  # a plan saved by an earlier version
    store.write_text(learner.path(store.PLAN), store.dump_json(plan))
    older = store.Learner(learner.root)
    # the learner chooses "wiem", "prawie" or "nie wiem"; typing is an option
    assert older.plan()["typed_until"] == 0 and older.plan()["answer_mode"] == "self"
    assert session.next_items(older, catalog, MONDAY)["items"][0]["reveal"] is True


# ---------------------------------------------------------------- a word in both directions


def test_the_second_direction_of_a_learned_word_is_not_known_before(
    tmp_path: Path, catalog: Catalog
) -> None:
    learner = make_learner(
        tmp_path,
        ["de:a1-a2"],
        new_per_day=2,
        new_words="ask",
        directions=["produce", "recognize"],
    )
    first, second = compute(learner, catalog, MONDAY).new
    assert first.endswith("#p") and second.endswith("#p")
    session.answer(learner, catalog, MONDAY, moment(MONDAY), first, "")
    session.answer(learner, catalog, MONDAY, moment(MONDAY, 1), second, correct(catalog, second))
    # the other card of a word comes on another day than its first one
    assert not any(card.endswith("#r") for card in compute(learner, catalog, MONDAY).new)
    tuesday = MONDAY + timedelta(days=1)
    learned, known = (card.replace("#p", "#r") for card in (first, second))
    # they take turns with new words, one place each
    new = compute(learner, catalog, tuesday).new
    assert new[1] == learned and new[0].endswith("#p") and new[0] not in (first, second)
    assert compute(learner, catalog, tuesday, plan={**learner.plan(), "new_per_day": 4}).new[
        1::2
    ] == [learned, known]
    session.add_extra(learner, catalog, tuesday, 2)
    grades = {}
    for card in (learned, known):
        shown = session.reveal(catalog, card, learner, tuesday)
        result = session.self_grade(learner, catalog, tuesday, moment(tuesday), card, "know")
        grades[card] = (shown["grades"][0], result["grade"])
    # the word learned on Monday is recalled; the one known before the course stays known
    assert grades == {learned: ("know", "know"), known: ("known", "known")}


def test_the_preview_of_a_new_direction_counts_the_cards_of_learned_words(
    tmp_path: Path, catalog: Catalog
) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2", "es:a1"], new_per_day=2)
    for number in range(1, 6):
        _reviews(learner, f"de-c{90000 + number}#p", [3])
    both = ["directions=produce,recognize"]
    lines = plans.set_preview(learner, catalog, both, moment(MONDAY))["preview"]
    assert lines[0] == "Kierunki kart: podaj słowo → podaj słowo, podaj znaczenie"
    assert "już poznajesz: 5." in lines[1] and "najwyżej połowę" in lines[1]
    assert lines[2].startswith("Prognoza na ")
    paused = plans.set_preview(learner, catalog, [*both, "lang.de=paused"], moment(MONDAY))
    assert not any("już poznajesz" in line for line in paused["preview"])


# ---------------------------------------------------------------- changing a grade


def test_a_new_word_offers_known_before_and_the_grade_can_be_changed(
    tmp_path: Path, catalog: Catalog
) -> None:
    learner = make_learner(
        tmp_path, ["de:a1-a2"], new_per_day=3, new_words="ask", answer_mode="self"
    )
    card = compute(learner, catalog, MONDAY).new[0]
    shown = session.reveal(catalog, card, learner, MONDAY)
    assert shown["grades"] == ["known", "almost", "dont_know"]
    result = session.self_grade(learner, catalog, MONDAY, moment(MONDAY, 1), card, "known")
    assert result["grade_pl"] == "znane wcześniej" and result["interval_days"] > 3
    assert len(compute(learner, catalog, MONDAY).new) == 4

    # chosen by mistake: the word goes back among the learned ones, with their date
    changed = session.regrade(learner, catalog, MONDAY, moment(MONDAY, 2), card, "dont_know")
    assert (changed["was"], changed["kind"], changed["drill"]) == ("known", "learn", True)
    assert changed["back"] == "wróci dziś w utrwalaniu"
    dp = compute(learner, catalog, MONDAY)
    assert dp.drill == [card] and len(dp.new) == 3
    assert not dp.book.cards[card].known
    done = session.answer(learner, catalog, MONDAY, moment(MONDAY, 3), card, correct(catalog, card))
    assert done["first"] == {"kind": "learn", "grade": "dont_know", "grade_pl": "nie wiem"}
    assert done["next_due"] == (MONDAY + timedelta(days=1)).isoformat()


def test_the_days_first_grade_can_be_changed_after_the_drill(
    tmp_path: Path, catalog: Catalog
) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"], new_per_day=1)
    card = compute(learner, catalog, MONDAY).new[0]
    session.answer(learner, catalog, MONDAY, moment(MONDAY, 1), card, correct(catalog, card))
    day = (
        compute(learner, catalog, MONDAY)
        .book.cards[card]
        .due(compute(learner, catalog, MONDAY).scheduler)
    )
    missed = session.answer(learner, catalog, day, moment(day, 1), card, "", turn=0)
    assert (missed["kind"], missed["grade"]) == ("review", "dont_know")
    session.answer(learner, catalog, day, moment(day, 2), card, correct(catalog, card), turn=1)

    # the last answer has the grade already, and the error names the day's first one
    with pytest.raises(VocabError) as error:
        session.regrade(learner, catalog, day, moment(day, 3), card, "know")
    assert error.value.code == "same_grade_drill"
    assert error.value.params["first"] == "dont_know" and "nie wiem" in str(error.value)
    changed = session.regrade(learner, catalog, day, moment(day, 3), card, "know", first=True)
    assert (changed["kind"], changed["was"], changed["drill"]) == ("review", "dont_know", False)
    assert changed["next_due"] > missed["next_due"] and changed["back"].startswith("wróci za")
    state = compute(learner, catalog, day).book.cards[card]
    assert state.lapses == 0
    # the log keeps every row: the answers as they were and one row of the change
    assert [row["kind"] for row in learner.rows()[0]] == ["learn", "review", "drill", "regrade"]
    with pytest.raises(VocabError) as error:
        session.regrade(learner, catalog, day, moment(day, 4), card, "know", first=True)
    assert error.value.code == "same_grade"
    report = progress.status(learner, catalog, day)["languages"]["de"]
    assert report["retention_30"] == 1.0


# ---------------------------------------------------------------- the learner's own words


def test_an_own_word_keeps_the_meaning_the_learner_gave(tmp_path: Path) -> None:
    learner = make_learner(tmp_path, ["en:a1-a2"], new_per_day=2)
    plain = Catalog(learner=learner.root)
    # "book" is in the course as "książka": another meaning is a word of its own
    preview = words.add_preview(
        learner, plain, "en", "book [verb] = rezerwować\nhouse = dom", moment(MONDAY)
    )
    assert preview["moved"] == ["en-c90001"] and len(preview["added"]) == 1
    assert any("ma już znaczenie „książka”" in line for line in preview["preview"])
    gate.commit(preview["token"], [learner.path(store.PENDING)], moment(MONDAY, 1), via="token")
    own = Catalog(learner=learner.root).own("en")
    assert [(entry["display"], entry["gloss"]["pl"]) for entry in own] == [("book", "rezerwować")]


def test_an_own_word_comes_without_invisible_signs(tmp_path: Path) -> None:
    learner = make_learner(tmp_path, ["en:a1-a2"], new_per_day=2)
    text = "\ufefflea\u00adding\u200b = wiodący\n" + json.dumps(
        {"display": "bench\u200b", "gloss": {"pl": "ławka\u00ad"}, "accept": ["park\u2060 bench"]}
    )
    catalog = with_own_words(learner, "en", text)
    first, second = catalog.own("en")
    assert (first["display"], first["gloss"]["pl"]) == ("leading", "wiodący")
    assert (second["display"], second["gloss"]["pl"]) == ("bench", "ławka")
    assert second["accept"] == ["park bench"]


def test_the_preview_of_an_own_word_shows_every_field(tmp_path: Path) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"], new_per_day=2)
    plain = Catalog(learner=learner.root)
    entry = {
        "display": "die Bank",
        "pos": "noun",
        "gender": "f",
        "gloss": {"pl": "ławka"},
        "hint": "w parku",
        "accept": ["die Sitzbank"],
        "forms": {"plural": "die Bänke"},
        "example": {"text": "Die Bank ist frei.", "gap": "Die Bank", "pl": "Ławka jest wolna."},
    }
    preview = words.add_preview(
        learner, plain, "de", json.dumps(entry, ensure_ascii=False), moment(MONDAY)
    )
    line = preview["preview"][0]
    for part in ("w parku", "die Sitzbank", "die Bänke", "Die Bank ist frei."):
        assert part in line
    with pytest.raises(VocabError) as error:
        words.add_preview(learner, plain, "de", f"der {'x' * 300} = coś", moment(MONDAY))
    assert error.value.code == "words_invalid"


# ---------------------------------------------------------------- answers held back today


def test_no_result_names_a_word_the_session_still_asks_for(
    tmp_path: Path, catalog: Catalog
) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"], new_per_day=3, leech_lapses=2)
    card = compute(learner, catalog, MONDAY).new[0]
    entry = catalog.card(card)
    assert entry is not None
    word, meaning = str(entry["display"]), str(entry["gloss"]["pl"])

    def held(result: object) -> bool:
        return str(entry["lemma"]) not in json.dumps(result, ensure_ascii=False)

    # the level test, the search and the note about a learner's own word
    hidden = session.hidden_today(learner, catalog, MONDAY)
    checked = quiz.check(catalog, [{"card": card, "answer": ""}], hidden=hidden.holds)
    assert checked["results"][0]["waiting_today"] is True and held(checked)
    assert held(session.lookup(learner, catalog, MONDAY, "de", meaning))
    own = words.add_preview(
        learner,
        Catalog(learner=learner.root),
        "de",
        f"der Testwort [{entry['pos']}] = {meaning}",
        moment(MONDAY),
        MONDAY,
    )
    assert "czeka dziś w sesji" in own["same_meaning"][0] and held(own)
    # the recognition card of the same word, which the plan does not have
    with pytest.raises(VocabError) as error:
        session.reveal(catalog, card.replace("#p", "#r"), learner, MONDAY)
    assert error.value.code == "reveal_not_waiting"

    # a hard word in the progress: named only after today's question
    day = MONDAY
    for step in range(3):
        session.answer(learner, catalog, day, moment(day, 1), card, "")
        session.answer(learner, catalog, day, moment(day, 2), card, word, turn=1)
        day += timedelta(days=1 + step)
    session.answer(learner, catalog, day, moment(day, 1), card, "")
    leech = progress.status(learner, catalog, day)["languages"]["de"]["leeches"][0]
    assert leech["waiting_today"] is True and "word" not in leech and leech["meaning"] == meaning
    session.answer(learner, catalog, day, moment(day, 2), card, word, turn=1)
    leech = progress.status(learner, catalog, day)["languages"]["de"]["leeches"][0]
    assert leech["word"] == word and leech["waiting_today"] is False


# ---------------------------------------------------------------- hard words, a move west


def test_a_word_forgotten_many_times_asks_for_a_note(tmp_path: Path, catalog: Catalog) -> None:
    learner = make_learner(tmp_path, ["de:a1"], new_per_day=1, leech_lapses=2)
    card = compute(learner, catalog, MONDAY).new[0]
    word = correct(catalog, card)
    session.answer(learner, catalog, MONDAY, moment(MONDAY), card, word)
    seen = []
    day = MONDAY
    for _ in range(3):
        plan = compute(learner, catalog, day)
        day = plan.book.cards[card].due(plan.scheduler_for("de"))
        forgotten = session.answer(learner, catalog, day, moment(day), card, "")
        seen.append(forgotten.get("hard"))
        # the drill of the same day is no review, so it counts nothing
        drilled = session.answer(learner, catalog, day, moment(day, 5), card, "", turn=1)
        assert "hard" not in drilled
        session.answer(learner, catalog, day, moment(day, 9), card, word)
        if len(seen) == 2:
            session.save_note(learner, catalog, card, moment(day, 12), "skojarzenie")
    assert seen[0] is None
    assert seen[1]["lapses"] == 2 and "Zapisz w notatce" in seen[1]["text"]
    assert seen[2]["lapses"] == 3 and "Zmień notatkę" in seen[2]["text"]


def test_a_move_to_the_west_keeps_the_day_of_the_last_answer(
    tmp_path: Path, catalog: Catalog
) -> None:
    learner = make_learner(tmp_path, ["de:a1"], timezone="Asia/Tokyo")
    morning = datetime(2026, 11, 16, 23, 0, tzinfo=timezone.utc)  # Tuesday, 8:00 in Tokyo
    tuesday = learner.today(morning)
    assert tuesday == MONDAY + timedelta(days=1)
    card = compute(learner, catalog, tuesday).new[0]
    session.answer(learner, catalog, tuesday, morning, card, correct(catalog, card))

    plan = {**learner.plan(), "timezone": "America/New_York"}
    store.write_text(learner.root / store.PLAN, store.dump_json(plan))
    learner.forget()
    later = morning + timedelta(hours=2)  # still Monday, 20:00 in New York
    assert store.learning_day(later, 4, learner.zone()) == MONDAY
    day = learner.today(later)
    assert day == tuesday
    card = compute(learner, catalog, day).new[1]
    session.answer(learner, catalog, day, later, card, correct(catalog, card))
    assert [row["day"] for row in learner.rows()[0]] == [tuesday.isoformat()] * 2
    # a log two days ahead comes from a wrong clock, which the program does not follow
    assert learner.today(morning - timedelta(days=2)) < MONDAY


# ---------------------------------------------------------------- own words corrected


def fixed_word(
    learner: store.Learner, lang: str, card: str, line: str, second: int
) -> dict[str, object]:
    """A correction of an own word, approved as in a session."""
    now = moment(MONDAY, second)
    catalog = Catalog(learner=learner.root)
    preview = words.fix_preview(learner, catalog, lang, card, line, now)
    gate.commit(preview["token"], [learner.path(store.PENDING)], now, via="token")
    return preview


def test_an_own_word_is_corrected_and_keeps_its_reviews(tmp_path: Path) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"], new_per_day=1)
    catalog = with_own_words(
        learner, "de", "die Tase [noun] = filiżanka | Die Tase ist leer. | Filiżanka jest pusta."
    )
    listed = words.listing(learner, catalog, MONDAY)["words"]
    card = listed[0]["card"]
    # the session asks for the word today, so the list keeps its spelling back
    assert listed[0]["waiting_today"] is True and "word" not in listed[0]
    session.answer(learner, catalog, MONDAY, moment(MONDAY, 5), card, "die Tase")

    preview = fixed_word(learner, "de", card, "die Tasse = filiżanka, kubek", 10)
    assert "die Tasse = filiżanka, kubek" in " ".join(preview["preview"])  # type: ignore[arg-type]
    catalog = Catalog(learner=learner.root)
    (entry,) = catalog.own("de")
    # the sentence held only the old spelling, so it left with it
    assert (entry["display"], entry["lemma"], entry["gender"]) == ("die Tasse", "Tasse", "f")
    assert "example" not in entry and not catalog.problems
    assert compute(learner, catalog, MONDAY).book.cards[card].reps == 1
    listed = words.listing(learner, catalog, MONDAY, "de")["words"]
    assert listed == [
        {
            "card": card,
            "lang": "de",
            "word": "die Tasse",
            "meaning": "filiżanka, kubek",
            "met": True,
        }
    ]
    # a second correction at the same moment still comes after the first one
    fixed_word(learner, "de", card, "die Tasse = filiżanka | Die Tasse ist leer. | Pusta.", 10)
    (entry,) = Catalog(learner=learner.root).own("de")
    assert entry["example"]["gap"] == "Die Tasse" and entry["gloss"]["pl"] == "filiżanka"
    fixed_word(learner, "de", card, '{"hint": "do kawy"}', 30)
    (entry,) = Catalog(learner=learner.root).own("de")
    assert entry["hint"] == "do kawy" and entry["display"] == "die Tasse" and entry["example"]
    assert len(store.read_jsonl(learner.own_path("de"))[0]) == 4


def test_only_an_own_word_is_corrected_with_one_line(tmp_path: Path) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"], new_per_day=2)
    catalog = with_own_words(learner, "de", "die Tasse = filiżanka")
    card = words.listing(learner, catalog, MONDAY)["words"][0]["card"]
    for name, line, code in (
        ("de-c90001#p", "das Haus = dom", "not_own_word"),
        (card, "die Tasse = kubek\nder Becher = kubek", "one_word"),
        (card, "die Tasse = filiżanka", "nothing_to_add"),
        (card, f"die {'x' * 300} = coś", "words_invalid"),
    ):
        with pytest.raises(VocabError) as error:
            words.fix_preview(learner, catalog, "de", name, line, moment(MONDAY, 9))
        assert error.value.code == code


def test_a_word_put_aside_can_be_added_anew(tmp_path: Path) -> None:
    learner = make_learner(tmp_path, ["de:a1-a2"], new_per_day=2)
    catalog = with_own_words(learner, "de", "der Trichter = lejek")
    card = words.listing(learner, catalog, MONDAY)["words"][0]["card"]
    with pytest.raises(VocabError) as error:
        words.add_preview(learner, catalog, "de", "der Trichter = lejek", moment(MONDAY, 9))
    assert error.value.code == "nothing_to_add"
    session.flag(learner, catalog, card, moment(MONDAY, 20), skip=True)
    catalog = with_own_words(learner, "de", "der Trichter = lejek")
    listed = words.listing(learner, catalog, MONDAY)["words"]
    assert [bool(item.get("put_aside")) for item in listed] == [False, True]
