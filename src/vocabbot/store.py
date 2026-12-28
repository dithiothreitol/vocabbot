"""The learner's folder: plan, review log, flags, own words and the pointer to it.

    registers/plan.json        languages, levels, weights, limits, retention, days off
    registers/day.json         new words and reviews added to one day
    registers/shown.json       the answers revealed today, before the learner's own grades
    registers/.pending/        previews waiting for a confirm token
    registers/sync.json        the link to an account on a server and how far it reached
    log/reviews.jsonl          one row per graded answer, never rewritten
    log/decisions.md           one line per approved change of the plan or a course
    log/flags.jsonl            reported mistakes in course entries and words put aside
    log/notes.jsonl            the learner's own notes for words
    log/plan.jsonl             one row per approved change of the plan, for joining devices
    courses/<lang>/own.jsonl   the learner's own words

Files are written with LF line endings and UTF-8; the plan is replaced
atomically, the logs only grow. Rows of a log are read in the order of the
log (day, time, card) whatever their order in the file, since rows fetched
from another device go to the end of the file; conflict copies a sync service
leaves beside a log are read with it.
"""

from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any

from vocabbot import assets
from vocabbot.errors import VocabError

PLAN = "registers/plan.json"
DAY = "registers/day.json"
SHOWN = "registers/shown.json"
# what the learner added to a day: to every language of the plan, or to one of them
DAY_KINDS = ("extra_new", "extra_reviews")
DAY_LANGUAGES = ("de", "el", "en", "es", "fr", "it", "nb", "pt", "uk")
DAY_SETTINGS = (*DAY_KINDS, *(f"{kind}_{code}" for kind in DAY_KINDS for code in DAY_LANGUAGES))
PENDING = "registers/.pending"
SYNC = "registers/sync.json"
REVIEWS = "log/reviews.jsonl"
DECISIONS = "log/decisions.md"
FLAGS = "log/flags.jsonl"
NOTES = "log/notes.jsonl"
PLAN_LOG = "log/plan.jsonl"
NOTE_MAX = 500
OWN = "courses/{lang}/own.jsonl"
CONFIG = "config.json"
ZONE_NAME = re.compile(r"(?:UTC|[A-Za-z][A-Za-z0-9_+\-]*(?:/[A-Za-z0-9_+\-]+){0,2})")

LEVELS = ("a1", "a2", "b1", "b2")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DIRECTIONS = {"produce": "p", "recognize": "r"}
BASE_LANGUAGES = assets.BASES

DEFAULT_PLAN: dict[str, Any] = {
    "schema": 1,
    "base": assets.BASES[0],
    "languages": [],
    "new_per_day": 15,
    "retention": 0.9,
    "directions": ["produce"],
    "sibling_gap_days": 3,
    "sibling_distance": 5,
    "mix": "interleaved",
    # languages that learn the same words: a concept enters them on one day and its cards stand
    # side by side (families.py); empty: other words in every language, the gaps above hold.
    # A new plan of two or more languages gets all of them (plans.init_preview); a plan
    # without the setting was made before it and keeps its languages apart
    "together": [],
    "review_limit": None,
    # the minutes of a day: due reviews over them wait, new words fill what is left; empty: no limit
    "day_minutes": None,
    "days_off": [],
    "day_starts_at": 4,
    "leech_lapses": 4,
    "max_languages": 3,
    "diacritics": "strict",
    "presence": "on",
    # cards in one message of the chat session; 1 asks them one at a time
    "batch": 1,
    # a new word: asked at once as a question, as SuperMemo does, or shown first
    "new_words": "ask",
    # the order of the day's reviews: the cards most at risk of being forgotten first
    # (the planner of the Nucifraga plan), most overdue first, course order, shortest
    # interval first, or random
    "review_order": "risk",
    # a production card: the learner shows the answer and grades the recall, as SuperMemo's
    # "Check" does, or types the word and the engine grades it; "type" allows typing only
    "answer_mode": "self",
    # with "self": a word whose memory lasts fewer days than this has to be typed, so the engine
    # sees what goes wrong with it. 0 (the default) lets every card be shown. A setting of its
    # own, because an older version leaves out a setting it does not know, while an unknown
    # value of `answer_mode` would keep it from taking the plan.
    "typed_until": 0,
    # the Polish translation of a sentence: on request, as in SuperMemo, or shown with it
    "sentence_translation": "hidden",
    # the day a card comes back, with the result of an answer
    "next_review": "shown",
    # the time zone of the learning day (an IANA name); empty: the computer's own zone,
    # and on a server the server's zone
    "timezone": "",
    "parameters": {},
    "parameters_info": {},
}

