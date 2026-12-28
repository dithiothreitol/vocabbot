"""The learner's own words, added as a preview first.

Input comes on standard input, one word per line, either as a JSON object
with the fields of a course entry or as a short line:

    der Hund = pies
    l'ami (m) = przyjaciel | L'ami attend à la gare. | Przyjaciel czeka na dworcu.
    gehen [verb] = iść | Ich *gehe* nach Hause. | Idę do domu.

A form sends the parts of such a line as a JSON object of its own, with `word` and
`meaning` (see FORM_FIELDS), so no sign of a typed text is taken for a part of the line.
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import date, datetime, timedelta
from typing import Any

from vocabbot import assets, gate, session, store
from vocabbot.answers import normalize, rules, split_article, visible
from vocabbot.courses import (
    POS,
    Catalog,
    card_id,
    entry_problems,
    gloss_of,
    meanings,
    own_rank,
    shared_meaning,
)
from vocabbot.errors import VocabError

LINE = re.compile(
    r"^(?P<display>.+?)\s*(?:\((?P<gender>[mfn])\))?\s*(?:\[(?P<pos>[a-z]+)\])?\s*=\s*(?P<rest>.+)$"
)
# the fields of a form, which stand for the parts of a short line
FORM_FIELDS = ("word", "meaning", "gender", "pos", "hint", "sentence", "translation")
# the word as a sentence holds it, when it differs from the word asked for: Ich *gehe*
MARKED = re.compile(r"\*([^*]+)\*")
MAX_WORDS = 200
MAX_FIELD = 200  # characters of one field of an own word


def _example(text: str, translation: str, names: tuple[str, ...]) -> dict[str, Any]:
    """An example with its gap: the marked form (*gehe*), or the word as it is written."""
    example: dict[str, Any] = {"text": MARKED.sub(r"\1", text), assets.base(): translation}
    marked = MARKED.search(text)
    if marked:
        example["gap"] = marked[1].strip()
    for name in names if not marked else ():
        found = re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE)
        if name and found:
            example["gap"] = found.group(0)
            break
    example["source"] = "own"
    return example


def _built(
    lang: str,
    display: str,
    meaning: str,
    gender: str | None,
    pos: str | None,
    sentence: str,
    translation: str,
) -> dict[str, Any]:
    """An entry from the parts of a short line: the article sets the gender and the noun; in
    a language without articles (Ukrainian) a word with a gender is a noun."""
    display = normalize(display)
    entry: dict[str, Any] = {"display": display, "gloss": {assets.base(): meaning}}
    lang_rules = rules(lang)
    article, core = split_article(display, lang_rules)
    gender = gender or (lang_rules.gender_of(article) if article else None)
    named = article if lang_rules.articles else gender
    pos = pos or ("noun" if named else "other")
    entry["pos"] = pos
    if gender and pos == "noun":
        entry["gender"] = gender
    entry["lemma"] = core if pos == "noun" and article else display
    if sentence:
        entry["example"] = _example(sentence, translation, (display, entry["lemma"]))
    return entry


def _from_line(line: str, lang: str) -> dict[str, Any]:
    match = LINE.match(line)
    if not match:
        raise VocabError("bad_word_line", line=line[:80])
    parts = [*(part.strip() for part in match["rest"].split("|")), "", ""]
    return _built(
        lang, match["display"], parts[0], match["gender"], match["pos"], parts[1], parts[2]
    )


def _from_form(item: dict[str, Any], lang: str) -> dict[str, Any]:
    """An entry from the fields of a form; empty ones are left out."""
    given = {key: str(item.get(key) or "") for key in FORM_FIELDS}
    entry = _built(
        lang,
        given["word"],
        given["meaning"],
        given["gender"] or None,
        given["pos"] or None,
        given["sentence"],
        given["translation"],
    )
    if given["hint"]:
        entry["hint"] = given["hint"]
    if not given["meaning"]:
        del entry["gloss"]
    return entry


def _cleaned(value: Any) -> Any:
    """A JSON value without characters nobody sees, which copied text often brings along."""
    if isinstance(value, str):
        return " ".join(visible(value).split())
    if isinstance(value, list):
        return [_cleaned(item) for item in value]
    if isinstance(value, dict):
        return {key: _cleaned(item) for key, item in value.items()}
    return value


def parse(text: str, lang: str) -> list[dict[str, Any]]:
    entries = []
    for line in visible(text).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("{"):
            try:
                item = json.loads(line)
            except ValueError:
                raise VocabError("bad_word_line", line=line[:80]) from None
            if not isinstance(item, dict):
                raise VocabError("bad_word_line", line=line[:80])
            item = _cleaned(item)
            entries.append(_from_form(item, lang) if "word" in item else item)
        else:
            entries.append(_from_line(line, lang))
    if not entries:
        raise VocabError("no_words")
    if len(entries) > MAX_WORDS:
        raise VocabError("too_many_words", limit=MAX_WORDS)
    return entries


def _key(text: str) -> str:
    return normalize(text).casefold()


def _named(raw: dict[str, Any], by_name: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """The course entries a learner's word names: by the word as shown first, then by its lemma."""
    names = (_key(str(raw.get("display", ""))), _key(str(raw.get("lemma") or "")))
    found = {str(e["id"]): e for name in names if name for e in by_name.get(name, [])}
    return list(found.values())


