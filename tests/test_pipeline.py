"""Rules of the course pipeline (tools/courses) that are easy to break."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("wordfreq")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "courses"))

import audio
import build
import generate
import wiktionary


def test_spanish_feminine_nouns_with_stressed_a_take_el() -> None:
    assert build.article_for("es", "f", "agua", {"ipa": "/ˈaɡwa/"}) == "el"
    assert build.article_for("es", "f", "hambre", {"ipa": "/ˈambɾe/"}) == "el"
    assert build.article_for("es", "f", "abeja", {"ipa": "/aˈbexa/"}) == "la"
    assert build.article_for("es", "m", "año", {"ipa": "/ˈaɲo/"}) == "el"


def test_french_elision_and_aspirated_h() -> None:
    assert build.article_for("fr", "f", "école", None) == "l'"
    assert build.article_for("fr", "m", "homme", {}) == "l'"
    assert build.article_for("fr", "m", "haricot", {"h_aspire": True}) == "le"
    assert build.with_article("l'", "école") == "l'école"
    assert build.with_article("die", "Katze") == "die Katze"


def test_italian_articles_follow_the_first_sound() -> None:
    def shown(gender: str, word: str) -> str:
        return build.with_article(build.article_for("it", gender, word, None), word)

    assert shown("m", "cane") == "il cane"
    assert [shown("m", w) for w in ("studente", "zio", "gnomo", "psicologo", "sport")] == [
        "lo studente",
        "lo zio",
        "lo gnomo",
        "lo psicologo",
        "lo sport",
    ]
    assert [shown("m", "amico"), shown("m", "hotel"), shown("f", "idea")] == [
        "l'amico",
        "l'hotel",
        "l'idea",
    ]
    assert shown("m", "iato") == "lo iato"
    assert shown("f", "iena") == "la iena"
    assert build.plural_display("it", "m", "cani") == "i cani"
    assert build.plural_display("it", "m", "studenti") == "gli studenti"
    assert build.plural_display("it", "m", "amici") == "gli amici"
    assert build.plural_display("it", "f", "case") == "le case"
    # Wiktionary marks the stress inside a form; the spelling keeps only a last accent
    assert build.italian_spelling("organizzàto") == "organizzato"
    assert build.italian_spelling("città") == "città"
    assert build.italian_spelling("perché") == "perché"


def test_gap_prefers_the_citation_form() -> None:
    word = build.Word("de", "Hund", "der Hund", "m")
    assert build.find_gap("Der Hund schläft.", word, "noun") == ("Der Hund", True)
    assert build.find_gap("Ich sehe den Hund.", word, "noun") == ("den Hund", False)
    assert build.find_gap("Der Hund sieht den Hund.", word, "noun") is None
    french = build.Word("fr", "eau", "l'eau", "f")
    assert build.find_gap("Je bois de l'eau.", french, "noun") == ("l'eau", True)


def test_reviewed_words_follow_the_article_rules() -> None:
    lexicon = build.Lexicon()
    lexicon.by_word["agua"].append(
        {"word": "agua", "pos": "noun", "ipa": "/ˈaɡwa/", "plural": ["aguas"]}
    )
    water = build.reviewed_word(
        "es", "noun", {"word": "la agua", "gender": "f", "also": []}, lexicon
    )
    assert (
        water is not None and water.display == "el agua" and water.forms == {"plural": "las aguas"}
    )
    school = build.reviewed_word(
        "fr", "noun", {"word": "école", "gender": "f", "also": ["l'établissement"]}, build.Lexicon()
    )
    assert (
        school is not None and school.display == "l'école" and school.accept == ["l'établissement"]
    )
    assert (
        build.reviewed_word("de", "noun", {"word": "der hund", "gender": "m", "also": []}, lexicon)
        is None
    )
    assert (
        build.reviewed_word("de", "verb", {"word": "", "gender": "none", "also": []}, lexicon)
        is None
    )
    assert build.reviewed_gloss(" kola,  napój gazowany , extra") == "kola, napój gazowany"


def test_clean_drops_notes_and_long_phrases() -> None:
    assert build.clean("Hund (animal)") == "Hund"
    assert build.clean("a b c d") is None
    assert build.clean("2nd") is None


def test_head_genders() -> None:
    assert wiktionary.head_genders("Hund m (strong, genitive Hundes, plural Hunde)", "Hund") == [
        "m"
    ]
    assert wiktionary.head_genders("Single m or f (plural Singles)", "Single") == ["m", "f"]
    assert wiktionary.head_genders("agua f (plural aguas)", "agua") == ["f"]


def entry(concept: str, lang: str, display: str, gloss: str, level: str = "a1") -> dict:
    return {
        "concept": concept,
        "lang": lang,
        "level": level,
        "display": display,
        "gloss": {"pl": gloss},
        "pos": "noun",
        "_frequency": 5.0,
    }


def test_synonyms_merge_and_homonyms_get_hints() -> None:
    families = {
        "c1": {"en": "big", "de": "groß", "es": "grande"},
        "c2": {"en": "large", "de": "groß", "es": "amplio"},
        "c3": {"en": "racket", "de": "der Schläger", "es": "la raqueta"},
        "c4": {"en": "rocket", "de": "die Rakete", "es": "el cohete"},
    }
    spanish = {
        "c1": entry("c1", "es", "grande", "duży"),
        "c2": entry("c2", "es", "amplio", "duży", "b1"),
        "c3": entry("c3", "es", "la raqueta", "rakieta"),
        "c4": entry("c4", "es", "el cohete", "rakieta", "a2"),
    }
    assert build.merge_duplicates(spanish, families) == 1
    assert spanish["c1"]["accept"] == ["amplio"]
    assert spanish["c3"]["hint"] == "ang. racket" and spanish["c4"]["hint"] == "ang. rocket"
    english = {
        "c3": entry("c3", "en", "racket", "rakieta"),
        "c4": entry("c4", "en", "rocket", "rakieta", "a2"),
    }
    assert build.merge_duplicates(english, families) == 1
    assert list(english) == ["c3"] and "hint" not in english["c3"]


def test_gloss_keeps_commas_inside_brackets() -> None:
    assert build.gloss_parts("z (kimś, czymś), wraz z") == ["z (kimś, czymś)", "wraz z"]
    assert build.reviewed_gloss("wysoki (o człowieku, budynku), duży, trzeci") == (
        "wysoki (o człowieku, budynku), duży"
    )


def test_nouns_used_only_in_the_plural() -> None:
    lexicon = build.Lexicon()
    lexicon.by_word["Leute"].append({"word": "Leute", "pos": "noun", "head": "Leute pl"})
    lexicon.by_word["Katzen"].append({"word": "Katzen", "pos": "noun", "head": "Katzen"})
    people = build.reviewed_word(
        "de", "noun", {"word": "die Leute", "gender": "none", "also": []}, lexicon
    )
    assert people is not None and people.display == "die Leute" and people.gender == "pl"
    parents = build.reviewed_word(
        "fr", "noun", {"word": "les parents", "gender": "pl", "also": []}, build.Lexicon()
    )
    assert parents is not None and parents.gender == "pl" and parents.forms == {}


def test_months_go_without_an_article_where_the_language_says_so() -> None:
    january = build.reviewed_word(
        "es", "noun", {"word": "enero", "gender": "m", "also": [], "bare": True}, build.Lexicon()
    )
    assert january is not None and january.display == "enero" and january.bare
    entry = build.entry_of(
        build.Draft(build.Concept("c03653", "January", "noun", "a1", 0), "styczeń", {}, ""),
        january,
        None,
    )
    assert entry["bare"] is True and entry["sources"][0] == "cefrj"


def test_editor_concepts_have_their_own_ids(tmp_path: Path) -> None:
    import concepts

    path = tmp_path / "editor.jsonl"
    path.write_text(
        '{"id": "c09002", "new": {"headword": "be called", "pos": "verb", "level": "a1"}}\n'
        '{"id": "c00042", "pl": "coś"}\n',
        encoding="utf-8",
    )
    found = concepts.editor_concepts(10, path)
    assert [(c.id, c.headword, c.order, c.from_cefrj) for c in found] == [
        ("c09002", "be called", 11, False)
    ]
    path.write_text(
        '{"id": "c00043", "new": {"headword": "x", "pos": "verb", "level": "a1"}}\n',
        encoding="utf-8",
    )
    with pytest.raises(SystemExit):
        concepts.editor_concepts(0, path)


def test_editor_fields_win_over_the_review() -> None:
    review = {"id": "c1", "pl": "dom", "de": {"word": "das Haus"}, "keep": True}
    assert build.decision_of(review, None) is review
    assert build.decision_of(review, {"id": "c1", "pl": "dom (budynek)"}) == {
        "id": "c1",
        "pl": "dom (budynek)",
        "de": {"word": "das Haus"},
        "keep": True,
    }
    assert build.decision_of(None, {"id": "c2", "pl": "ty"}) == {"id": "c2", "pl": "ty"}


def level_entry(concept: str, pos: str, frequency: float) -> dict:
    return {"concept": concept, "pos": pos, "_frequency": frequency}


def test_a_level_starts_with_the_list_and_spreads_function_words() -> None:
    items = [level_entry(f"f{i}", "prep", 7.0 - i / 10) for i in range(4)]
    items += [level_entry(f"n{i}", "noun", 5.0 - i / 10) for i in range(12)]
    items.append(level_entry("hello", "interj", 3.0))
    order = [e["concept"] for e in build.ordered(items, {"hello": 1})]
    assert order[:5] == ["hello", "f0", "f1", "f2", "n0"]
    assert order.index("f3") == 11  # it waits until f0 leaves the last ten entries
    for start in range(len(order) - 9):
        assert sum(1 for c in order[start : start + 10] if c.startswith("f")) <= 3
    # function words that find no content word left go last, one after another
    tail = build.ordered([level_entry(f"f{i}", "pron", 6.0 - i) for i in range(5)], {})
    assert [e["concept"] for e in tail] == ["f0", "f1", "f2", "f3", "f4"]


def test_one_form_serves_two_parts_of_speech() -> None:
    families: dict[str, dict[str, str]] = {}
    english = {
        "c1": {**entry("c1", "en", "work", "praca"), "pos": "noun"},
        "c2": {**entry("c2", "en", "work", "pracować"), "pos": "verb"},
        "c3": {**entry("c3", "en", "today", "dzisiaj"), "pos": "adv"},
        "c4": {**entry("c4", "en", "today", "dzisiaj"), "pos": "noun"},
        "c5": {**entry("c5", "en", "March", "marzec"), "pos": "noun"},
        "c6": {**entry("c6", "en", "march", "marsz", "b1"), "pos": "noun"},
    }
    assert build.merge_duplicates(english, families) == 1
    assert sorted(english) == ["c1", "c2", "c3", "c5", "c6"]


def test_the_more_basic_concept_keeps_a_shared_form() -> None:
    german = {
        "c1": {**entry("c1", "de", "der Freund", "chłopak"), "_concept_frequency": 4.6},
        "c2": {**entry("c2", "de", "der Freund", "przyjaciel"), "_concept_frequency": 5.6},
    }
    assert build.merge_duplicates(german, {}) == 1
    assert list(german) == ["c2"]


def test_vulgar_sentences_are_left_out() -> None:
    assert build.vulgar("Es un asqueroso hijo de puta.", "es")
    assert build.vulgar("To pieprzony skurwysyn.", "pl")
    assert not build.vulgar("Es el sexto día.", "es")
    assert not build.vulgar("Der Hund wedelt mit dem Schwanz.", "de")
    assert not build.vulgar("Il marche avec technique.", "fr")


def test_example_decisions() -> None:
    first = {"sid": 1, "text": "a"}
    second = {"sid": 2, "text": "b"}
    used: set[int] = set()
    assert build.pick_example([first, second], {"sentence": 2}, used) == (second, "reviewed")
    assert build.pick_example([first, second], {"sentence": None}, used) == (None, "rejected")
    assert build.pick_example([first, second], None, {1}) == (second, "unreviewed")
    assert build.pick_example([], None, set()) == (None, "none")
    # a decision about a sentence that is no longer a candidate falls back to the rule
    assert build.pick_example([first], {"sentence": 9}, set()) == (first, "unreviewed")


def test_the_recording_of_the_standard_variety_comes_first() -> None:
    sounds = [
        {"audio": "Qc-mot.ogg", "ogg_url": "u", "tags": ["Quebec"]},
        {"ipa": "/mo/"},
        {"audio": "Fr-mot.ogg", "ogg_url": "u", "tags": ["France"]},
    ]
    assert wiktionary.first_audio(sounds, "fr") == "Fr-mot.ogg"
    english = [
        {"audio": "En-us-for.ogg", "ogg_url": "u", "tags": ["US"]},
        {"audio": "En-uk-for.ogg", "mp3_url": "u", "tags": ["UK"]},
    ]
    assert wiktionary.first_audio(english, "en") == "En-uk-for.ogg"
    # a file without an address on Commons, or of another kind, is no recording
    assert (
        wiktionary.first_audio([{"audio": "a.txt", "ogg_url": "u"}, {"audio": "B.ogg"}], "de")
        is None
    )


def test_lingua_libre_names_give_the_word_and_one_voice(tmp_path: Path) -> None:
    titles = [
        "LL-Q1321 (spa)-Rodelar-casa.wav",
        "LL-Q1321 (spa)-Rodelar-perro.wav",
        "LL-Q1321 (spa)-Other-casa.wav",
        "LL-Q1321 (spa)-Noaius Paticus-(American Spanish) gato.wav",
        "LL-Q1321 (spa)-Rodelar-e-mail.wav",
        "LL-Q1321 (spa)-Ana-María-hola.wav",
        "not a recording.txt",
    ]
    (tmp_path / "spa.txt").write_text("\n".join(titles) + "\n", encoding="utf-8")
    found = audio.index("es", tmp_path)
    assert found["casa"] == "LL-Q1321 (spa)-Rodelar-casa.wav"  # the voice with most words
    assert found["gato"] == "LL-Q1321 (spa)-Noaius Paticus-(American Spanish) gato.wav"
    assert found["e-mail"] == "LL-Q1321 (spa)-Rodelar-e-mail.wav" and "mail" not in found
    assert found["hola"] == "LL-Q1321 (spa)-Ana-María-hola.wav"
    assert audio.index("de", tmp_path) == {}


def test_a_written_sentence_needs_its_gap_once_and_a_translation() -> None:
    entry = {"level": "a1"}
    assert generate.problems(entry, "Der Hund schläft.", "Der Hund", "Pies śpi.") == []
    assert generate.problems(entry, "Der Hund sieht den Hund.", "Hund", "Pies.") == ["gap"]
    assert generate.problems(entry, "Die Katze schläft.", "Hund", "Kot śpi.") == ["gap"]
    long = " ".join(["Wort"] * 12) + " Hund."
    assert generate.problems(entry, long, "Hund", "Długie zdanie.") == ["length"]
    assert generate.problems(entry, "Der Hund schläft.", "Der Hund", " ") == ["polish"]


def test_only_accepted_sentences_enter_the_courses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [
        {
            "entry": "de-c00001",
            "text": "Der Hund schläft.",
            "gap": "Der Hund",
            "pl": "Pies śpi.",
            "ok": True,
        },
        {"entry": "de-c00002", "text": "Die Katze.", "gap": "Katze", "pl": "Kot.", "ok": False},
        {"entry": "de-c00003", "text": "Das Haus.", "gap": "Haus", "pl": "Dom.", "ok": None},
    ]
    path = tmp_path / "generated.jsonl"
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", "utf-8")
    monkeypatch.setattr(build, "GENERATED", path)
    written = build.load_generated()
    assert list(written) == ["de-c00001"]
    assert written["de-c00001"]["source"] == "generated"


def test_another_part_of_speech_lends_its_pronunciation_when_it_is_the_same() -> None:
    word = build.Word("de", "nein", "nein")
    build.fill_pronunciation(word, [{"pos": "intj", "ipa": "/naɪ̯n/", "audio": "De-nein.ogg"}])
    assert (word.ipa, word.audio) == ("/naɪ̯n/", "De-nein.ogg")
    two_ways = build.Word("de", "modern", "modern")
    records = [
        {"pos": "verb", "ipa": "/ˈmoːdɐn/", "audio": "De-modern1.ogg"},
        {"pos": "adj", "ipa": "/moˈdɛʁn/", "audio": "De-modern2.ogg"},
    ]
    build.fill_pronunciation(two_ways, records)
    assert (two_ways.ipa, two_ways.audio) == (None, None)


def test_a_written_sentence_serves_only_its_word_and_meaning() -> None:
    sentence = {
        "text": "Der Hund schläft.",
        "gap": "Der Hund",
        "pl": "Pies śpi.",
        "source": "generated",
        "pl_source": "generated",
        "users": ["", ""],
        "for": ["der Hund", "pies"],
    }
    entry = {"id": "de-c00001", "display": "der Hund", "gloss": {"pl": "pies"}}
    entry.update({"audio": "De-Hund.ogg", "sources": ["enwiktionary", "wordfreq", "commons"]})
    how: dict[str, str] = {}
    build.attach_generated(entry, sentence, how)
    assert entry["example"]["source"] == "generated" and how == {"de-c00001": "generated"}
    assert entry["sources"] == ["enwiktionary", "wordfreq", "generated", "commons"]
    changed = {"id": "de-c00001", "display": "der Rüde", "gloss": {"pl": "pies"}, "sources": []}
    build.attach_generated(changed, sentence, how)
    assert "example" not in changed


def test_a_correction_of_an_entry_gives_what_the_course_holds() -> None:
    changes = json.loads(build.OVERRIDES.read_text("utf-8"))
    entries: dict[str, dict[str, dict[str, Any]]] = {}
    for key, change in changes.items():
        if key.startswith("_") or change.get("drop"):
            continue
        lang, _, concept = key.partition("-")
        entries.setdefault(lang, {})[concept] = {"sources": ["wordfreq", "tatoeba", "commons"]}
    assert build.apply_overrides(entries) == sum(len(found) for found in entries.values())
    folder = Path(build.__file__).parents[2] / "src" / "vocabbot" / "data" / "courses"
    corrected = 0
    for lang, found in entries.items():
        rows = [
            json.loads(line)
            for level in ("a1", "a2", "b1", "b2")
            for line in (folder / lang / f"{level}.jsonl").read_text("utf-8").splitlines()
        ]
        held = {row["concept"]: row for row in rows}
        attributed = (folder / lang / "sentences.tsv").read_text("utf-8")
        for concept, entry in found.items():
            sources = entry.pop("sources")
            for name, value in entry.items():
                assert held[concept][name] == value, (lang, concept, name)
            if "example" in entry:
                corrected += 1
                assert sources == ["wordfreq", "editor", "commons"]
                assert held[concept]["sources"][-2:] == ["editor", "commons"]
                # a sentence of the editors needs no author from Tatoeba
                assert f"{lang}-{concept}\t" not in attributed
    assert corrected == 3


def test_a_reflexive_verb_keeps_no_recording_of_the_bare_verb() -> None:
    record = {"word": "treffen", "audio": "De-treffen2.ogg"}
    assert build.own_recording(record, "treffen") == "De-treffen2.ogg"
    assert build.own_recording(record, "sich treffen") is None


def test_an_error_of_commons_stops_the_listing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(audio, "_get", lambda params: {"error": {"code": "timeout"}})
    with pytest.raises(SystemExit, match="refused the listing"):
        audio.list_titles("spa")


def test_a_recording_name_is_one_line() -> None:
    from vocabbot.courses import AUDIO_FILE

    assert AUDIO_FILE.match("De-Hund.ogg")
    assert not AUDIO_FILE.match("De-Hund.ogg\n")


def test_a_batch_is_collected_once_and_only_for_its_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    requests, record = tmp_path / "requests.jsonl", tmp_path / "batch.json"
    content = "Items (2):\n" + "\n".join(
        json.dumps({"id": key}) for key in ("de-c00001", "de-c00002")
    )
    row = {"custom_id": "generate-0001", "params": {"messages": [{"content": content}]}}
    requests.write_text(json.dumps(row) + "\n", encoding="utf-8")
    monkeypatch.setattr(generate, "files", lambda review: (requests, record))
    assert generate.asked(False) == {"de-c00001", "de-c00002"}
    record.write_text(json.dumps({"id": "msgbatch_x", "collected": "2026-11-16"}), "utf-8")
    with pytest.raises(SystemExit, match="was collected"):
        generate.results(review=False, wait=False)
