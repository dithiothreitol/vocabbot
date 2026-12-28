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
import review_lang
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


def test_portuguese_nouns_verbs_and_their_forms() -> None:
    lexicon = build.Lexicon()
    lexicon.by_word["mão"].append(
        {"word": "mão", "pos": "noun", "ipa": "/ˈmɐ̃w̃/", "plural": ["mãos"]}
    )
    lexicon.by_word["novo"].append({"word": "novo", "pos": "adj", "feminine": ["nova"]})
    lexicon.by_word["lavar"].append(
        {"word": "lavar", "pos": "verb", "ipa": "/lɐˈvaɾ/", "participle": ["lavado"]}
    )

    def word(pos: str, **decision: Any) -> build.Word:
        found = build.reviewed_word("pt", pos, {"also": [], **decision}, lexicon)
        assert found is not None
        return found

    hand = word("noun", word="a mão", gender="f")
    assert (hand.display, hand.lemma, hand.forms) == ("a mão", "mão", {"plural": "as mãos"})
    glasses = word("noun", word="os óculos", gender="pl")
    assert (glasses.display, glasses.gender) == ("os óculos", "pl")
    assert word("adj", word="novo").forms == {"feminine": "nova"}
    # Wiktionary has "infecioso" only in its Brazilian spelling; "modelo" does not change
    assert word("adj", word="infecioso").forms == {"feminine": "infeciosa"}
    assert word("adj", word="modelo").forms == {}
    assert word("verb", word="lavar-se").forms == {"participle": "lavado"}
    # a plural the review did not mark is no noun in the singular
    plural = {"word": "as mãos", "gender": "f", "also": []}
    assert build.reviewed_word("pt", "noun", plural, lexicon) is None


def test_portuguese_gaps_hold_the_contraction_that_shows_the_gender() -> None:
    table = build.Word("pt", "mesa", "a mesa", "f")
    assert build.find_gap("A mesa é nova.", table, "noun") == ("A mesa", True)
    assert build.find_gap("O livro está na mesa.", table, "noun") == ("na mesa", False)
    assert build.find_gap("Fui à mesa.", table, "noun") == ("à mesa", False)
    # "a" before a masculine noun is a preposition and stays in the sentence
    foot = build.Word("pt", "pé", "o pé", "m")
    assert build.find_gap("Vamos a pé.", foot, "noun") == ("pé", False)


def test_brazilian_sentences_are_left_out() -> None:
    for text in (
        "Você fala português?",
        "Ela está lendo um livro.",
        "O ônibus está atrasado.",
        "Isso é econômico.",
        "Me diga a verdade.",
        "Meu pai é empresário.",
        "Posso segurar sua mão?",
        "Ele me disse a verdade.",
        "O soldado me deu água.",
        "Esqueci de desligar o gás!",
        "O policial levantou a caixa.",
        "Eu vou te ligar amanhã.",
        "Pode me mostrar?",
        "Eu toco em uma banda.",
        "Eu nasci em 4 de junho.",
    ):
        assert build.other_variety(text, "pt"), text
    for text in (
        "Vocês falam português?",
        "Ela está a ler um livro.",
        "O autocarro está atrasado.",
        "Onde estavas quando te liguei?",
        "As ciências têm muitos ramos.",
        "Diz-me a verdade.",
        "O meu pai é empresário.",
        "Ela é minha irmã.",
        "Fiquei em minha casa.",
        "O jantar é por minha conta.",
        "Dói-me o estômago.",
        "Ele não me disse a verdade.",
        "O que nos falta?",
        "A reunião nos Estados Unidos correu bem.",
        "Esqueci-me de desligar o gás!",
        "Toda a gente sabe isso.",
        "Gosto de romances policiais.",
        "Vou ligar-te amanhã.",
        "Não há razão para se preocupar.",
        "Um grama de sal numa tigela.",
    ):
        assert not build.other_variety(text, "pt"), text
    assert not build.other_variety("Me llamo Ana.", "es")


