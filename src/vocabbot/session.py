"""What a learner does in a session: see the next cards, answer, grade, regrade.

These functions hold the guarantees of the engine:

- `next_items` never returns the answer of a card under review or in drill, and
  with the plan's `new_words: ask` (the default, as in SuperMemo) of no card at
  all: a new word is asked at once and its first right answer means the learner
  knew it before the course ("known"); `new_words: show` introduces it first;
- the drill has two grades: an answer that is not "know" stays in the drill and
  is logged as "dont_know";
- `answer` grades a typed answer itself and logs the engine's grade; with the
  plan's `answer_mode: self` (the default) a production card may also be revealed
  (`reveal`) and graded by the learner (`self_grade`), as SuperMemo's "Check" does;
  a plan with `typed_until` asks to type the words remembered for fewer days;
- a learner's note for a word comes with its answer, never with its question;
- a new card is accepted only when it is on today's list;
- a card that is not due is accepted only as a review ahead of time: one of the
  reviews the learner added to the day, or an answer marked `ahead`;
- the learner chooses the stage (reviews, new words, drill) and may add new
  words and reviews to the day; the engine's order holds when nothing is chosen;
- "known" (I knew this word before the course) only at a card's first showing;
- a regrade changes a grade of the same day, on the learner's request, and is
  marked: the card's last grade or, with `first`, the first one, which sets its date;
- every question carries its `turn`, the number of the card's answers that day; an
  answer that comes back with a turn already answered gets the saved result and
  leaves the log as it was, so a call repeated by a program or a second device never
  counts as another answer;
- the learner's own "know" or "almost" is accepted only after the answer of that
  question was shown (`reveal`), so nobody grades a recall that did not happen.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone
from typing import Any

from vocabbot import answers, assets, families, store
from vocabbot import presence as attendance
from vocabbot.book import RATING, CardState, Row, spread_key
from vocabbot.courses import (
    Catalog,
    card_id,
    hide_other_answers,
    meanings,
    presentation,
    question,
    shared_meaning,
    split_card,
)
from vocabbot.errors import VocabError
from vocabbot.queue import STAGE_OF, STAGES, DayPlan, Item, compute, staged

SELF_GRADES = ("known", "know", "almost", "dont_know")
# the grades the learner chooses from after `reveal`; the drill has two
REVEAL_GRADES = ("know", "almost", "dont_know")
DRILL_GRADES = ("know", "dont_know")
REGRADES = ("know", "almost", "dont_know")
# the plan's settings of how a session shows a card, given with every result of a session
VIEW_KEYS = ("new_words", "answer_mode", "sentence_translation", "next_review")
MAX_GIVEN = 200
SECONDS = {"review": 10, "new": 25, "drill": 8, "ahead": 10}
# a level set too low: most of the last new words of a language were known before the course
HINT_WINDOW = 10
HINT_KNOWN = 7
# the stage an answer belongs to, so the next cards stay in the stage the learner chose
KIND_STAGE = {"learn": "new", "review": "reviews", "drill": "drill"}
MAX_EXTRA_NEW = 100
MAX_EXTRA_REVIEWS = 500


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _next_ts(learner: store.Learner, now: datetime, day: date) -> str:
    last_day, last_ts = learner.latest()
    if last_day > day.isoformat():
        raise VocabError("day_before_last", day=day.isoformat(), last=last_day)
    stamp = store.iso(now)
    if stamp <= last_ts:
        moment = store.parse_iso(last_ts) + timedelta(microseconds=1)
        stamp = moment.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return stamp


def classify(
    dp: DayPlan, catalog: Catalog, learner: store.Learner, card: str, *, ahead: bool = False
) -> tuple[dict[str, Any], str, CardState | None]:
    """The entry, the kind of row an answer to `card` would be, and its state; or a refusal."""
    try:
        entry_id, _ = split_card(card)
    except ValueError:
        raise VocabError("bad_card", card=card) from None
    entry = catalog.entry(entry_id)
    if entry is None:
        raise VocabError("unknown_card", card=card)
    if entry["lang"] not in dp.lang_codes():
        raise VocabError("lang_not_in_plan", card=card, lang=entry["lang"])
    if entry_id in learner.suspended():
        raise VocabError("card_suspended", card=card)
    if card in dp.today.seen:
        return entry, "drill", dp.book.cards.get(card)
    state = dp.before.cards.get(card)
    if state is not None:
        due = state.due(dp.scheduler_for(state.lang))
        if due <= dp.day or ahead or card in dp.ahead or card in dp.companions:
            return entry, "review", state
        raise VocabError("not_due", card=card, due=due.isoformat())
    if card in dp.new:
        return entry, "learn", None
    raise VocabError("not_in_today", card=card)


def view(plan: dict[str, Any]) -> dict[str, str]:
    """How the session shows a card: the plan's settings a chat, a card and a terminal follow."""
    return {key: str(plan.get(key, store.DEFAULT_PLAN[key])) for key in VIEW_KEYS}


def self_assessed(plan: dict[str, Any]) -> bool:
    """Production cards may be revealed and graded by the learner (`answer_mode: self`)."""
    return str(plan.get("answer_mode", "type")) == "self"


def is_young(dp: DayPlan, card: str) -> bool:
    """The word is new, or its memory lasts fewer days than the plan's `typed_until`.

    The state after the latest answer counts, so a settled word forgotten today is
    typed in the drill.
    """
    days = int(dp.plan.get("typed_until", store.DEFAULT_PLAN["typed_until"]))
    state = dp.book.cards.get(card)
    return days > 0 and (state is None or state.memory.stability < days)


def may_reveal(dp: DayPlan, card: str) -> bool:
    """The learner may see the answer of this card and grade the recall (`reveal`)."""
    if split_card(card)[1] == "r":
        return True
    return self_assessed(dp.plan) and not is_young(dp, card)


def _typed_only(dp: DayPlan, card: str, code: str) -> VocabError:
    """Why a production card has to be typed: the plan's `answer_mode`, or a young word."""
    if self_assessed(dp.plan):
        return VocabError("type_young", card=card, days=int(dp.plan["typed_until"]))
    return VocabError(code, card=card)


def back_text(day: date, due: date | None, drill: bool) -> str | None:
    """When a card comes back, as the learner says it: today in the drill, tomorrow, in N days."""
    if drill:
        return assets.text("back.today")
    if due is None or due <= day:
        return None
    days = (due - day).days
    if days == 1:
        return assets.text("back.tomorrow")
    return assets.text("back.days", days=days)


