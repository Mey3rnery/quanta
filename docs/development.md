# Developer guide

[Português](desenvolvimento.md) · [Back](../README.md) · [Contributing](../CONTRIBUTING.md)

## Run it

You need Python 3.11 or newer with [uv](https://docs.astral.sh/uv/), and Node 22.

```bash
uv sync
cd frontend && npm install && npm run build && cd ..
uv run quanta serve                 # http://127.0.0.1:8642
```

The first visit asks to create the administrator. Data goes to `~/.local/share/quanta`; change it with `--data-dir` or `QUANTA_DATA_DIR`.

To work on the interface, with reload:

```bash
uv run quanta serve --reload        # terminal 1: API on :8642
cd frontend && npm run dev          # terminal 2: interface on http://localhost:5173
```

## Demo with two laboratories

```bash
uv run python scripts/demo.py
```

Starts two connected servers with sample data, at http://localhost:8701 and http://127.0.0.1:8702. The password is `demo1234` for everybody. Data goes to `demo-data/` and is made again each time (`--keep` keeps it); your own data is not touched. For a second demo: `--ports 8711,8712 --dir another-folder`.

## Stack

- **Server:** FastAPI, SQLAlchemy 2, Alembic; SQLite or PostgreSQL.
- **Interface:** React 19, TypeScript, Vite, Mantine, TanStack Query, i18next.
- **Computer app:** Tauri 2, with Python and the server inside.
- **Android app:** Java, talking to the hub through the same Rust library as the computer app.

```
src/quanta/
  core/  hub/             people, login, backups; the hub and its devices
  notebook/  export/      pages, access, revisions, search; PDF, LaTeX and .eln
  data/  tools/           readers of data files; DFT, Monte Carlo and fits
  equipment/  maintenance/  instruments/    bookings; repairs and sensors; balances and serial ports
  inventory/  gases/  budgets/              stock, samples and orders; cylinders; prices and papers
  research/  team/  labs/                   projects (PERT-CPM); trainings, safety and grants; laboratories
  chat/  mail/  calsync/  stickers/         messages, e-mail, calendars
  federation/             servers of different labs, connected
  migrations/             database changes (Alembic)
frontend/src/             the interface
desktop/  mobile/         the apps (desktop/link: the encrypted connection, in Rust)
scripts/  tests/
```

Comments are in English. Messages the server shows to people, and some documents, are in Portuguese.

## Tests

```bash
uv run pytest               # the e-mail test uses a GreenMail container; skipped without Docker
cd frontend && npx tsc -b
cd desktop/link && cargo test
```

## Database changes

```bash
export QUANTA_DATABASE_URL=sqlite:///./dev.sqlite3
uv run alembic -c alembic.ini upgrade head
uv run alembic -c alembic.ini revision --autogenerate -m "description"
```

Always read the generated file. Alembic forgets `server_default` on new NOT NULL columns and the names of foreign keys, which SQLite needs.

## Build the apps

```bash
uv run python desktop/build.py      # Linux: AppImage (--deb also makes .deb and .rpm); Windows: the installer
python mobile/build.py              # Android; needs the SDK and NDK in ~/Android
```

The installers of each release come from `.github/workflows/desktop.yml`, on GitHub.

## Server settings

| Variable | Default | |
|---|---|---|
| `QUANTA_DATA_DIR` | `~/.local/share/quanta` | attachments and data files |
| `QUANTA_DATABASE_URL` | SQLite in the data folder | e.g. `postgresql+psycopg://user:pw@host/quanta` |
| `QUANTA_PUBLIC_URL` | `http://127.0.0.1:8642` | the address people use; goes into e-mails and calendar links |
| `QUANTA_COOKIE_SECURE` | `false` | `true` when served over HTTPS |
| `QUANTA_SESSION_DAYS` | `14` | how long a login lasts |
| `QUANTA_TIMEZONE` | `America/Sao_Paulo` | time zone of the e-mails |
| `QUANTA_MAX_UPLOAD_MB` | `200` | largest file in the chat |
| `QUANTA_SMTP_HOST`, `_PORT`, `_SECURITY`, `_USER`, `_PASSWORD`, `_FROM` | no e-mail | outgoing e-mail; security is `starttls`, `ssl` or `none` |
| `QUANTA_SECRET_KEY` | made in `secret.key` | encrypts the stored e-mail passwords |
| `QUANTA_MAIL_ALLOW_PRIVATE_HOSTS` | `false` | allow e-mail and calendar servers on the internal network |
| `QUANTA_GOOGLE_CLIENT_ID`, `_SECRET` | empty | Google Calendar ([steps, in Portuguese](agendas.md)) |
| `QUANTA_MICROSOFT_CLIENT_ID`, `_SECRET`, `_TENANT` | empty | Outlook and Microsoft 365 |

The chat uses a WebSocket at `/api/chat/ws`: a proxy must forward the upgrade (`Upgrade` and `Connection` headers).

## Connect servers of different laboratories

1. On server A: **Administration → Lab network**, make a code and send it to the other administrator.
2. On server B: the same screen, connect with the code.
3. Mark the equipment that partner labs may see.

The code works once and expires in 7 days. Requests between servers are signed (HMAC-SHA256) and can't be replayed. Use HTTPS, set `QUANTA_PUBLIC_URL`, and keep the clocks right: more than 5 minutes apart and they refuse each other.

## Send sensor readings

Add the sensor in the equipment's **Maintenance** tab; its key is shown once.

```bash
curl -X POST https://quanta.example.org/api/sensors/ingest \
  -H "Authorization: Bearer qs_..." -H "Content-Type: application/json" \
  -d '{"value": 2.3e-6}'
```

Several at once: `{"readings": [{"value": 1.2, "at": "2026-12-07T10:00:00-03:00"}]}`.
