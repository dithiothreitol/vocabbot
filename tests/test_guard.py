"""What strangers can do to the server: limits, applications, redirects and passwords."""

from __future__ import annotations

import json
import re
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

import pytest

pytest.importorskip("mcp")

import anyio
import httpx2
import uvicorn

from vocabbot.server import guard
from vocabbot.server.accounts import (
    CLIENT_IDLE,
    CLIENT_KEPT,
    CLIENTS_WAITING,
    REFRESH_GRACE,
    Registry,
    TokenRow,
)
from vocabbot.server.app import build
from vocabbot.server.cli import main
from vocabbot.server.config import Mail, Settings
from vocabbot.server.guard import Guard, network
from vocabbot.server.oauth import same_program

PASSWORD = "correct horse battery"
CALLBACK = "http://127.0.0.1:3030/callback"


# ---------------------------------------------------------------- the guard by itself


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def ask(
    app: Guard, path: str, body: bytes = b"", *, client: str = "10.0.0.1", sized: bool = True
) -> tuple[int, dict[str, str], bytes]:
    """One request straight to the application, without a network."""

    async def run() -> tuple[int, dict[str, str], bytes]:
        parts = [body[at : at + 1000] for at in range(0, len(body), 1000)] or [b""]
        sent: list[Any] = []

        async def receive() -> Any:
            part = parts.pop(0)
            return {"type": "http.request", "body": part, "more_body": bool(parts)}

        async def send(message: Any) -> None:
            sent.append(message)

        headers = [(b"content-length", str(len(body)).encode())] if sized else []
        scope = {"type": "http", "method": "POST", "path": path, "headers": headers}
        await app({**scope, "client": (client, 1)}, receive, send)
        start = sent[0]
        names = {name.decode(): value.decode() for name, value in start["headers"]}
        return start["status"], names, sent[1]["body"]

    return anyio.run(run)


def _echo(status: int = 200, headers: tuple[tuple[bytes, bytes], ...] = ()) -> Any:
    """An application that answers with the length of the body it read."""

    async def app(scope: Any, receive: Any, send: Any) -> None:
        size = 0
        while True:
            message = await receive()
            size += len(message["body"])
            if not message["more_body"]:
                break
        await send({"type": "http.response.start", "status": status, "headers": list(headers)})
        await send({"type": "http.response.body", "body": str(size).encode()})

    return app


def test_a_stranger_cannot_send_more_than_a_form_holds() -> None:
    app = Guard(_echo(), lambda: None, secure=False)
    for sized in (True, False):
        assert ask(app, "/register", b"x" * guard.FORM, sized=sized)[::2] == (200, b"16384")
        status, _, body = ask(app, "/register", b"x" * (guard.FORM + 1), sized=sized)
        assert status == 413 and json.loads(body) == {"error": "too_large"}
    assert ask(app, "/mcp", b"x" * 100_000)[0] == 200
    assert ask(app, "/mcp", b"x" * (guard.CALL + 1))[0] == 413
    # /sync and /api read their bodies themselves
    assert ask(app, "/sync", b"x" * (guard.CALL + 1))[0] == 200


def test_registrations_from_one_address_have_a_limit_for_an_hour() -> None:
    clock, cleaned = Clock(), []
    app = Guard(_echo(), lambda: cleaned.append(clock.now), secure=False, clock=clock)
    limit = guard.CALLS["/register"]
    assert {ask(app, "/register")[0] for _ in range(limit)} == {200}
    status, headers, _ = ask(app, "/register")
    assert status == 429 and headers["retry-after"] == "3600"
    # another address, another page and the next hour are not concerned
    assert ask(app, "/register", client="10.0.0.2")[0] == 200
    assert ask(app, "/login")[0] == 200
    clock.now = guard.HOUR
    assert ask(app, "/register")[0] == 200
    assert cleaned == [guard.HOUR] and len(app.calls._seen) == 1


def test_a_home_network_counts_as_one_address() -> None:
    assert network("2001:db8:1:2:aaaa::1") == network("2001:db8:1:2:bbbb::9")
    assert network("2001:db8:1:2::1") != network("2001:db8:1:3::1")
    assert network("::ffff:10.0.0.1") == network("10.0.0.1") == "10.0.0.1"
    assert network("testclient") == "testclient"


