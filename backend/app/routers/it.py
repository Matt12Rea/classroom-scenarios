"""IT support tools: the health of the site, AI usage, a help desk for sign-in
problems, and a set of system checks.

IT support keeps the site running and helps people get in. It never sees student
conversations, safety flags or scenario content; those stay with administrators
and instructors. What IT support can change is small and logged:

* sign a student or instructor out on every device,
* clear the sign-in lockout that follows too many wrong passwords,
* reset a forgotten password,
* choose the Claude model (in AI connection; see system.py).

Password resets belong to IT support, not administrators. A temporary password opens
the account, and with a student's account its conversations, with an instructor's their
students' conversations. So the temporary password is emailed straight to the account's
own address and is never shown to anyone: not to the IT support member who reset it, not
in the response, the audit log or the server log. IT support can reset any account but
their own (theirs is changed from their account menu), since they never learn the new
password. Without email set up (SMTP_HOST), resets are refused: there would be no way
to give the password only to its owner.
"""
import importlib.util
import os
import platform
import time
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from .. import ai, config, mailer, settings_store
from ..database import engine as db_engine
from ..database import get_db
from ..models import (AuditLog, Classroom, Flag, Message, PlaySession, Scenario, SystemSetting, User, audit, now)
from ..security import clear_rate_limits, hash_password, hit, ip_key, is_locked, require, temp_password
from .auth import user_out

router = APIRouter(prefix="/api/it", tags=["it"])
it_staff = require("it_support", "admin")

APP_VERSION = "2.2.0"
STARTED = time.time()
HELP_DESK_ROLES = ("student", "teacher")     # whom IT support may sign out
RESET_ROLES = ("student", "teacher", "admin", "it_support")   # whose password IT support may reset (see above)


def _db_kind() -> str:
    name = db_engine.dialect.name
    return {"sqlite": "SQLite", "postgresql": "PostgreSQL", "mysql": "MySQL"}.get(name, name)


def _ping(db: Session) -> tuple[bool, int | None]:
    t = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        return True, round((time.perf_counter() - t) * 1000)
    except Exception:
        return False, None


def _sqlite_size() -> int | None:
    if db_engine.dialect.name != "sqlite":
        return None
    path = db_engine.url.database
    try:
        return sum(os.path.getsize(p) for p in (path, f"{path}-wal") if p and os.path.exists(p))
    except OSError:
        return None


def _ai_summary() -> dict:
    s, st = settings_store.ai_settings(), settings_store.ai_status()
    state = "demo" if s.mode == "mock" else (st.get("state") or "unknown")
    kind = st.get("last_error_kind") if st.get("state") == "error" else None
    return {"mode": s.mode, "model": s.model, "state": state, "source": s.source, "ai_review": s.ai_review,
            "last_ok_at": st.get("last_ok_at"), "last_error_at": st.get("last_error_at"),
            "consecutive_errors": st.get("consecutive_errors", 0), "last_latency_ms": st.get("last_latency_ms"),
            "message": ai.ERROR_HELP.get(kind) if kind else None, "key_unreadable": s.key_unreadable}


