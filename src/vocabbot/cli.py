"""The vocabbot program: plain output for a person, --json for the skills.

Text written by the learner (answers, own words, notes) comes on standard
input, never on the command line. A folder linked to an account on a server
(`vocabbot login`) synchronises around the commands: before `today`, `next`,
`drill` and `status`, and after every command that writes.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import secrets
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, NoReturn

from vocabbot import (
    __version__,
    assets,
    courses,
    doctor,
    families,
    gate,
    plans,
    progress,
    quiz,
    remote,
    replay,
    session,
    store,
    sync,
    term,
    words,
)
from vocabbot.book import ParameterSet
from vocabbot.courses import Catalog
from vocabbot.errors import VocabError
from vocabbot.queue import STAGES, compute

Renderer = Callable[[dict[str, Any]], list[str]]


@dataclass
class Context:
    args: argparse.Namespace
    now: datetime
    _learner: store.Learner | None = None
    _catalog: Catalog | None = None

    def learner(self) -> store.Learner:
        if self._learner is None:
            self._learner = store.Learner(store.locate(self.args.learner))
        return self._learner

    def catalog(self) -> Catalog:
        if self._catalog is None:
            try:
                root: Path | None = self.learner().root
            except VocabError:
                root = None
            self._catalog = Catalog(learner=root)
        return self._catalog

    def day(self) -> date:
        if self.args.today:
            try:
                return date.fromisoformat(self.args.today)
            except ValueError:
                raise VocabError("bad_day", value=self.args.today) from None
        return self.learner().today(self.now)

    def interactive(self) -> bool:
        return not self.args.json and sys.stdin.isatty() and sys.stdout.isatty()

    def text(self) -> str:
        """The text the learner wrote (answers, own words, a note): standard input."""
        return read_stdin()

    def courses(self) -> Catalog:
        """The installed courses without a learner's own words."""
        return Catalog()

    def pending_folders(self) -> list[Path]:
        """Where previews wait: the learner's folder, ~/.vocabbot, and a new folder's own."""
        folders = []
        with contextlib.suppress(VocabError):
            folders.append(self.learner().path(store.PENDING))
        folders.append(store.config_dir() / "pending")
        if getattr(self.args, "learner", None):
            folders.append(Path(self.args.learner).expanduser() / store.PENDING)
        folders.append(Path.cwd() / store.PENDING)
        return list(dict.fromkeys(folders))


def read_stdin() -> str:
    text = sys.stdin.read()
    if not text.strip():
        raise VocabError("empty_stdin")
    return text


