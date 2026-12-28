"""One pass over the Wiktionary extract: compact records of the words the courses need.

English entries are kept for the CEFR-J headwords, with their translations
into the other course languages and Polish. The entries of those languages
are kept for every lemma (not for inflected forms), with gender, plural and
other forms, and pronunciation: the IPA and the Wikimedia Commons file name of
a recording. Greek and Ukrainian records also keep the romanization, Ukrainian
ones the stressed spelling and the partner of a verb in the other aspect. The
records go to .cache/work/*.jsonl.
"""

from __future__ import annotations

import gzip
import json
import os
import re
from collections import deque
from collections.abc import Iterator
from concurrent.futures import Future, ProcessPoolExecutor
from pathlib import Path
from typing import Any

from vocabbot.courses import AUDIO_FILE

from sources import WIKTIONARY, WORK

# Polish entries serve to check the Polish meanings
TARGETS = ("de", "es", "fr", "it", "pt", "nb", "el", "uk", "pl")
TRANSLATION_LANGS = TARGETS
# a few translation tables say Norwegian without naming Bokmål
SAME_LANGUAGE = {"no": "nb"}
POS = {
    "noun",
    "verb",
    "adj",
    "adv",
    "pron",
    "prep",
    "conj",
    "num",
    "intj",
    "particle",
    "phrase",
    "det",
}
# languages whose months and nationalities Wiktionary files as proper names
NAMES = ("en", "nb", "el", "uk")
WANTED = re.compile(rb'"lang_code": "(?:' + "|".join(("en", *TARGETS)).encode("ascii") + rb')"')
SKIP_TAGS = {
    "archaic",
    "obsolete",
    "dated",
    "rare",
    "vulgar",
    "slang",
    "derogatory",
    "offensive",
    "historical",
    "poetic",
    "literary",
    "nonstandard",
    "misspelling",
    "humorous",
    "euphemistic",
}
GENDERS = {"masculine": "m", "feminine": "f", "neuter": "n"}


def gender_tags(tags: list[str]) -> list[str]:
    return [GENDERS[t] for t in tags if t in GENDERS]


STRESS = "\N{COMBINING ACUTE ACCENT}"
# "кни́га • (knýha) f inan (genitive ...)", "δρόμος • (drómos) m (plural δρόμοι)"
ROMANIZED_HEAD = re.compile(r"^.*?•\s*\([^)]*\)\s*")


def unstressed(word: str) -> str:
    """A Ukrainian word as it is written: the stress mark belongs to dictionaries only."""
    return word.replace(STRESS, "")


def plain_head(expansion: str, word: str) -> str:
    """The head line of a word in another alphabet without its romanization, so its gender
    stands right after the word as in the other languages: "книга f inan (genitive ...)"."""
    found = ROMANIZED_HEAD.match(expansion)
    return f"{word} {expansion[found.end() :]}" if found else expansion


def head_genders(expansion: str, word: str) -> list[str]:
    """'Hund m (strong, ...)' -> ['m']; 'Single m or f' -> ['m', 'f']."""
    rest = expansion[len(word) :] if expansion.startswith(word) else expansion
    rest = rest.split("(")[0]
    return [g for g in re.findall(r"(?<![\w])([mfn])(?![\w])", rest) if g in "mfn"]


# Wiktionary gives Brazilian pronunciation first; the course teaches the European one, so a
# Portuguese word takes the sounds marked with this tag and never those of another variety
VARIETY = {"pt": "Portugal"}


def of_variety(sounds: list[dict[str, Any]], lang: str) -> list[dict[str, Any]]:
    """The sounds of the variety the course teaches; all of them where it teaches no single one."""
    wanted = VARIETY.get(lang)
    if wanted is None:
        return sounds
    return [s for s in sounds if wanted in (s.get("tags") or []) and "Brazil" not in s["tags"]]