# ------------------------------------------------------------------ status --
@router.get("/overview")
def overview(user: User = Depends(it_staff), db: Session = Depends(get_db)):
    ok, latency = _ping(db)
    day = datetime.now(timezone.utc) - timedelta(days=1)
    signins = dict(db.execute(select(AuditLog.action, func.count(AuditLog.id)).where(
        AuditLog.action.in_(("auth.login", "auth.login_failed")), AuditLog.created_at >= day)
        .group_by(AuditLog.action)).all())
    return {
        "version": APP_VERSION, "environment": config.APP_ENV, "production": config.IS_PROD,
        "server_time": datetime.now(timezone.utc).isoformat(), "uptime_seconds": round(time.time() - STARTED),
        "python": platform.python_version(),
        "database": {"kind": _db_kind(), "ok": ok, "latency_ms": latency, "size_bytes": _sqlite_size()},
        "accounts": {
            "by_role": dict(db.execute(select(User.role, func.count(User.id)).group_by(User.role)).all()),
            "disabled": db.scalar(select(func.count(User.id)).where(User.active.is_(False))) or 0,
            "awaiting_first_sign_in": db.scalar(select(func.count(User.id)).where(
                User.must_change_password.is_(True), User.active.is_(True))) or 0,
        },
        "content": {
            "scenarios": dict(db.execute(select(Scenario.status, func.count(Scenario.id)).group_by(Scenario.status)).all()),
            "courses": db.scalar(select(func.count(Classroom.id))) or 0,
            "sessions_active": db.scalar(select(func.count(PlaySession.id)).where(
                PlaySession.status == "in_progress", PlaySession.is_preview.is_(False))) or 0,
            "sessions_paused": db.scalar(select(func.count(PlaySession.id)).where(
                PlaySession.status == "in_progress", PlaySession.ai_paused.is_(True),
                PlaySession.is_preview.is_(False))) or 0,
            "sessions_total": db.scalar(select(func.count(PlaySession.id)).where(PlaySession.is_preview.is_(False))) or 0,
        },
        "signins_24h": {"ok": signins.get("auth.login", 0), "failed": signins.get("auth.login_failed", 0)},
        "ai": _ai_summary(),
        "email_ready": mailer.available(),
        "settings": [
            {"label": "Session timeout", "value": f"{config.SESSION_TIMEOUT_MINUTES} minutes of inactivity"},
            {"label": "Minimum password length", "value": f"{config.PASSWORD_MIN_LENGTH} characters"},
            {"label": "Sign-in attempts allowed", "value": f"{config.LOGIN_RATE_LIMIT[0]} per {config.LOGIN_RATE_LIMIT[1] // 60} minutes, per email and address"},
            {"label": "Student messages allowed", "value": f"{config.TURN_RATE_LIMIT[0]} per {config.TURN_RATE_LIMIT[1]} seconds"},
            {"label": "Longest student message", "value": f"{config.MAX_INPUT_CHARS} characters"},
            {"label": "AI reply timeout", "value": f"{config.AI_TIMEOUT_SECONDS:g} seconds"},
            {"label": "Pause a session after", "value": f"{config.AUTO_PAUSE_AFTER_FLAGS} flagged messages"
             if config.AUTO_PAUSE_AFTER_FLAGS else "Never (automatic pausing is off)"},
            {"label": "Scene judge confidence", "value": f"{config.JUDGE_CONFIDENCE:g}"},
            {"label": "Rate limits shared by", "value": "the database (all workers)" if config.RATE_LIMIT_BACKEND == "db"
             else "this process only"},
            {"label": "Proxies trusted for visitor addresses", "value": str(config.TRUSTED_PROXY_HOPS)},
            {"label": "HTTPS enforced", "value": "Yes" if config.FORCE_HTTPS else "No"},
            {"label": "Public address", "value": config.PUBLIC_URL or "Not set"},
            {"label": "Email for password resets", "value": {"smtp": f"Sent through {config.SMTP_HOST}",
             "console": "Written to the server log (development only)", "memory": "Kept for tests"}.get(
                 mailer.backend(), "Not set up, so passwords can't be reset")},
            {"label": "Extra blocked words file", "value": "Loaded" if os.getenv("BLOCKLIST_FILE") and
             os.path.exists(os.getenv("BLOCKLIST_FILE", "")) else "None"},
        ],
    }