def test_the_brazilian_word_is_a_right_answer() -> None:
    lexicon = build.Lexicon()
    for feminine, base in (("económica", "económico"), ("econômica", "econômico")):
        lexicon.by_word[base].append({"word": base, "pos": "adj", "feminine": [feminine]})

    def word(pos: str, european: str, brazil: str, gender: str = "none") -> tuple[str, build.Word]:
        decision = {"word": european, "gender": gender, "also": [], "brazil": brazil}
        found = build.reviewed_word("pt", pos, decision, lexicon)
        assert found is not None
        return pos, found

    words = [
        word("noun", "o autocarro", "o ônibus", "m"),
        word("adj", "económico", "econômico"),
        word("noun", "a receção", "a recepção", "f"),
        word("noun", "o facto", "o fato", "m"),
        word("noun", "o fato", "o terno", "m"),
        word("noun", "a avó", "a avó", "f"),
        word("noun", "o telemóvel", "celular", "m"),
        word("verb", "gabar-se", "se gabar"),
        word("noun", "o polícia", "o policial", "m"),
        word("noun", "o metro", "o metrô", "m"),
        word("noun", "o metro", "o metro", "m"),
    ]
    spellings = build.accept_variants(words, lexicon)
    # spellings serve the language, other words only their entry
    assert spellings == {
        "económica": "econômica",
        "económico": "econômico",
        "receção": "recepção",
    }
    assert [found.accept for _, found in words] == [
        ["o ônibus"],
        [],
        [],
        ["o fato"],
        ["o terno"],
        [],
        ["o celular"],
        [],
        ["o policial"],
        ["o metrô"],
        [],
    ]
    # the word of the larger variety gives the entry its everyday place
    assert words[0][1].frequency == build.zipf("ônibus", "pt") > build.zipf("autocarro", "pt")


def test_a_decision_about_one_added_language_edits_only_its_entry() -> None:
    assert build.edited_languages(None) == frozenset()
    assert build.edited_languages({"id": "c1", "pt": {}}) == {"pt"}
    assert build.edited_languages({"id": "c1", "pl": "pan", "pt": {}}) == set(build.LANGS)


def test_a_spelling_that_is_another_course_word_stays_with_its_entry() -> None:
    words = [
        ("noun", build.Word("pt", "conselho", "o conselho", "m", variant="o concelho")),
        ("noun", build.Word("pt", "concelho", "o concelho", "m")),
    ]
    assert build.accept_variants(words, build.Lexicon()) == {}
    assert words[0][1].accept == ["o concelho"]


def test_portuguese_pronunciation_comes_from_portugal() -> None:
    sounds = [
        {"ipa": "/ʒaˈne(j).ɾu/", "tags": ["Brazil"]},
        {"ipa": "/ʒɐˈnɐj.ɾu/", "tags": ["Portugal"]},
        {"audio": "LL-Q5146 (por)-MedK1-janeiro.wav", "ogg_url": "u", "tags": ["Brazil"]},
        {"audio": "Pt janeiro.ogg", "ogg_url": "u"},
    ]
    record = {"word": "janeiro", "pos": "noun", "lang_code": "pt", "senses": [{}], "sounds": sounds}
    january = wiktionary.compact_target(record)
    assert january["ipa"] == "/ʒɐˈnɐj.ɾu/" and "audio" not in january
    own = {"audio": "LL-Q5146 (por)-Santamarcanda-janeiro.wav", "ogg_url": "u"}
    sounds.append({**own, "tags": ["Portugal"]})
    assert wiktionary.compact_target(record)["audio"] == own["audio"]


