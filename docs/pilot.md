# Pilot protocol

**English** · [Polski](pilot.pl.md)

The pilot is the last condition of version 1.0 (section 1 of the plan,
condition 7): two weeks of daily learning in two or three languages, in the
chat and in the terminal, end without an open blocking defect. The pilot runs
on version 1.0.0-rc.4.

## Before the first session

- **VocabBot 1.0.0-rc.4** installed as a plugin in Claude Code (and in Codex
  CLI, if the pilot covers Codex) and as the `vocabbot` program
  (`uv tool install vocabbot`, from PyPI). `vocabbot --version` shows it.
- **A learning folder outside the repository**, best in a synced folder such
  as `OneDrive/VocabBot`. A learner's folder never enters the repository.
- **Python 3.10 or later** on the PATH; `python --version` answers.
- **This file and a notes file** side by side, following the template below.

## Scenarios

| # | Scenario | Request or command | What to check |
|---|---|---|---|
| 1 | Setup with a test | "skonfiguruj VocabBota", a test for one language | the test shows questions without answers; one yes creates the plan; the forecast comes from the engine |
| 2 | Session in the chat | "sesja" on three days | one card at a time (the plan's `batch`, 1 by default); a new word asked at once and shown in full after its first answer; no answer before its grade; the drill at the end; the counter in every message; the recording link beside the IPA plays the word; in Claude and ChatGPT the card with its play button; the new words of the day in the summary; "nowe" and "powtórki" change the stage, "więcej słów" and "jeszcze powtórki" add cards to the day; "pokaż" shows the answer for your own grade and "tłumaczenie" a sentence's translation; "nie chcę tego słowa" and "zapisz notatkę: …" |
| 3 | Session in the terminal | `vocabbot drill` on three days | typing ä, ß, ñ, é, ç; a right answer saved at once; the marked difference after a mistake; the grade keys; `/cofnij`, `/znam`, `/koniec`; `/nowe`, `/powtorki`, `/wiecej` and the choice after the day's list; colours and symbols in your terminal |
| 4 | Switching during a day | start in the chat, finish in the terminal | the same order, no card twice |
| 5 | A word known before the course | "to słowo znałem" | "znane wcześniej" only at the first showing; the daily limit unchanged; after most of ten new words known, one offer of a higher level or the placement test |
| 6 | A changed grade | "to była literówka, zalicz" | only that card changes; the row is marked in the log |
| 7 | Own words | a text or a photo of a page | a preview split into own, moved and left-out words; written after the yes; "popraw moje słowo …" keeps the reviews |
| 8 | A mistake in an entry | "to tłumaczenie jest złe" | the card leaves the queue until the report is withdrawn; "Zgłoś błąd" on the session page sends the description, and `vocabbot-server reports` shows it without the login |
| 9 | A plan change | "mniej nowych słów", "dodaj trzeci język" | a preview, the yes, a new forecast |
| 10 | The coach | "przegląd tygodnia", "ciągle mylę …" | numbers match `vocabbot status`; the model's content is marked as generated |
| 11 | A day off and a backlog | a day without learning, then a session | the reviews come on the next day; after a longer break they come in parts, without new words; the forecast follows |
| 12 | Two computers | the same folder on a second computer (`vocabbot use`) | one shared state; `vocabbot doctor` finds conflict copies and joins them after a yes |
| 13 | A schedule fitted to you | after two weeks: `vocabbot status`, `vocabbot replay`, `vocabbot plan fit` | the presence profile matches your week; the day before a skipped day offers reviews ahead; `plan fit` saves parameters only with a better score than FSRS-6 |
| 14 | The account on a computer | `vocabbot login` with an existing folder, then `vocabbot login --code` on a second computer | the preview counts the answers on both sides; nothing changes before the yes; the second computer downloads the account; `status` shows the last synchronisation and 0 rows waiting |
| 15 | The phone in a browser | the server's `/app/` on your phone, added to the home screen | the day's cards, "Pokaż" with the grade tiles, recordings, notes, progress and the plan; the session goes on in the terminal at the same card |
| 16 | Without a network | answers in the terminal with the network off, then on | the answers wait in the folder; the next command sends them; the account page lists the computer with its last use |
| 17 | Word families | at least 14 days with other words in each language (`together=none`), then `together=all` for two or three languages for at least 14 days, with the same languages and the same number of new words | the preview shows the forecast before and after the change; a concept enters the set's languages on the same day; the cards of a family stand side by side; a result shows the family table without the words of cards still waiting today; `status` gives `families` and `mixups_30` |

## Measures

| Measure | Target | How |
|---|---|---|
| Answers shown before their grade | 0 | watching every card in the chat |
| Grades not from the engine | 0 | `vocabbot status` (share of changed grades) and own changes |
| Changes without a yes | 0 | every line of `log/decisions.md` matches a yes |
| Wrong entries | recorded | `flag` reports with a note; the Stage 2 targets are at most 3% for A1–A2 and 5% for B1–B2 |
| Minutes a day | recorded | compared with `vocabbot forecast` |
| Recall over 30 days | close to 90% | `vocabbot status` after two weeks |
| Word families (scenario 17) | a comparison of both periods | language mix-ups per 100 typed answers, the recall of each language over 30 days, reviews and minutes a day, the recall of the first and of the following cards of a block (`status`, `families`) and the error of FSRS-6 for cards with an equivalent (`vocabbot replay`, the groups `sibling` and `alone`) |

## Defects

**Blocking:** an answer shown before its grade, a grade or a due date not from
the engine, a write without a yes, a lost or damaged log, a crash that stops
a session. Each is reproduced on synthetic data and gets a test and a fix
before version 1.0.

**Not blocking:** wording, the order of information, a wrong entry for a
single word, slowness. Each is recorded and fixed when the fix is cheap;
wrong entries go back to the course pipeline.

## Notes template

Notes describe what happened in your own words and hold no personal data.

```
Scenario: 2 · session in the chat
Date: <day> · Host: Claude Code <version> · Model: <model>
What I asked for:
What happened:
What I expected:
Blocking: yes / no
Card or entry (the id from the result):
```

## End of the pilot

The pilot ends after two weeks of learning, when every scenario has been run
(a scenario that does not fit gets a note), no blocking defect is open and
the measures are recorded. The notes start the work on version 1.0.
