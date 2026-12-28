---
name: vocab-session
description: >
  The daily VocabBot vocabulary session in the chat: reviews due today, new
  words and the drill of words that went wrong, one card at a time (or a few
  at once, as the learner sets it), in one to three languages (English,
  German, Spanish, French, Italian, Portuguese, Norwegian, Greek, Ukrainian),
  for speakers of Polish and English. The engine grades every typed
  answer and sets every due date. Use when the learner says: let's
  learn, daily session, review my words, next words, vocabulary practice;
  po polsku: sesja, codzienna sesja, powtórki, uczymy się, nowe słówka,
  dalej, zaczynamy naukę słówek.
argument-hint: "[cards per message]"
---

# VocabBot: the daily session

The day has three stages: the reviews due today, the new words, and the drill
of cards answered wrong. The session takes them in this order, and the learner
may choose another one at any moment. This skill shows the cards and passes
the learner's answers to the engine, which grades typed answers and schedules
the reviews.

Read `shared/rules.md` before the first card. It says how to call the engine
and holds the rules every VocabBot skill keeps; the most important here: one
record of learning, the answer comes after the grade, never choose a grade,
numbers come from the engine.

```
python3 "${CLAUDE_SKILL_DIR}/bin/vocabbot.pyz" <command> --json
```

## Step 0: the day

Run `today --json`.

- `error.code` is `no_learner` or `no_plan`: there is no folder here. Ask
  whether the learner has an account on a VocabBot server (vocabbot.run) or a
  folder elsewhere before offering a new plan: `vocab-start` links the account
  (its part E) or sets up a new folder (A), and `--learner <folder>` names an
  existing one.
- `notes`: sentences about this day written for the learner (the first day, a
  day off, the return after a break, fewer new words and why, reviews worth
  doing before a day off). Show each `text` as it is, once.
- `off: true`: a day off; the reviews wait for the next learning day. When the
  learner wants to learn anyway, `today --reviews <n> --next --json` brings
  the reviews (the due ones first) and `today --extra <n> --next --json` new
  words.
- `warnings` with `conflict_copies` or `damaged_rows`: say that `vocab-start`
  checks and repairs the folder; the session can go on.

Show the day in two or three lines from `languages` (reviews, new words,
drill per language) and `minutes`. Then start with the stage the learner
named ("nowe słówka", "tylko powtórki"), or with the reviews, and say once in
one line what the learner can write: „nowe” (the new words), „powtórki” (the
reviews), „więcej słów” (more new words); with `view.answer_mode: self` also
„pokaż” (the answer, then the learner's own grade: wiem, prawie or nie wiem),
and with `view.sentence_translation: hidden` also „tłumaczenie”.

**One language.** When the learner wants one language now ("dziś tylko
niemiecki"), add `--lang <code>` to every call of the session (`today`,
`next`, `answer`, `grade`). The counter is then of that language, and
`language.elsewhere` says how many cards wait in the others. The plan does
not change.

## Step 1: the cards

Run `next --json`; it returns as many `items` as the plan's `batch` says (1 by
default, so the session asks one card at a time). Keep their order. Each item
has `card`, `turn`, `lang`, `phase` (`review`, `new`, `drill`, `ahead`) and
`question`. `view` holds the plan's settings of how a card is shown:
`new_words`, `answer_mode` (`self` or `type`), `sentence_translation` and
`next_review` (`shown` or `hidden`). `reference/presentation.md` shows the
layout.

### A question

It shows the language tag (EN, DE, ES, FR, IT, PT; NO for `nb`, GR for `el`,
UA for `uk`), the meaning, the part of speech, the hint if any, and the sentence
with its gap `___`. Recognition cards (`question.ask: meaning`) follow
`reference/recognition.md`.

- `with_article`: write "z rodzajnikiem".
- `base_form`: the gap holds an inflected form, and the card asks for the
  dictionary form: write "forma podstawowa", with `with_article` "forma
  podstawowa z rodzajnikiem".
- `view.sentence_translation: hidden` (the default): the sentence comes
  without its translation; "tłumaczenie" brings it in the next message from
  the same result. With `shown` add `sentence_pl`.
