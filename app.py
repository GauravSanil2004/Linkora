import os
from datetime import datetime, timedelta, timezone
from flask import Flask, abort, jsonify, redirect, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix
import db
from cache import make_cache
from utils import is_valid_alias, is_valid_url

MAX_EXPIRY_HOURS = 8760

def _parse(ts):
    if not ts: return None
    try:
        dt = datetime.fromisoformat(ts)
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
    except Exception:
        return None

def _is_expired(exp):
    dt = _parse(exp)
    return dt is not None and dt <= datetime.now(timezone.utc)

def _error(msg, status):
    return jsonify(error=msg), status

def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        DATABASE=os.environ.get("DATABASE", "shortener.db"),
        REDIS_URL=os.environ.get("REDIS_URL"),
        BASE_URL=os.environ.get("BASE_URL"),
        RATE_LIMIT=int(os.environ.get("RATE_LIMIT", 10)),
        RATE_WINDOW=int(os.environ.get("RATE_WINDOW", 60)),
        CACHE_TTL=int(os.environ.get("CACHE_TTL", 3600)),
        TRUST_PROXY=os.environ.get("TRUST_PROXY", "").lower() in {"1", "true", "yes"},
        MAX_CONTENT_LENGTH=16 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    if app.config["TRUST_PROXY"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    app.cache = make_cache(app.config["REDIS_URL"])
    db.init_app(app)

    @app.after_request
    def sec_headers(res):
        res.headers.setdefault("X-Content-Type-Options", "nosniff")
        res.headers.setdefault("X-Frame-Options", "DENY")
        res.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.path == "/" or request.path.startswith("/api/"):
            res.headers.setdefault("Cache-Control", "no-store")
        return res

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/health")
    def health():
        try:
            db.get_db().execute("SELECT 1").fetchone()
            return jsonify(status="ok", database="ok"), 200
        except Exception:
            return jsonify(status="error", database="unavailable"), 503

    @app.post("/api/shorten")
    def shorten():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return _error('Send JSON body like {"url": "..."}', 400)
        
        url = str(data.get("url") or "").strip()
        if not is_valid_url(url):
            return _error("Invalid http(s) URL.", 400)

        alias = (str(data.get("alias")).strip() if data.get("alias") else None)
        if alias and not is_valid_alias(alias):
            return _error("Invalid alias format.", 400)

        expires_at = None
        if (hours := data.get("expires_in_hours")) is not None and hours != "":
            try:
                hours = float(hours)
            except ValueError:
                return _error("expires_in_hours must be a number.", 400)
            if not 0 < hours <= MAX_EXPIRY_HOURS:
                return _error("Invalid expiry range.", 400)
            expires_at = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat(timespec="seconds")

        ip = request.remote_addr or "unknown"
        allowed, retry_after = app.cache.hit(f"rl:{ip}", app.config["RATE_LIMIT"], app.config["RATE_WINDOW"])
        if not allowed:
            res = _error("Rate limit exceeded.", 429)
            res[0].headers["Retry-After"] = str(retry_after)
            return res

        if not (code := db.create_url(url, alias, expires_at)):
            return _error("Alias already taken.", 409)

        base = (app.config["BASE_URL"] or request.host_url).rstrip("/")
        return jsonify(code=code, short_url=f"{base}/{code}", original_url=url, expires_at=expires_at), 201

    @app.get("/api/stats/<string:code>")
    def stats(code):
        return jsonify(res) if (res := db.get_stats(code)) else _error("Link not found.", 404)

    @app.get("/<string:code>")
    def follow(code):
        key = f"url:{code}"
        if not (entry := app.cache.get(key)):
            if not (row := db.get_url(code)):
                abort(404)
            entry = {"id": row["id"], "url": row["original_url"], "expires_at": row["expires_at"]}
            if not _is_expired(entry["expires_at"]):
                ttl = app.config["CACHE_TTL"]
                if (exp := _parse(entry["expires_at"])):
                    ttl = min(ttl, max(1, int((exp - datetime.now(timezone.utc)).total_seconds())))
                app.cache.set(key, entry, ttl)

        if _is_expired(entry.get("expires_at")):
            app.cache.delete(key)
            return _error("Link expired.", 410)

        db.record_click(entry["id"], request.referrer, request.user_agent.string)
        return redirect(entry["url"], code=302)

    @app.errorhandler(404)
    def not_found(e):
        return _error("Not found.", 404) if request.path.startswith("/api/") else (render_template("not_found.html"), 404)

    @app.errorhandler(413)
    def too_large(e):
        return _error("Payload too large.", 413)

    return app

if __name__ == "__main__":
    create_app().run(debug=os.environ.get("FLASK_DEBUG") == "1")