"""Teacher tools: scenario authoring (SRS 3.1), classes and assignments,
analytics and reports (SRS 3.5)."""
from collections import Counter, defaultdict
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit_text, exports
from ..access import get_scenario_for_edit, taught_attempt, teacher_can_see_student
from ..database import get_db
from ..models import (Assignment, AuditLog, Classroom, Decision, Enrollment, Flag, PlaySession, Scenario, User,
                      audit, now)
from ..scenario_schema import (DEFAULT_BOUNDARIES, EXAMPLE_DESCRIPTION, EXAMPLE_TITLE, from_example, normalize,
                               validate)
from ..security import require
from ..transcripts import conversation_record

router = APIRouter(prefix="/api", tags=["teacher"])
staff = require("teacher", "admin")


# ================================================================ scenarios ==
def _scenario_facts(db: Session, ids: list[int]) -> tuple[dict, dict, dict]:
    """Assignments (with course size), attempt counts and creators for many scenarios
    in four queries, so the scenario list doesn't make several queries per scenario."""
    ids = ids or [0]
    sizes = dict(db.execute(select(Enrollment.class_id, func.count(Enrollment.id)).group_by(Enrollment.class_id)).all())
    assigns: dict[int, list] = {}
    for a, c in db.execute(select(Assignment, Classroom).join(Classroom, Classroom.id == Assignment.class_id)
                           .where(Assignment.scenario_id.in_(ids)).order_by(Classroom.name)).all():
        assigns.setdefault(a.scenario_id, []).append(
            {"class_id": c.id, "class_name": c.name, "students": sizes.get(c.id, 0),
             "due_at": a.due_at.isoformat() if a.due_at else None,
             "assigned_at": a.created_at.isoformat() if a.created_at else None})
    played = dict(db.execute(select(PlaySession.scenario_id, func.count(PlaySession.id)).where(
        PlaySession.scenario_id.in_(ids), PlaySession.is_preview.is_(False)).group_by(PlaySession.scenario_id)).all())
    created = {}
    for target, name, at in db.execute(
            select(AuditLog.target, User.name, AuditLog.created_at).outerjoin(User, User.id == AuditLog.actor_id)
            .where(AuditLog.action == "scenario.create", AuditLog.target.in_([f"scenario:{i}" for i in ids]))):
        created[int(target.split(":")[1])] = {"name": name or "System", "at": at.isoformat() if at else None}
    return assigns, played, created


def scenario_out(db: Session, sc: Scenario, full: bool = False, facts: tuple | None = None) -> dict:
    assigns, played, created = facts or _scenario_facts(db, [sc.id])
    d = normalize(sc.definition)
    v = validate(sc.title, d, sc.description)
    out = {"id": sc.id, "title": sc.title, "description": sc.description, "status": sc.status,
           "max_turns": sc.max_turns, "owner_id": sc.owner_id, "owner_name": sc.owner.name if sc.owner else "",
           "created_by": created.get(sc.id) or {"name": sc.owner.name if sc.owner else "", "at":
                                                sc.created_at.isoformat() if sc.created_at else None},
           "updated_at": sc.updated_at.isoformat() if sc.updated_at else None,
           "scene_count": len(d["nodes"]), "sessions": played.get(sc.id, 0),
           "character_count": len(d["characters"]),
           "ending_count": sum(1 for n in d["nodes"].values() if n["ending"]),
           "ready": not v["errors"], "example_leftovers": len(v["leftovers"]),
           "assignments": assigns.get(sc.id, [])}
    if full:
        out["definition"] = d
        out["validation"] = v
    return out


@router.get("/scenarios")
def list_scenarios(user: User = Depends(staff), db: Session = Depends(get_db)):
    q = select(Scenario).order_by(Scenario.updated_at.desc())
    if user.role == "teacher":
        q = q.where(Scenario.owner_id == user.id)
    rows = db.scalars(q).all()
    facts = _scenario_facts(db, [sc.id for sc in rows])
    return [scenario_out(db, sc, facts=facts) for sc in rows]


class ScenarioIn(BaseModel):
    title: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=4000)
    definition: dict = Field(default_factory=dict)
    max_turns: int = Field(default=30, ge=1, le=200)


class CreateReq(ScenarioIn):
    template: str = "blank"     # blank | example