def test_the_answers_carry_the_headers_of_the_server() -> None:
    challenge = ((b"www-authenticate", b'Bearer error="invalid_token"'),)
    _, headers, _ = ask(Guard(_echo(401, challenge), lambda: None, secure=True), "/mcp")
    assert headers["www-authenticate"] == 'Bearer error="invalid_token", scope="vocab"'
    assert headers["strict-transport-security"].startswith("max-age=")
    _, headers, _ = ask(Guard(_echo(), lambda: None, secure=False), "/")
    assert "strict-transport-security" not in headers


def test_a_failed_cleaning_does_not_fail_the_request(capsys: pytest.CaptureFixture[str]) -> None:
    clock = Clock()

    def clean() -> None:
        raise OSError("disk")

    app = Guard(_echo(), clean, secure=False, clock=clock)
    clock.now = guard.HOUR
    assert ask(app, "/")[0] == 200
    assert "expired records were not removed: disk" in capsys.readouterr().out


# ---------------------------------------------------------------- applications and tokens


def test_an_application_nobody_signed_in_with_is_forgotten(tmp_path: Path) -> None:
    registry = Registry(tmp_path / "accounts.db")
    account = registry.signup("ola", PASSWORD, None, True).id
    now = time.time()
    for name in ("idle", "linked", "asked", "used"):
        registry.save_client(name, "{}")
    registry.track_grant("g1", account, "linked", now)
    row = TokenRow("refresh", "linked", account, ["vocab"], "r", "g1", now + 2 * CLIENT_KEPT)
    registry.save_token("token", row)
    registry.save_request("asked", "{}", 2 * CLIENT_IDLE)
    registry.use_client("used", now)
    registry.purge(now + CLIENT_IDLE - 60)
    assert registry.client("idle")
    registry.purge(now + CLIENT_IDLE + 60)
    kept = [name for name in ("idle", "linked", "asked", "used") if registry.client(name)]
    assert kept == ["linked", "asked", "used"]
    registry.purge(now + CLIENT_KEPT + 60)
    assert registry.client("linked") and not registry.client("used")


def test_waiting_applications_never_fill_the_disk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert CLIENTS_WAITING * guard.FORM < 64 * 1024 * 1024
    monkeypatch.setattr("vocabbot.server.accounts.CLIENTS_WAITING", 3)
    registry = Registry(tmp_path / "accounts.db")
    registry.save_client("in-use", "{}")
    registry.use_client("in-use")
    for number in range(5):
        registry.save_client(f"c{number}", "{}")
    left = [name for name in ("in-use", *(f"c{n}" for n in range(5))) if registry.client(name)]
    assert left == ["in-use", "c2", "c3", "c4"]


def test_an_older_data_file_keeps_its_applications(tmp_path: Path) -> None:
    import sqlite3

    with sqlite3.connect(tmp_path / "accounts.db") as db:
        db.execute("CREATE TABLE clients (id TEXT PRIMARY KEY, info TEXT, created REAL)")
        db.execute("INSERT INTO clients VALUES ('old', '{}', ?)", (time.time() - 5 * CLIENT_IDLE,))
    db.close()
    registry = Registry(tmp_path / "accounts.db")
    registry.purge()
    assert registry.client("old") == "{}"


def test_a_refresh_token_answers_twice_and_then_never(tmp_path: Path) -> None:
    registry = Registry(tmp_path / "accounts.db")
    account = registry.signup("ola", PASSWORD, None, True).id
    now = time.time()

    def save(name: str, kind: str = "refresh") -> None:
        row = TokenRow(kind, "app", account, ["vocab"], "r", "g1", now + 90 * 86400)
        registry.save_token(name, row)

    registry.track_grant("g1", account, "app", now)
    save("r1")
    save("a1", "access")
    assert registry.rotate("r1", now) == "ok"
    save("r2")
    assert registry.rotate("r1", now + 5) == "ok"
    save("r3")
    # using one of the two new tokens ends the other, which nobody holds
    assert registry.rotate("r2", now + 3600) == "ok"
    assert registry.token("r3", "refresh") is None
    assert registry.rotate("r1", now + REFRESH_GRACE + 1) == "reused"
    assert registry.rotate("nothing", now) == "unknown"
    left = registry.token("a1", "access")
    assert left is not None and left.expires <= now + REFRESH_GRACE


