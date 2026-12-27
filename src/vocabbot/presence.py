"""When the learner usually learns and how much a day takes, from the log, without a network.

The profile holds the chance of a session on each weekday over the last eight
weeks and the usual minutes of a learning day. With the plan's setting
`presence` on, the scheduler chooses, within the spread of a due date, a day
with a good chance of a session; the day's plan keeps the new words within the
usual minutes; and before a day the learner usually skips, the day offers
reviews ahead of their date.

`reviews_of_day` and `new_of_day` set the size of a day: the plan's limit of
reviews, its limit of minutes (`day_minutes`), and the return after a break,
when the reviews left behind come in parts and new words wait. Everything
follows from the log before the day and from the plan, so both computers
compute the same plan.
"""

from __future__ import annotations

import math
import statistics
from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from vocabbot.store import WEEKDAYS

WEEKS = 8  # the weeks the profile looks back on
MIN_DAYS = 14  # days since the first answer before a profile exists
PRIOR = 2.0  # days of the overall rate added to every weekday's count
MIN_TIMED_DAYS = 5  # learning days with timed answers before the usual minutes exist
TIMED_SHARE = 0.8  # a day counts among them when at least this share of its answers has a time
LOW = 0.35  # a weekday below this chance is one the learner usually skips
ROOM = 1.25  # the day's plan may go this far beyond the usual minutes
AHEAD_MAX = 30  # reviews offered ahead of an expected day without learning
# seconds per card until the log has 20 timed answers of a kind
SECONDS = {"review": 10.0, "new": 25.0, "drill": 8.0, "ahead": 10.0}
LATE_DAYS = 3  # planned learning days past its date before a review counts as left behind
COMEBACK_MINUTES = 20.0  # a day of the return after a break until the usual minutes are known
COMEBACK_LEAST = 15.0  # ... and the shortest such day
# reviews waiting over the day's limit stop the new words from this share of the day's reviews up
WAITING_STOPS = 0.5
RETURNING = 0.3  # the share of reviews that come back within the days of a return


@dataclass(frozen=True)
class Presence:
    """The chance of a session on each weekday (Monday first) and the usual minutes."""

    weekdays: tuple[float, ...]
    minutes: float | None
    days: int  # the days the profile rests on

    def chance(self, day: date) -> float:
        return self.weekdays[day.weekday()]

    def as_dict(self) -> dict[str, Any]:
        return {"weekdays": list(self.weekdays), "minutes": self.minutes, "days": self.days}


def profile(rows: Sequence[Any], day: date) -> Presence | None:
    """The profile from the rows of the log before `day`; None while the log is too short."""
    spent: dict[date, int] = {}
    answered: Counter[date] = Counter()
    timed: Counter[date] = Counter()
    for row in rows:
        if row.day >= day:
            continue
        spent.setdefault(row.day, 0)
        answered[row.day] += 1
        ms = row.raw.get("ms")
        if isinstance(ms, int) and 0 < ms < 600_000:
            spent[row.day] += ms
            timed[row.day] += 1
    if not spent:
        return None
    first = min(spent)
    if (day - first).days < MIN_DAYS:
        return None
    start = max(first, day - timedelta(weeks=WEEKS))
    counts = [0] * 7
    hits = [0] * 7
    cursor = start
    while cursor < day:
        counts[cursor.weekday()] += 1
        hits[cursor.weekday()] += cursor in spent
        cursor += timedelta(days=1)
    overall = sum(hits) / max(1, sum(counts))
    weekdays = tuple(round((hits[i] + PRIOR * overall) / (counts[i] + PRIOR), 3) for i in range(7))
    # a day mostly without times (a session in a chat beside one in the terminal) says nothing
    # about its length, so only the days whose answers nearly all have a time count; the few
    # answers without one take the average of their day
    minutes_of = sorted(
        spent[d] * answered[d] / timed[d] / 60000
        for d in timed
        if d >= start and timed[d] >= TIMED_SHARE * answered[d]
    )
    minutes = round(statistics.median(minutes_of), 1) if len(minutes_of) >= MIN_TIMED_DAYS else None
    return Presence(weekdays, minutes, (day - start).days)