def test_portuguese_recordings_come_from_listed_speakers(tmp_path: Path) -> None:
    titles = [
        "LL-Q5146 (por)-MedK1-casa.wav",
        "LL-Q5146 (por)-MedK1-mesa.wav",
        "LL-Q5146 (por)-Nelson Ricardo 2500-casa.wav",
        "LL-Q5146 (por)-Santamarcanda-guarda-chuva.wav",
        "LL-Q5146 (por)-Santamarcanda-porta.wav",
    ]
    (tmp_path / "por.txt").write_text("\n".join(titles) + "\n", "utf-8")
    assert audio.index("pt", tmp_path) == {
        "casa": titles[2],
        "guarda-chuva": titles[3],
        "porta": titles[4],
    }


def test_the_review_of_portuguese_asks_for_the_brazilian_word() -> None:
    item = {"id": "c00001"}
    body = review_lang.request_body("pt", [item])
    row = body["output_config"]["format"]["schema"]["properties"]["items"]["items"]
    assert "brazil" in row["required"] and "people in Portugal" in body["system"]
    italian = review_lang.request_body("it", [item])
    row = italian["output_config"]["format"]["schema"]["properties"]["items"]["items"]
    assert row["required"] == ["id", "word", "gender", "also"]
    assert "Brazil" not in italian["system"] and "{" not in italian["system"]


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
    entry = {"lang": "de", "level": "a1"}
    assert generate.problems(entry, "Der Hund schläft.", "Der Hund", "Pies śpi.") == []
    assert generate.problems(entry, "Der Hund sieht den Hund.", "Hund", "Pies.") == ["gap"]
    assert generate.problems(entry, "Die Katze schläft.", "Hund", "Kot śpi.") == ["gap"]
    long = " ".join(["Wort"] * 12) + " Hund."
    assert generate.problems(entry, long, "Hund", "Długie zdanie.") == ["length"]
    assert generate.problems(entry, "Der Hund schläft.", "Der Hund", " ") == ["polish"]
    suit = {"lang": "pt", "level": "a1"}
    assert generate.problems(suit, "O fato é azul.", "O fato", "Garnitur jest niebieski.") == []
    assert generate.problems(suit, "O meu pai é alto.", "O", "Mój tata jest wysoki.") == []
    brazilian = generate.problems(suit, "Meu fato é azul.", "fato", "Mój garnitur jest niebieski.")
    assert brazilian == ["variety"]


def test_the_gap_of_a_written_sentence_leaves_out_an_adjective() -> None:
    childhood = {"lang": "nb", "display": "en barndom", "pos": "noun"}
    assert generate.tight_gap(childhood, "en fin barndom") == "barndom"
    assert generate.tight_gap(childhood, "en barndom") == "en barndom"
    assert generate.tight_gap(childhood, "barndommen") == "barndommen"
    school = {"lang": "nb", "display": "en videregående skole", "pos": "noun"}
    assert generate.tight_gap(school, "en god videregående skole") == "videregående skole"
    waste = {"lang": "nb", "display": "sløse bort", "pos": "verb"}
    assert generate.tight_gap(waste, "sløse alt bort") == "sløse alt bort"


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
                present = held[concept][name]
                if name == "example" and lang != "en":
                    assert present["en"] and present["en_source"]  # the build adds them
                    present = {key: present[key] for key in value}
                assert present == value, (lang, concept, name)
            if "example" in entry:
                corrected += 1
                assert sources == ["wordfreq", "editor", "commons"]
                tail = ["editor", "commons"] if "audio" in held[concept] else ["editor"]
                assert held[concept]["sources"][-len(tail) :] == tail
                # a sentence of the editors needs no author from Tatoeba
                assert f"{lang}-{concept}\t" not in attributed
    assert corrected == 391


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


def test_a_written_sentence_mixes_no_alphabets() -> None:
    assert generate.odd_letters("У мене поган\u0065 з'єднання з інтернетом.") == ["поган\u0065"]
    assert generate.odd_letters("Моя сестра висока й стрункА.") == ["стрункА"]
    assert generate.odd_letters("Έλαβα ένα email από τη McDonald, ΝΑΤΟ і США.") == []
    assert generate.odd_letters("Zjedliśmy kra\u0431a.") == ["kra\u0431a"]
