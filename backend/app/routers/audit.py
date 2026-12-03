"""The audit log (NFR-5.3.8), for administrators and IT support.

* GET /api/admin/audit            entries, newest first, with filters; page with before_id
* GET /api/admin/audit/people     one row per person: how much they did, and in which areas
* GET /api/admin/audit/items      one row per scenario, course or account: who created it, who changed it
* GET /api/admin/audit/export.csv the filtered entries as a spreadsheet

Each entry carries a readable sentence ("Assigned “Prairie State Bank” to ECON 210"),
the area it belongs to, who did it and in what role, and a link to the item where
the reader can open it. IT support sees everything an administrator sees here
except administrators' free-text review notes, which can quote students.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import String, and_, cast, func, or_, select
from sqlalchemy.orm import Session, selectinload

from .. import audit_text, exports
from ..database import get_db
from ..models import ROLES, AuditLog, Classroom, PlaySession, Scenario, User, audit
from ..security import require

router = APIRouter(prefix="/api/admin/audit", tags=["audit"])
viewer = require("admin", "it_support")

MAX_PAGE = 500
MAX_EXPORT = 20_000


# ----------------------------------------------------------------- filters --
def _filters(q: str = "", action: str = "", category: str = "", actor_id: int | None = None, role: str = "",
             target: str = "", date_from: datetime | None = None, date_to: datetime | None = None,
             private: bool = True):
    """SQL conditions for the filters shared by every endpoint here. With private=True
    (everyone but administrators) the text search doesn't look inside the detail of
    entries that can hold review notes, so it can't be used to read them."""
    conds = []
    if action:
        conds.append(AuditLog.action.startswith(action, autoescape=True))
    if category:
        if category not in audit_text.CATEGORIES:
            raise HTTPException(422, "Unknown area. Choose one from the list.")
        conds.append(or_(*[AuditLog.action.like(f"{p}%") for p in audit_text.CATEGORIES[category][1]]))
    if actor_id:
        conds.append(AuditLog.actor_id == actor_id)
    if role:
        if role == "system":
            conds.append(AuditLog.actor_id.is_(None))
        elif role in ROLES:
            conds.append(AuditLog.actor_id.in_(select(User.id).where(User.role == role)))
        else:
            raise HTTPException(422, "Unknown role.")
    if target:
        conds.append(AuditLog.target.startswith(target, autoescape=True) if target.endswith(":") else AuditLog.target == target)
    if date_from:
        conds.append(AuditLog.created_at >= date_from)
    if date_to:
        conds.append(AuditLog.created_at <= date_to)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        in_detail = func.lower(cast(AuditLog.detail, String)).like(like)
        if private:
            in_detail = and_(AuditLog.action.not_in(audit_text.PRIVATE_ACTIONS), in_detail)
        conds.append(or_(func.lower(AuditLog.action).like(like), func.lower(AuditLog.target).like(like),
                         in_detail,
                         AuditLog.actor_id.in_(select(User.id).where(or_(func.lower(User.name).like(like),
                                                                         func.lower(User.email).like(like))))))
    return conds


def _common(q: str = "", action: str = "", category: str = "", actor_id: int | None = None, role: str = "",
            target: str = "", date_from: datetime | None = Query(None, alias="from"),
            date_to: datetime | None = Query(None, alias="to"), user: User = Depends(viewer)):
    return _filters(q, action, category, actor_id, role, target, date_from, date_to,
                    private=user.role != "admin")


# ----------------------------------------------------------- presentation --
def _split(target: str) -> tuple[str, int | None]:
    kind, _, raw = (target or "").partition(":")
    try:
        return kind, int(raw)
    except ValueError:
        return kind, None


