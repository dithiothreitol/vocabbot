"""English as a base language: the meaning of every concept and the sentences in English.

    uv run --group data python tools/courses/english.py prepare glosses             requests and a cost estimate, no API call
    uv run --group data python tools/courses/english.py submit glosses --max-usd 2
    uv run --group data python tools/courses/english.py collect glosses --wait      into tools/courses/english-glosses.jsonl
    uv run --group data python tools/courses/english.py submit sentences --max-usd 4
    uv run --group data python tools/courses/english.py collect sentences --wait    into tools/courses/english-sentences.jsonl

A learner whose base language is English is asked about a word by its English
meaning and sees the translation of the sentence in English. The meaning comes
from the concept: its English headword, with a note in brackets where the
headword alone could stand for another word of the course. A sentence of
Tatoeba keeps the English translation linked to it; every other one is
translated from the sentence itself and its Polish translation. Sentences the
model writes for a new course come with their English translation already
(generate.py), so this step skips them.

Both files are committed, so the courses build again the same way without the
API. A row holds for the text it was made for: a changed sentence or Polish
meaning asks for a new one. The API key comes from ANTHROPIC_API_KEY or from a
.env file in the repository (ignored by git); it is never printed.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import build as builder
from concepts import read as read_concepts
from examples import LANGUAGES, POS_NAMES
from review import PRICE_INPUT, PRICE_OUTPUT, client
from sources import TOOLS, WORK

MODEL = "claude-sonnet-5-5"
MAX_TOKENS = 12000
CHARS_PER_TOKEN = 3.0
PER_REQUEST = {"glosses": 60, "sentences": 60}
OUTPUT_TOKENS = {"glosses": 26, "sentences": 34}
GLOSSES = TOOLS / "english-glosses.jsonl"
SENTENCES = TOOLS / "english-sentences.jsonl"

SYSTEM = {
    "glosses": """You write the English side of a vocabulary course at CEFR levels A1 to B2. English-speaking adults learn German, Spanish, French, Italian, Portuguese, Norwegian, Greek and Ukrainian with it. The course shows the English meaning, and the learner answers with the foreign word.

Each item is a concept: its English headword, the part of speech, the sense the course chose, and the Polish and German words the course uses for that sense, which show the sense exactly. "beside" lists other concepts of the course with the same headword.

Give for every item the meaning to show:
- normally the headword alone, or two close words separated by a comma when the second one makes the sense clear at once (big, large);
- when the headword has several everyday senses, or stands beside another concept, the headword with a short note in brackets that tells this sense apart: bank (for money), light (not heavy), to lie is written lie (be lying down). The note has one to four plain words and never names a foreign word;
- a verb without "to", a noun without an article, everything in lower case except proper names, languages, nationalities, months and days;
- where the Polish word is wider than the headword (his, her, their), the meaning covers it too.
Items with the same headword must get meanings that differ from each other.

Answer with one object per item, in the order of the items.""",
    "sentences": """You translate example sentences of a vocabulary course into English for English-speaking adults who learn the language at CEFR levels A1 to B2.

Each item has the language, the sentence, the word the course teaches in it ("gap") with its English meaning, and a Polish translation that shows how the sentence is meant.

Give one faithful, natural English translation of every sentence: the whole sentence, in plain standard English, close enough to the original that a learner sees what the gap means, with its English meaning or a natural form of it where English allows. Add no notes and no brackets.

