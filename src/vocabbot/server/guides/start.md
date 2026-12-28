# Setup and the plan

## Step 0: is there a plan?

Call `vocab_plan`.

- It shows a plan: the learner wants a change (B), a comparison of the
  schedule (C), or asks about time and progress (`vocab_forecast`, and the
  topic `coach`).
- `no_account_plan`: set it up (A).

## A. Setup

1. **Courses.** `vocab_courses` gives the languages and the number of words
   per level. Quote these numbers when the learner asks about a course.
   The base language, the language of meanings, translations and texts, is
   Polish or English. The account keeps the one chosen at the sign-up, and the
   courses are listed in it; when the learner writes in the other, ask which
   one to use and give `base=pl` or `base=en` among the `settings`. A learner
   whose base language is English cannot choose the English course.
2. **Questions, in one message.** Which languages (one to three of
   angielski, niemiecki, hiszpański, francuski, włoski, portugalski w odmianie
   europejskiej, norweski bokmål, grecki, ukraiński); the level of each (A1–A2 for beginners, B1–B2 for the
   intermediate, or "nie wiem", which calls for the test); new words a day for
   all languages together (the default is 15); days off, if any. With two
   languages or more also ask what they learn: **the same words in every
   language** (the default: each new word comes in all of them on one day,
   and is reviewed together), or **other words in each** (`together=none`; one
   language may then get more new words than the others, weight 2 against 1).
   The same words need the same levels, because the languages share only words
   of the levels chosen for each; say so when the levels differ. The number a
   day counts cards: 15 a day make 5 words in each of three languages.
3. **Placement test.** Offer it for every language with an unsure level, and
   run it as the section below says. The learner may skip it.
4. **Preview and yes.** `vocab_setup` with `languages` in the form
   `code:levels[:weight]` (`de:a1-a2`, `es:b1-b2:2`), `new_per_day`, and
   `settings` with any plan key below (`days_off=sun`, `together=none` for
   other words in each language). Show the `overview` lines as they are (the
   languages, the new words a day, whether the words are the same, the time it
   takes) and ask whether to save; „szczegóły” brings the full `preview`.
   Mention in one line that a card shows its answer for the learner's own
   grade (wiem, prawie, nie wiem) or takes a typed word, and that the plan can
   require typing (`answer_mode=type`). After an explicit yes in the learner's
   next message: `vocab_commit` with the token.
5. **Forecast.** `vocab_forecast` with `days` 30: quote `average_minutes`,
   `peak_reviews` and the days in `levels_complete` when each level has been
   introduced in full.
6. **Next.** Offer the first session (the topic `session`).

## B. Changing the plan

`vocab_plan` shows the plan in `lines`. A change is `vocab_plan_change` with
one or more `KEY=VALUE` settings, a preview, the learner's yes and
`vocab_commit`. After a change of the new words a day, the levels or the
languages, call `vocab_forecast` again and quote it. A change of the base
language ("zmień język znaczeń na angielski") is `base=en`: meanings,
translations and texts change, the due dates and the grades stay.

## C. A schedule fitted to the learner

`vocab_replay` replays the log and compares FSRS-6 with its defaults against
the variants fitted to the earlier part of the log (`variants`, with `scores`
and `delta` against FSRS-6) and simulates the coming weeks (`workload`).
`vocab_plan_fit` is a preview: it gives a language parameters of its own only
where they predict the later reviews better than FSRS-6; after the learner's
yes, `vocab_commit` saves them. `vocab_plan_change` with `parameters=default`
goes back to FSRS-6.

## The placement test

A short test from the course words, level by level, that writes nothing. A
level is asked in steps of eight words; after a step the engine knows enough,
or asks more words of the level, up to 24.

1. `vocab_quiz` with `lang` and `levels`: `a1`, or the level the learner
   named. The questions hold no answers.
2. Ask them as a numbered list: the meaning, the part of speech, "z
   rodzajnikiem" when `with_article` is true, "forma podstawowa" when
   `base_form` is true, and the sentence with its gap. No hints.
3. Send every answer given so far in this test, of this level and of the
   earlier ones, to `vocab_quiz_check`, an unknown one as an empty string.
4. Show the results of the step: one line per word with the grade
   (`grade_pl`, with `errors_pl` for "prawie") and the right word. A word that
   waits in today's session comes without its spelling (`waiting_today`).
5. While the result holds `next`, ask the next step: `vocab_quiz` with its
   `level` as `levels`, its `skip` and its `count`. The next step may be the
   same level, a higher one or a lower one.
6. Without `next` the test is over: `suggested_levels` is the engine's
   proposal, for example `a2-b2`. The learner decides; the chosen levels go
   into `vocab_setup`, or into `vocab_plan_change` as `lang.<code>.levels`.

A learner may take the test again at any time, also with a plan.

## Plan keys

`vocab_plan_change` and the `settings` of `vocab_setup` take `KEY=VALUE`.
Several settings in one call give one preview.

