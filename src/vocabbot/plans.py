"""Creating and changing a learner's plan, always as a preview first."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from itertools import combinations
from pathlib import Path
from typing import Any

from vocabbot import assets, families, gate, store
from vocabbot.courses import Catalog
from vocabbot.errors import VocabError

INT_KEYS = (
    "new_per_day",
    "sibling_gap_days",
    "sibling_distance",
    "day_starts_at",
    "leech_lapses",
    "max_languages",
    "batch",
    "typed_until",
)


# the settings the plan shows, in this order; the others appear only when they change
SHOWN = (
    "base",
    "new_per_day",
    "retention",
    "directions",
    "mix",
    "sibling_gap_days",
    "together",
    "review_limit",
    "day_minutes",
    "days_off",
    "day_starts_at",
    "diacritics",
    "presence",
    "batch",
    "new_words",
    "review_order",
    "answer_mode",
    "typed_until",
    "sentence_translation",
    "next_review",
    "timezone",
    "parameters",
)


def value_text(key: str, value: Any) -> str:
    """A value of a setting as the learner reads it."""
    if key == "retention":
        return f"{round(float(value) * 100)}%"
    if key == "sibling_gap_days":
        return assets.text("plan.days", value=value)
    if key == "day_starts_at":
        return assets.text("plan.hour", value=value)
    if key == "typed_until":
        return assets.text("plan.typed_until" if value else "plan.typed_until_off", value=value)
    if key == "timezone":
        return str(value) if value else assets.text("plan.timezone_local")
    if key == "base":
        return assets.language_name(str(value))
    if key in store.CHOICES:
        return assets.text(f"{key}.{value}")
    names: list[str]
    if key in ("directions", "days_off"):
        group = "directions" if key == "directions" else "weekdays"
        names = [assets.text(f"{group}.{item}") for item in value or []]
    elif key == "together":
        names = [assets.language_name(code) for code in value or []]
        if not names:
            return assets.text("plan.together_none")
        return assets.text("plan.together_same", languages=", ".join(names))
    elif key == "parameters":
        names = [assets.language_name(code) for code in value or []]
        return ", ".join(names) or assets.text("plan.parameters_default")
    else:
        names = [] if value is None else [str(value)]
    return ", ".join(names) or assets.text("plan.none")


def describe(plan: dict[str, Any]) -> list[str]:
    """The plan in a few lines of the base language."""
    lines = []
    for item in plan["languages"]:
        state = assets.text("plan.paused") if item.get("paused") else ""
        lines.append(
            assets.text(
                "plan.language_line",
                name=assets.language_name(item["code"]),
                code=item["code"],
                levels=", ".join(level.upper() for level in item["levels"]),
                weight=item.get("weight", 1),
                state=state,
            ).rstrip()
        )
    for key in SHOWN:
        if key == "typed_until" and plan.get("answer_mode") == "type":
            continue  # every word is typed
        if key == "together" and len(plan["languages"]) < 2:
            continue  # one language has no other to share its words with
        value = value_text(key, plan.get(key, store.DEFAULT_PLAN[key]))
        lines.append(assets.text("plan.setting", name=assets.text(f"settings.{key}"), value=value))
    return lines


def level_range(levels: list[str]) -> str:
    """The levels of a language in capitals, neighbours as a range: "A1–B1", "A1, B2"."""
    indexes = [store.LEVELS.index(level) for level in levels]
    if len(levels) > 1 and indexes == list(range(indexes[0], indexes[-1] + 1)):
        return f"{levels[0]}–{levels[-1]}".upper()
    return ", ".join(levels).upper()


def words_text(plan: dict[str, Any]) -> str:
    """Whether the languages of a plan learn the same words, as the learner reads it."""
    team = families.team(plan)
    if not team:
        return assets.text("plan.first_words_other")
    words = max(1, int(plan["new_per_day"]) // len(team)) if plan["new_per_day"] else 0
    levels = [set(item["levels"]) for item in plan["languages"] if item["code"] in team]
    if not any(one & other for one, other in combinations(levels, 2)):
        return assets.text("plan.first_words_apart")
    if families.everywhere(plan) and words and _same_levels(plan):
        return assets.text("plan.first_words_same_count", words=words, languages=len(team))
    if families.everywhere(plan):
        return assets.text("plan.first_words_same")
    names = ", ".join(assets.language_name(code) for code in team)
    return assets.text("plan.first_words_some", languages=names)


def _same_levels(plan: dict[str, Any]) -> bool:
    """Every active language has the same levels, so the set has the same words in each."""
    levels = [item["levels"] for item in plan["languages"] if not item.get("paused")]
    return all(item == levels[0] for item in levels)


def overview(
    learner: store.Learner, catalog: Catalog, plan: dict[str, Any], now: datetime
) -> list[str]:
    """A new plan in a few lines: what it teaches, the time it takes and when it ends."""
    from vocabbot import progress

    day = store.learning_day(now, int(plan["day_starts_at"]), store.zone(plan.get("timezone", "")))
    coming = progress.forecast(learner, catalog, day, FIRST_DAYS, plan=plan)
    working = [row["minutes"] for row in coming["days"] if not row.get("off")]
    names = [
        f"{assets.language_name(item['code'])} {level_range(item['levels'])}"
        for item in plan["languages"]
    ]
    lines = [
        assets.text("plan.first_languages", languages=", ".join(names)),
        assets.text(
            "plan.first_day",
            count=plan["new_per_day"],
            days_off=value_text("days_off", plan["days_off"]),
        ),
    ]
    if len(plan["languages"]) >= 2:
        lines.append(words_text(plan))
    if plan["new_per_day"] and working:
        first, later = working[:FIRST_WEEK], working[-FIRST_WEEK:]
        lines.append(
            assets.text(
                "plan.first_minutes",
                first=max(1, round(sum(first) / len(first))),
                later=max(1, round(sum(later) / len(later))),
            )
        )
        ends = []
        for item in plan["languages"]:
            dates = coming["levels_complete"].get(item["code"], {})
            if set(item["levels"]) <= set(dates):
                last = date.fromisoformat(max(dates[level] for level in item["levels"]))
                ends.append(
                    assets.text(
                        "plan.first_end_line",
                        day=last.day,
                        month=assets.text(f"months_genitive.{last.month}"),
                        year=last.year,
                        name=assets.language_name(item["code"]),
                    )
                )
        if ends:
            lines.append(assets.text("plan.first_end", ends=", ".join(ends)))
    return lines


def plan_copies(root: Path) -> list[Path]:
    """Conflict copies of registers/plan.json (copies of the plan's history count as rows)."""
    return [p for p in store.conflict_copies(root) if p.parent.name == "registers"]


def _check(plan: dict[str, Any], catalog: Catalog) -> None:
    problems = store.plan_problems(plan, catalog.installed())
    if problems:
        raise VocabError("plan_invalid", problems=problems, detail="; ".join(problems))


def init_preview(
    folder: Path,
    languages: list[str],
    new_per_day: int,
    catalog: Catalog,
    now: datetime,
    base: str = "pl",
    assignments: list[str] | None = None,
    *,
    pending: Path | None = None,
    pointer: bool = True,
) -> dict[str, Any]:
    """Preview of a new learner folder with its plan and the pointer to it.

    `assignments` are further settings in the form of `plan set` (days_off=sun).
    `pending` names the folder where the preview waits (by default ~/.vocabbot/pending),
    and `pointer=False` leaves out the pointer, as a server with many learners does.
    Beside the full `preview`, `overview` tells the plan in a few lines (see there).
    A plan of two or more languages teaches the same words in all of them unless the
    settings say otherwise (`together`).
    """
    folder = folder.expanduser().resolve()
    if (folder / store.PLAN).exists():
        raise VocabError("plan_exists", folder=str(folder))
    plan = store.complete_plan(
        {
            "base": base,
            "new_per_day": new_per_day,
            "languages": [store.parse_language(s) for s in languages],
        }
    )
    for assignment in assignments or []:
        _apply(plan, assignment)
    _share_words(None, plan, assignments or [])
    _check(plan, catalog)
    changes = [
        gate.Change(folder / store.PLAN, "write", store.dump_json(plan)),
        history_change(folder, None, plan, now),
    ]
    # logs the folder already holds (an account's rows a plan could not be made for) stay
    if not (folder / store.REVIEWS).exists():
        changes.append(gate.Change(folder / store.REVIEWS, "write", ""))
    if not (folder / store.DECISIONS).exists():
        changes.append(
            gate.Change(
                folder / store.DECISIONS, "write", assets.text("gate.decisions_header") + "\n\n"
            )
        )
    if pointer:
        # the pointer is a convenience: a sandbox may forbid writing outside the folder
        changes.append(
            gate.Change(
                store.config_dir() / store.CONFIG,
                "write",
                store.dump_json({"learner": str(folder)}),
                optional=True,
            )
        )
    lines = [assets.text("plan.init_folder", folder=str(folder)), *describe(plan)]
    summary = assets.text(
        "plan.init_summary", languages=", ".join(i["code"] for i in plan["languages"])
    )
    short = overview(store.Learner(folder), catalog, plan, now)

    def waiting_in(place: Path) -> dict[str, Any]:
        kept = gate.preview(place, summary, lines, changes, now, folder / store.DECISIONS)
        return {"overview": short, **kept}

    if pending is not None:
        return waiting_in(pending)
    try:
        return waiting_in(store.config_dir() / "pending")
    except OSError:
        # a sandbox that allows writing only in the working folder: wait in the new folder
        return waiting_in(folder / store.PENDING)


def _value(key: str, raw: str) -> Any:
    raw = raw.strip()
    if key in INT_KEYS:
        try:
            return int(raw)
        except ValueError:
            raise VocabError("bad_value", key=key, value=raw) from None
    if key == "retention":
        try:
            # "85%", "0.85" and, as Polish writes it, "0,85"
            value = float(raw.replace(",", ".").rstrip("% ")) / (100 if raw.endswith("%") else 1)
        except ValueError:
            raise VocabError("bad_value", key=key, value=raw) from None
        return value
    if key in ("review_limit", "day_minutes"):
        if raw.lower() in ("none", "brak", ""):
            return None
        try:
            return int(raw)
        except ValueError:
            raise VocabError("bad_value", key=key, value=raw) from None
    if key in ("days_off", "directions"):
        if raw.lower() in ("none", "brak", ""):
            return []
        return [part.strip().lower() for part in raw.split(",") if part.strip()]
    if key in store.CHOICES or key == "base":
        return raw.lower()
    if key == "timezone":
        if raw.lower() in ("none", "brak", "local", ""):
            return ""
        return "UTC" if raw.upper() == "UTC" else raw
    if key == "parameters":
        if raw.lower() not in ("default", "fsrs6", "none"):
            raise VocabError("bad_value", key=key, value=raw)
        return {}
    raise VocabError("unknown_key", key=key)


def _together(plan: dict[str, Any], raw: str) -> list[str]:
    """The languages learned by families: `none`, `all` or at least two codes of the plan."""
    value = raw.strip().lower()
    codes = [item["code"] for item in plan["languages"]]
    if value in ("none", "brak", "off", ""):
        return []
    if value in ("all", "wszystkie"):
        chosen = list(codes)
    else:
        chosen = list(dict.fromkeys(part.strip() for part in value.split(",") if part.strip()))
    for code in chosen:
        if code not in codes:
            raise VocabError("lang_not_in_plan", card="", lang=code)
    if len(chosen) < 2:
        raise VocabError("together_too_few")
    return [code for code in codes if code in chosen]


def _share_words(old: dict[str, Any] | None, new: dict[str, Any], assignments: list[str]) -> None:
    """The same words in a language that joins the plan, unless the change says otherwise.

    A new plan of several languages, a plan that gets its second one, and a plan whose
    languages all share their words keep one list for all of them; a plan with other words
    in every language, or with a set of some of them, stays as it is.
    """
    if any(assignment.partition("=")[0].strip() == "together" for assignment in assignments):
        return
    before = [item["code"] for item in old["languages"]] if old is not None else []
    codes = [item["code"] for item in new["languages"]]
    if len(codes) < 2 or set(codes) <= set(before):
        return
    if len(before) < 2 or (old is not None and families.everywhere(old)):
        new["together"] = codes


def _apply(plan: dict[str, Any], assignment: str) -> None:
    key, sep, raw = assignment.partition("=")
    key = key.strip()
    if not sep or not key:
        raise VocabError("bad_assignment", value=assignment)
    if key == "together":
        plan["together"] = _together(plan, raw)
        return
    if not key.startswith("lang."):
        plan[key] = _value(key, raw)
        if key == "parameters":
            plan["parameters_info"] = {}
        return
    parts = key.split(".")
    code = parts[1].lower() if len(parts) > 1 else ""
    languages: list[dict[str, Any]] = plan["languages"]
    item = next((lang for lang in languages if lang["code"] == code), None)
    value = raw.strip().lower()
    if len(parts) == 2:
        if value == "off":
            if item is None:
                raise VocabError("lang_not_in_plan", card="", lang=code)
            languages.remove(item)
            # a language that leaves the plan leaves its families; one language is no set
            left = [other for other in plan.get("together") or [] if other != code]
            plan["together"] = left if len(left) >= 2 else []
        elif value in ("paused", "active"):
            if item is None:
                raise VocabError("lang_not_in_plan", card="", lang=code)
            item["paused"] = value == "paused"
        else:
            spec = store.parse_language(f"{code}:{value}")
            if item is None:
                languages.append({**spec, "paused": False})
            else:
                item.update(spec)
        return
    if item is None:
        raise VocabError("lang_not_in_plan", card="", lang=code)
    field = parts[2] if len(parts) == 3 else ""
    if field == "weight":
        try:
            item["weight"] = int(value)
        except ValueError:
            raise VocabError("bad_value", key=key, value=raw) from None
    elif field == "levels":
        item["levels"] = store.parse_levels(value)
    elif field == "paused":
        if value not in ("true", "false", "tak", "nie"):
            raise VocabError("bad_value", key=key, value=raw)
        item["paused"] = value in ("true", "tak")
    else:
        raise VocabError("unknown_key", key=key)


def _diff(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """What a change does to the plan, one sentence for a setting or a language."""
    lines = []
    for key, default in store.DEFAULT_PLAN.items():
        if key in ("languages", "parameters_info") or old.get(key) == new.get(key):
            continue
        lines.append(
            assets.text(
                "plan.change",
                name=assets.text(f"settings.{key}"),
                old=value_text(key, old.get(key, default)),
                new=value_text(key, new.get(key, default)),
            )
        )
    old_langs = {item["code"]: item for item in old["languages"]}
    new_langs = {item["code"]: item for item in new["languages"]}
    for code in [*old_langs, *(c for c in new_langs if c not in old_langs)]:
        before, after = old_langs.get(code), new_langs.get(code)
        if before == after:
            continue
        name = assets.language_name(code)
        if after is None and before is not None:
            lines.append(assets.text("plan.language_off", name=name, old=_state(before)))
        elif before is None and after is not None:
            lines.append(assets.text("plan.language_new", name=name, new=_state(after)))
        elif before is not None and after is not None:
            lines.append(
                assets.text("plan.change", name=name, old=_state(before), new=_state(after))
            )
    return lines


def _state(item: dict[str, Any]) -> str:
    return assets.text(
        "plan.language_state",
        levels=", ".join(level.upper() for level in item["levels"]),
        weight=item.get("weight", 1),
        paused=assets.text("plan.language_paused") if item.get("paused") else "",
    )


def fit_preview(learner: store.Learner, catalog: Catalog, now: datetime) -> dict[str, Any]:
    """Preview of FSRS-6 parameters fitted to the log, for the languages where they win.

    A language gets parameters of its own only when, on the later part of the
    log, they predict the reviews better than FSRS-6 with its defaults
    (replay.compare); the other languages keep FSRS-6.
    """
    from vocabbot import replay

    if plan_copies(learner.root):
        raise VocabError("conflict_copies")
    old = learner.plan()
    rows, _ = learner.rows()
    codes = [item["code"] for item in old["languages"]]
    found = replay.fit_languages(rows, codes)
    new = copy.deepcopy(old)
    new["parameters"] = {code: info["parameters"] for code, info in found.items()}
    new["parameters_info"] = {
        code: {k: v for k, v in info.items() if k != "parameters"} for code, info in found.items()
    }
    _check(new, catalog)
    if new["parameters"] == (old.get("parameters") or {}):
        raise VocabError("no_better_fit")
    lines = []
    for code in codes:
        name = assets.language_name(code)
        if code in found:
            info = found[code]
            lines.append(
                assets.text(
                    "plan.fit_line",
                    name=name,
                    reviews=info["reviews"],
                    loss=f"{info['log_loss']:.3f}",
                    base=f"{info['log_loss_fsrs6']:.3f}",
                )
            )
        else:
            lines.append(assets.text("plan.fit_default", name=name))
    summary = assets.text(
        "plan.fit_summary",
        languages=", ".join(assets.language_name(code) for code in found) or "-",
    )
    return gate.preview(
        learner.path(store.PENDING),
        summary,
        lines,
        [
            gate.Change(learner.path(store.PLAN), "write", store.dump_json(new)),
            history_change(learner.root, old, new, now),
        ],
        now,
        learner.path(store.DECISIONS),
    )


# ---------------------------------------------------------------- the plan's history
#
# Every approved change of the plan adds a row to log/plan.jsonl: its time and the
# settings it set. Devices joined to one account join these rows like any log, and
# the plan is the last value of every setting (`fold`), so a change made on one
# device and another change made on a second device both hold.


def history_rows(root: Path) -> list[dict[str, Any]]:
    """The valid rows of the plan's history (with its conflict copies), in the order of time."""
    rows, _ = store.read_joined(root / store.PLAN_LOG, store.copies_of(root, store.PLAN_LOG))
    good = [row for row in rows if valid_history_row(row)]
    return sorted(good, key=lambda row: str(row["ts"]))


def _language_ok(item: Any) -> bool:
    return (
        isinstance(item, dict)
        and isinstance(item.get("code"), str)
        and isinstance(item.get("levels"), list)
        and all(isinstance(level, str) for level in item["levels"])
    )


def _setting_ok(key: str, value: Any) -> bool:
    """A value of a known setting has the type the plan needs (its range is checked later)."""
    if key == "languages":
        return isinstance(value, list) and all(_language_ok(item) for item in value)
    if key in ("days_off", "directions", "together"):
        return isinstance(value, list) and all(isinstance(item, str) for item in value)
    if key in ("review_limit", "day_minutes"):
        return value is None or (isinstance(value, int) and not isinstance(value, bool))
    if key in ("parameters", "parameters_info"):
        return isinstance(value, dict)
    if key in store.NUMBERS or key == "schema":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, str)


def valid_history_row(row: Any) -> bool:
    """A row of the history this version can apply.

    Settings this version does not know are kept for newer versions and left out
    of the plan here, so devices on different versions keep each other's rows.
    """
    if not isinstance(row, dict) or not isinstance(row.get("ts"), str):
        return False
    try:
        store.parse_iso(row["ts"])
    except ValueError:
        return False
    settings = row.get("set")
    unset = row.get("unset", [])
    langs = row.get("langs", {})
    return (
        isinstance(settings, dict)
        and all(
            _setting_ok(key, value) for key, value in settings.items() if key in store.DEFAULT_PLAN
        )
        and isinstance(unset, list)
        and all(isinstance(key, str) for key in unset)
        and isinstance(langs, dict)
        and all(
            item is None or (_language_ok(item) and item["code"] == code)
            for code, item in langs.items()
        )
    )


def fold(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The plan the history gives: the last value of every setting; None without rows.

    A change of one language (`langs`) changes only that language, so changes of
    two languages made on two devices both hold.
    """
    plan: dict[str, Any] = {}
    for row in sorted(rows, key=lambda r: str(r["ts"])):
        for key, value in row["set"].items():
            if key in store.DEFAULT_PLAN:
                plan[key] = copy.deepcopy(value)
        for key in row.get("unset", []):
            plan.pop(key, None)
        for code, item in row.get("langs", {}).items():
            languages = [dict(entry) for entry in plan.get("languages", []) if _language_ok(entry)]
            at = next((i for i, entry in enumerate(languages) if entry["code"] == code), None)
            if item is None:
                if at is not None:
                    languages.pop(at)
            elif at is not None:
                languages[at] = copy.deepcopy(item)
            else:
                languages.append(copy.deepcopy(item))
            plan["languages"] = languages
    return plan or None


def change_row(
    old: dict[str, Any] | None, new: dict[str, Any], now: datetime
) -> dict[str, Any] | None:
    """The row of one change: the settings whose value changed (all of them for a new plan).

    A change of the languages is kept per language (`langs`: the language as it
    is now, or None for a language taken out).
    """
    settings = {
        key: copy.deepcopy(value)
        for key, value in new.items()
        if (old is None or key not in old or old[key] != value)
        and (old is None or key != "languages")
    }
    unset = sorted(key for key in (old or {}) if key not in new)
    langs: dict[str, Any] = {}
    if old is not None:
        before = {i["code"]: i for i in old.get("languages", []) if _language_ok(i)}
        after = {i["code"]: i for i in new.get("languages", []) if _language_ok(i)}
        for code, item in after.items():
            if before.get(code) != item:
                langs[code] = copy.deepcopy(item)
        for code in before:
            if code not in after:
                langs[code] = None
    if not settings and not unset and not langs:
        return None
    row: dict[str, Any] = {"ts": store.iso(now), "set": settings}
    if unset:
        row["unset"] = unset
    if langs:
        row["langs"] = langs
    return row


def base_row(root: Path, before: datetime | None = None) -> dict[str, Any] | None:
    """A first row for a plan saved before its history began: the whole plan at its time.

    With `before`, the row comes before that moment (the change that follows it).
    """
    path = root / store.PLAN
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        moment = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    except (OSError, ValueError):
        return None
    if before is not None:
        moment = min(moment, before - timedelta(microseconds=1))
    if not isinstance(raw, dict):
        return None
    settings = {key: value for key, value in raw.items() if key in store.DEFAULT_PLAN}
    return {"ts": store.iso(moment), "set": settings, "base": True}


def history_change(
    root: Path, old: dict[str, Any] | None, new: dict[str, Any], now: datetime
) -> gate.Change:
    """The rows a change of the plan adds to its history, with the first row when it is missing."""
    rows: list[dict[str, Any]] = []
    if old is not None and not history_rows(root):
        start = base_row(root, now)
        if start is not None:
            rows.append(start)
    row = change_row(old, new, now)
    if row is not None:
        rows.append(row)
    content = "".join(store.dump_line(row) + "\n" for row in rows)
    return gate.Change(root / store.PLAN_LOG, "append", content)


def ensure_history(root: Path, now: datetime | None = None) -> bool:
    """Give a plan without a history its first row; True when a row was written.

    With `now`, the row is not later than that moment, so a change made at `now`
    (a link's choice of plan) comes after it.
    """
    if not (root / store.PLAN).is_file() or history_rows(root):
        return False
    start = base_row(root, now + timedelta(microseconds=1) if now is not None else None)
    if start is None:
        return False
    store.append_jsonl(root / store.PLAN_LOG, start)
    return True


def apply_history(
    root: Path,
    installed: dict[str, list[str]] | Callable[[], dict[str, list[str]]],
) -> dict[str, Any]:
    """Write registers/plan.json from the history when it gives another valid plan.

    Returns {"changed": bool} and, for a plan that fails its check, the problems:
    the plan in force then stays as it was. `installed` may be a function, called
    only when the plan changes (reading every course takes a moment). A time zone
    this system does not know is left out rather than holding back every later
    change, since the zone data of systems differ.
    """
    folded = fold(history_rows(root))
    if folded is None:
        return {"changed": False}
    try:
        plan = store.complete_plan(folded)
    except (TypeError, KeyError, AttributeError, ValueError):
        return {"changed": False, "problems": [store.problem("history")]}
    notes: list[str] = []
    zone_issue = store.zone_problem(plan.get("timezone", ""))
    if zone_issue:
        plan["timezone"] = ""
        notes.append(zone_issue)
    path = root / store.PLAN
    try:
        current = store.complete_plan(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, AttributeError, TypeError):
        current = None
    if current == plan:
        return {"changed": False, **({"notes": notes} if notes else {})}
    courses = installed() if callable(installed) else installed
    problems = store.plan_problems(plan, courses)
    if problems:
        return {"changed": False, "problems": problems}
    store.write_text(path, store.dump_json(plan))
    return {"changed": True, **({"notes": notes} if notes else {})}


FORECAST_DAYS = 28
FIRST_DAYS = 63  # the forecast behind the short description of a new plan: two months and a week
FIRST_WEEK = 7
# a change of these settings changes how much a day takes, so its preview says how much
LOAD = (
    "languages",
    "new_per_day",
    "retention",
    "directions",
    "together",
    "review_limit",
    "day_minutes",
    "days_off",
    "presence",
)


def _load_forecast(
    learner: store.Learner,
    catalog: Catalog,
    old: dict[str, Any],
    new: dict[str, Any],
    now: datetime,
) -> list[str]:
    """The load of the coming weeks before and after the change, when the change moves it."""
    from vocabbot import progress

    if all(old.get(key) == new.get(key) for key in LOAD):
        return []
    if not (learner.root / store.PLAN).is_file():
        return []
    day = store.learning_day(now, int(old["day_starts_at"]), learner.zone())
    before = progress.forecast(learner, catalog, day, FORECAST_DAYS, plan=old)
    after = progress.forecast(learner, catalog, day, FORECAST_DAYS, plan=new)
    return [
        assets.text(
            "plan.forecast",
            days=FORECAST_DAYS,
            reviews=before["average_reviews"],
            minutes=before["average_minutes"],
            reviews_after=after["average_reviews"],
            minutes_after=after["average_minutes"],
        )
    ]


def _second_cards(
    learner: store.Learner,
    catalog: Catalog,
    old: dict[str, Any],
    new: dict[str, Any],
    now: datetime,
) -> list[str]:
    """How many cards a new direction brings to the words already learned.

    They take turns with new words (`queue`), so they fill at most half of the day's places.
    """
    from vocabbot.courses import split_card
    from vocabbot.queue import compute

    joining = {store.DIRECTIONS[d] for d in set(new["directions"]) - set(old["directions"])}
    if not joining or not (learner.root / store.PLAN).is_file():
        return []
    day = store.learning_day(now, int(old["day_starts_at"]), learner.zone())
    cards = compute(learner, catalog, day, plan=old).book.cards
    active = {item["code"] for item in new["languages"] if not item.get("paused")}
    aside = learner.suspended()
    words = {split_card(card)[0] for card in cards if card[:2] in active} - aside
    count = sum(1 for word in words for d in joining if f"{word}#{d}" not in cards)
    if not count:
        return []
    return [assets.text("plan.second_cards", count=count)]


def set_preview(
    learner: store.Learner, catalog: Catalog, assignments: list[str], now: datetime
) -> dict[str, Any]:
    """Preview of a change of the plan."""
    if plan_copies(learner.root):
        raise VocabError("conflict_copies")
    old = learner.plan()
    new = copy.deepcopy(old)
    for assignment in assignments:
        _apply(new, assignment)
    _share_words(old, new, assignments)
    _check(new, catalog)
    changes = _diff(old, new)
    if not changes:
        raise VocabError("no_change")
    summary = assets.text("plan.set_summary", changes="; ".join(changes))
    return gate.preview(
        learner.path(store.PENDING),
        summary,
        [
            *changes,
            *_second_cards(learner, catalog, old, new, now),
            *_load_forecast(learner, catalog, old, new, now),
        ],
        [
            gate.Change(learner.path(store.PLAN), "write", store.dump_json(new)),
            history_change(learner.root, old, new, now),
        ],
        now,
        learner.path(store.DECISIONS),
    )
