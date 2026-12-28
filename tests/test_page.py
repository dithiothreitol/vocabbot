"""The session page and the card of chat applications: their texts and what they read."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("mcp")

from vocabbot import assets
from vocabbot.server import pages

TEXTS = assets.read_json(assets.data_root() / "i18n" / "pl.json")["server"]
# read by pages.py, not by the page's script
MANIFEST = {"manifest_description", "offline_title", "offline_lead"}


def _called(script: str, name: str) -> set[str]:
    """The texts a script names in calls of `name`; a choice between two counts as both."""
    found: set[str] = set()
    for call in re.finditer(rf"(?<![\w.]){name}\(([^()]*(?:\([^()]*\)[^()]*)*)", script):
        first = call[1].split(", {")[0]
        found |= set(re.findall(r'"([a-z][a-z0-9_]*)"', first))
    return found


def test_every_text_the_session_page_asks_for_exists() -> None:
    script = pages.static_text("app.js")
    page = _called(script, "t")
    assert len(page) > 100
    # words compared in a choice are no names of texts
    assert page - set(TEXTS["app"]) <= {"self", "type", "almost", "meaning"}
    card = {name for name in _called(script, "c") if name != "stage_"}
    assert card <= set(TEXTS["card"]), card - set(TEXTS["card"])


def test_every_course_language_has_a_voice_a_colour_and_a_name() -> None:
    codes = set(assets.known_languages())
    assert set(pages.COURSES) == codes
    for name in ("app.js", "card.html"):
        voices = re.search(r"var VOICES = \{([^}]*)\}", pages.static_text(name))
        assert voices and set(re.findall(r'(\w+): "', voices[1])) == codes, name
    dots = re.search(r"var LANG_DOTS = \{([^}]*)\}", pages.static_text("app.js"))
    assert dots and set(re.findall(r'(\w+): "', dots[1])) == codes
    colours = {re.sub(r"var\(|\)", "", c) for c in re.findall(r'"(var\([^"]+)"', dots[1])}
    assert len(colours) == len(codes)
    style, page = pages.static_text("site.css"), pages.static_text("app.html")
    for colour in colours:
        # in the light and in the dark theme
        assert style.count(f"{colour}:") == page.count(f"{colour}:") == 2, colour
    for code in codes:
        assert f".dot.{code} " in style
        assert code in TEXTS["lang_names"]


def test_the_session_page_keeps_no_text_it_does_not_show() -> None:
    script = pages.static_text("app.js")
    named = set(re.findall(r'"([a-z][a-z0-9_]*)"', script))
    built = {name for name in TEXTS["app"] if name.startswith(("pick_", "stage_"))}
    unused = set(TEXTS["app"]) - named - built - MANIFEST
    assert not unused, sorted(unused)


def test_the_card_of_a_chat_shows_only_known_texts() -> None:
    script = pages.static_text("card.html")
    asked = _called(script, "text")
    assert asked - set(TEXTS["card"]) <= {"stage_", "almost"}


def test_the_placeholders_of_the_page_are_filled() -> None:
    """Every {name} of a text is given where the page asks for the text."""
    script = pages.static_text("app.js")
    for name, text in TEXTS["app"].items():
        wanted = set(re.findall(r"\{([a-z_]+)\}", text))
        call = re.search(rf'\bt\("{name}", \{{(.*?)\}}\)', script, re.S)
        if wanted and call:
            given = set(re.findall(r'"?([a-z_]+)"?: ', call[1]))
            assert wanted <= given, (name, wanted - given)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_scripts_parse(tmp_path: Path) -> None:
    card = re.search(r"<script>\n(.*?)</script>", pages.card(), re.S)
    assert card
    scripts = {"app": pages.static_text("app.js"), "worker": pages.worker(), "card": card[1]}
    for name, text in scripts.items():
        path = tmp_path / f"{name}.js"
        path.write_text(text, encoding="utf-8")
        done = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr


def test_the_page_without_a_network_says_so() -> None:
    page = pages.offline()
    assert "Brak połączenia z internetem" in page and 'href="/app/"' in page
    worker = pages.worker()
    assert pages.style_address() in worker and '"/app/offline"' in worker
    assert "/*VOCABBOT" not in worker


# ---------------------------------------------------------------- the card in a small browser

DOM = """
class Node {
  constructor(tag) {
    Object.assign(this, { tagName: tag, children: [], attributes: {}, style: {}, own: "" });
  }
  appendChild(node) { this.children.push(node); return node; }
  setAttribute(name, value) { this.attributes[name] = value; }
  addEventListener() {}
  getBoundingClientRect() { return { width: 300, height: 100 }; }
  set textContent(value) { this.own = value; this.children = []; }
  get textContent() { return this.own + this.children.map((node) => node.textContent).join(" "); }
}
const nodes = {};
const listeners = {};
globalThis.document = {
  createElement: (tag) => new Node(tag),
  createTextNode: (text) => { const node = new Node("#text"); node.own = text; return node; },
  getElementById: (id) => (nodes[id] = nodes[id] || new Node(id)),
  body: new Node("body"),
  documentElement: new Node("html"),
};
globalThis.window = {
  parent: { postMessage() {} },
  addEventListener: (name, run) => { listeners[name] = run; },
};
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_card_shows_what_the_engine_says(tmp_path: Path) -> None:
    script = re.search(r"<script>\n(.*?)</script>", pages.card(), re.S)
    assert script
    word = {"word": "die Bank", "meaning": "ławka", "also": ["die Sitzbank"], "gender": "f"}
    question = {"ask": "word", "meaning": "dom", "pos": "noun", "with_article": True}
    results: list[dict[str, Any]] = [
        {"card": "de-c1#p", "again": True, "message": "Inne słowo.", "lang": "de"},
        {
            "card": "de-c1#p",
            "grade": "know",
            "grade_pl": "wiem",
            "word": word,
            "lang": "de",
            "repeated": True,
            "message": "Odpowiedź zapisana wcześniej.",
        },
        {
            "items": [
                {
                    "card": "de-c2#p",
                    "lang": "de",
                    "phase": "review",
                    "question": {**question, "base_form": True},
                }
            ],
            "left": {"reviews": 1, "new": 0, "drill": 3},
            "done": {"reviews": 4, "new": 0},
            "notes": [{"code": "comeback", "text": "Po przerwie czeka więcej kart."}],
        },
        {
            "card": "de-c1#p",
            "lang": "de",
            "phase": "new",
            "word": word,
            "grades": ["known", "almost", "dont_know"],
            "family": {
                "rows": [
                    {"lang": "en", "card": "en-c1#p", "word": "bench", "parts": [["bench", 0]]}
                ]
            },
        },
    ]
    calls = "\n".join(
        "listeners.message({ source: window.parent, data: { jsonrpc: '2.0',"
        " method: 'ui/notifications/tool-result', params: { structuredContent: "
        f"{json.dumps(data)} }} }} }}); out.push([nodes.results.textContent,"
        " nodes.items.textContent, nodes['bar-fill'].style.width, find(nodes.results)]);"
        for data in results
    )
    path = tmp_path / "card.js"
    path.write_text(
        DOM
        + script[1]
        + "\nconst out = [];\n"
        + "function find(node) { return (node.lang ? [node.lang + ':' + node.textContent] : [])"
        ".concat(...node.children.map(find)); }\n" + calls + "\nconsole.log(JSON.stringify(out));",
        encoding="utf-8",
    )
    done = subprocess.run(["node", str(path)], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    again, repeated, day, shown = json.loads(done.stdout)
    # the answer of a new word: its family, and the three grades of SuperMemo
    assert "die Bank" in shown[0] and "bench" in shown[0]
    assert "wiem · prawie · nie wiem" in shown[0] and "znane wcześniej" not in shown[0]
    assert again[0] == "Inne słowo."
    assert "Odpowiedź zapisana wcześniej." in repeated[0] and "wiem" in repeated[0]
    assert "przyjmowane też: die Sitzbank" in repeated[0] and repeated[3] == ["de:die Bank"]
    assert "Po przerwie czeka więcej kart." in day[0]
    assert "forma podstawowa z rodzajnikiem" in day[1]
    assert day[2] == "50%"  # four done of eight: the words to consolidate count