def _whole(value: Any) -> int | None:
    """A whole number from 0, or None for anything else."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def answer_lines(text: str) -> list[tuple[int, dict[str, Any] | None]]:
    """JSON lines {"card": ..., "answer": ...}; a line that is not one gives None.

    A line may also hold the question's number (`turn`) and the milliseconds the
    answer took (`ms`).
    """
    out: list[tuple[int, dict[str, Any] | None]] = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
            if not isinstance(item["answer"], str):
                raise TypeError
            given = {"card": str(item["card"]), "answer": item["answer"]}
            numbers = {key: _whole(item.get(key)) for key in ("turn", "ms")}
            out.append((number, {**given, **numbers}))
        except (ValueError, KeyError, TypeError):
            out.append((number, None))
    return out


def preview_lines(preview: dict[str, Any]) -> list[str]:
    """The lines of a preview, those of a new plan after its short description."""
    if not preview.get("overview"):
        return list(preview["preview"])
    return [*preview["overview"], "", assets.text("plan.details"), *preview["preview"]]


def finish_preview(ctx: Context, preview: dict[str, Any]) -> dict[str, Any]:
    """In a terminal ask the question; otherwise return the preview with its token."""
    if not ctx.interactive():
        return preview
    for line in preview_lines(preview):
        print(line)
    reply = input(assets.text("gate.confirm")).strip().lower()
    if reply in ("t", "tak", "y", "yes"):
        result = gate.commit(preview["token"], ctx.pending_folders(), ctx.now, via="terminal")
        return {"applied": result["applied"], "lines": []}
    for folder in ctx.pending_folders():
        (folder / f"{preview['token']}.json").unlink(missing_ok=True)
    return {"cancelled": True}


# ---------------------------------------------------------------- rendering


def _weekday(day: str) -> str:
    return assets.text(f"weekdays.{store.WEEKDAYS[date.fromisoformat(day).weekday()]}")


def _tag(code: str) -> str:
    try:
        return str(assets.language(code)["tag"])
    except KeyError:
        return code.upper()


def describe_question(q: dict[str, Any]) -> str:
    if q["ask"] == "word":
        extras = courses.question_details(q)
        text = f"{q['meaning']} ({', '.join(extras)})" if extras else str(q["meaning"])
        if q.get("hint"):
            text += f" [{q['hint']}]"
        if q.get("sentence"):
            text += f" · {q['sentence']}"
        return text
    return f"{q['word']}" + (f" · {q['sentence']}" if q.get("sentence") else "")


def describe_word(w: dict[str, Any]) -> str:
    details = [assets.text(f"pos.{w['pos']}")] if w.get("pos") else []
    if w.get("gender"):
        details.append(assets.text(f"genders.{w['gender']}"))
    for key, value in (w.get("forms") or {}).items():
        details.append(f"{assets.text(f'forms.{key}')} {value}")
    text = f"{w['word']} ({', '.join(details)})" if details else str(w["word"])
    if w.get("ipa"):
        text += f" {w['ipa']}"
    return f"{text} = {w['meaning']}"


def _style() -> term.Style:
    return term.Style(term.detect())


def _days(days: int) -> str:
    return assets.text("cli.one_day" if days == 1 else "cli.days", days=days)


def cmd_replay(ctx: Context) -> dict[str, Any]:
    learner = ctx.learner()
    plan = learner.plan()
    rows, _ = learner.rows()
    own = plan.get("parameters") or {}
    current = replay.plan_parameters(own) if own else None
    catalog = ctx.catalog()

    def concept_of(card: str) -> str | None:
        entry = catalog.card(card)
        return str(entry["concept"]) if entry and entry.get("concept") else None

    result = replay.compare(rows, share=ctx.args.share, current=current, concept_of=concept_of)
    if ctx.args.days > 0:
        fitted = ParameterSet.of_plan(own) if own else None
        result["workload"] = progress.workload(
            learner, catalog, ctx.day(), ctx.args.days, fitted=fitted
        )
    return result


def _score(value: Any, digits: int = 3) -> str:
    return f"{value:.{digits}f}" if isinstance(value, (int, float)) else "-"


def render_replay(data: dict[str, Any]) -> list[str]:
    style = _style()
    if not data.get("reviews"):
        return [assets.text("replay.empty")]
    lines = [
        style(
            assets.text(
                "replay.title",
                since=data["since"],
                test=data["test_reviews"],
                total=data["reviews"],
            ),
            "bold",
        )
    ]
    if not data.get("enough"):
        lines.append(assets.text("replay.too_few", need=replay.MIN_TEST))
    width = 40
    lines.append(
        style(
            "  " + term.pad(assets.text("replay.variant"), width) + assets.text("replay.columns"),
            "dim",
        )
    )
    for variant in data["variants"]:
        name = term.pad(assets.text(f"replay.names.{variant['name']}"), width)
        if not variant.get("available"):
            need = variant.get("needed")
            reviews = variant.get("reviews")
            if isinstance(reviews, dict):
                reviews = max(reviews.values(), default=0)
            reason = (
                assets.text("replay.need_reviews", have=reviews, need=need)
                if need
                else assets.text("replay.need_answers", have=variant.get("second_answers", 0))
            )
            lines.append(f"  {name}" + style(reason, "dim"))
            continue
        got = variant["scores"]
        delta = variant.get("delta", {}).get("log_loss")
        change = "" if variant["name"] == "fsrs6" or delta is None else f"{delta:+.3f}"
        line = (
            f"  {name}{_score(got.get('log_loss')):>8}{_score(got.get('rmse_bins')):>11}"
            f"{_score(got.get('auc')):>8}{change:>10}"
        )
        if variant["name"] == data.get("best") and variant["name"] != "fsrs6":
            line += style("  " + assets.text("replay.best"), "green")
        lines.append(line)
    base = next((v for v in data["variants"] if v["name"] == "fsrs6"), None)
    groups = (base or {}).get("groups") or {}
    if groups.get("sibling", {}).get("reviews"):
        lines.append("")
        lines.append(style(assets.text("replay.groups_title"), "bold"))
        for key in ("sibling", "alone"):
            got = groups[key]
            name = term.pad(assets.text(f"replay.groups.{key}", reviews=got["reviews"]), width)
            lines.append(
                f"  {name}{_score(got.get('log_loss')):>8}{_score(got.get('rmse_bins')):>11}"
                f"{_score(got.get('auc')):>8}"
            )
    work = data.get("workload")
    if work:
        lines.append("")
        key = "replay.workload_title" if work.get("presence") else "replay.workload_no_profile"
        lines.append(style(assets.text(key, days=work["days"]), "bold"))
        lines.append(
            style(
                "  " + term.pad(assets.text("replay.variant"), width) + assets.text("replay.load"),
                "dim",
            )
        )
        for variant in work["variants"]:
            name = term.pad(assets.text(f"replay.load_names.{variant['name']}"), width)
            late = f"{round(variant['late_share'] * 100)}%"
            lines.append(
                f"  {name}{variant['average_reviews']:>8}{variant['average_minutes']:>8}"
                f"{late:>10}{variant['overdue_days']:>9}{_score(variant['recall'], 2):>10}"
            )
    return lines


def render_summary(data: dict[str, Any]) -> list[str]:
    style = _style()
    lines = [style(assets.text("cli.day", day=data["day"], weekday=_weekday(data["day"])), "bold")]
    for code, counts in data["languages"].items():
        total = counts["reviews"] + counts["new"]
        done = counts["reviews_done"] + counts["new_done"]
        line = assets.text("cli.lang_line", name=assets.language_name(code), code=code, **counts)
        lines.append(f"  {style.bar(done, total, 8)}{line[1:]}" if total else line)
    left = data["left"]
    if any(left.values()):
        lines.append(assets.text("cli.left", minutes=data["minutes"], **left))
    else:
        lines.append(style(assets.text("cli.done"), "green"))
    if data.get("extra_new"):
        lines.append(assets.text("cli.extra", count=data["extra_new"]))
    if data.get("extra_reviews"):
        lines.append(assets.text("cli.extra_reviews", count=data["extra_reviews"]))
    for note in data["notes"]:
        lines.append(style(note["text"], "cyan" if note["code"].startswith("ahead_") else "dim"))
    if data.get("ahead_hint"):
        count = data["ahead_hint"]["count"]
        lines.append(style(assets.text("cli.ahead_command", count=count), "dim"))
    following = data["tomorrow"]
    if following.get("off"):
        lines.append(style(assets.text("cli.tomorrow_off"), "dim"))
    elif following["reviews"] or following["new"]:
        numbers = {key: following[key] for key in ("reviews", "new", "minutes")}
        lines.append(style(assets.text("cli.tomorrow", **numbers), "dim"))
    if data.get("sync"):
        lines.append(style(sync_line(data["sync"]), "dim"))
    for warning in data["warnings"]:
        if warning["code"] == "conflict_copies":
            lines.append(assets.text("cli.warning_conflict"))
        elif warning["code"] == "damaged_rows":
            lines.append(assets.text("cli.warning_damaged", count=len(warning["lines"])))
        elif warning["code"] == "orphans":
            lines.append(assets.text("cli.warning_orphans", count=warning["count"]))
        elif warning["code"] == "review_limit":
            lines.append(assets.text("cli.warning_limit", count=warning["count"]))
    return lines


def _when(stamp: Any) -> str:
    try:
        moment = store.parse_iso(str(stamp)).replace(tzinfo=timezone.utc).astimezone()
    except ValueError:
        return "-"
    return f"{moment.day:02d}.{moment.month:02d} {moment.hour:02d}:{moment.minute:02d}"


def sync_line(info: dict[str, Any]) -> str:
    """The link of the folder in one line: the account, the last synchronisation, what waits."""
    if not info.get("signed_in"):
        return assets.text("cli.sync_signed_out", server=info["server"])
    line = assets.text(
        "cli.sync_line",
        login=info.get("login") or "?",
        server=info["server"],
        last=_when(info.get("last")) if info.get("last") else "-",
        pending=info.get("pending", 0),
    )
    failed = info.get("failed")
    if isinstance(failed, dict):
        line += " · " + assets.text("cli.sync_failed", code=failed.get("code", "?"))
    server_version = info.get("server_version")
    if server_version and server_version != info.get("version"):
        line += " · " + assets.text(
            "cli.sync_versions", server=server_version, program=info.get("version")
        )
    return line


def render_next(data: dict[str, Any]) -> list[str]:
    lines = []
    for n, item in enumerate(data["items"], 1):
        meaning = (
            describe_word(item["word"]) if "word" in item else describe_question(item["question"])
        )
        lines.append(
            assets.text(
                "cli.item",
                n=n,
                tag=_tag(item["lang"]),
                phase=assets.text(f"phases.{item['phase']}"),
                meaning=meaning,
            )
        )
        if item.get("remark"):
            lines.append(f"  {item['remark']}")
    if not lines:
        lines.append(assets.text("cli.done"))
    return lines


def render_family(family: dict[str, Any] | None) -> list[str]:
    """The family of an answered word in the other languages learned together; a card
    still waiting today, or one whose word answers a waiting card, shows no word."""
    if not family:
        return []
    lines = [assets.text("family.title")]
    for row in family["rows"]:
        word = families.held_back(row) or row["word"]
        lines.append(f"  {assets.language_name(row['lang'])}: {word}")
    rule = family.get("rule")
    if rule:
        endings = " · ".join(f"-{ending}" for ending in rule.values())
        lines.append(f"  {assets.text('family.rule', endings=endings)}")
    return lines


def render_answer(data: dict[str, Any]) -> list[str]:
    if "results" in data:
        lines: list[str] = []
        for result in data["results"]:
            lines += (
                render_answer(result) if "error" not in result else [result["error"]["message"]]
            )
        return lines
    if data.get("again"):
        return [str(data["message"])]
    word = describe_word(data["word"])
    grade = data["grade"]
    if grade in ("know", "known"):
        lines = [assets.text("cli.answer_know", word=word)]
        if data.get("errors_pl"):
            lines.append(assets.text("cli.remarks", errors=", ".join(data["errors_pl"])))
    elif grade == "almost":
        errors = ", ".join(assets.text(f"error_classes.{e}") for e in data.get("errors", []))
        lines = [assets.text("cli.answer_almost", word=word, errors=errors)]
    else:
        lines = [assets.text("cli.answer_dont_know", word=word)]
    if data.get("other_lang"):
        # "almost": the spelling of another language; otherwise its word
        key = "cli.other_lang_near" if grade == "almost" else "cli.other_lang"
        lines.append(assets.text(key, lang=assets.language_name(data["other_lang"])))
    lines += render_family(data.get("family"))
    if data["word"].get("example"):
        lines.append(f"  {data['word']['example']}  {data['word'].get('example_pl', '')}".rstrip())
    if data["word"].get("note"):
        lines.append(assets.text("cli.note_line", note=data["word"]["note"]))
    if data.get("next_due"):
        lines.append(assets.text("cli.next_due", due=data["next_due"]))
    if data.get("hard"):
        lines.append(str(data["hard"]["text"]))
    if data.get("repeated"):
        lines.append(str(data["message"]))
    if data.get("level_hint"):
        lines.append(assets.text("progress.level_hint", **data["level_hint"]))
    return lines


def render_status(data: dict[str, Any]) -> list[str]:
    style = _style()
    lines = render_summary(data["today"])
    target = round(float(data["target_retention"]) * 100)
    for code, info in data["languages"].items():
        measured = info["retention_30"]
        retention = f"{round(measured * 100)}%" if measured is not None else "-"
        if measured is not None and info["reviews_30"] >= 30 and measured * 100 < target - 5:
            retention = style(retention, "yellow")
        lines.append("")
        lines.append(
            style(
                assets.text(
                    "cli.status_line",
                    name=assets.language_name(code),
                    code=code,
                    cards=info["cards"],
                    recalled=info["recalled_today"],
                    settled=info["settled"],
                    retention=retention,
                    target=f"{target}%",
                    week=info["due_week"],
                    lapses=info["lapses"],
                ),
                "bold",
            )
        )
        for level, counts in info["levels"].items():
            label = assets.text("cli.own_words") if level == "own" else level.upper()
            bar = style.bar(counts["learned"], counts["total"], 16)
            lines.append(f"  {term.pad(label, 4)} {bar} {counts['learned']}/{counts['total']}")
        for leech in info["leeches"][:5]:
            word = leech.get("word") or assets.text("cli.waiting_today")
            lines.append(
                assets.text(
                    "cli.status_leech",
                    word=word,
                    meaning=leech["meaning"],
                    lapses=leech["lapses"],
                )
            )
    lines.append("")
    for key, name in (("skipped", "cli.status_skipped"), ("reported", "cli.status_reported")):
        if data.get(key):
            words = ", ".join(f"{w['word']} ({w['card']})" for w in data[key][:10])
            lines.append(assets.text(name, words=words))
    lines.append(assets.text("cli.streak", days=data["streak_days"]))
    found = data.get("families") or {}
    if found.get("together"):

        def share(value: Any) -> str:
            return f"{round(value * 100)}%" if isinstance(value, (int, float)) else "-"

        mixups = found.get("mixups_per_100")
        lines.append(
            assets.text(
                "family.status",
                languages=", ".join(assets.language_name(c) for c in found["together"]),
                blocks=found.get("blocks_30", 0),
                first=share(found.get("first_recall_30")),
                following=share(found.get("following_recall_30")),
                mixups=mixups if mixups is not None else "-",
            )
        )
    plan = data.get("schedule")
    if plan:
        intervals = ", ".join(
            f"{assets.text(f'grades.{grade}')} {_days(days)}"
            for grade, days in plan["first_intervals"].items()
        )
        key = "cli.schedule_fitted" if plan["fitted"] else "cli.schedule_default"
        lines.append(
            style(
                assets.text(
                    key, intervals=intervals, have=plan["second_answers"], need=plan["fit_from"]
                ),
                "dim",
            )
        )
        for code, info in (plan.get("languages") or {}).items():
            if info["source"] == "plan" and info.get("fit"):
                fit = info["fit"]
                lines.append(
                    style(
                        assets.text(
                            "cli.schedule_plan",
                            name=assets.language_name(code),
                            reviews=fit.get("reviews", "?"),
                            loss=_score(fit.get("log_loss")),
                            base=_score(fit.get("log_loss_fsrs6")),
                        ),
                        "dim",
                    )
                )
        seen = plan.get("presence")
        if seen:
            week = " ".join(
                f"{assets.text(f'weekdays_short.{day}')} {round(chance * 100)}%"
                for day, chance in zip(store.WEEKDAYS, seen["weekdays"], strict=True)
            )
            minutes = seen.get("minutes")
            key = "cli.presence_minutes" if minutes else "cli.presence"
            lines.append(style(assets.text(key, week=week, minutes=minutes), "dim"))
    return lines


FORECAST_TABLE_DAYS = 14


def render_forecast(data: dict[str, Any]) -> list[str]:
    style = _style()
    rows = data["days"]
    lines = [
        style(assets.text("cli.forecast_title", days=len(rows)), "bold"),
        "  " + style.spark([row["minutes"] for row in rows]),
    ]
    peak = max((row["reviews"] for row in rows), default=0)
    for row in rows[:FORECAST_TABLE_DAYS]:
        day = date.fromisoformat(row["day"])
        short = assets.text(f"weekdays_short.{store.WEEKDAYS[day.weekday()]}")
        label = f"{short} {day.day:02d}.{day.month:02d}"
        if row.get("off"):
            lines.append(f"  {label}  " + style(assets.text("cli.forecast_off_short"), "dim"))
            continue
        bar = style.bar(row["reviews"], peak, 10) if peak else ""
        lines.append(
            f"  {label}  {bar} "
            + assets.text("cli.forecast_line", **{k: row[k] for k in ("reviews", "new", "minutes")})
        )
    if len(rows) > FORECAST_TABLE_DAYS:
        lines.append(style(f"  … {len(rows) - FORECAST_TABLE_DAYS}", "dim"))
    lines.append(
        assets.text(
            "cli.forecast_avg",
            reviews=data["average_reviews"],
            minutes=data["average_minutes"],
            peak=data["peak_reviews"],
        )
    )
    for code, levels in data["levels_complete"].items():
        for level, day in levels.items():
            lines.append(
                assets.text(
                    "cli.forecast_complete",
                    name=assets.language_name(code),
                    level=level.upper(),
                    day=day,
                )
            )
    return lines


def render_preview(data: dict[str, Any]) -> list[str]:
    if data.get("cancelled"):
        return [assets.text("gate.cancelled")]
    if "applied" in data:
        return [*data.get("lines", []), assets.text("gate.applied", summary=data["applied"])]
    expires = data["expires"][11:16] + " UTC"
    return [*preview_lines(data), assets.text("gate.token", token=data["token"], expires=expires)]


def render_lines(data: dict[str, Any]) -> list[str]:
    return [str(line) for line in data.get("lines", [])]


def render_courses(data: dict[str, Any]) -> list[str]:
    lines = []
    for code, info in data["languages"].items():
        levels = ", ".join(f"{level.upper()} {count}" for level, count in info["levels"].items())
        lines.append(assets.text("cli.course_line", name=info["name"], code=code, levels=levels))
    return lines


def render_check(data: dict[str, Any]) -> list[str]:
    if data["ok"]:
        return [assets.text("cli.check_ok"), *data["warnings"]]
    return [
        assets.text("cli.check_errors", count=len(data["errors"])),
        *data["errors"],
        *data["warnings"],
    ]


def render_doctor(data: dict[str, Any]) -> list[str]:
    if "token" in data or "applied" in data:
        return render_preview(data)
    tail = [sync_line(data["sync"])] if data.get("sync") else []
    if data["ok"]:
        return [assets.text("doctor.ok"), *tail]
    lines = [assets.text("doctor.problems", count=len(data["problems"]))]
    lines += ["  " + json.dumps(problem, ensure_ascii=False) for problem in data["problems"]]
    return [*lines, *tail]


def render_simple(key: str) -> Renderer:
    def render(data: dict[str, Any]) -> list[str]:
        return [assets.text(key, **data)]

    return render


# ---------------------------------------------------------------- commands


def cmd_init(ctx: Context) -> dict[str, Any]:
    if not ctx.args.lang:
        raise VocabError("bad_language_spec", value="")
    folder = Path(ctx.args.folder) if ctx.args.folder else Path.home() / "VocabBot"
    preview = plans.init_preview(
        folder,
        ctx.args.lang,
        ctx.args.new,
        Catalog(),
        ctx.now,
        base=ctx.args.base,
        assignments=ctx.args.set,
    )
    return finish_preview(ctx, preview)


def cmd_use(ctx: Context) -> dict[str, Any]:
    """Point the program at an existing learner's folder, e.g. on a second computer."""
    folder = store.locate(ctx.args.folder)
    store.write_text(store.config_dir() / store.CONFIG, store.dump_json({"learner": str(folder)}))
    return {"learner": str(folder)}


