# The daily session

The day has three stages: the reviews due today, the new words, and the drill
of cards answered wrong. The session takes them in this order, and the learner
may choose another one at any moment. Show the cards and pass the learner's
answers to the engine, which grades typed answers and schedules the reviews.

## Step 0: the day

Call `vocab_today`.

- `error.code` is `no_account_plan`: offer the setup (`vocab_guide` with the
  topic `start`).
- `notes`: sentences about this day written for the learner (the first day, a
  day off, the return after a break, fewer new words and why, reviews worth
  doing before a day off). Show each `text` as it is, once.
- `off: true`: a day off; the reviews wait for the next learning day. When the
  learner wants to learn anyway, `vocab_add_today` brings the cards:
  `reviews` for the reviews (the due ones first), `count` for new words.

Show the day in two or three lines from `languages` (reviews, new words,
drill per language) and `minutes`. Then start with the stage the learner
named ("nowe słówka", "tylko powtórki"), or with the reviews, and say once in
one line what the learner can write: „nowe” (the new words), „powtórki” (the
reviews), „więcej słów” (more new words); with `view.answer_mode: self` also
„pokaż” (the answer, then the learner's own grade: wiem, prawie or nie wiem),
and with `view.sentence_translation: hidden` also „tłumaczenie”.

**One language.** When the learner wants one language now ("dziś tylko
niemiecki"), give `lang` with every call of the session: `vocab_today`,
`vocab_next`, `vocab_answer`, `vocab_grade` and `vocab_add_today`. The counter
is then of that language, and `language.elsewhere` says how many cards wait in
the others. The plan does not change.

## Step 1: the cards

Call `vocab_next` without `count`; it returns as many `items` as the plan's
`batch` says (1 by default, so the session asks one card at a time). Keep
their order. Each item has `card`, `turn`, `lang`, `phase` (`review`, `new`,
`drill`, `ahead`) and `question`. `view` holds the plan's settings of how a
card is shown: `new_words`, `answer_mode` (`self` or `type`),
`sentence_translation` and `next_review` (`shown` or `hidden`).

### A question

It shows the language tag (EN, DE, ES, FR, IT, PT; NO for `nb`, GR for `el`,
UA for `uk`), the meaning, the part of speech, the hint if any, and the sentence
with its gap `___`.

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

- **Typed.** `vocab_answer` with the text exactly as typed, the item's `turn`
  and `then_next: true`, so the result also holds the next cards (`next`). An
  unknown word goes as an empty string.
- **"pokaż" or "sprawdź"** (`reveal: true` on the item). `vocab_reveal` with the
  card; show its `word` in full, then ask for the grade: wiem, prawie or nie
  wiem, in the drill wiem or nie wiem. The learner's reply goes to
  `vocab_grade` with `turn` and `then_next: true`, exactly as given. When
  `grades` holds `known` instead of `know` (a new word), "wiem" is `known`:
  the learner knew the word before the course. Never propose a grade.
  "wiem" or "prawie" written before the answer is on screen counts as "pokaż":
  show the word and ask for the grade.
  At a card without `reveal` say in one line that the plan asks to type this
  word and that "?" shows the answer, and ask the same question again.
- **"nie wiem" or "?"** without the answer on screen: `vocab_answer` with an
  empty string.
- **"znałem to", "znam to słowo"** at a new word, before an answer:
  `vocab_grade` with `known`.

### A result

One line per card: "✓ wiem", "≈ prawie" with the error classes (`errors_pl`),
"✗ nie wiem" or "✓ znane wcześniej", then `word.word`, and at the end `back`
when the result holds it ("wróci za 4 dni"). For "prawie" and "nie wiem", and
for every first answer to a new word, show the word in full: its gender, forms
and IPA, for a Greek or Ukrainian word also how it is read (`word.stressed`,
the word with its stress, and `word.latin`, its Latin letters), a Markdown link
"🔊 wymowa" to `word.audio` when it is there, the meaning, and the example with
its translation. A learner's note (`word.note`) follows as "Notatka: …". After
`vocab_reveal` the word was on screen a moment ago, so its grade needs only the
first line, and the next card follows.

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
  `suggested` (the topic `start`). The session goes on.
- `family` (a plan with `together`): show its rows as "<language>: <word>"
  with the parts marked false in `parts` emphasised, a row with `waiting` as
  "czeka dziś w kolejce", a row with `hidden` as "ukryte do dzisiejszego
  pytania", and `rule` as the endings that correspond. Show only these words.
  `vocab_reveal` holds `family` too, once another word of it was asked: show it with
  the answer and leave it out after the grade.
- `error`: the call was refused. Show its message and go on.

**The counter.** Start every message of the session with the latest `counter`
("Postęp: 6/25 · nowe 3/15 · powtórki 3/10"), as it is. A result with `next`
holds it there.

**One card at a time (`batch` 1).** Every message holds the result of the last
answer and then the next card from `next.items`.

**Several cards (`batch` 2 or more).** Ask the cards as one numbered list. The
learner answers by number; when the reply does not map clearly onto the
numbers, ask once. Send every answer in one `vocab_answer` call and show the
results, then the next batch from `next`.

Go on until `left` shows no reviews, no new words and no drill, or until the
learner ends the session. Cards answered wrong come back in the drill
("utrwalanie") until the learner recalls them; their due date no longer
changes that day.

## The stages and more cards

- **A change of stage.** When the learner asks for the new words, the reviews
  or the drill ("nowe", "pomiń powtórki", "wróć do powtórek", "utrwalanie"),
  call `vocab_next` with `stage` and go on from its cards. The card that was
  on screen waits in its own stage, unanswered. A message that names a stage
  is a request, never an answer to the card.
- **Staying in the stage.** `then_next` returns the next cards of the stage
  the answered card belongs to.
- **A stage ends.** When `next.stage` differs from the stage of the answered
  card, or a result holds `stage_empty`, say in one line what is done and what
  waits, from `left`, then show the card returned. Reviews left undone stay
  due and come first on the next day.
- **More new words** ("więcej słów", "jeszcze 10"): `vocab_add_today` with
  `count`, the number the learner names or 5. `more.new` says how many the
  course still has.
- **The next round of reviews** ("jeszcze powtórki"): `vocab_add_today` with
  `reviews`, the number the learner names or 10. The due reviews outside
  today's list come first (`more.reviews_due`), then the cards with the
  nearest later dates (`more.reviews_ahead`), with `phase: ahead`.
- The result holds `added` and `next` with the first of the new cards. `added`
  with 0 means that nothing more is there.

## Step 2: the end

Call `vocab_today` and sum up from it: the `counter`, the new words from
`learned_today` (word and meaning, "znane wcześniej" for `known`) and
`tomorrow` (reviews, new words, minutes). Then offer in one line what `more`
allows, or the end. Offer the coach (the topic `coach`) for the words that
went wrong.

## How the cards look

The examples use invented cards and the plan's defaults; the real ones come
from `vocab_next`.

A new word (a card without `reveal` ends with "Wpisz słowo. Jeśli go nie
pamiętasz, wpisz „?”." and never offers "pokaż"):

```
Postęp: 6/25 · nowe 3/15 · powtórki 3/10

Nowe słowo · DE · pies (rzeczownik, z rodzajnikiem)
___ ist das treueste aller Tiere.

Napisz „pokaż”, aby zobaczyć odpowiedź i ją ocenić, albo wpisz słowo.
```

Its result, the first contact with the word, and the next card:

```
Postęp: 7/25 · nowe 4/15 · powtórki 3/10 · do utrwalenia 1

✗ nie wiem · der Hund (r.m., l.mn. die Hunde) /hʊnt/ [🔊
wymowa](https://upload.wikimedia.org/…) = pies · wróci dziś w utrwalaniu Der
Hund ist das treueste aller Tiere. · Pies jest najwierniejszy z wszystkich
zwierząt.

ES · dom (rzeczownik, forma podstawowa z rodzajnikiem)
Vivimos en una ___ grande.

Napisz „pokaż”, aby zobaczyć odpowiedź i ją ocenić, albo wpisz słowo.
```

"pokaż" instead of an answer, at a card with `reveal: true`:

```
der Hund (r.m., l.mn. die Hunde) /hʊnt/ [🔊 wymowa](https://upload.wikimedia.org/…) = pies
Der Hund ist das treueste aller Tiere. · Pies jest najwierniejszy z wszystkich zwierząt.
Notatka: Hund brzmi jak angielskie hound.

Jaka ocena: wiem, prawie czy nie wiem?
```

A right answer, and a stage that ends:

```
Postęp: 15/27 · nowe 15/15 · powtórki 0/12

✓ wiem · la mesa · wróci za 4 dni
Nowe słowa na dziś są zrobione. Czekają powtórki: 12.

DE · pies (rzeczownik, z rodzajnikiem)
___ ist das treueste aller Tiere.

Napisz „pokaż”, aby zobaczyć odpowiedź i ją ocenić, albo wpisz słowo.
```

The end of the day:

```
Dzisiejsza lista jest zrobiona. Jutro: 23 powtórki i 15 nowych słów, około 12 minut.
Możesz wziąć kolejne nowe słowa („więcej słów”), następną turę powtórek („jeszcze powtórki”) albo zakończyć.
```

Several cards as a numbered list:

```
1. DE · pies (rzeczownik, z rodzajnikiem)
   ___ ist das treueste aller Tiere.
2. ES · stół (rzeczownik, z rodzajnikiem)
   ___ es de madera.

Odpowiedz numerami, np. „1. …”. Gdy nie pamiętasz, wpisz „?”.
```

## Recognition cards

A plan with `directions` set to `produce,recognize` also has recognition cards
(`<id>#r`, `question.ask: meaning`): the foreign word is shown and the learner
recalls its meaning. Show `question.word` and `question.sentence` and ask what
the word means. After the attempt, or "pokaż", call `vocab_reveal`, show the
meaning, the forms and the example, and ask for the learner's grade, which
goes to `vocab_grade`. In a list with both kinds send the typed answers first.
Each card counts as a new word of its day; the second cards of words already
met take turns with new words.

## During the session

- **Change of a grade.** Only on the learner's explicit request for a named
  card: `vocab_regrade` changes the card's last grade of today. After a drill
  answer, `first: true` changes the day's first grade, which set the date.
- **A mistake in a card.** The learner's note goes to `vocab_flag`; the card
  leaves the queue until `vocab_flag` with `clear: true`. Ask in the same
  message whether the author of the courses may read it (the entry and the
  description, without the account); after a yes add `send: true`.
- **A word the learner does not want** ("pomiń to słowo"): `vocab_flag` with
  `skip: true`, without showing the word, then `vocab_next` with the stage of
  that card. "przywróć słowo …": `vocab_lookup` finds its card, and
  `clear: true` brings it back with its date. `vocab_status` lists the words
  put aside (`skipped`).
- **A note.** "zapisz notatkę: …" saves the text as written with `vocab_note`
  for the card of the last result. A word has one note: when the result holds
  `replaced`, say which text the new note took the place of.
- **A pause.** Every answer is saved at once. The next `vocab_next` continues
  in the same order, in this conversation or in a new one.

## Gotchas

- `vocab_next` returns the same cards again until answers come in; calling it
  twice skips nothing. After a lost result repeat the same call with the same
  `turn`: the engine saves an answer once.
- `reveal_first`: "wiem" and "prawie" need the answer on screen. Call
  `vocab_reveal`, show the word and ask for the grade.
- `not_in_today` and `not_due`: the card is not in today's session. More cards
  join only through `vocab_add_today`.
- `known_only_first`: "znane wcześniej" works only at a word's first question.
- `drill_two_grades`: a drill answer is graded `know` or `dont_know`.
- `type_young`: the plan's `typed_until` asks to type a word this young; an
  empty answer shows it. `reveal_production`: the plan's `answer_mode` is `type`, so every
  production card is typed.
- The words "nie wiem" typed as an answer would be graded as a wrong word, so
  send an empty string.
- `next_due` in a result is the date itself; `back` says the same in words.
- The order of the reviews is the plan's `review_order`; a change goes through
  `vocab_plan_change` (the topic `start`).