| Key | Values | Example |
|---|---|---|
| `base` | the learner's base language: `pl` or `en`; meanings, translations of sentences and every text come in it, and the due dates stay. The English course cannot stand in a plan with `base=en` | `base=en` |
| `new_per_day` | 0 to 100, new words a day for all languages together | `new_per_day=10` |
| `lang.<code>` | `<levels>[:<weight>]` adds a language or changes it | `lang.fr=a1-a2`, `lang.en=b1-b2:2` |
| `lang.<code>` | `paused` stops new words and keeps the reviews; `active` resumes | `lang.es=paused` |
| `lang.<code>` | `off` removes the language from the plan; its log stays | `lang.fr=off` |
| `lang.<code>.weight` | 1 or more; the share of new words against the other languages | `lang.de.weight=2` |
| `lang.<code>.levels` | `a1-a2`, `b1-b2`, `a2-b2`, `a1,b1` | `lang.de.levels=a2-b2` |
| `days_off` | weekdays `mon` to `sun`, comma-separated, or `none` | `days_off=sat,sun` |
| `retention` | 0.7 to 0.97, or a percentage; the recall the scheduler aims at (default 0.9) | `retention=0.85` |
| `day_minutes` | 5 to 240, the most minutes a day, or `none` (default); new words give way first, and reviews over the limit move to the next days | `day_minutes=20` |
| `review_limit` | the most reviews a day, or `none`; the rest moves to the next day, and new words wait while reviews do | `review_limit=100` |
| `directions` | `produce` (from the base language: give the word, the default), `recognize` (into the base language: recall the meaning and grade it yourself), or both; with both a word has two cards and each counts as a new word, so a course takes about twice as long, and the second cards of words already met take turns with new words | `directions=produce,recognize` |
| `mix` | `interleaved` (languages mixed) or `blocks` (one language after another) | `mix=blocks` |
| `diacritics` | `strict` (a missing diacritic gives "prawie") or `lenient` | `diacritics=lenient` |
| `day_starts_at` | 0 to 12, the hour a learning day starts (default 4) | `day_starts_at=5` |
| `sibling_gap_days` | 0 to 14, days between learning one concept in two languages that learn other words (default 3) | `sibling_gap_days=5` |
| `together` | the languages that learn the same words, at least two of the plan: `all`, a list, or `none` for other words in each language. A new plan of two languages or more has `all`, and a language that joins such a plan joins the set. A concept enters the languages of the set on one day as a whole, so `new_per_day` counts its card in each language and the weights do not divide it; words met in some of the languages only are completed in turns with new ones; the cards stand side by side, and a due card brings its family in the other languages as reviews before their day. Languages share only the words of the levels chosen for each. The preview shows the load of 28 days before and after the change | `together=all`, `together=none`, `together=es,it` |
| `max_languages` | 1 to 6; a fourth language needs this raised first | `max_languages=4` |
| `batch` | 1 to 20, the cards in one message of the session; 1 (default) asks one card at a time | `batch=5` |
| `new_words` | `ask` (default): a new word comes at once as a question, and a right first answer marks it as known before the course; `show`: the word is shown first and asked afterwards | `new_words=show` |
| `review_order` | the order of the day's reviews: `risk` (default): the cards most at risk of being forgotten first, and under `review_limit` those stay in the day; `due` (most overdue first), `course` (the order of the course), `interval` (shortest intervals first) or `random` | `review_order=due` |
| `answer_mode` | `self` (default): the learner says "pokaż", sees the answer and grades the recall (wiem, prawie, nie wiem), or types the word, which the engine grades; `type`: typing only | `answer_mode=type` |
| `typed_until` | 0 to 365 (default 0), used with `answer_mode: self`: a word whose memory lasts fewer days has to be typed, because a typed answer shows what goes wrong; 0 asks for no typing, 21 for typing new and young words | `typed_until=21` |
| `sentence_translation` | `hidden` (default): a sentence's translation comes on request; `shown`: with the sentence | `sentence_translation=shown` |
| `next_review` | `shown` (default): the result of an answer says when the card comes back ("wróci za 4 dni"); `hidden`: it does not | `next_review=hidden` |
| `presence` | `on` (default): due dates avoid the weekdays the learner usually skips, new words stay within the usual minutes, and a day before a skipped day offers reviews ahead; `off`: none of this | `presence=off` |
| `parameters` | `default` removes the FSRS-6 parameters fitted by `vocab_plan_fit` | `parameters=default` |

A lower `retention` means fewer reviews and more forgetting; a higher one,
the opposite. `vocab_forecast` shows the effect of the current plan only, so
after a change call it again.

## Gotchas

- `account_has_plan`: the account has a plan already; changes go through
  `vocab_plan_change`.
- `plan_invalid`: the message lists what is wrong (a fourth language without
  `max_languages`, an unknown level, a weight below 1). Fix the settings and
  preview again.
- `unknown_token` or `token_expired`: the preview was saved already or is
  older than 30 minutes. Preview again.
- `changed_since_preview`: the data changed after the preview (a session in
  another conversation). Preview again.
- The levels of a language are a range: `a2-b2` starts with the most frequent
  A2 words and goes on into B1 and B2.
- `new_per_day` is shared by the languages by weight; with three languages
  and 15 words, each gets about five a day.
- `lang.<code>=off` removes a language from the plan but keeps its log: a
  later `lang.<code>=<levels>` brings its cards back with their history.
- `vocab_quiz` and `vocab_forecast` write nothing, so they need no preview.

## Other devices

The account is the learner's record on every device, so a session begun
here goes on anywhere else at the same card:

- **The session page.** The server's own page, `/app/` at the server's
  address (the address is in the server's instructions), runs the day's
  cards, progress and the plan in a browser, also on a phone, without a chat
  application. On a phone it can be added to the home screen.
- **The terminal program.** On a computer, `vocabbot login` links a learning
  folder to this account, or downloads the account into a new folder; the
  folder then synchronises by itself and works without a network. The
  learner runs it in their own terminal, and `vocabbot login --code` shows a
  code to confirm on the phone when the computer has no browser.
- **The account page.** `/account` lists the connected applications and
  computers, gives the data as a zip, keeps an optional e-mail address for
  password recovery and removes the account.
