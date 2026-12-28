"""Review of a course language added after the first review, by Claude Sonnet 5.5 (Message Batches).

    uv run --group data python tools/courses/review_lang.py prepare --lang it    requests and a cost estimate, no API call
    uv run --group data python tools/courses/review_lang.py submit --lang it --max-usd 6
    uv run --group data python tools/courses/review_lang.py collect --lang it    results into tools/courses/review-it.jsonl

With --verify the same three steps read the decisions again: the model sees every
word beside what an automatic check says about it (not in Wiktionary, another
gender there, letters of another alphabet, the aspect of a verb) and gives back
only the corrected ones; `checked` marks the rows it has seen.

The concepts of the course keep the sense and the Polish meaning the first
review and the editors chose. For every concept the model gives only the
equivalent in the added language, seeing the German, Spanish and French words
the course already uses for that sense and the candidates of Wiktionary's
translation tables. tools/courses/review-<lang>.jsonl keeps every decision (it
is committed), so the course builds again the same way without the API. The
API key comes from ANTHROPIC_API_KEY or from a .env file in the repository
(ignored by git); it is never printed.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from datetime import date
from typing import Any

import build as builder
from concepts import read as read_concepts
from review import client
from sources import TOOLS, WORK
from wiktionary import load

MODEL = "claude-sonnet-5-5"
PRICE_INPUT, PRICE_OUTPUT = 1.0, 5.0  # USD per million tokens, Message Batches, Sonnet 5.5
ITEMS_PER_REQUEST = 30
MAX_TOKENS = 10000  # Greek and Cyrillic take more tokens than Latin letters
CHARS_PER_TOKEN = 3.0
OUTPUT_TOKENS_PER_ITEM = 70  # one short object per item and a little thinking at low effort
MAX_CANDIDATES = 8
VERIFY_PER_REQUEST = 50
VERIFY_TOKENS_PER_ITEM = 30  # most items come back without a word

# what the first samples of Norwegian, Greek and Ukrainian got wrong
STRICT_ALSO = (
    " Word and also keep the part of speech of the item: an adjective for an adjective, never the"
    " noun for the person. The answer has to be right for the Polish meaning, not only for the"
    " English headword. An answer under also must fit the Polish meaning as well as word does:"
    " not a wider or narrower word, not the female of an animal or a person, not an explanation in"
    " several words, not the word again. Most items need no answer under also, and an empty list is"
    " better than a word that is only close."
)

LANGUAGES = {
    "it": {
        "name": "Italian",
        "form": (
            "a noun with its definite article in the singular (il; lo before s and a"
            " consonant, z, gn, ps, x or y; la; l' before a vowel or h, joined to the word as"
            " in l'amico), a verb in the infinitive (with -si when the verb is reflexive in this"
            " sense, as in lavarsi), an adjective in the masculine singular. Months go without an"
            " article (gennaio). A noun the sense needs in the plural takes its plural article"
            " (i genitori) and the gender pl."
        ),
        "genders": ["m", "f", "pl", "none"],
    },
    "pt": {
        "name": "European Portuguese",
        "form": (
            "a noun with its definite article in the singular (o, a), a verb in the infinitive"
            " (with -se after a hyphen when the verb is reflexive in this sense, as in"
            " lavar-se), an adjective in the masculine singular. Months go without an article"
            " (janeiro), and so do possessives and other determiners (seu, nenhum). A noun the"
            " sense needs in the plural takes its plural article (os óculos, as calças) and the"
            " gender pl."
        ),
        "genders": ["m", "f", "pl", "none"],
        # the field of the word another variety uses, and what the model is told about it
        "variety": "brazil",
        "variety_rule": (
            "The course teaches the Portuguese of Portugal, so word and also hold only what"
            " people in Portugal say and write (o autocarro, a casa de banho, o comboio, o"
            " telemóvel, o pequeno-almoço), in the spelling of the 1990 Orthographic Agreement"
            " as Portugal applies it (a ação, económico, o facto, a receção). Where several"
            " words are right, word is the one people in Portugal use most in everyday speech,"
            " not the one Brazil prefers (a prenda before o presente, partir before quebrar, o"
            " lava-loiça before a pia). Candidates marked Brazil, and words used mostly in"
            " Brazil (a boate, o cartão-postal), are not for word or also. An answer under also"
            " must fit the Polish meaning as well as word does; leave also empty rather than"
            " add a word that is only close to it. Under brazil give the standard Brazilian"
            " word for the same sense, neutral and not slang, in the same citation form, when"
            " Brazil normally uses another word or another spelling (o ônibus, o banheiro,"
            " econômico, o fato, a recepção); when Brazil normally says and writes the same as"
            " word, leave brazil empty."
        ),
    },
    "nb": {
        "name": "Norwegian (Bokmål)",
        "form": (
            "a noun with its indefinite article in the singular (en, ei, et), which shows its"
            " gender, an uncountable noun too (et vann, en melk); a verb in the infinitive without"
            " å (with seg when the verb is reflexive in this sense, as in vaske seg); an"
            " adjective in its base form (stor). Months go without an article (januar), and so do"
            " determiners. A noun the sense needs in the plural is given in the indefinite plural"
            " without an article (foreldre, briller, penger) and takes the gender pl."
        ),
        "genders": ["m", "f", "n", "pl", "none"],
        "rule": (
            "The course teaches Bokmål in the moderate forms most people and newspapers write"
            " today: no Nynorsk, no dialect, no Danish or Swedish words. Bokmål lets most feminine"
            " nouns take en as well as ei. Give ei and the gender f to the everyday concrete nouns"
            " that textbooks teach with ei (ei jente, ei bok, ei hytte, ei klokke, ei uke, ei"
            " dør), and en and the gender m to the other nouns that may take either, among them"
            " abstract nouns and nouns in -ing, -het and -else (en avdeling, en mulighet). The"
            " same noun with the other article is not an answer for also." + STRICT_ALSO
        ),
    },
    "el": {
        "name": "Modern Greek",
        "form": (
            "a noun with its definite article in the nominative singular (ο, η, το); a verb in the"
            " first person singular of the present, as Greek dictionaries list it (κάνω, έρχομαι);"
            " an adjective in the masculine nominative singular (μεγάλος). Months and weekdays"
            " take their article (ο Ιανουάριος, η Δευτέρα); determiners take none. A noun the"
            " sense needs in the plural takes its plural article (οι γονείς, τα γυαλιά) and the"
            " gender pl."
        ),
        "genders": ["m", "f", "n", "pl", "none"],
        "rule": (
            "Write standard Modern Greek (Demotic) in the Greek alphabet and the monotonic"
            " spelling, with every accent. Where a learned and an everyday word both fit, word is"
            " the one people use in everyday speech (το σπίτι before η οικία). Never give a"
            " romanization." + STRICT_ALSO
        ),
    },
    "uk": {
        "name": "Ukrainian",
        "form": (
            "a noun in the nominative singular (вода, будинок); a verb in the infinitive (with -ся"
            " when the verb is reflexive in this sense, as in митися); an adjective in the"
            " masculine nominative singular (великий). A noun the sense needs in the plural, or"
            " one that has only a plural, is given in the nominative plural (двері, окуляри,"
            " батьки) and takes the gender pl."
        ),
        "genders": ["m", "f", "n", "pl", "none"],
        "rule": (
            "Write the standard language of Ukraine today, in the 2019 orthography and without"
            " stress marks: no Russian words, no mixed or dialect forms. Ukrainian verbs come in"
            " pairs of aspects as Polish ones do. Take the aspect of the Polish meaning: робити"
            " for robić, зробити for zrobić; when the meaning lists both (kupować, kupić) or is"
            " imperfective, the imperfective verb. The partner in the other aspect is not an"
            " answer for also, and neither is a word that only looks like the Polish one and"
            " means something else." + STRICT_ALSO
        ),
    },
}

SYSTEM = """You add {name} to a vocabulary course for adult Polish speakers at CEFR levels A1 to B2.

