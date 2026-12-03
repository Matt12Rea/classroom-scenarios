"""Passwords, login tokens, role checks and rate limiting."""
import base64
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import config
from .database import get_db
from .models import User

# ---------------------------------------------------------------- passwords --
# PBKDF2-HMAC-SHA256 with 600k iterations (OWASP 2023+ guidance, NFR-5.3.4).
# Standard library only, so there is no native dependency to install.
_ITER = 600_000


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITER)
    return f"pbkdf2_sha256${_ITER}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters, salt, digest = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt), int(iters))
        return hmac.compare_digest(dk, base64.b64decode(digest))
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = hash_password(secrets.token_hex(8))


def check_login(db: Session, email: str, password: str) -> User | None:
    user = db.query(User).filter(User.email == email.strip().lower()).first()
    if not user:
        verify_password(password, _DUMMY_HASH)   # same timing whether or not the email exists
        return None
    return user if verify_password(password, user.password_hash) else None


# The words behind most guessed passwords. A password that is one of these with
# numbers or symbols added ("password1", "Welcome2024!") is refused.
_COMMON_WORDS = frozenset("""
password passw0rd passwd qwerty qwertyuiop asdfgh asdfghjkl zxcvbnm abc abcdef abcdefg letmein welcome
iloveyou admin administrator login master monkey dragon football baseball basketball soccer hockey
sunshine princess shadow superman batman trustno1 freedom whatever starwars summer winter spring autumn
fall secret changeme default student teacher school college university campus classroom scenario
scenarios hello helloworld test testing guest user qazwsx michael jennifer jordan charlie computer
""".split())


def validate_new_password(pw: str):
    if len(pw) < config.PASSWORD_MIN_LENGTH:
        raise HTTPException(422, f"Password must be at least {config.PASSWORD_MIN_LENGTH} characters.")
    if pw.isalpha() or pw.isdigit():
        raise HTTPException(422, "Password must mix letters with numbers or symbols.")
    core = "".join(ch for ch in pw.lower() if ch.isalpha())
    if core in _COMMON_WORDS or len(set(pw.lower())) <= 2:
        raise HTTPException(422, "That password is too easy to guess. Try a few unrelated words, "
                                 "or a longer phrase.")


def temp_password() -> str:
    return "-".join(secrets.token_hex(2) for _ in range(3))   # e.g. 3f2a-91bc-07de


# ------------------------------------------------------------------- tokens --
def create_token(user: User, signed_in_at: int | None = None) -> tuple[str, datetime]:
    """A login token. `signed_in_at` (unix seconds) is when the person last typed their
    password; refreshing a token keeps it, so a session can be kept alive by activity
    only up to SESSION_MAX_HOURS after sign-in."""
    now_ = datetime.now(timezone.utc)
    at = int(signed_in_at if signed_in_at is not None else now_.timestamp())
    exp = now_ + timedelta(minutes=config.SESSION_TIMEOUT_MINUTES)
    hard_stop = datetime.fromtimestamp(at, timezone.utc) + timedelta(hours=config.SESSION_MAX_HOURS)
    exp = min(exp, hard_stop)
    token = jwt.encode({"sub": str(user.id), "role": user.role, "tv": user.token_version,
                        "at": at, "exp": exp}, config.SECRET_KEY, algorithm="HS256")
    return token, exp


def token_signed_in_at(request: Request) -> int | None:
    """The sign-in time carried by the request's (already verified) token, if any."""
    token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    try:
        at = jwt.decode(token, config.SECRET_KEY, algorithms=["HS256"]).get("at")
        return int(at) if at is not None else None
    except (jwt.PyJWTError, TypeError, ValueError):
        return None


# What an account still on a temporary password may do: see who it is, keep its
# session alive, and choose a new password. Everything else waits until it has.
_ALLOWED_BEFORE_PASSWORD_CHANGE = {"/api/auth/me", "/api/auth/refresh", "/api/auth/password",
                                   "/api/auth/logout"}