class _Names:
    """Looks up the current name of every item a page of entries refers to, in a
    handful of queries rather than one per entry."""

    def __init__(self, db: Session, rows: list[AuditLog]):
        ids: dict[str, set[int]] = {}
        for a in rows:
            kind, i = _split(a.target)
            if i is not None:
                ids.setdefault(kind, set()).add(i)
        self.scenarios = dict(db.execute(select(Scenario.id, Scenario.title)
                                         .where(Scenario.id.in_(list(ids.get("scenario") or [0])))).all())
        self.users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(list(ids.get("user") or [0]))))}
        self.classes = dict(db.execute(select(Classroom.id, Classroom.name)
                                       .where(Classroom.id.in_(list(ids.get("class") or [0])))).all())
        self.sessions = {s.id: (st, sc) for s, st, sc in db.execute(
            select(PlaySession, User.name, Scenario.title).join(User, User.id == PlaySession.student_id)
            .join(Scenario, Scenario.id == PlaySession.scenario_id)
            .where(PlaySession.id.in_(list(ids.get("session") or [0])))).all()}

    def label(self, a: AuditLog) -> str:
        kind, i = _split(a.target)
        d = a.detail or {}
        if kind == "scenario":
            return self.scenarios.get(i) or d.get("title") or f"scenario #{i} (deleted)"
        if kind == "user":
            u = self.users.get(i)
            return u.name if u else (d.get("email") or f"account #{i} (deleted)")
        if kind == "class":
            name = self.classes.get(i)
            if name:
                return name
            n = d.get("name")
            return (n[-1] if isinstance(n, list) else n) or f"course #{i} (deleted)"
        if kind == "session":
            s = self.sessions.get(i)
            return f"{s[0]}'s attempt at “{s[1]}”" if s else "a conversation (deleted)"
        if kind == "flag":
            return f"safety flag #{i}"
        if kind == "message":
            return f"message #{i}"
        if a.target == "ai":
            return "the AI connection"
        if a.target == "sessions":
            return "conversations"
        return a.target or ""

    def link(self, a: AuditLog, viewer_role: str) -> str | None:
        kind, i = _split(a.target)
        if i is None:
            return "/ai" if a.target == "ai" and viewer_role != "teacher" else None
        if viewer_role == "teacher":
            return f"/scenarios/{i}" if kind == "scenario" and i in self.scenarios else None
        if viewer_role == "it_support":
            # IT support doesn't open scenarios, courses or conversations; accounts open the help desk.
            if kind == "user" and i in self.users:
                return f"/accounts?q={self.users[i].email}"
            return None
        if kind == "scenario" and i in self.scenarios:
            return f"/scenarios/{i}"
        if kind == "class" and i in self.classes:
            return "/classes"
        if kind == "user" and i in self.users:
            return f"/users?q={self.users[i].email}"
        if kind == "session" and i in self.sessions:
            return f"/sessions/{i}"
        if kind == "flag":
            return f"/flags/{i}"
        return None


def entry_out(a: AuditLog, names: _Names, viewer_role: str) -> dict:
    d = a.detail or {}
    label = names.label(a)
    cat = audit_text.category_of(a.action)
    role = d.get("_role") or (a.actor.role if a.actor else None)
    return {
        "id": a.id, "action": a.action, "category": cat, "category_label": audit_text.category_label(cat),
        "summary": audit_text.describe(a.action, d, label),
        "target": a.target, "target_label": label, "target_link": names.link(a, viewer_role),
        "actor": a.actor.name if a.actor else (f"{d['_by']} (deleted account)" if d.get("_by") else "System"),
        "actor_id": a.actor_id, "actor_email": a.actor.email if a.actor else None,
        "actor_role": role, "actor_role_label": audit_text.ROLE_LABEL.get(role, role),
        "detail": audit_text.visible_detail(d, private=viewer_role != "admin"),
        "created_at": a.created_at.isoformat(),
    }


def entries_out(db: Session, rows: list[AuditLog], user: User) -> list[dict]:
    names = _Names(db, rows)
    return [entry_out(a, names, user.role) for a in rows]


# ---------------------------------------------------------------- endpoints --
@router.get("")
def audit_log(conds: list = Depends(_common), before_id: int | None = None, limit: int = 100,
              user: User = Depends(viewer), db: Session = Depends(get_db)):
    """Newest first. For the next page, pass the last entry's id as before_id."""
    stmt = select(AuditLog).options(selectinload(AuditLog.actor)).where(*conds)
    if before_id:
        stmt = stmt.where(AuditLog.id < before_id)
    rows = db.scalars(stmt.order_by(AuditLog.id.desc()).limit(max(1, min(limit, MAX_PAGE)))).all()
    return entries_out(db, rows, user)


@router.get("/areas")
def areas(user: User = Depends(viewer)):
    """The areas (and roles) the page offers as filters."""
    return {"areas": [{"id": k, "label": v[0]} for k, v in audit_text.CATEGORIES.items()],
            "roles": [{"id": r, "label": audit_text.ROLE_LABEL[r]} for r in ROLES] + [{"id": "system", "label": "System"}]}


@router.get("/people")
def people(conds: list = Depends(_common), user: User = Depends(viewer), db: Session = Depends(get_db)):
    """Everyone who appears in the (filtered) log, most active first, with a count per area.
    Opening a person on the page loads their entries with actor_id=…"""
    stats = db.execute(select(AuditLog.actor_id, func.count(AuditLog.id), func.min(AuditLog.created_at),
                              func.max(AuditLog.created_at)).where(*conds).group_by(AuditLog.actor_id)).all()
    per_action = db.execute(select(AuditLog.actor_id, AuditLog.action, func.count(AuditLog.id))
                            .where(*conds).group_by(AuditLog.actor_id, AuditLog.action)).all()
    areas_by: dict = {}
    for actor_id, action, n in per_action:
        cat = audit_text.category_of(action)
        areas_by.setdefault(actor_id, {}).setdefault(cat, 0)
        areas_by[actor_id][cat] += n
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_([s[0] for s in stats if s[0]] or [0])))}
    out = []
    for actor_id, n, first, last in stats:
        u = users.get(actor_id)
        out.append({
            "actor_id": actor_id, "name": u.name if u else ("System and deleted accounts" if actor_id is None
                                                            else "Deleted account"),
            "email": u.email if u else None, "role": u.role if u else None,
            "role_label": audit_text.ROLE_LABEL.get(u.role if u else None),
            "active": u.active if u else None, "count": n,
            "first_at": first.isoformat() if first else None, "last_at": last.isoformat() if last else None,
            "areas": [{"id": k, "label": audit_text.category_label(k), "count": c}
                      for k, c in sorted((areas_by.get(actor_id) or {}).items(), key=lambda x: -x[1])],
        })
    return sorted(out, key=lambda p: p["last_at"] or "", reverse=True)