@router.post("/scenarios")
def create_scenario(req: CreateReq, user: User = Depends(require("teacher", "admin")),
                    db: Session = Depends(get_db)):           # REQ-3.1.1
    if req.template == "example":
        # A copy, never the shared EXAMPLE itself, marked so leftovers can be pointed out.
        d, title = from_example(), req.title or EXAMPLE_TITLE
        desc = req.description or EXAMPLE_DESCRIPTION
    else:
        d = normalize(req.definition) if req.definition else normalize({
            "boundaries": DEFAULT_BOUNDARIES, "characters": [], "start": "scene_1",
            "nodes": {"scene_1": {"title": "Opening scene", "prompt": "", "choices": []}}})
        title, desc = req.title or "Untitled scenario", req.description
    sc = Scenario(owner_id=user.id, title=title, description=desc, definition=d, max_turns=req.max_turns)
    db.add(sc)
    db.flush()
    audit(db, user, "scenario.create", f"scenario:{sc.id}", title=title, template=req.template)
    db.commit()
    return scenario_out(db, sc, full=True)


@router.get("/scenarios/{scenario_id}")
def get_scenario(scenario_id: int, user: User = Depends(staff), db: Session = Depends(get_db)):
    return scenario_out(db, get_scenario_for_edit(db, user, scenario_id), full=True)


@router.put("/scenarios/{scenario_id}")
def update_scenario(scenario_id: int, req: ScenarioIn, user: User = Depends(staff),
                    db: Session = Depends(get_db)):
    sc = get_scenario_for_edit(db, user, scenario_id)
    d = normalize(req.definition)
    if not req.title.strip():
        raise HTTPException(422, {"message": "Give the scenario a title before saving.",
                                  "errors": [{"field": "title", "message": "Give the scenario a title."}]})
    if sc.status == "published":
        v = validate(req.title, d)
        if v["errors"]:
            raise HTTPException(422, {"message": "This scenario is live, so it can't be saved with problems. "
                                                 "Fix the highlighted fields or unpublish it first.",
                                      "errors": v["errors"]})
    before = {"title": sc.title, "description": sc.description, "max_turns": sc.max_turns,
              "definition": normalize(sc.definition)}
    sc.title, sc.description, sc.definition, sc.max_turns = req.title.strip(), req.description, d, req.max_turns
    changes = audit_text.scenario_changes(before, {"title": sc.title, "description": sc.description,
                                                   "max_turns": sc.max_turns, "definition": d})
    if changes:     # saving without changing anything isn't worth an entry
        sc.updated_at = now()
        audit(db, user, "scenario.update", f"scenario:{sc.id}", title=sc.title, changes=changes)
    db.commit()
    return scenario_out(db, sc, full=True)


@router.get("/scenarios/{scenario_id}/history")
def history(scenario_id: int, user: User = Depends(staff), db: Session = Depends(get_db)):
    """Who created the scenario and every change since, oldest first."""
    from .audit import history_for
    sc = get_scenario_for_edit(db, user, scenario_id)
    return history_for(db, user, f"scenario:{sc.id}")


@router.post("/scenarios/{scenario_id}/restore")
def restore(scenario_id: int, user: User = Depends(staff), db: Session = Depends(get_db)):
    """Bring an archived scenario back as a draft."""
    sc = get_scenario_for_edit(db, user, scenario_id)
    if sc.status == "archived":
        sc.status = "draft"
        audit(db, user, "scenario.restore", f"scenario:{sc.id}", title=sc.title)
        db.commit()
    return scenario_out(db, sc, full=True)


class ValidateReq(BaseModel):
    title: str = ""
    description: str | None = None
    definition: dict = Field(default_factory=dict)


@router.post("/scenarios/validate")
def validate_draft(req: ValidateReq, user: User = Depends(staff)):
    return validate(req.title, normalize(req.definition), req.description)


