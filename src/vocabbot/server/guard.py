"""What stands in front of every address of the server.

Some addresses answer callers without an account: the registration of an
application, the sign-in pages and the device codes. Here they get a limit of
size and a limit of calls per address, so nobody fills the disk or the memory
through them. The same place removes what expired once an hour and adds the
headers every answer carries.
"""

from __future__ import annotations

import ipaddress
import json
import time
from collections import deque
from collections.abc import Callable

import anyio.to_thread
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from vocabbot.server.config import SCOPE

HOUR = 3600.0
FORM = 16 * 1024  # a sign-in form, a token request or an application's registration
CALL = 512 * 1024  # a call of a chat tool; the longest brings a batch of the learner's own words
# the browser's /api and /sync read their bodies with limits of their own
FORMS = (
    *("/register", "/token", "/revoke", "/authorize", "/login"),
    *("/app/log", "/account", "/recover", "/device"),
)
# calls an hour from one address that leave a record without an account; a chat application
# registers for all its learners from a few addresses of its own
CALLS = {"/register": 120, "/device/authorize": 60, "/authorize": 300}
HSTS = (b"strict-transport-security", b"max-age=31536000")


def network(address: str) -> str:
    """The address a limit counts by: one IPv4 address, or a whole IPv6 network of a home."""
    try:
        found = ipaddress.ip_address(address)
    except ValueError:
        return address
    if isinstance(found, ipaddress.IPv6Address):
        if found.ipv4_mapped is not None:
            return str(found.ipv4_mapped)
        return str(ipaddress.ip_network((found, 64), strict=False))
    return str(found)


class Hourly:
    """At most `limit` calls of one key within an hour."""

    def __init__(self) -> None:
        self._seen: dict[str, deque[float]] = {}

    def allow(self, key: str, limit: int, now: float) -> bool:
        recent = self._seen.setdefault(key, deque())
        while recent and now - recent[0] >= HOUR:
            recent.popleft()
        if len(recent) >= limit:
            return False
        recent.append(now)
        return True

    def sweep(self, now: float) -> None:
        for key in [key for key, seen in self._seen.items() if now - seen[-1] >= HOUR]:
            del self._seen[key]


class Guard:
    """The ASGI application behind its limits; `clean` removes expired records."""

    def __init__(
        self,
        app: ASGIApp,
        clean: Callable[[], object],
        *,
        secure: bool,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.app = app
        self.clean = clean
        self.secure = secure
        self.clock = clock
        self.calls = Hourly()
        self.cleaned = clock()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        now = self.clock()
        await self._tidy(now)
        path = str(scope["path"])

        async def answer(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                if self.secure:
                    headers.append(HSTS)
                if path == "/mcp" and message["status"] == 401:
                    headers = [_with_scope(name, value) for name, value in headers]
                message = {**message, "headers": headers}
            await send(message)

        limit = CALLS.get(path)
        client = scope.get("client")
        key = f"{path} {network(client[0] if client else 'unknown')}"
        if limit is not None and not self.calls.allow(key, limit, now):
            await _refuse(answer, 429, "too_many_requests", [(b"retry-after", b"3600")])
            return
        size = FORM if path.startswith(FORMS) else CALL if path == "/mcp" else None
        if size is not None and scope["method"] == "POST":
            body = await _whole(scope, receive, size)
            if body is None:
                await _refuse(answer, 413, "too_large")
                return
            receive = _again(body, receive)
        await self.app(scope, receive, answer)

    async def _tidy(self, now: float) -> None:
        if now - self.cleaned < HOUR:
            return
        self.cleaned = now
        self.calls.sweep(now)
        try:
            await anyio.to_thread.run_sync(self.clean)
        except Exception as exc:  # the next hour tries again; the request goes on
            print(f"vocabbot-server: expired records were not removed: {exc}", flush=True)


def _with_scope(name: bytes, value: bytes) -> tuple[bytes, bytes]:
    """The challenge of /mcp also names the scope a client should ask for."""
    if name.lower() == b"www-authenticate" and b"scope=" not in value:
        value += f', scope="{SCOPE}"'.encode()
    return name, value


async def _whole(scope: Scope, receive: Receive, limit: int) -> bytes | None:
    """The body of a request, or None when it is longer than `limit` (read no further)."""
    for name, value in scope["headers"]:
        if name == b"content-length" and (not value.isdigit() or int(value) > limit):
            return None
    parts: list[bytes] = []
    size = 0
    while True:
        message = await receive()
        if message["type"] != "http.request":
            return b"".join(parts)
        parts.append(message.get("body", b""))
        size += len(parts[-1])
        if size > limit:
            return None
        if not message.get("more_body", False):
            return b"".join(parts)


def _again(body: bytes, receive: Receive) -> Receive:
    """A body already read, for the application; after it the connection's own messages."""
    given = False

    async def next_message() -> Message:
        nonlocal given
        if given:
            return await receive()
        given = True
        return {"type": "http.request", "body": body, "more_body": False}

    return next_message


async def _refuse(
    send: Send, status: int, error: str, headers: list[tuple[bytes, bytes]] | None = None
) -> None:
    body = json.dumps({"error": error}).encode()
    start = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
    await send(
        {"type": "http.response.start", "status": status, "headers": [*start, *(headers or [])]}
    )
    await send({"type": "http.response.body", "body": body})