def cmd_today(ctx: Context) -> dict[str, Any]:
    learner, catalog, day = ctx.learner(), ctx.catalog(), ctx.day()
    if ctx.args.extra or ctx.args.reviews:
        added = session.add_extra(
            learner, catalog, day, ctx.args.extra, ctx.args.reviews, ctx.args.lang
        )
        # the cards just added come next: the reviews when both were asked for
        return with_next(ctx, added, "reviews" if ctx.args.reviews else "new")
    out = session.summary(learner, catalog, compute(learner, catalog, day), ctx.args.lang)
    linked = remote.describe(learner.root)
    if linked is not None:
        out["sync"] = linked
    return out


def cmd_next(ctx: Context) -> dict[str, Any]:
    count = ctx.args.count if ctx.args.count is not None else batch_of(ctx)
    if count < 1:
        raise VocabError("bad_count")
    return session.next_items(
        ctx.learner(),
        ctx.catalog(),
        ctx.day(),
        count=count,
        ahead=ctx.args.ahead,
        stage=ctx.args.stage,
        lang=ctx.args.lang,
    )


def batch_of(ctx: Context) -> int:
    """The cards of one message in the chat session, from the plan (1 by default)."""
    return int(ctx.learner().plan().get("batch", 1))


def cmd_answer(ctx: Context) -> dict[str, Any]:
    learner, catalog, day = ctx.learner(), ctx.catalog(), ctx.day()
    source = "chat" if ctx.args.json else "cli"
    if not ctx.args.batch:
        if not ctx.args.card:
            raise VocabError("bad_card", card="")
        given = ctx.text().rstrip("\r\n")
        single = session.answer(
            learner,
            catalog,
            day,
            session.now_utc(),
            ctx.args.card,
            given,
            ahead=ctx.args.ahead,
            source=source,
            ms=ctx.args.ms,
            turn=ctx.args.turn,
        )
        return with_next(ctx, single, answered_stage([single]))
    results: list[dict[str, Any]] = []
    refused = 0
    for number, item in answer_lines(ctx.text()):
        if item is None:
            results.append(
                {"line": number, "error": VocabError("bad_batch_line", line=number).as_dict()}
            )
            refused += 1
            continue
        card, given = item["card"], item["answer"]
        try:
            results.append(
                session.answer(
                    learner,
                    catalog,
                    day,
                    session.now_utc(),
                    card,
                    given,
                    ahead=ctx.args.ahead,
                    source=source,
                    ms=item["ms"],
                    turn=item["turn"],
                    with_progress=False,
                )
            )
        except VocabError as exc:
            results.append({"card": card, "error": exc.as_dict()})
            refused += 1
    counts = session.day_progress(learner, catalog, day)
    data: dict[str, Any] = {"ok": refused == 0, "results": results, "refused": refused, **counts}
    hint = next((r["level_hint"] for r in results if r.get("level_hint")), None)
    if hint is not None:
        data["level_hint"] = hint  # once a day, so it stands where every result holds it
    return with_next(ctx, data, answered_stage(results))