@router.get("/usage")
def usage(days: int = 14, user: User = Depends(it_staff), db: Session = Depends(get_db)):
    """Per day: AI replies, tokens, reply time, attempts started and finished, flags raised
    (a count only; IT support doesn't see what was flagged)."""
    days = max(1, min(days, 90))
    since = datetime.now(timezone.utc) - timedelta(days=days - 1)
    since = since.replace(hour=0, minute=0, second=0, microsecond=0)

    def per_day(col, *where, extra=()):
        day = func.date(col)
        return {str(r[0]): r[1:] for r in db.execute(
            select(day, func.count(), *extra).where(col >= since, *where).group_by(day)).all()}

    ai_rows = per_day(Message.created_at, Message.role == "assistant", Message.latency_ms.is_not(None),
                      extra=(func.avg(Message.latency_ms), func.sum(Message.input_tokens), func.sum(Message.output_tokens)))
    started = per_day(PlaySession.started_at, PlaySession.is_preview.is_(False))
    finished = per_day(PlaySession.completed_at, PlaySession.is_preview.is_(False), PlaySession.status == "completed")
    flags = per_day(Flag.created_at)
    failed = per_day(AuditLog.created_at, AuditLog.action == "auth.login_failed")
    out = []
    for i in range(days):
        d = (since + timedelta(days=i)).date().isoformat()
        a = ai_rows.get(d)
        out.append({"date": d, "ai_replies": a[0] if a else 0,
                    "avg_latency_ms": round(a[1]) if a and a[1] else None,
                    "tokens": int((a[2] or 0) + (a[3] or 0)) if a else 0,
                    "started": started.get(d, (0,))[0], "finished": finished.get(d, (0,))[0],
                    "flags": flags.get(d, (0,))[0], "failed_signins": failed.get(d, (0,))[0]})
    return {"days": out, "today": date.today().isoformat()}


# ------------------------------------------------------------------ checks --
def _check(cid, label, status, detail, fix=""):
    return {"id": cid, "label": label, "status": status, "detail": detail, "fix": fix}


