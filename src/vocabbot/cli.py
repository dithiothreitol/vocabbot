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
from typing import Any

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
        learner = self.learner()
        return store.learning_day(self.now, int(learner.plan()["day_starts_at"]), learner.zone())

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


def answer_lines(text: str) -> list[tuple[int, dict[str, Any] | None]]:
    """JSON lines {"card": ..., "answer": ...}; a line that is not one gives None."""
    out: list[tuple[int, dict[str, Any] | None]] = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
            if not isinstance(item["answer"], str):
                raise TypeError
            out.append((number, {"card": str(item["card"]), "answer": item["answer"]}))
        except (ValueError, KeyError, TypeError):
            out.append((number, None))
    return out


def finish_preview(ctx: Context, preview: dict[str, Any]) -> dict[str, Any]:
    """In a terminal ask the question; otherwise return the preview with its token."""
    if not ctx.interactive():
        return preview
    for line in preview["preview"]:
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
        extras = [assets.text(f"pos.{q['pos']}")] if q.get("pos") else []
        if q.get("with_article"):
            extras.append(assets.text("drill.with_article"))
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
    if data["off"]:
        lines.append(assets.text("cli.day_off"))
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
    if data.get("paced"):
        lines.append(style(assets.text("cli.paced", **data["paced"]), "dim"))
    if data.get("ahead_hint"):
        hint = data["ahead_hint"]
        lines.append(
            style(
                assets.text(
                    f"cli.ahead_{hint['reason']}",
                    count=hint["count"],
                    weekday=_weekday(hint["day"]),
                ),
                "cyan",
            )
        )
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
    word = describe_word(data["word"])
    grade = data["grade"]
    if grade in ("know", "known"):
        lines = [assets.text("cli.answer_know", word=word)]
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
            lines.append(
                assets.text(
                    "cli.status_leech", **{k: leech[k] for k in ("word", "meaning", "lapses")}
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
    return [*data["preview"], assets.text("gate.token", token=data["token"], expires=expires)]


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
        added = session.add_extra(learner, catalog, day, ctx.args.extra, ctx.args.reviews)
        # the cards just added come next: the reviews when both were asked for
        return with_next(ctx, added, "reviews" if ctx.args.reviews else "new")
    out = session.summary(learner, catalog, compute(learner, catalog, day))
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
        )
        return with_next(ctx, single, session.KIND_STAGE.get(single["kind"]))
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
                    with_progress=False,
                )
            )
        except VocabError as exc:
            results.append({"card": card, "error": exc.as_dict()})
            refused += 1
    counts = session.day_progress(learner, catalog, day)
    kinds = [r["kind"] for r in results if "kind" in r]
    stage = session.KIND_STAGE.get(kinds[-1]) if kinds else None
    data = {"ok": refused == 0, "results": results, "refused": refused, **counts}
    return with_next(ctx, data, stage)


def with_next(ctx: Context, data: dict[str, Any], stage: str | None = None) -> dict[str, Any]:
    """With --next, the result also holds the next cards, so a card needs one call.

    The next cards stay in the stage of the card just answered: a learner who
    chose the new words while reviews wait gets the next new word.
    """
    if not getattr(ctx.args, "next", False):
        return data
    count = batch_of(ctx)
    ahead = count if getattr(ctx.args, "ahead", False) else 0
    data["next"] = session.next_items(
        ctx.learner(), ctx.catalog(), ctx.day(), count=count, ahead=ahead, stage=stage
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
    )
    return with_next(ctx, graded, session.KIND_STAGE.get(graded["kind"]))


def cmd_reveal(ctx: Context) -> dict[str, Any]:
    try:
        learner: store.Learner | None = ctx.learner()
        day: date | None = ctx.day()
    except VocabError:
        learner, day = None, None
    return session.reveal(ctx.catalog(), ctx.args.card, learner, day)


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
    lines = [
        f"{match['card']} [{str(match['level']).upper()}] {describe_word(match['word'])}"
        for match in data["matches"]
    ]
    return lines or [assets.text("cli.no_match")]


def render_reveal(data: dict[str, Any]) -> list[str]:
    lines = [describe_word(data["word"])]
    if data["word"].get("note"):
        lines.append(assets.text("cli.note_line", note=data["word"]["note"]))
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
    learner = ctx.learner()
    preview = words.add_preview(learner, ctx.catalog(), ctx.args.lang, ctx.text(), ctx.now)
    return finish_preview(ctx, preview)


def cmd_commit(ctx: Context) -> dict[str, Any]:
    return gate.commit(ctx.args.confirm, ctx.pending_folders(), ctx.now, via="token")