def answered_stage(results: list[dict[str, Any]]) -> str | None:
    """The stage the next cards come from: that of the last answer saved now.

    An answer saved before (`repeated`) or a card asked again leaves the engine's order.
    """
    kinds = [r["kind"] for r in results if "kind" in r and not r.get("repeated")]
    return session.KIND_STAGE.get(kinds[-1]) if kinds else None


def with_next(ctx: Context, data: dict[str, Any], stage: str | None = None) -> dict[str, Any]:
    """With --next, the result also holds the next cards, so a card needs one call.

    The next cards stay in the stage of the card just answered: a learner who
    chose the new words while reviews wait gets the next new word. With --lang they
    stay in one language too, and the counter is of that language.
    """
    lang = getattr(ctx.args, "lang", None)
    if lang is not None:
        data.update(session.day_progress(ctx.learner(), ctx.catalog(), ctx.day(), lang))
    if not getattr(ctx.args, "next", False):
        return data
    count = batch_of(ctx)
    ahead = count if getattr(ctx.args, "ahead", False) else 0
    data["next"] = session.next_items(
        ctx.learner(), ctx.catalog(), ctx.day(), count=count, ahead=ahead, stage=stage, lang=lang
    )
    return data


def cmd_grade(ctx: Context) -> dict[str, Any]:
    source = "chat" if ctx.args.json else "cli"
    graded = session.self_grade(
        ctx.learner(),
        ctx.catalog(),
        ctx.day(),
        session.now_utc(),
        ctx.args.card,
        ctx.args.grade,
        ahead=ctx.args.ahead,
        source=source,
        ms=ctx.args.ms,
        turn=ctx.args.turn,
    )
    return with_next(ctx, graded, answered_stage([graded]))


def cmd_reveal(ctx: Context) -> dict[str, Any]:
    try:
        learner: store.Learner | None = ctx.learner()
        day: date | None = ctx.day()
    except VocabError:
        learner, day = None, None
    return session.reveal(ctx.catalog(), ctx.args.card, learner, day, ahead=ctx.args.ahead)


def cmd_note(ctx: Context) -> dict[str, Any]:
    learner, catalog = ctx.learner(), ctx.catalog()
    if ctx.args.clear:
        return session.save_note(learner, catalog, ctx.args.card, ctx.now, clear=True)
    return session.save_note(learner, catalog, ctx.args.card, ctx.now, ctx.text())


def render_note(data: dict[str, Any]) -> list[str]:
    key = "cli.note_cleared" if data["cleared"] else "cli.note_saved"
    return [assets.text(key, entry=data["entry"])]


def cmd_lookup(ctx: Context) -> dict[str, Any]:
    lang = ctx.args.lang.strip().lower()
    if lang not in ctx.catalog().installed():
        raise VocabError("no_course", lang=lang)
    try:
        learner: store.Learner | None = ctx.learner()
        day: date | None = ctx.day()
    except VocabError:
        learner, day = None, None
    return session.lookup(learner, ctx.catalog(), day, lang, ctx.text())


def render_lookup(data: dict[str, Any]) -> list[str]:
    lines = []
    for match in data["matches"]:
        card, level = match["card"], str(match["level"]).upper()
        if match["waiting_today"]:
            lines.append(assets.text("cli.waiting_match", card=card, level=level))
        else:
            lines.append(f"{card} [{level}] {describe_word(match['word'])}")
    return lines or [assets.text("cli.no_match")]


def render_reveal(data: dict[str, Any]) -> list[str]:
    lines = [describe_word(data["word"])]
    if data["word"].get("note"):
        lines.append(assets.text("cli.note_line", note=data["word"]["note"]))
    lines += render_family(data.get("family"))
    return lines


def cmd_regrade(ctx: Context) -> dict[str, Any]:
    source = "chat" if ctx.args.json else "cli"
    return session.regrade(
        ctx.learner(),
        ctx.catalog(),
        ctx.day(),
        session.now_utc(),
        ctx.args.card,
        ctx.args.grade,
        first=ctx.args.first,
        source=source,
    )


def cmd_status(ctx: Context) -> dict[str, Any]:
    out = progress.status(ctx.learner(), ctx.catalog(), ctx.day())
    linked = remote.describe(ctx.learner().root)
    if linked is not None:
        out["sync"] = linked
        out["today"]["sync"] = linked
    return out


def cmd_forecast(ctx: Context) -> dict[str, Any]:
    return progress.forecast(ctx.learner(), ctx.catalog(), ctx.day(), ctx.args.days)


def cmd_plan(ctx: Context) -> dict[str, Any]:
    learner = ctx.learner()
    if ctx.args.plan_action == "set":
        preview = plans.set_preview(learner, ctx.catalog(), ctx.args.assignments, ctx.now)
        return finish_preview(ctx, preview)
    if ctx.args.plan_action == "fit":
        return finish_preview(ctx, plans.fit_preview(learner, ctx.catalog(), ctx.now))
    plan = learner.plan()
    return {"plan": plan, "lines": plans.describe(plan), "folder": str(learner.root)}


def cmd_words(ctx: Context) -> dict[str, Any]:
    learner, catalog, day = ctx.learner(), ctx.catalog(), ctx.day()
    if ctx.args.words_action == "list":
        return words.listing(learner, catalog, day, ctx.args.lang)
    lang, text = ctx.args.lang, ctx.text()
    if ctx.args.replace:
        fixed = words.fix_preview(learner, catalog, lang, ctx.args.replace, text, ctx.now, day)
        return finish_preview(ctx, fixed)
    return finish_preview(ctx, words.add_preview(learner, catalog, lang, text, ctx.now, day))


