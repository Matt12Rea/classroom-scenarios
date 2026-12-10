"""Central configuration. Every value can be overridden with an environment
variable (or a .env file loaded by your process manager)."""
import logging
import os
import secrets
import sys

log = logging.getLogger("aicss")

# "production" turns on the safety checks below (required SECRET_KEY, HTTPS
# redirect, HSTS). Anything else is treated as development.
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
IS_PROD = APP_ENV == "production"


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


# ---- database -------------------------------------------------------------
# SQLite for development. For production point this at PostgreSQL, e.g.
#   postgresql+psycopg://user:pass@localhost/aicss
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./classroom.db")
# Hosting providers (Render, Railway, Heroku…) hand out "postgres://" URLs.
# SQLAlchemy needs the driver named explicitly.
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgres://"):]
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgresql://"):]

# ---- auth -----------------------------------------------------------------
SECRET_KEY = os.getenv("SECRET_KEY") or ""
if IS_PROD and len(SECRET_KEY) < 32:
    sys.exit("SECRET_KEY must be set to a random value of at least 32 characters when APP_ENV=production. "
             "Generate one with: python -c \"import secrets;print(secrets.token_urlsafe(48))\"")
if not SECRET_KEY:
    SECRET_KEY = secrets.token_urlsafe(48)
    log.warning("SECRET_KEY not set: using a random key. Everyone is logged out on restart.")
SESSION_TIMEOUT_MINUTES = int(os.getenv("SESSION_TIMEOUT_MINUTES", "60"))   # NFR-5.3.5
# Longest a sign-in lasts, however active the person is. Activity keeps a session alive
# (SESSION_TIMEOUT_MINUTES at a time) only up to this many hours after the password was typed.
SESSION_MAX_HOURS = float(os.getenv("SESSION_MAX_HOURS", "12"))
PASSWORD_MIN_LENGTH = int(os.getenv("PASSWORD_MIN_LENGTH", "8"))
LOGIN_RATE_LIMIT = (8, 300)          # 8 attempts per 5 minutes per email+IP
PASSWORD_CHANGE_RATE_LIMIT = (5, 900)   # 5 password changes (each checks the current one) per 15 minutes
REPORT_RATE_LIMIT = (10, 3600)          # 10 "report this" submissions per hour per account
# Failed sign-ins from one address across *all* emails (stops one machine trying password
# after password on many accounts). Only failures count, so a whole campus behind one
# address can still sign in normally.
LOGIN_IP_FAILURE_LIMIT = (int(os.getenv("LOGIN_IP_FAILURE_LIMIT", "20")), 300)

# IT support resets per IT account per hour. Each reset signs someone out and sends them
# an email, so this stops a mistaken script (or a misused account) emailing everyone.
PASSWORD_RESET_RATE_LIMIT = (int(os.getenv("PASSWORD_RESET_RATE_LIMIT", "30")), 3600)

# ---- email ------------------------------------------------------------------
# Used only to send a temporary password, after IT support resets one, to the account's
# own address. Without email, IT support can't reset passwords (see mailer.py).
SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_STARTTLS = _bool("SMTP_STARTTLS", True)     # port 587
SMTP_SSL = _bool("SMTP_SSL", False)              # port 465
SMTP_TIMEOUT = float(os.getenv("SMTP_TIMEOUT", "15"))
MAIL_FROM = os.getenv("MAIL_FROM", "").strip() or (f"Scenarium <{SMTP_USER}>" if "@" in SMTP_USER else
                                                     "Scenarium <no-reply@localhost>")
# smtp | console (development only) | memory (tests) | none
MAIL_BACKEND = os.getenv("MAIL_BACKEND", "smtp" if SMTP_HOST else "none").strip().lower()

# ---- first administrator ----------------------------------------------------
# On a hosted service with no shell access, set these once. On start-up, if the
# database has no administrator yet, this account is created. ADMIN_PASSWORD is
# temporary: the admin must choose a new one at first sign-in.
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
# Emergency reset: when true, the ADMIN_EMAIL account's password is set back to
# ADMIN_PASSWORD on every start. Turn it on, restart, sign in, then turn it off.
ADMIN_RESET_PASSWORD = _bool("ADMIN_RESET_PASSWORD", False)

# ---- demo data --------------------------------------------------------------
# LOAD_DEMO_DATA=true adds sample accounts for every role, classes, scenarios and
# activity on start-up (once). For showing the site to people, not for real use.
LOAD_DEMO_DATA = _bool("LOAD_DEMO_DATA", False)
# The demo password comes from DEMO_PASSWORD (read by seed.py; default demo-pass-1).

