"""The tools a chat application calls: VocabBot's commands with the learner's account.

Every tool takes the arguments of a command of the program and returns the same JSON.
A tool refuses a field it does not know, so a request the server would not carry out
never looks as if it had been. `vocab_commit` asks the learner itself where the
application can show a form.

The annotations of the tools name a function of `tools_of`, so this module evaluates
them at once: it has no `from __future__ import annotations`.
"""

import json
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Annotated, Any, Literal, TypeVar

import anyio.to_thread
from mcp.server.apps import client_supports_apps
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.elicitation import AcceptedElicitation, ElicitationResult
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.resolve import Elicit, Resolve
from mcp.server.mcpserver.tools import Tool
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from vocabbot import assets
from vocabbot.server import guides
from vocabbot.server.accounts import Registry
from vocabbot.server.service import ASSIGNMENT, Service

# Previews and `vocab_reveal` count as reading: they leave the learner's record as it is
# (a preview waits half an hour for its token, a reveal is noted for the day), so an
# application may run them without a question and keep its question for the save.
READ = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)
WRITE = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False
)
# the card a chat application that supports MCP Apps shows with the session's results
CARD = "ui://vocabbot/card.html"
CARD_META: dict[str, Any] = {"ui": {"resourceUri": CARD}, "openai/outputTemplate": CARD}
# what a result says once, in `next`, when it holds the next cards
REPEATED = frozenset({"counter", "done", "left", "language", "minutes", "more", "view"})
# the first protocol whose tool call can come back with a question for the learner
ASKS_FROM = "2026-07-28"

Card = Annotated[
    str, Field(max_length=40, description="a card id from an earlier result, e.g. de-c00042#p")
]
Lang = Annotated[
    str, Field(pattern=r"^[a-z]{2}$", description="a course language, e.g. de (vocab_courses)")
]
OnlyLang = Annotated[
    str | None,
    Field(
        pattern=r"^[a-z]{2}$",
        description="only when the learner wants one language now, by its code (de, nb)."
        " Give it with every call of that session; without it the plan's languages mix.",
    ),
]
Turn = Annotated[
    int | None,
    Field(
        ge=0,
        le=1000,
        description="the `turn` of the question, copied from the item it came with; a call"
        " repeated after a lost result is then saved once",
    ),
]
Settings = Annotated[
    list[Annotated[str, Field(max_length=200)]],
    Field(max_length=20, description="plan settings as KEY=VALUE, e.g. days_off=sun"),
]
F = TypeVar("F", bound=Callable[..., Any])


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card: Card
    answer: str = Field(
        max_length=500,
        description="the learner's answer exactly as typed; an empty string when unknown",
    )
    turn: Turn = None


Answers = Annotated[list[Answer], Field(min_length=1, max_length=200)]


class Approval(BaseModel):
    """The learner's yes to a previewed change: the form has no fields, its button answers."""


def _account() -> str:
    token = get_access_token()
    if token is None or not token.subject:
        raise ToolError("VocabBot needs a signed-in account")
    return token.subject


def _lines(answers: list[Answer]) -> str:
    return "\n".join(
        json.dumps(item.model_dump(exclude_none=True), ensure_ascii=False) for item in answers
    )


def _once(data: dict[str, Any]) -> dict[str, Any]:
    """A result without the fields its `next` repeats: the counter, what is left, the view."""
    following = data.get("next")
    if not isinstance(following, dict):
        return data
    return {
        key: value
        for key, value in data.items()
        if key not in REPEATED or following.get(key) != value
    }


def asks_the_learner(ctx: Context[Any, Any]) -> bool:
    """The application can put a question to the learner in the middle of a tool call."""
    if str(ctx.protocol_version or "") < ASKS_FROM:
        return False
    capabilities = ctx.client_capabilities
    asked = capabilities.elicitation if capabilities is not None else None
    # an application that names no kind of question supports the form (the first kind)
    return asked is not None and (asked.form is not None or asked.url is None)


class Tools:
    """The tools of the server, bound to its engine and its accounts."""

    def __init__(self, service: Service, registry: Registry) -> None:
        self.service = service
        self.registry = registry

    async def run(self, argv: list[str], text: str = "") -> str:
        account = _account()
        self.registry.touch(account, time.time())
        data = await anyio.to_thread.run_sync(self.service.call, account, argv, text)
        return json.dumps(_once(data), ensure_ascii=False, separators=(",", ":"))

    async def setup(self, languages: list[str], new_per_day: int, settings: list[str]) -> str:
        account = _account()
        self.registry.touch(account, time.time())
        zone = self.registry.timezone(account)
        data = await anyio.to_thread.run_sync(
            self.service.setup, account, languages, new_per_day, settings, zone
        )
        return json.dumps(data, ensure_ascii=False, separators=(",", ":"))

    def speaking(self) -> AbstractContextManager[None]:
        """The texts inside come in the base language of the account that calls."""
        return assets.speaking(self.service.base_of(_account()))

    async def waiting(self, token: str) -> list[str] | None:
        """The lines of the preview that waits under `token`, or None when none does."""
        return await anyio.to_thread.run_sync(self.service.pending, _account(), token)


