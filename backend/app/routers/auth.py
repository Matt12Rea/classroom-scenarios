from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..database import get_db
from ..models import User, audit
from ..security import (allow, check_login, client_ip, count_hit, create_token, current_user, hash_password, hit, ip_key,
                        is_locked, password_check_limit, token_signed_in_at, validate_new_password, verify_password)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "active": u.active,
            "must_change_password": u.must_change_password,
            "created_at": u.created_at.isoformat() if u.created_at else None,
            "last_login": u.last_login.isoformat() if u.last_login else None}


class LoginReq(BaseModel):
    # Length limits keep an attacker from making the server hash megabytes of "password".
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


@router.post("/login")
def login(req: LoginReq, request: Request, db: Session = Depends(get_db)):
    limit, window = config.LOGIN_RATE_LIMIT
    email, ip = req.email.strip().lower()[:254], client_ip(request)
    ip_limit, ip_window = config.LOGIN_IP_FAILURE_LIMIT
    try:
        if is_locked(f"loginip:{ip_key(ip)}:", ip_limit, ip_window):
            raise HTTPException(429, "Too many failed sign-ins from this network. Wait a few minutes and try again.")
        hit(f"login:{email}:{ip_key(ip)}", limit, window, "Too many sign-in attempts. Wait a few minutes and try again.")
    except HTTPException:
        # Logged once per email and address per window, not on every blocked try: a
        # script hammering the sign-in form would otherwise add an audit row per request.
        if allow(f"loginaudit:{email}:{ip_key(ip)}", 1, window):
            _failed(db, email, ip, "rate_limited", count=False)
        raise
    user = check_login(db, email, req.password)
    if not user:
        _failed(db, email, ip, "password" if db.scalar(select(User.id).where(User.email == email)) else "unknown")
        raise HTTPException(401, "That email and password don't match. Check both and try again.")
    if not user.active:
        _failed(db, email, ip, "disabled", user)
        raise HTTPException(403, "This account is disabled. Contact your site administrator.")
    user.last_login = datetime.now(timezone.utc)
    audit(db, user, "auth.login", f"user:{user.id}", ip=ip)
    db.commit()
    token, exp = create_token(user)
    return {"token": token, "expires_at": exp.isoformat(), "user": user_out(user)}


def _failed(db: Session, email: str, ip: str, reason: str, user: User | None = None, count: bool = True):
    """Failed sign-ins go in the audit log, so IT support can help someone who is locked
    out and spot repeated guessing. The password itself is never recorded. Each one also
    counts towards this address's limit (LOGIN_IP_FAILURE_LIMIT)."""
    if count:
        count_hit(f"loginip:{ip_key(ip)}:", config.LOGIN_IP_FAILURE_LIMIT[1])
    audit(db, user, "auth.login_failed", f"user:{user.id}" if user else "", email=email, ip=ip, reason=reason)
    db.commit()


@router.get("/me")
def me(user: User = Depends(current_user)):
    return user_out(user)


@router.post("/refresh")
def refresh(request: Request, user: User = Depends(current_user)):
    """Sliding session: the UI calls this while the user is active. The new token keeps
    the original sign-in time, so activity can't keep a session alive past
    SESSION_MAX_HOURS. (Tokens from before this rule carry no sign-in time; they are
    treated as signed in now, so they too stop within SESSION_MAX_HOURS.)"""
    token, exp = create_token(user, token_signed_in_at(request))
    return {"token": token, "expires_at": exp.isoformat()}


@router.post("/logout")
def logout(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """End the session on the server, not just in the browser: the token (and any copy of
    it) stops working at once. Login tokens aren't tracked one by one, so this signs the
    account out on every device."""
    user.token_version += 1
    audit(db, user, "auth.logout", f"user:{user.id}")
    db.commit()
    return {"ok": True}


class PasswordReq(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


@router.post("/password")
def change_password(req: PasswordReq, user: User = Depends(password_check_limit), db: Session = Depends(get_db)):
    if not verify_password(req.current_password, user.password_hash):
        raise HTTPException(400, "Your current password is incorrect.")
    validate_new_password(req.new_password)
    user.password_hash = hash_password(req.new_password)
    user.must_change_password = False
    user.token_version += 1
    audit(db, user, "password.change", f"user:{user.id}")
    db.commit()
    token, exp = create_token(user)
    return {"token": token, "expires_at": exp.isoformat(), "user": user_out(user)}
