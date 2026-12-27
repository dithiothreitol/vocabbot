"""The tools of a chat application: their arguments, one language, the learner's own yes."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("mcp")

import anyio
import httpx2
from conftest import COURSES, correct
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server.mcpserver import MCPServer
from mcp.types import ElicitRequestFormParams, ElicitResult
from test_server import PASSWORD, Memory, _provider, live  # noqa: F401

from vocabbot import store
from vocabbot.courses import Catalog
from vocabbot.server import guides, tools
from vocabbot.server.accounts import Registry
from vocabbot.server.config import Settings
from vocabbot.server.service import HEAVY_HOURLY, Service

ACCOUNT = "a" * 32


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> MCPServer:
    """The tools of the server in this process, for one account with a plan of two languages."""
    settings = Settings(url="http://127.0.0.1:9", data=tmp_path / "server", timezone="UTC")
    service = Service(settings)
    # the answer of every card may be shown; test_a_young_word_is_typed_in_the_chat keeps the
    # default of a plan
    preview = service.setup(ACCOUNT, ["de:a1", "es:a1"], 6, ["typed_until=0"])
    assert service.call(ACCOUNT, ["commit", "--confirm", preview["token"]])["ok"]
    monkeypatch.setattr(tools, "_account", lambda: ACCOUNT)
    made = tools.tools_of(tools.Tools(service, Registry(settings.database)))
    built: MCPServer = MCPServer(name="vocabbot-test", tools=made)
    built.log = service.folder(ACCOUNT) / store.REVIEWS  # type: ignore[attr-defined]
    return built


def rows(server: MCPServer) -> list[dict[str, Any]]:
    log: Path = server.log  # type: ignore[attr-defined]
    text = log.read_text(encoding="utf-8") if log.is_file() else ""
    return [json.loads(line) for line in text.splitlines()]


def run(server: MCPServer, story: Callable[[Client], Any], **options: Any) -> None:
    async def talk() -> None:
        async with Client(server, **options) as client:
            await story(client)

    anyio.run(talk)


async def call(client: Client, name: str, **arguments: Any) -> dict[str, Any]:
    result = await client.call_tool(name, arguments)
    assert not result.is_error, result.content
    out: dict[str, Any] = json.loads(result.content[0].text)  # type: ignore[union-attr]
    return out


def test_every_tool_refuses_a_field_it_does_not_know(server: MCPServer) -> None:
    async def story(client: Client) -> None:
        listed = (await client.list_tools()).tools
        assert all(tool.input_schema["additionalProperties"] is False for tool in listed)
        for name, arguments in (
            ("vocab_next", {"langs": ["de"]}),
            ("vocab_today", {"language": "de"}),
            ("vocab_commit", {"token": "0" * 16, "approval": {"action": "accept"}}),
            (
                "vocab_answer",
                {"answers": [{"card": "de-c90001#p", "answer": "x", "grade": "know"}]},
            ),
        ):
            refused = await client.call_tool(name, arguments)
            assert refused.is_error
            assert "Extra inputs are not permitted" in refused.content[0].text  # type: ignore[union-attr]

    run(server, story)
    assert rows(server) == []


def test_a_session_in_one_language_through_the_tools(server: MCPServer) -> None:
    async def story(client: Client) -> None:
        batch = await call(client, "vocab_next", count=10, lang="es")
        assert {item["lang"] for item in batch["items"]} == {"es"} and len(batch["items"]) == 3
        first = batch["items"][0]
        out = await call(
            client,
            "vocab_answer",
            answers=[{"card": first["card"], "answer": "", "turn": first["turn"]}],
            then_next=True,
            lang="es",
        )
        assert out["next"]["items"][0]["lang"] == "es" and out["next"]["language"]["elsewhere"] == 3
        # what the next cards say already does not come twice
        assert not {"counter", "left", "view", "language"} & set(out)
        more = await call(client, "vocab_add_today", count=2, lang="es")
        assert more["added"]["new"] == 2 and more["next"]["language"]["code"] == "es"
        refused = await call(client, "vocab_next", lang="fr")
        assert refused["error"]["code"] == "lang_outside_plan"

    run(server, story)


def test_a_repeated_call_and_a_grade_before_the_answer(server: MCPServer) -> None:
    async def story(client: Client) -> None:
        item, other = (await call(client, "vocab_next", count=2))["items"]
        answers = [{"card": item["card"], "answer": "xxx", "turn": item["turn"]}]
        for _ in range(2):
            out = await call(client, "vocab_answer", answers=answers, then_next=True)
        assert out["results"][0]["repeated"] is True and out["next"]["items"][0] == other
        assert len(rows(server)) == 1
        early = await call(client, "vocab_grade", card=other["card"], grade="know")
        assert early["error"]["code"] == "reveal_first"
        shown = await call(client, "vocab_reveal", card=other["card"])
        assert shown["turn"] == other["turn"]
        for _ in range(2):
            saved = await call(
                client, "vocab_grade", card=other["card"], grade="almost", turn=other["turn"]
            )
        assert saved["grade"] == "almost" and saved["repeated"] is True
        assert len(rows(server)) == 2
        # the date of the card was set by the first grade, which can still be changed
        changed = await call(
            client, "vocab_regrade", card=other["card"], grade="dont_know", first=True
        )
        assert changed["was"] == "almost" and changed["kind"] == "learn"

    run(server, story)


def test_a_young_word_is_typed_in_the_chat(server: MCPServer) -> None:
    async def story(client: Client) -> None:
        change = await call(client, "vocab_plan_change", settings=["typed_until=21"])
        await call(client, "vocab_commit", token=change["token"])
        item = (await call(client, "vocab_next"))["items"][0]
        assert "reveal" not in item
        for tool, more in (("vocab_reveal", {}), ("vocab_grade", {"grade": "know"})):
            refused = await call(client, tool, card=item["card"], **more)
            assert refused["error"]["code"] == "type_young"
            assert "Wpisywanie nowych i młodych słów" in refused["error"]["message"]
            assert "typed_until" not in refused["error"]["message"]
        # "nie wiem" and "znam to słowo" need no answer on the screen
        saved = await call(client, "vocab_grade", card=item["card"], grade="dont_know")
        assert saved["grade"] == "dont_know" and saved["word"]["word"]
        assert len(rows(server)) == 1

    run(server, story)


def test_a_refusal_in_the_chat_names_no_command_of_the_terminal(server: MCPServer) -> None:
    texts = json.loads((Path(store.__file__).parent / "data/i18n/pl.json").read_text("utf-8"))
    # what the chat and the page can meet of the engine's refusals
    outside = {
        *("no_learner", "no_plan", "plan_exists", "signed_out", "not_linked", "login_refused"),
        *("login_timeout", "account_empty", "choose_plan", "file_exists", "other_account"),
        *("share_archive", "sync_failed", "nothing_to_import"),
    }
    for code, text in {**texts["errors"], **texts["errors_remote"]}.items():
        if code not in outside:
            assert "vocabbot " not in text or code in texts["errors_remote"], code
    assert not [text for text in texts["errors_remote"].values() if "vocabbot" in text]
    assert set(texts["errors_remote"]) <= set(texts["errors"])

    async def story(client: Client) -> None:
        far = "de-c90031#p"
        for name, arguments, code in (
            ("vocab_answer", {"answers": [{"card": far, "answer": "x"}]}, "not_in_today"),
            ("vocab_grade", {"card": far, "grade": "dont_know"}, "not_in_today"),
            ("vocab_reveal", {"card": far}, "reveal_not_waiting"),
            ("vocab_commit", {"token": "0" * 16}, "unknown_token"),
            ("vocab_plan_change", {"settings": ["new_per_day=500"]}, "plan_invalid"),
        ):
            out = await call(client, name, **arguments)
            error = out["error"] if "error" in out else out["results"][0]["error"]
            assert error["code"] == code and "vocabbot" not in error["message"]
        assert "Nowe słowa dziennie: wartość musi być od 0 do 100" in error["message"]
        first = await call(client, "vocab_note", card=far, note="jedna")
        assert "replaced" not in first
        second = await call(client, "vocab_note", card=far, note="druga")
        assert second["replaced"] == "jedna"

    run(server, story)


def test_the_level_test_goes_on_while_the_answers_do_not_decide(server: MCPServer) -> None:
    catalog = Catalog(COURSES)

    async def story(client: Client) -> None:
        step = {"level": "a1", "skip": 0, "count": 8}
        answers: list[dict[str, str]] = []
        path = []
        while step:
            path.append((step["level"], step["skip"]))
            asked = await call(
                client, "vocab_quiz", lang="de", levels=step["level"], skip=step["skip"]
            )
            assert len(asked["items"]) == 8
            for number, item in enumerate(asked["items"]):
                # one mistake in the first step of a1; nothing known in a2
                missed = step["level"] == "a2" or (step["skip"] == 0 and number == 0)
                given = "" if missed else correct(catalog, item["card"])
                answers.append({"card": item["card"], "answer": given})
            checked = await call(client, "vocab_quiz_check", answers=answers)
            step = checked.get("next")
        assert path == [("a1", 0), ("a1", 8), ("a2", 0)]
        assert checked["levels"]["a1"]["asked"] == 16 and checked["levels"]["a1"]["known"]
        assert checked["suggested_levels"] == "a2-b2"

    run(server, story)
    assert rows(server) == []


def test_a_change_is_saved_after_the_learners_own_yes(server: MCPServer) -> None:
    """An application with forms shows the preview to the learner; another one relies on the
    learner's yes in the conversation."""
    shown: list[str] = []

    def learner(action: str) -> Callable[..., Any]:
        async def reply(context: Any, params: ElicitRequestFormParams) -> ElicitResult:
            shown.append(params.message)
            assert params.requested_schema["properties"] == {}
            return ElicitResult(action=action, content={} if action == "accept" else None)

        return reply

    async def change(client: Client, value: int) -> dict[str, Any]:
        preview = await call(client, "vocab_plan_change", settings=[f"new_per_day={value}"])
        return await call(client, "vocab_commit", token=preview["token"])

    async def plan(client: Client) -> int:
        return int((await call(client, "vocab_plan"))["plan"]["new_per_day"])

    async def refuses(client: Client) -> None:
        out = await change(client, 12)
        assert out["ok"] is False and out["declined"] is True and "applied" not in out
        assert await plan(client) == 6

    async def agrees(client: Client) -> None:
        assert (await change(client, 12))["ok"] is True
        assert await plan(client) == 12
        # a token that waits no more needs no question: the save says why it refuses
        gone = await call(client, "vocab_commit", token="0" * 16)
        assert gone["error"]["code"] == "unknown_token"

    async def silent(client: Client) -> None:
        assert (await change(client, 9))["ok"] is True
        assert await plan(client) == 9

    for answer in ("decline", "cancel"):
        run(server, refuses, elicitation_callback=learner(answer))
    run(server, agrees, elicitation_callback=learner("accept"))
    assert len(shown) == 3 and all("Nowe słowa dziennie: 6 → 12" in text for text in shown)
    run(server, silent)
    # an application of an older protocol cannot be asked in the middle of a call
    run(server, silent_again := _saves(change, plan, 7), mode="legacy")
    run(server, silent_again, mode="legacy", elicitation_callback=learner("decline"))
    assert len(shown) == 3


