"""Who may see what. Kept in one place so the rules are easy to audit (NFR-5.3.6/5.3.7)."""
from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .models import Assignment, Classroom, Enrollment, PlaySession, Scenario, User


def student_class_ids(db: Session, student_id: int) -> list[int]:
    return list(db.scalars(select(Enrollment.class_id).where(Enrollment.student_id == student_id)))


def teacher_class_ids(db: Session, teacher_id: int) -> list[int]:
    return list(db.scalars(select(Classroom.id).where(Classroom.teacher_id == teacher_id)))


def is_assigned_to(db: Session, scenario_id: int, student_id: int) -> bool:
    return db.scalar(
        select(Assignment.id).join(Enrollment, Enrollment.class_id == Assignment.class_id)
        .where(Assignment.scenario_id == scenario_id, Enrollment.student_id == student_id).limit(1)
    ) is not None


def can_manage_scenario(user: User, sc: Scenario) -> bool:
    return user.role == "admin" or (user.role == "teacher" and sc.owner_id == user.id)


def get_scenario_for_edit(db: Session, user: User, scenario_id: int) -> Scenario:
    sc = db.get(Scenario, scenario_id)
    if not sc or not can_manage_scenario(user, sc):
        raise HTTPException(404, "Scenario not found.")
    return sc


def teacher_can_see_student(db: Session, teacher: User, student_id: int) -> bool:
    return db.scalar(
        select(Enrollment.id).join(Classroom, Classroom.id == Enrollment.class_id)
        .where(Classroom.teacher_id == teacher.id, Enrollment.student_id == student_id).limit(1)
    ) is not None


def teacher_assigned_scenario_to(db: Session, teacher: User, scenario_id: int, student_id: int) -> bool:
    """True if the scenario is assigned to one of this instructor's courses and the
    student is enrolled in that course."""
    return db.scalar(
        select(Assignment.id).join(Classroom, Classroom.id == Assignment.class_id)
        .join(Enrollment, Enrollment.class_id == Classroom.id)
        .where(Assignment.scenario_id == scenario_id, Classroom.teacher_id == teacher.id,
               Enrollment.student_id == student_id).limit(1)
    ) is not None


def taught_attempt(teacher_id: int):
    """SQL condition on PlaySession: an attempt this instructor may see. The scenario must be
    assigned in a course they teach, the student enrolled in that course, and the attempt
    started after the student joined it. Without that last part an instructor could add
    another instructor's students to a course of their own (any student account can be
    added by email) and read the work they did for someone else.
    Enrollments from before the join date was recorded count as always (no change for them)."""
    return (select(Enrollment.id).join(Classroom, Classroom.id == Enrollment.class_id)
            .join(Assignment, Assignment.class_id == Classroom.id)
            .where(Classroom.teacher_id == teacher_id,
                   Assignment.scenario_id == PlaySession.scenario_id,
                   Enrollment.student_id == PlaySession.student_id,
                   or_(Enrollment.created_at.is_(None), Enrollment.created_at <= PlaySession.started_at))
            .exists())


def can_view_session(db: Session, user: User, s: PlaySession) -> bool:
    if user.role == "admin":
        return True
    if user.role == "student":
        return s.student_id == user.id
    if user.role == "teacher":
        if s.student_id == user.id:            # their own preview runs
            return True
        # A student's attempt, only if the scenario is assigned in a course this instructor
        # teaches and the student is enrolled in it. Owning the scenario isn't enough: an
        # administrator can assign it in another instructor's course, or move scenarios
        # between instructors, and those students' work stays with their own instructor
        # (the same rule as the Results page). See taught_attempt.
        return db.scalar(select(PlaySession.id).where(PlaySession.id == s.id, taught_attempt(user.id))) is not None
    return False   # it_support: no access to student conversations (privacy)


def get_session_for_view(db: Session, user: User, session_id: int) -> PlaySession:
    s = db.get(PlaySession, session_id)
    if not s or not can_view_session(db, user, s):
        raise HTTPException(404, "Session not found.")
    return s