def first_ipa(sounds: list[dict[str, Any]], prefer: tuple[str, ...] = ()) -> str | None:
    ipas = [s for s in sounds if isinstance(s.get("ipa"), str)]
    for wanted in prefer:
        for sound in ipas:
            if wanted in (sound.get("tags") or []) and sound["ipa"].startswith("/"):
                return str(sound["ipa"])
    for sound in ipas:
        if sound["ipa"].startswith("/"):
            return str(sound["ipa"])
    return str(ipas[0]["ipa"]) if ipas else None


# the recording of the standard variety the course teaches comes first, regional ones last
AUDIO_PREFER = {
    "en": ("UK", "Received-Pronunciation", "Southern-England", "England", "US", "General-American"),
    "de": ("Germany",),
    "es": ("Spain",),
    "fr": ("France",),
    "it": ("Italy",),
}
AUDIO_REGIONAL = {
    "Quebec",
    "Canada",
    "Belgium",
    "Switzerland",
    "Austria",
    "Latin-America",
    "Mexico",
    "Argentina",
    "Australia",
    "India",
    "Ireland",
    "Scotland",
    "New-Zealand",
    "South-Africa",
}


def first_audio(sounds: list[dict[str, Any]], lang: str) -> str | None:
    """The Wikimedia Commons file name of the word's recording, standard variety first."""
    recordings = [
        s
        for s in of_variety(sounds, lang)
        if isinstance(s.get("audio"), str)
        and AUDIO_FILE.match(s["audio"])
        and (s.get("ogg_url") or s.get("mp3_url"))
    ]
    prefer = AUDIO_PREFER.get(lang, ())

    def rank(sound: dict[str, Any]) -> tuple[int, int]:
        tags = set(sound.get("tags") or [])
        name = str(sound["audio"])
        regional = bool(tags & AUDIO_REGIONAL) or name.startswith("Qc-")
        wanted = next((i for i, tag in enumerate(prefer) if tag in tags), len(prefer))
        return (int(regional), wanted)

    recordings.sort(key=rank)  # stable: Wiktionary's order among equals
    return str(recordings[0]["audio"]) if recordings else None


def forms_with(
    forms: list[dict[str, Any]], *required: str, exclude: tuple[str, ...] = ()
) -> list[str]:
    out = []
    for item in forms:
        tags = set(item.get("tags") or [])
        form = item.get("form")
        if not isinstance(form, str) or not set(required) <= tags or tags & set(exclude):
            continue
        if tags & {
            "alternative",
            "obsolete",
            "archaic",
            "rare",
            "dated",
            "table-tags",
            "inflection-template",
        }:
            continue
        if form not in out:
            out.append(form)
    return out


def is_lemma(entry: dict[str, Any]) -> bool:
    senses = entry.get("senses") or []
    if not senses:
        return False
    return any(
        not s.get("form_of") and not s.get("alt_of") and "form-of" not in (s.get("tags") or [])
        for s in senses
    )


