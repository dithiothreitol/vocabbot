"""The day's queue for one to three languages.

The list of a day is a function of the log before that day, the plan, the
courses and the day itself, so an interrupted session resumes in the same
order in the terminal and in the chat:

1. reviews: cards due by today, up to the plan's limit of reviews or of minutes,
   in the plan's `review_order`: by default the cards most at risk of being
   forgotten first, and under a limit those are the ones that stay in the day;
   after a break the reviews left behind come in parts of a usual day
   (presence.reviews_of_day);
2. new words: the daily limit split between languages by weight, own words
   first, then the course in order; a concept introduced in another language
   less than `sibling_gap_days` ago waits; fewer when reviews wait over a limit or
   the day would grow past its minutes, none while the learner returns after a
   break (presence.new_of_day);
3. drill: cards answered "almost" or "dont_know" today, until "know".

These are the three stages of a day, as in SuperMemo (repetitions, new
material, final drill). The learner may take them in another order
(`staged`), and may add to the day: more new words, and more reviews, which
are the due cards over the limit first and then the cards with the nearest
later dates ("ahead"). What the learner added is kept in registers/day.json,
so the list stays a function of the log before the day and of that file.

Languages are interleaved (or kept in blocks), and cards of one concept stay
at least `sibling_distance` positions apart.

With the plan's `together` (Stages 14b and 21, families.py) the languages of the
set learn the same words: a new concept enters every language of the set on one
day, concepts met in some of them only are completed in the others in turns with
new ones, the gap of `sibling_gap_days` does not hold between them,
the cards of one family stand side by side as a block, and a due card brings
the cards of its family in the other languages of the set once half of their
interval has passed (`companions`, reviews before their day). Languages outside
the set keep the rules above.
"""

from __future__ import annotations

import bisect
import random
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from fractions import Fraction
from itertools import zip_longest
from typing import Any

from vocabbot import families, store
from vocabbot import presence as attendance
from vocabbot.book import Book, Today, activity, extend, fitted_replay
from vocabbot.courses import Catalog, card_id, split_card
from vocabbot.fsrs import Scheduler

DIRECTION_CODES = store.DIRECTIONS
# a word known before the course does not use the daily limit, so another one joins the day,
# up to this many times the limit: a learner who knows most words still gets a day with an end
KNOWN_ROOM = 2

# the cards a concept brings to a day, one for each language of a set (plan `together`)
Family = list[tuple[str, dict[str, Any]]]


@dataclass
class Item:
    card: str
    lang: str
    phase: str  # review, new, drill or ahead
    entry: dict[str, Any] = field(repr=False)
    due: date | None = None

    @property
    def direction(self) -> str:
        return self.card[-1]

    @property
    def concept(self) -> str:
        return str(self.entry.get("concept"))


@dataclass
class DayPlan:
    day: date
    plan: dict[str, Any]
    off: bool
    scheduler: Scheduler
    before: Book
    book: Book
    today: Today
    due: list[str]
    reviews: list[str]
    overflow: int
    new: list[str]
    drill: list[str]
    sequence: list[Item]
    extra: int
    orphans: int
    quota: dict[str, int]
    schedulers: dict[str, Scheduler] = field(default_factory=dict)
    presence: attendance.Presence | None = None
    planned_new: int = 0  # the plan's new words for the day, before pacing
    paced_new: int | None = None  # fewer new words than the plan's number ...
    paced_reason: str | None = None  # ... because of "minutes", "budget", "limit" or "comeback"
    base_new: int = 0  # the new words of the day after pacing, without those the learner added
    planned_reviews: int = 0  # the due reviews the day takes, without those the learner added
    held: str | None = None  # what holds the other due reviews back: "limit", "budget", "comeback"
    catch_up: int = 0  # after a break: about how many days the reviews left behind take
    due_tomorrow: int = 0
    next_day: list[str] = field(default_factory=list)  # the cards whose date is tomorrow
    suspended: set[str] = field(default_factory=set)
    ahead: list[str] = field(default_factory=list)  # reviews before their day, added today
    extra_reviews: int = 0  # reviews the learner added to the day
    waiting: int = 0  # due cards outside today's list (the limit, a day off)
    later: int = 0  # cards with a later date, not on today's list and not answered today
    waiting_in: dict[str, int] = field(default_factory=dict)  # `waiting` of each language
    later_in: dict[str, int] = field(default_factory=dict)  # `later` of each language
    added: dict[str, int] = field(default_factory=dict)  # what the learner added to the day
    # reviews before their day that join a due card of their family (plan `together`)
    companions: list[str] = field(default_factory=list)
    team: list[str] = field(default_factory=list)  # the languages learned by families

    def lang_codes(self) -> list[str]:
        return [item["code"] for item in self.plan["languages"]]

    def scheduler_for(self, lang: str) -> Scheduler:
        return self.schedulers.get(lang, self.scheduler)

    def cards(self, lang: str | None) -> list[Item]:
        """The cards that wait today, in the engine's order; `lang` leaves one language."""
        return [item for item in self.sequence if lang is None or item.lang == lang]


