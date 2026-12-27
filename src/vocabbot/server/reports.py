"""The mistakes in course entries that learners sent to the author of the courses.

A report stays the learner's own unless they send it (`flag --send`, the button on
the session page). The list holds only what was sent and not withdrawn: the entry,
the day and the description, never the account. Own words are not a part of any
course, so a report of one is never sent.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vocabbot import store
from vocabbot.courses import Catalog


@dataclass(frozen=True)
class Report:
    day: str
    entry: str
    word: str
    meaning: str
    note: str

    @property
    def line(self) -> str:
        return "\t".join((self.day, self.entry, self.word, self.meaning, self.note or "-"))


def _plain(text: str) -> str:
    """One line without control characters: a description never steers the terminal."""
    kept = (" " if unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp") else ch for ch in text)
    return " ".join("".join(kept).split())


def collect(learners: Path, catalog: Catalog, since: str = "") -> list[Report]:
    """The standing reports sent on or after the day `since`, by entry and then by day."""
    found: list[Report] = []
    if not learners.is_dir():
        return found
    for root in sorted(learners.iterdir()):
        if not (root / store.FLAGS).is_file():
            continue
        last: dict[str, dict[str, Any]] = {}
        for row in store.Learner(root).flags():
            if isinstance(row.get("entry"), str):
                last[row["entry"]] = row
        for entry_id, row in last.items():
            entry = catalog.entry(entry_id)
            if row.get("send") is not True or row.get("clear") or row.get("skip") or entry is None:
                continue
            day = str(row.get("ts", ""))[:10]
            if day < since:
                continue
            note = _plain(str(row.get("note", "")))[: store.NOTE_MAX]
            word, meaning = str(entry["display"]), str(entry["gloss"]["pl"])
            found.append(Report(day, entry_id, word, meaning, note))
    return sorted(found, key=lambda report: (report.entry, report.day, report.note))