def _saves(change: Callable[..., Any], plan: Callable[..., Any], value: int) -> Callable[..., Any]:
    async def story(client: Client) -> None:
        now = await plan(client)
        target = value if now != value else value + 1
        assert (await change(client, target))["ok"] is True
        assert await plan(client) == target

    return story


def test_the_form_works_over_the_servers_own_address(live: Settings) -> None:  # noqa: F811
    """The real transport keeps no session, so the question travels in the tool's result."""
    Registry(live.database).signup("ola", PASSWORD, None, True)
    asked: list[str] = []

    async def reply(context: Any, params: ElicitRequestFormParams) -> ElicitResult:
        asked.append(params.message)
        return ElicitResult(action="accept", content={})

    async def session() -> None:
        auth = _provider(
            live.url, {"action": "login", "login": "ola", "password": PASSWORD}, Memory()
        )
        async with (
            httpx2.AsyncClient(auth=auth, timeout=30) as http,
            Client(
                streamable_http_client(live.resource, http_client=http),
                elicitation_callback=reply,
            ) as client,
        ):
            preview = await call(client, "vocab_setup", languages=["de:a1"], new_per_day=5)
            assert (await call(client, "vocab_commit", token=preview["token"]))["ok"]
            assert (await call(client, "vocab_today"))["left"]["new"] == 5

    anyio.run(session)
    assert len(asked) == 1 and "niemiecki" in asked[0]