def cmd_course(ctx: Context) -> dict[str, Any]:
    catalog = ctx.catalog()
    if ctx.args.course_action == "check":
        return courses.check(catalog)
    languages = {}
    for code, levels in catalog.installed().items():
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
        return quiz.check(catalog, lines, lenient=ctx.args.lenient)
    lang = (ctx.args.lang or "").strip().lower()
    installed = catalog.installed()
    if lang not in installed:
        raise VocabError("no_course", lang=lang)
    levels = store.parse_levels(ctx.args.levels) if ctx.args.levels else installed[lang]
    data = quiz.questions(catalog, lang, levels, ctx.args.count)
    return run_quiz(catalog, data, ctx.args.lenient) if ctx.interactive() else data


def run_quiz(catalog: Catalog, data: dict[str, Any], lenient: bool) -> dict[str, Any]:
    """The test in a terminal, level by level; it stops at the first level below the threshold."""
    levels = ", ".join(level.upper() for level in data["levels"])
    print(
        assets.text("quiz.title", name=assets.language_name(data["lang"]), levels=levels),
        flush=True,
    )
    given: list[dict[str, Any]] = []
    for level in data["levels"]:
        items = [item for item in data["items"] if item["level"] == level]
        if not items:
            continue
        print("\n" + assets.text("quiz.level", level=level.upper()))
        for n, item in enumerate(items, 1):
            prompt = assets.text("quiz.question", n=n, meaning=describe_question(item["question"]))
            given.append({"card": item["card"], "answer": input(prompt + "\n> ")})
        result = quiz.check(catalog, given, lenient=lenient)
        if not result["levels"][level]["known"]:
            print(assets.text("quiz.stop", percent=round(quiz.KNOWN_SHARE * 100)))
            break
    return quiz.check(catalog, given, lenient=lenient)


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
    )


def run_drill(
    learner: store.Learner,
    catalog: Catalog,
    day: date,
    installed: Callable[[], dict[str, list[str]]],
    *,
    ahead: int = 0,
    plain: bool = False,
) -> dict[str, Any]:
    """The terminal session; a linked folder sends its answers in the background and
    synchronises once more at the end."""
    from vocabbot import drill

    if sync.link_state(learner.root) is None:
        return drill.run(learner, catalog, day, ahead=ahead, plain=plain)

    def push() -> Any:
        return remote.auto(learner.root, session.now_utc(), installed, push_only=True)

    with remote.Pusher(learner.root, push):
        result = drill.run(learner, catalog, day, ahead=ahead, plain=plain)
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
        word = result["word"]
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
    return [assets.text(key, entry=data["entry"])]


def render_grade(data: dict[str, Any]) -> list[str]:
    if data["grade"] != "known":
        return render_answer(data)
    lines = [assets.text("cli.known", due=data.get("next_due", "-"))]
    if data.get("level_hint"):
        lines.append(assets.text("progress.level_hint", **data["level_hint"]))
    return lines


def render_regrade(data: dict[str, Any]) -> list[str]:
    return [
        assets.text(
            "cli.regraded",
            card=data["card"],
            was=assets.text(f"grades.{data['was']}"),
            grade=assets.text(f"grades.{data['grade']}"),
        )
    ]


def render_drill(data: dict[str, Any]) -> list[str]:
    return []


# ---------------------------------------------------------------- parser


