"""Stages 12 and 13 over HTTP: the program's sign-in, /sync, the account page, recovery and /app."""

from __future__ import annotations

import html
import io
import json
import re
import socket
import threading
import time
import zipfile
from collections import defaultdict
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

pytest.importorskip("mcp")

import httpx2
import uvicorn
from conftest import COURSES, correct, make_learner

from vocabbot import cli, gate, remote, session, store, sync
from vocabbot.book import replay
from vocabbot.courses import Catalog
from vocabbot.queue import compute
from vocabbot.server.accounts import Registry
from vocabbot.server.app import build
from vocabbot.server.config import Mail, Settings

PASSWORD = "correct horse battery"
CODE = re.compile(r"[A-Z2-9]{4}-[A-Z2-9]{4}")


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


class Served:
    """A running server, its settings, its browser routes and the messages it sent."""

    def __init__(self, settings: Settings, app: Any, server: uvicorn.Server) -> None:
        self.settings = settings
        self.web = app.state.web
        self.server = server
        self.sent: list[tuple[str, str, str]] = []
        self.web.send_mail = lambda to, subject, body: self.sent.append((to, subject, body))
        self.registry = Registry(settings.database)

    @property
    def url(self) -> str:
        return self.settings.url


@pytest.fixture
def serve(tmp_path: Path) -> Iterator[Callable[..., Served]]:
    running: list[tuple[uvicorn.Server, threading.Thread]] = []

    def start(name: str = "server", mail: Mail | None = None, research: str = "") -> Served:
        port = _free_port()
        settings = Settings(
            url=f"http://127.0.0.1:{port}",
            data=tmp_path / name,
            timezone="UTC",
            mail=mail or Mail(host="smtp.test", sender="vocabbot@test"),
            research=research,
        )
        app = build(settings)
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
        )
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.time() + 20
        while not server.started:
            assert time.time() < deadline, "the server did not start"
            time.sleep(0.05)
        running.append((server, thread))
        return Served(settings, app, server)

    yield start
    for server, thread in running:
        server.should_exit = True
        thread.join(10)


def account(served: Served, login: str) -> str:
    """An account opened with an invitation, in the registry."""
    code = served.registry.create_invite()
    return served.registry.signup(login, PASSWORD, code, False).id


def browser(served: Served, login: str, *, email: str = "", signup: bool = True) -> httpx2.Client:
    """A browser signed in on /app/login (opening the account with an invitation)."""
    web = httpx2.Client(base_url=served.url, follow_redirects=False, timeout=30)
    form = {"login": login, "password": PASSWORD, "tz": "Europe/Warsaw", "next": "/app/"}
    if signup:
        form.update(
            action="signup",
            password2=PASSWORD,
            invite=served.registry.create_invite(),
            email=email,
        )
    else:
        form["action"] = "login"
    done = web.post("/app/login", data=form)
    assert done.status_code == 303, done.text
    assert done.headers["location"] == "/app/"
    return web


def csrf(web: httpx2.Client) -> str:
    page = web.get("/app/")
    assert page.status_code == 200, page.text
    found = re.search(r'name="vocabbot-csrf" content="([0-9a-f]{32})"', page.text)
    assert found
    return found[1]


def api(web: httpx2.Client, token: str, name: str, body: dict[str, Any] | None = None) -> Any:
    if body is None:
        return web.get(f"/api/{name}").json()
    return web.post(f"/api/{name}", json=body, headers={"X-CSRF-Token": token}).json()


def program_login(served: Served, login: str) -> None:
    """The program signs in with a code, which the learner confirms on a phone (/device)."""
    shown: list[str] = []
    confirmed: list[bool] = []

    def sleep(_: float) -> None:
        if confirmed:
            return
        code = CODE.search(shown[-1])
        assert code, shown
        with httpx2.Client(base_url=served.url, timeout=30) as phone:
            page = phone.post(
                "/device", data={"code": code[0], "login": login, "password": PASSWORD}
            )
            assert page.status_code == 200 and "Program został połączony" in page.text, page.text
        confirmed.append(True)

    found = remote.login_device(served.url, remote.Http(), shown.append, sleep=sleep)
    remote.save_credentials(served.url, found)


def rows_of(root: Path) -> set[str]:
    return sync.keys_of(store.REVIEWS, sync.read_lines(root / store.REVIEWS))


def answer_some(learner: store.Learner, count: int) -> None:
    catalog = Catalog(COURSES, learner=learner.root)
    day = store.learning_day(session.now_utc(), 4, learner.zone())
    for _ in range(count):
        dp = compute(learner, catalog, day)
        if not dp.sequence:
            return
        card = dp.sequence[0].card
        session.answer(learner, catalog, day, session.now_utc(), card, correct(catalog, card))


# ---------------------------------------------------------------- the program's sign-in