def asks_new_words(plan: dict[str, Any]) -> bool:
    """New words come as questions at once (SuperMemo); otherwise they are shown first."""
    return str(plan.get("new_words", "ask")) == "ask"


def logged_grade(
    dp: DayPlan,
    kind: str,
    grade: str,
    entry: dict[str, Any] | None = None,
    catalog: Catalog | None = None,
) -> str:
    """The grade a row gets for a graded answer.

    A new word asked at once and answered right was known before the course,
    unless the learner saw its family in another language of the set today
    (plan `together`): a word worked out from its neighbour is learned, not
    known. The same holds for the second card of a word whose first card (the
    other direction) is already being learned. The drill has two grades, as in
    SuperMemo: "almost" keeps the card there.
    """
    if kind == "learn" and grade == "know" and asks_new_words(dp.plan):
        neighbour = entry is not None and (
            _learning(dp, entry)
            or (catalog is not None and families.met_today(dp.plan, dp.today.seen, entry, catalog))
        )
        return "know" if neighbour else "known"
    if kind == "drill" and grade == "almost":
        return "dont_know"
    return grade


def _learning(dp: DayPlan, entry: dict[str, Any]) -> bool:
    """A card of this word is being learned; a word known before the course is not."""
    cards = (dp.book.cards.get(card_id(str(entry["id"]), d)) for d in ("p", "r"))
    return any(state is not None and not state.known for state in cards)


def _phases(sequence: Iterable[Item]) -> dict[str, int]:
    counts = {"review": 0, "new": 0, "drill": 0, "ahead": 0}
    for item in sequence:
        counts[item.phase] += 1
    return counts


def chosen_language(dp: DayPlan, lang: str | None) -> str | None:
    """The one language the learner chose for this session; it has to be in the plan."""
    if lang is None:
        return None
    code = lang.strip().lower()
    if code not in dp.lang_codes():
        names = ", ".join(assets.language_name(known) for known in dp.lang_codes())
        raise VocabError("lang_outside_plan", lang=code, plan=names)
    return code


def known_today(dp: DayPlan) -> set[str]:
    """The new words of today that the learner knew before the course."""
    return {card for card in dp.today.learned if dp.today.first_grade.get(card) == "known"}


def progress(dp: DayPlan, lang: str | None = None) -> dict[str, Any]:
    """The day's cards done and left, and the counter line a session shows with every card.

    A card counts once: a review when it is first answered today, a new word
    when it is first shown. Drill repeats are counted apart, as the cards left
    to consolidate. The totals are the sums of done and left, so the counter
    adds up even when a card leaves the day (a report of a mistake). A word the
    learner knew before the course takes no place of the day's new words, so it
    is counted apart (`known`) and the totals stay as they were. Reviews ahead of
    their day count only on a day with such reviews (`ahead`). With `lang` every
    number is of that language, and `language` says how many cards wait in the others.
    """

    def mine(cards: Iterable[str]) -> list[str]:
        return [card for card in cards if lang is None or card[:2] == lang]

    seen, learned = set(dp.today.seen), set(dp.today.learned)
    known = set(mine(known_today(dp)))
    phases = _phases(dp.cards(lang))
    # the cards left in each of the three stages; reviews before their day belong to reviews
    left = {
        "reviews": phases["review"] + phases["ahead"],
        "new": phases["new"],
        "drill": phases["drill"],
    }
    done = {
        "reviews": sum(1 for card in mine(dp.reviews) if card in seen),
        "new": sum(1 for card in mine(dp.new) if card in learned and card not in known),
    }
    due = set(dp.reviews)
    ahead_done = sum(
        1 for card in mine(dp.today.seen) if card in dp.before.cards and card not in due
    )
    ahead_left = phases["ahead"]
    reviews, new = done["reviews"] + phases["review"], done["new"] + left["new"]
    finished = done["reviews"] + done["new"] + ahead_done
    total = reviews + new + ahead_done + ahead_left
    parts = [assets.text("progress.counter", done=finished, total=total)]
    if lang is not None:
        name = assets.language_name(lang)
        parts = [assets.text("progress.counter_language", name=name, done=finished, total=total)]
    if new:
        parts.append(assets.text("progress.new", done=done["new"], total=new))
    if known:
        parts.append(assets.text("progress.known", count=len(known)))
    if reviews:
        parts.append(assets.text("progress.reviews", done=done["reviews"], total=reviews))
    if ahead_done or ahead_left:
        parts.append(assets.text("progress.ahead", done=ahead_done, total=ahead_done + ahead_left))
    if left["drill"]:
        parts.append(assets.text("progress.drill", count=left["drill"]))
    out: dict[str, Any] = {"left": left, "done": done, "counter": " · ".join(parts)}
    if known:
        out["known"] = len(known)
    if ahead_done or ahead_left:
        out["ahead"] = {"done": ahead_done, "left": ahead_left}
    if lang is not None:
        out["language"] = {
            "code": lang,
            "name": assets.language_name(lang),
            "elsewhere": len(dp.sequence) - len(dp.cards(lang)),
        }
    return out


def day_progress(
    learner: store.Learner, catalog: Catalog, day: date, lang: str | None = None
) -> dict[str, Any]:
    """`progress` after the latest answers, for results that changed the day, with `view`."""
    dp = compute(learner, catalog, day)
    return {**progress(dp, chosen_language(dp, lang)), "view": view(dp.plan)}


def _higher(levels: list[str]) -> list[str]:
    """The levels without the lowest one; one level up when the plan has a single level."""
    if len(levels) > 1:
        return levels[1:]
    index = store.LEVELS.index(levels[0])
    return [store.LEVELS[index + 1]] if index + 1 < len(store.LEVELS) else []


def _levels_text(levels: list[str]) -> str:
    indexes = [store.LEVELS.index(level) for level in levels]
    if len(levels) > 1 and indexes == list(range(indexes[0], indexes[-1] + 1)):
        return f"{levels[0]}-{levels[-1]}"
    return ",".join(levels)