def _gloss(raw: dict[str, Any]) -> str:
    return assets.in_base(raw.get("gloss"))


def _same_word(raw: dict[str, Any], entries: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The entry with a meaning the learner's word has; the first one when no meaning is given.

    "bank = brzeg rzeki" is not the course's "bank = bank", so it becomes an entry of its own.
    """
    meant = meanings(_gloss(raw))
    if not meant:
        return entries[0] if entries else None
    return next((e for e in entries if shared_meaning(meant, meanings(gloss_of(e)))), None)


def _too_long(entry: dict[str, Any]) -> list[str]:
    """The fields of an own word that are longer than a word, a meaning or a sentence needs."""
    example = entry.get("example")
    example = example if isinstance(example, dict) else {}
    accept = entry.get("accept")
    forms = entry.get("forms")
    values: list[tuple[str, Any]] = [
        ("display", entry.get("display")),
        ("lemma", entry.get("lemma")),
        ("gloss", _gloss(entry)),
        ("hint", entry.get("hint")),
        ("example", example.get("text")),
        *(("example", example.get(code)) for code in assets.BASES),
        *(("accept", item) for item in (accept if isinstance(accept, list) else ())),
        *(("forms", item) for item in (forms.values() if isinstance(forms, dict) else ())),
    ]
    return [
        assets.text(
            "words.too_long",
            word=str(entry.get("display", "?"))[:40],
            field=name,
            length=len(value),
            max=MAX_FIELD,
        )
        for name, value in values
        if isinstance(value, str) and len(value) > MAX_FIELD
    ]


def preview_line(entry: dict[str, Any]) -> str:
    """One own word as the learner approves it, with every field that changes its question or
    its grading: the hint, the other accepted answers, the forms and the sentence."""
    details = []
    if entry.get("hint"):
        details.append(assets.text("words.detail_hint", text=entry["hint"]))
    if entry.get("accept"):
        details.append(assets.text("words.detail_accept", text=", ".join(entry["accept"])))
    if entry.get("forms"):
        details.append(assets.text("words.detail_forms", text=", ".join(entry["forms"].values())))
    if (entry.get("example") or {}).get("text"):
        details.append(assets.text("words.detail_example", text=entry["example"]["text"]))
    word, meaning = entry["display"], gloss_of(entry)
    if not details:
        return assets.text("words.line", word=word, meaning=meaning)
    return assets.text("words.details", word=word, meaning=meaning, details="; ".join(details))


ENTRY_FIELDS = (
    *("lemma", "display", "gender", "forms", "accept"),
    *("gloss", "ipa", "hint", "example"),
)


def _filled(raw: dict[str, Any]) -> dict[str, Any]:
    """The fields of a course entry the learner gave for a word."""
    return {key: raw[key] for key in ENTRY_FIELDS if raw.get(key) not in (None, "", [], {})}


# what `entry_problems` says about a word a learner may add, by its first words
_PROBLEMS = (
    ("display is missing", "word"),
    ("gloss is missing", "meaning"),
    ("gender must be", "gender"),
    ("a noun is shown with its definite article", "article"),
    ("a plural noun takes", "plural"),
    ("the elided article", "elided"),
    ("the article ", "article_gender"),
    ("the noun must start with a capital", "capital"),
    ("example.gap is missing", "gap"),
    ("example.gap ", "gap_once"),
    ("example has no translation", "translation"),
)


def _problems(entry: dict[str, Any]) -> list[str]:
    """What the learner has to correct in an own word, in the learner's language."""
    label = str(entry.get("display") or "?")
    found = _too_long(entry)
    for problem in entry_problems(entry, own=True):
        key = next((key for start, key in _PROBLEMS if problem.startswith(start)), None)
        found.append(f"{label}: {assets.text(f'words.problem_{key}') if key else problem}")
    return found


def _with_lemma(entry: dict[str, Any], lang: str) -> dict[str, Any]:
    if not entry.get("lemma"):
        article, core = split_article(str(entry.get("display", "")), rules(lang))
        entry["lemma"] = core if article and entry["pos"] == "noun" else entry.get("display", "")
    return entry


def listing(
    learner: store.Learner, catalog: Catalog, day: date, lang: str | None = None
) -> dict[str, Any]:
    """The learner's own words, the newest first, with the card a correction names.

    A word the day's session still asks for comes without its spelling (`waiting_today`).
    """
    hidden = session.hidden_today(learner, catalog, day)
    met = {str(row.get("card", "")).split("#")[0] for row in learner.rows()[0]}
    aside = learner.suspended()
    out: list[dict[str, Any]] = []
    for code in [lang] if lang is not None else assets.known_languages():
        for entry in reversed(catalog.own(code)):
            item: dict[str, Any] = {"card": card_id(str(entry["id"]), "p"), "lang": code}
            if hidden.holds(entry):
                item["waiting_today"] = True
            else:
                item["word"] = entry["display"]
            item["meaning"] = _gloss(entry)
            if entry.get("hint"):
                item["hint"] = entry["hint"]
            item["met"] = entry["id"] in met
            if entry["id"] in aside:
                item["put_aside"] = True
            out.append(item)
    return {"words": out}


def fix_preview(
    learner: store.Learner,
    catalog: Catalog,
    lang: str,
    card: str,
    text: str,
    now: datetime,
    day: date | None = None,
) -> dict[str, Any]:
    """Preview of a correction of one own word: a new row with its id, and its reviews stay.

    What the new line does not give stays as it was, except what belongs to the old
    spelling: its forms, its pronunciation and the other accepted answers, and the
    sentence when it does not hold the new word.
    """
    earlier = catalog.card(card) or catalog.entry(card)
    if earlier is None or earlier.get("level") != "own" or earlier.get("lang") != lang:
        raise VocabError("not_own_word", card=card)
    given = parse(text, lang)
    if len(given) != 1:
        raise VocabError("one_word", card=card)
    raw = given[0]
    entry = {k: v for k, v in earlier.items() if k in ("id", "concept", "lang", "level", "rank")}
    if raw.get("pos") in POS and (raw["pos"] != "other" or "pos" not in earlier):
        entry["pos"] = raw["pos"]
    else:
        entry["pos"] = earlier["pos"]
    kept = {key: earlier[key] for key in ENTRY_FIELDS if key in earlier}
    if raw.get("display") and _key(str(raw["display"])) != _key(str(earlier["display"])):
        for key in ("lemma", "gender", "forms", "accept", "ipa"):
            kept.pop(key, None)
        example = kept.get("example") or {}
        if example.get("text"):
            again = _built(lang, str(raw["display"]), "x", None, None, example["text"], "")[
                "example"
            ]
            if "gap" in again:
                kept["example"] = {**example, "gap": again["gap"]}
            else:
                kept.pop("example")
    new = _filled(raw)
    sentence = new.get("example")
    if "display" not in new and isinstance(sentence, dict) and "gap" not in sentence:
        # a new sentence for the word as it was: its gap comes from the earlier spelling
        names = (str(earlier["display"]), str(earlier["lemma"]))
        text = str(sentence.get("text") or "")
        new["example"] = _example(text, assets.in_base(sentence), names)
    entry.update({**kept, **new})
    entry = _with_lemma(entry, lang)
    entry["sources"] = list(earlier.get("sources") or ["own"])
    entry["checked"] = False
    if {k: entry.get(k) for k in ("pos", *ENTRY_FIELDS)} == {
        k: earlier.get(k) for k in ("pos", *ENTRY_FIELDS)
    }:
        raise VocabError("nothing_to_add", detail=preview_line(entry))
    entry["fixed"] = max(store.iso(now), _after(str(earlier.get("fixed") or "")))
    problems = _problems(entry)
    if problems:
        raise VocabError("words_invalid", problems=problems, detail="; ".join(problems))
    waiting = session.hidden_today(learner, catalog, day).holds(earlier)
    if waiting and "display" not in new:
        # the learner did not name the word, which the session still asks for today
        line = assets.text("words.fix_waiting", meaning=_gloss(entry))
        lines = [assets.text("words.fix_after", line=line)]
    else:
        lines = [assets.text("words.fix_after", line=preview_line(entry))]
    if not waiting:
        lines.insert(0, assets.text("words.fix_before", line=preview_line(earlier)))
    lines.append(assets.text("words.fix_keeps"))
    result = gate.preview(
        learner.path(store.PENDING),
        assets.text("words.fix_summary", lang=lang),
        lines,
        [gate.Change(learner.own_path(lang), "append", store.dump_line(entry) + "\n")],
        now,
        learner.path(store.DECISIONS),
    )
    result["fixed"] = entry["id"]
    return result


def _after(stamp: str) -> str:
    """A time just after an earlier correction, so the newer one always holds."""
    if not stamp:
        return ""
    return store.iso(store.parse_iso(stamp) + timedelta(microseconds=1))


def add_preview(
    learner: store.Learner,
    catalog: Catalog,
    lang: str,
    text: str,
    now: datetime,
    day: date | None = None,
) -> dict[str, Any]:
    """Preview of own words added to courses/<lang>/own.jsonl.

    A word the course already has with the same meaning is not copied: the
    preview moves that course entry forward, so it comes before the course
    order. With another meaning it becomes an entry of its own, and the preview
    says so. A word already in own words or already being learned is left out
    with a note. With the learning day, the notes do not name a word that the day's
    session still asks for.
    """
    if lang not in assets.known_languages():
        raise VocabError("unknown_language", lang=lang)
    own = catalog.own(lang)
    # a word put aside may come back with another spelling or meaning, as a new entry
    aside = learner.suspended()
    # after every row of own.jsonl, also the course words moved forward and those of other devices
    rank = max(
        own_rank(store.read_jsonl(learner.own_path(lang))[0]),
        *(int(e.get("rank", 0)) for e in own),
        0,
    )
    existing: dict[str, list[dict[str, Any]]] = {}
    for e in own:
        if e["id"] not in aside:
            existing.setdefault(_key(str(e["display"])), []).append(e)
    course = catalog.course(lang, list(store.LEVELS))
    by_name: dict[str, list[dict[str, Any]]] = {}
    by_meaning: dict[tuple[str, str], list[Any]] = {}
    for e in course:
        for name in dict.fromkeys((_key(str(e["display"])), _key(str(e.get("lemma", ""))))):
            by_name.setdefault(name, []).append(e)
    for e in [*course, *(e for e in own if e["id"] not in aside)]:
        by_meaning.setdefault((_key(gloss_of(e)), str(e.get("pos"))), []).append(e)
    hidden = session.hidden_today(learner, catalog, day)
    learning = {str(row.get("card", "")).split("#")[0] for row in learner.rows()[0]}
    learning |= catalog.moved_forward(lang)
    new_entries: list[dict[str, Any]] = []
    moved: list[dict[str, Any]] = []
    skipped: list[str] = []
    clashes: list[str] = []
    problems: list[str] = []
    for raw in parse(text, lang):
        label = str(raw.get("display", "?"))
        mine = existing.get(_key(label), [])
        found = _same_word(raw, mine)
        if found is not None:
            skipped.append(assets.text("words.duplicate", word=label, id=found["id"]))
            continue
        named = _named(raw, by_name)
        match = _same_word(raw, named)
        if match is not None:
            if str(match["id"]) in learning:
                skipped.append(assets.text("words.learning", word=match["display"]))
            else:
                learning.add(str(match["id"]))
                moved.append(match)
            continue
        token = secrets.token_hex(3)
        rank += 1
        entry: dict[str, Any] = {
            "id": f"{lang}-u{token}",
            "concept": raw.get("concept") or f"u{token}",
            "lang": lang,
            "level": "own",
            "rank": rank,
            "pos": raw.get("pos") if raw.get("pos") in POS else "other",
        }
        entry = _with_lemma({**entry, **_filled(raw)}, lang)
        entry["sources"] = ["own"]
        entry["checked"] = False
        problems += _problems(entry)
        for known in [*named, *mine]:
            own_word = known.get("level") == "own"
            if hidden.holds(known):
                text_key = "words.other_meaning_waiting"
                clashes.append(assets.text(text_key, word=label, meaning=_gloss(entry)))
                continue
            clashes.append(
                assets.text(
                    "words.other_meaning",
                    word=known["display"],
                    known=gloss_of(known),
                    where=assets.text("words.where_own")
                    if own_word
                    else assets.text("words.where_course", level=str(known["level"]).upper()),
                    meaning=_gloss(entry),
                )
            )
        existing.setdefault(_key(label), []).append(entry)
        meaning = (_key(_gloss(entry)), str(entry["pos"]))
        same = by_meaning.setdefault(meaning, [])
        if same and not entry.get("hint") and hidden.holds(same[0]):
            clashes.append(
                assets.text("words.same_meaning_waiting", word=label, meaning=_gloss(entry))
            )
        elif same and not entry.get("hint"):
            clashes.append(
                assets.text(
                    "words.same_meaning",
                    word=label,
                    meaning=_gloss(entry),
                    other=same[0]["display"],
                )
            )
        same.append(entry)
        new_entries.append(entry)
    if problems:
        raise VocabError("words_invalid", problems=problems, detail="; ".join(problems))
    if not new_entries and not moved:
        raise VocabError("nothing_to_add", detail="; ".join(skipped))
    lines = [preview_line(e) for e in new_entries]
    lines += [
        assets.text(
            "words.moved",
            word=e["display"],
            meaning=gloss_of(e),
            level=str(e["level"]).upper(),
        )
        for e in moved
    ]
    lines += [assets.text("words.skipped", detail=note) for note in skipped]
    lines += clashes
    if lang not in {item["code"] for item in learner.plan()["languages"]}:
        lines.append(assets.text("words.not_in_plan", lang=lang))
    summary = assets.text("words.summary", count=len(new_entries) + len(moved), lang=lang)
    rows: list[dict[str, Any]] = list(new_entries)
    for entry in moved:
        rank += 1
        rows.append({"ref": entry["id"], "lang": lang, "rank": rank})
    content = "".join(store.dump_line(row) + "\n" for row in rows)
    result = gate.preview(
        learner.path(store.PENDING),
        summary,
        lines,
        [gate.Change(learner.own_path(lang), "append", content)],
        now,
        learner.path(store.DECISIONS),
    )
    result["added"] = [e["id"] for e in new_entries]
    result["moved"] = [e["id"] for e in moved]
    result["skipped"] = skipped
    result["same_meaning"] = clashes
    return result
