"""The logs of the learners who agree to research, collected into one zip.

Every log is the one a learner could pass on (`sync.share`): no typed answer, no
own word, no note and no true date, in a folder named by the random id of the
consent, never by the account. A collection holds the learners who agree at that
moment, and it takes the place of the earlier one: a log whose learner withdrew
the consent or deleted the account is not in it any more.
"""

from __future__ import annotations

import io
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

from vocabbot import store, sync
from vocabbot.errors import VocabError


@dataclass(frozen=True)
class Log:
    """What the collection holds of one learner, for the administrator's list."""

    ident: str
    answers: int = 0
    days: int = 0
    problem: str = ""

    @property
    def note(self) -> str:
        return self.problem or f"{self.answers} answers on {self.days} days"


def collect(learners: Path, agreed: list[tuple[str, str]]) -> tuple[bytes, list[Log]]:
    """One zip with a folder per learner, and what it holds; `agreed` pairs account and id."""
    logs: list[Log] = []
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as out:
        for account, ident in agreed:
            root = learners / account
            if not (root / store.PLAN).is_file():
                logs.append(Log(ident, problem="no plan yet"))
                continue
            try:
                shared = zipfile.ZipFile(io.BytesIO(sync.share(root, ident)))
            except (VocabError, OSError) as exc:  # one damaged folder never stops the others
                logs.append(Log(ident, problem=f"skipped: {exc}"))
                continue
            rows = [json.loads(line) for line in shared.read(store.REVIEWS).splitlines()]
            if not rows:
                logs.append(Log(ident, problem="no answers yet"))
                continue
            for info in shared.infolist():
                data = shared.read(info)
                info.filename = f"{ident}/{info.filename}"
                out.writestr(info, data)
            logs.append(Log(ident, len(rows), len({row["day"] for row in rows})))
    return buffer.getvalue(), logs
