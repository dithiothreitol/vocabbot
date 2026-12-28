# The VocabBot server

[Polski](server.pl.md)

The server makes VocabBot available in chat applications that connect to
remote MCP servers: Claude on the web, on the desktop and on the phone,
ChatGPT, Claude Code and Codex. Every learner has an account on the server.
The chat application signs in with OAuth and calls VocabBot's tools; the
server keeps the plan and the log of each account. The chat application's
model runs the conversation on the learner's own subscription, so the
server itself uses no model.

## How it works

| Address | Purpose |
|---|---|
| `/mcp` | the MCP endpoint with 24 tools; every call needs an access token, which names the account |
| `/.well-known/oauth-protected-resource/mcp` | where the tokens come from (RFC 9728) |
| `/.well-known/oauth-authorization-server` | the authorization server's metadata (RFC 8414) |
| `/register`, `/authorize`, `/token`, `/revoke` | OAuth 2.1: dynamic client registration, PKCE with S256, refresh tokens that change at every use, the resource indicator (RFC 8707) and the issuer in the sign-in response (RFC 9207) |
| `/login` | the page where the learner signs in or opens an account with an invitation code |
| `/`, `/privacy`, `/health` | the start page, the privacy note and the health check |
| `/static/vocabbot.png`, `/favicon.ico` | VocabBot's avatar: the favicon of the pages and the icon the server names in its MCP information (`icons`) |
| `/robots.txt`, `/sitemap.xml`, `/llms.txt` | the rules for crawlers (the public pages open, forms and the API closed), the indexed pages in both languages and a summary of VocabBot in Markdown for AI models |
| `/static/social-pl.png`, `/static/social-en.png` | the pictures of a shared link to the start page (`scripts/make_social.py` renders them) |
| `/static/site.css` | the style of the pages, which ask for it under its digest, so browsers keep it for a year |
| `/sync` | the synchronisation of a learning folder linked to the account (`vocabbot login`), with the same access token as `/mcp` |
| `/device`, `/device/authorize`, `/device/token` | the program's sign-in with a code confirmed on another device (the device flow, RFC 8628) |
| `/app/`, `/app/login`, `/api/<name>` | the session page in a browser, its sign-in and its calls of the engine |
| `/account`, `/account/export` | the account page: connections, the data as a zip, the e-mail address, removing the account |
| `/recover`, `/recover/<token>` | password recovery with a link sent to the e-mail address typed |

- The tools run the commands of the `vocabbot` program on the account's
  folder (`learners/<account>/`) and return the same JSON as the plugin's
  skills read. The guarantees stay the same: a card under review shows only
  its question, the engine grades a typed answer and the learner grades their
  own recall after "pokaż", the model sets no grade, and a change of the plan
  or own words waits for a preview and the learner's yes.
- `vocab_guide` gives the model the rules and the steps of the plugin's
  skills, with the tools in place of the commands: the daily session, the
  setup and the plan, the coach, own words.
- `accounts.db` holds the logins with scrypt hashes of the passwords.
  Invitation codes, sign-in requests, authorization codes and tokens are
  kept only as SHA-256 hashes. An access token is valid for an hour and a
  refresh token for 90 days. Once an hour the server removes what expired.
- The addresses open without an account (the registration of an application,
  the sign-in, the device codes) have a limit of size and a limit of calls an
  hour for one IP address (`server/guard.py`), and failed sign-ins have a
  limit within 15 minutes. Over a limit the answer is 429.
- Longer calculations (fitting the schedule and comparing it) run one at a
  time on the whole server and at most 6 an hour for an account, so they do
  not slow other people's sessions down.
- After a sign-in, the server sends the learner back only to the addresses
  of Claude (`claude.ai`, `claude.com`), ChatGPT (`chatgpt.com`) and to the
  learner's own computer (`localhost`, `127.0.0.1`).