Each item is a concept the course already teaches: the English headword with its part of speech and level, the sense the course chose, the Polish meaning the learner is asked about, the German, Spanish and French words the course uses for that sense, and candidate {name} translations from English Wiktionary's translation tables, each with the sense of its table and its gender in brackets.

For each item give the most common standard {name} equivalent of exactly that sense, the word a learner at that level should learn for the Polish meaning, in its citation form: {form} Give the gender of a noun as {genders}, and none for other words. Prefer a candidate when one is right for the sense; otherwise give the right word. Add up to two other answers that are equally correct for that sense, in the same citation form, under "also". When {name} has no single common word for the sense, leave word empty.

{rules}Answer with one object per item, in the order of the items."""

VERIFY = """You check a {name} vocabulary course for adult Polish speakers at CEFR levels A1 to B2 before it is published. Learners will memorize these words, so a wrong word, gender or spelling does real harm.

Each item has the English headword with its part of speech and level, the sense the course chose, the Polish meaning the learner is asked about, and the answer of the course: word, its gender and other accepted answers under "also". "notes" are findings of an automatic check against English Wiktionary; they are often harmless (a compound that Wiktionary lacks), but look at every one.

The course writes the words in this citation form: {form}

{rules}Correct an item when
- word is not the usual {name} word for the Polish meaning in this sense, is misspelled, is not standard {name}, or has the wrong part of speech, aspect or citation form;
- the gender or the article is wrong;
- an answer under also is wrong, misspelled, belongs to another language, is only close in meaning, or repeats word.