def render_words(data: dict[str, Any]) -> list[str]:
    lines = []
    for item in data["words"]:
        key = "words.list_waiting" if item.get("waiting_today") else "words.list_line"
        line = assets.text(
            key, card=item["card"], word=item.get("word", ""), meaning=item["meaning"]
        )
        aside = f" ({assets.text('words.list_aside')})" if item.get("put_aside") else ""
        lines.append(line + aside)
    return lines or [assets.text("words.list_empty")]


def cmd_commit(ctx: Context) -> dict[str, Any]:
    return gate.commit(ctx.args.confirm, ctx.pending_folders(), ctx.now, via="token")


def cmd_course(ctx: Context) -> dict[str, Any]:
    catalog = ctx.catalog()
    if ctx.args.course_action == "check":
        return courses.check(catalog)
    languages = {}
    for code, levels in catalog.installed().items():
        if code == assets.base():
            continue  # nobody learns the language they learn from
        languages[code] = {
            "name": assets.language_name(code),
            "levels": {level: len(catalog.course(code, [level])) for level in levels},
            "meta": {
                k: v for k, v in catalog.meta(code).items() if k in ("title", "version", "license")
            },
        }
    return {"languages": languages}


def cmd_quiz(ctx: Context) -> dict[str, Any]:
    catalog = ctx.courses()
    if ctx.args.check:
        lines = []
        for number, item in answer_lines(ctx.text()):
            if item is None:
                raise VocabError("bad_batch_line", line=number)
            lines.append(item)
        try:
            hidden = session.hidden_today(ctx.learner(), ctx.catalog(), ctx.day())
        except VocabError:  # a test before the first plan
            hidden = session.hidden_today(None, catalog, None)
        return quiz.check(catalog, lines, lenient=ctx.args.lenient, hidden=hidden.holds)
    lang = (ctx.args.lang or "").strip().lower()
    installed = catalog.installed()
    if lang not in installed:
        raise VocabError("no_course", lang=lang)
    levels = store.parse_levels(ctx.args.levels) if ctx.args.levels else installed[lang]
    if ctx.interactive():
        return run_quiz(catalog, lang, levels, ctx.args.lenient)
    return quiz.questions(catalog, lang, levels, ctx.args.count, ctx.args.skip)


def run_quiz(catalog: Catalog, lang: str, levels: list[str], lenient: bool) -> dict[str, Any]:
    """The test in a terminal from the lowest of `levels`, step by step, until it is decided."""
    named = ", ".join(level.upper() for level in levels)
    print(
        assets.text("quiz.title", name=assets.language_name(lang), levels=named),
        flush=True,
    )
    given: list[dict[str, Any]] = []
    result: dict[str, Any] = {"results": [], "levels": {}, "suggested_levels": None}
    step: dict[str, Any] | None = {"level": levels[0], "skip": 0}
    while step is not None and step["level"] in levels:
        level, skip = str(step["level"]), int(step["skip"])
        title = "quiz.level_more" if skip else "quiz.level"
        print("\n" + assets.text(title, level=level.upper()))
        items = quiz.questions(catalog, lang, [level], quiz.STEP, skip)["items"]
        for n, item in enumerate(items, skip + 1):
            prompt = assets.text("quiz.question", n=n, meaning=describe_question(item["question"]))
            given.append({"card": item["card"], "answer": input(prompt + "\n> ")})
        result = quiz.check(catalog, given, lenient=lenient)
        step = result.get("next")
    return result


def cmd_flag(ctx: Context) -> dict[str, Any]:
    learner, catalog = ctx.learner(), ctx.catalog()
    note = ctx.text() if ctx.args.stdin else ""
    out = session.flag(
        learner,
        catalog,
        ctx.args.card,
        ctx.now,
        note=note,
        skip=ctx.args.skip,
        clear=ctx.args.clear,
        send=ctx.args.send,
        day=ctx.day(),
    )
    # a word out of the queue or back in it changes the day: the result holds the counter after it
    out.update(session.day_progress(learner, catalog, ctx.day()))
    return out


def cmd_doctor(ctx: Context) -> dict[str, Any]:
    learner = ctx.learner()
    if ctx.args.merge:
        return finish_preview(ctx, doctor.merge_preview(learner, ctx.now))
    if ctx.args.repair:
        return finish_preview(ctx, doctor.repair_preview(learner, ctx.now))
    out = doctor.check(learner, ctx.catalog(), ctx.now)
    linked = remote.describe(learner.root)
    if linked is not None:
        out["sync"] = linked
    return out


def cmd_drill(ctx: Context) -> dict[str, Any]:
    return run_drill(
        ctx.learner(),
        ctx.catalog(),
        ctx.day(),
        lambda: ctx.courses().installed(),
        ahead=ctx.args.ahead,
        plain=ctx.args.plain,
        lang=ctx.args.lang,
    )


def run_drill(
    learner: store.Learner,
    catalog: Catalog,
    day: date,
    installed: Callable[[], dict[str, list[str]]],
    *,
    ahead: int = 0,
    plain: bool = False,
    lang: str | None = None,
) -> dict[str, Any]:
    """The terminal session; a linked folder sends its answers in the background and
    synchronises once more at the end."""
    from vocabbot import drill

    if sync.link_state(learner.root) is None:
        return drill.run(learner, catalog, day, ahead=ahead, plain=plain, lang=lang)

    def push() -> Any:
        return remote.auto(learner.root, session.now_utc(), installed, push_only=True)

    with remote.Pusher(learner.root, push):
        result = drill.run(learner, catalog, day, ahead=ahead, plain=plain, lang=lang)
    closing = remote.auto(learner.root, session.now_utc(), installed)
    if closing is not None:
        info = remote.describe(learner.root)
        if info is not None:
            print(_style()(sync_line(info), "dim"))
    return result


# ---------------------------------------------------------------- the account


def _installed(ctx: Context) -> Callable[[], dict[str, list[str]]]:
    return lambda: ctx.courses().installed()


