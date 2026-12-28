"""What the model in a chat application needs to run VocabBot: the rules, a guide per topic, labels.

The guides follow the plugin's skills, with the tools in place of the
commands, so a learner meets the same session in Claude Code, in Codex and in
a chat application connected to the server.
"""

from __future__ import annotations

from importlib import resources

from vocabbot import assets

TOPICS = ("session", "start", "coach", "words")
LABELS = (
    ("grades", "Grades (`grade`)"),
    ("error_classes", "Error classes (`errors`)"),
    ("pos", "Parts of speech (`pos`)"),
    ("genders", "Genders (`gender`)"),
    ("forms", "Forms (`forms`)"),
    ("phases", "Phases (`phase`)"),
)

# some chat applications read only the first 512 signs, so the rules that matter fit there
INSTRUCTIONS = """\
VocabBot: daily vocabulary for Polish and English speakers. First call vocab_guide with the \
topic that fits (session, start, coach or words) and follow it. The engine chooses the cards, \
grades typed answers and sets the dates; after vocab_reveal the learner grades the recall. \
Never choose a grade, show an answer early or make up a card or a number. Save with \
vocab_commit only after the learner's yes to the preview. Speak the learner's base language, \
the one of the texts in the results."""


PHRASES = """\
The guides quote what a Polish speaker reads and writes. This learner's base language is \
{name}: write the whole conversation in it and expect these phrases instead."""


def instructions(url: str) -> str:
    """The server's instructions with its address, so the model can name the session page."""
    return (
        INSTRUCTIONS
        + "\n\nThe topics: session (reviews, new words, the drill), start (setup, the placement"
        " test, changes of the plan), coach (explanations, mnemonics, mix-ups, the weekly"
        " review), words (own words and reports of mistakes). The levels go from A1 to B2."
        + f" Outside the chat the learner can also learn on this server's session page,"
        f" {url}/app/, and manage the account at {url}/account."
    )


def _read(name: str) -> str:
    return (resources.files("vocabbot.server") / "guides" / name).read_text(encoding="utf-8")


def labels() -> str:
    """The words of the learner's base language for the engine's codes."""
    name = {"pl": "Polish", "en": "English"}[assets.base()]
    lines = [f"# Labels in {name}", "", "The engine's codes and the words the learner reads."]
    for key, title in LABELS:
        lines += ["", f"## {title}", "", f"| Code | {name} |", "|---|---|"]
        lines += [f"| `{code}` | {label} |" for code, label in assets.table(key).items()]
    if assets.base() != assets.BASES[0]:
        lines += ["", "## Phrases", "", PHRASES.format(name=name), "", f"| In the guide | {name} |"]
        said = assets.table("phrases")
        with assets.speaking(assets.BASES[0]):
            quoted = assets.table("phrases")
        lines += ["|---|---|", *(f"| {quoted[code]} | {phrase} |" for code, phrase in said.items())]
    return "\n".join(lines)


def guide(topic: str, *, rules: bool = True, card: bool = False) -> str:
    """The guide of a topic, with the rules and labels unless the conversation has them.

    `card`: the application shows the session's card, so the messages beside it are short.
    """
    if topic not in TOPICS:
        raise ValueError(f"unknown topic {topic!r}; the topics are {', '.join(TOPICS)}")
    parts = [_read(f"{topic}.md").strip()]
    if card and topic == "session":
        parts.append(_read("card.md").strip())
    if rules:
        parts = [_read("rules.md").strip(), *parts, labels()]
    return "\n\n".join(parts) + "\n"