Do not correct matters of taste: when word is right, keep it, even if another word is as good. Give a corrected item whole: id, word, gender ({genders}; none for other words) and also with the answers that stay. An empty word means that {name} has no single common word for the sense. Leave out every item that needs no correction; the list may be empty."""


def schema(lang: str) -> dict[str, Any]:
    variety = LANGUAGES[lang].get("variety")
    extra = {variety: {"type": "string"}} if variety else {}
    return {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "word": {"type": "string"},
                        "gender": {"type": "string", "enum": LANGUAGES[lang]["genders"]},
                        "also": {"type": "array", "items": {"type": "string"}},
                        **extra,
                    },
                    "required": ["id", "word", "gender", "also", *extra],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["items"],
        "additionalProperties": False,
    }


def paths(lang: str, verify: bool = False) -> dict[str, Any]:
    step = "verify" if verify else "review"
    return {
        "review": TOOLS / f"review-{lang}.jsonl",
        "requests": WORK / f"{step}-{lang}-requests.jsonl",
        "batch": WORK / f"{step}-{lang}-batch.json",
    }


def candidates(records: list[dict[str, Any]], lang: str) -> list[str]:
    out: list[str] = []
    for record in records:
        for item in record.get("translations", []):
            if item["lang"] != lang:
                continue
            word = builder.clean(item["word"])
            if not word:
                continue
            genders = [
                {"masculine": "m", "feminine": "f", "neuter": "n"}[t]
                for t in item.get("tags") or []
                if t in ("masculine", "feminine", "neuter")
            ]
            if LANGUAGES[lang].get("variety"):
                genders += [t for t in item.get("tags") or [] if t in ("Portugal", "Brazil")]
            if lang == "uk":
                genders += [
                    t for t in item.get("tags") or [] if t in ("imperfective", "perfective")
                ]
            label = f"{word} [{'/'.join(genders)}]" if genders else word
            sense = str(item.get("sense") or "")[:60]
            entry = f"{label} ({sense})" if sense else label
            if entry not in out:
                out.append(entry)
    return out[:MAX_CANDIDATES]


def known(decision: dict[str, Any]) -> dict[str, str]:
    return {
        code: str((decision.get(code) or {}).get("word") or "")
        for code in builder.FIRST_TARGETS
        if (decision.get(code) or {}).get("word")
    }


def items(lang: str) -> list[dict[str, Any]]:
    """One item per concept the course keeps, with its sense and Polish meaning."""
    english: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for record in load("english.jsonl"):
        english.setdefault((record["word"], record["pos"]), []).append(record)
    reviews = builder.load_review()
    editor = builder.load_editor()
    out = []
    for concept in read_concepts():
        review = reviews.get(concept.id)
        edit = editor.get(concept.id)
        decision = builder.decision_of(review, edit)
        if decision is None or not decision.get("keep", True):
            continue
        if builder.reviewed_gloss(str(decision.get("pl") or "")) is None:
            continue
        if lang in (edit or {}):
            continue  # the editors chose this language's word themselves
        en = decision.get("en", True)
        headword = str(en["word"]) if isinstance(en, dict) else concept.headword
        pos = str(decision.get("pos") or concept.pos)
        out.append(
            {
                "id": concept.id,
                "word": headword,
                "pos": pos,
                "level": str(decision.get("level") or concept.level).upper(),
                "sense": str(decision.get("sense") or "")[:100],
                "pl": str(decision.get("pl")),
                "course": known(decision),
                "candidates": candidates(english.get((headword, concept.pos), []), lang),
            }
        )
    return out


FOREIGN_LETTERS = {
    "nb": re.compile(r"[^a-zæøåéèêòóôäöüA-ZÆØÅ0-9 '.-]"),
    "el": re.compile(r"[a-zA-Zа-яА-Я]"),
    "uk": re.compile(r"[a-zA-ZыэёъЫЭЁЪ]"),
}
ASPECTS = ("imperfective", "perfective")


def findings(lang: str, pos: str, choice: dict[str, Any], lexicon: builder.Lexicon) -> list[str]:
    """What an automatic check says about a decision, for the second reading."""
    word = str(choice.get("word") or "")
    if not word:
        return ["no word was given"]
    out = []
    pattern = FOREIGN_LETTERS.get(lang)
    for text in [word, *choice.get("also", [])]:
        if pattern and pattern.search(text):
            out.append(f"{text}: letters of another alphabet")
    _, lemma = builder.split_display(word, lang)
    record = lexicon.find(lemma, pos)
    if record is None:
        if " " not in lemma:
            seldom = lang != "el" and builder.zipf(lemma, lang) == 0
            out.append(
                f"{lemma}: not in Wiktionary as {pos}"
                + (", and in no text of a large corpus" if seldom else "")
            )
        return out
    gender = choice.get("gender")
    if pos == "noun" and gender in ("m", "f", "n"):
        listed = builder.genders_of({}, lexicon, lemma)
        if listed and gender not in listed:
            out.append(f"{lemma}: gender {'/'.join(listed)} in Wiktionary")
    if lang == "uk" and pos == "verb":
        aspects = [a for a in ASPECTS if a in (record.get("aspect") or [])]
        out += [f"{lemma}: {'/'.join(aspects)}"] if aspects else []
    return out


def decided(lang: str) -> list[dict[str, Any]]:
    """The decisions of the review with what the automatic check says about them."""
    lexicon = builder.load_lexicons()[lang]
    rows = {
        row["id"]: row
        for row in map(json.loads, paths(lang)["review"].read_text("utf-8").splitlines())
    }
    out = []
    for item in items(lang):
        row = rows.get(item["id"])
        if row is None or row.get("checked"):
            continue
        choice = row[lang]
        found = findings(lang, item["pos"], choice, lexicon)
        out.append(
            {
                **{k: item[k] for k in ("id", "word", "pos", "level", "sense", "pl")},
                "answer": choice["word"],
                "gender": choice["gender"],
                "also": choice["also"],
                **({"notes": found} if found else {}),
            }
        )
    return out


def verify_body(lang: str, chunk: list[dict[str, Any]]) -> dict[str, Any]:
    spec = LANGUAGES[lang]
    system = VERIFY.format(
        name=spec["name"],
        form=spec["form"],
        genders=", ".join(spec["genders"][:-1]),
        rules="".join(f"{spec[key]}\n\n" for key in ("variety_rule", "rule") if key in spec),
    )
    body = request_body(lang, chunk)
    body["system"] = system
    body["output_config"]["effort"] = "medium"
    return body


def request_body(lang: str, chunk: list[dict[str, Any]]) -> dict[str, Any]:
    spec = LANGUAGES[lang]
    system = SYSTEM.format(
        name=spec["name"],
        form=spec["form"],
        genders=", ".join(spec["genders"][:-1]),
        rules="".join(f"{spec[key]}\n\n" for key in ("variety_rule", "rule") if key in spec),
    )
    lines = "\n".join(json.dumps(item, ensure_ascii=False) for item in chunk)
    return {
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "system": system,
        "output_config": {
            "effort": "low",
            "format": {"type": "json_schema", "schema": schema(lang)},
        },
        "messages": [{"role": "user", "content": f"Items ({len(chunk)}):\n{lines}"}],
    }


def done_ids(lang: str) -> set[str]:
    path = paths(lang)["review"]
    if not path.is_file():
        return set()
    return {json.loads(line)["id"] for line in path.read_text("utf-8").splitlines() if line.strip()}


def prepare(
    lang: str, only_missing: bool = False, sample: int | None = None, verify: bool = False
) -> dict[str, Any]:
    pending = decided(lang) if verify else items(lang)
    if only_missing and not verify:
        done = done_ids(lang)
        pending = [item for item in pending if item["id"] not in done]
    if sample is not None:
        # a few concepts to judge the instructions by, before the whole is paid for
        picked = random.Random(f"{lang}-sample").sample(pending, min(sample, len(pending)))
        pending = sorted(picked, key=lambda item: str(item["id"]))
    size = VERIFY_PER_REQUEST if verify else ITEMS_PER_REQUEST
    chunks = [pending[i : i + size] for i in range(0, len(pending), size)]
    WORK.mkdir(parents=True, exist_ok=True)
    total_chars = 0
    step = "verify" if verify else "review"
    with paths(lang, verify)["requests"].open("wb") as fh:
        for number, chunk in enumerate(chunks, 1):
            body = (verify_body if verify else request_body)(lang, chunk)
            total_chars += len(body["system"]) + len(body["messages"][0]["content"])
            row = {"custom_id": f"{step}-{lang}-{number:04d}", "params": body}
            fh.write((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
    input_tokens = total_chars / CHARS_PER_TOKEN
    output_tokens = len(pending) * (VERIFY_TOKENS_PER_ITEM if verify else OUTPUT_TOKENS_PER_ITEM)
    cost = input_tokens / 1e6 * PRICE_INPUT + output_tokens / 1e6 * PRICE_OUTPUT
    return {
        "lang": lang,
        "items": len(pending),
        "without_candidates": sum(1 for item in pending if not item.get("candidates")),
        "requests": len(chunks),
        "input_tokens": round(input_tokens),
        "output_tokens": output_tokens,
        "estimated_usd": round(cost, 2),
    }


def submit(
    lang: str, max_usd: float, only_missing: bool, sample: int | None = None, verify: bool = False
) -> dict[str, Any]:
    estimate = prepare(lang, only_missing, sample, verify)
    if estimate["estimated_usd"] > max_usd:
        raise SystemExit(
            f"estimated {estimate['estimated_usd']} USD is above the limit of {max_usd} USD"
        )
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request

    files = paths(lang, verify)
    rows = [json.loads(line) for line in files["requests"].read_text("utf-8").splitlines() if line]
    api = client()
    first = rows[0]["params"]
    counted = api.messages.count_tokens(
        model=MODEL,
        system=first["system"],
        messages=first["messages"],
        output_config=first["output_config"],
    )
    measured = counted.input_tokens * len(rows)
    cost = measured / 1e6 * PRICE_INPUT + estimate["output_tokens"] / 1e6 * PRICE_OUTPUT
    if cost > max_usd:
        raise SystemExit(f"measured estimate {cost:.2f} USD is above the limit of {max_usd} USD")
    batch = api.messages.batches.create(
        requests=[
            Request(
                custom_id=row["custom_id"], params=MessageCreateParamsNonStreaming(**row["params"])
            )
            for row in rows
        ]
    )
    record = {
        "id": batch.id,
        "created": date.today().isoformat(),
        "requests": len(rows),
        "estimated_usd": round(cost, 2),
        "first_request_input_tokens": counted.input_tokens,
    }
    files["batch"].write_bytes((json.dumps(record, indent=2) + "\n").encode("utf-8"))
    return record


def collect(lang: str, wait: bool, verify: bool = False) -> dict[str, Any]:
    files = paths(lang, verify)
    record = json.loads(files["batch"].read_text("utf-8"))
    api = client()
    while True:
        batch = api.messages.batches.retrieve(record["id"])
        if batch.processing_status == "ended" or not wait:
            break
        time.sleep(20)
    if batch.processing_status != "ended":
        return {"status": batch.processing_status, "counts": batch.request_counts.model_dump()}
    requests = {
        json.loads(line)["custom_id"]: json.loads(line)
        for line in files["requests"].read_text("utf-8").splitlines()
        if line.strip()
    }
    reviewed: dict[str, dict[str, Any]] = {}
    if files["review"].is_file():
        for line in files["review"].read_text("utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                reviewed[row["id"]] = row
    usage = {"input": 0, "output": 0}
    failed = []
    corrected = []
    for result in api.messages.batches.results(record["id"]):
        if result.result.type != "succeeded":
            failed.append(result.custom_id)
            continue
        message = result.result.message
        usage["input"] += message.usage.input_tokens
        usage["output"] += message.usage.output_tokens
        text = next((b.text for b in message.content if b.type == "text"), "")
        try:
            answer = json.loads(text)["items"]
        except (ValueError, KeyError):
            failed.append(result.custom_id)
            continue
        asked = {item["id"]: item for item in _items_of(requests.get(result.custom_id))}
        if verify:
            for key in asked:
                reviewed[key]["checked"] = MODEL
        for item in answer:
            if item.get("id") in asked:
                choice = {"word": item["word"], "gender": item["gender"], "also": item["also"]}
                variety = LANGUAGES[lang].get("variety")
                if variety:
                    choice[variety] = item[variety]
                if verify:
                    before = reviewed[item["id"]][lang]
                    if choice != before:
                        corrected.append([item["id"], before, choice])
                    reviewed[item["id"]][lang] = choice
                    continue
                reviewed[item["id"]] = {
                    "id": item["id"],
                    lang: choice,
                    "headword": asked[item["id"]]["word"],
                    "model": MODEL,
                }
    lines = [json.dumps(reviewed[k], ensure_ascii=False) for k in sorted(reviewed)]
    files["review"].write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    if verify:
        path = WORK / f"verify-{lang}-corrected.jsonl"
        with path.open("ab") as fh:
            for change in corrected:
                fh.write((json.dumps(change, ensure_ascii=False) + "\n").encode("utf-8"))
    cost = usage["input"] / 1e6 * PRICE_INPUT + usage["output"] / 1e6 * PRICE_OUTPUT
    return {
        "status": "ended",
        "reviewed": len(reviewed),
        **({"corrected": len(corrected)} if verify else {}),
        "failed_requests": failed,
        "usage": usage,
        "cost_usd": round(cost, 2),
    }


def _items_of(row: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not row:
        return []
    content = row["params"]["messages"][0]["content"]
    return [json.loads(line) for line in content.split("\n")[1:] if line.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("step", choices=("prepare", "submit", "collect"))
    parser.add_argument("--lang", required=True, choices=sorted(LANGUAGES))
    parser.add_argument("--max-usd", type=float, default=6.0)
    parser.add_argument(
        "--only-missing", action="store_true", help="only concepts without a decision yet"
    )
    parser.add_argument("--sample", type=int, help="only so many concepts, chosen at random")
    parser.add_argument(
        "--verify", action="store_true", help="read the decisions again and correct them"
    )
    parser.add_argument("--wait", action="store_true", help="wait until the batch has ended")
    args = parser.parse_args(argv)
    if args.step == "prepare":
        result = prepare(args.lang, args.only_missing, args.sample, args.verify)
    elif args.step == "submit":
        result = submit(args.lang, args.max_usd, args.only_missing, args.sample, args.verify)
    else:
        result = collect(args.lang, args.wait, args.verify)
    print(json.dumps(result, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