def test_the_program_signs_in_in_the_browser_and_links_its_folder(
    serve: Callable[..., Served], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    served = serve()
    owner = account(served, "ola")
    learner = make_learner(tmp_path / "one", ["de:a1"], new_per_day=4)
    answer_some(learner, 3)

    def opener(address: str) -> bool:
        def walk() -> None:
            with httpx2.Client(follow_redirects=False, timeout=30) as page:
                first = page.get(address)
                assert first.status_code == 302, first.text
                target = first.headers["location"]
                request_id = parse_qs(urlsplit(target).query)["request"][0]
                done = page.post(
                    f"{served.url}/login",
                    data={
                        "request": request_id,
                        "action": "login",
                        "login": "ola",
                        "password": PASSWORD,
                        "tz": "Europe/Warsaw",
                    },
                )
                assert done.status_code == 303, done.text
                assert done.headers["location"].startswith("http://127.0.0.1:")
                back = page.get(done.headers["location"])
                assert "Zalogowano" in back.text

        threading.Thread(target=walk, daemon=True).start()
        return True

    shown: list[str] = []
    found = remote.login_browser(served.url, remote.Http(), shown.append, opener=opener)
    assert "/authorize?" in shown[0]
    remote.save_credentials(served.url, found)
    stored = (store.config_dir() / remote.CREDENTIALS).read_text("utf-8")
    assert found["refresh_token"] in stored
    assert served.registry.timezone(owner) == "Europe/Warsaw"
    # the folder links to the account after a preview and a yes
    code = cli.main(["login", served.url, "--learner", str(learner.root), "--json"])
    preview = json.loads(capsys.readouterr().out)
    assert code == 0 and preview["token"], preview
    assert any("na koncie 0" in line for line in preview["preview"])
    assert found["refresh_token"] not in json.dumps(preview)
    code = cli.main(["commit", "--confirm", preview["token"], "--learner", str(learner.root)])
    capsys.readouterr()
    assert code == 0
    folder = served.settings.learners / owner
    assert rows_of(folder) == rows_of(learner.root) and len(rows_of(folder)) == 3
    # the plan keeps the account's time zone from the browser
    assert store.Learner(learner.root).plan()["timezone"] == "Europe/Warsaw"
    names = [grant.name for grant in served.registry.grants(owner)]
    assert len(names) == 1 and names[0].startswith("Program VocabBot")
    # the same day in the browser: the counters agree with the folder's
    web = browser(served, "ola", signup=False)
    token = csrf(web)
    in_browser = api(web, token, "today")
    assert cli.main(["today", "--learner", str(learner.root), "--json"]) == 0
    in_folder = json.loads(capsys.readouterr().out)
    assert in_browser["counter"] == in_folder["counter"]
    assert in_folder["sync"]["login"] == "ola" and in_folder["sync"]["pending"] == 0
    # an answer in the browser reaches the folder before its next command
    item = api(web, token, "next")["items"][0]
    graded = api(web, token, "answer", {"card": item["card"], "answer": "nie wiem"})
    assert graded["results"][0]["grade"] == "dont_know"
    assert cli.main(["next", "--learner", str(learner.root), "--json"]) == 0
    capsys.readouterr()
    assert rows_of(learner.root) == rows_of(folder) and len(rows_of(folder)) == 4


def test_a_code_signs_the_program_in_and_a_new_computer_downloads_the_account(
    serve: Callable[..., Served], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    served = serve()
    owner = account(served, "kasia")
    web = browser(served, "kasia", signup=False)
    token = csrf(web)
    preview = api(web, token, "setup", {"languages": ["de:a1"], "new_per_day": 4})
    assert preview["ok"] and api(web, token, "commit", {"token": preview["token"]})["ok"]
    for _ in range(2):
        item = api(web, token, "next")["items"][0]
        api(web, token, "answer", {"card": item["card"], "answer": "x"})
    # a wrong code and a stranger are refused
    with httpx2.Client(base_url=served.url, timeout=30) as phone:
        wrong = phone.post(
            "/device", data={"code": "ABCD-EFGH", "login": "kasia", "password": PASSWORD}
        )
        assert wrong.status_code == 400 and "nieprawidłowy" in wrong.text
        refused = phone.post("/device/token", data={"grant_type": "x", "device_code": "y"})
        assert refused.json()["error"] == "unsupported_grant_type"
    program_login(served, "kasia")
    folder = tmp_path / "new"
    code = cli.main(["login", served.url, "--learner", str(folder), "--json"])
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["downloaded"], out
    assert rows_of(folder) == rows_of(served.settings.learners / owner)
    assert store.Learner(folder).plan()["languages"][0]["code"] == "de"
    # the pointer leads the next commands to the new folder
    assert cli.main(["status", "--json"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["sync"]["login"] == "kasia"


def test_sync_refuses_strangers_and_keeps_accounts_apart(
    serve: Callable[..., Served], tmp_path: Path
) -> None:
    served = serve()
    account(served, "ola")
    with httpx2.Client(base_url=served.url, timeout=30) as web:
        anonymous = web.post("/sync", json={})
        assert anonymous.status_code == 401
        assert "resource_metadata" in anonymous.headers["www-authenticate"]
        forged = web.post("/sync", json={}, headers={"authorization": "Bearer nothing"})
        assert forged.status_code == 401
    program_login(served, "ola")
    learner = make_learner(tmp_path / "one", ["de:a1"])
    answer_some(learner, 2)
    sync.save_state(
        learner.root, {"server": served.url, "login": "ola", "first": {"plan_from": "folder"}}
    )
    transport = remote.HttpTransport(served.url)
    result = sync.run(learner.root, transport, session.now_utc(), Catalog(COURSES).installed)
    assert result["ok"] and result["sent"] >= 2
    with httpx2.Client(base_url=served.url, timeout=30) as web:
        access = remote.credentials(served.url)
        assert access is not None
        bearer = {"authorization": f"Bearer {access['access_token']}"}
        assert web.post("/sync", content=b"not json", headers=bearer).status_code == 400
    # another account sees nothing of the first one
    remote.save_credentials(served.url, None)
    account(served, "kasia")
    program_login(served, "kasia")
    found = sync.probe(remote.HttpTransport(served.url))
    assert found["plan"] is None and not found["streams"].get(store.REVIEWS)
    assert found["account"]["login"] == "kasia"


# ---------------------------------------------------------------- the account page


def test_the_account_page_lists_unlinks_exports_and_deletes(
    serve: Callable[..., Served], tmp_path: Path
) -> None:
    served = serve()
    web = browser(served, "ola", email="ola@example.org")
    token = csrf(web)
    owner = served.registry.find("ola")
    assert owner is not None and served.registry.has_email(owner.id)
    assert b"ola@example.org" not in served.settings.database.read_bytes()
    preview = api(web, token, "setup", {"languages": ["de:a1"], "new_per_day": 3})
    api(web, token, "commit", {"token": preview["token"]})
    item = api(web, token, "next")["items"][0]
    api(web, token, "answer", {"card": item["card"], "answer": "x"})
    program_login(served, "ola")
    page = web.get("/account")
    assert page.status_code == 200 and "Program VocabBot" in page.text
    assert "Content-Security-Policy" in page.headers
    grant = re.search(r'name="grant" value="([0-9a-f]+)"', page.text)
    assert grant
    # a form without its token changes nothing
    refused = web.post("/account", data={"action": "unlink", "grant": grant[1]})
    assert refused.status_code == 400 and "Program VocabBot" in web.get("/account").text
    foreign = web.post(
        "/account",
        data={"action": "unlink", "grant": grant[1], "csrf": token},
        headers={"origin": "https://evil.example.com"},
    )
    assert foreign.status_code == 400
    done = web.post("/account", data={"action": "unlink", "grant": grant[1], "csrf": token})
    assert done.status_code == 200 and "Program VocabBot" not in done.text
    folder = make_learner(tmp_path / "linked", ["de:a1"])
    sync.save_state(folder.root, {"server": served.url, "login": "ola"})
    failed = remote.auto(folder.root, session.now_utc(), Catalog(COURSES).installed)
    assert failed is not None and failed["error"]["code"] == "signed_out"
    # the data as a zip in the form of a learner's folder
    archive = web.get("/account/export")
    assert archive.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(archive.content)).namelist()
    assert store.PLAN in names and store.REVIEWS in names
    copy = tmp_path / "copy"
    now = session.now_utc()
    found = sync.import_preview(copy, archive.content, Catalog(COURSES).installed(), now)
    gate.commit(found["token"], [store.config_dir() / "pending"], now, via="token")
    assert rows_of(copy) == rows_of(served.settings.learners / owner.id)
    book = replay(store.Learner(copy).rows()[0])
    assert len(book.cards) == 1
    # the removal needs the password
    wrong = web.post("/account", data={"action": "delete", "password": "nope", "csrf": token})
    assert wrong.status_code == 400 and "Nieprawidłowe hasło" in wrong.text
    gone = web.post("/account", data={"action": "delete", "password": PASSWORD, "csrf": token})
    assert gone.status_code == 200 and "usunięte" in gone.text
    assert served.registry.find("ola") is None
    assert not (served.settings.learners / owner.id).exists()
    assert web.get("/api/today").status_code == 401


RESEARCHER = "Jan Testowy <jan@example.org>"


def test_a_learner_agrees_to_research_at_sign_up_and_withdraws(
    serve: Callable[..., Served], tmp_path: Path
) -> None:
    from vocabbot.server.research import collect

    served = serve(research=RESEARCHER)
    registry, learners = served.registry, served.settings.learners
    with httpx2.Client(base_url=served.url, follow_redirects=False, timeout=30) as web:
        page = web.get("/app/login").text
        # the box is separate, names who does the research and is never ticked beforehand
        box = re.search(r'<input type="checkbox"[^>]*name="research"[^>]*>', page)
        assert box and "checked" not in box[0] and "required" not in box[0]
        assert html.escape(RESEARCHER) in page
        form = {"login": "ola", "password": PASSWORD, "action": "signup", "research": "yes"}
        refused = web.post("/app/login", data={**form, "password2": "other"})
        kept = re.search(r'<input type="checkbox"[^>]*name="research"[^>]*>', refused.text)
        assert refused.status_code == 400 and kept and "checked" in kept[0]
        invite = registry.create_invite()
        done = web.post("/app/login", data={**form, "password2": PASSWORD, "invite": invite})
        assert done.status_code == 303
        token = csrf(web)
        owner = registry.find("ola")
        assert owner is not None and registry.research_since(owner.id) is not None
        # without a plan there is nothing to collect yet
        data, logs = collect(learners, registry.researched())
        assert zipfile.ZipFile(io.BytesIO(data)).namelist() == [] and logs[0].answers == 0
        preview = api(web, token, "setup", {"languages": ["de:a1"], "new_per_day": 3})
        api(web, token, "commit", {"token": preview["token"]})
        for _ in range(2):
            item = api(web, token, "next")["items"][0]
            api(web, token, "answer", {"card": item["card"], "answer": "tajna odpowiedz"})
        other = browser(served, "jan")  # an account opened without the consent
        jan = registry.find("jan")
        assert jan is not None and registry.research_since(jan.id) is None
        other_token = csrf(other)
        preview = api(other, other_token, "setup", {"languages": ["de:a1"], "new_per_day": 3})
        api(other, other_token, "commit", {"token": preview["token"]})
        item = api(other, other_token, "next")["items"][0]
        api(other, other_token, "answer", {"card": item["card"], "answer": "x"})
        [(account_id, ident)] = registry.researched()
        assert account_id == owner.id and ident not in (owner.id, "ola")
        data, logs = collect(learners, registry.researched())
        assert [(log.ident, log.answers, log.days) for log in logs] == [(ident, 2, 1)]
        zipped = zipfile.ZipFile(io.BytesIO(data))
        assert {name.split("/")[0] for name in zipped.namelist()} == {ident}
        text = "".join(zipped.read(name).decode() for name in zipped.namelist())
        for secret in ("ola", owner.id, "tajna", time.strftime("%Y-%m-%d"), "Europe/Warsaw"):
            assert secret not in text
        # the unpacked folder reads as a learner's folder
        zipped.extractall(tmp_path / "research")
        assert len(store.Learner(tmp_path / "research" / ident).rows()[0]) == 2
        # the withdrawal is one button without a password, and it needs the form token
        withdraw = {"action": "research_withdraw"}
        assert web.post("/account", data=withdraw).status_code == 400
        assert registry.researched()
        gone = web.post("/account", data={**withdraw, "csrf": token})
        assert gone.status_code == 200 and "Zgoda została wycofana" in gone.text
        assert registry.researched() == [] and registry.research_since(owner.id) is None
        assert ident.encode() not in b"".join(collect(learners, registry.researched())[0:1])
        # a later consent on the account page gets another id, and a second click keeps it
        agree = {"action": "research_agree", "csrf": token}
        assert "Zgoda na udział w badaniach" in web.post("/account", data=agree).text
        [(_, second)] = registry.researched()
        web.post("/account", data=agree)
        assert second != ident and registry.researched() == [(owner.id, second)]
        web.post("/account", data={"action": "delete", "password": PASSWORD, "csrf": token})
        assert registry.researched() == []
    for lang, words in (("pl", "za Twoją zgodą"), ("en", "with your consent")):
        page = httpx2.get(f"{served.url}/privacy", params={"lang": lang}).text
        assert 'id="research"' in page and words in page and html.escape(RESEARCHER) in page
        assert "wyłącznie Twojej nauce" not in page and "only for your learning" not in page


def test_a_server_without_research_asks_for_no_consent(serve: Callable[..., Served]) -> None:
    served = serve()
    web = browser(served, "ola")
    owner = served.registry.find("ola")
    assert owner is not None
    token = csrf(web)
    for path in ("/account", "/privacy"):
        assert "research" not in web.get(path).text
    with httpx2.Client(base_url=served.url, timeout=30) as stranger:
        assert "research" not in stranger.get("/app/login").text
        assert "wyłącznie Twojej nauce" in stranger.get("/privacy").text
    # neither form can record a consent nobody was asked for
    web.post("/account", data={"action": "research_agree", "csrf": token})
    assert served.registry.research_since(owner.id) is None
    # a learner who agreed before the server stopped asking can still withdraw
    served.registry.set_research(owner.id, True)
    assert "research_withdraw" in web.get("/account").text
    web.post("/account", data={"action": "research_withdraw", "csrf": token})
    assert served.registry.research_since(owner.id) is None


def test_password_recovery_by_an_optional_email(serve: Callable[..., Served]) -> None:
    served = serve()
    web = browser(served, "ola", email="Ola@example.org")
    program_login(served, "ola")
    owner = served.registry.find("ola")
    assert owner is not None and served.registry.grants(owner.id)
    anonymous = httpx2.Client(base_url=served.url, follow_redirects=False, timeout=30)
    pages = []
    for login, address in (
        ("ola", "wrong@example.org"),
        ("nobody", "ola@example.org"),
        ("ola", "ola@example.org"),
    ):
        answer = anonymous.post("/recover", data={"login": login, "email": address})
        assert answer.status_code == 200
        pages.append(answer.text)
    # the page answers the same for every login and address
    assert pages[0] == pages[1] == pages[2]
    deadline = time.time() + 5
    while not served.sent and time.time() < deadline:
        time.sleep(0.05)
    assert len(served.sent) == 1
    to, subject, body = served.sent[0]
    assert to == "ola@example.org" and "VocabBot" in subject
    link = re.search(r"http://127\.0\.0\.1:\d+/recover/[\w-]+", body)
    assert link
    path = urlsplit(link[0]).path
    assert "Nowe hasło" in anonymous.get(path).text
    mismatch = anonymous.post(path, data={"password": "x" * 12, "password2": "y" * 12})
    assert mismatch.status_code == 400
    new = "a much better password"
    done = anonymous.post(path, data={"password": new, "password2": new})
    assert done.status_code == 200 and "Hasło zostało zmienione" in done.text
    assert anonymous.post(path, data={"password": new, "password2": new}).status_code == 400
    assert served.registry.verify("ola", new) is not None
    # the new password ended every connection and the browser's session
    assert served.registry.grants(owner.id) == []
    assert web.get("/api/today").status_code == 401
    assert b"ola@example.org" not in served.settings.database.read_bytes()


def test_a_server_without_mail_offers_no_recovery(serve: Callable[..., Served]) -> None:
    served = serve("plain", mail=Mail())
    with httpx2.Client(base_url=served.url, timeout=30) as web:
        page = web.get("/app/login")
        assert "Nie pamiętam hasła" not in page.text and 'name="email"' not in page.text
        assert "nie wysyła wiadomości" in web.get("/recover").text


# ---------------------------------------------------------------- the session page


def test_the_session_page_keeps_answers_back_and_logs_what_the_program_logs(
    serve: Callable[..., Served], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    served = serve()
    with httpx2.Client(base_url=served.url, follow_redirects=False, timeout=30) as stranger:
        assert stranger.get("/app/").headers["location"].startswith("/app/login")
        assert stranger.get("/api/today").status_code == 401
        assert stranger.get("/app").status_code == 308
        manifest = stranger.get("/app/manifest.webmanifest").json()
        assert manifest["start_url"] == "/app/" and manifest["display"] == "standalone"
        worker = stranger.get("/app/sw.js")
        assert "/api/" in worker.text and worker.headers["service-worker-allowed"] == "/app/"
        assert "function" in stranger.get("/static/app.js").text
        assert stranger.get("/static/vocabbot.svg").headers["content-type"].startswith("image/svg")
        login_page = stranger.get("/app/login")
        assert "script-src 'sha256-" in login_page.headers["content-security-policy"]
    web = browser(served, "ola")
    page = web.get("/app/")
    policy = page.headers["content-security-policy"]
    assert "script-src 'self'" in policy and "media-src https://upload.wikimedia.org" in policy
    assert "VOCABBOT_LABELS" not in page.text and '"tab_session"' in page.text
    assert '"other_lang_near": "Tak wygląda to słowo w innym języku nauki ({lang})."' in page.text
    token = csrf(web)
    assert api(web, token, "me")["login"] == "ola"
    assert api(web, token, "today")["error"]["code"] == "no_account_plan"
    settings = ["new_words=ask", "answer_mode=type", "days_off=none"]
    preview = api(
        web, token, "setup", {"languages": ["de:a1"], "new_per_day": 4, "settings": settings}
    )
    assert preview["ok"] and api(web, token, "commit", {"token": preview["token"]})["ok"]
    # the same plan in a folder of the program
    folder = tmp_path / "folder"
    argv = ["init", str(folder), "--lang", "de:a1", "--new", "4", "--json"]
    for setting in settings:
        argv += ["--set", setting]
    assert cli.main(argv) == 0
    made = json.loads(capsys.readouterr().out)
    assert cli.main(["commit", "--confirm", made["token"], "--json"]) == 0
    capsys.readouterr()
    learner = store.Learner(folder)
    catalog = Catalog(COURSES, learner=folder)
    day = store.learning_day(session.now_utc(), 4, None)
    plain = Catalog(COURSES)
    given: list[str] = []
    for n in range(12):
        shown = api(web, token, "next")
        if not shown["items"]:
            break
        item = shown["items"][0]
        entry = plain.card(item["card"])
        assert entry is not None
        # a question never holds its word or a note
        assert "word" not in item and entry["display"] not in json.dumps(item["question"])
        answer = correct(plain, item["card"]) if n % 3 else "zzz"
        graded = api(web, token, "answer", {"card": item["card"], "answer": answer})
        assert graded["results"][0]["card"] == item["card"]
        session.answer(learner, catalog, day, session.now_utc(), item["card"], answer)
        given.append(item["card"])
    assert len(given) >= 6
    owner = served.registry.find("ola")
    assert owner is not None
    on_server = store.Learner(served.settings.learners / owner.id).rows()[0]
    in_folder = store.Learner(folder).rows()[0]

    def kept(rows: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
        return [(r["card"], r["grade"], r.get("kind"), r.get("error"), r["day"]) for r in rows]

    assert kept(on_server) == kept(in_folder)
    # a mistake goes to the author of the courses only when the learner sends it
    api(web, token, "flag", {"card": given[0], "skip": True})
    assert api(web, token, "flag", {"card": given[1], "report": True, "note": "Zły rodzaj"})["sent"]
    assert api(web, token, "flag", {"card": given[2], "report": True, "note": " "})["sent"]
    sent = store.Learner(served.settings.learners / owner.id).flags()
    assert [(row.get("send"), row.get("note")) for row in sent] == [
        (None, None),
        (True, "Zły rodzaj"),
        (True, ""),
    ]
    # writes need the session's token and the server's own origin
    refused = web.post("/api/answer", json={"card": given[0], "answer": "x"})
    assert refused.status_code == 403
    foreign = web.post(
        "/api/answer",
        json={"card": given[0], "answer": "x"},
        headers={"X-CSRF-Token": token, "origin": "https://evil.example.com"},
    )
    assert foreign.status_code == 403
    bad = web.post(
        "/api/answer", json={"card": "../x", "answer": ""}, headers={"X-CSRF-Token": token}
    )
    assert bad.status_code == 400
    # another account's browser sees nothing of the first one
    other = browser(served, "kasia")
    assert api(other, csrf(other), "today")["error"]["code"] == "no_account_plan"
    # the progress and the plan
    status = api(web, token, "status")
    assert status["ok"] and len(status["activity"]) == 84
    assert status["activity"][-1]["answers"] >= len(given)
    assert len(api(web, token, "forecast")["days"]) == 14
    change = api(web, token, "plan", {"settings": ["new_per_day=5"]})
    assert change["token"] and api(web, token, "commit", {"token": change["token"]})["ok"]
    assert api(web, token, "plan")["plan"]["new_per_day"] == 5
    # signing out ends the session
    out = web.post("/app/logout", data={"csrf": token})
    assert out.status_code == 303
    assert web.get("/api/today").status_code == 401


def test_the_session_page_sends_what_it_measured_and_corrects_the_first_grade(
    serve: Callable[..., Served],
) -> None:
    served = serve()
    web = browser(served, "ola")
    token = csrf(web)
    settings = {"languages": ["de:a1"], "new_per_day": 3, "settings": ["typed_until=0"]}
    made = api(web, token, "setup", settings)
    assert made["overview"][0] == "Języki: niemiecki A1"
    assert api(web, token, "commit", {"token": made["token"]})["ok"]
    item = api(web, token, "next")["items"][0]
    card, turn = item["card"], item["turn"]
    sent = {"card": card, "answer": "zzz", "turn": turn, "ms": 2500}
    first = api(web, token, "answer", sent)["results"][0]
    assert first["grade"] == "dont_know" and "repeated" not in first
    # the same request once more, as after a lost answer, saves nothing
    again = api(web, token, "answer", sent)["results"][0]
    assert again["repeated"] and again["grade"] == "dont_know"
    owner = served.registry.find("ola")
    assert owner is not None
    learner = store.Learner(served.settings.learners / owner.id)
    rows = [row for row in learner.rows()[0] if row["card"] == card]
    assert len(rows) == 1 and rows[0]["ms"] == 2500
    # after the drill answer the page still corrects the grade that set the date
    shown = api(web, token, "reveal", {"card": card})
    drilled = {"card": card, "grade": "know", "turn": shown["turn"], "ms": 900}
    assert api(web, token, "grade", drilled)["first"]["grade"] == "dont_know"
    changed = api(web, token, "regrade", {"card": card, "grade": "almost", "first": True})
    assert changed["ok"] and changed["back"]
    for bad in ({"turn": -1}, {"ms": "2"}, {"turn": True}):
        refused = web.post(
            "/api/answer",
            json={"card": card, "answer": "x", **bad},
            headers={"X-CSRF-Token": token},
        )
        assert refused.status_code == 400, bad
    # the level test goes on after the words already asked
    step = web.get("/api/quiz", params={"lang": "de", "levels": "a1", "count": 4}).json()
    more = web.get("/api/quiz", params={"lang": "de", "levels": "a1", "count": 4, "skip": 4}).json()
    cards = [item["card"] for item in step["items"] + more["items"]]
    assert len(cards) == len(set(cards)) == 8


def test_the_session_page_adds_corrects_and_puts_aside_own_words(
    serve: Callable[..., Served],
) -> None:
    served = serve()
    web = browser(served, "ola")
    token = csrf(web)
    assert api(web, token, "words")["error"]["code"] == "no_account_plan"
    made = api(web, token, "setup", {"languages": ["de:a1"], "new_per_day": 1, "settings": []})
    assert api(web, token, "commit", {"token": made["token"]})["ok"]
    assert api(web, token, "words")["words"] == []
    # nothing is saved before the learner's yes
    typed = {"lang": "de", "word": "die Säge", "meaning": "pila", "hint": "narzędzie"}
    preview = api(web, token, "words", typed)
    assert preview["preview"] == ["die Säge = pila (podpowiedź: narzędzie)"]
    assert api(web, token, "words")["words"] == []
    assert api(web, token, "commit", {"token": preview["token"]})["ok"]
    word = api(web, token, "words")["words"][0]
    # the word is asked today, so the list keeps its spelling back
    assert word["waiting_today"] and word["meaning"] == "pila" and "word" not in word
    # it can be corrected without its spelling; the preview does not show it either
    left_out = {"lang": "de", "word": "", "meaning": "piła, pilarka", "replaces": word["card"]}
    fixed = api(web, token, "words", left_out)
    assert fixed["ok"] and "piła, pilarka" in str(fixed["preview"])
    assert "Säge" not in json.dumps(fixed, ensure_ascii=False)
    item = api(web, token, "next")["items"][0]
    # the page offers to show the answer first, and to type it
    assert item["card"] == word["card"] and item["reveal"] is True
    answer = {"card": word["card"], "answer": "die Säge", "turn": item["turn"]}
    assert api(web, token, "answer", answer)["results"][0]["grade"] == "known"
    fixed = api(web, token, "words", {**typed, "meaning": "piła", "replaces": word["card"]})
    assert "Dotychczasowe powtórki tego słowa zostają." in fixed["preview"]
    assert api(web, token, "commit", {"token": fixed["token"]})["ok"]
    listed = api(web, token, "words")["words"]
    assert [(w["word"], w["meaning"], w["met"]) for w in listed] == [("die Säge", "piła", True)]
    assert api(web, token, "flag", {"card": word["card"], "skip": True})["ok"]
    assert api(web, token, "words")["words"][0]["put_aside"] is True
    # wrong fields are refused before the program sees them
    for wrong in ({"lang": "xyz"}, {"word": "a" * 201}, {"meaning": 5}, {"replaces": "--x"}):
        refused = api(web, token, "words", {**typed, **wrong})
        assert refused["error"]["code"] == "bad_input", wrong
    refused = api(web, token, "words", {**typed, "word": ""})
    assert refused["error"]["code"] == "words_invalid" and "wpisz słowo" in str(refused["error"])


def test_a_new_plan_on_the_page_shows_answers_and_teaches_the_same_words(
    serve: Callable[..., Served],
) -> None:
    served = serve()
    web = browser(served, "ola")
    token = csrf(web)
    languages = ["es:a1", "fr:a1"]
    made = api(web, token, "setup", {"languages": languages, "new_per_day": 4, "settings": []})
    assert (
        "Te same słowa we wszystkich językach: nowych znaczeń dziennie 2, każde w 2 językach"
        in (made["overview"])
    )
    assert api(web, token, "commit", {"token": made["token"]})["ok"]
    plan = api(web, token, "plan")["plan"]
    assert plan["together"] == ["es", "fr"]
    assert plan["answer_mode"] == "self" and plan["typed_until"] == 0
    concepts = []
    item = api(web, token, "next")["items"][0]
    for grade in ("known", "know", "almost", "dont_know"):
        assert item["phase"] == "new" and item["reveal"] is True and "word" not in item
        # a grade of the recall needs the answer on screen
        body = {"card": item["card"], "turn": item["turn"], "grade": "almost"}
        assert api(web, token, "grade", body)["error"]["code"] == "reveal_first"
        shown = api(web, token, "reveal", {"card": item["card"]})
        assert shown["word"]["word"] and shown["grades"][1:] == ["almost", "dont_know"]
        concepts.append(item["card"][3:].split("#")[0])
        # the second language shows the word of the first beside its answer, unless that
        # word still waits today: "almost" keeps it in the drill
        assert ("family" in shown) == (grade == "know")
        saved = api(web, token, "grade", {**body, "grade": grade})
        assert saved["grade"] == grade
        item = saved["next"]["items"][0]
    assert concepts[0] == concepts[1] and concepts[2] == concepts[3] != concepts[0]
    # the other way: other words in every language, and typing
    change = api(web, token, "plan", {"settings": ["together=none", "answer_mode=type"]})
    assert "Słowa w kilku językach" in change["summary"]
    assert api(web, token, "commit", {"token": change["token"]})["ok"]
    assert api(web, token, "plan")["plan"]["together"] == []
    assert "reveal" not in api(web, token, "next")["items"][0]


def test_the_session_speaks_the_base_language_of_the_account(serve: Callable[..., Served]) -> None:
    served = serve()
    with httpx2.Client(base_url=served.url, follow_redirects=False, timeout=30) as web:
        # the form offers both languages and takes the one of the page
        form = web.get("/app/login", params={"lang": "en", "tab": "signup"}).text
        assert '<option value="en" lang="en" selected>English</option>' in form
        assert '<option value="pl" lang="pl">Polski</option>' in form
        opened = web.post(
            "/app/login",
            data={
                "action": "signup",
                "login": "ann",
                "password": PASSWORD,
                "password2": PASSWORD,
                "invite": served.registry.create_invite(),
                "tz": "Europe/London",
                "next": "/app/",
                "base": "en",
            },
        )
        assert opened.status_code == 303, opened.text
        page = web.get("/app/").text
        assert '<html lang="en"' in page and "manifest.webmanifest?lang=en" in page
        assert "Show the answer" in page and "Pokaż odpowiedź" not in page
        token = csrf(web)
        # nobody learns English from English
        courses = api(web, token, "courses")
        assert "en" not in courses["languages"] and courses["base"] == "en"
        assert courses["languages"]["de"]["name"] == "German"
        refused = api(web, token, "setup", {"languages": ["en:a1"], "new_per_day": 4})
        assert refused["ok"] is False and "English" in refused["error"]["message"]
        # before a plan the choice changes at once
        assert api(web, token, "base", {"base": "pl"})["ok"]
        assert "Pokaż odpowiedź" in web.get("/app/").text
        assert api(web, token, "base", {"base": "xx"})["ok"] is False
        assert api(web, token, "base", {"base": "en"})["ok"]
        made = api(web, token, "setup", {"languages": ["de:a1"], "new_per_day": 4, "settings": []})
        assert made["overview"][0] == "Languages: German A1"
        assert api(web, token, "commit", {"token": made["token"]})["ok"]
        item = api(web, token, "next")["items"][0]
        shown = api(web, token, "reveal", {"card": item["card"]})
        assert item["question"]["meaning"] == shown["word"]["meaning"]
        assert shown["base"] == "en" and api(web, token, "today")["counter"].startswith("Progress")
        saved = api(web, token, "grade", {"card": item["card"], "turn": 0, "grade": "dont_know"})
        assert saved["grade_pl"] == "I don't know" and saved["base"] == "en"
        # with a plan the language is a setting: a preview, and the cards stay the same
        assert api(web, token, "base", {"base": "pl"})["ok"] is False
        change = api(web, token, "plan", {"settings": ["base=pl"]})
        assert api(web, token, "commit", {"token": change["token"]})["ok"]
        after = api(web, token, "status")
        assert "base" not in after and after["languages"]["de"]["cards"] == 1
        assert '<html lang="pl"' in web.get("/app/").text


def test_the_session_page_learns_by_families_as_the_program_does(
    serve: Callable[..., Served], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    served = serve()
    web = browser(served, "ola")
    token = csrf(web)
    settings = ["new_words=ask", "answer_mode=type", "days_off=none", "together=es,fr"]
    preview = api(
        web,
        token,
        "setup",
        {"languages": ["es:a1", "fr:a1"], "new_per_day": 6, "settings": settings},
    )
    assert preview["ok"] and api(web, token, "commit", {"token": preview["token"]})["ok"]
    assert api(web, token, "plan")["plan"]["together"] == ["es", "fr"]
    folder = tmp_path / "folder"
    argv = ["init", str(folder), "--lang", "es:a1", "--lang", "fr:a1", "--new", "6", "--json"]
    for setting in settings:
        argv += ["--set", setting]
    assert cli.main(argv) == 0
    made = json.loads(capsys.readouterr().out)
    assert cli.main(["commit", "--confirm", made["token"], "--json"]) == 0
    capsys.readouterr()
    learner = store.Learner(folder)
    catalog = Catalog(COURSES, learner=folder)
    day = store.learning_day(session.now_utc(), 4, None)
    plain = Catalog(COURSES)
    tables_page: list[Any] = []
    tables_program: list[Any] = []
    for n in range(14):
        shown = api(web, token, "next")
        if not shown["items"]:
            break
        item = shown["items"][0]
        assert "word" not in item
        answer = correct(plain, item["card"]) if n % 4 != 3 else "zzz"
        graded = api(web, token, "answer", {"card": item["card"], "answer": answer})
        result = session.answer(learner, catalog, day, session.now_utc(), item["card"], answer)
        tables_page.append(graded["results"][0].get("family"))
        tables_program.append(result.get("family"))
    # the page and the program give the same rows and the same family tables
    owner = served.registry.find("ola")
    assert owner is not None
    on_server = store.Learner(served.settings.learners / owner.id).rows()[0]
    in_folder = store.Learner(folder).rows()[0]

    def kept(rows: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
        return [(r["card"], r["grade"], r.get("kind"), r.get("error"), r["day"]) for r in rows]

    assert kept(on_server) == kept(in_folder) and len(on_server) >= 12
    assert tables_page == tables_program and any(tables_page)
    # a family enters both languages on the same day, as a block of two cards
    learned = [(r["card"][:2], r["card"][3:9]) for r in on_server if r["kind"] == "learn"]
    concepts = defaultdict(set)
    for lang, concept in learned:
        concepts[concept].add(lang)
    assert sum(1 for langs in concepts.values() if langs == {"es", "fr"}) >= 2
    status = api(web, token, "status")
    assert status["families"]["together"] == ["es", "fr"]


def test_a_folder_of_one_account_never_joins_another(
    serve: Callable[..., Served], tmp_path: Path
) -> None:
    served = serve()
    account(served, "ola")
    second = account(served, "kasia")
    program_login(served, "ola")
    learner = make_learner(tmp_path / "one", ["de:a1"])
    answer_some(learner, 2)
    sync.save_state(
        learner.root, {"server": served.url, "login": "ola", "first": {"plan_from": "folder"}}
    )
    result = sync.run(
        learner.root,
        remote.HttpTransport(served.url),
        session.now_utc(),
        Catalog(COURSES).installed,
    )
    assert result["ok"]
    # the computer signs in to another account; the folder stays the first one's
    remote.save_credentials(served.url, None)
    program_login(served, "kasia")
    before = (learner.root / store.REVIEWS).read_bytes()
    failed = remote.auto(learner.root, session.now_utc(), Catalog(COURSES).installed)
    assert failed is not None and failed["error"]["code"] == "other_account"
    assert not (served.settings.learners / second / store.REVIEWS).exists()
    assert (learner.root / store.REVIEWS).read_bytes() == before


def test_the_recovery_address_changes_only_with_the_password(
    serve: Callable[..., Served],
) -> None:
    served = serve()
    web = browser(served, "ola")
    token = csrf(web)
    owner = served.registry.find("ola")
    assert owner is not None and not served.registry.has_email(owner.id)
    page = web.get("/account").text
    assert 'id="email-password"' in page
    refused = web.post(
        "/account", data={"action": "email", "email": "x@example.org", "csrf": token}
    )
    assert refused.status_code == 400 and not served.registry.has_email(owner.id)
    saved = web.post(
        "/account",
        data={"action": "email", "email": "x@example.org", "password": PASSWORD, "csrf": token},
    )
    assert saved.status_code == 200 and served.registry.has_email(owner.id)
    removed = web.post(
        "/account", data={"action": "email_remove", "password": PASSWORD, "csrf": token}
    )
    assert removed.status_code == 200 and not served.registry.has_email(owner.id)


def test_the_server_refuses_a_time_zone_spelled_otherwise(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="timezone"):
        Settings(url="http://127.0.0.1:9", data=tmp_path, timezone="europe/warsaw")
    assert Settings(url="http://127.0.0.1:9", data=tmp_path, timezone="UTC").timezone == "UTC"


# ---------------------------------------------------------------- the pages in two languages


def test_the_pages_language_follows_the_switch_the_cookie_and_the_browser() -> None:
    from vocabbot.server import pages

    assert pages.accepted("") == "pl"
    assert pages.accepted("en-US,en;q=0.9,pl;q=0.8") == "en"
    assert pages.accepted("pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7") == "pl"
    assert pages.accepted("de-DE,de;q=0.9,en;q=0.5") == "en"
    assert pages.accepted("de, fr;q=0.8") == "pl"
    assert pages.accepted("en;q=0, pl;q=0.1") == "pl"
    assert pages.accepted("en;q=nonsense") == "pl"
    # the switch keeps the page's own query
    loc = pages.Locale("pl", "/app/login?next=%2Faccount")
    assert loc.link("en") == "/app/login?next=%2Faccount&lang=en"
    assert pages.Locale("en", "/").link("pl") == "/?lang=pl"


def test_every_text_of_the_pages_has_its_english_version() -> None:
    from vocabbot import assets

    polish = assets.read_json(assets.data_root() / "i18n" / "pl.json")["server"]
    english = assets.read_json(assets.data_root() / "i18n" / "en.json")["server"]
    missing: list[str] = []

    def walk(one: Any, other: Any, path: str) -> None:
        if isinstance(one, dict):
            for key, value in one.items():
                if not isinstance(other, dict) or key not in other:
                    missing.append(path + key)
                else:
                    walk(value, other[key], f"{path}{key}.")
        elif isinstance(one, list):
            if not isinstance(other, list) or len(other) != len(one):
                missing.append(path.rstrip("."))
            else:
                for index, (a, b) in enumerate(zip(one, other, strict=True)):
                    walk(a, b, f"{path}{index}.")
        elif isinstance(one, str):
            fields = set(re.findall(r"\{(\w+)\}", one))
            if not isinstance(other, str) or set(re.findall(r"\{(\w+)\}", other)) != fields:
                missing.append(path.rstrip("."))

    walk(polish, english, "")
    assert missing == []
    assert set(english) - set(polish) == set()
    for texts in (polish, english):
        assert len(texts["privacy"]) == len(texts["privacy_headings"])


def test_the_pages_speak_polish_or_english(serve: Callable[..., Served]) -> None:
    served = serve()
    with httpx2.Client(base_url=served.url, follow_redirects=False, timeout=30) as web:
        home = web.get("/")
        assert home.headers["content-language"] == "pl" and '<html lang="pl">' in home.text
        assert "Poszerzaj słownictwo" in home.text
        assert "vocabbot_lang" not in home.headers.get("set-cookie", "")
        english = web.get("/", params={"lang": "en"})
        assert english.headers["content-language"] == "en" and '<html lang="en">' in english.text
        assert "Grow your vocabulary" in english.text and served.settings.resource in english.text
        assert "vocabbot_lang=en" in english.headers["set-cookie"]
        assert 'hreflang="pl"' in english.text and 'aria-current="true">EN<' in english.text
        # the cookie keeps the choice on the next pages
        assert "Sign in to VocabBot" in web.get("/app/login").text
        assert "Data the server stores" in web.get("/privacy").text
        back = web.get("/app/login", params={"next": "/account", "lang": "pl"})
        assert "Zaloguj się do VocabBota" in back.text
        assert 'href="/app/login?next=%2Faccount&amp;lang=en"' in back.text
    with httpx2.Client(
        base_url=served.url, timeout=30, headers={"Accept-Language": "en-GB,en;q=0.9"}
    ) as browser_en:
        page = browser_en.get("/recover")
        assert "Reset your password" in page.text and page.headers["content-language"] == "en"
        # the sheet of styles is cached under its digest; the pages run no inline style
        style = re.search(r'href="(/static/site\.css\?v=[0-9a-f]{12})"', page.text)
        assert style
        sheet = browser_en.get(style[1])
        assert sheet.headers["content-type"].startswith("text/css")
        assert "immutable" in sheet.headers["cache-control"] and ".btn.primary" in sheet.text
        policy = page.headers["content-security-policy"]
        assert "style-src 'self'" in policy and "unsafe-inline" not in policy


def test_the_start_page_tells_search_engines_and_models_what_vocabbot_is(
    serve: Callable[..., Served],
) -> None:
    import base64
    import hashlib

    served = serve()
    site = served.url
    with httpx2.Client(base_url=site, follow_redirects=False, timeout=30) as web:
        polish, english = web.get("/"), web.get("/", params={"lang": "en"})
        for page, here, lang in ((polish, f"{site}/", "pl"), (english, f"{site}/?lang=en", "en")):
            text = page.text
            assert f'<link rel="canonical" href="{here}">' in text
            assert f'<link rel="alternate" hreflang="x-default" href="{site}/">' in text
            assert f'hreflang="en" href="{site}/?lang=en"' in text
            assert '<meta name="robots" content="index, follow' in text
            assert f'<meta property="og:image" content="{site}/static/social-{lang}.png">' in text
            assert '<meta name="twitter:card" content="summary_large_image">' in text
            # every inline script runs under its hash in the Content-Security-Policy
            policy = page.headers["content-security-policy"]
            scripts = re.findall(r"<script>(.*?)</script>", text, re.S)
            assert len(scripts) == 2
            for script in scripts:
                digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
                assert f"'sha256-{digest}'" in policy
            # schema.org data: the program and the questions shown on the page
            found = re.search(r'<script type="application/ld\+json">(.*?)</script>', text, re.S)
            assert found and "<" not in found[1]
            graph = {node["@type"]: node for node in json.loads(found[1])["@graph"]}
            assert {"Organization", "WebSite", "WebPage", "SoftwareApplication", "FAQPage"} <= set(
                graph
            )
            assert graph["SoftwareApplication"]["applicationCategory"] == "EducationalApplication"
            assert graph["WebPage"]["inLanguage"] == lang
            questions = graph["FAQPage"]["mainEntity"]
            assert len(questions) >= 8
            for question in questions:
                assert html.escape(question["name"], quote=False) in text
            # the courses' numbers come from the installed courses
            from vocabbot.server import pages

            assert f'data-count="{len(pages.course_sizes())}"' in text
            assert 'id="faq"' in text and 'id="languages"' in text
        assert "Najczęstsze pytania" in polish.text and "Frequently asked questions" in english.text
        # a page behind a sign-in stays out of the index
        assert '<meta name="robots" content="noindex' in web.get("/app/login").text
        privacy = web.get("/privacy", params={"lang": "en"}).text
        assert f'<link rel="canonical" href="{site}/privacy?lang=en">' in privacy
        assert '"BreadcrumbList"' in privacy

        robots = web.get("/robots.txt")
        assert robots.headers["content-type"].startswith("text/plain")
        for line in ("User-agent: *", "User-agent: GPTBot", "User-agent: ClaudeBot", "Allow: /"):
            assert line in robots.text
        for path in ("/app/", "/account", "/api/", "/mcp", "/login"):
            assert f"Disallow: {path}\n" in robots.text
        assert f"Sitemap: {site}/sitemap.xml" in robots.text

        sitemap = web.get("/sitemap.xml")
        assert sitemap.headers["content-type"].startswith("application/xml")
        from xml.etree import ElementTree

        tree = ElementTree.fromstring(sitemap.content)
        spaces = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        listed = [node.text for node in tree.findall("s:url/s:loc", spaces)]
        assert listed == [
            f"{site}/",
            f"{site}/?lang=en",
            f"{site}/privacy",
            f"{site}/privacy?lang=en",
        ]

        summary = web.get("/llms.txt")
        assert summary.headers["content-type"].startswith("text/markdown")
        assert summary.text.startswith("# VocabBot\n\n> ")
        assert (
            served.settings.resource in summary.text
            and "## Frequently asked questions" in summary.text
        )
        assert "| Language |" in summary.text

        for lang in ("pl", "en"):
            picture = web.get(f"/static/social-{lang}.png")
            assert picture.headers["content-type"] == "image/png"
            assert picture.content[:8] == b"\x89PNG\r\n\x1a\n"
            # the width and the height in the PNG header: 1200 by 630
            assert picture.content[16:24] == (1200).to_bytes(4, "big") + (630).to_bytes(4, "big")


def test_the_recovery_message_speaks_the_language_of_the_page(
    serve: Callable[..., Served],
) -> None:
    served = serve()
    browser(served, "ola", email="ola@example.org")
    with httpx2.Client(base_url=served.url, follow_redirects=False, timeout=30) as web:
        sent = web.post(
            "/recover",
            params={"lang": "en"},
            data={"login": "ola", "email": "ola@example.org"},
        )
        assert sent.status_code == 200 and "the link has been sent" in sent.text
        deadline = time.time() + 5
        while not served.sent and time.time() < deadline:
            time.sleep(0.05)
        to, subject, body = served.sent[0]
        assert to == "ola@example.org" and subject == "VocabBot: set a new password"
        assert "received a request to set a new password" in body
        link = re.search(r"http://127\.0\.0\.1:\d+/recover/[\w-]+\?lang=en", body)
        assert link
        page = web.get(urlsplit(link[0]).path + "?lang=en")
        assert "Set a new password for the account ola" in page.text


def test_the_sign_in_of_a_chat_application_speaks_english(serve: Callable[..., Served]) -> None:
    served = serve(research=RESEARCHER)
    redirect = "http://localhost:3030/callback"
    with httpx2.Client(base_url=served.url, follow_redirects=False, timeout=30) as web:
        client = web.post(
            "/register", json={"client_name": "Test client", "redirect_uris": [redirect]}
        ).json()
        authorize = web.get(
            "/authorize",
            params={
                "client_id": client["client_id"],
                "redirect_uri": redirect,
                "response_type": "code",
                "code_challenge": "x" * 43,
                "code_challenge_method": "S256",
                "state": "s1",
                "resource": served.settings.resource,
            },
        )
        request_id = parse_qs(urlsplit(authorize.headers["location"]).query)["request"][0]
        page = web.get("/login", params={"request": request_id, "lang": "en"})
        assert page.status_code == 200 and "Connect VocabBot to Test client" in page.text
        # a refused password keeps the language and the switch keeps the request
        wrong = web.post(
            "/login",
            data={"request": request_id, "action": "login", "login": "ola", "password": "x" * 12},
        )
        assert wrong.status_code == 400 and "Incorrect username or password" in wrong.text
        assert f'href="/login?request={request_id}&amp;lang=pl"' in wrong.text
        # an account opened from the chat application can agree to research there too
        form = {"request": request_id, "action": "signup", "login": "ola", "password": PASSWORD}
        form.update(password2=PASSWORD, invite=served.registry.create_invite(), research="yes")
        unsure = web.post("/login", data={**form, "password2": "other"})
        assert (
            unsure.status_code == 400 and 'aria-describedby="research-hint" checked' in unsure.text
        )
        assert web.post("/login", data=form).status_code == 303
        ola = served.registry.find("ola")
        assert ola is not None and served.registry.research_since(ola.id) is not None
        assert "Link has expired" not in web.get("/login", params={"request": "nothing"}).text
        assert "The link has expired" in web.get("/login", params={"request": "nothing"}).text