# key: (type, minimum, maximum) for the numbers of the plan
NUMBERS: dict[str, tuple[type, float, float]] = {
    "new_per_day": (int, 0, 100),
    "retention": (float, 0.7, 0.97),
    "sibling_gap_days": (int, 0, 14),
    "sibling_distance": (int, 0, 20),
    "day_starts_at": (int, 0, 12),
    "leech_lapses": (int, 2, 20),
    "max_languages": (int, 1, 6),
    "batch": (int, 1, 20),
    "typed_until": (int, 0, 365),
}
# numbers that may stay empty, which means no limit: (minimum, maximum)
LIMITS = {"review_limit": (10, 1000), "day_minutes": (5, 240)}
CHOICES: dict[str, tuple[str, ...]] = {
    "mix": ("interleaved", "blocks"),
    "diacritics": ("strict", "lenient"),
    "presence": ("on", "off"),
    "new_words": ("ask", "show"),
    "review_order": ("risk", "due", "course", "interval", "random"),
    "answer_mode": ("type", "self"),
    "sentence_translation": ("shown", "hidden"),
    "next_review": ("shown", "hidden"),
}
PARAMETER_COUNT = 21


def problem(code: str, key: str = "", **params: Any) -> str:
    """A sentence about a wrong value of the plan, with the setting's name for the learner."""
    name = params.pop("name", None) or (assets.text(f"settings.{key}") if key else "")
    return assets.text(f"plan_problems.{code}", name=name, **params)


def parameter_problems(parameters: Any) -> list[str]:
    """FSRS-6 parameters of the plan: {language: 21 numbers within the bounds of py-fsrs}."""
    from vocabbot.optimize import LOWER, UPPER

    if parameters is None or parameters == {}:
        return []
    if not isinstance(parameters, dict):
        return [problem("parameters", "parameters", count=PARAMETER_COUNT)]
    problems = []
    for code, values in parameters.items():
        if (
            not isinstance(values, list)
            or len(values) != PARAMETER_COUNT
            or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in values)
        ):
            problems.append(problem("parameters", "parameters", count=PARAMETER_COUNT))
        elif any(not lo <= v <= hi for v, lo, hi in zip(values, LOWER, UPPER, strict=True)):
            name = assets.language_name(code)
            problems.append(problem("parameters_bounds", "parameters", language=name))
    return problems


def zone_problem(name: Any) -> str | None:
    """What is wrong with a time zone of the plan; None for a zone or an empty value.

    The name must be spelled exactly as in the IANA list (a system that does not
    tell capitals apart would otherwise accept a name another system refuses). A
    system without zone data at all (Windows without the tzdata package) accepts
    a name of the right form, and the day then follows the computer's own zone.
    """
    if name == "":
        return None
    if not isinstance(name, str) or not ZONE_NAME.fullmatch(name):
        return problem("timezone", "timezone")
    if name == "UTC":
        return None
    known = _zone_names()
    if not known:
        return None
    if name in known:
        return None
    spelled = next((item for item in known if item.lower() == name.lower()), None)
    if spelled:
        return problem("timezone_spelling", "timezone", value=name, spelled=spelled)
    return problem("timezone_unknown", "timezone", value=name)


_ZONES: set[str] | None = None


def _zone_names() -> set[str]:
    """The IANA names this system knows (read once per process)."""
    global _ZONES
    if _ZONES is None:
        from zoneinfo import available_timezones

        _ZONES = set(available_timezones())
    return _ZONES


def zone(name: Any) -> tzinfo | None:
    """The time zone of a name; None for an empty or unknown name."""
    if not isinstance(name, str) or not name:
        return None
    if name.upper() == "UTC":
        return timezone.utc
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return None


def config_dir() -> Path:
    override = os.environ.get("VOCABBOT_CONFIG")
    return Path(override) if override else Path.home() / ".vocabbot"