def test_a_program_may_come_back_on_another_port() -> None:
    assert same_program("http://127.0.0.1/callback", "http://127.0.0.1:51234/callback")
    assert same_program("http://localhost:1/", "http://localhost:2/")
    for other in (
        "http://127.0.0.1:51234/other",
        "http://localhost:51234/callback",
        "https://127.0.0.1:51234/callback",
        "http://user@127.0.0.1:51234/callback",
        "http://127.0.0.1:51234/callback?next=1",
    ):
        assert not same_program("http://127.0.0.1/callback", other)
    assert not same_program("https://claude.ai/callback", "https://claude.ai:444/callback")


# ---------------------------------------------------------------- over HTTP


@pytest.fixture
def web(tmp_path: Path) -> Iterator[httpx2.Client]:
    """A browser and a program at once, on a running server; `web.settings` are the server's."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = int(probe.getsockname()[1])
    settings = Settings(
        url=f"http://127.0.0.1:{port}",
        data=tmp_path / "server",
        mail=Mail(host="smtp.test", sender="vocabbot@test"),
    )
    server = uvicorn.Server(
        uvicorn.Config(build(settings), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 20
    while not server.started:
        assert time.time() < deadline, "the server did not start"
        time.sleep(0.05)
    with httpx2.Client(base_url=settings.url, follow_redirects=False, timeout=30) as client:
        client.settings = settings  # type: ignore[attr-defined]
        yield client
    server.should_exit = True
    thread.join(10)


def _register(web: httpx2.Client, name: str, *addresses: str) -> Any:
    return web.post("/register", json={"client_name": name, "redirect_uris": list(addresses)})


def _authorize(web: httpx2.Client, client: str, back: str, **more: str) -> Any:
    query = {
        "client_id": client,
        "redirect_uri": back,
        "response_type": "code",
        "code_challenge": "x" * 43,
        "code_challenge_method": "S256",
        "state": "s1",
        **more,
    }
    return web.get("/authorize", params=query, headers={"accept": "text/html"})


def test_an_editor_registers_the_addresses_the_server_knows(web: httpx2.Client) -> None:
    editor = _register(web, "Editor", "http://127.0.0.1/", "https://editor.example.com/redirect")
    assert editor.status_code == 201
    assert editor.json()["redirect_uris"] == ["http://127.0.0.1/"]
    client = editor.json()["client_id"]
    # the port of the moment is not known at the registration
    page = _authorize(web, client, "http://127.0.0.1:50123/")
    assert "/login?request=" in page.headers["location"]
    refused = _authorize(web, client, "https://editor.example.com/redirect")
    assert refused.status_code == 400 and "Nie można połączyć aplikacji" in refused.text
    unknown = _register(web, "Stranger", "https://editor.example.com/redirect")
    assert unknown.status_code == 400 and unknown.json()["error"] == "invalid_redirect_uri"


def test_the_sign_in_names_the_address_it_leads_back_to(web: httpx2.Client) -> None:
    claude = "https://claude.ai/api/mcp/auth_callback"
    client = _register(web, "Claude", claude, CALLBACK).json()["client_id"]
    away = web.get(_authorize(web, client, claude).headers["location"]).text
    assert '<span class="host">claude.ai</span>' in away and "na Twoim komputerze" not in away
    here = web.get(_authorize(web, client, CALLBACK).headers["location"]).text
    assert '<span class="host">127.0.0.1</span>' in here and "claude.ai" not in here
    assert "O dostęp prosi program na Twoim komputerze" in here


def test_a_refusal_names_the_server_and_an_unknown_application_gets_a_page(
    web: httpx2.Client,
) -> None:
    client = _register(web, "Test", CALLBACK).json()["client_id"]
    refused = _authorize(web, client, CALLBACK, resource="https://other.example.org/mcp")
    query = parse_qs(urlsplit(refused.headers["location"]).query)
    assert query["error"] == ["invalid_target"] and query["state"] == ["s1"]
    assert query["iss"] == [str(web.base_url).rstrip("/")]
    gone = _authorize(web, "nobody", CALLBACK)
    assert gone.status_code == 400 and "dodaj je ponownie" in gone.text
    program = web.get("/authorize", params={"client_id": "nobody"})
    assert program.status_code == 400 and program.json()["error"] == "invalid_request"


def test_a_missing_address_answers_a_person_with_a_page(web: httpx2.Client) -> None:
    page = web.get("/nothing", headers={"accept": "text/html", "accept-language": "en"})
    assert page.status_code == 404 and "This page does not exist" in page.text
    assert web.get("/nothing").json() == {"error": "not_found"}


def test_an_invitation_opens_a_new_account_with_its_code(
    web: httpx2.Client, capsys: pytest.CaptureFixture[str]
) -> None:
    settings: Settings = web.settings  # type: ignore[attr-defined]
    assert main(["--data", str(settings.data), "invite", "--url", settings.url]) == 0
    code, link = capsys.readouterr().out.split()
    assert link == f"{settings.url}/app/login?invite={code}"
    page = web.get(link).text
    assert 'id="tab-signup" checked' in page and f'value="{code}"' in page
    # what is no code stays out of the page
    odd = web.get(f"/app/login?invite={quote('<b>not a code')}").text
    assert 'id="tab-login" checked' in odd and "not a code" not in odd
    # a slip in the password keeps everything else, also the consent and the address
    form = {
        "action": "signup",
        "login": "ola",
        "password": PASSWORD,
        "password2": "something else",
        "email": "ola@example.org",
        "invite": code,
    }
    slip = web.post("/app/login", data=form)
    assert slip.status_code == 400 and "Hasła nie są identyczne" in slip.text
    for kept in ("ola", "ola@example.org", code):
        assert f'value="{kept}"' in slip.text
    assert "autofocus" in re.findall(r'<input[^>]* id="new-password"[^>]*>', slip.text)[0]
    assert web.post("/app/login", data={**form, "password2": PASSWORD}).status_code == 303


def test_an_ended_session_says_why_the_sign_in_is_shown(web: httpx2.Client) -> None:
    assert "Sesja wygasła. Zaloguj się ponownie" in web.get("/app/login?expired=1").text
    assert "Sesja wygasła" not in web.get("/app/login").text


def test_the_password_changes_on_the_account_page(web: httpx2.Client) -> None:
    settings: Settings = web.settings  # type: ignore[attr-defined]
    registry = Registry(settings.database)
    account = registry.signup("ola", PASSWORD, None, True).id
    registry.set_timezone(account, "Asia/Tokyo")
    other = registry.open_session(account)
    signed = {"action": "login", "login": "ola", "password": PASSWORD}
    assert web.post("/app/login", data=signed).status_code == 303
    page = web.get("/account").text
    assert " UTC" not in page and "Zmień hasło" in page

    def change(old: str, new: str, again: str) -> Any:
        token = re.search(r'name="csrf" value="([0-9a-f]{32})"', web.get("/account").text)
        assert token
        form = {"csrf": token[1], "action": "password", "password": old, "new": new, "new2": again}
        return web.post("/account", data=form)

    assert "Nieprawidłowe hasło" in change("wrong password", "a" * 12, "a" * 12).text
    assert "Hasła nie są identyczne" in change(PASSWORD, "a" * 12, "b" * 12).text
    assert "od 12 do 200 znaków" in change(PASSWORD, "short", "short").text
    done = change(PASSWORD, "a new password", "a new password")
    assert done.status_code == 200 and "Hasło zostało zmienione" in done.text
    # this browser stays signed in, the other one does not
    assert web.get("/account").status_code == 200
    assert registry.session(other) is None
    assert registry.verify("ola", "a new password") and not registry.verify("ola", PASSWORD)