- The learning day of an account starts in the plan's time zone (the
  setting `timezone`; a new account gets the zone its browser reports), and
  for a plan without one in the server's zone (`Europe/Warsaw` by default),
  always at the hour of the plan's `day_starts_at`.
- The pages (the start page, privacy, the sign-ins, the account, password
  recovery and `/device`) speak Polish and English. The language comes from
  `?lang=`, then from the cookie `vocabbot_lang` that the language switch
  sets, then from the browser's `Accept-Language`; Polish is the default. The
  texts live in `data/i18n/pl.json` and `en.json`; the recovery message goes out
  in the language of the page.
- The session page, the card, the guides for the model and the engine's texts
  speak the learner's base language, Polish or English, with the meanings and
  the translations of the courses. An account takes the language chosen in the
  sign-up form, and the plan's setting `base` changes it later (the tab Plan of
  the session page, or a conversation).

## Running the server

The repository holds a Docker setup in `deploy/`: the server and Caddy, which
obtains and renews the TLS certificate. It needs a machine with Docker, a
domain whose DNS record points at that machine, and free ports 80 and 443.

```
git clone https://github.com/dithiothreitol/vocabbot
cd vocabbot
cp deploy/example.env deploy/.env      # set VOCABBOT_DOMAIN
docker compose -f deploy/compose.yaml up -d --build
docker compose -f deploy/compose.yaml exec vocabbot vocabbot-server invite --note "Ola"
```

The image installs the packages in the versions of `uv.lock`, the ones the
tests run with. `https://<domain>/health` answers with the version once the
server runs. The
data of every account lives in the `vocabbot-data` volume; a copy of that
volume is a complete backup.

A server whose Caddy already serves other sites in Docker takes VocabBot as
one more site. `scripts/deploy_vps.sh` builds the image on your computer, sends
it over SSH, starts it in the Caddy's network as `vocabbot-app`, installs the
site in Caddy's folder of sites after a validation (an invalid configuration
brings back the previous state) and adds a daily backup to
`/opt/vocabbot/backups`:

```
VPS=root@203.0.113.7 DOMAIN=vocab.example.org PROXY_NETWORK=proxy_net \
CADDY=proxy-caddy-1 CADDY_SITES=/opt/caddy/conf.d scripts/deploy_vps.sh
```

After a move to a new domain, `REDIRECT_FROM` names the former hosts (and a
`www.` host, if any): Caddy sends them to `DOMAIN` with a permanent redirect
that keeps the method (308). Every one of them needs an A record pointing at
the server. A new domain changes the OAuth issuer and the MCP address, so the
chat applications connect again with the new address, the browser signs in
again, and a linked folder links again with `vocabbot login --server
https://<new domain>`.

```
... DOMAIN=vocab.example.org REDIRECT_FROM="old.example.org www.vocab.example.org" scripts/deploy_vps.sh
```