Answer with one object per item, in the order of the items.""",
}


def schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"id": {"type": "string"}, "en": {"type": "string"}},
                    "required": ["id", "en"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["items"],
        "additionalProperties": False,
    }


def files(what: str) -> tuple[Path, Path]:
    return WORK / f"english-{what}-requests.jsonl", WORK / f"english-{what}-batch.json"


def read_rows(path: Path, key: str) -> dict[str, dict[str, Any]]:
    """Rows by their key; split on newlines only, a sentence may hold a line separator."""
    if not path.is_file():
        return {}
    rows = [json.loads(line) for line in path.read_text("utf-8").split("\n") if line.strip()]
    return {str(row[key]): row for row in rows}


def write_rows(path: Path, rows: dict[str, dict[str, Any]]) -> None:
    lines = [json.dumps(rows[key], ensure_ascii=False) for key in sorted(rows)]
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))


def gloss_items() -> list[dict[str, Any]]:
    """One item per concept of the courses without an English meaning for its present sense."""
    done = read_rows(GLOSSES, "id")
    reviews, editor = builder.load_review(), builder.load_editor()
    out = []
    beside: dict[str, list[str]] = defaultdict(list)
    for concept in read_concepts():
        decision = builder.decision_of(reviews.get(concept.id), editor.get(concept.id))
        if decision is None or not decision.get("keep", True):
            continue
        polish = builder.reviewed_gloss(str(decision.get("pl") or ""))
        if polish is None:
            continue
        en = decision.get("en", True)
        headword = str(en["word"]) if isinstance(en, dict) else concept.headword
        sense = str(decision.get("sense") or "")
        beside[headword.casefold()].append(f"{concept.pos}: {polish}")
        out.append(
            {
                "id": concept.id,
                "headword": headword,
                "pos": POS_NAMES.get(str(decision.get("pos") or concept.pos), concept.pos),
                "sense": sense[:100],
                "polish": polish,
                "german": str((decision.get("de") or {}).get("word") or ""),
            }
        )
    for item in out:
        same = (
            [
                other
                for other in out
                if other is not item and other["headword"].casefold() == item["headword"].casefold()
            ]
            if len(beside[item["headword"].casefold()]) > 1
            else []
        )
        if same:
            item["beside"] = [f"{o['pos']}: {o['sense'] or o['polish']}" for o in same]
    out.sort(key=lambda item: (item["headword"].casefold(), item["id"]))
    return [i for i in out if done.get(i["id"], {}).get("pl") != i["polish"]]


def sentence_items() -> list[dict[str, Any]]:
    """The sentences of the courses that have no English translation yet."""
    done = read_rows(SENTENCES, "entry")
    built = json.loads((WORK / "entries.json").read_text("utf-8"))
    out = []
    for lang, by_concept in built.items():
        if lang == "en":
            continue  # nobody learns English from English
        for entry in by_concept.values():
            example = entry.get("example")
            if not example or example.get("en"):
                continue
            if done.get(entry["id"], {}).get("text") == example["text"]:
                continue
            out.append(
                {
                    "id": entry["id"],
                    "language": LANGUAGES[lang],
                    "text": example["text"],
                    "gap": example["gap"],
                    "meaning": entry["gloss"].get("en") or entry.get("_headword", ""),
                    "polish": example["pl"],
                }
            )
    return sorted(out, key=lambda item: str(item["id"]))


def prepare(what: str, sample: int | None) -> dict[str, Any]:
    rows = gloss_items() if what == "glosses" else sentence_items()
    if sample is not None:
        picked = random.Random(20261228).sample(range(len(rows)), min(sample, len(rows)))
        rows = [rows[i] for i in sorted(picked)]
    size = PER_REQUEST[what]
    WORK.mkdir(parents=True, exist_ok=True)
    chars = requests = 0
    with files(what)[0].open("wb") as fh:
        for start in range(0, len(rows), size):
            chunk = rows[start : start + size]
            lines = "\n".join(json.dumps(item, ensure_ascii=False) for item in chunk)
            params = {
                "model": MODEL,
                "max_tokens": MAX_TOKENS,
                "system": SYSTEM[what],
                "thinking": {"type": "between_tools"},
                "output_config": {
                    "effort": "low",
                    "format": {"type": "json_schema", "schema": schema()},
                },
                "messages": [{"role": "user", "content": f"Items ({len(chunk)}):\n{lines}"}],
            }
            chars += len(SYSTEM[what]) + len(lines)
            requests += 1
            row = {"custom_id": f"english-{what}-{requests:04d}", "params": params}
            fh.write((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
    tokens_in, tokens_out = chars / CHARS_PER_TOKEN, len(rows) * OUTPUT_TOKENS[what]
    cost = tokens_in / 1e6 * PRICE_INPUT + tokens_out / 1e6 * PRICE_OUTPUT
    return {"items": len(rows), "requests": requests, "estimated_usd": round(cost, 2)}


def submit(what: str, max_usd: float, sample: int | None) -> dict[str, Any]:
    estimate = prepare(what, sample)
    if not estimate["items"]:
        raise SystemExit("nothing to send")
    if estimate["estimated_usd"] > max_usd:
        raise SystemExit(f"estimated {estimate['estimated_usd']} USD is above {max_usd} USD")
    requests, batch_file = files(what)
    rows = [json.loads(line) for line in requests.read_text("utf-8").split("\n") if line.strip()]
    batch = client().messages.batches.create(requests=rows)
    record = {"id": batch.id, "created": date.today().isoformat(), **estimate}
    batch_file.write_bytes((json.dumps(record, indent=2) + "\n").encode("utf-8"))
    return record


def collect(what: str, wait: bool) -> dict[str, Any]:
    requests, batch_file = files(what)
    record = json.loads(batch_file.read_text("utf-8"))
    api = client()
    while True:
        batch = api.messages.batches.retrieve(record["id"])
        if batch.processing_status == "ended" or not wait:
            break
        time.sleep(20)
    if batch.processing_status != "ended":
        return {"status": batch.processing_status, "counts": batch.request_counts.model_dump()}
    asked: dict[str, dict[str, Any]] = {}
    for line in requests.read_text("utf-8").split("\n"):
        if line.strip():
            content = json.loads(line)["params"]["messages"][0]["content"]
            for raw in content.split("\n")[1:]:
                item = json.loads(raw)
                asked[item["id"]] = item
    path, key = (GLOSSES, "id") if what == "glosses" else (SENTENCES, "entry")
    rows = read_rows(path, key)
    usage = {"input": 0, "output": 0}
    failed: list[str] = []
    written = 0
    for result in api.messages.batches.results(record["id"]):
        if result.result.type != "succeeded":
            failed.append(result.custom_id)
            continue
        message = result.result.message
        usage["input"] += message.usage.input_tokens
        usage["output"] += message.usage.output_tokens
        text = next((b.text for b in message.content if b.type == "text"), "")
        try:
            answers = json.loads(text)["items"]
        except (ValueError, KeyError):
            failed.append(result.custom_id)
            continue
        for answer in answers:
            item = asked.get(answer["id"])
            english = " ".join(str(answer["en"]).split())
            if item is None or not english:
                continue
            about = {"pl": item["polish"]} if what == "glosses" else {"text": item["text"]}
            rows[item["id"]] = {key: item["id"], **about, "en": english, "model": MODEL}
            written += 1
    write_rows(path, rows)
    cost = usage["input"] / 1e6 * PRICE_INPUT + usage["output"] / 1e6 * PRICE_OUTPUT
    return {
        "status": "ended",
        "asked": len(asked),
        "written": written,
        "failed_requests": failed,
        "usage": usage,
        "cost_usd": round(cost, 2),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("step", choices=("prepare", "submit", "collect"))
    parser.add_argument("what", choices=("glosses", "sentences"))
    parser.add_argument("--max-usd", type=float, default=3.0)
    parser.add_argument("--sample", type=int, help="only this many items, chosen at random")
    parser.add_argument("--wait", action="store_true", help="wait until the batch has ended")
    args = parser.parse_args(argv)
    if args.step == "prepare":
        result = prepare(args.what, args.sample)
    elif args.step == "submit":
        result = submit(args.what, args.max_usd, args.sample)
    else:
        result = collect(args.what, args.wait)
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