def level_hint(
    rows: list[dict[str, Any]], catalog: Catalog, lang: str, plan: dict[str, Any], day: date
) -> dict[str, Any] | None:
    """A hint to raise the level when most of the last new words were known before the course.

    It looks at the last HINT_WINDOW new words of the language at the plan's
    current levels, whether marked "znałem" or answered, and comes when
    HINT_KNOWN of them were known. It comes once a day for the same levels: at
    the first new word of the day that reaches the mark. Words of levels the
    learner has just left do not count, so following the hint starts afresh.
    """
    item = next((i for i in plan["languages"] if i["code"] == lang), None)
    if item is None:
        return None
    levels = [str(level) for level in item["levels"]]
    higher = _higher(levels)
    if not higher:
        return None
    current = set(levels)
    learn: list[dict[str, Any]] = []
    for row in rows:
        if row.get("lang") != lang or row.get("kind") != "learn":
            continue
        entry = catalog.card(str(row.get("card")))
        if entry is not None and entry.get("level") in current:
            learn.append(row)

    def known_in(end: int) -> int | None:
        window = learn[max(0, end - HINT_WINDOW) : end]
        if len(window) < HINT_WINDOW:
            return None
        return sum(1 for r in window if r.get("grade") == "known")

    known = known_in(len(learn))
    if known is None or known < HINT_KNOWN:
        return None
    first_today = next(
        (i for i, r in enumerate(learn) if r.get("day") == day.isoformat()), len(learn)
    )
    for end in range(first_today + 1, len(learn)):
        earlier = known_in(end)
        if earlier is not None and earlier >= HINT_KNOWN:
            return None
    return {
        "lang": lang,
        "known": known,
        "of": HINT_WINDOW,
        "levels": _levels_text(levels),
        "suggested": _levels_text(higher),
        "setting": f"lang.{lang}.levels={_levels_text(higher)}",
    }


def _schedule_after(
    dp: DayPlan, card: str, kind: str, state: CardState | None, grade: str
) -> tuple[date | None, int | None]:
    scheduler = dp.scheduler_for(card[:2])
    key = spread_key(card, dp.day)
    if kind == "learn":
        memory = scheduler.first(RATING[grade])
        interval = scheduler.due_interval(memory.stability, key, dp.day)
        return dp.day + timedelta(days=interval), interval
    if kind == "review" and state is not None:
        memory = scheduler.review(state.memory, RATING[grade], (dp.day - state.last_day).days)
        interval = scheduler.due_interval(memory.stability, key, dp.day)
        return dp.day + timedelta(days=interval), interval
    if state is not None:
        return state.due(scheduler), None
    return None, None


def evaluate(dp: DayPlan, catalog: Catalog, entry: dict[str, Any], given: str) -> answers.Verdict:
    """The engine's grade; a word of another language of the plan, or a slip into its spelling
    (paused ones too), names that language, which `status` counts as a mix-up. A word of the
    card's own language with the same meaning has the class "synonym": see `ask_again`."""
    near = [code for code in dp.lang_codes() if code != entry["lang"]]
    family = [e for e in catalog.family(str(entry["concept"])) if e["lang"] in near]
    return answers.grade(
        given,
        entry,
        lenient=dp.plan.get("diacritics") == "lenient",
        siblings=family,
        near=near,
        synonyms=catalog.synonyms(entry),
    )


def is_synonym(verdict: answers.Verdict) -> bool:
    """The answer is another right word for the question's meaning, so it gets no grade."""
    return "synonym" in verdict.errors


def ask_again(
    catalog: Catalog, card: str, entry: dict[str, Any], given: str, verdict: answers.Verdict
) -> dict[str, Any]:
    """The same card once more after a synonym: nothing was saved, and the first letter and
    the length of the word tell which of the two words the card wants."""
    word = verdict.matched or answers.normalize(given)
    asked = meanings(str(entry["gloss"]["pl"]))
    shared = next(
        (
            meaning
            for other in catalog.synonyms(entry)
            if word in [answers.normalize(form) for form in answers.accepted_forms(other)]
            and (meaning := shared_meaning(asked, meanings(str(other["gloss"]["pl"]))))
        ),
        str(entry["gloss"]["pl"]),
    )
    core = answers.core_of(entry)
    letters = sum(1 for sign in core if sign.isalpha())
    return {
        "card": card,
        "lang": entry["lang"],
        "again": True,
        "given": given[:MAX_GIVEN],
        "other_word": word,
        "letter": core[:1],
        "letters": letters,
        "message": assets.text(
            "again.synonym",
            word=word,
            meaning=shared,
            letter=core[:1],
            count=letters,
        ),
        "question": question(entry, "p"),
    }


def record(
    learner: store.Learner,
    dp: DayPlan,
    card: str,
    entry: dict[str, Any],
    kind: str,
    state: CardState | None,
    grade: str,
    now: datetime,
    *,
    verdict: answers.Verdict | None = None,
    given: str | None = None,
    ms: int | None = None,
    source: str = "cli",
    ahead: bool = False,
    catalog: Catalog | None = None,
) -> dict[str, Any]:
    """Append one graded answer to the log and describe what it changed."""
    row: dict[str, Any] = {
        "ts": _next_ts(learner, now, dp.day),
        "day": dp.day.isoformat(),
        "card": card,
        "lang": entry["lang"],
        "grade": grade,
        "kind": kind,
        "source": source,
    }
    if verdict is not None:
        row["auto"] = verdict.grade
        if verdict.errors:
            row["error"] = verdict.errors[0]
        if verdict.other_lang:
            row["other_lang"] = verdict.other_lang
    if given is not None:
        row["given"] = given[:MAX_GIVEN]
    if ms is not None and ms > 0:
        row["ms"] = int(ms)
    early = state is not None and state.due(dp.scheduler_for(state.lang)) > dp.day
    if kind == "review" and early and (ahead or card in dp.ahead or card in dp.companions):
        row["ahead"] = True
    learner.append_review(row)
    return describe(
        learner,
        dp,
        card,
        entry,
        kind,
        state,
        grade,
        verdict=verdict,
        given=given,
        catalog=catalog,
    )


def describe(
    learner: store.Learner,
    dp: DayPlan,
    card: str,
    entry: dict[str, Any],
    kind: str,
    state: CardState | None,
    grade: str,
    *,
    verdict: answers.Verdict | None = None,
    given: str | None = None,
    catalog: Catalog | None = None,
) -> dict[str, Any]:
    """The result of a saved answer: the grade, the word, and when the card comes back.

    With `catalog`, the result of a card learned by families (plan `together`)
    holds the family table. A drill answer names the day's first grade of the card
    (`first`), which set its date and can still be changed.
    """
    due, interval = _schedule_after(dp, card, kind, state, grade)
    result: dict[str, Any] = {
        "card": card,
        "lang": entry["lang"],
        "kind": kind,
        "grade": grade,
        "grade_pl": assets.text(f"grades.{grade}"),
        "word": presentation(entry),
        "drill": grade in ("almost", "dont_know"),
    }
    earlier = dp.today.rows.get(card)
    if kind == "drill" and earlier:
        result["first"] = _first_answer(earlier[0])
    note = learner.notes().get(str(entry["id"]))
    if note:
        result["word"]["note"] = note
    if verdict is not None:
        result["auto"] = verdict.grade
        result["errors"] = list(verdict.errors)
        result["errors_pl"] = [assets.text(f"error_classes.{e}") for e in verdict.errors]
        if verdict.other_lang:
            result["other_lang"] = verdict.other_lang
        if verdict.matched and verdict.matched != entry["display"]:
            result["matched"] = verdict.matched
    if given is not None:
        result["given"] = given[:MAX_GIVEN]
    if due is not None:
        result["next_due"] = due.isoformat()
    if interval is not None:
        result["interval_days"] = interval
    if str(dp.plan.get("next_review", "shown")) == "shown":
        back = back_text(dp.day, due, result["drill"])
        if back:
            result["back"] = back
    if kind == "review" and grade == "dont_know" and state is not None:
        times = state.lapses + 1
        if times >= int(dp.plan["leech_lapses"]):
            key = "hard.with_note" if note else "hard.no_note"
            result["hard"] = {"lapses": times, "text": assets.text(key, times=times)}
    if catalog is not None:
        family = family_table(dp, catalog, card, entry)
        if family is not None:
            result["family"] = family
    return result


