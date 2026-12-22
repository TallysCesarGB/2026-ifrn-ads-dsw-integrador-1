# 🎬 CineClub

**English** | [Português](README.pt-BR.md)

A social network for movie lovers: recommend movies and TV shows, follow other people, like, comment on and rate titles, with catalog data from [TMDB](https://www.themoviedb.org/).

> **`demo` branch.** For presentations only, with made-up audit and monitoring data: run `make demo-up` and follow [docs/demo.md](docs/demo.md) (in Portuguese). Do not merge it into `develop`.

[![CI](https://github.com/TallysCesarGB/2026-ifrn-ads-dsw-integrador-1/actions/workflows/ci.yml/badge.svg)](https://github.com/TallysCesarGB/2026-ifrn-ads-dsw-integrador-1/actions)
[![Built with Cookiecutter Django](https://img.shields.io/badge/built%20with-Cookiecutter%20Django-ff69b4.svg?logo=cookiecutter)](https://github.com/cookiecutter/cookiecutter-django/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

Capstone Project I (Projeto Integrador I) of the **Systems Analysis and Development** program at **IFRN — Pau dos Ferros Campus**.

<p align="center">
  <img src="docs/images/demo.gif" alt="Browsing CineClub: feed, like, save, movie forum, watchlist and people search" width="800">
</p>

## Screenshots

| Feed | Title page |
|---|---|
| ![Feed with the top 10 and recommendations from people you follow](docs/images/feed.png) | ![Movie page with community score, trailer and where to watch](docs/images/filme.png) |
| **Movie forum** | **My list** |
| ![Movie forum with messages and replies](docs/images/forum.png) | ![List of titles saved to watch](docs/images/lista.png) |
| **Profile** | **Top 10 as stories** |
| ![Profile with recommendations, followers and saved button](docs/images/perfil.png) | ![Movie ranking in stories format](docs/images/stories.png) |

On mobile:

<p align="center">
  <img src="docs/images/celular-feed.png" alt="Feed on mobile" width="240">
  <img src="docs/images/celular-filme.png" alt="Movie page on mobile" width="240">
  <img src="docs/images/celular-lista.png" alt="My list on mobile" width="240">
</p>

The screenshots use the project's demo data. The interface itself is in Brazilian Portuguese.

## Author

Tallys Cesar Gurgel Batista

## Features

- Sign up and log in with email and password; profile with photo, bio and counters; account activation and password reset with a code by email; change the password and delete the account.
- Follow and unfollow users; people search in the top bar on every page; followers and following lists in a popup on the profile.
- Save titles to watch in "My list", mark them as watched and see the watched ones (only you see yours).
- Forum for each movie/show, open to every user (not only the people you follow), with replies.
- Recommend movies and shows (TMDB search) with a comment; title and poster are confirmed on the server through TMDB.
- Feed from the people you follow, with likes, comments and reshares: a post that someone you follow reshares shows up in your feed with "@someone recommended".
- Title page with synopsis, cast, trailer and where to watch in Brazil.
- Ratings from 1 to 10 and a community average.
- Rankings in *stories* format: trending in Brazil and worldwide, upcoming releases, most recommended and best rated on CineClub.
- Private chat in real time: send a recommendation (a post or any title) privately and talk, with "typing…", read receipts, delete for everyone and a privacy setting for who can message you; block users.
- Real-time notifications (new follower, like, comment, reshare, forum reply) with a counter in the top bar.
- REST API with JWT and OpenAPI documentation (Swagger and Redoc).

## Architecture

CineClub is a **Django monolith** generated with [cookiecutter-django](https://github.com/cookiecutter/cookiecutter-django). A single application serves the website (Django Templates + framework-free JavaScript, session authentication) and the REST API (Django REST Framework, JWT authentication).

```mermaid
flowchart LR
    U[User<br/>browser] -- session --> APP
    C[External client<br/>app or script] -- JWT --> APP
    A[Administrator] -- /admcc/ --> APP

    subgraph APP[Django application]
        ACC[accounts<br/>accounts and followers]
        POS[posts<br/>recommendations and feed]
        RAT[ratings<br/>scores and averages]
        FIL[films<br/>TMDB catalog]
        FOR[forum<br/>discussion per title]
        WAT[watchlist<br/>saved and watched]
    end

    APP -- ORM --> DB[(PostgreSQL 19)]
    FIL -- HTTP + cache --> TMDB[TMDB API]
```

| App | Responsibility | Models |
|---|---|---|
| `accounts` | Profile (`Profile`), following (`Follow`), login, sign-up and users API | `Profile`, `Follow`, `EmailCode` |
| `posts` | Recommendations, likes, comments, reshares, feed | `Post`, `Like`, `Comment`, `Recommendation` |
| `films` | TMDB service layer (search, details, trailer, streaming, rankings) with caching | none |
| `forum` | Forum for each movie/show, with replies | `ForumMessage` |
| `watchlist` | Watch list and watched titles | `WatchlistItem` |
| `ratings` | User scores per title | `Rating` |
| `chat` | Private chat: conversations, messages, privacy rules | `Conversation`, `ConversationMember`, `Message` |
| `notifications` | Notifications generated from the actions | `Notification` |
| `audit` | Audit trail: who did what, when and from where | `AuditEvent` |
| `observability` | Logs, metrics, readiness and the monitoring panel | none |
| `realtime` | WebSocket (Channels consumer, auth, publishing after commit) | none |
| `cineclub.users` | The template's user model (`users.User`) | `User` |

Movie and show data is not stored in the database: it is fetched from TMDB and cached.


### Real time: private chat and notifications

Private messages and notifications arrive **instantly over WebSocket** (Django Channels), without polling. Writes and delivery are split on purpose:

```mermaid
sequenceDiagram
    participant A as Sender (browser)
    participant G as Gunicorn (WSGI)
    participant DB as PostgreSQL
    participant R as Redis (channel layer)
    participant W as websocket service (Uvicorn, ASGI)
    participant B as Recipient (browser)
    B->>W: wss://<host>/ws/ (session cookie, Origin checked)
    A->>G: POST /api/v1/conversations/<id>/messages/ (client_id)
    G->>DB: validate, rate limit, save
    G-->>R: after commit: event to group user.<id>
    R-->>W: event
    W-->>B: {"type": "message", ...}
    Note over B,W: on reconnect the page fetches what it missed: ?after=<last id>
```

- **Everything goes through the REST API** (validation, rate limiting, permissions); the WebSocket only delivers events published **after the commit**. Nobody receives a message that was not saved, and the socket is never the only source of truth.
- **One connection per tab**, multiplexed (messages, notifications, "typing…", read receipts), joined to the user's group `user.<id>`. The client reconnects with exponential backoff and jitter and resynchronises through the API.
- **Separate ASGI service**: Gunicorn keeps serving the pages; the long WebSocket connections live in the `websocket` service (Uvicorn), and Traefik routes only `/ws/` to it. Both talk through Redis.
- **Security**: `AllowedHostsOriginValidator` (blocks cross-site WebSocket hijacking), session authentication on the site and, for API clients, a **single-use 30 s ticket** (`POST /api/v1/realtime/ticket/`) instead of putting the JWT in the URL.
- **Idempotent sending**: each message carries a `client_id`; resending after a network failure does not duplicate it.
- **Privacy**: by default only people you follow can start a conversation with you (Privacy page: everyone / people I follow / nobody); blocking someone removes follows both ways and stops messages and notifications. Private messages are not shown in the admin.
- **Notifications** (follow, like, comment, reshare, forum reply) come from model signals, so the site and the API behave the same; undoing a like or follow withdraws the notification, and repeating it does not stack duplicates.
## Stack

| Layer | Technology |
|---|---|
| Language and framework | Python 3.14, Django 6.1 |
| Admin | django-jazzmin |
| API | Django REST Framework, SimpleJWT, drf-spectacular |
| Interface | Django Templates, framework-free CSS and JavaScript |
| Database | PostgreSQL 19 |
| Environment | Docker Compose, uv, WhiteNoise, Gunicorn (production) |
| Quality | pytest, pytest-django, pytest-mock, pre-commit (ruff, djLint), GitHub Actions |
| External data | TMDB API v3 |

## Repository layout

```text
.
├── config/                  # settings (base, local, production, test) and urls.py
├── cineclub/
│   ├── users/               # the template's user model
│   ├── templates/           # site templates
│   └── static/              # css/, js/, fonts and images
├── accounts/                # accounts, profiles and followers
├── posts/                   # recommendations and feed (+ seed_demo_data command)
├── films/                   # TMDB integration
├── ratings/                 # ratings
├── forum/                   # forum for each movie/show
├── watchlist/               # saved to watch and watched
├── chat/                    # private chat
├── notifications/           # notifications
├── audit/                   # audit trail
├── observability/           # logs, metrics and panel
├── realtime/                # WebSocket (Channels) and config/asgi.py
├── docs/images/             # screenshots and the demo GIF in this README
├── fixtures/demo_data.json  # demo data
├── compose/                 # development and production Dockerfiles
├── .envs/                   # environment variables per environment
├── docker-compose.local.yml
├── docker-compose.production.yml
├── Makefile                 # command shortcuts (`make` lists them)
├── pyproject.toml / uv.lock # dependencies
├── conftest.py              # shared test fixtures
└── manage.py
```

## Running locally with Docker

Requirements: Git, [Docker Desktop](https://docs.docker.com/get-docker/) and [pre-commit](https://pre-commit.com/).

Once the TMDB key is set up (step 2), `make local` runs steps 3 and 4 in one go. The full walkthrough:

```bash
# 1. Clone and install the formatting hooks
git clone https://github.com/TallysCesarGB/2026-ifrn-ads-dsw-integrador-1.git cineclub
cd cineclub
pre-commit install

# 2. Set up the TMDB key (free at https://www.themoviedb.org/settings/api)
cp .envs/.local/.tmdb.example .envs/.local/.tmdb
# edit .envs/.local/.tmdb and fill in TMDB_READ_ACCESS_TOKEN (or, alternatively, TMDB_API_KEY)

# 3. Build and start Django, the WebSocket service (port 8001), PostgreSQL and Redis
export COMPOSE_FILE=docker-compose.local.yml
docker compose build
docker compose up -d

# 4. Create the tables and load the demo data
docker compose run --rm django python manage.py migrate
docker compose run --rm django python manage.py loaddata fixtures/demo_data.json

# 5. (optional) Create a superuser for /admcc/
docker compose run --rm django python manage.py createsuperuser
```

Open **http://localhost:8000**. Demo user: **demo@cineclub.com** / **cineclub123** (the other users in the fixture use the password `senha123456`).

> ⚠️ The TMDB key lives only in `.envs/.local/.tmdb`, which is in `.gitignore`. Never put it in `.envs/.local/.django`, which is version-controlled.

> If you switch between branches, keep a local copy of `.envs/.local/.tmdb` outside the repository while any branch still tracks that path. Git may remove or replace the file when switching branches; afterwards, restore the copy to `.envs/.local/.tmdb`.

### Troubleshooting

**Django tries to connect to `localhost:5432`.** `config/settings/base.py` uses `DATABASE_URL` whenever that variable exists, and it takes precedence over `POSTGRES_HOST=postgres`. Do not set `DATABASE_URL` in any file under `.envs/.local/`. `docker-compose.local.yml` already forces an empty `DATABASE_URL` in the django container to prevent this.

**Postgres does not start: "in 18+, these Docker images are configured to store database data in a format..."** The volume was created with an earlier major version of PostgreSQL (16 or 18) and the image is now 19. A major version cannot open another one's data: you need to dump with the old version and restore into the new one. The 19 log shows where the old data is:

- `there appears to be PostgreSQL data in: /var/lib/postgresql/18/docker`: the volume is from **18**;
- without that line (data directly in `/var/lib/postgresql`): the volume is from **16**.

To migrate while keeping the data:

```bash
export COMPOSE_FILE=docker-compose.local.yml
VOLUME=cineclub_cineclub_local_postgres_data
docker compose down
# 1. Dump with a temporary Postgres of the old version over the old volume
#    Volume from 18:
docker run -d --name pg_dump_antigo --env-file .envs/.local/.postgres \
  -v $VOLUME:/var/lib/postgresql postgres:18
#    Volume from 16 (use this one instead of the command above):
# docker run -d --name pg_dump_antigo --env-file .envs/.local/.postgres \
#   -e PGDATA=/var/lib/postgresql -v $VOLUME:/var/lib/postgresql postgres:16
docker exec pg_dump_antigo pg_isready   # repeat until it answers "accepting connections"
docker exec pg_dump_antigo pg_dumpall -U <POSTGRES_USER> > backup_pg.sql
docker rm -f pg_dump_antigo
# 2. Recreate only the database volume (deletes the old data; check the backup first)
docker volume rm $VOLUME
docker compose up -d postgres
# 3. Restore before starting Django ("already exists" errors are expected)
docker compose exec -T postgres psql -U <POSTGRES_USER> -d postgres < backup_pg.sql
docker compose up -d
```

If you don't need the data, just run `docker compose down -v`, then `up -d` and `migrate`.

In production the procedure is the same, with `COMPOSE_FILE=docker-compose.production.yml`, `.envs/.production/.postgres` and the `cineclub_production_postgres_data` volume (check the name with `docker volume ls`). Take a backup first with `docker compose exec postgres backup`.

Dependabot no longer proposes major Postgres version bumps (see `.github/dependabot.yml`). To upgrade, change the version in `compose/production/postgres/Dockerfile` by hand and follow the steps above.

### `make` shortcuts

`make` ships with macOS and Linux, nothing to install. From the project root:

```bash
make local              # checks Docker and TMDB, builds, starts, migrates and loads the demo if the database is empty
make                    # lists every command
make logs s=django      # logs for one service
make monitoring         # also starts Prometheus and Grafana
make down               # stops the containers (keeps the database)
make test a="films -x"  # tests with pytest arguments
make manage a=createsuperuser
```

## Tests

```bash
make test
# or
docker compose run --rm django pytest
```

The tests cover models, views and the API of every app. TMDB calls are mocked with `pytest-mock`, so the suite runs without internet access and without a TMDB key.

## Site routes

| Route | Description |
|---|---|
| `/` | Feed with the top 10 as stories and the recommendations |
| `/accounts/login/` | Log in and sign up |
| `/accounts/perfil/<username>/` | Profile, recommendations, edit profile, follow |
| `/indicar/` | New recommendation (TMDB search) |
| `/filmes/<media_type>/<tmdb_id>/` | Movie/show details, rating, where to watch |
| `/filmes/<media_type>/<tmdb_id>/forum/` | Movie/show forum |
| `/lista/` and `/lista/assistidos/` | Titles to watch and already watched |
| `/mensagens/` and `/mensagens/<id>/` | Private chat |
| `/notificacoes/` | Notifications |
| `/posts/<id>/` | One recommendation |
| `/accounts/conta/atividade/` | Logins and changes on my account |
| `/accounts/conta/privacidade/` | Who can message me and blocked users |
| `/admcc/monitoramento/` | Monitoring panel |
| `/healthz/`, `/readyz/`, `/metrics` | Health and metrics, for tools |
| `/admcc/` | Django admin |

## Audit and traceability

CineClub records logins, account and permission changes, deletions, refusals (`403` and `429`) and everything done in the admin. Only the superadmin can see the trail. Details, sources and operation are in [docs/auditoria.md](docs/auditoria.md) (in Portuguese).

- **One id per request**: every response carries `X-Request-ID`, which is also stored in the audit events and shown on the 500 page.
- **Append-only**: PostgreSQL refuses to change or delete an event, and events are chained with HMAC; `make manage a=audit_verify` reports any tampering.
- **Privacy**: passwords, texts and messages are never stored, and emails are masked. Events are kept for six months (`make manage a=audit_purge` discards expired ones).
- **Transparency**: people see the logins and changes on their own account at `/accounts/conta/atividade/`.
- **Search**: "Eventos de auditoria" in the admin, read-only, with filters, search by request id and CSV export.

## Monitoring

Details in [docs/monitoramento.md](docs/monitoramento.md) (in Portuguese).

- **Panel** at `/admcc/monitoramento/`: state of the database, cache, real time and TMDB, pending migrations, logins, failures, refusals and the audit check. Only the superadmin can open it.
- **Logs** in JSON in production, one line per request, with the `X-Request-ID`, the duration and the number of database queries. The access log keeps the route pattern instead of the path, which may contain tokens.
- **Metrics** at `/metrics`, in Prometheus format. They require `DJANGO_METRICS_TOKEN`; without it, the answer is `404`.
- **Health**: `/healthz/` tells whether the container is alive; `/readyz/`, whether the database, cache and real time respond.
- **Prometheus and Grafana**, optional, with alerts and a ready-made dashboard: `make monitoring` and <http://localhost:3000/d/cineclub>.

## Sign-up and login

There is a single account flow, in the `accounts` app:

- **Site:** `/accounts/login/` has the "Entrar" (email + password) and "Criar conta" (name, username, email and password) tabs. The session is Django's; logout is a `POST` to `/accounts/logout/`. Pages that require login redirect here with `?next=` and return to the requested page after logging in.
- **API:** `POST /api/v1/auth/register/` creates the account and `POST /api/v1/auth/token/` returns the JWT pair (details below).

Both sides follow the same rules: same required fields, email and username unique regardless of case, the same rate limit, and the `DJANGO_ACCOUNT_ALLOW_REGISTRATION=False` variable closes sign-up on both. There is no social login.

**Activation by code.** A new account can only log in after confirming the email with a 6-digit code, on the page shown after sign-up or through `POST /api/v1/auth/activate/`. A sign-up not confirmed within 48 hours frees the email and the username. An account disabled by the administration cannot reactivate itself.

**Password reset.** "Esqueci minha senha" (`/accounts/conta/recuperar-senha/`) sends a code to the registered email; with it, the person sets a new password, other devices are logged out and an email reports the change. The page answers the same whether or not the account exists.

The code lasts 15 minutes, allows 5 attempts and works only once; each account gets at most 5 per hour and 10 per day. The database keeps only its HMAC. The rules are in `accounts/codes.py`.

**Emails.** Locally, they go to Mailpit, at **http://localhost:8026**, and never leave your computer. To receive them in a real inbox, copy `.envs/.local/.email.example` to `.envs/.local/.email` (kept out of git) and fill in your SMTP server. In production, set `DJANGO_EMAIL_*`: without it nobody can activate an account.

The profile ("Editar perfil") links to **change the password** (`/accounts/conta/senha/`) and **delete the account** (`/accounts/conta/excluir/`, asks for the password and removes the profile, recommendations, comments, forum messages, scores and list). Changing the password or deleting the account invalidates the API refresh tokens. Admin accounts are created with `python manage.py createsuperuser` and log in at `/admcc/`.

The account routes that came with cookiecutter (`/allauth/`, `/users/`, `/api/users/` and `/api/auth-token/`) were removed (#105).

## REST API

JWT authentication: log in at `/api/v1/auth/token/` and send `Authorization: Bearer <access>` on the other calls.

As on the site, users, posts and comments are only shown to logged-in users (`401` without a token). Only the movie routes (TMDB data) and the average score stay open.

The whole API is rate limited (`429`): 60/min per IP when logged out and 300/min per user. Routes that call TMDB (search, details, streaming and rankings) allow 30/min; creating a recommendation, comment or forum message, 20/min; liking, resharing, rating, saving and following, 60/min. The site uses the same rates. Variables: `DJANGO_THROTTLE_ANON`, `DJANGO_THROTTLE_USER`, `DJANGO_THROTTLE_TMDB`, `DJANGO_THROTTLE_CONTENT` and `DJANGO_THROTTLE_ACTIONS`.

Login and sign-up are rate-limited per IP (`429 Too Many Requests`): 10 logins per minute, 10 sign-ups per hour, and a 15-minute lockout after 5 wrong passwords for the same email. Site login follows the same rules. The values can be changed through the `DJANGO_THROTTLE_LOGIN`, `DJANGO_THROTTLE_REGISTER`, `DJANGO_LOGIN_FAILURE_LIMIT` and `DJANGO_LOGIN_FAILURE_WINDOW` variables.

| Route | Description |
|---|---|
| `POST /api/v1/auth/register/` | Create an account and receive the code by email |
| `POST /api/v1/auth/activate/` | Activate the account (`email`, `code`) |
| `POST /api/v1/auth/activate/resend/` | Get another activation code (`email`) |
| `POST /api/v1/auth/token/` | Log in (email + password) → JWT token pair |
| `POST /api/v1/auth/token/refresh/` | Refresh the access token (the old refresh token is invalidated) |
| `POST /api/v1/auth/logout/` | Log out: invalidates the refresh token sent in `{"refresh": ...}` |
| `GET /api/v1/auth/me/` | Authenticated user's data (includes the email) |
| `PATCH /api/v1/auth/me/` | Edit name, bio and photo (`multipart` for the photo; `avatar: null` removes it) |
| `DELETE /api/v1/auth/me/` | Delete the account and its data (body `{"password": ...}`) |
| `POST /api/v1/auth/password/` | Change the password (`old_password`, `new_password`); invalidates the refresh tokens |
| `POST /api/v1/auth/password/reset/` | Get the code to set a new password (`email`) |
| `POST /api/v1/auth/password/reset/confirm/` | Set the new password (`email`, `code`, `new_password`) |
| `GET /api/v1/users/search/?q=` | Search users (no email) |
| `GET /api/v1/users/<username>/` | A user's profile (no email) |
| `POST/DELETE /api/v1/users/id/<id>/follow/` | Follow / unfollow |
| `GET/POST /api/v1/posts/` | Everyone's timeline / create a recommendation (`tmdb_id`, `media_type` and a `comment` of up to 1000 characters; title and poster come from TMDB) |
| `GET /api/v1/feed/` | Authenticated user's feed (posts from people they follow and the ones those people reshared, with `recommended_by`) |
| `POST /api/v1/posts/<id>/like/` | Like / unlike |
| `POST /api/v1/posts/<id>/recommend/` | Reshare / undo (toggle; your own post returns 400) |
| `GET/DELETE /api/v1/posts/<id>/` | One recommendation / delete it (author only) |
| `GET/POST /api/v1/posts/<id>/comments/` | Comments |
| `GET/DELETE /api/v1/posts/<id>/comments/<comment_id>/` | One comment / delete it (comment author or post owner) |
| `GET/POST /api/v1/conversations/` | Inbox / open a conversation (`{"username": ...}`; respects the recipient's privacy) |
| `GET/DELETE /api/v1/conversations/<id>/` | One conversation / delete it for you only |
| `GET/POST /api/v1/conversations/<id>/messages/` | Messages (`?before=<id>` pages back, `?after=<id>` catches up) / send text, a title (`tmdb_id` + `media_type`, confirmed on TMDB) or a post (`post_id`), with an optional `client_id` |
| `DELETE /api/v1/conversations/<id>/messages/<message_id>/` | Delete for everyone (sender only) |
| `POST /api/v1/conversations/<id>/read/` | Mark as read up to `message_id` |
| `GET /api/v1/conversations/recipients/?q=` | Who you can send a recommendation to |
| `GET /api/v1/notifications/` | Notifications, newest first |
| `GET /api/v1/notifications/unread/` | Unread notifications and conversations |
| `POST /api/v1/notifications/read/` | Mark as read (`ids`, or all) |
| `POST /api/v1/realtime/ticket/` | Single-use ticket to open `wss://<host>/ws/?ticket=...` |
| `POST/DELETE /api/v1/users/id/<id>/block/` | Block / unblock |
| `GET /api/v1/auth/activity/` | Logins and changes on my account |
| `GET/PATCH /api/v1/auth/privacy/` | Who can message me (`everyone`, `following`, `nobody`) |
| `GET /api/v1/films/search/?q=&type=` | Search movies/shows on TMDB |
| `GET /api/v1/films/<media_type>/<id>/` | Title details |
| `GET /api/v1/films/rankings/<category>/` | Rankings (`movies`, `series`, `world`, `upcoming`, `app`, `rated`) |
| `GET /api/v1/streaming/<media_type>/<id>/` | Where to watch |
| `POST /api/v1/ratings/` | Rate |
| `GET /api/v1/ratings/<id>/` | Average score |
| `GET /api/v1/ratings/<id>/me/` | My score |

Interactive documentation: **Swagger** at `/api/docs/` and **Redoc** at `/api/redoc/`.

```bash
curl -X POST http://localhost:8000/api/v1/auth/token/ \
  -H "Content-Type: application/json" \
  -d '{"email": "demo@cineclub.com", "password": "cineclub123"}'
```

## Git workflow

- `main`: stable version, presented to the evaluation panel.
- `develop`: integration; every new branch starts here.
- `feature/<name>`, `fix/<name>`, `docs/<name>`, `chore/<name>`: one per task, merged into `develop` through a Pull Request after CI passes.
- CI (GitHub Actions) runs pre-commit and the tests on every PR and push to `develop` and `main`.

## Deployment

Planned for **AWS**, on an EC2 instance with `docker-compose.production.yml` (Django with Gunicorn, the WebSocket service with Uvicorn, PostgreSQL, Redis, Nginx for media and Traefik with HTTPS through Let's Encrypt).

1. Copy the templates and fill them in (the files without `.example` are never version-controlled):

   ```bash
   for f in .envs/.production/.*.example; do cp -n "$f" "${f%.example}"; done
   ```

   - `.django`: a new `DJANGO_SECRET_KEY`, `DJANGO_ADMIN_URL`, the domain in `DJANGO_ALLOWED_HOSTS` (required), `TMDB_READ_ACCESS_TOKEN` and the SMTP server in `DJANGO_EMAIL_*`. Without SMTP, the codes only go to the container log and nobody can sign up.
   - `.postgres`: database user and password.
   - `.metrics`: the `/metrics` token. `.grafana`: the Grafana password, only if you turn monitoring on (`--profile monitoring`).
   - `.traefik`: `CINECLUB_DOMAIN`, the domain without `www.`, used by the Traefik routes and the certificate.

2. Start it with `docker compose -f docker-compose.production.yml up -d --build`, then apply the migrations with `manage.py`'s `migrate` command inside the `django` container (`docker compose -f docker-compose.production.yml run --rm django python manage.py migrate`).

Every service has `restart: unless-stopped` (it comes back after the instance reboots) and a healthcheck: Django only starts once Postgres and Redis are healthy, and Traefik only after Django (`/healthz/` checks the database). Gunicorn runs `WEB_CONCURRENCY` workers (default 2 × CPUs + 1) with `GUNICORN_TIMEOUT` (30 s), in `config/gunicorn_conf.py`. CI builds the production image on every PR.

The `websocket` service uses the same image and runs `compose/production/django/start-websocket` (Uvicorn, `WEBSOCKET_WORKERS` workers, default 2, with WebSocket pings every 20 s); Traefik sends `wss://<domain>/ws/` to it. Message sending is limited by `DJANGO_THROTTLE_MESSAGES` (default 40/min).

## License

MIT. Movie and show data provided by TMDB; this product uses the TMDB API but is not endorsed or certified by TMDB.