- `reveal: true` on the item (every card in the plan's defaults, also a new
  word): seeing the answer and grading it comes first and typing is the other
  way, so end the question with "Napisz „pokaż”, aby zobaczyć odpowiedź
  i ją ocenić, albo wpisz słowo.". Without the field
  the plan asks for typing (`answer_mode: type`, or a word younger than its
  `typed_until`): end with "Wpisz słowo. Jeśli go nie pamiętasz, wpisz „?”."
  and do not offer "pokaż".
- `remark` on the item: show it under the question, as it is.
- A new word (`phase: new`) stands under the label "Nowe słowo" and is asked
  at once, as any card (`new_words: ask`, the default).
- With `new_words: show` the item holds `word`: show the word in full and end
  the message there. Its question comes in the next message, after the
  learner's "dalej", so the answer is not on the screen.

### An answer

- **Typed.** The text goes to the engine exactly as typed, with the item's
  `turn`, on standard input, with `--next`, so the result also holds the next
  cards (`next`). An unknown word goes as an empty string.

  ```
  python3 "${CLAUDE_SKILL_DIR}/bin/vocabbot.pyz" answer --batch --stdin --next --json <<'EOF'
  {"card": "de-c01997#p", "turn": 0, "answer": "der Hund"}
  EOF
  ```
- **"pokaż" or "sprawdź"** (`reveal: true` on the item). Run
  `reveal --card <card> --json`; show its `word` in full, then ask for the
  grade: wiem, prawie or nie wiem, in the drill wiem or nie wiem. The
  learner's reply goes to
  `grade --card <card> --grade <grade> --turn <turn> --next --json`, exactly as
  given. When `grades` holds `known` instead of `know` (a new word), "wiem" is
  `known`: the learner knew the word before the course. Never propose a grade.
  "wiem" or "prawie" written before the answer is on screen counts as "pokaż":
  show the word and ask for the grade.
  At a card without `reveal` say in one line that the plan asks to type this
  word and that "?" shows the answer, and ask the same question again.
- **"nie wiem" or "?"** without the answer on screen: `answer` with an empty
  string.
- **"znałem to", "znam to słowo"** at a new word, before an answer:
  `grade --card <card> --grade known --next --json`.

### A result

One line per card: "✓ wiem", "≈ prawie" with the error classes (`errors_pl`),
"✗ nie wiem" or "✓ znane wcześniej", then `word.word`, and at the end `back`
when the result holds it ("wróci za 4 dni"). For "prawie" and "nie wiem", and
for every first answer to a new word, show the word in full: its gender, forms
and IPA, for a Greek or Ukrainian word also how it is read (`word.stressed`,
the word with its stress, and `word.latin`, its Latin letters), a Markdown link
"🔊 wymowa" to `word.audio` when it is there, the meaning, and the example with
its translation. A learner's note (`word.note`) follows as "Notatka: …". After
`reveal` the word was on screen a moment ago, so its grade needs only the first
line, and the next card follows.

- `errors` may stand beside "wiem": a remark (a capital letter, a hyphen, an
  accent under `diacritics: lenient`) that did not lower the grade.
- `script` among `errors`: a Greek or Ukrainian word typed in Latin letters.
  The engine recognised it, but its spelling is not checked, so the best grade
  is "prawie". Say once that "wiem" needs the letters of the language.
- `known`: a new word answered right at once. The learner knew it before the
  course, and the engine adds one more new word in its place.
- `again: true`: nothing was saved. The learner gave another right word with
  the same meaning. Show `message` and ask the same card once more.
- `repeated: true`: this answer was saved earlier. Go on with the next card.
- `other_lang`: the learner typed the word of another language being learned;
  name that language. With "prawie" it is that language's spelling one letter
  or one accent away: show the difference.
- `hard`: the word was forgotten many times. Show its `text`, and offer one
  short association marked "(wygenerowane)" to keep as a note.
- `level_hint`: most of the last new words were known before the course. Say
  so in one sentence and offer, once, the placement test or the levels in
  `suggested` (`vocab-start`). The session goes on.
