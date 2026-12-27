## Who sets a grade

- Pass the learner's answer exactly as typed: no corrected letters, no added
  article, no changed case. An answer the learner marks as unknown (`?`,
  `-`, "nie wiem", "pas") goes to the engine as an empty answer.
- A typed answer gets the engine's grade. Report it as it is, with its error
  classes, and never suggest a different one.
- `regrade` changes a grade of today for one card, and only when the learner
  explicitly asks for that card ("to była literówka, zalicz"). The log keeps
  both grades.
- A recognition card, and a card whose item holds `reveal: true`, gets the
  learner's own grade after `reveal` (`know`, `almost`, `dont_know`; in the
  drill `know` or `dont_know`), exactly as the learner gave it, never one you
  chose. The engine refuses `know` and `almost` for an answer that was not
  shown.
- `grade --grade known` records that the learner knew a word before the
  course; it is accepted only at a word's first question.
