<h1 align="center"><img src="https://raw.githubusercontent.com/dithiothreitol/vocabbot/main/docs/assets/logo.png" alt="VocabBot" width="480"></h1>

**English** · [Polski](README.pl.md)

VocabBot teaches vocabulary in one, two or three languages at once: English,
German, Spanish, French, Italian, European Portuguese, Norwegian (Bokmål),
Greek and Ukrainian, from A1 to B2, for learners whose base language is Polish
or English. It follows the way the SuperMemo vocabulary courses work: new
words in order of frequency, three grades for every answer, reviews on the
day an algorithm sets, and a drill of the words that went wrong. One engine
serves three ways in: the `vocabbot` program in a terminal, a plugin for
Claude and Codex that runs the same session in a chat, and a server with a
session page for the browser and a connection for chat applications.

The author's server runs at [vocabbot.run](https://vocabbot.run); an account
there opens with an invitation code. [docs/server.md](docs/server.md)
describes a server of your own.

## How learning works

- **A day.** A day has three stages, as in SuperMemo: reviews due today
  come first, then new words, then the drill, where every card answered
  wrong comes back until the learner knows it. A drill answer leaves the due
  date unchanged.
- **The learner's choice.** The learner moves between the stages at any
  moment: to the new words while reviews wait, back to the reviews, to the
  drill. The day's number of new words is a start: more words join the day
  on request, as many times as the learner likes. After the due reviews the
  next round brings the cards with the nearest later dates, and the
  algorithm counts the shorter gap in their next date. A session can also
  hold one chosen language (`vocabbot drill --lang de`, or "dziś tylko
  niemiecki" in the chat).
- **Time.** With 10 new words a day a session takes, in a simulation, about
  7 minutes in the first week and about 15 minutes after two months. The
  plan's `day_minutes` keeps a day within a number of minutes. After a break
  the overdue reviews come back in parts, and new words wait until they are
  done.
- **The base language.** Meanings, translations of sentences and every text of
  the program, the session page and the chat card come in the learner's base
  language, Polish or English (`base` in the plan, chosen at the sign-up or with
  `vocabbot init --base en`). It can change at any time, and the due dates stay.
- **Cards.** A card shows the meaning, the part of speech and an
  example sentence with a gap; the learner recalls the word, sees the answer
  and chooses "wiem", "prawie" or "nie wiem" (in English "I know it", "almost"
  or "I don't know"), or types the word. A new word
  comes at once as such a question, as in SuperMemo, and the result of the
  first answer shows it in full: gender, forms, IPA, a link to a recording
  and an example. "Wiem" at the first answer marks the word as known before the
  course and brings one more new word. The plan's `new_words=show` shows a
  new word before its question. The day's counter starts every message of a
  session in a chat.
- **Grades.** The engine compares the typed answer with the entry by the
  rules of the language: right gives "wiem", a small slip (a diacritic, one
  letter in a longer word, another form of the word, another article of the
  same gender) gives "prawie", anything else "nie wiem". The article belongs
  to a German, Spanish, French, Italian, Portuguese, Norwegian or Greek noun, so
  a missing one or a wrong gender gives "nie wiem" with the reason named. A
  Norwegian noun takes its indefinite article ("en bok" is right beside "ei
  bok"), and a Ukrainian noun has none. A Greek or Ukrainian word typed in Latin
  letters is recognised and gives "prawie" at best; its result shows how the
  word is read, a Ukrainian word also with its stress. A capital letter
  and a hyphen are only a remark, except in the spelling of German nouns.
  British and American spellings are both right, and so are the Brazilian
  words and spellings in Portuguese. When the learner types another word of
  the course with the same meaning, the engine saves nothing and asks once
  more. A word known before the course gets the grade "znane wcześniej". The
  drill has two grades: "wiem" takes the card out and any other answer keeps
  it there. A grade can be changed on the same day.
- **Order of reviews.** The cards most at risk of being forgotten come
  first, so a session cut short leaves for later the cards a day's delay
  costs least, and a review limit keeps those most at risk. The plan's
  `review_order` changes it to the most overdue first, the order of the
  course, the shortest intervals first or a random order.
- **The card's controls.** The basic way is SuperMemo's "Check": the learner
  asks for the answer ("pokaż", a button, or Enter in the terminal) and grades
  the recall. Typing the word is there at every card, and the engine then
  grades it and shows what went wrong. The plan can ask for typing: of words
  remembered for fewer days than `typed_until` (for example 21), or of every
  word with `answer_mode=type`. A sentence's translation comes when the learner
  asks for it, or at once with `sentence_translation=shown`. Every result says
  when the card comes back ("wróci za 4 dni"), unless `next_review=hidden`. A
  word the learner does not want goes aside and comes back on request, and
  the learner's own note for a word appears with its answer. With a word
  forgotten many times the result suggests such a note.
- **Direction.** Cards ask from the base language into the foreign language.
  The plan's `directions=produce,recognize` adds cards into the base language,
  where the learner recalls the meaning and grades it. Each card counts as a
  new word, and the second cards of words already met take turns with new words.
- **Schedule.** FSRS-6 sets the next review for a recall of 90% by default,
  the target of the SuperMemo courses. Its results match py-fsrs 6.3.3.
- **Several languages: the same words or other words.** The learner chooses,
  when the plan is made and at any time later (`together`):
  - *the same words in every language* (`together=all`, the default of a new
    plan): a new word enters all the languages on one day, its cards stand side
    by side, and a due card brings its family in the other languages once half
    of their interval has passed. The result of an answer shows the family with
    the letters that differ and the regular correspondence of endings (`-ción`,
    `-zione`, `-tion`). The number of new words a day counts cards, so 15 a day
    make 5 words in each of three languages. The languages share the words of
    the levels chosen for each of them, so they need the same levels;
  - *other words in each language* (`together=none`): every language keeps its
    own order, the weights divide the new words between them, and one concept is
    not introduced in two languages within three days.

  A list (`together=es,it`) shares the words between some languages of the plan
  only, and `status` measures both ways. Either way the languages meet in one
  session, and an answer given in another language being learned is recognised
  and named, also when it is that language's spelling one letter or one accent
  away ("sempre" for Spanish "siempre" keeps "almost" and is counted as a mix-up
  in `status`).
- **Plan.** Languages, levels, weights, new words a day, days off, the target
  recall and the order of languages are settings of a plan. Every change of
  the plan or of the learner's own words is a preview first and is written
  only after the learner's yes. A corrected own word keeps its reviews.
- **Devices.** An account on a VocabBot server is the learner's record on
  every device. `vocabbot login` links a computer's learning folder to it,
  and the folder then synchronises by itself and works without a network;
  the server's session page (`/app/`) runs the same session in a phone's
  browser without a chat application. A session begun on one device goes on
  on another at the same card.

## Courses

| Language | A1 | A2 | B1 | B2 |
|---|---|---|---|---|
| English | 1079 | 1253 | 1919 | 2035 |
| German | 1016 | 1162 | 1724 | 1747 |
| Spanish | 1009 | 1126 | 1713 | 1733 |
| French | 1004 | 1140 | 1704 | 1731 |
| Italian | 1003 | 1134 | 1681 | 1758 |
| Portuguese | 1012 | 1143 | 1709 | 1739 |
| Norwegian (Bokmål) | 1019 | 1152 | 1697 | 1753 |
| Greek | 1001 | 1092 | 1619 | 1615 |
| Ukrainian | 1004 | 1130 | 1659 | 1683 |

The courses are built from open data: the levels from the CEFR-J
Vocabulary Profile, the translations, genders, forms and pronunciation from
Wiktionary (through kaikki.org), the order from wordfreq and the example
sentences with Polish and English translations from Tatoeba. Claude Sonnet 5.5
reviewed the meanings and equivalents of all 6600 concepts, and the equivalents
of 6700 concepts in each language that joined later: Italian, Portuguese,
Norwegian, Greek and Ukrainian. In a sample of 1200 entries taken before
Portuguese joined, 1.2% had a wrong meaning, equivalent or gender. Where Tatoeba
has no sentence for an entry, Claude Sonnet 5.5 wrote one and the example review
checked it, so 99.7% of the entries have an example; it also wrote the English
meanings and the English translations Tatoeba lacks. No native speaker has read
the Norwegian, Greek and Ukrainian courses yet. 63.5% of the entries link a
recording on Wikimedia Commons (Wiktionary, Lingua Libre), from 98–99% of the
English entries to 6–69% of the Portuguese ones, which take only speakers from
Portugal, and 1% of the Greek ones; speech synthesis reads the rest. An IPA is
rare in the Norwegian course (13% of the entries), because Wiktionary gives few.
Learners add their own words from any text.

## Install

The plugin, in Claude Code:

```
/plugin install vocabbot --marketplace dithiothreitol/vocabbot
```

The plugin, in Codex CLI:

```
codex plugin marketplace add dithiothreitol/vocabbot
codex plugin add vocabbot@vocabbot
```

The terminal program, with uv:

```
uv tool install vocabbot
vocabbot init --lang de:a1-a2 --lang es:a1-a2 --new 10
vocabbot drill
```

Python 3.10 or later is the only requirement. [QUICKSTART.md](QUICKSTART.md)
walks through the first week.

The server for chat applications, with accounts for many learners, runs on
your own machine with Docker; Claude on the web and on the phone, ChatGPT,
Claude Code and Codex connect to it as to a remote MCP server. In Claude
and ChatGPT the session also shows a card with the day's counter and a button
that plays the word's recording. The same server has a session page for the
browser (`/app/`, also on a phone), an account page and the synchronisation
of learning folders (`vocabbot login`). [docs/server.md](docs/server.md)
describes the setup and the connection.

## Documents

- [QUICKSTART.md](QUICKSTART.md): installation, setup and the daily session.
- [plugin/README.md](plugin/README.md) and [plugin/PRIVACY.md](plugin/PRIVACY.md): the plugin and where the data stays.
- [docs/architecture.md](docs/architecture.md): the engine, the guarantees and the checks.
- [docs/development-plan.md](docs/development-plan.md): the staged plan and the results of each stage.
- [docs/pilot.md](docs/pilot.md): the protocol of the pilot before version 1.0.
- [docs/server.md](docs/server.md): the server for chat applications, its accounts and the connection.
- [CHANGELOG.md](CHANGELOG.md): the versions.

## Development

```
uv sync
uv run ruff format --check && uv run ruff check && uv run mypy && uv run pytest
uv run python scripts/build.py skills      # the engine and the rules in every skill
uv run python scripts/validate.py          # repository checks
uv run python scripts/session_test.py --check
```

`CLAUDE.md` describes the layout and the rules for changes;
`tools/courses/` holds the pipeline that builds the courses.

## Licence

The code is licensed under Apache-2.0 ([LICENSE](LICENSE)); the scheduler is
a port of py-fsrs (MIT). The courses are licensed under CC BY-SA 4.0.
[NOTICE](NOTICE) names the sources and their terms.
