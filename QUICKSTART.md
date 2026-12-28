# Quick start

**English** · [Polski](QUICKSTART.pl.md)

## 1. Install

**Claude Code** (terminal, IDE, the Code tab of the desktop app):

```
/plugin install vocabbot --marketplace dithiothreitol/vocabbot
```

**Codex CLI**:

```
codex plugin marketplace add dithiothreitol/vocabbot
codex plugin add vocabbot@vocabbot
```

**Cowork** in the Claude desktop app: add the marketplace
`dithiothreitol/vocabbot`, or upload `vocabbot.plugin` from the release
(Add > Upload plugin), and open the folder you want to keep your learning in.

**Terminal only**: `uv tool install vocabbot` (or `pipx install vocabbot`).

**Nothing to install**: an account on a VocabBot server, for example on
[vocabbot.run](https://vocabbot.run), opened with an invitation code. The
session page then runs in the browser of a computer or a phone, and section 6
describes the connection with a chat application.

The other ways need Python 3.10 or later. On Windows, check with
`python --version`: `python3` can be a Microsoft Store alias that runs
nothing.

## 2. Set up

Say "set up vocabbot", in Polish "skonfiguruj VocabBota" (or type
`/vocabbot:vocab-start`). VocabBot asks for:

- the base language, Polish or English: the language of the meanings, the
  translations and the conversation, by default the one you write in;
- the languages, one to three of English, German, Spanish, French, Italian,
  Portuguese (as spoken in Portugal), Norwegian (Bokmål), Greek and Ukrainian;
- the level of each: A1–A2 for beginners, B1–B2 for the intermediate, or a
  short placement test when you are not sure;
- the number of new words a day for all languages together (15 by default)
  and days off, if you want any;
- with two languages or more, whether every new word comes in all of them at
  once (the default; choose the same level for each language) or each language
  has words of its own;
- the folder for your learning (`~/VocabBot` by default; a synced folder such
  as OneDrive lets two computers share it).

It shows the plan in a few lines: the languages and levels, the number of new
words, whether the languages share them, the expected minutes a day in the first weeks and when each level will
have been introduced. It saves the plan after your yes, and every setting can be
changed later.

In a terminal the same setup is one command:

```
vocabbot quiz --lang de
vocabbot init --lang de:a1-a2 --lang es:a1-a2 --new 15 --set days_off=sun
```

`--base en` with both commands gives the meanings and the program in English;
in an existing plan `vocabbot plan set base=en` does the same, and `base=pl`
goes back to Polish.

`--set together=none` gives every language words of its own, and in an existing
plan `vocabbot plan set together=all` makes them the same.

## 3. The daily session

Say "sesja", in English "let's learn", in the chat, or run `vocabbot drill` in
a terminal. This guide quotes the Polish requests and commands; with English as
the base language the same requests work in English ("show", "new", "reviews",
"more words"), and the terminal takes `/new`, `/reviews`, `/drill`, `/more`,
`/known`, `/undo`, `/skip`, `/note`, `/help` and `/quit`. Both use the same folder and the same order, so a session can start
in one and end in the other.

- A question shows the meaning and a sentence with a gap. Recall the
  word, say "pokaż" (on the page the button, in the terminal an empty Enter)
  to see the answer, and grade yourself, as in SuperMemo: wiem, prawie or nie
  wiem.
- You can also type the word; the engine then grades it. Nouns take their
  article, in Norwegian the indefinite one ("en bok" or "ei bok"); English and
  Ukrainian nouns take none. "?" means you do not know.
- Greek and Ukrainian words need the letters of the language, so add its
  keyboard to your computer or phone. A word typed in Latin letters is
  recognised and gives "prawie" at best. The answer shows how the word is read.
- A new word comes at once as such a question. "Wiem" marks it as known before
  the course, and it will not take your daily limit. With "nie wiem" the word
  comes back the same day in the drill. `new_words=show` in the plan shows
  every new word before its question.
- The engine grades a typed word at once: wiem, prawie or nie wiem, with the
  reason. A noun without its article gets "nie wiem", and a capital letter in
  any language but German is only a remark. When you type another right word
  with the same meaning, the question comes again and no grade is saved.
  Words that went wrong come back at the end of the session.
- In the terminal a right answer is saved at once and folds into one line.
  After a mistake you see your answer next to the right one with the
  differing letters marked; Enter saves the proposed grade and 1, 2 and 3
  choose another (the drill has two grades, 1 and 3). At the
  answer prompt `/znam` marks a new word as known, `/cofnij` changes the grade
  of the previous answer, and in the drill also the day's first grade (the key
  p), `/pomoc` lists the commands and `/koniec` (or q at a
  key prompt) ends the session with everything saved.
- You choose what to learn. In the chat say "nowe" to move to the new words
  while reviews wait, "powtórki" to go back, "więcej słów" for more new
  words than the day's number, and "jeszcze powtórki" for the next round of
  reviews. In the terminal the same choices are `/nowe`, `/powtorki`,
  `/utrwalanie` and `/wiecej`, and after the day's list the session offers n
  (5 more new words), p (the next round of 10 reviews) and Enter (the end).
  Reviews you leave for later stay due and come first on the next day.