def _first_answer(row: Row) -> dict[str, str]:
    return {"kind": row.kind, "grade": row.grade, "grade_pl": assets.text(f"grades.{row.grade}")}


def _brings(row: Row, given: str | None, grade: str | None) -> bool:
    """The row holds the same typed text, or the same own grade, as a call."""
    if given is not None:
        return bool(row.raw.get("given") == given[:MAX_GIVEN])
    if "given" in row.raw:
        return False
    # a new word recalled at once is saved as "known", and the drill has two grades
    saved = {"learn": {"know": "known"}, "drill": {"almost": "dont_know"}}.get(row.kind, {})
    return row.raw.get("grade") in (grade, saved.get(str(grade)))


def saved_answer(
    dp: DayPlan, card: str, turn: int | None, *, given: str | None = None, grade: str | None = None
) -> Row | None:
    """The row that already holds this answer, when a call comes a second time.

    `turn` is the number of the card's answers of the day before the question, as
    `next_items` gave it: a number lower than the day has means that this question
    was answered. Such a call is a repeat when it brings the same answer, or when
    the card is done for today (answered on another device in the meantime).
    Without the number a call is a repeat when it brings what the card's last row
    holds and the session has no reason to ask the card now: it is done for today,
    or its row is the last of the day while other cards wait.
    """
    rows = dp.today.rows.get(card)
    if not rows:
        return None
    waiting = {item.card for item in dp.sequence}
    if turn is not None:
        if not 0 <= turn < len(rows):
            return None
        row = rows[turn]
        return row if card not in waiting or _brings(row, given, grade) else None
    last = rows[-1]
    if not _brings(last, given, grade):
        return None
    if card not in waiting:
        return last
    latest = max(dp.today.last_ts.values()) == last.ts
    return last if latest and len(waiting) > 1 else None


def repeated(
    learner: store.Learner,
    catalog: Catalog,
    dp: DayPlan,
    card: str,
    entry: dict[str, Any],
    row: Row,
    *,
    with_progress: bool = True,
) -> dict[str, Any]:
    """The result of an answer saved before, marked `repeated`; nothing is written."""
    typed = row.raw.get("given")
    given = typed if isinstance(typed, str) else None
    verdict = evaluate(dp, catalog, entry, given) if given is not None else None
    state = (dp.book if row.kind == "drill" else dp.before).cards.get(card)
    result = describe(
        learner,
        dp,
        card,
        entry,
        row.kind,
        state,
        row.grade,
        verdict=verdict,
        given=given,
        catalog=catalog,
    )
    result["repeated"] = True
    result["message"] = assets.text("again.repeated", grade=assets.text(f"grades.{row.grade}"))
    if with_progress:
        result.update({**progress(dp), "view": view(dp.plan)})
    return result


class Hidden:
    """The words today's session still asks for: no other result of the engine names them.

    A word is held when its own card waits today, or when it would answer the
    question of a waiting card (two entries of one word, one word in two languages).
    """

    def __init__(self, cards: Iterable[str], catalog: Catalog) -> None:
        waiting = list(cards)
        self.entries = {card.split("#")[0] for card in waiting}
        self.forms = families.hidden_forms(waiting, catalog)

    def holds(self, entry: dict[str, Any]) -> bool:
        if str(entry["id"]) in self.entries:
            return True
        names = (str(entry["display"]), str(entry.get("lemma") or ""))
        return any(answers.normalize(n).casefold() in self.forms for n in names if n)


def hidden_today(learner: store.Learner | None, catalog: Catalog, day: date | None) -> Hidden:
    """The words held back today; none without a learner's folder."""
    if learner is None or day is None:
        return Hidden((), catalog)
    return Hidden((item.card for item in compute(learner, catalog, day).sequence), catalog)


def family_table(
    dp: DayPlan, catalog: Catalog, card: str, entry: dict[str, Any]
) -> dict[str, Any] | None:
    """The family of an answered card in the other languages of the set (plan `together`).

    A card that still waits today, in any stage, shows no word (`waiting`), and
    neither does a word that answers a waiting card (`hidden`), so the table
    never answers a question of the day.
    """
    if not dp.team:
        return None
    waiting = {item.card for item in dp.sequence if item.card != card}
    return families.table(
        dp.plan,
        card,
        entry,
        catalog,
        lambda other: other in dp.book.cards,
        waiting,
        families.hidden_forms(waiting, catalog),
    )


def answer(
    learner: store.Learner,
    catalog: Catalog,
    day: date,
    now: datetime,
    card: str,
    given: str,
    *,
    ahead: bool = False,
    source: str = "chat",
    ms: int | None = None,
    turn: int | None = None,
    with_progress: bool = True,
) -> dict[str, Any]:
    """Grade a typed answer to a production card and log it."""
    dp = compute(learner, catalog, day)
    entry, kind, state = classify(dp, catalog, learner, card, ahead=ahead)
    if split_card(card)[1] != "p":
        raise VocabError("answer_needs_production", card=card)
    before = saved_answer(dp, card, turn, given=given)
    if before is not None:
        return repeated(learner, catalog, dp, card, entry, before, with_progress=with_progress)
    verdict = evaluate(dp, catalog, entry, given)
    if is_synonym(verdict):
        out = ask_again(catalog, card, entry, given, verdict)
        return {**out, **progress(dp), "view": view(dp.plan)} if with_progress else out
    result = record(
        learner,
        dp,
        card,
        entry,
        kind,
        state,
        logged_grade(dp, kind, verdict.grade, entry, catalog),
        now,
        verdict=verdict,
        given=given,
        ms=ms,
        source=source,
        ahead=ahead,
        catalog=catalog,
    )
    if kind == "learn":
        hint = level_hint(learner.rows()[0], catalog, str(entry["lang"]), dp.plan, day)
        if hint is not None:
            result["level_hint"] = hint
    if with_progress:
        result.update(day_progress(learner, catalog, day))
    return result