def _announce(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def _ask_plan(learner: store.Learner, found: dict[str, Any]) -> str:
    """In a terminal: which plan holds after the link, the folder's or the account's."""
    print(assets.text("sync.plans_differ"))
    print(assets.text("sync.plan_of_folder"))
    for line in plans.describe(learner.plan()):
        print("  " + line)
    print(assets.text("sync.plan_of_account"))
    for line in plans.describe(store.complete_plan(found["plan"])):
        print("  " + line)
    while True:
        reply = input(assets.text("sync.plan_question")).strip().lower()
        if reply in ("f", "folder"):
            return "folder"
        if reply in ("k", "konto", "a", "account"):
            return "account"


def new_folder(ctx: Context) -> Path:
    """Where `login` puts an account without a folder: --learner, VOCABBOT_HOME, ~/VocabBot."""
    if ctx.args.learner:
        return Path(ctx.args.learner).expanduser()
    if os.environ.get("VOCABBOT_HOME"):
        return Path(os.environ["VOCABBOT_HOME"]).expanduser()
    return Path.home() / "VocabBot"


def cmd_login(ctx: Context) -> dict[str, Any]:
    server = remote.server_url(ctx.args.server)
    http = remote.Http()
    signed_in = remote.credentials(server) is not None and not ctx.args.again
    if signed_in:
        try:
            remote.access_token(http, server)
        except VocabError as exc:
            if exc.code != "signed_out":
                raise
            signed_in = False
    if not signed_in:
        way = remote.login_device if ctx.args.code else remote.login_browser
        remote.save_credentials(server, way(server, http, _announce))
    transport = remote.HttpTransport(server, http)
    try:
        learner: store.Learner | None = ctx.learner()
    except VocabError:
        learner = None
        default = new_folder(ctx)
        if (default / store.PLAN).is_file():
            learner = store.Learner(default.resolve())
    host = remote.host_of(server)
    if learner is not None:
        state = sync.link_state(learner.root)
        if state is not None and state.get("server") == server:
            result = sync.run(learner.root, transport, ctx.now, _installed(ctx))
            return {
                "linked": True,
                "already": True,
                "learner": str(learner.root),
                "server": host,
                "login": state.get("login", ""),
                "sync": result,
            }
    found = sync.probe(transport)
    login = str((found.get("account") or {}).get("login") or "")
    signed = remote.credentials(server)
    if signed is not None and login:
        remote.save_credentials(server, {**signed, "login": login})
    if learner is None:
        if not found.get("plan"):
            raise VocabError("account_empty", server=host)
        folder = new_folder(ctx).resolve()
        folder.mkdir(parents=True, exist_ok=True)
        # a new folder takes the account as it is: its plan comes with the plan's history
        sync.save_state(folder, {"server": server, "login": login})
        result = sync.run(folder, transport, ctx.now, _installed(ctx))
        if not (folder / store.PLAN).is_file():
            problems = result.get("plan_problems") or ["?"]
            raise VocabError("account_plan_invalid", detail="; ".join(problems)[:300])
        store.write_text(
            store.config_dir() / store.CONFIG, store.dump_json({"learner": str(folder)})
        )
        return {
            "linked": True,
            "downloaded": True,
            "learner": str(folder),
            "server": host,
            "login": login,
            "sync": result,
        }
    plan_from = ctx.args.plan
    if plan_from is None:
        if not sync.plans_differ(learner, found):
            plan_from = "folder"
        elif ctx.interactive():
            plan_from = _ask_plan(learner, found)
        else:
            raise VocabError(
                "choose_plan",
                folder_plan=plans.describe(learner.plan()),
                account_plan=plans.describe(store.complete_plan(found["plan"])),
            )
    preview = sync.link_preview(learner, server, found, plan_from, ctx.now)
    result = finish_preview(ctx, preview)
    if result.get("applied"):
        result["sync"] = sync.run(learner.root, transport, ctx.now, _installed(ctx))
    return result


def render_login(data: dict[str, Any]) -> list[str]:
    if "token" in data or "applied" in data or data.get("cancelled"):
        lines = render_preview(data)
    elif data.get("downloaded"):
        lines = [assets.text("sync.downloaded", folder=data["learner"], login=data["login"])]
    else:
        lines = [assets.text("sync.already", login=data["login"], server=data["server"])]
    if isinstance(data.get("sync"), dict):
        lines.append(render_sync_result(data["sync"]))
    return lines


def render_sync_result(result: dict[str, Any]) -> str:
    line = assets.text(
        "cli.sync_done",
        sent=result.get("sent", 0),
        received=result.get("received", 0),
        pending=result.get("pending", 0),
    )
    if result.get("refused"):
        line += " · " + assets.text("cli.sync_refused", count=result["refused"])
    if result.get("plan_problems"):
        line += " · " + assets.text("cli.sync_plan_problems")
    return line


def cmd_logout(ctx: Context) -> dict[str, Any]:
    try:
        learner: store.Learner | None = ctx.learner()
    except VocabError:
        learner = None
    state = sync.link_state(learner.root) if learner is not None else None
    if ctx.args.server:
        server = remote.server_url(ctx.args.server)
    elif state is not None:
        server = str(state["server"])
    else:
        server = remote.server_url(None)
    revoked = remote.revoke(remote.Http(), server)
    remote.save_credentials(server, None)
    unlinked = False
    if learner is not None and state is not None and state.get("server") == server:
        (learner.root / store.SYNC).unlink(missing_ok=True)
        unlinked = True
    return {"server": remote.host_of(server), "revoked": revoked, "unlinked": unlinked}


def cmd_sync(ctx: Context) -> dict[str, Any]:
    learner = ctx.learner()
    state = sync.link_state(learner.root)
    if state is None:
        raise VocabError("not_linked")
    result = sync.run(
        learner.root, remote.HttpTransport(str(state["server"])), ctx.now, _installed(ctx)
    )
    result["sync"] = remote.describe(learner.root)
    return result


def render_sync(data: dict[str, Any]) -> list[str]:
    lines = [render_sync_result(data)]
    if data.get("sync"):
        lines.append(sync_line(data["sync"]))
    return lines


def cmd_export(ctx: Context) -> dict[str, Any]:
    learner = ctx.learner()
    target = Path(ctx.args.file).expanduser()
    if target.exists() and not ctx.args.force:
        raise VocabError("file_exists", file=str(target))
    if ctx.args.share:
        data = sync.share(learner.root, secrets.token_hex(8))
    else:
        data = sync.archive(learner.root, ctx.now)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return {"file": str(target.resolve()), "bytes": len(data), "share": bool(ctx.args.share)}


def render_export(data: dict[str, Any]) -> list[str]:
    return [assets.text("cli.shared" if data.get("share") else "cli.exported", **data)]


def cmd_import(ctx: Context) -> dict[str, Any]:
    source = Path(ctx.args.file).expanduser()
    try:
        data = source.read_bytes()
    except OSError as exc:
        raise VocabError("io_error", path=str(source), detail=exc.strerror or str(exc)) from None
    if ctx.args.learner:
        target = Path(ctx.args.learner)
    else:
        try:
            target = store.locate(None)
        except VocabError:
            target = Path.home() / "VocabBot"
    preview = sync.import_preview(target, data, ctx.courses().installed(), ctx.now)
    return finish_preview(ctx, preview)


def render_quiz(data: dict[str, Any]) -> list[str]:
    if "results" not in data:
        return [
            assets.text(
                "cli.item",
                n=n,
                tag=item["level"].upper(),
                phase=item["card"],
                meaning=describe_question(item["question"]),
            )
            for n, item in enumerate(data["items"], 1)
        ]
    lines = []
    for n, result in enumerate(data["results"], 1):
        word = result.get("word") or {
            "meaning": result["card"],
            "word": assets.text("cli.waiting_today"),
        }
        lines.append(
            assets.text(
                "quiz.result",
                n=n,
                meaning=word["meaning"],
                word=word["word"],
                grade=assets.text(f"grades.{result['grade']}"),
            )
        )
    for level, info in data["levels"].items():
        lines.append(
            assets.text(
                "quiz.level_line",
                level=level.upper(),
                percent=round(info["share"] * 100),
                **{k: info[k] for k in ("know", "almost", "asked")},
            )
        )
    if data["suggested_levels"]:
        lines.append(assets.text("quiz.suggest", levels=data["suggested_levels"].upper()))
    else:
        lines.append(assets.text("quiz.none"))
    return lines


def render_flag(data: dict[str, Any]) -> list[str]:
    key = "cli.unflagged" if data["cleared"] else "cli.flagged"
    if data.get("skipped"):
        key = "cli.skipped"
    lines = [assets.text(key, entry=data["entry"])]
    if data.get("sent"):
        lines.append(assets.text("cli.flag_sent"))
    return lines


def render_grade(data: dict[str, Any]) -> list[str]:
    if data["grade"] != "known":
        return render_answer(data)
    lines = [assets.text("cli.known", due=data.get("next_due", "-"))]
    if data.get("hard"):
        lines.append(str(data["hard"]["text"]))
    if data.get("repeated"):
        lines.append(str(data["message"]))
    if data.get("level_hint"):
        lines.append(assets.text("progress.level_hint", **data["level_hint"]))
    return lines


def render_regrade(data: dict[str, Any]) -> list[str]:
    lines = [
        assets.text(
            "cli.regraded",
            card=data["card"],
            was=assets.text(f"grades.{data['was']}"),
            grade=assets.text(f"grades.{data['grade']}"),
        )
    ]
    if data.get("next_due"):
        lines.append(assets.text("cli.next_due", due=data["next_due"]))
    return lines


def render_drill(data: dict[str, Any]) -> list[str]:
    return []


# ---------------------------------------------------------------- parser


class HelpFormatter(argparse.HelpFormatter):
    """argparse's help with its first word in the learner's language."""

    def add_usage(
        self, usage: str | None, actions: Any, groups: Any, prefix: str | None = None
    ) -> None:
        prefix = f"{assets.text('help.usage')} " if prefix is None else prefix
        super().add_usage(usage, actions, groups, prefix)


class Parser(argparse.ArgumentParser):
    """The program's parser: its headings and mistakes read in the learner's language."""

    def __init__(self, **settings: Any) -> None:
        add_help = settings.pop("add_help", True)
        super().__init__(**{"formatter_class": HelpFormatter, **settings, "add_help": False})
        self._positionals.title = assets.text("help.arguments")
        self._optionals.title = assets.text("help.options_title")
        if add_help:
            self.add_argument("-h", "--help", action="help", help=assets.text("help.show_help"))

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(2, assets.text("help.mistake", prog=self.prog, detail=message) + "\n")


def build_parser(
    parser_class: type[argparse.ArgumentParser] = Parser,
) -> argparse.ArgumentParser:
    """The program's options; `parser_class` lets a server turn a mistake into an error."""
    say = assets.text
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help=say("help.options.json"))
    common.add_argument("--learner", help=say("help.options.learner"))
    common.add_argument("--today", help=say("help.options.today"))

    parser = parser_class(
        prog="vocabbot",
        description=say("help.description"),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"vocabbot {__version__}",
        help=say("help.show_version"),
    )
    sub = parser.add_subparsers(dest="command")

    def language_option(p: argparse.ArgumentParser) -> None:
        p.add_argument("--lang", help=say("help.options.only_lang"))

    def question_options(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "--turn",
            type=int,
            default=None,
            help=say("help.options.turn"),
        )
        p.add_argument("--ms", type=int, default=None, help=say("help.options.ms"))

    def add(
        name: str,
        handler: Callable[[Context], dict[str, Any]],
        render: Renderer,
        help: str,
        group: bool = False,
    ) -> argparse.ArgumentParser:
        p = sub.add_parser(name, parents=[] if group else [common], help=help, description=help)
        p.set_defaults(handler=handler, render=render)
        return p

    p = add("init", cmd_init, render_preview, say("help.commands.init"))
    p.add_argument("folder", nargs="?", help=say("help.options.folder"))
    p.add_argument(
        "--lang",
        action="append",
        default=[],
        metavar="CODE:LEVELS[:WEIGHT]",
        help=say("help.options.init_lang"),
    )
    p.add_argument("--new", type=int, default=15, help=say("help.options.init_new"))
    p.add_argument("--base", default=assets.base(), help=say("help.options.base"))
    p.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help=say("help.options.init_set"),
    )

    p = add("use", cmd_use, render_simple("cli.use"), say("help.commands.use"))
    p.add_argument("folder", help=say("help.options.use_folder"))

    p = add("today", cmd_today, render_summary, say("help.commands.today"))
    p.add_argument("--extra", type=int, default=0, help=say("help.options.extra"))
    p.add_argument(
        "--reviews",
        type=int,
        default=0,
        help=say("help.options.reviews"),
    )
    p.add_argument("--next", action="store_true", help=say("help.options.today_next"))
    language_option(p)

    p = add("drill", cmd_drill, render_drill, say("help.commands.drill"))
    p.add_argument("--ahead", type=int, default=0, help=say("help.options.ahead_count"))
    p.add_argument("--plain", action="store_true", help=say("help.options.plain"))
    language_option(p)

    p = add("next", cmd_next, render_next, say("help.commands.next"))
    p.add_argument("--count", type=int, default=None, help=say("help.options.count"))
    p.add_argument("--ahead", type=int, default=0, help=say("help.options.ahead_count"))
    p.add_argument(
        "--stage",
        choices=tuple(STAGES),
        help=say("help.options.stage"),
    )
    language_option(p)

    p = add("answer", cmd_answer, render_answer, say("help.commands.answer"))
    p.add_argument("--card", help=say("help.options.card"))
    p.add_argument("--stdin", action="store_true", help=say("help.options.answer_stdin"))
    p.add_argument(
        "--batch",
        action="store_true",
        help=say("help.options.batch"),
    )
    p.add_argument("--ahead", action="store_true", help=say("help.options.ahead"))
    p.add_argument("--next", action="store_true", help=say("help.options.next"))
    language_option(p)
    question_options(p)

    p = add("grade", cmd_grade, render_grade, say("help.commands.grade"))
    p.add_argument("--card", required=True, help=say("help.options.card"))
    p.add_argument(
        "--grade", required=True, choices=session.SELF_GRADES, help=say("help.options.grade")
    )
    p.add_argument("--ahead", action="store_true", help=say("help.options.ahead"))
    language_option(p)
    question_options(p)
    p.add_argument("--next", action="store_true", help=say("help.options.next"))

    p = add(
        "lookup",
        cmd_lookup,
        render_lookup,
        say("help.commands.lookup"),
    )
    p.add_argument("--lang", required=True, help=say("help.options.quiz_lang"))
    p.add_argument("--stdin", action="store_true", help=say("help.options.word_stdin"))

    p = add(
        "reveal",
        cmd_reveal,
        render_reveal,
        say("help.commands.reveal"),
    )
    p.add_argument("--card", required=True, help=say("help.options.card"))
    p.add_argument("--ahead", action="store_true", help=say("help.options.ahead"))

    p = add("regrade", cmd_regrade, render_regrade, say("help.commands.regrade"))
    p.add_argument("--card", required=True, help=say("help.options.card"))
    p.add_argument(
        "--grade", required=True, choices=session.REGRADES, help=say("help.options.grade")
    )
    p.add_argument(
        "--first",
        action="store_true",
        help=say("help.options.first"),
    )

    add("status", cmd_status, render_status, say("help.commands.status"))

    p = add("forecast", cmd_forecast, render_forecast, say("help.commands.forecast"))
    p.add_argument("--days", type=int, default=30, help=say("help.options.forecast_days"))

    p = add("plan", cmd_plan, render_lines, say("help.commands.plan"), group=True)
    plan_sub = p.add_subparsers(dest="plan_action", required=True)
    plan_sub.add_parser("show", parents=[common], help=say("help.options.plan_show")).set_defaults(
        render=render_lines
    )
    plan_set = plan_sub.add_parser("set", parents=[common], help=say("help.options.plan_set"))
    plan_set.add_argument(
        "assignments", nargs="+", metavar="KEY=VALUE", help=say("help.options.assignments")
    )
    plan_set.set_defaults(render=render_preview)
    plan_sub.add_parser(
        "fit",
        parents=[common],
        help=say("help.options.plan_fit"),
    ).set_defaults(render=render_preview)

    p = add(
        "replay",
        cmd_replay,
        render_replay,
        say("help.commands.replay"),
    )
    p.add_argument(
        "--share",
        type=float,
        default=replay.SHARE,
        help=say("help.options.share"),
    )
    p.add_argument("--days", type=int, default=28, help=say("help.options.replay_days"))

    p = add("words", cmd_words, render_preview, say("help.commands.words"), group=True)
    words_sub = p.add_subparsers(dest="words_action", required=True)
    words_add = words_sub.add_parser("add", parents=[common], help=say("help.options.words_add"))
    words_add.add_argument("--lang", required=True, help=say("help.options.quiz_lang"))
    words_add.add_argument("--stdin", action="store_true", help=say("help.options.words_stdin"))
    words_add.add_argument("--replace", metavar="CARD", help=say("help.options.words_replace"))
    words_add.set_defaults(render=render_preview)
    words_list = words_sub.add_parser("list", parents=[common], help=say("help.options.words_list"))
    words_list.add_argument("--lang", help=say("help.options.words_lang"))
    words_list.set_defaults(render=render_words)

    p = add("commit", cmd_commit, render_preview, say("help.commands.commit"))
    p.add_argument("--confirm", required=True, metavar="TOKEN", help=say("help.options.confirm"))

    p = add("course", cmd_course, render_courses, say("help.commands.course"), group=True)
    course_sub = p.add_subparsers(dest="course_action", required=True)
    course_list = course_sub.add_parser(
        "list", parents=[common], help=say("help.options.course_list")
    )
    course_list.add_argument("--base", choices=assets.BASES, help=say("help.options.base"))
    course_list.set_defaults(render=render_courses)
    course_sub.add_parser(
        "check", parents=[common], help=say("help.options.course_check")
    ).set_defaults(render=render_check)

    p = add(
        "quiz",
        cmd_quiz,
        render_quiz,
        say("help.commands.quiz"),
    )
    p.add_argument("--lang", help=say("help.options.quiz_lang"))
    p.add_argument("--base", choices=assets.BASES, help=say("help.options.base"))
    p.add_argument("--levels", help=say("help.options.quiz_levels"))
    p.add_argument("--count", type=int, default=quiz.STEP, help=say("help.options.quiz_count"))
    p.add_argument("--skip", type=int, default=0, help=say("help.options.quiz_skip"))
    p.add_argument(
        "--check",
        action="store_true",
        help=say("help.options.quiz_check"),
    )
    p.add_argument("--stdin", action="store_true", help=say("help.options.answers_stdin"))
    p.add_argument("--lenient", action="store_true", help=say("help.options.lenient"))

    p = add(
        "flag",
        cmd_flag,
        render_flag,
        say("help.commands.flag"),
    )
    p.add_argument("--card", required=True, help=say("help.options.card"))
    choice = p.add_mutually_exclusive_group()
    choice.add_argument("--stdin", action="store_true", help=say("help.options.flag_stdin"))
    choice.add_argument("--skip", action="store_true", help=say("help.options.flag_skip"))
    choice.add_argument("--clear", action="store_true", help=say("help.options.flag_clear"))
    p.add_argument("--send", action="store_true", help=say("help.options.flag_send"))

    p = add(
        "note",
        cmd_note,
        render_note,
        say("help.commands.note"),
    )
    p.add_argument("--card", required=True, help=say("help.options.card"))
    choice = p.add_mutually_exclusive_group(required=True)
    choice.add_argument("--stdin", action="store_true", help=say("help.options.note_stdin"))
    choice.add_argument("--clear", action="store_true", help=say("help.options.note_clear"))

    p = add("doctor", cmd_doctor, render_doctor, say("help.commands.doctor"))
    p.add_argument("--merge", action="store_true", help=say("help.options.merge"))
    p.add_argument("--repair", action="store_true", help=say("help.options.repair"))

    p = add(
        "login",
        cmd_login,
        render_login,
        say("help.commands.login"),
    )
    p.add_argument(
        "server", nargs="?", help=say("help.options.login_server", server=remote.DEFAULT_SERVER)
    )
    p.add_argument(
        "--code",
        action="store_true",
        help=say("help.options.code"),
    )
    p.add_argument(
        "--plan",
        choices=("folder", "account"),
        help=say("help.options.login_plan"),
    )
    p.add_argument("--again", action="store_true", help=say("help.options.again"))

    p = add(
        "logout",
        cmd_logout,
        render_simple("cli.logged_out"),
        say("help.commands.logout"),
    )
    p.add_argument("server", nargs="?", help=say("help.options.logout_server"))

    add("sync", cmd_sync, render_sync, say("help.commands.sync"))

    p = add("export", cmd_export, render_export, say("help.commands.export"))
    p.add_argument("file", help=say("help.options.export_file"))
    p.add_argument("--force", action="store_true", help=say("help.options.force"))
    p.add_argument(
        "--share",
        action="store_true",
        help=say("help.options.share_log"),
    )

    p = add(
        "import",
        cmd_import,
        render_preview,
        say("help.commands.import"),
    )
    p.add_argument("file", help=say("help.options.import_file"))
    return parser