def locate(learner: str | None = None) -> Path:
    """The learner's folder: --learner, VOCABBOT_HOME, the current folder, the saved pointer.

    The current folder counts when it holds a plan, so a chat that runs in the
    learner's folder (Cowork, a project folder) needs no pointer.
    """
    if learner:
        root = Path(learner).expanduser()
    elif os.environ.get("VOCABBOT_HOME"):
        root = Path(os.environ["VOCABBOT_HOME"]).expanduser()
    elif (Path.cwd() / PLAN).is_file():
        root = Path.cwd()
    else:
        pointer = config_dir() / CONFIG
        try:
            saved = json.loads(pointer.read_text(encoding="utf-8")).get("learner")
        except (OSError, ValueError, AttributeError):
            saved = None
        if not saved:
            raise VocabError("no_learner")
        root = Path(saved)
    if not (root / PLAN).is_file():
        raise VocabError("no_plan", folder=str(root))
    return root.resolve()


def base_of(root: Path) -> str | None:
    """The base language of the plan in a folder; None without a plan that can be read."""
    try:
        plan = json.loads((root / PLAN).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    found = plan.get("base") if isinstance(plan, dict) else None
    return found if found in BASE_LANGUAGES else None


def learning_day(now: datetime, day_starts_at: int, tz: tzinfo | None = None) -> date:
    """The learning day of a moment: it starts at `day_starts_at` local time.

    Local time is the computer's, or the time zone `tz` (a server's learners).
    """
    local = now.astimezone(tz)
    if local.hour < day_starts_at:
        return (local - timedelta(days=1)).date()
    return local.date()


def iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def parse_iso(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ")


# ---------------------------------------------------------------- files


def read_jsonl(path: Path) -> tuple[list[dict[str, Any]], list[int]]:
    """Rows of a JSON-lines file and the numbers of lines that are damaged."""
    rows: list[dict[str, Any]] = []
    damaged: list[int] = []
    if not path.is_file():
        return rows, damaged
    for number, raw in enumerate(path.read_bytes().split(b"\n"), 1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            damaged.append(number)
            continue
        if isinstance(row, dict):
            rows.append(row)
        else:
            damaged.append(number)
    return rows, damaged


def dump_line(row: dict[str, Any]) -> str:
    return json.dumps(row, ensure_ascii=False, separators=(", ", ": "))


def append_jsonl(path: Path, row: dict[str, Any]) -> int:
    """Append one row; a last line cut short by a crash stays on its own line.

    Returns the number of bytes written.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    prefix = b""
    if path.is_file() and path.stat().st_size:
        with path.open("rb") as fh:
            fh.seek(-1, os.SEEK_END)
            if fh.read(1) != b"\n":
                prefix = b"\n"
    data = prefix + (dump_line(row) + "\n").encode("utf-8")
    with path.open("ab") as fh:
        fh.write(data)
        fh.flush()
        if os.environ.get("VOCABBOT_FSYNC", "1") != "0":  # the tests turn it off for speed
            os.fsync(fh.fileno())
    return len(data)


def append_lines(path: Path, lines: list[str]) -> int:
    """Append lines of text, each ended with LF; returns the bytes written."""
    if not lines:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    prefix = b""
    if path.is_file() and path.stat().st_size:
        with path.open("rb") as fh:
            fh.seek(-1, os.SEEK_END)
            if fh.read(1) != b"\n":
                prefix = b"\n"
    data = prefix + "".join(line.rstrip("\r\n") + "\n" for line in lines).encode("utf-8")
    with path.open("ab") as fh:
        fh.write(data)
        fh.flush()
        if os.environ.get("VOCABBOT_FSYNC", "1") != "0":
            os.fsync(fh.fileno())
    return len(data)


def write_text(path: Path, text: str) -> None:
    """Replace a file atomically, UTF-8 with LF line endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # one name per process and thread: a background synchronisation writes beside a session
    temporary = path.with_name(f"{path.name}.tmp-{os.getpid()}-{threading.get_ident()}")
    temporary.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))
    os.replace(temporary, path)


def dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def canonical(row: dict[str, Any]) -> str:
    """One text per row, whatever the order of its keys: what tells two rows apart."""
    return json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def log_order(row: dict[str, Any]) -> tuple[str, str, str]:
    """The order of the review log: day, time, card (book.order_key for any row)."""
    day, ts, card = row.get("day"), row.get("ts"), row.get("card")
    if isinstance(day, str) and isinstance(ts, str):
        return (day, ts, card if isinstance(card, str) else "")
    return ("", "", "")


def read_joined(path: Path, copies: list[Path]) -> tuple[list[dict[str, Any]], list[int]]:
    """Rows of a log and of its conflict copies, each row once; damaged lines of the main file."""
    rows, damaged = read_jsonl(path)
    if not copies:
        return rows, damaged
    seen = {canonical(row) for row in rows}
    for copy in copies:
        for row in read_jsonl(copy)[0]:
            key = canonical(row)
            if key not in seen:
                seen.add(key)
                rows.append(row)
    return rows, damaged


def copies_of(root: Path, relative: str) -> list[Path]:
    """The conflict copies of one log of the folder."""
    main = root / relative
    stem, suffix = main.name.rsplit(".", 1)
    return [
        p
        for p in conflict_copies(root)
        if p.parent == main.parent and p.name.startswith(stem) and p.name.endswith("." + suffix)
    ]


def conflict_copies(root: Path) -> list[Path]:
    """Copies a sync service left next to a file it could not merge."""
    found: list[Path] = []
    checks = [(root / "registers", "plan", ".json"), (root / "log", "reviews", ".jsonl")]
    checks.append((root / "log", "flags", ".jsonl"))
    checks.append((root / "log", "notes", ".jsonl"))
    checks.append((root / "log", "plan", ".jsonl"))
    courses = root / "courses"
    if courses.is_dir():
        checks += [
            (folder, "own", ".jsonl") for folder in sorted(courses.iterdir()) if folder.is_dir()
        ]
    for folder, stem, suffix in checks:
        if not folder.is_dir():
            continue
        for item in sorted(folder.iterdir()):
            name = item.name
            if (
                item.is_file()
                and name.startswith(stem)
                and name.endswith(suffix)
                and name != stem + suffix
            ):
                found.append(item)
    return found


# ---------------------------------------------------------------- plan


def parse_levels(text: str) -> list[str]:
    """'a1-b1' -> [a1, a2, b1]; 'a1,b1' -> [a1, b1]; 'a2' -> [a2]."""
    text = text.strip().lower()
    if "-" in text:
        first, _, last = text.partition("-")
        if first not in LEVELS or last not in LEVELS or LEVELS.index(first) > LEVELS.index(last):
            raise VocabError("bad_levels", value=text)
        return list(LEVELS[LEVELS.index(first) : LEVELS.index(last) + 1])
    levels = [part.strip() for part in text.split(",") if part.strip()]
    if not levels or any(level not in LEVELS for level in levels):
        raise VocabError("bad_levels", value=text)
    return sorted(set(levels), key=LEVELS.index)


def parse_language(text: str) -> dict[str, Any]:
    """'de:a1-a2:2' -> {code: de, levels: [a1, a2], weight: 2}."""
    parts = text.strip().split(":")
    if len(parts) not in (2, 3) or not parts[0]:
        raise VocabError("bad_language_spec", value=text)
    weight = 1
    if len(parts) == 3:
        try:
            weight = int(parts[2])
        except ValueError:
            raise VocabError("bad_language_spec", value=text) from None
    return {"code": parts[0].lower(), "levels": parse_levels(parts[1]), "weight": weight}


def plan_problems(plan: dict[str, Any], installed: dict[str, list[str]]) -> list[str]:
    """What is wrong with a plan; `installed` maps a course language to its levels."""
    problems: list[str] = []
    if plan.get("schema") != 1:
        problems.append(problem("options", "schema", options="1"))
    if plan.get("base") not in BASE_LANGUAGES:
        problems.append(problem("options", "base", options=", ".join(BASE_LANGUAGES)))
    for key, (kind, low, high) in NUMBERS.items():
        value = plan.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            problems.append(problem("number", key))
        elif kind is int and not isinstance(value, int):
            problems.append(problem("whole", key))
        elif not low <= value <= high:
            scale = "{:.0%}" if key == "retention" else "{:g}"
            problems.append(problem("between", key, low=scale.format(low), high=scale.format(high)))
    for key, options in CHOICES.items():
        if plan.get(key) not in options:
            problems.append(problem("options", key, options=", ".join(options)))
    problems += parameter_problems(plan.get("parameters"))
    zone_issue = zone_problem(plan.get("timezone", ""))
    if zone_issue:
        problems.append(zone_issue)
    for key, (low, high) in LIMITS.items():
        limit = plan.get(key)
        if limit is not None and (
            isinstance(limit, bool) or not isinstance(limit, int) or not low <= limit <= high
        ):
            problems.append(problem("limit", key, low=low, high=high))
    directions = plan.get("directions")
    if (
        not isinstance(directions, list)
        or not directions
        or any(d not in DIRECTIONS for d in directions)
    ):
        problems.append(problem("options", "directions", options=", ".join(DIRECTIONS)))
    together = plan.get("together", [])
    if not isinstance(together, list) or any(
        not isinstance(code, str) or not code.isalpha() or len(code) != 2 for code in together
    ):
        problems.append(problem("together", "together"))
    days_off = plan.get("days_off")
    if (
        not isinstance(days_off, list)
        or any(d not in WEEKDAYS for d in days_off)
        or len(set(days_off)) > 6
    ):
        problems.append(problem("days_off", "days_off", options=", ".join(WEEKDAYS)))
    languages = plan.get("languages")
    if not isinstance(languages, list) or not languages:
        problems.append(problem("no_languages"))
        return problems
    max_languages = plan.get("max_languages", 3)
    if isinstance(max_languages, int) and len(languages) > max_languages:
        problems.append(problem("too_many_languages", count=len(languages), max=max_languages))
    seen: set[str] = set()
    for item in languages:
        code = item.get("code") if isinstance(item, dict) else None
        if not isinstance(code, str):
            problems.append(problem("language_code"))
            continue
        name = assets.language_name(code) if code in assets.known_languages() else code
        if code in seen:
            problems.append(problem("language_twice", name=name))
        seen.add(code)
        if code == plan.get("base"):
            problems.append(problem("language_base", name=name))
        if code not in installed:
            found = ", ".join(sorted(installed)) or assets.text("plan.none")
            problems.append(problem("no_course", name=name, installed=found))
            continue
        levels = item.get("levels")
        if (
            not isinstance(levels, list)
            or not levels
            or any(level not in LEVELS for level in levels)
        ):
            problems.append(problem("levels", name=name, options=", ".join(LEVELS)))
        else:
            missing = [level for level in levels if level not in installed[code]]
            if missing:
                problems.append(
                    problem(
                        "level_missing",
                        name=name,
                        levels=", ".join(missing),
                        installed=", ".join(installed[code]),
                    )
                )
        weight = item.get("weight", 1)
        if isinstance(weight, bool) or not isinstance(weight, int) or not 1 <= weight <= 5:
            problems.append(problem("weight", name=name))
        if not isinstance(item.get("paused", False), bool):
            problems.append(problem("paused", name=name))
    return problems


def complete_plan(plan: dict[str, Any]) -> dict[str, Any]:
    """The plan with defaults for keys it does not set."""
    out = dict(DEFAULT_PLAN)
    out.update(plan)
    out["languages"] = [
        {
            "code": item["code"],
            "levels": item["levels"],
            "weight": item.get("weight", 1),
            "paused": item.get("paused", False),
        }
        for item in plan.get("languages", [])
        if isinstance(item, dict) and "code" in item and "levels" in item
    ]
    return out


# ---------------------------------------------------------------- the folder


def _stat_key(path: Path) -> tuple[int, int, int] | None:
    """What changes with every change of a file: its size, its time and, when it is replaced
    as a whole (`write_text`), the file itself."""
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    return (st.st_size, st.st_mtime_ns, st.st_ino)


def _by_time(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows of reports or notes in the order of time, where the last row of an entry holds."""
    return sorted(rows, key=lambda row: str(row.get("ts", "")))


@dataclass
class Learner:
    """One learner's folder.

    The review log is read once per process and kept in memory in the order of
    the log; rows this process appends are added to that copy, and any other
    change of the file or of its conflict copies makes the next read start
    again from the files. The plan is read again when its file changes. The
    server keeps the objects of its accounts between calls, so nothing here may
    outlive a change of the files it came from.
    """

    root: Path
    _plan: dict[str, Any] | None = field(default=None, repr=False)
    _plan_key: tuple[Any, ...] | None = field(default=None, repr=False)
    _rows: list[dict[str, Any]] | None = field(default=None, repr=False)
    _damaged: list[int] = field(default_factory=list, repr=False)
    _rows_key: tuple[Any, ...] | None = field(default=None, repr=False)
    _latest: tuple[str, str] = field(default=("", ""), repr=False)
    # how many times the log was read from the files: what is computed from its rows holds
    # until the next such reading, because rows added in this process only join at the end
    readings: int = field(default=0, repr=False)
    cache: dict[str, Any] = field(default_factory=dict, repr=False)

    def path(self, relative: str) -> Path:
        return self.root / relative

    def plan(self) -> dict[str, Any]:
        """The plan with the defaults of missing settings (do not change the dict)."""
        path = self.path(PLAN)
        key = _stat_key(path)
        if self._plan is None or key != self._plan_key:
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise VocabError("plan_unreadable", detail=str(exc)) from None
            if not isinstance(raw, dict):
                raise VocabError("plan_unreadable", detail="not an object")
            self._plan, self._plan_key = complete_plan(raw), key
        return self._plan

    def forget(self) -> None:
        """Read the plan and the log again from the files (after a synchronisation)."""
        self._plan = None
        self._rows = None
        self.cache.clear()

    def zone(self) -> tzinfo | None:
        """The time zone of the plan's learning day; None: the computer's own zone."""
        return zone(self.plan().get("timezone", ""))

    def _log_key(self) -> tuple[Any, ...]:
        copies = copies_of(self.root, REVIEWS)
        return (_stat_key(self.path(REVIEWS)), *((str(p), _stat_key(p)) for p in copies))

    def rows(self) -> tuple[list[dict[str, Any]], list[int]]:
        """Rows of the review log in its order (do not change the list) and damaged line numbers.

        Rows of conflict copies of the log count as rows of the log.
        """
        key = self._log_key()
        if self._rows is None or key != self._rows_key:
            rows, self._damaged = read_joined(
                self.path(REVIEWS), list(copies_of(self.root, REVIEWS))
            )
            self._rows = sorted(rows, key=log_order)
            self._rows_key = key
            self._latest = (
                max((str(r["day"]) for r in rows if isinstance(r.get("day"), str)), default=""),
                max((str(r["ts"]) for r in rows if isinstance(r.get("ts"), str)), default=""),
            )
            self.readings += 1
        return self._rows, self._damaged

    def size(self) -> int:
        """The rows of the log held in memory now."""
        return len(self._rows) if self._rows is not None else 0

    def latest(self) -> tuple[str, str]:
        """The last learning day and the last time of the log ("" for an empty log)."""
        self.rows()
        return self._latest

    def today(self, now: datetime, tz: tzinfo | None = None) -> date:
        """The learning day of `now` in the plan's time zone, or in `tz` for a plan without one.

        After a move to a time zone further west the calendar shows a day the log has already
        left. The day of the last answer then goes on, so the session accepts answers and no
        row stands before an earlier one. A log further ahead means a wrong clock, not a move.
        """
        day = learning_day(now, int(self.plan()["day_starts_at"]), self.zone() or tz)
        last, _ = self.latest()
        following = day + timedelta(days=1)
        return following if last == following.isoformat() else day

    def append_review(self, row: dict[str, Any]) -> None:
        """Append a row; it is the latest of the log, so the copy in memory stays in order."""
        path = self.path(REVIEWS)
        current = self._rows is not None and self._log_key() == self._rows_key
        before = _stat_key(path)
        written = append_jsonl(path, row)
        after = _stat_key(path)
        if (
            current
            and self._rows is not None
            and not self._damaged
            and after is not None
            and after[0] == (before[0] if before else 0) + written
            and (not self._rows or log_order(self._rows[-1]) <= log_order(row))
        ):
            self._rows.append(row)
            self._rows_key = self._log_key()
            day, stamp = self._latest
            self._latest = (max(day, str(row["day"])), max(stamp, str(row["ts"])))
        else:
            self._rows = None

    def flags(self) -> list[dict[str, Any]]:
        return _by_time(read_joined(self.path(FLAGS), copies_of(self.root, FLAGS))[0])

    def flag_states(self, before: date | None = None) -> dict[str, str]:
        """Entries out of the queue: "report" (a mistake reported) or "skip" (put aside).

        The last row of an entry holds; a row with `clear` brings the entry back. With
        `before` the entries put aside on that learning day do not count, so they are the
        ones out of the queue all day (a row without a day, which programs before
        1.0.0-rc.21 wrote, is taken as an earlier one).
        """
        state: dict[str, str] = {}
        limit = before.isoformat() if before is not None else None
        for row in self.flags():
            entry = row.get("entry")
            if not isinstance(entry, str):
                continue
            if row.get("clear", False):
                state.pop(entry, None)
            elif limit is None or str(row.get("day") or "") < limit:
                state[entry] = "skip" if row.get("skip") else "report"
        return state

    def suspended(self) -> set[str]:
        """Entries the learner reported as wrong or put aside, and has not brought back."""
        return set(self.flag_states())

    def skipped(self) -> set[str]:
        """Entries the learner put aside without reporting a mistake."""
        return {entry for entry, kind in self.flag_states().items() if kind == "skip"}

    def notes(self) -> dict[str, str]:
        """The learner's notes by entry: the last row of an entry holds, `clear` removes it."""
        notes: dict[str, str] = {}
        for row in _by_time(read_joined(self.path(NOTES), copies_of(self.root, NOTES))[0]):
            entry = row.get("entry")
            if not isinstance(entry, str):
                continue
            text = row.get("note")
            if row.get("clear") or not isinstance(text, str) or not text.strip():
                notes.pop(entry, None)
            else:
                notes[entry] = text
        return notes

    def day_register(self) -> dict[str, Any]:
        """registers/day.json: the day and what the learner added to it, or an empty dict."""
        try:
            data = json.loads(self.path(DAY).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def added(self, day: date) -> dict[str, int]:
        """What the learner added to the day, by the names of DAY_SETTINGS.

        `extra_new` holds new words on top of the plan's number and `extra_reviews`
        reviews (due ones over the limit, then later ones), for every language of the
        plan; the same names with a language (`extra_new_de`) hold those of that one.
        """
        data = self.day_register()
        if data.get("day") != day.isoformat():
            return {}
        return {
            name: value
            for name in DAY_SETTINGS
            if isinstance(value := data.get(name), int)
            and not isinstance(value, bool)
            and value > 0
        }

    def extra_new(self, day: date) -> int:
        """New words the learner added to the day, on top of the plan's number."""
        return self.added(day).get("extra_new", 0)

    def extra_reviews(self, day: date) -> int:
        """Reviews the learner added to the day: due ones over the limit, then later ones."""
        return self.added(day).get("extra_reviews", 0)

    def add(self, day: date, kind: str, count: int, lang: str | None = None) -> None:
        """Set how many new words or reviews (`kind`) the learner added, to one language
        or to the whole plan."""
        name = kind if lang is None else f"{kind}_{lang}"
        if name not in DAY_SETTINGS:
            raise ValueError(f"unknown setting of a day: {name}")
        kept = {**self.added(day), name: count}
        kept = {key: number for key, number in kept.items() if number > 0}
        write_text(self.path(DAY), dump_json({"day": day.isoformat(), **kept}))

    def shown(self, day: date) -> dict[str, int]:
        """The cards whose answer was revealed on the day: the number of the question each
        reveal belongs to. A device keeps its own file; it is not synchronised."""
        try:
            data = json.loads(self.path(SHOWN).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict) or data.get("day") != day.isoformat():
            return {}
        cards = data.get("cards")
        return dict(cards) if isinstance(cards, dict) else {}

    def note_shown(self, day: date, card: str, turn: int) -> None:
        """Remember that the learner has seen the answer to this question of the card."""
        cards = {**self.shown(day), card: turn}
        write_text(self.path(SHOWN), dump_json({"day": day.isoformat(), "cards": cards}))

    def own_path(self, lang: str) -> Path:
        return self.path(OWN.format(lang=lang))