@router.post("/scenarios/{scenario_id}/publish")
def publish(scenario_id: int, allow_example_content: bool = False, user: User = Depends(staff),
            db: Session = Depends(get_db)):
    sc = get_scenario_for_edit(db, user, scenario_id)
    v = validate(sc.title, normalize(sc.definition), sc.description)
    if v["errors"]:                                                  # REQ-3.1.6
        n = len(v["errors"])
        raise HTTPException(422, {"message": f"Fix {n} problem{'' if n == 1 else 's'} before publishing.",
                                  "errors": v["errors"]})
    if v["leftovers"] and not allow_example_content:
        # Not an error (the example is a valid scenario), but publishing a mix of new and
        # example scenes sends students into the bank story halfway through, so ask first.
        n = len(v["leftovers"])
        raise HTTPException(409, {"code": "example_leftovers",
                                  "message": f"{n} part{'' if n == 1 else 's'} of this scenario still come from the "
                                             "example. Check them before publishing.",
                                  "leftovers": v["leftovers"]})
    sc.status = "published"
    audit(db, user, "scenario.publish", f"scenario:{sc.id}", title=sc.title,
          **({"example_leftovers": len(v["leftovers"])} if v["leftovers"] else {}))
    db.commit()
    return scenario_out(db, sc, full=True)


@router.post("/scenarios/{scenario_id}/unpublish")
def unpublish(scenario_id: int, user: User = Depends(staff), db: Session = Depends(get_db)):
    sc = get_scenario_for_edit(db, user, scenario_id)
    sc.status = "draft"
    audit(db, user, "scenario.unpublish", f"scenario:{sc.id}", title=sc.title)
    db.commit()
    return scenario_out(db, sc, full=True)


@router.post("/scenarios/{scenario_id}/archive")
def archive(scenario_id: int, user: User = Depends(staff), db: Session = Depends(get_db)):
    sc = get_scenario_for_edit(db, user, scenario_id)
    sc.status = "archived"
    audit(db, user, "scenario.archive", f"scenario:{sc.id}", title=sc.title)
    db.commit()
    return scenario_out(db, sc, full=True)


@router.post("/scenarios/{scenario_id}/duplicate")
def duplicate(scenario_id: int, user: User = Depends(require("teacher", "admin")), db: Session = Depends(get_db)):
    src = get_scenario_for_edit(db, user, scenario_id)
    sc = Scenario(owner_id=user.id, title=f"{src.title[:190]} (copy)", description=src.description,
                  definition=normalize(src.definition), max_turns=src.max_turns)
    db.add(sc)
    db.flush()
    audit(db, user, "scenario.create", f"scenario:{sc.id}", title=sc.title, template="copy", source_id=src.id)
    audit(db, user, "scenario.duplicate", f"scenario:{src.id}", title=sc.title, source_title=src.title, copy_id=sc.id)
    db.commit()
    return scenario_out(db, sc, full=True)


@router.delete("/scenarios/{scenario_id}")
def delete_scenario(scenario_id: int, user: User = Depends(staff), db: Session = Depends(get_db)):
    sc = get_scenario_for_edit(db, user, scenario_id)
    played = db.scalar(select(func.count(PlaySession.id)).where(
        PlaySession.scenario_id == sc.id, PlaySession.is_preview.is_(False)))
    if played:
        raise HTTPException(409, "Students have played this scenario. Archive it instead so their results are kept.")
    audit(db, user, "scenario.delete", f"scenario:{sc.id}", title=sc.title)
    db.delete(sc)
    db.commit()
    return {"ok": True}


class AssignReq(BaseModel):
    class_id: int
    due_at: datetime | None = None


@router.post("/scenarios/{scenario_id}/assignments")
def assign(scenario_id: int, req: AssignReq, user: User = Depends(staff), db: Session = Depends(get_db)):
    sc = get_scenario_for_edit(db, user, scenario_id)
    cl = db.get(Classroom, req.class_id)
    if not cl or (user.role == "teacher" and cl.teacher_id != user.id):
        raise HTTPException(404, "Course not found.")
    if sc.status != "published":
        raise HTTPException(409, "Publish the scenario before assigning it.")
    a = db.scalar(select(Assignment).where(Assignment.scenario_id == sc.id, Assignment.class_id == cl.id))
    due = req.due_at.date().isoformat() if req.due_at else None
    if a:
        if (a.due_at.date().isoformat() if a.due_at else None) != due:
            audit(db, user, "assignment.update", f"scenario:{sc.id}", title=sc.title, class_id=cl.id,
                  class_name=cl.name, due=due)
        a.due_at = req.due_at
    else:
        db.add(Assignment(scenario_id=sc.id, class_id=cl.id, due_at=req.due_at))
        audit(db, user, "assignment.add", f"scenario:{sc.id}", title=sc.title, class_id=cl.id,
              class_name=cl.name, due=due)
    db.commit()
    return scenario_out(db, sc, full=True)