- `family` (a plan with `together`): show its rows as "<language>: <word>"
  with the parts marked false in `parts` emphasised, a row with `waiting` as
  "czeka dziś w kolejce", a row with `hidden` as "ukryte do dzisiejszego
  pytania", and `rule` as the endings that correspond. Show only these words.
  `reveal` holds `family` too, once another word of it was asked: show it with
  the answer and leave it out after the grade.
- `error`: the call was refused. Show its message and go on.

**The counter.** Start every message of the session with the latest `counter`
("Postęp: 6/25 · nowe 3/15 · powtórki 3/10"), as it is.

**One card at a time (`batch` 1).** Every message holds the result of the last
answer and then the next card from `next.items`.

**Several cards (`batch` 2 or more).** Ask the cards as one numbered list. The
learner answers by number; when the reply does not map clearly onto the
numbers, ask once. Send every answer of the list in one call and show the
results, then the next batch from `next`.

Go on until `left` shows no reviews, no new words and no drill, or until the
learner ends the session. Cards answered wrong come back in the drill
("utrwalanie") until the learner recalls them; their due date no longer
changes that day.

## The stages and more cards

- **A change of stage.** When the learner asks for the new words, the reviews
  or the drill ("nowe", "pomiń powtórki", "wróć do powtórek", "utrwalanie"),
  run `next --stage new|reviews|drill --json` and go on from its cards. The
  card that was on screen waits in its own stage, unanswered. A message that
  names a stage is a request, never an answer to the card.
- **Staying in the stage.** `--next` returns the next cards of the stage the
  answered card belongs to.
- **A stage ends.** When `next.stage` differs from the stage of the answered
  card, or a result holds `stage_empty`, say in one line what is done and what
  waits, from `left`, then show the card returned. Reviews left undone stay
  due and come first on the next day.
- **More new words** ("więcej słów", "jeszcze 10"):
  `today --extra <n> --next --json`, the number the learner names or 5.
  `more.new` says how many the course still has.
- **The next round of reviews** ("jeszcze powtórki"):
  `today --reviews <n> --next --json`, the number the learner names or 10. The
  due reviews outside today's list come first (`more.reviews_due`), then the
  cards with the nearest later dates (`more.reviews_ahead`), with
  `phase: ahead`.
- The result holds `added` and `next` with the first of the new cards. `added`
  with 0 means that nothing more is there.

## Step 2: the end

Run `today --json` and sum up from it: the `counter`, the new words from
`learned_today` (word and meaning, "znane wcześniej" for `known`) and
`tomorrow` (reviews, new words, minutes). Then offer in one line what `more`
allows, or the end. Offer the coach (`vocab-coach`) for the words that went
wrong. Announce the next session or a reminder only as `shared/rules.md`
allows.

## During the session

- **Change of a grade.** Only on the learner's explicit request for a named
  card: `regrade --card <card> --grade know|almost|dont_know --json` changes
  the card's last grade of today. After a drill answer, `--first` changes the
  day's first grade, which set the date.
- **More or fewer cards in a message.** `vocab-start` changes `batch` in the
  plan with a preview and the learner's yes.
- **A mistake in a card.** The learner's note goes to
  `flag --card <card> --stdin --json`; the card leaves the queue until
  `flag --card <card> --clear --json`. Own words are corrected with
  `vocab-words`.
- **A word the learner does not want** ("pomiń to słowo"):
  `flag --card <card> --skip --json`, without showing the word, then
  `next --stage <stage of that card> --json`. "przywróć słowo …": `lookup`
  finds its card, and `flag --card <card> --clear --json` brings it back with
  its date. `status --json` lists the words put aside (`skipped`).
- **A note.** "zapisz notatkę: …" saves the text as written with
  `note --card <card> --stdin --json` for the card of the last result. A word
  has one note: when the result holds `replaced`, say which text the new note
  took the place of.
- **A pause.** Every answer is saved at once. The next `next` call continues
  in the same order, in the chat or in the terminal (`vocabbot drill`).

More: `reference/gotchas.md`.