@router.post("/checks")
def run_checks(user: User = Depends(it_staff), db: Session = Depends(get_db)):
    """Run every check and record the result. Nothing here sends student data anywhere,
    and the AI check uses the last known status rather than making a paid call."""
    checks = []
    ok, latency = _ping(db)
    checks.append(_check("db_read", "Database answers", "ok" if ok else "fail",
                         f"{_db_kind()}, answered in {latency} ms." if ok else "The database didn't answer.",
                         "" if ok else "Check the database server and DATABASE_URL, then restart the site."))
    try:
        row = db.get(SystemSetting, "it_check")
        stamp = {"at": now().isoformat(), "by": user.id}
        if row:
            row.value = stamp
        else:
            db.add(SystemSetting(key="it_check", value=stamp, updated_by=user.id))
        db.flush()
        checks.append(_check("db_write", "Database accepts changes", "ok", "A test value was saved."))
    except Exception:
        db.rollback()
        checks.append(_check("db_write", "Database accepts changes", "fail", "Saving a test value failed.",
                             "The disk may be full or the database read-only. Check the server."))

    if os.getenv("SECRET_KEY"):
        checks.append(_check("secret", "Secret key is set", "ok", "Sign-ins and the stored AI key survive restarts."))
    else:
        checks.append(_check("secret", "Secret key is set", "warn",
                             "No SECRET_KEY is set, so a random one is made at each start: everyone is signed out "
                             "on restart and an AI key saved in the dashboard can't be read afterwards.",
                             "Set SECRET_KEY to a long random value (see DEPLOY.md)."))
    if config.IS_PROD:
        checks.append(_check("https", "HTTPS is enforced", "ok" if config.FORCE_HTTPS else "fail",
                             "Plain-HTTP visits are redirected." if config.FORCE_HTTPS else "FORCE_HTTPS is off in production.",
                             "" if config.FORCE_HTTPS else "Remove FORCE_HTTPS=false from the settings."))
    else:
        checks.append(_check("https", "HTTPS is enforced", "info",
                             "This is a development setup (APP_ENV isn't production), so HTTPS isn't enforced."))

    a = _ai_summary()
    if a["key_unreadable"]:
        checks.append(_check("ai_key", "Saved AI key can be read", "fail",
                             "A key saved in the dashboard can't be decrypted (SECRET_KEY changed).",
                             "An administrator should add the key again in AI connection."))
    if a["state"] == "demo":
        checks.append(_check("ai", "AI connection", "warn", "Demo mode: characters give canned replies.",
                             "An administrator can add a Claude API key in AI connection."))
    elif a["state"] == "error":
        checks.append(_check("ai", "AI connection", "fail", a["message"] or "The last AI request failed.",
                             "Open AI connection and run a test."))
    elif a["state"] == "ok":
        checks.append(_check("ai", "AI connection", "ok", f"Working ({a['model']})."))
    else:
        checks.append(_check("ai", "AI connection", "warn", "Not used since the site started.",
                             "Open AI connection and run a test."))
    if a["mode"] == "claude" and not a["ai_review"]:
        checks.append(_check("review", "Background safety review", "warn",
                             "Off. Messages are still screened by keyword patterns and the scene judge.",
                             "An administrator can turn it on in AI connection."))

    admins = db.scalar(select(func.count(User.id)).where(User.role == "admin", User.active.is_(True))) or 0
    if admins == 0:
        checks.append(_check("admins", "Administrator accounts", "fail", "No active administrator.",
                             "Set ADMIN_EMAIL and ADMIN_PASSWORD and restart (see DEPLOY.md)."))
    elif admins == 1:
        checks.append(_check("admins", "Administrator accounts", "warn",
                             "Only one active administrator. If they're locked out, nobody can manage accounts.",
                             "Ask the administrator to give a second person the Administrator role."))
    else:
        checks.append(_check("admins", "Administrator accounts", "ok", f"{admins} active administrators."))

    if mailer.available():
        checks.append(_check("mail", "Email for password resets",
                             "ok" if mailer.backend() == "smtp" else "warn",
                             f"Temporary passwords are emailed through {config.SMTP_HOST}." if mailer.backend() == "smtp"
                             else "Temporary passwords are written to the server log, not emailed (development only).",
                             "" if mailer.backend() == "smtp" else "Set SMTP_HOST before real use (see DEPLOY.md)."))
    else:
        checks.append(_check("mail", "Email for password resets", "fail" if config.IS_PROD else "warn",
                             "Email isn't set up, so IT support can't reset forgotten passwords.",
                             "Set SMTP_HOST, SMTP_USER, SMTP_PASSWORD and MAIL_FROM (see DEPLOY.md)."))

    pdf = importlib.util.find_spec("reportlab") is not None
    checks.append(_check("pdf", "PDF exports", "ok" if pdf else "warn",
                         "Available." if pdf else "The reportlab library isn't installed, so PDF exports fail.",
                         "" if pdf else "Run pip install -r backend/requirements.txt."))
    site = os.path.isfile(os.path.join(os.path.abspath(config.FRONTEND_DIST), "index.html"))
    checks.append(_check("site", "Website files", "ok" if site else "fail",
                         "The built website is in place." if site else "frontend/dist is missing.",
                         "" if site else "Run npm run build in frontend/, or rebuild the Docker image."))
    demo = db.scalar(select(User.id).where(User.email == "admin@demo.school"))
    if demo and config.IS_PROD:
        checks.append(_check("demo", "No demo accounts in production", "fail",
                             "The demo school's accounts exist on a production site and use a published password.",
                             "Disable or delete the @demo.school accounts, and turn off LOAD_DEMO_DATA."))
    workers = int(os.getenv("WEB_CONCURRENCY", "1") or 1)
    if workers > 1 and config.RATE_LIMIT_BACKEND != "db":
        checks.append(_check("limits", "Sign-in limits shared", "warn",
                             f"{workers} workers each count sign-in attempts separately.",
                             "Set RATE_LIMIT_BACKEND=db."))
    paused = db.scalar(select(func.count(PlaySession.id)).where(
        PlaySession.status == "in_progress", PlaySession.ai_paused.is_(True), PlaySession.is_preview.is_(False))) or 0
    if paused:
        checks.append(_check("queue", "Paused sessions", "info",
                             f"{paused} student session{'s are' if paused != 1 else ' is'} paused, waiting for an administrator.",
                             "Let an administrator know; only they can review and resume sessions."))

    failed = sum(c["status"] == "fail" for c in checks)
    warnings = sum(c["status"] == "warn" for c in checks)
    audit(db, user, "it.diagnostics", "system", failed=failed, warnings=warnings,
          problems=[c["label"] for c in checks if c["status"] in ("fail", "warn")])
    db.commit()
    return {"checks": checks, "failed": failed, "warnings": warnings, "ran_at": now().isoformat()}


# --------------------------------------------------------------- help desk --
def _login_prefix(email: str) -> str:
    return f"login:{email}:"