def self_grade(
    learner: store.Learner,
    catalog: Catalog,
    day: date,
    now: datetime,
    card: str,
    grade: str,
    *,
    ahead: bool = False,
    source: str = "chat",
    ms: int | None = None,
    turn: int | None = None,
    with_progress: bool = True,
    seen: bool = False,
) -> dict[str, Any]:
    """The learner's own grade: "known" at a first showing, or the recall of a shown answer.

    "know" and "almost" say how well the learner recalled the word, so they need the
    answer on screen: `reveal` before this question, or `seen` from a program that
    showed the answer itself. "dont_know" needs nothing.
    """
    if grade not in SELF_GRADES:
        raise VocabError("bad_grade", grade=grade)
    dp = compute(learner, catalog, day)
    entry, kind, state = classify(dp, catalog, learner, card, ahead=ahead)
    before = saved_answer(dp, card, turn, grade=grade)
    if before is not None:
        return repeated(learner, catalog, dp, card, entry, before, with_progress=with_progress)
    if grade == "known" and kind != "learn":
        raise VocabError("known_only_first", card=card)
    # "dont_know" is no recall, so a young word takes it; with `answer_mode: type` the empty
    # answer says it
    allowed = grade == "known" or may_reveal(dp, card)
    if not allowed and not (grade == "dont_know" and self_assessed(dp.plan)):
        raise _typed_only(dp, card, "production_needs_answer")
    recalled = grade in ("know", "almost") and not seen
    if recalled and learner.shown(day).get(card) != turn_of(dp, card):
        raise VocabError("reveal_first", card=card, name=assets.text(f"grades.{grade}"))
    grade = logged_grade(dp, kind, grade, entry, catalog)
    result = record(
        learner,
        dp,
        card,
        entry,
        kind,
        state,
        grade,
        now,
        ms=ms,
        source=source,
        ahead=ahead,
        catalog=catalog,
    )
    if kind == "learn":
        hint = level_hint(learner.rows()[0], catalog, str(entry["lang"]), dp.plan, day)
        if hint is not None:
            result["level_hint"] = hint
    if with_progress:
        result.update(day_progress(learner, catalog, day))
    return result


LOOKUP_MAX = 10


def lookup(
    learner: store.Learner | None, catalog: Catalog, day: date | None, lang: str, text: str
) -> dict[str, Any]:
    """Course entries for a word in the language, or for a Polish meaning.

    A word the day's session still asks for comes with `waiting_today` and
    without its answer (`word`), which the session shows after the question.
    """
    query = answers.normalize(text).casefold()
    if not query:
        raise VocabError("empty_stdin")
    hidden = Hidden((), catalog)
    learning: set[str] = set()
    notes: dict[str, str] = {}
    if learner is not None and day is not None:
        dp = compute(learner, catalog, day)
        hidden = Hidden((item.card for item in dp.sequence), catalog)
        learning = {card.split("#")[0] for card in dp.book.cards}
        notes = learner.notes()
    pattern = re.compile(rf"(?<!\w){re.escape(query)}(?!\w)")
    exact: list[dict[str, Any]] = []
    by_meaning: list[dict[str, Any]] = []
    for entry in [*catalog.own(lang), *catalog.course(lang, list(store.LEVELS))]:
        names = {
            answers.normalize(str(entry.get(key, ""))).casefold() for key in ("display", "lemma")
        }
        named = query in names
        if not named and not pattern.search(str(entry["gloss"]["pl"]).casefold()):
            continue
        match: dict[str, Any] = {
            "card": f"{entry['id']}#p",
            "level": entry.get("level"),
            "learning": entry["id"] in learning,
            "waiting_today": hidden.holds(entry),
        }
        if not match["waiting_today"]:
            match["word"] = presentation(entry)
            if entry["id"] in notes:
                match["word"]["note"] = notes[str(entry["id"])]
        (exact if named else by_meaning).append(match)
    found = exact + by_meaning
    return {"lang": lang, "matches": found[:LOOKUP_MAX], "more": max(0, len(found) - LOOKUP_MAX)}


def turn_of(dp: DayPlan, card: str) -> int:
    """How many answers the card has today: the number of its question, from 0."""
    return len(dp.today.rows.get(card, ()))


def grades_for(dp: DayPlan, phase: str, entry: dict[str, Any], catalog: Catalog) -> list[str]:
    """The grades a learner chooses from after seeing the answer.

    The drill has two. A new word asked at once has "known" in place of "know",
    because a word recalled at its first question was known before the course, and
    the learner sees that name before choosing it.
    """
    if phase == "drill":
        return list(DRILL_GRADES)
    if phase == "new":
        return [logged_grade(dp, "learn", "know", entry, catalog), *REVEAL_GRADES[1:]]
    return list(REVEAL_GRADES)


def reveal(
    catalog: Catalog,
    card: str,
    learner: store.Learner | None = None,
    day: date | None = None,
    *,
    ahead: bool = False,
) -> dict[str, Any]:
    """The answer of a card, shown so the learner can grade the recall.

    A recognition card shows its meaning. A production card shows its word only
    when the plan lets the learner grade the recall (`answer_mode: self`) and the
    word is not young (`typed_until`); otherwise its answer appears only in the
    result of `answer`. With the learner's folder the card has to wait in today's
    session, and the result also holds its phase, the grades to choose from (two in
    the drill), the note and, for a card learned by families (plan `together`), the
    words of its family the session has asked already (`family`, as in the result of
    an answer); `ahead` accepts a card before its day too. The reveal is noted for
    the day, and `self_grade` asks for it before "know" and "almost".
    """
    try:
        entry_id, direction = split_card(card)
    except ValueError:
        raise VocabError("bad_card", card=card) from None
    if learner is None or day is None:
        if direction != "r":
            raise VocabError("reveal_production", card=card)
        entry = catalog.entry(entry_id)
        if entry is None:
            raise VocabError("unknown_card", card=card)
        return {"card": card, "word": presentation(entry)}
    entry = catalog.entry(entry_id)
    if entry is None:
        raise VocabError("unknown_card", card=card)
    dp = compute(learner, catalog, day)
    phase = next((item.phase for item in dp.sequence if item.card == card), None)
    if direction != "r" and not self_assessed(dp.plan):
        raise VocabError("reveal_production", card=card)
    waits = phase is not None or (ahead and card in dp.before.cards)
    if waits and not may_reveal(dp, card):
        raise _typed_only(dp, card, "reveal_production")
    if phase is None and ahead and card in dp.before.cards and entry_id not in dp.suspended:
        phase = "ahead"
    if phase is None:
        raise VocabError("reveal_not_waiting", card=card)
    out: dict[str, Any] = {
        "card": card,
        "lang": entry["lang"],
        "word": presentation(entry),
        "phase": phase,
        "stage": STAGE_OF[phase],
        "turn": turn_of(dp, card),
        "grades": grades_for(dp, phase, entry, catalog),
    }
    learner.note_shown(day, card, out["turn"])
    note = learner.notes().get(entry_id)
    if note:
        out["word"]["note"] = note
    family = family_table(dp, catalog, card, entry)
    if family is not None and any("word" in row for row in family["rows"]):
        out["family"] = family
    out.update(progress(dp))
    out["view"] = view(dp.plan)
    return out


