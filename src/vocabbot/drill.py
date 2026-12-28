"""The day's session in a terminal.

Every answer is written to the log the moment it is graded, so the learner may
stop at any card (/koniec, Ctrl+C or the end of input) and lose nothing. The
day runs in the engine's order (reviews, new words, drill); the learner moves
to another stage at any card (/new, /reviews, /drill), asks for more
new words (/more), and at the end of the day's list chooses between more
new words, the next round of reviews and the end. The plan's `answer_mode: self`
lets an empty Enter show the answer for the learner's own grade, as SuperMemo's
"Check" does; /t shows a sentence's translation the plan keeps back, /skip
puts a word aside and /note saves a note for the previous word. The session
draws with
term.py: colours and symbols where the terminal shows them,
plain text elsewhere. In an interactive terminal a finished card folds into
one line, so the screen keeps a short history of the session.
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from vocabbot import assets, families, session, store, term
from vocabbot.courses import Catalog, presentation, question, question_details
from vocabbot.errors import VocabError
from vocabbot.queue import STAGES, Item, compute, staged

QUIT = ":q"
COMMANDS = {
    ":q": "quit",
    "/q": "quit",
    "/quit": "quit",
    "/koniec": "quit",
    "/undo": "undo",
    "/cofnij": "undo",
    "/known": "known",
    "/znam": "known",
    "/?": "help",
    "/help": "help",
    "/pomoc": "help",
    "/new": "new",
    "/nowe": "new",
    "/reviews": "reviews",
    "/powtorki": "reviews",
    "/powtórki": "reviews",
    "/drill": "drill",
    "/practice": "drill",
    "/utrwalanie": "drill",
    "/more": "more",
    "/wiecej": "more",
    "/więcej": "more",
    "/t": "translation",
    "/skip": "skip",
    "/pomin": "skip",
    "/pomiń": "skip",
}  # the words of both base languages, whichever the learner has
NOTE_COMMANDS = ("/note", "/notatka")
BATCH = 5
MORE_NEW = 5  # new words added by /more and by "n" at the end of the day's list
MORE_REVIEWS = 10  # reviews of the next round, added at the end of the day's list
KEY_GRADES = {"1": "know", "2": "almost", "3": "dont_know"}
GRADE_COLOURS = {
    "know": "green",
    "known": "green",
    "almost": "yellow",
    "dont_know": "red",
    "new": "cyan",
}
NO_DIFF = {"wrong", "blank", "wrong_language"}
ACTIVITY_DAYS = 28


class Quit(Exception):
    """The learner ends the session."""


class Switch(Exception):
    """The learner moves to another stage; the card on screen stays in the queue."""


def read_key(prompt: str) -> str:
    """One key press; a whole line when the input is not a terminal."""
    print(prompt, end="", flush=True)
    if not sys.stdin.isatty():
        line = sys.stdin.readline()
        print()
        if line == "":
            raise EOFError
        return line.strip()[:1].lower()
    if sys.platform == "win32":
        import msvcrt

        key = msvcrt.getwch()
        if key in ("\x00", "\xe0"):
            msvcrt.getwch()  # an arrow or a function key
            key = ""
    else:
        import termios
        import tty

        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            key = sys.stdin.read(1)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
    print()
    if key == "\x03":
        raise KeyboardInterrupt
    if key in ("\x04", "\x1a"):
        raise EOFError
    if key == "\x1b":
        return "esc"
    return "" if key in ("\r", "\n") else key.lower()


def read_line(prompt: str) -> str:
    """A typed answer; with input from a pipe the answer is echoed, as a terminal would."""
    answer = input(prompt)
    if not sys.stdin.isatty():
        print(answer)
    return answer


def _raw(text: str) -> None:
    sys.stdout.write(text)
    sys.stdout.flush()


class Screen:
    """Where the session writes and reads; tests give their own functions."""

    def __init__(
        self,
        write: Callable[[str], None] = print,
        read_line: Callable[[str], str] = read_line,
        read_one: Callable[[str], str] = read_key,
        caps: term.Caps | None = None,
        raw: Callable[[str], None] = _raw,
    ) -> None:
        self.write = write
        self.read_line = read_line
        self.read_one = read_one
        self.caps = caps or term.Caps()
        self.style = term.Style(self.caps)
        self.raw = raw
        self.block: list[str] = []

    def show(self, text: str = "", *styles: str) -> None:
        line = self.style(text, *styles)
        self.write(line)
        self.block.append(line)

    def ask(self, prompt: str) -> str:
        answer = self.read_line(prompt)
        self.block.append(prompt + answer)
        return answer

    def key(self, prompt: str) -> str:
        pressed = self.read_one(prompt)
        self.block.append(prompt)
        return pressed

    def begin(self) -> None:
        """A new card starts; what is on screen stays."""
        self.block = []

    def fold(self, line: str | None, *, plain_too: bool = False) -> None:
        """Replace the card on screen by one line where the terminal can redraw.

        A terminal that cannot redraw keeps the card; the line follows only
        when `plain_too` asks for it (the result of an answer saved at once).
        """
        if self.caps.redraw and self.block:
            self.raw(term.erase(term.rows_of(self.block, self.caps.width)))
            if line is not None:
                self.write(line)
        elif line is not None and plain_too:
            self.write(line)
        self.block = []


def make_screen(plain: bool) -> Screen:
    return Screen(caps=term.detect(plain=plain))


# ---------------------------------------------------------------- pieces of a card


def lang_tag(lang: str) -> str:
    try:
        return str(assets.language(lang)["tag"])
    except KeyError:
        return lang.upper()


def lang_colour(lang: str) -> str:
    try:
        return str(assets.language(lang)["color"])
    except KeyError:
        return "white"


def word_details(word: dict[str, Any]) -> str:
    """Part of speech, gender, forms, Latin letters and pronunciation in one line."""
    details = [assets.text(f"pos.{word['pos']}")] if word.get("pos") else []
    if word.get("gender"):
        details.append(assets.text(f"genders.{word['gender']}"))
    for key, value in (word.get("forms") or {}).items():
        details.append(f"{assets.text(f'forms.{key}')} {value}")
    details += [str(word[key]) for key in ("stressed", "latin") if word.get(key)]
    if word.get("ipa"):
        details.append(str(word["ipa"]))
    return ", ".join(details)


def when_back(result: dict[str, Any]) -> str:
    """When the card comes back, as the engine says it; empty when the plan keeps it back."""
    return str(result.get("back") or "")


def written_date(day: date) -> str:
    weekday = assets.text(f"weekdays.{store.WEEKDAYS[day.weekday()]}")
    month = assets.text(f"months_genitive.{day.month}")
    return f"{weekday}, {day.day} {month}"


class Drill:
    def __init__(
        self,
        learner: store.Learner,
        catalog: Catalog,
        day: date,
        screen: Screen,
        clock: Callable[[], datetime],
        ahead: int,
        lang: str | None = None,
    ) -> None:
        self.learner = learner
        self.catalog = catalog
        self.day = day
        self.screen = screen
        self.style = screen.style
        self.clock = clock
        self.ahead = ahead
        self.lang = session.chosen_language(self.compute(), lang)  # one language, or all (None)
        self.stage: str | None = None  # the stage the learner chose; None is the engine's order
        self.counts: Counter[str] = Counter()
        self.failed: set[str] = set()
        self.done = 0
        self.total = 0
        self.last: dict[str, Any] | None = None  # the last saved answer, for /undo
        self.to_work_on: list[str] = []
        self.started = time.monotonic()

    def compute(self) -> Any:
        return compute(self.learner, self.catalog, self.day, ahead=self.ahead)

    # ------------------------------------------------------------ the session

    def run(self) -> dict[str, Any]:
        dp = self.compute()
        summary = session.summary(self.learner, self.catalog, dp, self.lang)
        self.header(summary)
        finished = False
        try:
            while True:
                dp = self.compute()
                pending = staged(
                    [item for item in dp.cards(self.lang) if item.card not in self.failed],
                    self.stage,
                )
                self.total = self.done + len(pending)
                if not pending:
                    finished = True
                    if not self.offer_more(dp):
                        break
                    finished = False
                    continue
                try:
                    # a new word is asked at once, as in SuperMemo, unless the plan shows it first
                    if pending[0].phase == "new" and not session.asks_new_words(dp.plan):
                        batch = [item for item in pending if item.phase == "new"][:BATCH]
                        for item in self.introduce(batch, len(pending)):
                            self.ask(item)
                    else:
                        self.ask(pending[0], left=len(pending))
                except Switch:
                    continue
        except (Quit, EOFError, KeyboardInterrupt):
            pass
        self.closing(finished)
        answered = sum(self.counts.values())
        return {"answered": answered, **dict(self.counts)}

    def header(self, summary: dict[str, Any]) -> None:
        style = self.style
        left = summary["left"]
        self.screen.write(style(f"VocabBot{style.sep}{written_date(self.day)}", "bold"))
        if any(left.values()):
            self.screen.write(
                style(assets.text("drill.summary", minutes=summary["minutes"], **left), "dim")
            )
        for note in summary["notes"]:
            for line in term.wrap(note["text"], style.width() - 2, ""):
                self.screen.write(style(line, "dim"))
        shows = session.self_assessed(self.learner.plan())
        self.screen.write(style(assets.text("drill.help_self" if shows else "drill.help"), "dim"))

    # ------------------------------------------------------------ stages and more cards

    def switch(self, stage: str) -> None:
        """Move to a stage that has cards; the card on screen waits in its own stage."""
        cards = self.compute().cards(self.lang)
        waiting = {item.phase for item in cards if item.card not in self.failed}
        if not waiting & set(STAGES[stage]):
            self.screen.show(f"  {assets.text(f'drill.stage_empty_{stage}')}", "yellow")
            return
        self.stage = stage
        self.screen.fold(None)
        self.screen.write(self.style(assets.text(f"drill.stage_{stage}"), "bold"))
        raise Switch

    def add_more(self, new: int = 0, reviews: int = 0) -> bool:
        """More new words or the next round of reviews for today; False when none joined."""
        result = session.add_extra(self.learner, self.catalog, self.day, new, reviews, self.lang)
        added = result["added"]["reviews" if reviews else "new"]
        key = "drill.added_reviews" if reviews else "drill.added_new"
        if not added:
            key = "drill.no_more_reviews" if reviews else "drill.no_more_new"
        self.screen.write(self.style(assets.text(key, count=added), "bold" if added else "yellow"))
        if added:
            self.stage = "reviews" if reviews else "new"
        return bool(added)

    def offer_more(self, dp: Any) -> bool:
        """At the end of the day's list: more new words, the next round of reviews, or the end."""
        available = session.more(dp, self.catalog, self.lang)
        reviews = available["reviews_due"] + available["reviews_ahead"]
        options = []
        if available["new"]:
            options.append(assets.text("drill.more_new", count=min(MORE_NEW, available["new"])))
        if reviews:
            options.append(assets.text("drill.more_reviews", count=min(MORE_REVIEWS, reviews)))
        if not options:
            return False
        self.screen.write(self.style(assets.text("drill.list_done"), "bold"))
        prompt = self.style.sep.join([*options, assets.text("drill.more_end")])
        key = self.screen.key(self.style(prompt, "dim") + " ")
        if key == "n" and available["new"]:
            return self.add_more(new=MORE_NEW)
        if key == assets.text("drill.key_reviews") and reviews:
            return self.add_more(reviews=MORE_REVIEWS)
        return False

    # ------------------------------------------------------------ the plan's view of a card

    def view(self) -> dict[str, str]:
        return session.view(self.learner.plan())

    def translation(self, polish: str | None) -> str | None:
        """A sentence's translation, unless the plan keeps it back for /t (or t)."""
        return polish if self.view()["sentence_translation"] == "shown" else None

    def word_of(self, entry: dict[str, Any]) -> dict[str, Any]:
        """The word with the learner's note, for the answer side of a card."""
        word = presentation(entry)
        note = self.learner.notes().get(str(entry["id"]))
        if note:
            word["note"] = note
        return word

    def note_line(self, word: dict[str, Any], indent: str = "  ") -> None:
        if word.get("note"):
            self.screen.show(f"{indent}{assets.text('cli.note_line', note=word['note'])}", "cyan")

    def card_head(self, item: Item, label: str) -> str:
        style = self.style
        colour = lang_colour(item.lang)
        left = (
            f"{style(style.glyph('bullet'), colour)} {style(lang_tag(item.lang), 'bold', colour)}"
        )
        left += f"  {style(label, 'dim')}"
        done = min(self.done, self.total)
        right = f"{style.bar(done, self.total, 10)} {style(f'{done}/{self.total}', 'dim')}"
        return term.spread(left, right, style.width())

    def sentence_lines(self, text: str | None, polish: str | None) -> None:
        width = self.style.width() - 2
        if text:
            for line in term.wrap(text, width, "  "):
                self.screen.show(line)
        if polish:
            for line in term.wrap(polish, width, "  "):
                self.screen.show(line, "dim")

    # ------------------------------------------------------------ new words

    def introduce(self, batch: list[Item], left: int) -> list[Item]:
        to_test = []
        style = self.style
        for index, item in enumerate(batch, 1):
            self.screen.begin()
            word = presentation(item.entry)
            label = f"{assets.text('drill.new_word')} {index}/{len(batch)}"
            self.screen.show(self.card_head(item, label))
            self.screen.show(f"  {style(word['word'], 'bold')}{style.sep}{word['meaning']}")
            details = word_details(word)
            if details:
                self.screen.show(f"  {details}", "dim")
            if word.get("also"):
                self.screen.show(f"  {assets.text('drill.also')} {', '.join(word['also'])}", "dim")
            polish = self.translation(word.get("example_pl"))
            self.sentence_lines(word.get("example"), polish)
            keys = assets.text("drill.intro_keys")
            if word.get("example_pl") and polish is None:
                keys += style.sep + assets.text("drill.key_translation")
            key = self.screen.key(style(keys, "dim") + " ")
            reviews = assets.text("drill.key_reviews")
            while key in (reviews, "t"):
                if key == reviews:
                    self.switch("reviews")  # leaves the word when reviews wait, else says so
                elif word.get("example_pl"):
                    self.screen.show(f"  {word['example_pl']}", "dim")
                key = self.screen.key(style(keys, "dim") + " ")
            if key in ("q", "esc"):
                raise Quit
            if key == assets.text("drill.key_known"):
                self.save_known(item, word)
                continue
            self.screen.fold(self.line_for(item, "new", f"{word['word']} = {word['meaning']}"))
            to_test.append(item)
        if to_test:
            self.screen.write(style(assets.text("drill.test_title"), "bold"))
        return to_test

    def save_known(self, item: Item, word: dict[str, Any]) -> None:
        try:
            result = session.self_grade(
                self.learner,
                self.catalog,
                self.day,
                self.clock(),
                item.card,
                "known",
                source="cli",
                with_progress=False,
            )
        except VocabError as exc:
            self.screen.show(f"  {exc}", "red")
            self.failed.add(item.card)
            return
        self.counts["known"] += 1
        self.done += 1
        self.last = self.remember(item.card, "known", word["word"], str(result["kind"]))
        summary = f"{word['word']} = {word['meaning']}"
        self.screen.fold(
            self.line_for(item, "known", summary, assets.text("drill.known_saved")), plain_too=True
        )
        hint = result.get("level_hint")
        if hint:
            self.screen.show("  " + assets.text("progress.level_hint", **hint), "dim")

    # ------------------------------------------------------------ questions

    def ask(self, item: Item, left: int | None = None) -> None:
        style = self.style
        self.screen.begin()
        phase = assets.text(f"phases.{item.phase}")
        q = question(item.entry, item.direction)
        self.screen.show(self.card_head(item, phase))
        if item.direction != "p":
            self.recognition(item, q)
            return
        extras = question_details(q)
        line = f"  {style(str(q['meaning']), 'bold')}"
        if extras:
            line += style(style.sep + ", ".join(extras), "dim")
        self.screen.show(line)
        if q.get("hint"):
            self.screen.show(f"  {q['hint']}", "dim")
        self.sentence_lines(q.get("sentence"), self.translation(q.get("sentence_pl")))
        self.remark(item)
        start = time.monotonic()
        while True:
            given = self.typed_answer(item, q)
            if given is None:
                return
            if not given.strip() and session.may_reveal(self.compute(), item.card):
                self.self_check(item, start)
                return
            ms = int((time.monotonic() - start) * 1000)
            dp = self.compute()
            ahead = item.phase == "ahead"
            try:
                entry, kind, state = session.classify(
                    dp, self.catalog, self.learner, item.card, ahead=ahead
                )
            except VocabError as exc:
                self.screen.show(f"  {exc}", "red")
                self.failed.add(item.card)
                return
            verdict = session.evaluate(dp, self.catalog, entry, given)
            if not session.is_synonym(verdict):
                break
            # another right word for the same meaning: nothing is saved, the card asks again
            again = session.ask_again(self.catalog, item.card, entry, given, verdict)
            self.screen.show(f"  {again['message']}", "yellow")
        word = self.word_of(entry)
        if verdict.grade == "know":
            grade = session.logged_grade(dp, kind, "know", entry, self.catalog)
            result = self.save(dp, item, entry, kind, state, grade, verdict, given, ms, ahead)
            summary = f"{q['meaning']} {style.glyph('arrow')} {word['word']}"
            if verdict.errors:
                remarks = ", ".join(assets.text(f"error_classes.{e}") for e in verdict.errors)
                summary += f"  ({remarks})"
            back = when_back(result)
            if grade == "known":
                back = f"{assets.text('drill.known_saved')}{style.sep}{back}"
            self.screen.fold(self.line_for(item, grade, summary, back), plain_too=True)
            self.family_lines(result, word)
            if kind == "learn":
                self.first_contact(word)
            return
        self.show_verdict(verdict, word, given)
        proposed = session.logged_grade(dp, kind, verdict.grade, entry, self.catalog)
        keys = "drill.grade_keys_drill" if kind == "drill" else "drill.grade_keys"
        grade_name = assets.text(f"grades.{proposed}")
        key = self.screen.key(style(assets.text(keys, grade=grade_name), "dim") + " ")
        grade = session.logged_grade(dp, kind, KEY_GRADES.get(key, proposed), entry, self.catalog)
        result = self.save(dp, item, entry, kind, state, grade, verdict, given, ms, ahead)
        summary = f"{q['meaning']} {style.glyph('arrow')} {word['word']}"
        if verdict.errors and grade not in ("know", "known"):
            errors = ", ".join(assets.text(f"error_classes.{e}") for e in verdict.errors)
            summary += f"  ({errors})"
            self.to_work_on.append(f"{word['word']} ({errors})")
        self.screen.fold(self.line_for(item, grade, summary, when_back(result)))
        self.family_lines(result, word)
        self.hard_line(result)
        if key in ("q", "esc"):
            raise Quit

    def typed_answer(self, item: Item, q: dict[str, Any]) -> str | None:
        """What the learner typed for the card, after the commands it held; None when a
        command took the card out of the queue or saved it."""
        style = self.style
        while True:
            given = self.screen.ask(style(style.glyph("prompt"), "cyan", "bold") + " ")
            typed = given.strip()
            if typed and typed.split(maxsplit=1)[0].lower() in NOTE_COMMANDS:
                self.note(" ".join(typed.split(maxsplit=1)[1:]))
                continue
            command = COMMANDS.get(typed.lower())
            if command is None:
                if typed.startswith("/") and len(typed) > 1:
                    # no word of a course starts with a slash: a slip in a command is no answer
                    text = assets.text("drill.unknown_command", command=typed)
                    self.screen.show(f"  {text}", "yellow")
                    continue
                return given
            if command == "quit":
                raise Quit
            if command == "help":
                self.help()
            elif command == "translation":
                if q.get("sentence_pl"):
                    self.screen.show(f"  {q['sentence_pl']}", "dim")
            elif command == "skip":
                self.skip(item, q)
                return None
            elif command == "undo":
                self.undo()
            elif command in STAGES:
                self.switch(command)
            elif command == "more":
                if self.add_more(new=MORE_NEW):
                    self.screen.fold(None)
                    raise Switch
            elif command == "known":
                if item.phase == "new":
                    self.save_known(item, presentation(item.entry))
                    return None
                self.screen.show(f"  {assets.text('drill.known_only_new')}", "yellow")

    def remember(self, card: str, grade: str, word: str, kind: str) -> dict[str, Any]:
        """The last saved answer, for /undo and /note."""
        return {"card": card, "grade": grade, "word": word, "kind": kind}

    def self_check(self, item: Item, start: float) -> None:
        """answer_mode self: the answer shown at an empty Enter and the learner's own grade."""
        style = self.style
        try:
            shown = session.reveal(self.catalog, item.card, self.learner, self.day)
        except VocabError as exc:
            self.screen.show(f"  {exc}", "red")
            self.failed.add(item.card)
            return
        word = shown["word"]
        self.screen.show(
            f"  {style.glyph('result')} {style(word['word'], 'bold')}{style.sep}{word['meaning']}"
        )
        details = word_details(word)
        if details:
            self.screen.show(f"    {details}", "dim")
        self.note_line(word, "    ")
        # the time up to the answer on screen, which is the time of the recall
        ms = int((time.monotonic() - start) * 1000)
        drill = shown.get("phase") == "drill"
        allowed = ("1", "3") if drill else ("1", "2", "3")
        if "known" in shown.get("grades", ()):
            prompt = assets.text("drill.self_keys_new")
        else:
            prompt = assets.text("drill.self_keys_drill" if drill else "drill.self_keys")
        key = ""
        while key not in allowed:
            key = self.screen.key(style(prompt, "dim") + " ")
            if key in ("q", "esc"):
                raise Quit
        try:
            result = session.self_grade(
                self.learner,
                self.catalog,
                self.day,
                self.clock(),
                item.card,
                KEY_GRADES[key],
                ahead=item.phase == "ahead",
                source="cli",
                ms=ms,
                with_progress=False,
                seen=True,
            )
        except VocabError as exc:
            self.screen.show(f"  {exc}", "red")
            self.failed.add(item.card)
            return
        grade = str(result["grade"])
        self.counts[grade] += 1
        self.done += 1
        self.last = self.remember(item.card, grade, word["word"], str(result["kind"]))
        summary = f"{word['meaning']} {style.glyph('arrow')} {word['word']}"
        back = when_back(result)
        if grade == "known":
            back = f"{assets.text('drill.known_saved')}{style.sep}{back}".rstrip(style.sep)
        self.screen.fold(self.line_for(item, grade, summary, back))
        self.family_lines(result, word)
        self.hard_line(result)

    def remark(self, item: Item) -> None:
        """A pause before the only card left, which was asked a moment ago."""
        if session.just_asked(self.compute(), item):
            self.screen.show(f"  {assets.text('drill.just_asked')}", "dim")

    def hard_line(self, result: dict[str, Any]) -> None:
        """A word forgotten many times: a note with an association is the way to keep it."""
        if result.get("hard"):
            self.screen.show(
                f"  {result['hard']['text']} ({assets.text('drill.note_command')})", "dim"
            )

    def family_lines(self, result: dict[str, Any], word: dict[str, Any]) -> None:
        """The family of the answered word in the other languages of the set (plan
        `together`); a card still waiting today, or one whose word answers a waiting
        card, shows no word."""
        family = result.get("family")
        if not family:
            return
        style = self.style
        lines = []
        for row in family["rows"]:
            name = assets.language_name(row["lang"])
            instead = families.held_back(row)
            if instead:
                shown = style(instead, "dim")
            else:
                shown = "".join(
                    str(part) if same else style(str(part), "bold", "yellow")
                    for part, same in row["parts"]
                )
            lines.append(f"    {style(name, 'dim')}  {shown}")
        rule = family.get("rule")
        if rule:
            endings = " · ".join(f"-{ending}" for ending in rule.values())
            lines.append(f"    {style(assets.text('family.rule', endings=endings), 'dim')}")
        self.screen.show(f"  {style(assets.text('family.title'), 'dim')}")
        for line in lines:
            self.screen.show(line)

    def skip(self, item: Item, q: dict[str, Any]) -> None:
        """/skip: the word leaves the queue without a report; `flag --clear` brings it back."""
        try:
            session.flag(
                self.learner, self.catalog, item.card, self.clock(), skip=True, day=self.day
            )
        except VocabError as exc:
            self.screen.show(f"  {exc}", "red")
            return
        self.screen.fold(None)
        text = assets.text("drill.skipped", meaning=q.get("meaning", ""), card=item.card)
        self.screen.write(self.style(text, "yellow"))

    def note(self, text: str) -> None:
        """/note: the learner's note for the previous word, shown with its answer."""
        if self.last is None:
            self.screen.show(f"  {assets.text('drill.nothing_to_note')}", "yellow")
            return
        if not text:
            self.screen.show(f"  {assets.text('drill.note_usage')}", "yellow")
            return
        try:
            session.save_note(self.learner, self.catalog, self.last["card"], self.clock(), text)
        except VocabError as exc:
            self.screen.show(f"  {exc}", "red")
            return
        self.screen.show(f"  {assets.text('drill.note_saved', word=self.last['word'])}", "green")

    def first_contact(self, word: dict[str, Any]) -> None:
        """A new word answered right at once: its forms and example, seen for the first time."""
        details = word_details(word)
        if details:
            self.screen.write(self.style(f"  {details}", "dim"))
        if word.get("example"):
            for line in term.wrap(str(word["example"]), self.style.width() - 2, "  "):
                self.screen.write(line)

    def save(
        self,
        dp: Any,
        item: Item,
        entry: dict[str, Any],
        kind: str,
        state: Any,
        grade: str,
        verdict: Any,
        given: str,
        ms: int,
        ahead: bool,
    ) -> dict[str, Any]:
        result = session.record(
            self.learner,
            dp,
            item.card,
            entry,
            kind,
            state,
            grade,
            self.clock(),
            verdict=verdict,
            given=given,
            ms=ms,
            source="cli",
            ahead=ahead,
            catalog=self.catalog,
        )
        self.counts[grade] += 1
        self.done += 1
        self.last = self.remember(item.card, grade, result["word"]["word"], kind)
        return result

    def show_verdict(self, verdict: Any, word: dict[str, Any], given: str) -> None:
        style = self.style
        grade = verdict.grade
        colour = GRADE_COLOURS[grade]
        head = f"{style.glyph(grade)} {assets.text(f'grades.{grade}')}"
        if verdict.errors:
            errors = ", ".join(assets.text(f"error_classes.{e}") for e in verdict.errors)
            head += f"{style.sep}{errors}"
        self.screen.show(f"  {style(style.glyph('result'), 'dim')} {style(head, colour, 'bold')}")
        if verdict.other_lang:
            other = assets.language_name(verdict.other_lang)
            # "almost": the spelling of another language, and the difference follows
            key = "cli.other_lang_near" if grade == "almost" else "cli.other_lang"
            self.screen.show(f"    {assets.text(key, lang=other)}", colour)
        target = verdict.matched or word["word"]
        if given.strip() and not set(verdict.errors) & NO_DIFF:
            wrong, right, caret = term.difference(given.strip(), str(target), style)
            arrow = style.glyph("arrow")
            self.screen.show(f"    {wrong} {arrow} {right}")
            if caret:
                self.screen.show(
                    f"    {' ' * (term.width_of(given.strip()) + len(arrow) + 2)}{caret}"
                )
            if target != word["word"]:
                self.screen.show(f"    {style(word['word'], 'bold')}")
        else:
            self.screen.show(f"    {style(word['word'], 'bold')}")
        details = word_details(word)
        if details:
            self.screen.show(f"    {details}", "dim")
        self.note_line(word, "    ")
        if word.get("example"):
            width = style.width() - 4
            for line in term.wrap(str(word["example"]), width, "    "):
                self.screen.show(line)

    def recognition(self, item: Item, q: dict[str, Any]) -> None:
        style = self.style
        self.screen.show(f"  {style(str(q['word']), 'bold')}")
        self.sentence_lines(q.get("sentence"), None)
        self.remark(item)
        start = time.monotonic()
        key = self.screen.key(style(assets.text("drill.show_meaning"), "dim") + " ")
        if key in ("q", "esc"):
            raise Quit
        ms = int((time.monotonic() - start) * 1000)
        word = self.word_of(item.entry)
        self.screen.show(f"  {style.glyph('result')} {style(word['meaning'], 'bold')}")
        details = word_details(word)
        if details:
            self.screen.show(f"    {details}", "dim")
        self.note_line(word, "    ")
        key = ""
        while key not in KEY_GRADES:
            key = self.screen.key(style(assets.text("drill.recognize_keys"), "dim") + " ")
            if key in ("q", "esc"):
                raise Quit
        grade = KEY_GRADES[key]
        try:
            result = session.self_grade(
                self.learner,
                self.catalog,
                self.day,
                self.clock(),
                item.card,
                grade,
                ahead=item.phase == "ahead",
                source="cli",
                ms=ms,
                with_progress=False,
                seen=True,
            )
        except VocabError as exc:
            self.screen.show(f"  {exc}", "red")
            self.failed.add(item.card)
            return
        grade = str(result["grade"])  # the drill has two grades, a new word may be "known"
        self.counts[grade] += 1
        self.done += 1
        self.last = self.remember(item.card, grade, word["word"], str(result["kind"]))
        summary = f"{word['word']} {style.glyph('arrow')} {word['meaning']}"
        self.screen.fold(self.line_for(item, grade, summary, when_back(result)))

    # ------------------------------------------------------------ commands

    def help_answer(self) -> str:
        plan = self.learner.plan()
        if not session.self_assessed(plan):
            return "help_answer"
        return "help_answer_young" if int(plan["typed_until"]) else "help_answer_self"

    def help(self) -> None:
        view = self.view()
        keys = [
            self.help_answer(),
            "help_known",
            "help_undo",
            "help_stages",
            "help_more",
            "help_skip",
            "help_note",
        ]
        if view["sentence_translation"] == "hidden":
            keys.append("help_translation")
        for key in [*keys, "help_quit"]:
            self.screen.show(f"  {assets.text(f'drill.{key}', count=MORE_NEW)}", "dim")

    def undo(self) -> None:
        """/undo: another grade for the last answer, on the learner's request.

        After a drill answer a key (`drill.key_first`) goes to the day's first grade of
        the card, the one that set its date.
        """
        if self.last is None:
            self.screen.show(f"  {assets.text('drill.nothing_to_undo')}", "yellow")
            return
        word, was = self.last["word"], self.last["grade"]
        first = None
        if self.last["kind"] == "drill":
            answered = self.compute().today.rows.get(self.last["card"])
            first = answered[0].grade if answered else None
        if first is None:
            key = self.undo_key("drill.undo_keys", word, was)
        else:
            name = assets.text(f"grades.{first}")
            key = self.undo_key("drill.undo_keys_drill", word, was, first=name)
            if key == assets.text("drill.key_first"):
                self.change_grade(self.undo_key("drill.undo_keys", word, first), first, True)
                return
        self.change_grade(key, was, False)

    def undo_key(self, text: str, word: str, grade: str, **params: str) -> str:
        prompt = assets.text(text, word=word, grade=assets.text(f"grades.{grade}"), **params)
        return self.screen.key(self.style(prompt, "dim") + " ")

    def change_grade(self, key: str, was: str, first: bool) -> None:
        """Save the grade of a key for the last answer, or for the day's first one."""
        grade = KEY_GRADES.get(key)
        if self.last is None or grade is None or grade == was:
            return
        try:
            result = session.regrade(
                self.learner,
                self.catalog,
                self.day,
                self.clock(),
                self.last["card"],
                grade,
                first=first,
                source="cli",
            )
        except VocabError as exc:
            self.screen.show(f"  {exc}", "red")
            return
        self.counts[was] -= 1
        self.counts[grade] += 1
        if grade == "know":
            prefix = f"{self.last['word']} ("
            self.to_work_on = [w for w in self.to_work_on if not w.startswith(prefix)]
        text = assets.text(
            "drill.undone", word=self.last["word"], grade=assets.text(f"grades.{grade}")
        )
        back = when_back(result)
        self.screen.show(f"  {text}{self.style.sep + back if back else ''}", "green")
        if not first:
            self.last["grade"] = grade

    # ------------------------------------------------------------ lines and the end

    def line_for(self, item: Item, grade: str, summary: str, right: str = "") -> str:
        style = self.style
        glyph = style(style.glyph(grade), GRADE_COLOURS.get(grade, "white"), "bold")
        tag = style(lang_tag(item.lang), lang_colour(item.lang))
        left = f"{glyph} {tag}  {summary}"
        return term.spread(left, style(right, "dim"), style.width()) if right else left

    def closing(self, finished: bool) -> None:
        style = self.style
        answered = sum(self.counts.values())
        minutes = max(1, round((time.monotonic() - self.started) / 60)) if answered else 0
        self.screen.write(style.rule())
        title = assets.text("drill.finished" if finished else "drill.saved_progress")
        line = title
        if answered:
            line += style.sep + assets.text("drill.answered_short", count=answered, minutes=minutes)
        self.screen.write(style(line, "bold"))
        if answered:
            parts = []
            for grade in ("know", "almost", "dont_know", "known"):
                if self.counts[grade]:
                    glyph = style(style.glyph(grade), GRADE_COLOURS[grade], "bold")
                    parts.append(f"{glyph} {self.counts[grade]} {assets.text(f'grades.{grade}')}")
            self.screen.write("  " + "   ".join(parts))
        if self.to_work_on:
            text = assets.text("drill.work_on", words=", ".join(self.to_work_on[:6]))
            for wrapped in term.wrap(text, style.width() - 2, "  "):
                self.screen.write(wrapped)
        after = self.compute()
        elsewhere = len(after.sequence) - len(after.cards(self.lang))
        if elsewhere:
            self.screen.write("  " + assets.text("drill.elsewhere", count=elsewhere))
        following = session.tomorrow(after)
        if following.get("off"):
            self.screen.write("  " + assets.text("cli.tomorrow_off"))
        elif following["reviews"] or following["new"]:
            numbers = {key: following[key] for key in ("reviews", "new", "minutes")}
            self.screen.write("  " + assets.text("cli.tomorrow", **numbers))
        activity = self.activity()
        if any(activity):
            streak = self.streak()
            self.screen.write(
                "  "
                + assets.text("drill.activity", days=ACTIVITY_DAYS)
                + "  "
                + style.spark(activity)
                + style(style.sep + assets.text("drill.streak", days=streak), "dim")
            )

    def activity(self) -> list[int]:
        rows = compute(self.learner, self.catalog, self.day).book.rows
        per_day = Counter(row.day for row in rows)
        first = self.day - timedelta(days=ACTIVITY_DAYS - 1)
        return [per_day.get(first + timedelta(days=n), 0) for n in range(ACTIVITY_DAYS)]

    def streak(self) -> int:
        days = {row.day for row in compute(self.learner, self.catalog, self.day).book.rows}
        return session.streak(days, self.day, self.learner.plan()["days_off"])


def run(
    learner: store.Learner,
    catalog: Catalog,
    day: date,
    *,
    ahead: int = 0,
    plain: bool = False,
    screen: Screen | None = None,
    clock: Callable[[], datetime] = session.now_utc,
    lang: str | None = None,
) -> dict[str, Any]:
    drill = Drill(learner, catalog, day, screen or make_screen(plain), clock, ahead, lang)
    return drill.run()