Password recovery by e-mail needs an SMTP account: add `SMTP_HOST`,
`SMTP_USER`, `SMTP_FROM`, `SMTP_PORT` and `SMTP_SECURITY` to the command, and
keep the password in `SMTP_PASSWORD` (in the environment or in the
repository's `.env`, which git ignores). The script writes the settings to
`/opt/vocabbot/smtp.env`, readable by root only. Some hosts block outgoing
port 465 (Hetzner does by default); port 587 with `SMTP_SECURITY=starttls`
works there:

```
... SMTP_HOST=smtp.example.org SMTP_PORT=587 SMTP_SECURITY=starttls \
SMTP_USER=vocab@example.org SMTP_FROM="VocabBot <vocab@example.org>" scripts/deploy_vps.sh
```

A machine that already runs a reverse proxy (nginx, Caddy, Traefik) can also
run the program without Docker and point the proxy at `127.0.0.1:8000`:

```
uv tool install "vocabbot[server]"
vocabbot-server --data /var/lib/vocabbot serve --url https://<domain>
```

Every option has an environment variable: `VOCABBOT_SERVER_URL`,
`VOCABBOT_SERVER_DATA`, `VOCABBOT_SERVER_TIMEZONE`,
`VOCABBOT_SERVER_OPEN_SIGNUP`, `VOCABBOT_SERVER_RESEARCH` (see
[The consent to research](#the-consent-to-research)) and
`VOCABBOT_SERVER_PROXIES` (the proxies whose `X-Forwarded-For` the server
trusts).

## Accounts

An account opens with an invitation code. The administrator manages the
accounts with the same program (in Docker, after
`docker compose -f deploy/compose.yaml exec vocabbot`):

| Command | What it does |
|---|---|
| `vocabbot-server invite --note "Ola" [--uses 1] [--days 14]` | a new invitation code and, when the server knows its address (`VOCABBOT_SERVER_URL` or `--url`), the link `/app/login?invite=<code>`, which opens the form of a new account with the code filled in |
| `vocabbot-server accounts` | the accounts with their last activity, and the invitations |
| `vocabbot-server password <login>` | a new password from standard input; the account's connections end |
| `vocabbot-server delete <login> --yes` | removes the account with its plan, log and own words |
| `vocabbot-server reports [--since YYYY-MM-DD]` | the mistakes in course entries that learners sent to the author: the day, the entry, its meaning and the description, without the login; a withdrawn report leaves the list |
| `vocabbot-server research <file>` | the logs of the learners who agree to research now, as one zip (`-` writes it to standard output) |

`--open-signup` (or `VOCABBOT_OPEN_SIGNUP=1` in `deploy/.env`) lets anyone
open an account without an invitation.

## The consent to research

A server can ask its learners for a consent to research on memory models with
their review logs. It asks nobody until the administrator names who does the
research and how to reach them, because the learner reads both before the
decision: `--research "Ola Nowak, ola@example.org"`,
`VOCABBOT_SERVER_RESEARCH`, `VOCABBOT_RESEARCH` in `deploy/.env`, or
`RESEARCH` for `scripts/deploy_vps.sh`.

- Both sign-up forms (the browser's and the chat application's) then show a
  separate box, never ticked beforehand. An account opens without it as well,
  and nothing in VocabBot depends on it.
- The account page gives the consent later and withdraws it with one button,
  without the password. The privacy page describes the research.
- The database keeps the time of the consent, the version of its wording
  (`RESEARCH_TERMS` in `server/accounts.py`) and a random id. A new version
  ends the earlier consents until the learners agree again, so raise it when
  the texts change what is collected or why.
- `vocabbot-server research <file>` collects the logs of the accounts that
  agree at that moment, each in a folder named by the random id and in the
  form of `vocabbot export --share`: without typed answers, own words, notes
  and true dates. It lists the ids with the numbers of answers and learning
  days, and never a login.

The texts promise that a log leaves the collection within 30 days after its
learner withdraws the consent or deletes the account. To keep the promise,
collect again at least that often, put the new file in place of the earlier
one and delete what was unpacked from it:

```
ssh root@203.0.113.7 docker exec vocabbot-app vocabbot-server research - > research.zip
```

## The session page, the account page and folders

- **The session page** (`/app/`) runs the session in a browser, also on a
  phone and from its home screen, without a chat application and without a
  model: the day's cards with the choice of stage, the answer shown for the
  learner's own grade or a typed word, recordings, notes, own words
  added and corrected in a form, words put aside, reports of
  mistakes in entries, a session in one chosen language, more words and
  reviews, progress with an activity map and the forecast, changes of the
  plan as previews and the first plan with a placement test. Every step runs
  a command of the engine through `/api/<name>`, so a question comes without
  its answer and the engine grades. The browser signs in on `/app/login` and
  gets a session cookie for 30 days (`HttpOnly`, `SameSite=Strict`, `Secure`
  on https); every write needs the form token and the server's own origin.
  The language switch of the pages keeps its choice in a second cookie,
  `vocabbot_lang` (`SameSite=Lax`, a year), set only when the learner uses it.
- **The account page** (`/account`) lists the connected applications and
  computers with their last use and disconnects any of them, gives the data
  as a zip in the form of a learning folder, keeps an optional e-mail address
  for password recovery (only as a scrypt hash), changes the password (which
  ends the other sessions and connections) and removes the account after the
  password. On a server that asks for the consent to research it also
  gives and withdraws the consent.
- **Learning folders.** `vocabbot login` signs the program in (through the
  browser, or with a code confirmed on `/device`) and links a folder to the
  account. `/sync` takes the lines the account lacks and returns the ones
  the folder lacks; a line sent again adds nothing, and the server refuses a
  row of an unknown card or one from the future. The tools and the
  synchronisation of one account run one after another.
- **Password recovery** needs an SMTP account: `VOCABBOT_SERVER_SMTP_HOST`,
  `_PORT`, `_USER`, `_PASSWORD`, `_FROM` and `_SECURITY` (`starttls`, `ssl`
  or `none`). The page `/recover` answers the same for every login and
  address, and the link works once for 30 minutes. A server without these
  settings asks for no address, and the administrator sets a new password.

## Connecting a chat application

The server's address for every application is `https://<domain>/mcp`.

- **Claude** (web, desktop, phone): Settings, Connectors, Add custom
  connector, the name VocabBot and the address. After Connect, the learner
  signs in on the server's page and returns to Claude. Custom connectors are
  available on every plan; the free plan allows one. A connector added on the
  web is also available in the phone app.
- **ChatGPT** (a paid plan): Settings, Integrations, Plugins, the plus
  button and a custom MCP server with the address and OAuth as the
  authentication; developer mode is no longer needed. The tools that save
  data (answers, plan changes) work: a pilot account in ChatGPT saved its plan
  and answers on 15.11.2026.
- **Claude Code**: `claude mcp add --transport http vocabbot https://<domain>/mcp`,
  then `/mcp` and the sign-in in the browser.
- **Codex**: `codex mcp add vocabbot --url https://<domain>/mcp`, then
  `codex mcp login vocabbot`.

A new conversation starts the session with "sesja" or "zaczynamy naukę
słówek". The first conversation sets up the plan: languages, levels and new
words a day, with an optional placement test.

## The card in the chat

Chat applications that support MCP Apps (Claude on the web and in the
desktop application, ChatGPT) show VocabBot's card with the results of
`vocab_today`, `vocab_next`, `vocab_answer`, `vocab_grade`, `vocab_reveal`
and `vocab_add_today`: the day's counter, the three stages (reviews, new
words, drill) with the cards left in each, the word with its IPA and a
button that plays its recording, the learner's note, the question, the
grades to choose after "pokaż", and the new words of the day. A button
under a sentence shows its translation, or the translation stands under it
with the plan's `sentence_translation=shown`. The recordings come from Wikimedia
Commons (Wiktionary and Lingua Libre) and play straight from
`upload.wikimedia.org`, the only address the card may load. A word or a
sentence without a recording is read by the browser's speech synthesis. The
card shows a question without its word and never plays it, so it keeps the
answer back as the messages do. Applications without MCP Apps show the same
session as text, with a link to the recording beside the IPA.

## Data and privacy

The server keeps the login, the password hash, the plan, the log of answers,
own words, notes, reports of mistakes in the course, the account's time zone
and the list of connected applications and computers with their last use.
With the command `reports` the administrator reads only the reports a learner
sent to the author of the courses.
The e-mail address is optional and reaches the server only as a hash. The
server needs no name. A server that asks for the consent to research also
keeps when an account agreed and to which wording. The chat application processes the conversation under its own
terms and sends the server only the calls of VocabBot's tools. The page
`/privacy` tells the learner the same in Polish and English.

## Checks

```
uv run pytest tests/test_server.py tests/test_web.py tests/test_e2e.py
```

The tests run the server over HTTP and connect the MCP SDK's own OAuth
client, as a chat application does: registration, the sign-in page, the
token, the tools, two accounts side by side, a refresh and a revoked token.