def compact_target(entry: dict[str, Any]) -> dict[str, Any]:
    word = entry["word"]
    forms = entry.get("forms") or []
    sounds = entry.get("sounds") or []
    lang = str(entry.get("lang_code"))
    head = next(
        (h.get("expansion") for h in entry.get("head_templates") or [] if h.get("expansion")), ""
    )
    if lang in ("el", "uk"):
        head = plain_head(head or "", word)
    genders: list[str] = []
    if entry.get("pos") in ("noun", "name"):
        genders = head_genders(head or "", word)
        if not genders:
            for sense in entry.get("senses") or []:
                genders += [g for g in gender_tags(sense.get("tags") or []) if g not in genders]
    record: dict[str, Any] = {
        "word": word,
        "pos": entry.get("pos"),
        "head": head[:160],
        "ipa": first_ipa(of_variety(sounds, lang)),
        "audio": first_audio(sounds, lang),
        # English meanings of the word, used to check that it translates back to the English concept
        "gloss": [
            g[:120] for s in (entry.get("senses") or [])[:8] for g in (s.get("glosses") or [])[-1:]
        ],
    }
    if genders:
        record["gender"] = genders
    sound_notes = " ".join(
        str(s.get("note") or "") + " " + " ".join(s.get("tags") or []) for s in sounds
    )
    if (
        "aspirated" in head.lower()
        or "aspirated" in sound_notes.lower()
        or "h-aspir" in sound_notes.lower()
    ):
        record["h_aspire"] = True
    plural = forms_with(forms, "plural", exclude=("genitive", "dative", "accusative", "diminutive"))
    if plural:
        record["plural"] = plural[:3]
    feminine = forms_with(forms, "feminine", exclude=("plural",))
    if feminine:
        record["feminine"] = feminine[:2]
    if entry.get("pos") == "verb":
        record["past"] = forms_with(forms, "past", exclude=("participle", "subjunctive", "plural"))[
            :1
        ]
        record["participle"] = forms_with(forms, "participle", "past")[:1]
        record["present_3sg"] = forms_with(
            forms, "present", "singular", "third-person", exclude=("subjunctive",)
        )[:1]
        record["auxiliary"] = forms_with(forms, "auxiliary")[:2]
    if entry.get("pos") == "adj":
        record["comparative"] = forms_with(forms, "comparative")[:1]
    if lang in ("nb", "el", "uk"):
        record.update(own_forms(lang, str(entry.get("pos")), forms))
    return {k: v for k, v in record.items() if v not in (None, [], "")}


CASES = ("genitive", "dative", "accusative", "instrumental", "locative", "vocative")


def own_forms(lang: str, pos: str, forms: list[dict[str, Any]]) -> dict[str, Any]:
    """Forms only Norwegian, Greek or Ukrainian has, or gives in several variants.

    The builder chooses among the variants by frequency ("vasket" before "vaska"),
    so all of them stay here.
    """
    out: dict[str, Any] = {}
    if pos in ("noun", "name"):
        plural = forms_with(forms, "nominative", "plural") or forms_with(
            forms, "plural", exclude=(*CASES, "definite", "diminutive")
        )
        out["plural"] = plural[:3]
        if lang == "nb":
            out["definite"] = forms_with(forms, "definite", "singular", exclude=("plural",))[:3]
    if pos == "adj":
        out["feminine"] = forms_with(forms, "feminine", exclude=("plural", *CASES))[:1]
        out["neuter"] = forms_with(forms, "neuter", exclude=("plural", *CASES))[:2]
    if pos == "verb" and lang == "nb":
        out["present"] = forms_with(forms, "present", exclude=("participle", "passive"))[:2]
        out["past"] = forms_with(forms, "past", exclude=("participle", "passive"))[:4]
        out["participle"] = forms_with(forms, "participle", "past")[:4]
    if pos == "verb" and lang == "uk":
        # the partner of the pair stands in the head line, the conjugation has a source
        head = [f for f in forms if not f.get("source")]
        lemma = next((f for f in head if "canonical" in (f.get("tags") or [])), {})
        aspects = [a for a in ("imperfective", "perfective") if a in (lemma.get("tags") or [])]
        out["aspect"] = aspects
        for aspect in ("imperfective", "perfective"):
            if aspect not in aspects:
                out[aspect] = forms_with(head, aspect, exclude=("canonical",))[:2]
    if lang in ("el", "uk"):
        out["roman"] = forms_with(forms, "romanization")[:1]
    if lang == "uk":
        out["stressed"] = [f for f in forms_with(forms, "canonical") if STRESS in f][:2]
    return out


