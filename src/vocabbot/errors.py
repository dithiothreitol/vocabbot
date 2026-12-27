"""The one error type the engine raises for a learner to read."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from vocabbot import assets

_remote: ContextVar[bool] = ContextVar("vocabbot_remote", default=False)


@contextmanager
def remote_texts() -> Iterator[None]:
    """Refusals inside name no command of the terminal: a chat or a page reads them."""
    token = _remote.set(True)
    try:
        yield
    finally:
        _remote.reset(token)


class VocabError(Exception):
    """A refusal or a problem the learner can act on.

    `code` is stable for programs (the skills read it); the message comes from
    the interface texts in the base language, from `errors_remote` first within
    `remote_texts`.
    """

    def __init__(self, code: str, **params: Any) -> None:
        self.code = code
        self.params = params
        remote = f"errors_remote.{code}"
        name = remote if _remote.get() and assets.has(remote) else f"errors.{code}"
        super().__init__(assets.text(name, **params))

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "message": str(self)}
        if self.params:
            out["details"] = {k: v for k, v in self.params.items() if _plain(v)}
        return out


def _plain(value: Any) -> bool:
    return isinstance(value, (str, int, float, bool, list, dict)) or value is None