def test_the_instructions_say_what_matters_in_their_first_signs() -> None:
    """Some applications read only the first 512 signs of a server's instructions."""
    text = guides.instructions("https://vocab.example.org")
    assert "vocab_guide" in text[:512] and "Polish" in text[:512] and "vocab_commit" in text[:512]
    assert len(guides.INSTRUCTIONS) <= 512


def test_an_own_word_is_listed_and_corrected_in_the_chat(server: MCPServer) -> None:
    async def story(client: Client) -> None:
        added = await call(client, "vocab_words_add", lang="de", lines="der Trichtr = lejek")
        assert (await call(client, "vocab_commit", token=added["token"]))["ok"]
        (word,) = (await call(client, "vocab_words"))["words"]
        assert word["waiting_today"] is True and word["meaning"] == "lejek"
        fixed = await call(
            client,
            "vocab_words_add",
            lang="de",
            lines="der Trichter = lejek",
            replaces=word["card"],
        )
        assert "Będzie: der Trichter = lejek" in fixed["preview"]
        assert "Trichtr" not in json.dumps(fixed, ensure_ascii=False)
        assert (await call(client, "vocab_commit", token=fixed["token"]))["ok"]
        # an own word belongs to no course, so its report never leaves the learner
        report = await call(client, "vocab_flag", card=word["card"], note="literówka", send=True)
        assert report["sent"] is False
        aside = await call(client, "vocab_flag", card=word["card"], skip=True)
        assert aside["ok"]
        (word,) = (await call(client, "vocab_words", lang="de"))["words"]
        assert word["word"] == "der Trichter" and word["put_aside"] is True

    run(server, story)