def compact_english(entry: dict[str, Any]) -> dict[str, Any]:
    forms = entry.get("forms") or []
    translations = []
    for item in entry.get("translations") or []:
        code = item.get("lang_code") or item.get("code")
        code = SAME_LANGUAGE.get(str(code), code)
        word = item.get("word")
        if code not in TRANSLATION_LANGS or not isinstance(word, str) or not word.strip():
            continue
        tags = item.get("tags") or []
        if set(tags) & SKIP_TAGS or any(t.endswith("German") for t in tags):
            continue
        translations.append(
            {
                "lang": code,
                "word": unstressed(word.strip()) if code == "uk" else word.strip(),
                "sense": item.get("sense") or "",
                "tags": tags,
            }
        )
    record: dict[str, Any] = {
        "word": entry["word"],
        "pos": entry.get("pos"),
        "ipa": first_ipa(entry.get("sounds") or [], prefer=("Received-Pronunciation", "UK")),
        "audio": first_audio(entry.get("sounds") or [], "en"),
        "gloss": [g for s in (entry.get("senses") or [])[:4] for g in (s.get("glosses") or [])[:1]],
        "plural": forms_with(forms, "plural")[:2],
        "past": forms_with(forms, "past", exclude=("participle",))[:1],
        "participle": forms_with(forms, "participle", "past")[:1],
        "comparative": forms_with(forms, "comparative")[:1],
        "translations": translations,
    }
    return {k: v for k, v in record.items() if v not in (None, [], "")}


CHUNK = 4_000  # lines of the extract handled in one task
WORKERS = min(8, max(1, (os.cpu_count() or 2) // 2))

_english_words: set[str] = set()


def _start(english_words: set[str]) -> None:
    global _english_words
    _english_words = english_words


def wanted_lines(path: Path) -> Iterator[list[bytes]]:
    """The lines of the extract that name one of the languages, in chunks and in order."""
    chunk: list[bytes] = []
    with gzip.open(path, "rb") as fh:
        for raw in fh:
            if WANTED.search(raw):
                chunk.append(raw)
                if len(chunk) == CHUNK:
                    yield chunk
                    chunk = []
    if chunk:
        yield chunk


def records(chunk: list[bytes]) -> list[tuple[str, bytes]]:
    """The records of a chunk with the language of each."""
    out: list[tuple[str, bytes]] = []
    for raw in chunk:
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        code = entry.get("lang_code")
        if (code != "en" and code not in TARGETS) or not is_lemma(entry):
            continue
        # English months and the like are proper names in Wiktionary
        if entry.get("pos") not in POS and not (code in NAMES and entry.get("pos") == "name"):
            continue
        if code == "en":
            if entry.get("word") not in _english_words:
                continue
            record = compact_english(entry)
        else:
            record = compact_target(entry)
        out.append((code, (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")))
    return out


def extract(english_words: set[str]) -> dict[str, int]:
    """Write work/english.jsonl and work/lexicon-<lang>.jsonl; return counts.

    One process reads the extract and several read its entries; the records keep
    the order of the extract, so the files are the same whatever the number of them.
    """
    WORK.mkdir(parents=True, exist_ok=True)
    out = {code: (WORK / f"lexicon-{code}.jsonl").open("wb") for code in TARGETS}
    out["en"] = (WORK / "english.jsonl").open("wb")
    counts = dict.fromkeys(out, 0)
    waiting: deque[Future[list[tuple[str, bytes]]]] = deque()

    def write(found: list[tuple[str, bytes]]) -> None:
        for code, line in found:
            out[code].write(line)
            counts[code] += 1

    try:
        with ProcessPoolExecutor(WORKERS, initializer=_start, initargs=(english_words,)) as pool:
            for chunk in wanted_lines(WIKTIONARY):
                waiting.append(pool.submit(records, chunk))
                if len(waiting) >= 4 * WORKERS:  # the reader never runs far ahead
                    write(waiting.popleft().result())
            while waiting:
                write(waiting.popleft().result())
    finally:
        for fh in out.values():
            fh.close()
    return counts


def load(name: str) -> list[dict[str, Any]]:
    path = WORK / name
    with path.open("rb") as fh:
        return [json.loads(line) for line in fh if line.strip()]