@router.get("/users")
def directory(q: str = "", role: str = "", problem: str = "", user: User = Depends(it_staff),
              db: Session = Depends(get_db)):
    """Accounts for the help desk: who they are, whether they can sign in, and recent
    failed sign-ins. No courses, results or conversations."""
    query = select(User).order_by(User.name)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        query = query.where(or_(func.lower(User.name).like(like), func.lower(User.email).like(like)))
    if role:
        query = query.where(User.role == role)
    if problem == "disabled":
        query = query.where(User.active.is_(False))
    elif problem == "first_sign_in":
        query = query.where(User.must_change_password.is_(True))
    elif problem == "never":
        query = query.where(User.last_login.is_(None))
    users = db.scalars(query.limit(300)).all()
    day = datetime.now(timezone.utc) - timedelta(days=1)
    failed: dict[str, tuple[int, datetime]] = {}
    emails = {u.email for u in users}
    for a in db.scalars(select(AuditLog).where(AuditLog.action == "auth.login_failed", AuditLog.created_at >= day)):
        e = (a.detail or {}).get("email")
        if e in emails:
            n, last = failed.get(e, (0, a.created_at))
            failed[e] = (n + 1, max(last, a.created_at))
    limit, window = config.LOGIN_RATE_LIMIT
    out = []
    for u in users:
        n, last = failed.get(u.email, (0, None))
        out.append({**user_out(u), "failed_24h": n, "last_failed_at": last.isoformat() if last else None,
                    "locked": bool(n) and is_locked(_login_prefix(u.email), limit, window),
                    "can_help": _can_help(user, u), "can_reset": _can_reset(user, u),
                    "email_ready": mailer.available()})
    if problem == "locked":
        out = [x for x in out if x["locked"]]
    elif problem == "failing":
        out = [x for x in out if x["failed_24h"]]
    return out


@router.get("/signins")
def failed_signins(hours: int = 24, user: User = Depends(it_staff), db: Session = Depends(get_db)):
    """Failed sign-ins grouped by the email typed, including emails with no account
    (typos, or someone guessing)."""
    since = datetime.now(timezone.utc) - timedelta(hours=max(1, min(hours, 24 * 30)))
    groups: dict[str, dict] = {}
    for a in db.scalars(select(AuditLog).where(AuditLog.action == "auth.login_failed", AuditLog.created_at >= since)
                        .order_by(AuditLog.id.desc()).limit(5000)):
        d = a.detail or {}
        g = groups.setdefault(d.get("email") or "?", {"email": d.get("email") or "?", "count": 0, "reasons": {},
                                                      "addresses": set(), "last_at": a.created_at})
        g["count"] += 1
        g["reasons"][d.get("reason") or "unknown"] = g["reasons"].get(d.get("reason") or "unknown", 0) + 1
        if d.get("ip"):
            g["addresses"].add(d["ip"])
    known = {u.email: u for u in db.scalars(select(User).where(User.email.in_(list(groups) or [""])))}
    limit, window = config.LOGIN_RATE_LIMIT
    return sorted([{**g, "addresses": sorted(g["addresses"])[:10], "address_count": len(g["addresses"]),
                    "last_at": g["last_at"].isoformat(), "account": user_out(known[e]) if e in known else None,
                    "locked": is_locked(_login_prefix(e), limit, window)}
                   for e, g in groups.items()], key=lambda g: -g["count"])


def _can_help(actor: User, target: User) -> bool:
    if target.id == actor.id:
        return False
    return actor.role == "admin" or target.role in HELP_DESK_ROLES


def _can_reset(actor: User, target: User) -> bool:
    """Only IT support resets passwords, and never their own (they'd use Change password)."""
    return actor.role == "it_support" and target.id != actor.id and target.role in RESET_ROLES