def _entry_of(catalog: Catalog, card: str) -> str:
    try:
        entry_id = split_card(card)[0]
    except ValueError:
        raise VocabError("bad_card", card=card) from None
    if catalog.entry(entry_id) is None:
        raise VocabError("unknown_card", card=card)
    return entry_id


def flag(
    learner: store.Learner,
    catalog: Catalog,
    card: str,
    now: datetime,
    *,
    note: str = "",
    skip: bool = False,
    clear: bool = False,
    send: bool = False,
    day: date | None = None,
) -> dict[str, Any]:
    """A report of a mistake in an entry, a word put aside (`skip`), or either withdrawn.

    Both take the entry out of the queue, the drill and the choice of new words;
    `clear` brings it back with the date it had. With `send` the administrator of the
    learner's server reads the report too (`vocabbot-server reports`), without the
    account; an own word is not a part of any course, so its report stays private. The
    learning day (`day`) keeps the day's choice of new words as it was.
    """
    entry_id = _entry_of(catalog, card)
    entry = catalog.entry(entry_id) or {}
    send = send and not clear and not skip and entry.get("level") != "own"
    row: dict[str, Any] = {"ts": store.iso(now), "entry": entry_id, "card": card}
    if day is not None:
        row["day"] = day.isoformat()
    if clear:
        row["clear"] = True
    elif skip:
        row["skip"] = True
    else:
        row["note"] = note.strip()[: store.NOTE_MAX]
    if send:
        row["send"] = True
    store.append_jsonl(learner.path(store.FLAGS), row)
    return {"entry": entry_id, "cleared": clear, "skipped": skip and not clear, "sent": send}


def save_note(
    learner: store.Learner,
    catalog: Catalog,
    card: str,
    now: datetime,
    text: str = "",
    *,
    clear: bool = False,
) -> dict[str, Any]:
    """The learner's own note for a word, shown with its answer; `clear` removes it."""
    entry_id = _entry_of(catalog, card)
    earlier = learner.notes().get(entry_id)
    row: dict[str, Any] = {"ts": store.iso(now), "entry": entry_id}
    if clear:
        row["clear"] = True
    else:
        text = text.strip()
        if not text:
            raise VocabError("empty_note")
        if len(text) > store.NOTE_MAX:
            raise VocabError("note_too_long", max=store.NOTE_MAX, length=len(text))
        row["note"] = text
    store.append_jsonl(learner.path(store.NOTES), row)
    if clear:
        return {"entry": entry_id, "cleared": True}
    out = {"entry": entry_id, "note": row["note"], "cleared": False}
    if earlier is not None and earlier != row["note"]:
        out["replaced"] = earlier  # a word has one note, so the learner may want both texts in it
    return out


def regrade(
    learner: store.Learner,
    catalog: Catalog,
    day: date,
    now: datetime,
    card: str,
    grade: str,
    *,
    first: bool = False,
    source: str = "chat",
) -> dict[str, Any]:
    """Change a grade the card got today, on the learner's request.

    The card's last answer of the day takes the new grade; with `first` the day's
    first one does, the grade that set the card's date and that a drill answer
    leaves as it was.
    """
    if grade not in REGRADES:
        raise VocabError("bad_regrade", grade=grade)
    dp = compute(learner, catalog, day)
    rows_today = dp.today.rows.get(card)
    if not rows_today:
        raise VocabError("nothing_to_regrade", card=card)
    target = rows_today[0 if first else -1]
    # a drill answer cannot take the grade: the learner may mean the day's first answer
    earlier = rows_today[0]
    other = target.kind == "drill" and earlier.grade != grade
    if target.kind == "drill" and grade == "almost":
        raise VocabError("drill_two_grades", card=card)
    if target.grade == grade:
        name = assets.text(f"grades.{grade}")
        if other:
            raise VocabError(
                "same_grade_drill",
                card=card,
                grade=grade,
                name=name,
                first=earlier.grade,
                first_name=assets.text(f"grades.{earlier.grade}"),
            )
        raise VocabError("same_grade", card=card, grade=grade, name=name)
    learner.append_review(
        {
            "ts": _next_ts(learner, now, day),
            "day": day.isoformat(),
            "card": card,
            "lang": card[:2],
            "kind": "regrade",
            "grade": grade,
            "replaces": target.ts,
            "source": source,
        }
    )
    after = compute(learner, catalog, day)
    state = after.book.cards.get(card)
    out: dict[str, Any] = {
        "card": card,
        "grade": grade,
        "grade_pl": assets.text(f"grades.{grade}"),
        "was": target.grade,
        "kind": target.kind,
        "drill": card in after.drill,
    }
    if target.kind == "drill":
        out["first"] = _first_answer(after.today.rows[card][0])
    if state is not None:
        due = state.due(after.scheduler_for(state.lang))
        out["next_due"] = due.isoformat()
        back = back_text(day, due, bool(out["drill"]))
        if back and str(after.plan.get("next_review", "shown")) == "shown":
            out["back"] = back
    out.update(progress(after))
    return out