def current_user(request: Request, authorization: str = Header(default=""),
                 db: Session = Depends(get_db)) -> User:
    """Replaces the old 'student:42' placeholder. The token is signed, expires,
    and is re-checked against the database on every request so a disabled account
    or changed password locks the user out immediately."""
    token = authorization.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(401, "Please sign in.")
    try:
        data = jwt.decode(token, config.SECRET_KEY, algorithms=["HS256"])
        user_id = int(data["sub"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Your session expired. Please sign in again.")
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        raise HTTPException(401, "Please sign in.")
    at = data.get("at")
    if isinstance(at, (int, float)) and time.time() - at > config.SESSION_MAX_HOURS * 3600:
        raise HTTPException(401, "Your session expired. Please sign in again.")
    user = db.get(User, user_id)
    if not user or not user.active or user.token_version != data.get("tv"):
        raise HTTPException(401, "Please sign in.")
    # A temporary password must be replaced before the account can do anything else.
    # The sign-in screen enforces this too, but the API must not rely on the browser.
    if user.must_change_password and request.url.path not in _ALLOWED_BEFORE_PASSWORD_CHANGE:
        raise HTTPException(403, "Choose a new password before continuing.")
    return user


def require(*roles: str):
    """Dependency factory: require(“teacher”, “admin”) – REQ-3.6.2 / 3.6.5."""
    def checker(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "You don't have permission to do that. "   # REQ-3.6.6
                                     "Ask an administrator if you need access.")
        return user
    return checker


# ------------------------------------------------------------ rate limiting --
_hits: dict[str, deque] = defaultdict(deque)
_MEMORY_KEEP_SECONDS = 3600      # no window is longer than this
_last_sweep = 0.0


def _sweep_memory(t: float) -> None:
    """Forget keys with no hits in the last hour, so one-off keys (every email typed at
    the sign-in form, every visitor address) don't pile up for the life of the process."""
    global _last_sweep
    if t - _last_sweep < 60:
        return
    _last_sweep = t
    for k in [k for k, q in list(_hits.items()) if not q or q[-1] < t - _MEMORY_KEEP_SECONDS]:
        _hits.pop(k, None)


def _hit_memory(key: str, limit: int, window: int) -> bool:
    t = time.time()
    _sweep_memory(t)
    q = _hits[key]
    while q and q[0] < t - window:
        q.popleft()
    if len(q) >= limit:
        return False
    q.append(t)
    return True


def _hit_db(key: str, limit: int, window: int) -> bool:
    """Shared across processes and servers. Uses its own short transaction so a
    failed request never rolls back the count."""
    from .database import SessionLocal
    from .models import RateHit
    t = time.time()
    db = SessionLocal()
    try:
        n = db.scalar(select(func.count(RateHit.id)).where(RateHit.key == key, RateHit.at >= t - window)) or 0
        if n >= limit:
            return False
        db.add(RateHit(key=key, at=t))
        if secrets.randbelow(200) == 0:          # occasional clean-up of old entries
            db.execute(delete(RateHit).where(RateHit.at < t - 3600))
        db.commit()
        return True
    finally:
        db.close()


def count_hit(key: str, window: int) -> None:
    """Record one event against key without checking a limit (see is_locked)."""
    if config.RATE_LIMIT_BACKEND == "db":
        _hit_db(key, 10**9, window)
    else:
        _hit_memory(key, 10**9, window)


def allow(key: str, limit: int, window: int) -> bool:
    """Count one event against key; False once limit is used up (no exception)."""
    return (_hit_db if config.RATE_LIMIT_BACKEND == "db" else _hit_memory)(key, limit, window)


def hit(key: str, limit: int, window: int, message: str):
    ok = (_hit_db if config.RATE_LIMIT_BACKEND == "db" else _hit_memory)(key, limit, window)
    if not ok:
        raise HTTPException(429, message)


def _keys_with_prefix(prefix: str) -> tuple[list[str], list[str]]:
    """Memory keys, and DB keys, that start with prefix."""
    mem = [k for k in list(_hits) if k.startswith(prefix)]
    from .database import SessionLocal
    from .models import RateHit
    db = SessionLocal()
    try:
        dbk = list(db.scalars(select(RateHit.key).where(RateHit.key.startswith(prefix, autoescape=True)).distinct()))
    finally:
        db.close()
    return mem, dbk


def is_locked(prefix: str, limit: int, window: int) -> bool:
    """Has any key starting with prefix used up its limit (e.g. an email locked out of
    signing in from some address)? Used by the IT help desk."""
    t = time.time()
    if config.RATE_LIMIT_BACKEND != "db":
        return any(sum(1 for x in _hits[k] if x >= t - window) >= limit for k in list(_hits) if k.startswith(prefix))
    from .database import SessionLocal
    from .models import RateHit
    db = SessionLocal()
    try:
        return db.scalar(select(func.count()).select_from(
            select(RateHit.key).where(RateHit.key.startswith(prefix, autoescape=True), RateHit.at >= t - window)
            .group_by(RateHit.key).having(func.count(RateHit.id) >= limit).subquery())) > 0
    finally:
        db.close()


def clear_rate_limits(prefix: str) -> int:
    """Forget the attempts counted against keys starting with prefix (e.g. after IT
    support confirms who is locked out). Returns how many keys were cleared."""
    mem, dbk = _keys_with_prefix(prefix)
    for k in mem:
        _hits.pop(k, None)
    if dbk:
        from .database import SessionLocal
        from .models import RateHit
        db = SessionLocal()
        try:
            db.execute(delete(RateHit).where(RateHit.key.startswith(prefix, autoescape=True)))
            db.commit()
        finally:
            db.close()
    return len(set(mem) | set(dbk))


def reset_rate_limits():
    """Used by the tests."""
    _hits.clear()
    from .database import SessionLocal
    from .models import RateHit
    db = SessionLocal()
    try:
        db.execute(delete(RateHit))
        db.commit()
    finally:
        db.close()


def password_check_limit(user: User = Depends(current_user)) -> User:
    """Each check of a typed password costs a deliberately slow hash, so a signed-in account
    must not be able to ask for them without limit (it would tie up the server, and let
    whoever holds a session guess the account's password)."""
    limit, window = config.PASSWORD_CHANGE_RATE_LIMIT
    hit(f"pwcheck:{user.id}", limit, window, "Too many attempts. Wait a few minutes and try again.")
    return user


def turn_rate_limit(user: User = Depends(current_user)) -> User:
    limit, window = config.TURN_RATE_LIMIT
    hit(f"turn:{user.id}", limit, window, "You're sending messages very quickly. Wait a moment and try again.")
    return user


def ip_key(ip: str) -> str:
    """An address as used inside a rate-limit key. IPv6 addresses contain colons, and the
    keys are matched by prefix ("loginip:<address>:"), so "::1" would otherwise also match
    "::1:2". Colons become underscores, which can't appear in an address."""
    return (ip or "?").replace(":", "_")


def client_ip(request: Request) -> str:
    """The visitor's address, for sign-in limits and the audit log.

    Not request.client.host: with --forwarded-allow-ips='*' uvicorn copies the
    *first* X-Forwarded-For entry there, and the visitor can write that entry
    themselves (send "X-Forwarded-For: 1.2.3.4" and each attempt looks like a new
    address). Proxies append, so the trustworthy entry is the one the last of our
    own proxies added: config.TRUSTED_PROXY_HOPS entries from the end."""
    hops = config.TRUSTED_PROXY_HOPS
    if hops > 0:
        chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if len(chain) >= hops:
            return chain[-hops][:64]
    return request.client.host if request.client else "?"
