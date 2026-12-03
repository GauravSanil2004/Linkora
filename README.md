# Linkora — URL Shortener & Click Analytics

A polished URL-shortening web app built with **Python, Flask, SQLite, optional Redis, HTML, CSS and JavaScript**. Create short links, use custom aliases, set expiration times, and inspect click activity.

## Features

- Shorten absolute `http://` and `https://` URLs.
- Generate unique Base62 short codes or choose a custom alias.
- Optional expiration (up to 365 days).
- 302 redirects so repeat visits continue to be counted.
- Click count, daily click history and top referrers.
- Cache-aside redirect lookup with Redis; in-memory fallback when Redis is not configured or unavailable.
- Per-IP fixed-window rate limiting for link creation.
- Responsive interface with copy actions, recent-link history and per-link analytics.
- SQLite foreign keys, indexes, WAL mode and parameterized queries.
- Automated tests, Docker setup and GitHub Actions workflow.

## Requirements

- Python 3.10 or newer
- pip
- Redis is optional for local development. Without Redis, the app uses an in-process cache.
- Docker Desktop is optional if you prefer the container setup.

## Run on Windows (PowerShell)

Open this folder in VS Code, then run:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python app.py
```

If PowerShell blocks virtual-environment activation, run this once in the current terminal:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.venv\Scripts\Activate.ps1
```

Open `http://127.0.0.1:5000`.

## Run on macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python app.py
```

## Run tests

```bash
pytest -v
```

Tests use temporary SQLite databases and do not require a separate Redis server. Redis-specific behaviour falls back safely when Redis is not available; the test suite primarily exercises the application using the in-memory cache.

## Run with Docker Compose

```bash
docker compose up --build
```

Then open `http://localhost:8000`. Compose starts the Flask/Gunicorn service and Redis. Data is persisted in the `dbdata` Docker volume.

To stop the services:

```bash
docker compose down
```

To also delete the persisted database volume (this permanently deletes its data):

```bash
docker compose down -v
```

## API

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/shorten` | Create a short link |
| `GET` | `/<code>` | Redirect to the destination (302) |
| `GET` | `/api/stats/<code>` | Return click analytics |
| `GET` | `/health` | Check application and database health |

### Create a short link

```bash
curl -X POST http://127.0.0.1:5000/api/shorten \
  -H "Content-Type: application/json" \
  -d '{"url":"https://example.com/a/long/path","alias":"my-link","expires_in_hours":24}'
```

Example response (`201 Created`):

```json
{
  "code": "my-link",
  "short_url": "http://127.0.0.1:5000/my-link",
  "original_url": "https://example.com/a/long/path",
  "expires_at": "2026-11-08T16:00:00+00:00"
}
```

`alias` and `expires_in_hours` are optional. Expiration can be any positive number up to 8760 hours.

### Response codes

| Code | Meaning |
|---|---|
| 201 | Link created |
| 400 | Invalid request, URL, alias or expiry |
| 404 | Short code does not exist |
| 409 | Custom alias already exists |
| 410 | Short link has expired |
| 413 | Request body is too large |
| 429 | Creation rate limit exceeded; see `Retry-After` |
| 503 | Health check cannot reach the database |

## Configuration

Set environment variables before starting the app. Defaults are suitable for local development.

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE` | `shortener.db` | SQLite database file path |
| `REDIS_URL` | unset | Redis URL, e.g. `redis://localhost:6379/0`; unset uses in-memory cache |
| `BASE_URL` | request host | Canonical public base URL used to build returned short URLs |
| `RATE_LIMIT` | `10` | Allowed link creations per IP per window |
| `RATE_WINDOW` | `60` | Rate-limit window in seconds |
| `CACHE_TTL` | `3600` | Maximum redirect-cache lifetime in seconds |
| `TRUST_PROXY` | unset | Set to `1` only behind a trusted reverse proxy |
| `FLASK_DEBUG` | unset | Set to `1` for local debugging only; never enable in production |

For a public deployment, set `BASE_URL` to your actual HTTPS domain. Do not rely on arbitrary incoming Host headers for canonical links. Set `TRUST_PROXY=1` only if a trusted proxy sanitizes forwarded headers.

## Project structure

```text
url-shortener/
├── app.py                  # Flask routes and app factory
├── db.py                   # SQLite schema and queries
├── cache.py                # Redis and in-memory cache/rate limiter
├── utils.py                # URL, alias and Base62 helpers
├── templates/
│   ├── index.html          # Main Linkora interface
│   └── not_found.html      # Friendly unknown-link page
├── static/
│   ├── app.js              # Form, history, copy and analytics interactions
│   └── styles.css          # Responsive visual system
├── tests/
│   └── test_app.py
├── Dockerfile
├── docker-compose.yml
└── .github/workflows/ci.yml
```

## Design notes and known limitations

- **Base62 codes:** generated from the SQLite row ID plus an offset. This guarantees uniqueness but makes generated codes sequential and guessable. Do not treat short links as access-control tokens.
- **302 redirects:** chosen instead of 301 because browsers may cache permanent redirects and bypass future click tracking.
- **Cache-aside:** redirect lookups check cache first and then SQLite. The cache TTL is capped by the link's expiration.
- **Rate limiting:** fixed-window counters are intentionally simple; a burst can happen across adjacent window boundaries. Redis is recommended for multiple app workers/instances because the in-memory fallback is per process.
- **Recent links:** the browser stores the last 12 created links in `localStorage` on that device. There are no user accounts or cross-device sync.
- **Analytics privacy:** referrer and user-agent strings are stored to provide basic analytics. Add a privacy notice and retention policy before operating this as a public service.
- **Abuse prevention:** public URL shorteners can be misused for phishing and spam. Before public launch, add abuse reporting, destination scanning/moderation, domain blocklists, monitoring and an operational takedown process.
- **Scale:** click events are written synchronously to SQLite. For substantial traffic, move to PostgreSQL and queue click events for background processing.

## Before production deployment

1. Use HTTPS and configure `BASE_URL` with the canonical domain.
2. Use Redis shared by all workers for consistent caching and rate limits.
3. Add abuse reporting, moderation and a published acceptable-use policy.
4. Add analytics retention controls and a privacy notice.
5. Back up the database and monitor error rates, latency and storage.
6. Consider random, non-sequential codes if link enumeration is a concern.

## License

Add a license file before publishing if you want others to reuse this project. Choose a license you are comfortable with.