def test_a_second_guide_comes_without_the_rules(server: MCPServer) -> None:
    async def text(client: Client, **arguments: Any) -> str:
        result = await client.call_tool("vocab_guide", arguments)
        return str(result.content[0].text)  # type: ignore[union-attr]

    async def story(client: Client) -> None:
        full = await text(client, topic="session")
        short = await text(client, topic="session", rules=False)
        assert full.startswith("# VocabBot rules") and "# Labels in Polish" in full
        assert short.startswith("# The daily session") and short.strip() in full
        assert "# Beside the card" not in full

    run(server, story)
    # an application that shows the card gets the part about short messages
    beside = guides.guide("session", rules=False, card=True)
    assert "# Beside the card" in beside
    assert "# Beside the card" not in guides.guide("words", card=True)


def test_long_calculations_have_a_limit_for_an_account(tmp_path: Path) -> None:
    settings = Settings(url="http://127.0.0.1:9", data=tmp_path / "server", timezone="UTC")
    service = Service(settings)
    other = "b" * 32
    for account in (ACCOUNT, other):
        preview = service.setup(account, ["de:a1"], 3, [])
        assert service.call(account, ["commit", "--confirm", preview["token"]])["ok"]
    codes = [
        service.call(ACCOUNT, ["replay", "--days", "0"]).get("error", {}).get("code")
        for _ in range(HEAVY_HOURLY + 1)
    ]
    assert codes[-1] == "calculation_limit" and "calculation_limit" not in codes[:-1]
    assert service.call(ACCOUNT, ["today"])["ok"]
    refused = service.call(other, ["plan", "fit"]).get("error", {}).get("code")
    assert refused not in ("calculation_limit", "calculation_busy")
