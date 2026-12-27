# The placement test

A short test from the course words, level by level, that writes nothing. A
level is asked in steps of eight words; after a step the engine knows enough,
or asks more words of the level, up to 24.

1. `quiz --lang <code> --levels a1 --json` gives eight questions, words spread
   from the most to the least frequent of the level. Start with A1, or with
   the level the learner named. The questions hold no answers.
2. Ask them as a numbered list: the Polish meaning, the part of speech, "z
   rodzajnikiem" when `with_article` is true, "forma podstawowa" when
   `base_form` is true, and the sentence with its gap. No hints.
3. Send every answer given so far in this test, of this level and of the
   earlier ones, on standard input, an unknown one as an empty string:

   ```
   python3 "${CLAUDE_SKILL_DIR}/bin/vocabbot.pyz" quiz --check --stdin --json <<'EOF'
   {"card": "de-c07513#p", "answer": "das Wasser"}
   {"card": "de-c07160#p", "answer": ""}
   EOF
   ```

4. Show the results of the step: one line per word with the grade
   (`grade_pl`, with `errors_pl` for "prawie") and the right word. A word that
   waits in today's session comes without its spelling (`waiting_today`).
5. While the result holds `next`, ask the next step:
   `quiz --lang <code> --levels <level> --skip <skip> --count <count> --json`
   with the values of `next`. It may be the same level, a higher one or a
   lower one.
6. Without `next` the test is over: `suggested_levels` is the engine's
   proposal, for example `a2-b2`. The learner decides; the chosen levels go
   into `init --lang <code>:<levels>`, or for an existing plan into
   `plan set lang.<code>.levels=<levels>`.

A learner may take the test again at any time, also with a plan.
