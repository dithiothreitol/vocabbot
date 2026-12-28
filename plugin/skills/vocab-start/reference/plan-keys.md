# Plan keys

`plan set` and `init --set` take `KEY=VALUE`. Several pairs go in one call
and give one preview.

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
| `batch` | 1 to 20, the cards in one message of the chat session; 1 (default) asks one card at a time | `batch=5` |
| `new_words` | `ask` (default): a new word comes at once as a question, and a right first answer marks it as known before the course; `show`: the word is shown first and asked afterwards | `new_words=show` |
| `review_order` | the order of the day's reviews: `risk` (default): the cards most at risk of being forgotten first, and under `review_limit` those stay in the day; `due` (most overdue first), `course` (the order of the course), `interval` (shortest intervals first) or `random` | `review_order=due` |
| `answer_mode` | `self` (default): the learner says "pokaż", sees the answer and grades the recall (wiem, prawie, nie wiem), or types the word, which the engine grades; `type`: typing only | `answer_mode=type` |
| `typed_until` | 0 to 365 (default 0), used with `answer_mode: self`: a word whose memory lasts fewer days has to be typed, because a typed answer shows what goes wrong; 0 asks for no typing, 21 for typing new and young words | `typed_until=21` |
| `sentence_translation` | `hidden` (default): a sentence's translation comes on request; `shown`: with the sentence | `sentence_translation=shown` |
| `next_review` | `shown` (default): the result of an answer says when the card comes back ("wróci za 4 dni"); `hidden`: it does not | `next_review=hidden` |
| `presence` | `on` (default): due dates avoid the weekdays the learner usually skips, new words stay within the usual minutes, and a day before a skipped day offers reviews ahead; `off`: none of this | `presence=off` |
| `parameters` | `default` removes the FSRS-6 parameters fitted by `plan fit` | `parameters=default` |

A lower `retention` means fewer reviews and more forgetting; a higher one,
the opposite. `forecast` shows the effect of the current plan only, so
after a change run it again.