def _utf8() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            with contextlib.suppress(ValueError, OSError):
                reconfigure(encoding="utf-8", errors="replace")


def start_screen() -> int:
    """`vocabbot` without a command: the plan of the day and a key that starts the session."""
    style = _style()
    print(style("VocabBot", "bold") + style(f" {__version__}", "dim"))
    try:
        learner = store.Learner(store.locate(None))
    except VocabError:
        print(assets.text("cli.start_no_learner"))
        print(style(assets.text("cli.start_help"), "dim"))
        return 0
    if remote.auto(learner.root, session.now_utc(), lambda: Catalog().installed()):
        learner.forget()
    catalog = Catalog(learner=learner.root)
    day = learner.today(session.now_utc())
    data = session.summary(learner, catalog, compute(learner, catalog, day))
    linked = remote.describe(learner.root)
    if linked is not None:
        data["sync"] = linked
    for line in render_summary(data):
        print(line)
    if not any(data["left"].values()):
        return 0
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print(style(assets.text("cli.start_hint"), "dim"))
        return 0
    from vocabbot import drill

    try:
        key = drill.read_key(style(assets.text("cli.start_keys"), "dim") + " ")
    except (EOFError, KeyboardInterrupt):
        return 0
    if key == "":
        run_drill(learner, catalog, day, lambda: Catalog().installed())
    return 0