def split_quota(total: int, weights: dict[str, int], ordinal: int) -> dict[str, int]:
    """Largest remainders; ties go to languages in an order that rotates by day."""
    if not weights or total <= 0:
        return dict.fromkeys(weights, 0)
    weight_sum = sum(weights.values())
    quota = {code: total * weight // weight_sum for code, weight in weights.items()}
    left = total - sum(quota.values())
    codes = list(weights)
    shift = ordinal % len(codes)
    rotated = codes[shift:] + codes[:shift]
    ranked = sorted(rotated, key=lambda code: -((total * weights[code]) % weight_sum))
    for code in ranked[:left]:
        quota[code] += 1
    return quota


def added_order(weights: dict[str, int], order: list[str], count: int) -> list[str]:
    """The languages of the words added to a day, one word at a time, by weight.

    A longer list starts with the shorter one, so asking for more words only
    appends to the words already chosen (the split by largest remainders does
    not have this property: a larger total may move a place between languages).
    """
    given = dict.fromkeys(order, 0)
    rank = {code: index for index, code in enumerate(order)}
    out: list[str] = []
    for _ in range(max(0, count)):
        code = min(order, key=lambda c: (Fraction(given[c] + 1, max(1, weights[c])), rank[c]))
        given[code] += 1
        out.append(code)
    return out


def rotate(codes: list[str], ordinal: int) -> list[str]:
    if not codes:
        return codes
    shift = ordinal % len(codes)
    return codes[shift:] + codes[:shift]


STAGES = {"reviews": ("review", "ahead"), "new": ("new",), "drill": ("drill",)}
STAGE_OF = {phase: stage for stage, phases in STAGES.items() for phase in phases}


def staged(sequence: list[Item], stage: str | None) -> list[Item]:
    """The day's cards with the cards of the chosen stage first.

    The rest keeps the engine's order, so a stage that runs out leads to the
    next one and nothing of the day is lost. Without a stage: reviews, new
    words, reviews before their day, drill.
    """
    if stage is None:
        return list(sequence)
    phases = STAGES[stage]
    chosen = [item for item in sequence if item.phase in phases]
    return chosen + [item for item in sequence if item.phase not in phases]


def most_at_risk(
    cards: list[str], book: Book, schedulers: dict[str, Scheduler], day: date
) -> list[str]:
    """`cards` from the lowest recall today to the highest, ties in the order of the cards.

    The planner of the Nucifraga plan (its stage E) reviews in this order: when
    a session ends before the due cards do, the cards left for later are the
    ones a day's delay costs least.
    """

    def recall(card: str) -> float:
        state = book.cards[card]
        scheduler = schedulers[state.lang]
        return scheduler.retrievability(state.memory, (day - state.last_day).days)

    return sorted(cards, key=lambda card: (recall(card), card))


def ordered_reviews(
    cards: list[str],
    order: str,
    catalog: Catalog,
    book: Book,
    schedulers: dict[str, Scheduler],
    day: date,
) -> list[str]:
    """The day's reviews in the order the plan asks for; `cards` come most overdue first.

    "risk" starts with the cards most at risk of being forgotten (the lowest
    recall today), "course" follows the order of the course (own words
    first), "interval" starts with the shortest intervals, and "random"
    shuffles the same way for the whole day, so an interrupted session
    resumes in the same order.
    """
    if order == "risk":
        return most_at_risk(cards, book, schedulers, day)
    if order == "course":
        place: dict[str, int] = {}
        for code in sorted({card[:2] for card in cards}):
            for entry in [*catalog.first(code), *catalog.course(code, list(store.LEVELS))]:
                place.setdefault(str(entry["id"]), len(place))
        return sorted(cards, key=lambda card: place.get(split_card(card)[0], len(place)))
    if order == "interval":

        def interval(card: str) -> int:
            state = book.cards[card]
            return (state.due(schedulers[state.lang]) - state.last_day).days

        return sorted(cards, key=interval)
    if order == "random":
        shuffled = sorted(cards)
        random.Random(day.isoformat()).shuffle(shuffled)
        return shuffled
    return list(cards)


def interleave(cards: list[str], lang_of: dict[str, str], order: list[str]) -> list[str]:
    """Spread each language evenly over the list, keeping each language's own order."""
    by_lang: dict[str, list[str]] = defaultdict(list)
    for card in cards:
        by_lang[lang_of[card]].append(card)
    keyed: list[tuple[Fraction, int, str]] = []
    rank = {code: index for index, code in enumerate(order)}
    for code, items in by_lang.items():
        for index, card in enumerate(items):
            keyed.append((Fraction(2 * index + 1, 2 * len(items)), rank.get(code, len(rank)), card))
    keyed.sort()
    return [card for _, _, card in keyed]


def blocks(cards: list[str], lang_of: dict[str, str], order: list[str]) -> list[str]:
    rank = {code: index for index, code in enumerate(order)}
    return sorted(cards, key=lambda card: rank.get(lang_of[card], len(rank)))


def spread(
    cards: list[str], family: dict[str, str], distance: int, context: list[str]
) -> list[str]:
    """Keep cards of one family `distance` positions apart where the list allows it."""
    return spread_units([[card] for card in cards], family, distance, context)


def spread_units(
    units: list[list[str]], family: dict[str, str], distance: int, context: list[str]
) -> list[str]:
    """`spread` for units: a block of one family (plan `together`) moves as a whole, and the
    cards of that family outside the block keep their distance from it."""
    if distance <= 0:
        return [card for unit in units for card in unit]
    placed = list(context[-distance:])
    out: list[str] = []
    pending = list(units)
    while pending:
        recent = {family[c] for c in placed[-distance:]}
        index = next(
            (i for i, unit in enumerate(pending) if not {family[c] for c in unit} & recent), 0
        )
        unit = pending.pop(index)
        out += unit
        placed += unit
    return out


def _candidates(
    catalog: Catalog, lang: str, levels: list[str], directions: list[str], before: Book
) -> Iterator[tuple[str, dict[str, Any]]]:
    """The new cards of a language in their order: own words first, then the course.

    With both directions, words not met yet take turns with the second cards of the
    words met before today, so a direction added to a plan with many words leaves half
    of the places to new words. The two cards of a word never come on one day, so a new
    word brings its first card only.
    """
    entries = [*catalog.first(lang), *catalog.course(lang, levels)]
    if len(directions) < 2:
        for entry in entries:
            yield card_id(str(entry["id"]), directions[0]), entry
        return
    met = {split_card(card)[0] for card in before.cards}
    new = ((card_id(str(e["id"]), directions[0]), e) for e in entries if str(e["id"]) not in met)
    second = (
        (card, e)
        for e in entries
        if str(e["id"]) in met
        for card in (card_id(str(e["id"]), direction) for direction in directions)
        if card not in before.cards
    )
    for pair in zip_longest(new, second):
        yield from (item for item in pair if item is not None)


def select_new(
    plan: dict[str, Any],
    catalog: Catalog,
    before: Book,
    today: Today,
    day: date,
    total: int,
    suspended: set[str],
    base: int | None = None,
    own: dict[str, int] | None = None,
    reported: set[str] | None = None,
) -> tuple[list[str], dict[str, int], int]:
    """Today's new cards, chosen from the state before the day; the last value is how many
    of them are the plan's own, without the words that joined the day.

    Answers given during the day do not change the choice. The words of the
    plan (`base`, the daily limit) are chosen first and never change during the
    day; words the learner adds (more words for today, and one more for each
    word marked as known, which does not use the limit, up to KNOWN_ROOM times
    the day's number) join after them one at a time in a fixed order of languages,
    so a larger number only appends: a card already shown never leaves the list
    and the day keeps its number.

    Words the learner adds to one language (`own`) come last, from the start of that
    language's list: they pass over the words chosen before them, and only the day's
    planned words keep their concept from another language, so the choice of a word
    never depends on how many words joined the other languages meanwhile.

    The languages of a set (plan `together`) share their places and take whole
    families: a new concept brings its card in every language of the set that has it at
    its levels. The families of the plan stay within its number (a day of fewer places
    than one family needs still takes one), and an added place begins a family when the
    ones before it have not covered it. Families met before in some languages only take
    turns with new ones, the oldest first, so neither waits for the other to end. A
    language's own words and the words moved forward lead before both, up to that
    language's share of the places. The gap of `sibling_gap_days` does not hold between two
    languages of the set, and the weights divide the places between the set and the other
    languages only. In a plan with a set a word put aside during the day (`reported`) keeps
    its place until the next day, in every language: another word there would change the
    families after it, and so the cards of the day.
    """
    active = [item for item in plan["languages"] if not item.get("paused")]
    weights = {item["code"]: int(item.get("weight", 1)) for item in active}
    known = sum(1 for card in today.learned if today.first_grade.get(card) == "known")
    zero = dict.fromkeys(weights, 0)
    full = total + min(known, KNOWN_ROOM * total) if total > 0 else 0
    planned_base = min(total if base is None else base, total)
    first = split_quota(planned_base, weights, day.toordinal()) if planned_base > 0 else zero
    order = rotate(list(weights), day.toordinal())
    added = added_order(weights, order, full - planned_base)
    directions = [DIRECTION_CODES[d] for d in plan["directions"]]
    # Words learned today that the plan no longer holds (its levels or languages changed
    # during the day) stay in the day and take the places of words not chosen yet, in their
    # own language, so the day keeps the plan's number of new words: without this, ten words
    # marked as known before a change of the levels would bring ten more on top of the limit.
    outside = _outside_plan(plan, catalog, today, directions)
    cuts = dict.fromkeys(weights, 0)
    spare = 0
    for card in outside:
        code = card[:2]
        if code in cuts:
            cuts[code] += 1
        else:
            spare += 1  # a language left the plan: its places come from the others
    if spare and full > 0:
        for code, extra in split_quota(spare, weights, day.toordinal()).items():
            cuts[code] += extra
    for code in weights:
        # the first added places of the language go, then places of the plan's words
        kept: list[str] = []
        for lang in added:
            if lang == code and cuts[code] > 0:
                cuts[code] -= 1
            else:
                kept.append(lang)
        added = kept
        first[code] = max(0, first[code] - cuts[code])
    quota = {code: first[code] + added.count(code) for code in weights}
    introduced: dict[str, list[tuple[str, str, date]]] = defaultdict(list)
    for card, state in before.cards.items():
        entry = catalog.card(card)
        if entry is not None:
            introduced[str(entry["concept"])].append((state.lang, card, state.first_day))
    taken = set(before.cards)
    gap_days = int(plan["sibling_gap_days"])
    codes_together = set(families.team(plan))

    def blocked(card: str, entry: dict[str, Any]) -> bool:
        entry_id = split_card(card)[0]
        for lang, other, first_day in introduced[str(entry["concept"])]:
            if split_card(other)[0] == entry_id:
                gap = 1
            elif lang == entry["lang"]:
                continue
            elif lang in codes_together and entry["lang"] in codes_together:
                continue  # a family of the set enters its languages together
            else:
                gap = gap_days
            if (day - first_day).days < gap:
                return True
        return False

    aside = suspended - (reported or set())

    def usable(card: str, entry: dict[str, Any]) -> bool:
        return not (card in taken or split_card(card)[0] in aside or blocked(card, entry))

    picks: dict[str, list[str]] = defaultdict(list)

    def accept(code: str, card: str, entry: dict[str, Any]) -> None:
        taken.add(card)
        picks[code].append(card)
        introduced[str(entry["concept"])].append((code, card, day))

    streams = {
        item["code"]: _candidates(catalog, item["code"], item["levels"], directions, before)
        for item in active
    }
    heads: dict[str, tuple[str, dict[str, Any]]] = {}
    exhausted: set[str] = set()  # languages, and the set as a whole, without words left

    # the set: `placed` counts its cards of the day, `late` those that completed a family
    team = [code for code in order if code in codes_together]
    levels_of = {item["code"]: set(item["levels"]) for item in active}
    met = {split_card(card)[0] for card in before.cards}
    placed = dict.fromkeys(team, 0)
    late = 0
    backlog = _unfinished(introduced, codes_together) if team else []
    missing_in = dict(backlog)
    forward = {str(entry["id"]) for code in team for entry in catalog.first(code)}
    at = 0

    def completes_later(code: str, entry: dict[str, Any]) -> bool:
        """The word waits among the unfinished families, so it is no new concept; a word
        the learner moved forward keeps its place."""
        return (
            code in missing_in.get(str(entry["concept"]), ())
            and entry.get("level") in levels_of[code]
            and str(entry["id"]) not in forward
        )

    def head(code: str) -> tuple[str, dict[str, Any]] | None:
        """The next card of a language's own order, left in its place."""
        while code not in heads or not usable(*heads[code]):
            found = next(streams[code], None)
            if found is None:
                return None
            if not completes_later(code, found[1]):
                heads[code] = found
        return heads[code]

    def at_front(code: str) -> bool:
        """An own word or a word moved forward waits in the language's share of the day."""
        if placed[code] >= max(1, first[code]):
            return False
        found = head(code)
        return found is not None and str(found[1]["id"]) in forward

    def members(
        concept: str, direction: str, lead: tuple[str, dict[str, Any]] | None = None
    ) -> Family:
        """The cards a concept brings today, one for each language of the set: a word not
        met yet starts with the first direction of the plan."""
        found: Family = [lead] if lead is not None else []
        for code in team:
            if lead is not None and code == lead[1]["lang"]:
                continue
            for entry in catalog.family(concept):
                if entry.get("lang") != code or entry.get("level") not in levels_of[code]:
                    continue
                card = card_id(str(entry["id"]), direction)
                fits = direction == directions[0] or str(entry["id"]) in met
                if fits and usable(card, entry):
                    found.append((card, entry))
                    break
        return found

    def unfinished() -> Family:
        """The oldest family met in some languages of the set only: its missing cards."""
        nonlocal at
        while at < len(backlog):
            concept, missing = backlog[at]
            found = [
                (card, entry)
                for card, entry in members(concept, directions[0])
                if entry["lang"] in missing
            ]
            if found:
                return found
            at += 1
        return []

    def fresh() -> Family:
        """The next concept: the language of the set with the fewest cards so far leads,
        after a language whose own word waits."""
        rank = {code: index for index, code in enumerate(team)}
        for code in sorted(
            team,
            key=lambda c: (not at_front(c), Fraction(placed[c] + 1, max(1, weights[c])), rank[c]),
        ):
            lead = head(code)
            if lead is not None:
                return members(str(lead[1]["concept"]), split_card(lead[0])[1], lead)
        return []

    def take_family(places: int | None = None) -> int:
        """One more family of the set, within `places` cards when they are given; the
        number of its cards, 0 when none is left or none fits."""
        nonlocal late
        front = any(at_front(code) for code in team)
        waiting, coming = unfinished(), fresh()
        turns = [(waiting, True), (coming, False)]
        if front or late > sum(placed.values()) - late:
            turns.reverse()
        for family, completes in turns:
            if not family or (places is not None and len(family) > places):
                continue
            for card, entry in family:
                accept(str(entry["lang"]), card, entry)
                placed[str(entry["lang"])] += 1
            late += len(family) if completes else 0
            return len(family)
        if not waiting and not coming:
            exhausted.add(team[0])  # the set fills its places under its first language
        return 0

    def take(code: str) -> bool:
        found = head(code)
        if found is None:
            exhausted.add(code)
            return False
        accept(code, *found)
        return True

    # a set shares its places, so it fills them as one; every other language on its own
    units = [code for code in order if code not in codes_together or code == team[0]]
    share = {code: first[code] for code in units}
    if team:
        share[team[0]] = sum(first[code] for code in team)

    def fill(remaining: dict[str, int]) -> None:
        """Take each unit's share; one without words left passes its places on."""
        for code in units:
            if code in codes_together:
                # the first family comes whole, also over a number smaller than the set
                while remaining[code] > 0:
                    count = take_family(remaining[code] if any(placed.values()) else None)
                    if not count:
                        break
                    remaining[code] = max(0, remaining[code] - count)
                continue
            while remaining[code] > 0 and take(code):
                remaining[code] -= 1
        leftover = sum(remaining[code] for code in units if code in exhausted)
        while leftover > 0:
            progressed = False
            for code in units:
                if leftover <= 0 or code in exhausted:
                    continue
                count = take_family(leftover) if code in codes_together else int(take(code))
                leftover -= count
                progressed = progressed or count > 0
            if not progressed:
                break

    in_set = share[team[0]] if team else 0
    fill(share)
    chosen = sum(len(cards) for cards in picks.values())
    settled = {concept: list(items) for concept, items in introduced.items()}
    # an added place of the set is covered when its families already hold that many cards
    covered = max(sum(placed.values()), in_set)
    for code in added:
        if code in codes_together:
            covered += 1
            if sum(placed.values()) >= covered or take_family():
                continue
        elif code not in exhausted and take(code):
            continue
        # a language without words left passes its place on
        for other in units:
            if other in exhausted or other == code:
                continue
            if take_family() if other in codes_together else take(other):
                break
    introduced.clear()
    introduced.update(settled)
    for code in team:
        quota[code] = placed[code]
    for item in active:
        code = item["code"]
        wanted = (own or {}).get(code, 0)
        for card, entry in _candidates(catalog, code, item["levels"], directions, before):
            if wanted <= 0:
                break
            if usable(card, entry):
                taken.add(card)
                picks[code].append(card)
                wanted -= 1
        quota[code] += (own or {}).get(code, 0) - wanted
    planned = [
        card for code in order for card in picks[code] if split_card(card)[0] not in suspended
    ]
    listed = set(planned)
    # words learned today outside today's choice: the plan changed during the day, or the
    # learner reported a word after learning it
    planned += [card for card in today.learned if card not in listed]
    return planned, quota, chosen


def _unfinished(
    introduced: dict[str, list[tuple[str, str, date]]], team: set[str]
) -> list[tuple[str, set[str]]]:
    """The concepts met in some languages of the set but not in all of them, the oldest
    first, with the languages that miss them."""
    found: list[tuple[date, str, set[str]]] = []
    for concept, items in introduced.items():
        since = [first for lang, _, first in items if lang in team]
        missing = team - {lang for lang, _, _ in items}
        if since and missing:
            found.append((min(since), concept, missing))
    return [(concept, missing) for _, concept, missing in sorted(found, key=lambda f: f[:2])]


def _outside_plan(
    plan: dict[str, Any], catalog: Catalog, today: Today, directions: list[str]
) -> list[str]:
    """Cards first shown today that the plan no longer holds: their language, level or
    direction left it. A reported card stays in the plan, so a report changes nothing."""
    levels = {
        item["code"]: set(item["levels"]) for item in plan["languages"] if not item.get("paused")
    }
    first: dict[str, set[str]] = {}
    out = []
    for card in today.learned:
        entry = catalog.card(card)
        if entry is None:
            continue
        code = str(entry["lang"])
        if code not in levels or split_card(card)[1] not in directions:
            out.append(card)
            continue
        if code not in first:
            first[code] = {str(e["id"]) for e in catalog.first(code)}
        if entry.get("level") not in levels[code] and str(entry["id"]) not in first[code]:
            out.append(card)
    return out


def books(
    learner: store.Learner, day: date, plan: dict[str, Any] | None = None
) -> tuple[Book, Book]:
    """The state before `day` and the state after every row.

    The first is kept for the rest of the process: rows of the day itself do
    not change it, and a change of any earlier row (a merge, a repair) does.
    """
    rows, _ = learner.rows()
    limit = day.isoformat()
    # the rows are in the order of the log, by day first
    split = bisect.bisect_left(rows, (limit, "", ""), key=store.log_order)
    parameters = (plan if plan is not None else learner.plan()).get("parameters") or {}
    key = (learner.readings, limit, split, repr(sorted(parameters.items())))
    cached = learner.cache.get("before")
    if cached is not None and cached[0] == key:
        before: Book = cached[1]
    else:
        before = fitted_replay(rows[:split], parameters)
        learner.cache["before"] = (key, before)
    return before, extend(before, rows[split:])


def _attendance(learner: store.Learner, before: Book, day: date) -> attendance.Presence | None:
    """`presence.profile` of the state before the day, kept like that state."""
    cached = learner.cache.get("presence")
    if cached is not None and cached[0] is before and cached[1] == day:
        found: attendance.Presence | None = cached[2]
        return found
    found = attendance.profile(before.rows, day)
    learner.cache["presence"] = (before, day, found)
    return found


def _dates(
    learner: store.Learner, before: Book, schedulers: dict[str, Scheduler], default: Scheduler
) -> dict[str, date]:
    """The due date of every card before the day, kept like that state.

    A date depends on the card's state and on its scheduler, so the same state
    under other settings of the plan (a preview) is computed again.
    """
    key = [default.settings(), *((code, s.settings()) for code, s in sorted(schedulers.items()))]
    cached = learner.cache.get("dates")
    if cached is not None and cached[0] is before and cached[1] == key:
        found: dict[str, date] = cached[2]
        return found
    found = {
        card: state.due(schedulers.get(state.lang, default)) for card, state in before.cards.items()
    }
    learner.cache["dates"] = (before, key, found)
    return found


def compute(
    learner: store.Learner,
    catalog: Catalog,
    day: date,
    *,
    ahead: int = 0,
    plan: dict[str, Any] | None = None,
    aside: set[str] | None = None,
) -> DayPlan:
    """The day of a learner; `plan` replaces the folder's plan (a preview's forecast) and
    `aside` the entries out of the queue (the day as it was before its reports)."""
    plan = learner.plan() if plan is None else plan
    before, book = books(learner, day, plan)
    today = activity(book, day)
    profile = _attendance(learner, before, day) if plan.get("presence") == "on" else None
    weekdays = profile.weekdays if profile else None
    retention = float(plan["retention"])
    scheduler = Scheduler(retention, before.parameters.default, presence=weekdays)
    codes = [item["code"] for item in plan["languages"]]
    schedulers = {
        code: Scheduler(retention, before.parameters.for_lang(code), presence=weekdays)
        for code in codes
    }
    directions = {DIRECTION_CODES[d] for d in plan["directions"]}
    suspended = learner.suspended() if aside is None else aside
    off = store.WEEKDAYS[day.weekday()] in plan["days_off"]
    added = learner.added(day)
    extra = added.get("extra_new", 0)
    extra_reviews = added.get("extra_reviews", 0)
    own_new = {code: added.get(f"extra_new_{code}", 0) for code in codes}
    own_reviews = {code: added.get(f"extra_reviews_{code}", 0) for code in codes}

    dates = _dates(learner, before, schedulers, scheduler)
    due_list: list[tuple[date, str]] = []
    later: list[tuple[date, str]] = []
    orphans = 0
    for card, state in before.cards.items():
        if state.lang not in codes:
            continue
        entry_id, direction = split_card(card)
        if catalog.entry(entry_id) is None:
            orphans += 1
            continue
        if entry_id in suspended or direction not in directions:
            continue
        due = dates[card]
        (due_list if due <= day else later).append((due, card))
    due_list.sort()
    later.sort()
    next_day = [card for due, card in later if due == day + timedelta(days=1)]
    due_cards = [card for _, card in due_list]
    if plan.get("review_order", store.DEFAULT_PLAN["review_order"]) == "risk":
        # under the review limit the cards most at risk stay in the day, and the
        # cards a learner adds over the limit come in the same order (every due card is
        # in a language of the plan, so `schedulers` knows it)
        due_cards = most_at_risk(due_cards, before, schedulers, day)
    usual = profile.minutes if profile is not None else None
    per_card = attendance.seconds(before.rows)
    cutoff = attendance.left_behind(day, plan["days_off"])
    late = sum(1 for due, _ in due_list if due < cutoff)
    planned_reviews, held = (
        (0, None) if off else attendance.reviews_of_day(plan, len(due_cards), late, usual, per_card)
    )
    # reviews the learner added: the due cards outside the day's list come first, then
    # the cards with the nearest later dates, as reviews before their day; those added
    # to one language come from the cards the others leave, so more cards only join
    reviews = due_cards[: planned_reviews + extra_reviews]
    before_day = extra_reviews - len(reviews[planned_reviews:])
    before_day_of = dict(own_reviews)
    rest = due_cards[len(reviews) :]
    for code, number in own_reviews.items():
        joining_due = [card for card in rest if card[:2] == code][:number]
        reviews += joining_due
        before_day_of[code] -= len(joining_due)
    added_due = reviews[planned_reviews:]
    # families (plan `together`): a due card of the set brings its family in the other
    # languages of the set; the list comes from the state before the day, so it does not
    # change during the day, and the answered cards leave it like any other
    team = families.team(plan)
    keys: dict[str, families.Key | None] = {}
    companions: list[str] = []
    planned_companions = 0
    if team:
        members: dict[families.Key, list[str]] = defaultdict(list)
        spans: dict[str, tuple[date, date]] = {}
        rank = {code: index for index, code in enumerate(team)}
        for card, state in before.cards.items():
            if state.lang not in rank:
                continue
            entry_id, direction = split_card(card)
            entry = catalog.entry(entry_id)
            if entry_id in suspended or direction not in directions or entry is None:
                continue
            found = families.key_of(card, entry)
            keys[card] = found
            if found is not None:
                members[found].append(card)
                spans[card] = (state.last_day, dates[card])
        for cards in members.values():
            cards.sort(key=lambda card: (rank[card[:2]], card))
        anchors = [card for card in reviews if card[:2] in rank]
        companions = families.joined(anchors, members, keys, spans, day)
        planned_anchors = [card for card in reviews[:planned_reviews] if card[:2] in rank]
        planned_companions = len(families.joined(planned_anchors, members, keys, spans, day))
    joining = set(companions)
    free = [card for _, card in later if card not in joining]
    reviews_ahead = free[: max(0, before_day)]
    rest = free[len(reviews_ahead) :]
    for code, number in before_day_of.items():
        reviews_ahead += [card for card in rest if card[:2] == code][: max(0, number)]
    waiting = len(due_cards) - len(reviews)
    overflow = 0 if off else waiting

    planned = 0 if off else int(plan["new_per_day"])
    base = planned
    paced_new, paced_reason = None, None
    if planned:
        # the day's own reviews count: reviews the learner adds leave the new words as they are
        base, paced_reason = attendance.new_of_day(
            plan,
            planned_reviews + planned_companions,
            len(due_cards) - planned_reviews,
            held,
            usual,
            per_card,
        )
        paced_new = base if base < planned else None
    catch_up = 0
    if held == "comeback":
        coming = Counter((due - day).days for due, _ in later)
        catch_up = attendance.days_to_catch_up(len(due_cards), planned_reviews, coming)
    reported = suspended - set(learner.flag_states(before=day)) if team and suspended else set()
    if planned and reported and any(split_card(card)[0] in reported for card in before.cards):
        # a review put aside today still counts in the day's work: with fewer reviews more new
        # words fit, and another number of them would choose other families
        start = compute(learner, catalog, day, plan=plan, aside=suspended - reported)
        base, paced_new, paced_reason = start.base_new, start.paced_new, start.paced_reason
    total = base + extra
    new, quota, chosen = select_new(
        plan,
        catalog,
        before,
        today,
        day,
        total,
        suspended,
        base=base,
        own=own_new,
        reported=reported,
    )
    if paced_new is not None and abs(paced_new - chosen) < len(team):
        paced_new = chosen if chosen < planned else None  # whole families of the set

    done = set(today.seen)
    # a card the learner reported leaves the drill too, until the report is withdrawn
    drill = sorted(
        (
            card
            for card in today.seen
            if today.last_grade[card] in ("almost", "dont_know")
            and split_card(card)[0] not in suspended
        ),
        key=lambda card: today.last_ts[card],
    )
    ahead_cards = [card for card in reviews_ahead if card not in done]
    ahead_planned_left = list(ahead_cards)
    if ahead > len(ahead_cards):
        ahead_cards = [card for _, card in later if card not in done and card not in joining][
            :ahead
        ]
    entries = {
        card: catalog.card(card) for card in {*reviews, *new, *drill, *ahead_cards, *companions}
    }
    lang_of = {card: card[:2] for card in entries}
    family = {card: str((entry or {}).get("concept", card)) for card, entry in entries.items()}
    arrange = interleave if plan["mix"] == "interleaved" else blocks
    distance = int(plan["sibling_distance"])
    due_of = {card: due for due, card in due_list}
    for card, entry in entries.items():
        if card not in keys:
            keys[card] = families.key_of(card, entry)
    # the reviews that join a family wait for the block of their due card
    to_join: dict[families.Key, list[str]] = defaultdict(list)
    for card in companions:
        joined_key = keys.get(card)
        if joined_key is not None:
            to_join[joined_key].append(card)

    def grouped(cards: list[str]) -> list[list[str]]:
        return families.units(cards, keys, team, day, to_join)

    # The whole day's reviews and new words are put in order first and the
    # cards already answered are left out afterwards, so the order of what
    # remains never changes during the day.
    # reviews added during the day join after the planned ones, which keep their order
    planned_order = ordered_reviews(
        reviews[:planned_reviews],
        str(plan.get("review_order", store.DEFAULT_PLAN["review_order"])),
        catalog,
        before,
        schedulers,
        day,
    )
    full_reviews = spread_units(
        grouped(arrange([c for c in planned_order if entries.get(c)], lang_of, codes)),
        family,
        distance,
        [],
    )
    full_reviews += spread_units(
        grouped(arrange([c for c in added_due if entries.get(c)], lang_of, codes)),
        family,
        distance,
        full_reviews,
    )
    full_new = spread_units(
        grouped(arrange([c for c in new if entries.get(c)], lang_of, codes)),
        family,
        distance,
        full_reviews,
    )
    left_reviews = [c for c in full_reviews if c not in done]
    left_new = [c for c in full_new if c not in done]
    ahead_order = spread(
        [c for c in ahead_cards if entries.get(c)], family, distance, left_reviews + left_new
    )
    drill_order = spread(
        [c for c in drill if entries.get(c)],
        family,
        distance,
        left_reviews + left_new + ahead_order,
    )

    sequence: list[Item] = []
    for phase, ordered in (
        ("review", left_reviews),
        ("new", left_new),
        ("ahead", ahead_order),
        ("drill", drill_order),
    ):
        for card in ordered:
            entry = entries[card]
            assert entry is not None
            # a review that joined its family is a review before its day
            shown = "ahead" if phase == "review" and card in joining else phase
            sequence.append(Item(card, lang_of[card], shown, entry, due_of.get(card)))

    listed = set(reviews)
    waiting_in = Counter(card[:2] for card in due_cards if card not in listed)
    planned_ahead = set(ahead_planned_left)
    later_in = Counter(card[:2] for card in free if card not in done and card not in planned_ahead)
    return DayPlan(
        day=day,
        plan=plan,
        off=off,
        scheduler=scheduler,
        before=before,
        book=book,
        today=today,
        due=due_cards,
        reviews=reviews,
        overflow=overflow,
        new=new,
        drill=drill,
        sequence=sequence,
        extra=extra,
        orphans=orphans,
        quota=quota,
        schedulers=schedulers,
        presence=profile,
        planned_new=planned,
        paced_new=paced_new,
        paced_reason=paced_reason,
        base_new=base,
        planned_reviews=planned_reviews,
        held=held,
        catch_up=catch_up,
        due_tomorrow=len(next_day),
        next_day=next_day,
        suspended=suspended,
        ahead=reviews_ahead,
        extra_reviews=extra_reviews,
        waiting=waiting,
        later=sum(later_in.values()),
        waiting_in=dict(waiting_in),
        later_in=dict(later_in),
        added=added,
        companions=companions,
        team=team,
    )
