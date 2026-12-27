# Privacy

**English** · [Polski](PRIVACY.pl.md)

VocabBot is a set of instructions and one local program with its courses. It
needs no server and no account and has no analytics; the program sends
nothing over the network unless the learner links the folder to an account
on a VocabBot server.

## Where the learner's data is kept

- **The learner's folder.** The plan, the log of answers (with the answers as
  typed), own words, notes for words, reports of mistakes and words put
  aside, and the list of approved changes
  live in a folder the learner chooses. VocabBot reads and writes there,
  apart from two places in `~/.vocabbot/`: `config.json` with the path of the
  folder, and `pending/`, where the preview of a new folder waits for the
  learner's yes for at most 30 minutes. Previews of later changes wait in
  the folder itself (`registers/.pending/`), also for at most 30 minutes.
- **The chat.** In Claude or Codex, the cards, the learner's answers and the
  engine's results pass through the host's model under the learner's own
  account and its terms.
- **The terminal.** The `vocabbot` program works without a network.
- **An account, when the learner links one.** After `vocabbot login`, the
  folder synchronises with the account on the server the learner chose: the
  rows of the log with the typed answers, notes, own words, reports and
  changes of the plan go there, and the account's rows come back. The author
  of the courses sees a report of a mistake in an entry only when the learner
  agrees to send it: the entry, the date and the description, without the
  login. The
  program keeps its tokens in `~/.vocabbot/credentials.json`, readable by the
  owner only; `vocabbot logout` ends the connection. The server keeps the
  data as its privacy page (`/privacy`) says.

## A log to pass on

`vocabbot export --share FILE` writes a zip the learner may pass on, for
example to research on memory models. It holds the review log without the
answers as typed, with own words as numbered ids instead of their text and
id, and with every date moved so that the first learning day falls in the
first week of 2001 on its own weekday; the gaps between answers and the
time of day stay. Its plan holds the languages and the settings of learning,
without the time zone. Notes, reports, own words and the list of approved
changes stay out, and a random id names the file. The program sends nothing:
the learner decides whether and to whom the file goes.

A server may ask for a consent to use the same kind of log of an account in
research on memory models. The consent is optional and the account page
withdraws it at any time; the server's privacy page says who does the
research.

## What VocabBot keeps out

VocabBot asks for no name, address or other personal detail; an account on a
server may keep an e-mail address for password recovery, only as a hash and
only when the learner gives one. The log holds the answers to vocabulary
questions with their times.

## Removing data

Delete the learner's folder and the folder `~/.vocabbot/`. Nothing else holds
a copy made by VocabBot, apart from an account the learner linked: the
account page of its server removes the account with all its data.