ITEM_KINDS = {"scenario": "scenario.create", "class": "class.create", "user": "user.create"}


@router.get("/items")
def items(kind: str = "scenario", conds: list = Depends(_common), user: User = Depends(viewer),
          db: Session = Depends(get_db)):
    """One row per scenario, course or account in the log: who created it, who has
    changed it and how often. Opening an item loads its entries with target=kind:id."""
    if kind not in ITEM_KINDS:
        raise HTTPException(422, "Choose scenarios, courses or accounts.")
    base = [*conds, AuditLog.target.like(f"{kind}:%")]
    grouped = db.execute(select(AuditLog.target, AuditLog.actor_id, func.count(AuditLog.id),
                                func.max(AuditLog.created_at)).where(*base)
                         .group_by(AuditLog.target, AuditLog.actor_id)).all()
    created = {t: (actor_id, at) for t, actor_id, at in db.execute(
        select(AuditLog.target, AuditLog.actor_id, AuditLog.created_at)
        .where(AuditLog.target.like(f"{kind}:%"), AuditLog.action == ITEM_KINDS[kind]))}
    # A label for each item from its newest entry (it carries the title or name at the time).
    latest_rows = {a.target: a for a in db.scalars(
        select(AuditLog).where(AuditLog.id.in_(select(func.max(AuditLog.id)).where(*base).group_by(AuditLog.target))))}
    names = _Names(db, list(latest_rows.values()))
    actor_ids = {g[1] for g in grouped if g[1]} | {c[0] for c in created.values() if c[0]}
    people_by = {u.id: u for u in db.scalars(select(User).where(User.id.in_(list(actor_ids) or [0])))}

    def who(actor_id):
        u = people_by.get(actor_id)
        return {"actor_id": actor_id, "name": u.name if u else ("System" if actor_id is None else "Deleted account"),
                "role_label": audit_text.ROLE_LABEL.get(u.role if u else None)}

    by_target: dict[str, dict] = {}
    for target, actor_id, n, last in grouped:
        row = by_target.setdefault(target, {"target": target, "count": 0, "last_at": None, "people": []})
        row["count"] += n
        row["last_at"] = max(row["last_at"] or last, last)
        row["people"].append({**who(actor_id), "count": n})
    out = []
    for target, row in by_target.items():
        a = latest_rows.get(target)
        c = created.get(target)
        kind_, i = _split(target)
        out.append({
            "target": target, "label": names.label(a) if a else target,
            "link": names.link(a, user.role) if a else None,
            "exists": (i in names.scenarios) if kind_ == "scenario" else (i in names.classes) if kind_ == "class"
            else (i in names.users),
            "count": row["count"], "last_at": row["last_at"].isoformat() if row["last_at"] else None,
            "created_by": {**who(c[0]), "at": c[1].isoformat()} if c else None,
            "people": sorted(row["people"], key=lambda p: -p["count"]),
        })
    return sorted(out, key=lambda r: r["last_at"] or "", reverse=True)[:300]


@router.get("/export.csv")
def export_csv(conds: list = Depends(_common), user: User = Depends(viewer), db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).options(selectinload(AuditLog.actor)).where(*conds)
                      .order_by(AuditLog.id.desc()).limit(MAX_EXPORT + 1)).all()
    if len(rows) > MAX_EXPORT:
        raise HTTPException(413, f"That's more than {MAX_EXPORT:,} entries for one file. Narrow the dates or filters.")
    out = entries_out(db, rows, user)

    def details(e):
        parts = []
        for k, v in e["detail"].items():
            if k == "changes" and isinstance(v, list):
                parts.append("; ".join(map(str, v)))
            else:
                parts.append(f"{k}: {' → '.join(map(str, v)) if isinstance(v, list) else v}")
        return " | ".join(parts)
    body = exports.csv_bytes(
        ["When (UTC)", "Who", "Email", "Role", "Area", "What happened", "Item", "Action code", "Details"],
        [[e["created_at"], e["actor"], e["actor_email"] or "", e["actor_role_label"] or "", e["category_label"],
          e["summary"], e["target_label"], e["action"], details(e)] for e in out])
    audit(db, user, "audit.export", "audit", rows=len(out))
    db.commit()
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{exports.safe_filename("audit log", "csv")}"'})


def history_for(db: Session, user: User, target: str, limit: int = 200) -> list[dict]:
    """Every entry about one item, oldest first (used by the scenario builder's History)."""
    rows = db.scalars(select(AuditLog).options(selectinload(AuditLog.actor)).where(AuditLog.target == target)
                      .order_by(AuditLog.id.desc()).limit(limit)).all()
    return list(reversed(entries_out(db, rows, user)))