- More controls of a card, as in SuperMemo. A sentence's translation comes
  when you ask for "tłumaczenie" (in the terminal `/t`, in the card a
  button), or always at once with `sentence_translation=shown`. The plan can
  ask for typing: `typed_until=21` for new and young words, `answer_mode=type`
  for every word. "Nie chcę tego słowa" (in the terminal `/pomin`) puts a word aside; "przywróć słowo
  …" brings it back.
  "Zapisz notatkę: …" (in the terminal `/notatka …` after the answer) keeps
  your note, shown with the word's answer from then on.
- For a session in one language say "dziś tylko niemiecki" in the chat, or run
  `vocabbot drill --lang de`. The cards of the other languages keep their
  dates.
- After a break the overdue reviews come in parts, and new words wait until they
  are done. The setting `day_minutes`, for example
  `vocabbot plan set day_minutes=15`, keeps every day within that time.
- `vocabbot` without a command shows the plan of the day; Enter starts the
  session.
- A grade changes only when you ask for it ("to była literówka, zalicz").

## 4. Own words

"Dodaj do niemieckiego: der Feierabend = koniec dnia pracy", a pasted text or
a photo of a textbook page. VocabBot shows what it will add: your own words,
course words moved to the front of the queue, and words left out because you
already learn them. Nothing is saved before your yes.

On the session page the tab Plan has the card "Własne słowa": a form for a new
word, the list of your words with "Popraw", and putting a word aside.

"Popraw moje słowo Feierabend: po pracy" changes an own word and keeps its
reviews. In a terminal `vocabbot words list` shows your own words with the ids of
their cards, and `vocabbot words add --lang de --replace <card> --stdin` takes
the corrected line.

Report a mistake in a course entry with "to tłumaczenie jest złe", or with the
button "Zgłoś błąd" on the session page. The word then waits outside the reviews
until you bring it back. The author of the courses reads only the reports you
send, and sees the entry, the date and the description, without your login.

## 5. Progress and the plan

- Cards ask from the base language. "Pytaj mnie też z niemieckiego na polski",
  the choice "Kierunek" on the session page or `vocabbot plan set
  directions=produce,recognize` adds cards into the base language. Each card counts as a
  new word, so the course takes about twice as long.
- "Jak mi idzie?", "przegląd tygodnia", or `vocabbot status` and
  `vocabbot forecast`.
- "Mniej nowych słów", "dodaj francuski", "wstrzymaj hiszpański", "niedziele
  wolne", or `vocabbot plan set new_per_day=10`. Every change is a preview
  first.
- The base language changes on the session page (the tab Plan, "Język znaczeń
  i tłumaczeń"), with "zmień język znaczeń na angielski" in the chat or with
  `vocabbot plan set base=en`. Your reviews and dates stay.
- "Wyjaśnij mi słowo …", "ciągle mylę …": the coach explains, finds
  mnemonics and compares words between your languages.
- After two weeks the plan follows your presence: due dates avoid the
  weekdays you usually skip, new words stay within your usual minutes, and
  the day before a skipped day offers reviews ahead. `presence=off` in the
  plan turns this off.
- `vocabbot replay` compares the schedule fitted to your own log with FSRS-6
  on the later part of the log; `vocabbot plan fit` saves the fitted
  parameters for a language only where they predict better, after your yes.

## 6. Several devices

The recommended way is an account on a VocabBot server, which keeps your
record for every device. On [vocabbot.run](https://vocabbot.run) an account opens
with an invitation code: the link of an invitation (`/app/login?invite=CODE`)
opens the form with the code filled in.

- **A computer.** `vocabbot login` signs the program in through the browser
  and links your learning folder to the account. When the folder and the
  account have different plans, choose with `--plan folder` or
  `--plan account`; the link is a preview with the numbers of answers on both
  sides, saved after your yes. On a computer without a folder, `vocabbot
  login` downloads the account into `~/VocabBot`. Without a browser on that
  computer, `vocabbot login --code` shows a code to confirm on your phone.
- **Every day.** The folder synchronises by itself: it fetches before
  `today`, `next`, `drill` and `status`, and sends after every answer.
  Without a network the answers wait in the folder; `vocabbot status` shows
  the last synchronisation and what waits, and `vocabbot sync` synchronises
  at once.
- **A phone.** The chat application connected to the server, or the
  server's session page (`https://<server>/app/`) in the browser, which you
  can add to the home screen. A session begun on one device goes on on
  another at the same card. The server's address for a chat application is
  `https://<server>/mcp`; [docs/server.md](docs/server.md) describes the
  connection of Claude and ChatGPT.
- **The account page** (`/account`) lists the connected applications and
  computers and disconnects them, gives your data as a zip
  (`vocabbot import <file.zip>` opens it as a folder), changes the password,
  keeps an optional e-mail address for password recovery and removes the account.
  `vocabbot logout` ends a computer's connection.

Without an account, keep the learning folder in a synced folder. On the
other computer, `vocabbot use <folder>` points the program at it once;
`--learner <folder>` or the variable `VOCABBOT_HOME` do the same for one
call or one shell. Rows of the conflict copies the sync makes count at once;
`vocabbot doctor --merge` tidies the files after your yes.

## 7. Removing it

Delete the learning folder and `~/.vocabbot/`. Uninstall the plugin with
`/plugin uninstall vocabbot` (Claude Code) or `codex plugin remove vocabbot`,
and the program with `uv tool uninstall vocabbot`.