def more(dp: DayPlan, catalog: Catalog, lang: str | None = None) -> dict[str, int]:
    """What the learner can still add to the day: new words of the plan's levels, due
    reviews outside today's list, and reviews before their day; `lang` counts one language."""
    directions = [store.DIRECTIONS[d] for d in dp.plan["directions"]]
    taken = set(dp.before.cards) | set(dp.new)
    entries: set[str] = set()
    for item in dp.plan["languages"]:
        code = item["code"]
        if item.get("paused") or lang not in (None, code):
            continue
        for entry in [*catalog.first(code), *catalog.course(code, item["levels"])]:
            entries.add(str(entry["id"]))
    new = sum(
        1
        for entry_id in entries - dp.suspended
        for direction in directions
        if f"{entry_id}#{direction}" not in taken
    )
    added = dp.added.get(_added_name("extra_new", lang), 0)
    return {
        "new": max(0, min(new, MAX_EXTRA_NEW - added)),
        "reviews_due": dp.waiting if lang is None else dp.waiting_in.get(lang, 0),
        "reviews_ahead": dp.later if lang is None else dp.later_in.get(lang, 0),
    }


def _added_name(kind: str, lang: str | None) -> str:
    return kind if lang is None else f"{kind}_{lang}"


def just_asked(dp: DayPlan, item: Item) -> bool:
    """The card was the last one answered: nothing else waits between its two questions."""
    if item.phase != "drill":
        return False
    return dp.today.last_ts[item.card] == max(dp.today.last_ts.values())


def next_items(
    learner: store.Learner,
    catalog: Catalog,
    day: date,
    *,
    count: int = 10,
    ahead: int = 0,
    stage: str | None = None,
    lang: str | None = None,
) -> dict[str, Any]:
    """The next cards of the day, without their answers.

    Only a plan with `new_words: show` gets the word of a new card, to
    introduce it before its question. A card with `reveal` may be shown and
    graded by the learner; any other is typed. With `stage` the cards of that stage
    come first (reviews, new or drill);
    `stage` in the result names the stage of the first card returned, and
    `stage_empty` the chosen stage when it has no cards left. With `lang` only the
    cards of that language come, and no cards at all once it is done for today.
    """
    if stage is not None and stage not in STAGES:
        raise VocabError("bad_stage", stage=stage)
    dp = compute(learner, catalog, day, ahead=ahead)
    lang = chosen_language(dp, lang)
    sequence = staged(dp.cards(lang), stage)
    introduce = not asks_new_words(dp.plan)
    items = []
    for item in sequence[: max(0, count)]:
        shown: dict[str, Any] = {
            "card": item.card,
            "lang": item.lang,
            "phase": item.phase,
            "turn": turn_of(dp, item.card),
            "question": question(item.entry, item.direction),
        }
        if may_reveal(dp, item.card):
            shown["reveal"] = True
        if item.phase == "new" and introduce:
            shown["word"] = presentation(item.entry)
        if just_asked(dp, item):
            shown["remark"] = assets.text("drill.just_asked")
        items.append(shown)
    hide_other_answers(catalog, items)
    out: dict[str, Any] = {
        "day": day.isoformat(),
        "items": items,
        **progress(dp, lang),
        "minutes": minutes_left(dp, lang),
        "off": dp.off,
        "view": view(dp.plan),
    }
    if sequence:
        out["stage"] = STAGE_OF[sequence[0].phase]
    if stage is not None and out.get("stage") != stage:
        out["stage_empty"] = stage
    out["more"] = more(dp, catalog, lang)
    return out


def summary(
    learner: store.Learner, catalog: Catalog, dp: DayPlan, lang: str | None = None
) -> dict[str, Any]:
    """Counts of the day for each language, and the time the rest should take.

    With `lang` the counter, the cards left and the time are of that language only.
    """
    lang = chosen_language(dp, lang)
    seen = set(dp.today.seen)
    learned = set(dp.today.learned)
    known = known_today(dp)
    languages: dict[str, dict[str, Any]] = {}
    for item in dp.plan["languages"]:
        code = item["code"]
        reviews = [c for c in dp.reviews if c[:2] == code]
        new = [c for c in dp.new if c[:2] == code and c not in known]
        languages[code] = {
            "reviews": len(reviews),
            "reviews_done": sum(1 for c in reviews if c in seen),
            "new": len(new),
            "new_done": sum(1 for c in new if c in learned),
            "drill": sum(1 for c in dp.drill if c[:2] == code),
            "paused": bool(item.get("paused")),
        }
    counts = progress(dp, lang)
    left = counts["left"]
    warnings: list[dict[str, Any]] = []
    copies = store.conflict_copies(learner.root)
    if copies:
        warnings.append({"code": "conflict_copies", "files": [str(p) for p in copies]})
    _, damaged = learner.rows()
    if damaged:
        warnings.append({"code": "damaged_rows", "lines": damaged})
    if dp.orphans:
        warnings.append({"code": "orphans", "count": dp.orphans})
    if dp.overflow and dp.held != "comeback":
        warnings.append({"code": "review_limit", "count": dp.overflow})
    out: dict[str, Any] = {
        "day": dp.day.isoformat(),
        "off": dp.off,
        "extra_new": dp.extra,
        "extra_reviews": dp.extra_reviews,
        "more": more(dp, catalog, lang),
        "languages": languages,
        "left": left,
        "done": counts["done"],
        "counter": counts["counter"],
        "learned_today": learned_today(catalog, dp),
        "minutes": minutes_left(dp, lang),
        "tomorrow": tomorrow(dp),
        "batch": int(dp.plan.get("batch", 1)),
        "new_words": str(dp.plan.get("new_words", "ask")),
        "view": view(dp.plan),
        "warnings": warnings,
    }
    if "language" in counts:
        out["language"] = counts["language"]
    if dp.held == "comeback":
        out["comeback"] = {
            "due": len(dp.due),
            "today": dp.planned_reviews,
            "days": dp.catch_up,
        }
    # pacing matters only while the courses still have the words it holds back
    if dp.paced_new is not None and len(dp.new) >= dp.paced_new:
        out["paced"] = {
            "planned": dp.planned_new,
            "today": dp.paced_new,
            "reason": dp.paced_reason,
        }
        if dp.paced_reason == "limit":
            out["paced"]["waiting"] = len(dp.due) - dp.planned_reviews
        elif dp.paced_reason == "budget":
            out["paced"]["minutes"] = dp.plan["day_minutes"]
        elif dp.paced_reason == "minutes" and dp.presence is not None:
            out["paced"]["minutes"] = dp.presence.minutes
    hint = ahead_hint(dp)
    if hint:
        out["ahead_hint"] = hint
    out["notes"] = day_notes(out, dp)
    if dp.team:
        # learning by families: the cards of one family come as a block, and the reviews
        # that joined a due card of their family count among the reviews before their day
        out["together"] = {"languages": dp.team, "joined": len(dp.companions)}
    return out