def _target(db: Session, actor: User, user_id: int) -> User:
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "Account not found.")
    if u.id == actor.id:
        raise HTTPException(409, "Use Change password in your own account menu instead.")
    if not _can_help(actor, u):
        raise HTTPException(403, "IT support can help students and instructors. Ask an administrator to help "
                                 "with administrator and IT accounts.")
    return u


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: int, user: User = Depends(it_staff), db: Session = Depends(get_db)):
    """Give the account a new temporary password and email it to the account's own
    address. The response says only where it went: the password itself is never
    returned, logged or stored except as a hash."""
    if user.role != "it_support":
        raise HTTPException(403, "Passwords are reset by IT support. Ask them to reset it: the temporary "
                                 "password is emailed to the person, and nobody else sees it.")
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "Account not found.")
    if u.id == user.id:
        raise HTTPException(409, "Use Change password in your own account menu instead.")
    if not _can_reset(user, u):
        raise HTTPException(403, "You can't reset this account's password.")
    if not u.active:
        raise HTTPException(409, "This account is disabled, so a new password wouldn't let them in. "
                                 "An administrator must enable it first.")
    if not mailer.available():
        raise HTTPException(503, mailer.unavailable_reason())
    limit, window = config.PASSWORD_RESET_RATE_LIMIT
    hit(f"pwreset:{user.id}", limit, window, "Too many password resets in the last hour. Try again later.")
    pw = temp_password()
    u.password_hash, u.must_change_password = hash_password(pw), True
    u.token_version += 1
    db.flush()                                    # any database problem shows up before the email goes
    subject, body = mailer.temporary_password_email(u.name, pw)
    try:
        mailer.send(u.email, subject, body)
    except mailer.MailError as e:
        db.rollback()                             # no email, no reset: the old password still works
        u = db.get(User, user_id)
        audit(db, user, "user.reset_password_failed", f"user:{u.id}", email=u.email)
        db.commit()
        raise HTTPException(502, str(e))
    del pw
    clear_rate_limits(_login_prefix(u.email))
    audit(db, user, "user.reset_password", f"user:{u.id}", email=u.email, delivered="email")
    db.commit()
    return {"sent_to": u.email, "user": user_out(u),
            "message": f"A temporary password was emailed to {u.email}. Only they can see it. "
                       "They've been signed out everywhere and will choose their own password at sign-in."}


@router.post("/users/{user_id}/sign-out")
def sign_out_everywhere(user_id: int, user: User = Depends(it_staff), db: Session = Depends(get_db)):
    """For a lost laptop or a shared computer left signed in."""
    u = _target(db, user, user_id)
    u.token_version += 1
    audit(db, user, "user.sign_out", f"user:{u.id}", email=u.email)
    db.commit()
    return {"ok": True}


class UnlockReq(BaseModel):
    email: str


@router.post("/unlock")
def unlock(req: UnlockReq, user: User = Depends(it_staff), db: Session = Depends(get_db)):
    """Clear the 'too many sign-in attempts' lockout for an email. Works for any email,
    because the lockout doesn't reveal the password and only lasts minutes anyway."""
    email = req.email.strip().lower()
    if "@" not in email:
        raise HTTPException(422, "Enter the email address that is locked out.")
    target = db.scalar(select(User).where(User.email == email))
    n = clear_rate_limits(_login_prefix(email))
    # The addresses this email failed from recently may be blocked as a whole too. Only
    # unblock an address if this email is the only one that failed from it: an address
    # guessing at many accounts stays blocked, or unlocking one of its victims would
    # hand it a fresh set of guesses.
    hour = datetime.now(timezone.utc) - timedelta(hours=1)
    emails_by_ip: dict[str, set] = {}
    for a in db.scalars(select(AuditLog).where(AuditLog.action == "auth.login_failed", AuditLog.created_at >= hour)):
        d = a.detail or {}
        if d.get("ip"):
            emails_by_ip.setdefault(d["ip"], set()).add(d.get("email") or "")
    kept = []
    for ip, emails in emails_by_ip.items():
        if email not in emails:
            continue
        if emails == {email}:
            n += clear_rate_limits(f"loginip:{ip_key(ip)}:")
        else:
            kept.append(ip)
    audit(db, user, "user.unlock", f"user:{target.id}" if target else "", email=email, cleared=n,
          **({"addresses_left_blocked": kept} if kept else {}))
    db.commit()
    msg = (f"{email} can try signing in again now." if n else
           f"{email} wasn't locked out. If they still can't sign in, check the password or reset it.")
    if kept:
        msg += (f" {len(kept)} address{'es' if len(kept) != 1 else ''} they used also failed for other accounts, "
                "so it stays blocked for a few minutes; they can sign in from another network meanwhile.")
    return {"cleared": n, "addresses_left_blocked": len(kept), "message": msg}