def build_parser(
    parser_class: type[argparse.ArgumentParser] = argparse.ArgumentParser,
) -> argparse.ArgumentParser:
    """The program's options; `parser_class` lets a server turn a mistake into an error."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--json", action="store_true", help="print one JSON object (for the skills)"
    )
    common.add_argument("--learner", help="the learner's folder (default: the saved pointer)")
    common.add_argument("--today", help="the learning day as YYYY-MM-DD (default: today)")

    parser = parser_class(
        prog="vocabbot",
        description="Vocabulary in one to three languages at once, with spaced repetition.",
    )
    parser.add_argument("--version", action="version", version=f"vocabbot {__version__}")
    sub = parser.add_subparsers(dest="command")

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

    p = add("init", cmd_init, render_preview, "create a learner folder and a plan")
    p.add_argument("folder", nargs="?", help="the folder (default: ~/VocabBot)")
    p.add_argument(
        "--lang",
        action="append",
        default=[],
        metavar="CODE:LEVELS[:WEIGHT]",
        help="a language, e.g. de:a1-a2 or en:b1-b2:2; repeat for up to three",
    )
    p.add_argument("--new", type=int, default=15, help="new words a day (default 15)")
    p.add_argument("--base", default="pl", help="the base language (pl)")
    p.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="another plan setting, e.g. days_off=sun; repeat as needed",
    )

    p = add(
        "use", cmd_use, render_simple("cli.use"), "use an existing learner's folder from now on"
    )
    p.add_argument("folder", help="the folder that holds registers/plan.json")

    p = add("today", cmd_today, render_summary, "the plan of the day")
    p.add_argument("--extra", type=int, default=0, help="add this many new words to today")
    p.add_argument(
        "--reviews",
        type=int,
        default=0,
        help="add this many reviews to today: due ones over the limit, then later ones",
    )
    p.add_argument(
        "--next", action="store_true", help="with --extra or --reviews: also the next cards"
    )

    p = add("drill", cmd_drill, render_drill, "the day's session in the terminal")
    p.add_argument(
        "--ahead", type=int, default=0, help="also review this many cards before their day"
    )
    p.add_argument("--plain", action="store_true", help="plain text without colours")

    p = add("next", cmd_next, render_next, "the next cards, without their answers")
    p.add_argument(
        "--count", type=int, default=None, help="cards to show (default: the plan's batch, 1)"
    )
    p.add_argument("--ahead", type=int, default=0)
    p.add_argument(
        "--stage",
        choices=tuple(STAGES),
        help="the stage to take first: reviews, new (words) or drill",
    )

    p = add("answer", cmd_answer, render_answer, "grade a typed answer read from standard input")
    p.add_argument("--card", help="the card, e.g. de-c00042#p")
    p.add_argument("--stdin", action="store_true", help="read the answer from standard input")
    p.add_argument(
        "--batch",
        action="store_true",
        help='read JSON lines {"card": ..., "answer": ...} from standard input',
    )
    p.add_argument("--ahead", action="store_true", help="accept a card before its day")
    p.add_argument(
        "--next", action="store_true", help="also return the next cards (the plan's batch)"
    )

    p = add(
        "grade", cmd_grade, render_grade, "the learner's own grade: known, or a recognition card"
    )
    p.add_argument("--card", required=True)
    p.add_argument("--grade", required=True, choices=session.SELF_GRADES)
    p.add_argument("--ahead", action="store_true")
    p.add_argument(
        "--next", action="store_true", help="also return the next cards (the plan's batch)"
    )

    p = add(
        "lookup",
        cmd_lookup,
        render_lookup,
        "find course entries for a word or a Polish meaning read from standard input",
    )
    p.add_argument("--lang", required=True)
    p.add_argument("--stdin", action="store_true", help="read the word from standard input")

    p = add(
        "reveal",
        cmd_reveal,
        render_reveal,
        "the meaning of a recognition card, before the learner's own grade",
    )
    p.add_argument("--card", required=True)

    p = add("regrade", cmd_regrade, render_regrade, "change today's last grade of a card")
    p.add_argument("--card", required=True)
    p.add_argument("--grade", required=True, choices=("know", "almost", "dont_know"))

    add("status", cmd_status, render_status, "progress for each language")

    p = add("forecast", cmd_forecast, render_forecast, "daily load and when levels are complete")
    p.add_argument("--days", type=int, default=30)

    p = add("plan", cmd_plan, render_lines, "show or change the plan", group=True)
    plan_sub = p.add_subparsers(dest="plan_action", required=True)
    plan_sub.add_parser("show", parents=[common], help="show the plan").set_defaults(
        render=render_lines
    )
    plan_set = plan_sub.add_parser("set", parents=[common], help="change the plan (preview first)")
    plan_set.add_argument("assignments", nargs="+", metavar="KEY=VALUE")
    plan_set.set_defaults(render=render_preview)
    plan_sub.add_parser(
        "fit",
        parents=[common],
        help="FSRS-6 parameters fitted to the log, for the languages where they predict better"
        " (preview first)",
    ).set_defaults(render=render_preview)

    p = add(
        "replay",
        cmd_replay,
        render_replay,
        "replay the log and compare variants of the schedule with FSRS-6",
    )
    p.add_argument(
        "--share",
        type=float,
        default=replay.SHARE,
        help="the earlier part of the reviews a fitted variant learns from (default 0.7)",
    )
    p.add_argument(
        "--days", type=int, default=28, help="days of the simulated load (0 leaves it out)"
    )

    p = add("words", cmd_words, render_preview, "add own words (preview first)", group=True)
    words_sub = p.add_subparsers(dest="words_action", required=True)
    words_add = words_sub.add_parser(
        "add", parents=[common], help="add own words from standard input"
    )
    words_add.add_argument("--lang", required=True)
    words_add.add_argument("--stdin", action="store_true")
    words_add.set_defaults(render=render_preview)

    p = add("commit", cmd_commit, render_preview, "apply a previewed change")
    p.add_argument("--confirm", required=True, metavar="TOKEN")

    p = add("course", cmd_course, render_courses, "installed courses", group=True)
    course_sub = p.add_subparsers(dest="course_action", required=True)
    course_sub.add_parser("list", parents=[common]).set_defaults(render=render_courses)
    course_sub.add_parser("check", parents=[common]).set_defaults(render=render_check)

    p = add(
        "quiz",
        cmd_quiz,
        render_quiz,
        "a placement test: questions without answers, then --check grades the answers",
    )
    p.add_argument("--lang", help="the course language, e.g. de")
    p.add_argument("--levels", help="levels to test, e.g. a1-b2 (default: every level)")
    p.add_argument("--count", type=int, default=8, help="questions per level (default 8)")
    p.add_argument(
        "--check",
        action="store_true",
        help='grade JSON lines {"card": ..., "answer": ...} from standard input; writes nothing',
    )
    p.add_argument("--stdin", action="store_true", help="read the answers from standard input")
    p.add_argument(
        "--lenient", action="store_true", help="a missing diacritic does not lower a grade"
    )

    p = add(
        "flag",
        cmd_flag,
        render_flag,
        "report a mistake in an entry (the note on standard input), or put a word aside",
    )
    p.add_argument("--card", required=True)
    choice = p.add_mutually_exclusive_group()
    choice.add_argument("--stdin", action="store_true")
    choice.add_argument(
        "--skip", action="store_true", help="put the word aside without reporting a mistake"
    )
    choice.add_argument(
        "--clear", action="store_true", help="withdraw the report or bring the word back"
    )

    p = add(
        "note",
        cmd_note,
        render_note,
        "the learner's note for a word, shown with its answer (the text on standard input)",
    )
    p.add_argument("--card", required=True)
    choice = p.add_mutually_exclusive_group(required=True)
    choice.add_argument("--stdin", action="store_true", help="read the note from standard input")
    choice.add_argument("--clear", action="store_true", help="remove the note")

    p = add("doctor", cmd_doctor, render_doctor, "check the learner's folder")
    p.add_argument("--merge", action="store_true", help="join conflict copies (preview first)")
    p.add_argument("--repair", action="store_true", help="move damaged rows aside (preview first)")

    p = add(
        "login",
        cmd_login,
        render_login,
        "sign in to an account on a VocabBot server and link the folder to it (preview first)",
    )
    p.add_argument(
        "server", nargs="?", help=f"the server's address (default: {remote.DEFAULT_SERVER})"
    )
    p.add_argument(
        "--code",
        action="store_true",
        help="sign in with a short code confirmed on another device, without a browser here",
    )
    p.add_argument(
        "--plan",
        choices=("folder", "account"),
        help="whose plan holds when the folder and the account both have one",
    )
    p.add_argument("--again", action="store_true", help="sign in again even when signed in")

    p = add(
        "logout",
        cmd_logout,
        render_simple("cli.logged_out"),
        "end the program's connection to the account and unlink the folder",
    )
    p.add_argument("server", nargs="?", help="the server (default: the folder's link)")

    add("sync", cmd_sync, render_sync, "synchronise the folder with its account now")

    p = add("export", cmd_export, render_export, "save the record as a zip file")
    p.add_argument("file", help="the zip file to write")
    p.add_argument("--force", action="store_true", help="replace an existing file")
    p.add_argument(
        "--share",
        action="store_true",
        help="only the review log to pass on: no typed answers, own words, notes or dates",
    )

    p = add(
        "import",
        cmd_import,
        render_preview,
        "bring in a record from a zip file: a new folder, or the rows a folder lacks (preview"
        " first)",
    )
    p.add_argument("file", help="the zip file of vocabbot export or of the account page")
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
    day = store.learning_day(
        session.now_utc(), int(learner.plan()["day_starts_at"]), learner.zone()
    )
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


def main(argv: list[str] | None = None) -> int:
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
            print(json.dumps({"ok": False, "error": exc.as_dict()}, ensure_ascii=False, indent=1))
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
            print(json.dumps({"ok": False, "error": error.as_dict()}, ensure_ascii=False, indent=1))
        else:
            print(str(error), file=sys.stderr)
        return 1
    ok = bool(data.get("ok", True))
    if args.json:
        print(
            json.dumps(
                {"ok": ok, **{k: v for k, v in data.items() if k != "ok"}},
                ensure_ascii=False,
                indent=1,
                default=str,
            )
        )
    else:
        for line in args.render(data):
            print(line)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