# a linked folder fetches before these commands and sends after the others
SYNC_BEFORE = frozenset({"today", "next", "status", "drill", "plan", "words"})
# commands that write, including the changes a terminal approves at once (plan set, words
# add, doctor, import), whose previews in --json mode need nothing and change nothing
SYNC_AFTER = frozenset(
    {"answer", "grade", "regrade", "flag", "note", "commit", "plan", "words", "doctor", "import"}
)


def auto_sync(ctx: Context) -> dict[str, Any] | None:
    """The synchronisation around a command of a linked folder; nothing for other folders."""
    try:
        learner = ctx.learner()
    except VocabError:
        return None
    result = remote.auto(learner.root, session.now_utc(), _installed(ctx))
    if result is not None and result.get("received"):
        learner.forget()
        ctx._catalog = None
    return result


def _option(argv: list[str], name: str) -> str | None:
    """The value of an option before the parser reads the line: `--base en` or `--base=en`."""
    for place, part in enumerate(argv):
        if part == name:
            return argv[place + 1] if place + 1 < len(argv) else None
        if part.startswith(f"{name}="):
            return part.partition("=")[2]
    return None


def base_language(argv: list[str]) -> str | None:
    """The language the program speaks for this call: the one a new plan names (`--base`), the
    one of the learner's plan, or of VOCABBOT_BASE where there is no plan yet."""
    named = _option(argv, "--base")
    if named in assets.BASES:
        return named
    try:
        return store.base_of(store.locate(_option(argv, "--learner")))
    except (VocabError, OSError):
        return os.environ.get("VOCABBOT_BASE")


def main(argv: list[str] | None = None) -> int:
    given = list(sys.argv[1:] if argv is None else argv)
    with assets.speaking(base_language(given)):
        return run(given)


def _result(data: dict[str, Any]) -> str:
    """One JSON object; it names the learner's base language when that is not Polish."""
    spoken = {} if assets.base() == assets.BASES[0] else {"base": assets.base()}
    return json.dumps({**data, **spoken}, ensure_ascii=False, indent=1, default=str)


def run(argv: list[str]) -> int:
    _utf8()
    args = build_parser().parse_args(argv)
    if args.command is None:
        try:
            return start_screen()
        except VocabError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    ctx = Context(args=args, now=session.now_utc())
    try:
        if args.command in SYNC_BEFORE:
            auto_sync(ctx)
        data = args.handler(ctx)
        if args.command in SYNC_AFTER or (args.command == "today" and (args.extra or args.reviews)):
            done = auto_sync(ctx)
            if args.command == "commit" and done is not None:
                data["sync"] = done
    except VocabError as exc:
        if args.json:
            print(_result({"ok": False, "error": exc.as_dict()}))
        else:
            print(str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    except OSError as exc:
        error = VocabError(
            "io_error", path=str(exc.filename or ""), detail=exc.strerror or str(exc)
        )
        if args.json:
            print(_result({"ok": False, "error": error.as_dict()}))
        else:
            print(str(error), file=sys.stderr)
        return 1
    ok = bool(data.get("ok", True))
    if args.json:
        print(_result({"ok": ok, **{k: v for k, v in data.items() if k != "ok"}}))
    else:
        for line in args.render(data):
            print(line)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
