# Baszku

A small Duolingo-style site for learning **Baszku**, the language of Zilatra
(Stoneworks MC), taught in English. Vanilla JS front end, Python
[bottle](https://bottlepy.org) back end, SQLite, managed with
[uv](https://docs.astral.sh/uv/). Built for a group of about 10–100 friends.

## Quick start

```sh
make run        # http://127.0.0.1:8080, Python code auto-reloads
```

The first account created becomes the admin. Everyone after that needs the
invite code, which the server prints at startup and the Admin page shows.

```sh
make test       # pytest: grammar rules, answer checking, lesson generation, API
make lint       # check every lesson against the lexicon and grammar rules
```

## How it fits together

| Path | What |
|---|---|
| `server/baszku.py` | Grammar rules: conjugation, plurals, articles, comparatives, derivations, numbers, IPA, plus an analyser that indexes every derivable form |
| `server/checking.py` | Answer checking (case, punctuation, typos, pronoun dropping, hyphens) |
| `server/generator.py` | Turns authored lessons into exercise sessions |
| `server/progress.py` | XP, streaks with weekly freeze, word strength (spaced repetition), weekly leagues |
| `server/app.py` | JSON API and static files |
| `server/backup.py` | Nightly backup job |
| `content/` | Everything learners see: lexicon, phrases, units, grammar notes |
| `tools/` | `import_lexicon`, `lint_content`, `make_audio` |
| `static/` | The front end (no build step) |
| `deploy/` | systemd units and an nginx snippet |
| `docs/` | Source lexicon, wiki grammar, and `language-questions.md` for the creator |

Content files reload automatically while the server runs, so content updates
need no restart.

## Updating the lexicon

```sh
make import XLSX="docs/Baszku Lexicon V1.4.xlsx"
make lint
```

The import prints a report of what was added, changed and removed. Learner
progress is stored against entry ids such as `hin.v`, or `nalan.v.know` when
a word has several meanings, so ids survive re-sorting and edits. If a word's
**spelling** changes, the report lists it under "Probably renamed". Re-run with
`ARGS=--accept-renames` to record it in `content/renames.json`, so learners
keep their progress on that word. Then run `make lint` to find lessons that
mention removed or renamed words.

## Writing lessons

Units live in `content/units/NN-name.json`, listed in order in
`content/course.json`. A lesson gives its new words (by lexicon id) and
example sentences, and the server generates the exercises: new-word cards,
multiple choice, matching, word banks, typing and conjugation drills.

```json
{
  "id": "u03l2",
  "title": "Want, drink, have",
  "words": ["dehan.v", "qaban.v", "den.n"],
  "sentences": [
    {"bz": "La qaba a-den.", "en": "I drink the water."},
    {"bz": "Hu beczu va-hel.", "en": "[She has|He has|It has|They have] a book."}
  ],
  "drills": [{"type": "conjugate", "verbs": ["dehan.v"], "tenses": ["present"], "count": 3}],
  "exercises": [
    {"type": "choice", "prompt": "What else can qabus mean?", "options": ["wolf", "water"],
     "answer": 0, "options_lang": "en", "explain": "qabus = they drink, and wolf."}
  ]
}
```

- **Lesson ids are permanent.** Progress is stored against them, so never
  reuse or rename one.
- **English alternatives:** write `[a|b]` for alternatives, or add more
  answers in `en_alt`. Articles, case, punctuation and contractions never
  matter.
- **Baszku alternatives:** add them in `bz_alt`. A leading subject pronoun
  may always be dropped when it agrees with the verb.
- **Drill types:** `conjugate` (verbs, tenses, persons), `plural` (words) and
  `number` (range).
- **Hand-written exercise types:** `choice`, `fill` (with `___` in `bz`) and
  `type` (`prompt`, `lang`, `accept`).
- **Grammar notes:** Markdown in `content/grammar/`, linked from the unit's
  `"grammar"`.
- **Missing words:** `make lint` fails if a sentence uses a word that is
  neither in the lexicon nor derivable from it. A word that is deliberately
  not in the lexicon can go in the sentence's `"allow": [...]`. Phrasebook
  items missing from the lexicon live in `content/phrases.json` until the
  spreadsheet gains them.
- **Exceptions to the rules** go in `content/irregulars.json`.

## Audio

`make audio` generates pronunciation clips with espeak-ng, by respelling
Baszku into Esperanto spelling (both are phonemic) and using the Esperanto
voice. It needs `espeak-ng`, and `ffmpeg` for MP3. Clips appear
automatically: a speaker button on words, and "type what you hear"
exercises. On the VPS, `make deploy` runs this step.

## Deploying

The site runs on a Linux VPS behind nginx, from `/site/baszku`, as a
dedicated `baszku` system user. The database is in `/var/lib/baszku`.

1. `cp config.mk.example config.mk` and set `DEPLOY_HOST` and `DEPLOY_USER`.
   Your deploy user needs sudo.
2. `make deploy-setup` (once). This creates the user and directory, and
   installs and enables `baszku.service` and the nightly
   `baszku-backup.timer`. It then prints the remaining manual steps:
   install uv and espeak-ng, and add `deploy/nginx-baszku.conf` to your
   nginx site.
3. `make deploy`. This refuses to run while git has uncommitted or untracked
   changes, then:
   1. runs the tests and the content check;
   2. rsyncs the code;
   3. installs dependencies with `uv sync`, using a Python inside
      `/site/baszku/.python` so the service user can read it;
   4. generates audio and restarts the service.

   The footer shows the deployed commit.

The service settings are in `deploy/baszku.service`:

- `BASZKU_TZ` sets when days and weeks roll over. It is
  `Australia/Sydney`; change it if needed.
- `BASZKU_SECURE=1` marks cookies Secure for HTTPS.
- The app listens on 127.0.0.1:8080.

**Backups.** A timer runs nightly at about 03:30. It takes a consistent
SQLite backup, checks it, gzips it and keeps 14 days of copies in
`/var/lib/baszku/backups`. `make backup` downloads the newest one into
`backups/`; `make backup NOW=1` takes a fresh one first. `make
backup-status` shows the timer and the copies on the VPS. Pull a copy now and
then, so a copy survives if the VPS dies.

## Licence notes

The grammar notes are adapted from the
[Stoneworks MC Wiki](https://stoneworksmc.fandom.com/wiki/Baszku_language),
which is CC-BY-SA; the site footer credits it. The Pixelify Sans, PT Sans
and Russo One fonts come from Google Fonts (SIL Open Font License).