@router.delete("/scenarios/{scenario_id}/assignments/{class_id}")
def unassign(scenario_id: int, class_id: int, user: User = Depends(staff), db: Session = Depends(get_db)):
    sc = get_scenario_for_edit(db, user, scenario_id)
    a = db.scalar(select(Assignment).where(Assignment.scenario_id == sc.id, Assignment.class_id == class_id))
    if a:
        cl = db.get(Classroom, class_id)
        audit(db, user, "assignment.remove", f"scenario:{sc.id}", title=sc.title, class_id=class_id,
              class_name=cl.name if cl else "")
        db.delete(a)
        db.commit()
    return scenario_out(db, sc, full=True)


# ================================================================== classes ==
def class_out(db: Session, cl: Classroom) -> dict:
    students = db.scalars(select(User).join(Enrollment, Enrollment.student_id == User.id)
                          .where(Enrollment.class_id == cl.id).order_by(User.name)).all()
    assigned = db.execute(select(Assignment, Scenario).join(Scenario, Scenario.id == Assignment.scenario_id)
                          .where(Assignment.class_id == cl.id)
                          .order_by(Assignment.due_at.is_(None), Assignment.due_at, Scenario.title)).all()
    return {"id": cl.id, "name": cl.name, "teacher_id": cl.teacher_id,
            "teacher_name": cl.teacher.name if cl.teacher else None,
            "students": [{"id": s.id, "name": s.name, "email": s.email, "active": s.active} for s in students],
            # What students in this course see: only published scenarios are visible to them.
            "scenarios": [{"id": sc.id, "title": sc.title, "status": sc.status,
                           "visible": sc.status == "published",
                           "due_at": a.due_at.isoformat() if a.due_at else None,
                           "assigned_at": a.created_at.isoformat() if a.created_at else None}
                          for a, sc in assigned]}


def _class_for_edit(db, user, class_id) -> Classroom:
    cl = db.get(Classroom, class_id)
    if not cl or (user.role == "teacher" and cl.teacher_id != user.id):
        raise HTTPException(404, "Course not found.")
    return cl


@router.get("/classes")
def list_classes(user: User = Depends(staff), db: Session = Depends(get_db)):
    q = select(Classroom).order_by(Classroom.name)
    if user.role == "teacher":
        q = q.where(Classroom.teacher_id == user.id)
    return [class_out(db, c) for c in db.scalars(q)]