def seconds(rows: Sequence[Any]) -> dict[str, float]:
    """Seconds per card of each kind from the last timed answers, the defaults without them."""
    times: dict[str, list[int]] = {"learn": [], "review": [], "drill": []}
    for row in rows[-500:]:
        ms = row.raw.get("ms")
        if isinstance(ms, int) and 0 < ms < 600_000 and row.kind in times:
            times[row.kind].append(ms)
    out = dict(SECONDS)
    if len(times["review"]) >= 20:
        out["review"] = statistics.median(times["review"]) / 1000
    if len(times["learn"]) >= 20:
        out["new"] = statistics.median(times["learn"]) / 1000 * 2
    if len(times["drill"]) >= 20:
        out["drill"] = statistics.median(times["drill"]) / 1000
    return out


def _room(planned: int, reviews: int, minutes: float, per_card: dict[str, float]) -> int:
    """New words that fit in the minutes left after the reviews."""
    room = minutes * 60 - reviews * per_card["review"]
    allowed = math.floor(room / per_card["new"]) if room > 0 else 0
    return max(0, min(planned, allowed))


def paced(planned: int, reviews: int, usual_minutes: float, per_card: dict[str, float]) -> int:
    """New words that keep the day within the usual minutes (and a quarter more)."""
    return _room(planned, reviews, usual_minutes * ROOM, per_card)


def left_behind(day: date, days_off: Collection[str]) -> date:
    """Reviews due before this date were left behind: LATE_DAYS planned learning days passed."""
    cursor, passed = day, 0
    while passed < LATE_DAYS and (day - cursor).days < 7 * LATE_DAYS:
        cursor -= timedelta(days=1)
        if WEEKDAYS[cursor.weekday()] not in days_off:
            passed += 1
    return cursor


def reviews_of_day(
    plan: dict[str, Any], due: int, late: int, usual: float | None, per_card: dict[str, float]
) -> tuple[int, str | None]:
    """How many of the due reviews the day takes, and what holds the rest back.

    "limit" is the plan's limit of reviews and "budget" its limit of minutes. A
    plan with neither takes every due review, except after a break: when reviews
    were left behind (`late`) and all of them take longer than a usual day, they come
    in parts ("comeback"), as the plan's `review_order` puts them, by default the
    ones most at risk first.
    """
    limit, budget = plan.get("review_limit"), plan.get("day_minutes")
    options: list[tuple[int, str]] = []
    if isinstance(limit, int):
        options.append((limit, "limit"))
    if isinstance(budget, int):
        options.append((max(1, math.floor(budget * 60 / per_card["review"])), "budget"))
    if not options and late:
        minutes = max(COMEBACK_LEAST, usual * ROOM) if usual else COMEBACK_MINUTES
        options.append((math.floor(minutes * 60 / per_card["review"]), "comeback"))
    if options:
        most, reason = min(options)
        if due > most:
            return most, reason
    return due, None


def new_of_day(
    plan: dict[str, Any],
    reviews: int,
    waiting: int,
    held: str | None,
    usual: float | None,
    per_card: dict[str, float],
) -> tuple[int, str | None]:
    """The new words of the day, and why they are fewer than the plan's number.

    `reviews` are the day's reviews, `waiting` the due ones over it and `held` what
    holds them back. New words wait while the learner returns after a break; over a
    limit they give way to the waiting reviews, down to none ("limit"); and they
    keep the day within the plan's minutes ("budget") or the usual ones ("minutes").
    """
    planned = int(plan["new_per_day"])
    if held == "comeback":
        return 0, "comeback" if planned else None
    count, reason = planned, None
    if waiting > 0:
        share = max(0.0, 1 - waiting / max(1.0, WAITING_STOPS * reviews))
        if math.floor(planned * share) < count:
            count, reason = math.floor(planned * share), "limit"
    budget = plan.get("day_minutes")
    if isinstance(budget, int):
        fits = _room(planned, reviews, budget, per_card)
        if fits < count:
            count, reason = fits, "budget"
    elif usual:
        fits = paced(planned, reviews, usual, per_card)
        if fits < count:
            count, reason = fits, "minutes"
    return count, reason


def days_to_catch_up(due: int, per_day: int, coming: Counter[int]) -> int:
    """About how many days the reviews left behind take at `per_day` reviews a day.

    `coming` counts the cards that become due by themselves in 1, 2, ... days.
    """
    left, days = float(due), 0
    while left > per_day and days < 365:
        left -= per_day * (1 - RETURNING)
        days += 1
        left += coming[days]
    return days + 1