def _strict(tool: Tool) -> Tool:
    """The tool with an argument model that refuses a field it does not know."""
    model = tool.fn_metadata.arg_model
    settings = {"model_config": ConfigDict(extra="forbid"), "__module__": model.__module__}
    strict: type[Any] = type(model.__name__, (model,), settings)
    tool.fn_metadata.arg_model = strict
    tool.parameters = strict.model_json_schema(by_alias=True)
    return tool


def tools_of(tools: Tools) -> list[Tool]:
    """Every tool of the server, in the order a chat application lists them."""
    made: list[Tool] = []

    def tool(
        name: str, title: str, description: str, annotations: ToolAnnotations, card: bool = False
    ) -> Callable[[F], F]:
        def keep(fn: F) -> F:
            built = Tool.from_function(
                fn,
                name=name,
                title=title,
                description=description,
                annotations=annotations,
                meta=CARD_META if card else None,
                structured_output=False,
            )
            made.append(_strict(built))
            return fn

        return keep

    @tool(
        "vocab_guide",
        "Zasady VocabBota",
        "The rules and steps for VocabBot. Call it before the first VocabBot step of a"
        " conversation, with the topic that fits: session (the daily session), start (setup,"
        " placement test, changes of the plan), coach (explanations, mnemonics, the weekly"
        " review) or words (own words, reports of mistakes in the course). For another topic"
        " in the same conversation give `rules` false: the rules and labels stay the same.",
        READ,
    )
    async def vocab_guide(
        topic: Literal["session", "start", "coach", "words"],
        ctx: Context[Any, Any],
        rules: bool = True,
    ) -> str:
        with tools.speaking():
            return guides.guide(topic, rules=rules, card=client_supports_apps(ctx))

    @tool(
        "vocab_today",
        "Plan dnia",
        "The learner's day: reviews due, new words and drill per language, the minutes it"
        " takes, what is done and left with the counter line, sentences worth saying about"
        " the day (`notes`), tomorrow (`tomorrow`), what can still be added today (`more`) and"
        " the words first shown today. Writes nothing.",
        READ,
        card=True,
    )
    async def vocab_today(lang: OnlyLang = None) -> str:
        return await tools.run(["today", *_only(lang)])

    @tool(
        "vocab_add_today",
        "Więcej na dziś",
        "Add to today's session, only when the learner asks for more: `count` new words on"
        " top of the day's number, or `reviews` more reviews (the next round: due cards over"
        " the limit or of a day off first, then the cards with the nearest later dates), in"
        " every language of the plan or in one (`lang`). The result says how many joined"
        " (`added`) and holds the next cards (`next`).",
        WRITE,
        card=True,
    )
    async def vocab_add_today(
        count: Annotated[int, Field(ge=0, le=100)] = 0,
        reviews: Annotated[int, Field(ge=0, le=200)] = 0,
        lang: OnlyLang = None,
    ) -> str:
        if count + reviews < 1:
            raise ToolError("give count (new words) or reviews, at least 1")
        argv = ["today", "--extra", str(count), "--reviews", str(reviews), "--next"]
        return await tools.run([*argv, *_only(lang)])

    @tool(
        "vocab_next",
        "Następne karty",
        "The next cards of today's session: as many as the plan's batch (1 by default, one"
        " card at a time) unless `count` says otherwise. Without `stage` the engine's order"
        " holds: reviews, new words, drill. `stage` (reviews, new or drill) brings the cards"
        " of the stage the learner chose first, at any moment of the session; `lang` keeps"
        " the session to one language. Every card shows only its question; one with reveal:"
        " true may be shown when the learner asks (vocab_reveal), who then grades it, or"
        " typed (vocab_answer). A new word (phase new) holds"
        " its word for an introduction only with the plan's new_words set to show."
        " Calling it again returns the same cards until answers come in.",
        READ,
        card=True,
    )
    async def vocab_next(
        count: Annotated[int | None, Field(ge=1, le=50)] = None,
        stage: Literal["reviews", "new", "drill"] | None = None,
        lang: OnlyLang = None,
    ) -> str:
        argv = ["next"]
        if count is not None:
            argv += ["--count", str(count)]
        if stage is not None:
            argv += ["--stage", stage]
        return await tools.run([*argv, *_only(lang)])

    @tool(
        "vocab_answer",
        "Ocena odpowiedzi",
        "Grade the learner's typed answers to the cards of the last vocab_next, exactly as"
        " typed (an unknown answer as an empty string), each with the `turn` of its question."
        " Returns the engine's grade with its error classes, the right word, and what is left"
        " today. A result with `again` saved nothing: the learner gave another right word, so"
        " show its `message` and ask the same card once more. With `then_next` the result also"
        " holds the next cards (`next`) of the same stage, so the session needs one call per"
        " card.",
        WRITE,
        card=True,
    )
    async def vocab_answer(answers: Answers, then_next: bool = False, lang: OnlyLang = None) -> str:
        argv = ["answer", "--batch", "--stdin", *(["--next"] if then_next else [])]
        return await tools.run([*argv, *_only(lang)], _lines(answers))

    @tool(
        "vocab_grade",
        "Własna ocena",
        "Save the grade the learner chose, for any card. After vocab_reveal: know, almost or"
        " dont_know, or in the drill know or dont_know, as the reveal's `grades` say; know"
        " and almost are refused when the answer was not shown. Without a reveal: dont_know"
        " when the learner gives up, and known at a word's first showing when the learner"
        " says they knew it before the course. Never choose a grade for the learner. The"
        " result may hold `level_hint`; with `then_next` it also holds the next cards"
        " (`next`) of the same stage.",
        WRITE,
        card=True,
    )
    async def vocab_grade(
        card: Card,
        grade: Literal["known", "know", "almost", "dont_know"],
        turn: Turn = None,
        then_next: bool = False,
        lang: OnlyLang = None,
    ) -> str:
        argv = ["grade", "--card", card, "--grade", grade]
        argv += ["--turn", str(turn)] if turn is not None else []
        argv += ["--next"] if then_next else []
        return await tools.run([*argv, *_only(lang)])

    @tool(
        "vocab_reveal",
        "Pokaż odpowiedź",
        "The answer of a card waiting today, for the learner's own grade, once the learner"
        " tried to recall it and asked to see it. It works for a card whose item holds"
        " reveal: true; a card without the field is typed (vocab_answer, with an empty string"
        " when the learner does not know). The result names the grades to choose from"
        ' (`grades`; `known` is "wiem" at a new word); the learner\'s choice goes to'
        " vocab_grade.",
        READ,
        card=True,
    )
    async def vocab_reveal(card: Card) -> str:
        return await tools.run(["reveal", "--card", card])

    @tool(
        "vocab_regrade",
        "Zmiana oceny",
        "Change a grade of today, only when the learner explicitly asks for that card: the"
        " card's last grade, or with `first` true the day's first one, which set the date of"
        " the card and stays as it was after a drill answer.",
        WRITE,
    )
    async def vocab_regrade(
        card: Card, grade: Literal["know", "almost", "dont_know"], first: bool = False
    ) -> str:
        argv = ["regrade", "--card", card, "--grade", grade]
        return await tools.run([*argv, *(["--first"] if first else [])])

    @tool(
        "vocab_lookup",
        "Szukaj w kursie",
        "Find course entries by a word (with or without its article) or by a word of its"
        " meaning in the learner's base language: meaning, gender, forms, example. Up to ten"
        " matches. A word the session still asks for today comes with `waiting_today` and"
        " without its answer.",
        READ,
    )
    async def vocab_lookup(lang: Lang, text: Annotated[str, Field(max_length=200)]) -> str:
        return await tools.run(["lookup", "--lang", lang, "--stdin"], text)

    @tool(
        "vocab_status",
        "Postępy",
        "Progress per language: words met, recalled today and settled, words per level,"
        " recall over 30 days, error classes, hard words, mix-ups between languages, recent"
        " words, the streak, and the schedule in force.",
        READ,
    )
    async def vocab_status() -> str:
        return await tools.run(["status"])

    @tool(
        "vocab_forecast",
        "Prognoza",
        "The daily load in the coming days (reviews, new words, minutes) and the days when"
        " each level has been introduced in full.",
        READ,
    )
    async def vocab_forecast(days: Annotated[int, Field(ge=1, le=365)] = 30) -> str:
        return await tools.run(["forecast", "--days", str(days)])

    @tool(
        "vocab_plan",
        "Plan nauki",
        "The learner's plan: languages, levels, weights, new words a day and the other settings.",
        READ,
    )
    async def vocab_plan() -> str:
        return await tools.run(["plan", "show"])

    @tool(
        "vocab_plan_change",
        "Zmiana planu (podgląd)",
        "Preview a change of the plan from KEY=VALUE settings, e.g. new_per_day=10,"
        " lang.fr=a1-a2, lang.es=paused, days_off=sat,sun, retention=0.85. base=en or base=pl"
        " changes the learner's base language. The preview says what changes and how the daily"
        " load changes. Changes nothing: vocab_commit with the token saves it after the"
        " learner's yes.",
        READ,
    )
    async def vocab_plan_change(settings: Settings) -> str:
        for setting in settings:
            if not ASSIGNMENT.match(setting):
                raise ToolError(f"a setting is KEY=VALUE: {setting[:80]}")
        return await tools.run(["plan", "set", *settings])

    @tool(
        "vocab_plan_fit",
        "Dopasowanie harmonogramu (podgląd)",
        "Preview FSRS-6 parameters fitted to the learner's log, only for the languages where"
        " they predict the later reviews better than the defaults. It takes half a minute with"
        " a long log. Changes nothing: vocab_commit with the token saves them after the"
        " learner's yes.",
        READ,
    )
    async def vocab_plan_fit() -> str:
        return await tools.run(["plan", "fit"])

    @tool(
        "vocab_replay",
        "Porównanie harmonogramów",
        "Replay the learner's log: predictions of every review by FSRS-6 and by variants"
        " fitted to the earlier part of the log (log loss, RMSE, AUC against FSRS-6), and a"
        " simulation of the coming weeks. Writes nothing.",
        READ,
    )
    async def vocab_replay(
        share: Annotated[float, Field(ge=0.3, le=0.9)] = 0.7,
        days: Annotated[int, Field(ge=0, le=90)] = 28,
    ) -> str:
        return await tools.run(["replay", "--share", str(share), "--days", str(days)])

    @tool(
        "vocab_words_add",
        "Własne słowa (podgląd)",
        "Preview adding the learner's own words in one language, one per line:"
        " 'der Hund = pies', 'laufen [verb] = biec', 'l'ami (m) = przyjaciel | example |"
        " translation', or a JSON object per line. With `replaces` (the card of an own word"
        " from vocab_words) the one line corrects that word and its reviews stay. Changes"
        " nothing: vocab_commit with the token saves them after the learner's yes.",
        READ,
    )
    async def vocab_words_add(
        lang: Lang,
        lines: Annotated[str, Field(max_length=40000)],
        replaces: Card | None = None,
    ) -> str:
        argv = ["words", "add", "--lang", lang, "--stdin"]
        return await tools.run([*argv, *(["--replace", replaces] if replaces else [])], lines)

    @tool(
        "vocab_words",
        "Własne słowa",
        "The learner's own words, the newest first, with their cards: to correct one"
        " (vocab_words_add with `replaces`) or to put it aside (vocab_flag with `skip`). A"
        " word the session still asks for today comes with `waiting_today` and without its"
        " spelling.",
        READ,
    )
    async def vocab_words(lang: OnlyLang = None) -> str:
        return await tools.run(["words", "list", *_only(lang)])

    async def ask_learner(token: str, ctx: Context[Any, Any]) -> Approval | Elicit[Approval]:
        """The form with the preview, or a plain yes when the application cannot show one: the
        learner has then agreed in the conversation, as the guide asks."""
        if not asks_the_learner(ctx):
            return Approval()
        lines = await tools.waiting(token)
        if lines is None:
            return Approval()  # nothing to approve: the save answers with the reason
        with tools.speaking():
            return Elicit(assets.text("chat.approve", change="\n".join(lines)), Approval)

    @tool(
        "vocab_commit",
        "Zapis zmiany",
        "Save a previewed change (the first plan, a change of the plan, fitted parameters,"
        " own words) with its token, only after the learner's explicit yes to that preview"
        " in a later message. Some applications also ask the learner in a form; `declined`"
        " means that the learner refused there and nothing was saved.",
        WRITE,
    )
    async def vocab_commit(
        token: Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")],
        approval: Annotated[ElicitationResult[Approval], Resolve(ask_learner)],
    ) -> str:
        if not isinstance(approval, AcceptedElicitation):
            with tools.speaking():
                message = assets.text("chat.declined")
            refused = {"ok": False, "declined": True, "message": message}
            return json.dumps(refused, ensure_ascii=False, separators=(",", ":"))
        return await tools.run(["commit", "--confirm", token])

    @tool(
        "vocab_courses",
        "Kursy",
        "The installed courses: the languages and the number of words per level.",
        READ,
    )
    async def vocab_courses() -> str:
        return await tools.run(["course", "list"])

    @tool(
        "vocab_quiz",
        "Test poziomujący",
        "Questions of a placement test in one language, without their answers: `count` of each"
        " of `levels`. Ask one level at a time, eight questions a step, starting with a1, and"
        " then do what `next` of vocab_quiz_check says. Writes nothing.",
        READ,
    )
    async def vocab_quiz(
        lang: Lang,
        levels: Annotated[str, Field(pattern=r"^[abcABC][12]([-,][abcABC][12])*$")] = "a1",
        count: Annotated[int, Field(ge=1, le=20)] = 8,
        skip: Annotated[
            int, Field(ge=0, le=24, description="questions of the level asked before in this test")
        ] = 0,
    ) -> str:
        argv = ["quiz", "--lang", lang, "--levels", levels.lower(), "--count", str(count)]
        return await tools.run([*argv, "--skip", str(skip)])

    @tool(
        "vocab_quiz_check",
        "Ocena testu",
        "Grade the answers of a placement test (every answer given so far in the test)."
        " Returns the grade of each word, the levels known, the suggested levels and, while"
        " the test goes on, `next`: the `level`, `skip` and `count` for vocab_quiz. Writes"
        " nothing.",
        READ,
    )
    async def vocab_quiz_check(answers: Answers, lenient: bool = False) -> str:
        argv = ["quiz", "--check", "--stdin", *(["--lenient"] if lenient else [])]
        return await tools.run(argv, _lines(answers))

    @tool(
        "vocab_flag",
        "Zgłoszenie błędu albo odłożenie słowa",
        "Report a mistake in a course entry with the learner's note, or with skip true put a"
        " word aside that the learner does not want to learn; either way the card leaves the"
        " queue until clear true brings it back with the date it had. A report stays with the"
        " learner; send true also shows it to the author of the courses (the entry, the day"
        " and the note, never the account), only after the learner agreed to that. The result"
        " holds the day's counter after the change.",
        WRITE,
    )
    async def vocab_flag(
        card: Card,
        note: Annotated[str, Field(max_length=500)] = "",
        skip: bool = False,
        clear: bool = False,
        send: bool = False,
    ) -> str:
        if clear:
            return await tools.run(["flag", "--card", card, "--clear"])
        if skip:
            return await tools.run(["flag", "--card", card, "--skip"])
        argv = ["flag", "--card", card, *(["--send"] if send else [])]
        if note.strip():
            return await tools.run([*argv, "--stdin"], note)
        return await tools.run(argv)

    @tool(
        "vocab_note",
        "Notatka do słowa",
        "Save the learner's own note for a word (up to 500 characters: an association, a"
        " usage, a trap), shown with the word's answer and never with its question; clear true"
        " removes it. Only text the learner wrote or explicitly accepted. A word has one"
        " note: `replaced` in the result is the earlier one, which the new note took over.",
        WRITE,
    )
    async def vocab_note(
        card: Card,
        note: Annotated[str, Field(max_length=500)] = "",
        clear: bool = False,
    ) -> str:
        if clear:
            return await tools.run(["note", "--card", card, "--clear"])
        if not note.strip():
            raise ToolError("give the note's text, or clear true to remove it")
        return await tools.run(["note", "--card", card, "--stdin"], note)

    @tool(
        "vocab_setup",
        "Nowy plan (podgląd)",
        "Preview the first plan of the learner's account: languages as code:levels[:weight]"
        " (de:a1-a2, es:b1-b2:2), new words a day for all languages together, and more"
        " settings as KEY=VALUE. Several languages learn the same words unless settings hold"
        " together=none, so ask the learner which they want; base=en or base=pl among them is"
        " the learner's base language (of meanings, translations and texts), by default the"
        " account's. Changes nothing: vocab_commit with the token saves it after the learner's"
        " yes.",
        READ,
    )
    async def vocab_setup(
        languages: Annotated[
            list[Annotated[str, Field(max_length=20)]], Field(min_length=1, max_length=6)
        ],
        new_per_day: Annotated[int, Field(ge=0, le=100)] = 15,
        settings: Settings | None = None,
    ) -> str:
        return await tools.setup(languages, new_per_day, list(settings or []))

    return made


def _only(lang: str | None) -> list[str]:
    return ["--lang", lang] if lang is not None else []