class ClassReq(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    teacher_id: int | None = None


@router.post("/classes")
def create_class(req: ClassReq, user: User = Depends(staff), db: Session = Depends(get_db)):
    teacher_id = user.id if user.role == "teacher" else req.teacher_id
    if teacher_id:
        t = db.get(User, teacher_id)
        if not t or t.role != "teacher":
            raise HTTPException(422, "Choose an instructor account for this course.")
    if not req.name.strip():
        raise HTTPException(422, "Give the course a name.")
    cl = Classroom(name=req.name.strip(), teacher_id=teacher_id)
    db.add(cl)
    db.flush()
    audit(db, user, "class.create", f"class:{cl.id}", name=cl.name)
    db.commit()
    return class_out(db, cl)


@router.patch("/classes/{class_id}")
def update_class(class_id: int, req: ClassReq, user: User = Depends(staff), db: Session = Depends(get_db)):
    cl = _class_for_edit(db, user, class_id)
    if not req.name.strip():
        raise HTTPException(422, "Give the course a name.")
    changes = {}
    if cl.name != req.name.strip():
        changes["name"] = [cl.name, req.name.strip()]
        cl.name = req.name.strip()
    if user.role == "admin" and req.teacher_id is not None and req.teacher_id != cl.teacher_id:
        t = db.get(User, req.teacher_id)
        if not t or t.role != "teacher":
            raise HTTPException(422, "Choose an instructor account for this course.")
        changes["teacher"] = [cl.teacher.name if cl.teacher else None, t.name]
        cl.teacher_id = req.teacher_id
    if changes:
        audit(db, user, "class.update", f"class:{cl.id}", **changes)
    db.commit()
    db.refresh(cl)
    return class_out(db, cl)


@router.delete("/classes/{class_id}")
def delete_class(class_id: int, user: User = Depends(staff), db: Session = Depends(get_db)):
    cl = _class_for_edit(db, user, class_id)
    audit(db, user, "class.delete", f"class:{cl.id}", name=cl.name)
    db.delete(cl)
    db.commit()
    return {"ok": True}


class EnrollReq(BaseModel):
    emails: list[str] = Field(max_length=2000)


@router.post("/classes/{class_id}/students")
def enroll(class_id: int, req: EnrollReq, user: User = Depends(staff), db: Session = Depends(get_db)):
    """Add existing student accounts by email. Accounts are created by admins."""
    cl = _class_for_edit(db, user, class_id)
    added, missing, seen = [], [], set()
    for raw in req.emails:
        email = raw.strip().lower()
        if not email or email in seen:      # the same address pasted twice is added once
            continue
        seen.add(email)
        s = db.scalar(select(User).where(User.email == email, User.role == "student"))
        if not s:
            missing.append(email)
            continue
        if not db.scalar(select(Enrollment.id).where(Enrollment.class_id == cl.id, Enrollment.student_id == s.id)):
            db.add(Enrollment(class_id=cl.id, student_id=s.id))
            added.append(email)
    if added or missing:
        audit(db, user, "class.enroll", f"class:{cl.id}", name=cl.name, added=added, not_found=missing)
    db.commit()
    return {**class_out(db, cl), "added": added, "not_found": missing}


@router.delete("/classes/{class_id}/students/{student_id}")
def unenroll(class_id: int, student_id: int, user: User = Depends(staff), db: Session = Depends(get_db)):
    cl = _class_for_edit(db, user, class_id)
    e = db.scalar(select(Enrollment).where(Enrollment.class_id == cl.id, Enrollment.student_id == student_id))
    if e:
        st = db.get(User, student_id)
        db.delete(e)
        audit(db, user, "class.unenroll", f"class:{cl.id}", name=cl.name, student_id=student_id,
              student_name=st.name if st else None)
        db.commit()
    return class_out(db, cl)


# ================================================================ analytics ==
def _filtered_sessions(db, sc_id, class_id, date_from, date_to, student_ids=None, viewer: User | None = None):
    q = select(PlaySession).where(PlaySession.scenario_id == sc_id, PlaySession.is_preview.is_(False),
                                  PlaySession.status != "abandoned")
    if viewer is not None and viewer.role == "teacher":
        q = q.where(taught_attempt(viewer.id))         # the attempts they may open (access.can_view_session)
    if date_from:
        q = q.where(PlaySession.started_at >= date_from)
    if date_to:
        q = q.where(PlaySession.started_at <= date_to)
    if student_ids is not None:
        q = q.where(PlaySession.student_id.in_(student_ids))
    return db.scalars(q.order_by(PlaySession.id)).all()


def _roster(db, sc: Scenario, user: User, class_id: int | None):
    """Students the viewer may see who have this scenario assigned."""
    q = (select(User, Classroom).join(Enrollment, Enrollment.student_id == User.id)
         .join(Classroom, Classroom.id == Enrollment.class_id)
         .join(Assignment, Assignment.class_id == Classroom.id)
         .where(Assignment.scenario_id == sc.id))
    if user.role == "teacher":
        q = q.where(Classroom.teacher_id == user.id)
    if class_id:
        q = q.where(Classroom.id == class_id)
    roster = {}
    for u, c in db.execute(q.order_by(User.name)).all():
        roster.setdefault(u.id, (u, c.name))
    return roster


@router.get("/scenarios/{scenario_id}/analytics")
def analytics(scenario_id: int, class_id: int | None = None, date_from: datetime | None = Query(None, alias="from"),
              date_to: datetime | None = Query(None, alias="to"), user: User = Depends(staff),
              db: Session = Depends(get_db)):
    sc = get_scenario_for_edit(db, user, scenario_id)
    d = normalize(sc.definition)
    roster = _roster(db, sc, user, class_id)
    sessions = _filtered_sessions(db, sc.id, class_id, date_from, date_to, list(roster), user)
    latest: dict[int, PlaySession] = {}
    attempts = Counter()
    for s in sessions:
        latest[s.student_id] = s
        attempts[s.student_id] += 1
    flags = Counter(dict(db.execute(select(Flag.student_id, func.count(Flag.id)).where(
        Flag.session_id.in_([s.id for s in sessions] or [0])).group_by(Flag.student_id)).all()))

    students = []
    for uid, (u, cname) in roster.items():
        s = latest.get(uid)
        students.append({"student_id": uid, "name": u.name, "email": u.email, "class_name": cname,
                         "status": s.status if s else "not_started", "attempts": attempts[uid],
                         "outcome": s.outcome if s else None, "outcome_type": s.outcome_type if s else None,
                         "turns": s.turns if s else 0, "session_id": s.id if s else None,
                         "last_activity": s.updated_at.isoformat() if s else None, "flags": flags[uid]})

    done = [s for s in latest.values() if s.status == "completed"]
    mins = [(s.completed_at - s.started_at).total_seconds() / 60 for s in done if s.completed_at and s.started_at]
    outcomes = Counter((s.outcome, s.outcome_type) for s in done)
    choice_counts: dict[str, Counter] = defaultdict(Counter)
    for dec in db.scalars(select(Decision).where(Decision.session_id.in_([s.id for s in sessions] or [0]))):
        choice_counts[dec.node][dec.choice] += 1
    return {
        "scenario": {"id": sc.id, "title": sc.title, "status": sc.status},
        "summary": {"assigned": len(roster), "started": len(latest), "completed": len(done),
                    "success": sum(1 for s in done if s.outcome_type == "success"),
                    "partial": sum(1 for s in done if s.outcome_type == "partial"),
                    "fail": sum(1 for s in done if s.outcome_type == "fail"),
                    "avg_turns": round(sum(s.turns for s in done) / len(done), 1) if done else None,
                    "avg_minutes": round(sum(mins) / len(mins), 1) if mins else None},
        "outcomes": [{"label": k[0], "type": k[1], "count": v} for k, v in outcomes.most_common()],
        "decisions": [{"node": nid, "node_title": d["nodes"].get(nid, {}).get("title", nid),
                       "choices": [{"label": c["label"], "count": choice_counts[nid].get(c["label"], 0)}
                                   for c in d["nodes"].get(nid, {}).get("choices", [])]}
                      for nid in d["nodes"] if not d["nodes"][nid]["ending"]],
        "students": students,
    }


@router.get("/scenarios/{scenario_id}/export.csv")
def export_csv(scenario_id: int, class_id: int | None = None,
               date_from: datetime | None = Query(None, alias="from"),
               date_to: datetime | None = Query(None, alias="to"),
               user: User = Depends(staff), db: Session = Depends(get_db)):   # REQ-3.5.7
    """Results summary: one row per attempt."""
    sc = get_scenario_for_edit(db, user, scenario_id)
    roster = _roster(db, sc, user, class_id)
    sessions = _filtered_sessions(db, sc.id, class_id, date_from, date_to, list(roster), user)
    rows = []
    for s in sessions:
        u, cname = roster[s.student_id]
        path = " > ".join(x.choice for x in db.scalars(
            select(Decision).where(Decision.session_id == s.id).order_by(Decision.id)))
        rows.append([u.name, u.email, cname, s.attempt, s.status, s.outcome or "", s.outcome_type or "", s.turns,
                     path, s.started_at.isoformat() if s.started_at else "",
                     s.completed_at.isoformat() if s.completed_at else ""])
    audit(db, user, "report.export", f"scenario:{sc.id}", rows=len(sessions))
    db.commit()
    name = exports.safe_filename(f"{sc.title} results", "csv")
    return Response(exports.results_csv(rows), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _export_conversations(db: Session, user: User, scenario_id: int, fmt: str, class_id, date_from, date_to):
    """Every logged conversation for one scenario (respecting the Results filters)."""
    sc = get_scenario_for_edit(db, user, scenario_id)
    roster = _roster(db, sc, user, class_id)
    sessions = _filtered_sessions(db, sc.id, class_id, date_from, date_to, list(roster), user)
    cap = exports.MAX_PDF_CONVERSATIONS if fmt == "pdf" else exports.MAX_CSV_CONVERSATIONS
    if len(sessions) > cap:
        raise HTTPException(413, f"That's {len(sessions)} conversations, which is too many for one "
                                 f"{fmt.upper()} file (the limit is {cap}). Filter by course or date and try again.")
    records = [conversation_record(db, s, course=roster[s.student_id][1]) for s in sessions]
    if fmt == "pdf":
        body = exports.conversations_pdf(records, title=f"Conversations: {sc.title}", generated_by=user.name)
        media = "application/pdf"
    else:
        body, media = exports.conversations_csv(records), "text/csv; charset=utf-8"
    audit(db, user, "conversation.export", f"scenario:{sc.id}", format=fmt, conversations=len(records))
    db.commit()
    name = exports.safe_filename(f"{sc.title} conversations", fmt)
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/scenarios/{scenario_id}/conversations.csv")
def export_conversations_csv(scenario_id: int, class_id: int | None = None,
                             date_from: datetime | None = Query(None, alias="from"),
                             date_to: datetime | None = Query(None, alias="to"),
                             user: User = Depends(staff), db: Session = Depends(get_db)):
    return _export_conversations(db, user, scenario_id, "csv", class_id, date_from, date_to)


@router.get("/scenarios/{scenario_id}/conversations.pdf")
def export_conversations_pdf(scenario_id: int, class_id: int | None = None,
                             date_from: datetime | None = Query(None, alias="from"),
                             date_to: datetime | None = Query(None, alias="to"),
                             user: User = Depends(staff), db: Session = Depends(get_db)):
    return _export_conversations(db, user, scenario_id, "pdf", class_id, date_from, date_to)


def _taught_session_filter(user: User) -> list:
    """For an instructor: only attempts by students in a course they teach where the
    scenario is assigned (so the list matches what they can open)."""
    if user.role != "teacher":
        return []
    return [taught_attempt(user.id)]


@router.get("/teacher/overview")
def overview(user: User = Depends(staff), db: Session = Depends(get_db)):
    sc_q = select(Scenario.id)
    if user.role == "teacher":
        sc_q = sc_q.where(Scenario.owner_id == user.id)
    sc_ids = list(db.scalars(sc_q)) or [0]
    recent = db.execute(
        select(PlaySession, User, Scenario).join(User, User.id == PlaySession.student_id)
        .join(Scenario, Scenario.id == PlaySession.scenario_id)
        .where(PlaySession.scenario_id.in_(sc_ids), PlaySession.is_preview.is_(False),
               PlaySession.status != "abandoned", *_taught_session_filter(user))
        .order_by(PlaySession.updated_at.desc()).limit(12)).all()
    counts = dict(db.execute(select(Scenario.status, func.count(Scenario.id))
                             .where(Scenario.id.in_(sc_ids)).group_by(Scenario.status)).all())
    return {
        "scenarios": counts,
        "classes": len(list(db.scalars(select(Classroom.id).where(Classroom.teacher_id == user.id)))),
        "in_progress": db.scalar(select(func.count(PlaySession.id)).where(
            PlaySession.scenario_id.in_(sc_ids), PlaySession.status == "in_progress",
            PlaySession.is_preview.is_(False))) or 0,
        "completed": db.scalar(select(func.count(PlaySession.id)).where(
            PlaySession.scenario_id.in_(sc_ids), PlaySession.status == "completed",
            PlaySession.is_preview.is_(False))) or 0,
        "recent": [{"session_id": s.id, "student": u.name, "scenario": sc.title, "status": s.status,
                    "outcome": s.outcome, "outcome_type": s.outcome_type,
                    "updated_at": s.updated_at.isoformat()} for s, u, sc in recent],
    }


@router.get("/students/{student_id}/sessions")
def student_history(student_id: int, user: User = Depends(staff), db: Session = Depends(get_db)):
    """A student's attempts. Instructors see only attempts at their own scenarios."""
    if user.role == "teacher" and not teacher_can_see_student(db, user, student_id):
        raise HTTPException(404, "Student not found.")
    q = select(PlaySession, Scenario).join(Scenario, Scenario.id == PlaySession.scenario_id).where(
        PlaySession.student_id == student_id, PlaySession.is_preview.is_(False))
    if user.role == "teacher":
        q = q.where(Scenario.owner_id == user.id, taught_attempt(user.id))
    return [{"session_id": s.id, "scenario": sc.title, "status": s.status, "outcome": s.outcome,
             "outcome_type": s.outcome_type, "turns": s.turns, "attempt": s.attempt,
             "updated_at": s.updated_at.isoformat()}
            for s, sc in db.execute(q.order_by(PlaySession.id.desc())).all()]
