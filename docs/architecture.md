# Architecture

VocabBot is one engine with two ways in. The engine is a Python package that
uses the standard library only; the `vocabbot` program runs it in a terminal,
and four Agent Skills run the same engine from a chat in Claude or Codex,
each from its own copy of `vocabbot.pyz`. The model in the chat shows cards,
reads answers and explains words; the engine decides every card, grade, due
date and count.

```
learner ── terminal ── vocabbot (drill, status, …) ─┐
                                                   ├── engine ── learner's folder
learner ── chat ── skill ── bin/vocabbot.pyz --json ┘     │       (plan, log, own words)
                                                          └── courses (inside the package)
```

## The engine

| Module | Role |
|---|---|
| `fsrs.py` | FSRS-6 with the published default parameters; the target recall sets the interval; the fuzz of py-fsrs with a day taken from a hash of the card and the day of the answer; the fit of the initial stabilities to the learner's second answers |
| `store.py` | the learner's folder, the plan and its checks, JSON-lines files written with LF |
| `book.py` | the state of every card replayed from the log, with the initial stabilities fitted once the log holds 40 second answers |
| `queue.py` | the day: reviews, new words split by weight or taken as whole families in the languages that learn the same words (`together`), interleaving, the drill; the three stages in the order the learner chooses, and the new words and reviews added to a day |
| `answers.py` | normalising and grading a typed answer by the rules of its language |
| `courses.py` | the catalog of courses and own words (a course is read when its language is first asked for), questions and presentations, `course check` |
| `session.py` | the next cards, answers, own grades, regrades, `lookup`, `reveal` |
| `quiz.py` | the placement test: words of a level in steps until the share of known ones is decided, graded without the log |
| `gate.py` | previews with a token, `commit`, the decisions log |
| `plans.py`, `words.py`, `doctor.py` | changes of the plan, own words, repairs of the folder; all as previews |
| `progress.py` | `status`, `forecast` and the simulation of the coming weeks under several schedules |
| `optimize.py` | the full fit of the 21 FSRS-6 parameters on the standard library (reverse-mode derivatives, Adam as in py-fsrs) |
| `replay.py` | `replay`: predictions of every review before its outcome, log loss, RMSE(bins) and AUC of each variant against FSRS-6 on the later part of the log |
| `presence.py` | the presence profile from the log (the chance of a session on each weekday, the usual minutes), pacing of new words |
| `families.py` | learning by families (the plan's `together`): the set of a plan, the reviews that join a due card of their family, the order of a block, the shape and the differing parts of two forms, the correspondences of endings (`data/correspondences.json`) and the family table of a result and of a shown answer |
| `server/` | the remote MCP server with accounts (`vocabbot-server`, the `server` extra): OAuth 2.1 with the MCP SDK, accounts and tokens in SQLite, the sign-in page, one learner folder per account, the guides for the model, and the card of MCP Apps (`static/card.html`, its labels from `pl.json` and `en.json`) that shows the session's results with the recordings; `tools.py` holds the 24 tools, `web.py` the session and account pages, `guard.py` the limits in front of the addresses open without an account, `reports.py` the mistakes in entries that learners sent to the author; outside `vocabbot.pyz` and the only part that needs packages beyond the standard library |
| `cli.py`, `drill.py`, `term.py` | the program, its terminal session and the terminal layer (colour by `NO_COLOR`, `FORCE_COLOR` and `TERM=dumb`, ASCII symbols for consoles without Unicode fonts, widths of wide and combining characters) |

Texts the learner reads live in `data/i18n/<base>.json`, one complete file for
each base language (`pl.json`, `en.json`); the answer rules of a language in
`data/lang/<code>.json`; the courses in `data/courses/<code>/<level>.jsonl` with
`meta.json` and `sentences.tsv`. An entry holds its meaning and the translation
of its example in every base language (`gloss.pl`, `gloss.en`), so one course
serves them all. `assets.speaking(base)` sets the base language of a call, the
program from the plan (`base`) and the server from the account; a result names
it in `base` when it is not Polish, and the fields ending in `_pl` keep their
names and hold the text of the base language. A further base language needs its
i18n file, the meanings and translations in the entries (`english.py` shows the
way) and its code in `assets.BASES`.

## The learner's folder

```
registers/plan.json        base language, languages, levels, weights, new words a day,
                           settings
registers/day.json         extra new words of the day
registers/.pending/        previews waiting for a yes (30 minutes)
log/reviews.jsonl          one row per graded answer; never rewritten
log/decisions.md           one line per approved change
log/flags.jsonl            reports of mistakes in entries (`send` marks those for the author)
                           and words put aside
log/notes.jsonl            the learner's notes for words
courses/<code>/own.jsonl   own words, their corrections, and references to course words
                           moved forward
```

The log is the source of truth. Every command replays it, so the same log and
the same day give the same queue in the terminal and in the chat, and a log
merged from two computers gives the same schedule. A changed grade is a new
row that names the row it replaces.

## Guarantees and where they are kept

| Guarantee | Kept by |
|---|---|
| A card under review shows no answer before the learner's attempt | `next` leaves the answer out; `reveal` shows it only at the learner's "pokaż", and refuses the production cards the plan asks to type (words younger than `typed_until`, all of them under `answer_mode=type`); rule 2 of the skills; the session tests check every reply against the answers of waiting cards |
| The model sets no grade | `answer` grades the typed text by the rules of the language; `grade` takes the learner's own grade, for a production card "wiem" and "prawie" only after `reveal`, so none of them for a word that is typed; `regrade` marks its row; rule 3; the session tests compare each row with the engine's grade |
| Numbers come from the engine | every count, date and forecast is a field of a result; rule 4 |
| No change without a yes | `init`, `plan set`, `words add` and `doctor` repairs return a preview; only `commit --confirm <token>` writes, within 30 minutes and only if the files did not change; in Claude Code and Cowork the plugin's hook (`plugin/hooks/`) sends every `commit`, also the connector's `vocab_commit`, and every direct write into a learner's folder to the host's permission prompt; rule 7; `validate.py` refuses a skill that writes the learner's files directly or commits without a yes |
| The learner's text cannot steer the shell | answers, words and notes come on standard input; rule 6 |
| A new word in two languages does not interfere | `sibling_gap_days` between the introductions of one concept, `sibling_distance` between its cards in a session; with a family set (`together`) these hold only towards the languages outside the set |
| A family table never answers a question of the day | `families.table` shows no word of a card still waiting today, nor a word that is the answer of a waiting card; a test walks whole days through the commands, the tools and `/api` |

The rules live in `rules/*.md`; `scripts/build.py skills` copies them into
`shared/rules.md` of every skill together with `shared/labels.md` and the
engine file, and `scripts/validate.py` refuses stale copies.

## Why one engine file per skill

A skill can be installed alone (claude.ai takes single skills) and a host's
sandbox may not install packages, so every skill carries the engine and the
courses in `bin/vocabbot.pyz`, which runs with the interpreter alone
(`python -I -S`). The four copies are the same bytes, so git stores the file
once. The plugin is about 31 MB.

Python on the hosts, checked on 2026-11-14:

| Host | Python | Source |
|---|---|---|
| Claude Code, Codex CLI | the computer's own | the shell of the computer; this repository's development machine has 3.14 |
| Cowork (Claude desktop) | 3.10.12 on Ubuntu 22.04 | community reports of the Cowork VM; no official list |
| claude.ai and the API code execution tool | 3.11.12 | Anthropic's documentation of the code execution tool |
| GitHub Actions `ubuntu-latest` | 3.10 to 3.15 through `setup-uv` | CI of this repository |

The lower bound stays at Python 3.10: the engine uses no module or syntax
newer than 3.10, and CI runs the tests on 3.10 and 3.15.

## Courses

`tools/courses/pipeline.py` builds the courses in four steps: `fetch`
downloads the sources into `.cache/` (3.2 GB, outside git), `extract` reads
the Wiktionary extract once, `build` writes the courses, and `sample` draws
the review samples. A concept enters the courses only with a decision: the
model review of the senses and equivalents (`review.jsonl`, Claude Sonnet 5.5
through the Message Batches API) or the editors (`editor.jsonl`, which wins
and also holds the A1 starting list and the concepts CEFR-J lacks, with ids
from c09001). An example sentence comes from up to three Tatoeba
candidates judged by the example review (`examples.jsonl`); a filter of
vulgar words guards the entries without a decision. An entry without a
Tatoeba sentence gets one written by the model and judged by the same review
(`generate.py`, `generated.jsonl`). The English meanings of the concepts and the
English translations of the sentences come from the model as well
(`english.py`, `english-glosses.jsonl`, `english-sentences.jsonl`). A recording is the Wikimedia Commons file
name of the word: from the Wiktionary extract, or for Spanish, Italian and
Portuguese from the Lingua Libre listings that `fetch` stores (`audio.py`);
the engine turns the name into an address on Commons. The Portuguese course
teaches the European variety: IPA and recordings come from Portugal, plainly
Brazilian sentences never become candidates, and the Brazilian word of an entry
is a right answer (in the entry's `accept`, or in the `spellings` of
`data/lang/pt.json`, which the build writes). The Norwegian course teaches
Bokmål with the indefinite article, "ei" for a feminine noun and "en" beside it;
the Greek course uses the monotonic spelling; a Ukrainian entry has no article
and carries its stressed spelling (`stressed`). `alphabet.py` reads Greek and
Ukrainian words in Latin letters by the `romanization` of `data/lang/<code>.json`,
so an answer typed in them is recognised. Within a level, any ten entries
in a row hold at most three function words. These files and
`overrides.json` are committed, so a build repeats without the API and gives
the same files.

## Checks

| Level | What | How |
|---|---|---|
| structure | package, manifests, skills, courses | `ruff`, `mypy --strict`, `scripts/validate.py`, `vocabbot course check`, `claude plugin validate --profile directory --strict` |
| arithmetic | scheduler, queue, grading, gate, replay | `pytest` on Python 3.10 and 3.15; py-fsrs as the reference |
| behaviour | the skills in conversations | `scripts/session_test.py` with `claude -p` (paid, on approval); `--check` without a model |
| use | daily learning | the pilot, `docs/pilot.md` |