def tomorrow(dp: DayPlan) -> dict[str, Any]:
    """What tomorrow should bring if the learner stops now: reviews, new words, minutes."""
    day = dp.day + timedelta(days=1)
    out: dict[str, Any] = {"day": day.isoformat()}
    if store.WEEKDAYS[day.weekday()] in dp.plan["days_off"]:
        return {**out, "off": True}
    seen = set(dp.today.seen)
    left = sum(1 for card in dp.due if card not in seen)
    again = 0
    for card in dp.today.seen:
        state = dp.book.cards.get(card)
        if state is None or split_card(card)[0] in dp.suspended:
            continue
        again += state.due(dp.scheduler_for(state.lang)) <= day
    due = left + again + sum(1 for card in dp.next_day if card not in seen)
    usual = dp.presence.minutes if dp.presence is not None else None
    per_card = _seconds(dp)
    late = left if dp.held == "comeback" else 0
    reviews, held = attendance.reviews_of_day(dp.plan, due, late, usual, per_card)
    new, _ = attendance.new_of_day(dp.plan, reviews, due - reviews, held, usual, per_card)
    seconds = reviews * per_card["review"] + new * per_card["new"]
    return {**out, "reviews": reviews, "new": new, "minutes": round(seconds / 60)}


def day_notes(data: dict[str, Any], dp: DayPlan) -> list[dict[str, str]]:
    """Why the day is as it is, in sentences for the learner: the first day, the return after
    a break, fewer new words than the plan says, a day off, and reviews worth doing before one."""
    notes: list[dict[str, str]] = []

    def note(code: str, **params: Any) -> None:
        notes.append({"code": code, "text": assets.text(f"notes.{code}", **params)})

    # the first question ever asks for an unknown word, so the learner hears that this is meant
    if dp.new and not dp.before.rows and not dp.today.seen and asks_new_words(dp.plan):
        note("first_day")
    if dp.off:
        note("day_off", count=len(dp.due))
    comeback, paced = data.get("comeback"), data.get("paced")
    if comeback:
        note("comeback", **comeback)
    elif paced:
        note(f"paced_{paced['reason']}", **{k: v for k, v in paced.items() if k != "reason"})
    if data.get("ahead_hint"):
        hint = data["ahead_hint"]
        weekday = store.WEEKDAYS[date.fromisoformat(hint["day"]).weekday()]
        note(
            f"ahead_{hint['reason']}",
            count=hint["count"],
            weekday=assets.text(f"weekdays.{weekday}"),
        )
    return notes


def learned_today(catalog: Catalog, dp: DayPlan) -> list[dict[str, Any]]:
    """The words first shown today, in their order, for the summary at the end of a session.

    A word whose card still waits in today's queue (the drill) stays out of
    the list until it is answered, so the list never shows an answer early.
    """
    out: list[dict[str, Any]] = []
    waiting = {item.card.split("#")[0] for item in dp.sequence}
    entries: set[str] = set(waiting)
    for card in dp.today.learned:
        entry_id = card.split("#")[0]
        entry = catalog.entry(entry_id)
        if entry is None or entry_id in entries:
            continue
        entries.add(entry_id)
        item = {"lang": entry["lang"], "word": entry["display"], "meaning": entry["gloss"]["pl"]}
        if dp.today.first_grade.get(card) == "known":
            item["known"] = True
        recording = presentation(entry).get("audio")
        if recording:
            item["audio"] = recording
        out.append(item)
    return out


def streak(learned: set[date], day: date, days_off: Iterable[str]) -> int:
    """Learning days in a row up to `day`; a planned day off neither counts nor ends the row."""
    if not learned:
        return 0
    free = set(days_off)
    count, cursor, first = 0, day, min(learned)
    if cursor not in learned:
        cursor -= timedelta(days=1)  # today may still come
    while cursor >= first:
        if cursor in learned:
            count += 1
        elif store.WEEKDAYS[cursor.weekday()] not in free:
            break
        cursor -= timedelta(days=1)
    return count


def ahead_hint(dp: DayPlan) -> dict[str, Any] | None:
    """Reviews of tomorrow worth doing today: tomorrow is a day off or one usually skipped."""
    next_day = dp.day + timedelta(days=1)
    off = store.WEEKDAYS[next_day.weekday()] in dp.plan["days_off"]
    skipped = dp.presence is not None and dp.presence.chance(next_day) < attendance.LOW
    seen = set(dp.today.seen)
    count = sum(1 for card in dp.next_day if card not in seen)
    if dp.off or dp.held or not (off or skipped) or not count:
        return None
    return {
        "day": next_day.isoformat(),
        "count": min(count, attendance.AHEAD_MAX),
        "reason": "day_off" if off else "usually_skipped",
    }


def _seconds(dp: DayPlan) -> dict[str, float]:
    return attendance.seconds(dp.book.rows)


def minutes_left(dp: DayPlan, lang: str | None = None) -> int:
    """About how many minutes the cards still waiting today take."""
    seconds = _seconds(dp)
    phases = _phases(dp.cards(lang))
    return round(sum(phases[phase] * seconds[phase] for phase in phases) / 60)


def add_extra(
    learner: store.Learner,
    catalog: Catalog,
    day: date,
    count: int = 0,
    reviews: int = 0,
    lang: str | None = None,
) -> dict[str, Any]:
    """More new words and more reviews for today, written to registers/day.json.

    More reviews are the due cards outside today's list (over the review
    limit, or all of them on a day off), in the plan's `review_order` (by
    default the cards most at risk first, otherwise most overdue first), and then the
    cards with the nearest later dates as reviews before their day: the next
    round of reviews after the due ones. With `lang` the words and the reviews are of
    that language only; without it the plan's weights divide the words. `added` says
    how many cards joined.
    """
    if count < 0 or reviews < 0 or count + reviews < 1:
        raise VocabError("bad_extra", count=count)
    before = compute(learner, catalog, day)
    lang = chosen_language(before, lang)
    possible = more(before, catalog, lang)
    if reviews:
        joined = min(reviews, possible["reviews_due"] + possible["reviews_ahead"])
        so_far = before.added.get(_added_name("extra_reviews", lang), 0)
        learner.add(day, "extra_reviews", min(MAX_EXTRA_REVIEWS, so_far + joined), lang)
    if count:
        so_far = before.added.get(_added_name("extra_new", lang), 0)
        learner.add(day, "extra_new", min(MAX_EXTRA_NEW, so_far + count), lang)
    after = compute(learner, catalog, day)
    out = summary(learner, catalog, after, lang)
    was, now = _phases(before.cards(lang)), _phases(after.cards(lang))
    out["added"] = {
        "new": now["new"] - was["new"],
        "reviews": now["review"] + now["ahead"] - was["review"] - was["ahead"],
    }
    return out