# ---- AI engine ------------------------------------------------------------
# These environment values are the defaults. An administrator can override the
# key, model and mode from Admin > AI connection without redeploying; those
# overrides are stored encrypted in the database (see settings_store.py).
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
# "claude" uses the real API. "mock" returns canned in-character lines so the app
# can be demoed and tested without an API key (or any cost). Leave unset to use
# Claude whenever a key is available (from the environment or the dashboard).
AI_MODE = os.getenv("AI_MODE", "").strip().lower()
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-haiku-5-5")        # dialogue
CLAUDE_REVIEW_MODEL = os.getenv("CLAUDE_REVIEW_MODEL", "")           # safety review + debrief ("" = same)
AI_MAX_RETRIES = int(os.getenv("AI_MAX_RETRIES", "2"))               # SDK retries 429/5xx with backoff
# Models offered in the admin dropdown. Any model id can still be typed in.
CLAUDE_MODELS = [m.strip() for m in os.getenv(
    "CLAUDE_MODELS", "claude-haiku-5-5,claude-sonnet-5-5,claude-opus-5-5").split(",") if m.strip()]
MAX_OUTPUT_TOKENS = int(os.getenv("MAX_OUTPUT_TOKENS", "300"))
AI_TIMEOUT_SECONDS = float(os.getenv("AI_TIMEOUT_SECONDS", "20"))
SLOW_AI_SECONDS = float(os.getenv("SLOW_AI_SECONDS", "2"))            # NFR-5.1.6
HISTORY_TURNS = int(os.getenv("HISTORY_TURNS", "10"))
MAX_INPUT_CHARS = int(os.getenv("MAX_INPUT_CHARS", "1500"))
# Test-only switch: lets the test suite make the demo engine fail on purpose (a message
# containing "fail_ai"). Never set it on a real site.
AI_TEST_HOOKS = _bool("AI_TEST_HOOKS", False)
TURN_RATE_LIMIT = (10, 60)           # 10 AI turns per minute per user
# How sure the scene judge must be (0-1) before a scene moves on from what the
# student said. Higher keeps students in a scene longer; scenes still wrap up at
# their message limit.
JUDGE_CONFIDENCE = float(os.getenv("JUDGE_CONFIDENCE", "0.6"))

# Second-opinion safety review of each exchange by Claude, run in the background
# after the reply is sent, so it adds no latency for the student.
MODERATION_AI_REVIEW = _bool("MODERATION_AI_REVIEW", True)
# Number of auto-flags in one session before the session is escalated to "high".
ESCALATE_AFTER_FLAGS = int(os.getenv("ESCALATE_AFTER_FLAGS", "3"))
# After this many of a student's messages in one session are flagged (baiting the AI,
# abuse, etc.; not self-harm), the session is paused until an administrator resumes
# it. 0 turns automatic pausing off.
AUTO_PAUSE_AFTER_FLAGS = int(os.getenv("AUTO_PAUSE_AFTER_FLAGS", "3"))

# ---- web ------------------------------------------------------------------
# The public address of the site, e.g. https://scenarios.youruniversity.edu
PUBLIC_URL = os.getenv("PUBLIC_URL", "").rstrip("/")
# The site and its API are served from the same address, so cross-origin access
# is only needed for the Vite dev server.
CORS_ORIGINS = [o.strip() for o in os.getenv(
    "CORS_ORIGINS", "" if IS_PROD else "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]
# Redirect plain-HTTP requests to HTTPS and send HSTS (SRS 2.4, 4.4, NFR-5.3.3).
# Relies on the reverse proxy's X-Forwarded-Proto header (uvicorn --proxy-headers).
FORCE_HTTPS = _bool("FORCE_HTTPS", IS_PROD)
# How many reverse proxies stand between visitors and this app (Caddy in
# docker-compose: 1). Each proxy adds the address it received the request from to the
# end of X-Forwarded-For, so the real visitor is that many entries from the end;
# anything earlier in the header was written by the visitor and can't be trusted.
# 0 uses the connection's own address (no proxy, e.g. development). If your host
# puts more than one proxy in front of the app, raise this, then sign in and check
# that the audit log shows your real address.
TRUSTED_PROXY_HOPS = int(os.getenv("TRUSTED_PROXY_HOPS", "1" if IS_PROD else "0"))
# "memory" is fine for one process. "db" shares limits across several workers or servers.
RATE_LIMIT_BACKEND = os.getenv("RATE_LIMIT_BACKEND", "db" if IS_PROD else "memory")
FRONTEND_DIST = os.getenv("FRONTEND_DIST", os.path.join(
    os.path.dirname(__file__), "..", "..", "frontend", "dist"))
