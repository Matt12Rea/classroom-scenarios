"""Plain-language audit log: which area an action belongs to, one readable sentence
per entry, and a list of what changed when a scenario is saved.

Pure functions (no database, no web), so they are tested directly in
tests/test_logic.py. The audit router supplies the names of the people and items
involved; this module only turns them into words.
"""
from __future__ import annotations

# Areas shown as filters on the Audit log page, in display order. Each lists the
# action prefixes that belong to it.
CATEGORIES: dict[str, tuple[str, tuple[str, ...]]] = {
    "signin": ("Sign-in", ("auth.",)),
    "accounts": ("Accounts and roles", ("user.", "password.", "admin.bootstrap")),
    "scenarios": ("Scenarios", ("scenario.", "assignment.")),
    "courses": ("Courses", ("class.",)),
    "safety": ("Safety review", ("flag.", "session.", "message.")),
    "exports": ("Exports", ("conversation.export", "report.export", "audit.export")),
    "data": ("Data deletion", ("data.",)),
    "ai": ("AI connection", ("ai.",)),
    "system": ("System checks", ("it.",)),
}

ROLE_LABEL = {"student": "Student", "teacher": "Instructor", "admin": "Administrator",
              "it_support": "IT support", None: "System", "": "System"}

# Keys inside "detail" that are bookkeeping, not something to show a reader.
HIDDEN_KEYS = {"_role", "_by"}
# Keys IT support doesn't see: free text an administrator wrote while reviewing
# a student's conversation can quote the student.
PRIVATE_KEYS = {"note"}
# Actions whose detail can hold a PRIVATE_KEYS value. The audit search leaves their
# detail out for readers who can't see those values, or the search itself would
# reveal them (search for a word, see which entries match).
PRIVATE_ACTIONS = {"flag.review"}


def category_of(action: str) -> str:
    for key, (_, prefixes) in CATEGORIES.items():
        if any(action.startswith(p) for p in prefixes):
            return key
    return "other"


def category_label(key: str) -> str:
    return CATEGORIES.get(key, ("Other", ()))[0]


def _plural(n, word: str, many: str | None = None) -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 0
    return f"{n} {word if n == 1 else (many or word + 's')}"


def _q(text) -> str:
    return f"“{text}”" if text else "an untitled item"


def _role(r) -> str:
    return ROLE_LABEL.get(r, str(r or "").replace("_", " ").title())


def describe(action: str, detail: dict | None, target_label: str = "") -> str:
    """One sentence saying what happened, written for someone who wasn't there."""
    d = detail or {}
    t = target_label or "an item"
    title = d.get("title")
    sc = _q(title) if title else t

    if action == "auth.login":
        return "Signed in"
    if action == "auth.logout":
        return "Signed out (on every device)"
    if action == "auth.login_failed":
        why = {"password": "wrong password", "unknown": "no account with that email",
               "disabled": "account is disabled", "rate_limited": "too many attempts"}.get(d.get("reason"), "")
        return f"Failed sign-in for {d.get('email') or 'an unknown email'}" + (f" ({why})" if why else "")
    if action == "password.change":
        return "Changed their own password"

    if action == "user.create":
        return f"Created an account for {d.get('email') or t} ({_role(d.get('role'))})"
    if action == "user.update":
        parts = []
        if "name" in d:
            parts.append(f"renamed to {d['name']}")
        if isinstance(d.get("role"), list) and len(d["role"]) == 2:
            parts.append(f"role changed from {_role(d['role'][0])} to {_role(d['role'][1])}")
        if "active" in d:
            parts.append("account enabled" if d["active"] else "account disabled")
        return f"Changed {t}: " + "; ".join(parts) if parts else f"Changed {t}"
    if action == "user.reset_password":
        return f"Reset the password for {t}" + (" and emailed them a temporary password"
                                                if d.get("delivered") == "email" else "")
    if action == "user.reset_password_failed":
        return f"Tried to reset the password for {t}, but the email couldn't be sent, so nothing changed"
    if action == "user.sign_out":
        return f"Signed {t} out on every device"
    if action == "user.unlock":
        return f"Cleared sign-in lockouts for {d.get('email') or t}"
    if action == "user.delete":
        return f"Deleted the account for {d.get('email') or t}"
    if action == "user.import":
        skipped = d.get("skipped") or 0
        return (f"Imported {_plural(d.get('created', 0), 'account')}"
                + (f" ({_plural(skipped, 'row')} skipped)" if skipped else "")
                + (f" into {d['class_name']}" if d.get("class_name") else ""))
    if action == "user.transfer_scenarios":
        return (f"Moved {_plural(d.get('count', 0), 'scenario')} from {d.get('from_name') or t} "
                f"to {d.get('to_name') or 'another instructor'}")
    if action == "admin.bootstrap_create":
        return f"Created the first administrator account ({d.get('email', '')})"
    if action == "admin.bootstrap_reset":
        return f"Reset the administrator password from the server settings ({d.get('email', '')})"

    if action == "data.delete_student":
        return f"Deleted {_plural(d.get('sessions', 0), 'conversation')} belonging to {t}"
    if action == "data.purge":
        return (f"Deleted {_plural(d.get('deleted', 0), 'conversation')} with no activity for "
                f"{d.get('older_than_days')} days")

    if action == "scenario.create":
        return f"Created scenario {sc}" + (" from the example" if d.get("template") == "example" else "")
    if action == "scenario.update":
        n = len(d.get("changes") or [])
        return f"Edited scenario {sc}" + (f" ({_plural(n, 'change')})" if n else "")
    if action == "scenario.duplicate":
        return f"Made a copy of {_q(d.get('source_title')) if d.get('source_title') else 'a scenario'} as {sc}"
    if action == "scenario.publish":
        return f"Published scenario {sc}" + (" with example content still in it" if d.get("example_leftovers") else "")
    if action == "scenario.unpublish":
        return f"Unpublished scenario {sc}"
    if action == "scenario.archive":
        return f"Archived scenario {sc}"
    if action == "scenario.restore":
        return f"Restored scenario {sc} as a draft"
    if action == "scenario.delete":
        return f"Deleted scenario {sc}"
    if action == "assignment.add":
        due = f", due {d['due']}" if d.get("due") else ""
        return f"Assigned {sc} to {d.get('class_name') or 'a course'}{due}"
    if action == "assignment.update":
        return f"Changed the due date of {sc} in {d.get('class_name') or 'a course'} to {d.get('due') or 'no due date'}"
    if action == "assignment.remove":
        return f"Unassigned {sc} from {d.get('class_name') or 'a course'}"

    if action == "class.create":
        return f"Created course {_q(d.get('name'))}"
    if action == "class.update":
        parts = []
        if isinstance(d.get("name"), list):
            parts.append(f"renamed from {_q(d['name'][0])} to {_q(d['name'][1])}")
        if isinstance(d.get("teacher"), list):
            parts.append(f"instructor changed from {d['teacher'][0] or 'nobody'} to {d['teacher'][1] or 'nobody'}")
        return f"Changed course {t}" + (": " + "; ".join(parts) if parts else "")
    if action == "class.delete":
        return f"Deleted course {_q(d.get('name'))}"
    if action == "class.enroll":
        added = d.get("added") or []
        return f"Added {_plural(len(added), 'student')} to {t}"
    if action == "class.unenroll":
        return f"Removed {d.get('student_name') or 'a student'} from {t}"

    if action == "flag.review":
        status = {"dismissed": "dismissed it", "actioned": "took action", "open": "reopened it"}.get(d.get("status"), "")
        acts = d.get("actions") or []
        return "Reviewed a safety flag" + (f": {status}" if status else "") + (f" ({', '.join(acts)})" if acts else "")
    if action == "flag.report":
        return f"Reported a message in {t} for review"
    if action == "session.pause":
        return f"Paused {t}"
    if action == "session.resume":
        return f"Resumed {t} so the student can continue"
    if action == "message.hide":
        return "Hid a message from the student's transcript"
    if action == "message.unhide":
        return "Restored a hidden message"

    if action == "conversation.export":
        n = d.get("conversations", 1)
        return f"Exported {_plural(n, 'conversation')} as {str(d.get('format', '')).upper() or 'a file'}"
    if action == "report.export":
        return f"Exported results for {t} ({_plural(d.get('rows', 0), 'row')})"
    if action == "audit.export":
        return f"Exported the audit log ({_plural(d.get('rows', 0), 'entry', 'entries')})"

    if action == "ai.key.set":
        return f"Saved a new Claude API key ({d.get('hint') or 'hidden'})" + ("" if d.get("verified", True) else ", not yet verified")
    if action == "ai.key.remove":
        return "Removed the Claude API key saved in the dashboard"
    if action in ("ai.settings", "ai.model"):
        parts = []
        if "mode" in d:
            parts.append("switched to " + ("live replies" if d["mode"] == "claude" else "demo replies"))
        if "model" in d:
            parts.append(f"model set to {d['model']}")
        if "review_model" in d:
            parts.append(f"review model set to {d['review_model'] or 'the same model'}")
        if "ai_review" in d:
            parts.append("background safety review " + ("on" if d["ai_review"] else "off"))
        return "Changed AI settings" + (": " + "; ".join(parts) if parts else "")
    if action == "ai.test":
        return "Tested the AI connection: " + ("it worked" if d.get("ok") else f"it failed ({d.get('kind') or 'unknown'})")

    if action == "it.diagnostics":
        return (f"Ran the system checks: {_plural(d.get('failed', 0), 'problem')}, "
                f"{_plural(d.get('warnings', 0), 'warning')}")
    return action.replace(".", " ").replace("_", " ").capitalize() + (f" ({t})" if target_label else "")


def visible_detail(detail: dict | None, *, private: bool) -> dict:
    """The detail a reader may see. `private` hides free-text review notes (IT support)."""
    out = {}
    for k, v in (detail or {}).items():
        if k in HIDDEN_KEYS:
            continue
        if private and k in PRIVATE_KEYS and v:
            out[k] = "(hidden: only administrators can read review notes)"
            continue
        out[k] = v
    return out


# --------------------------------------------------------- scenario changes --
_SCENE_PARTS = (
    ("title", "title"), ("prompt", "description"), ("characters", "who's in it"),
    ("min_turns", "message limits"), ("wrap_after", "message limits"), ("fallback", "the “if no path is clear” rule"),
)
MAX_CHANGES = 40


def _short(text, n: int = 60) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def scenario_changes(before: dict, after: dict) -> list[str]:
    """What changed between two saves of a scenario, as short readable lines.
    Each argument: {"title", "description", "max_turns", "definition"} where the
    definition has been through scenario_schema.normalize()."""
    out: list[str] = []
    b, a = before.get("definition") or {}, after.get("definition") or {}

    if (before.get("title") or "") != (after.get("title") or ""):
        out.append(f"Renamed from {_q(_short(before.get('title')))} to {_q(_short(after.get('title')))}")
    if (before.get("description") or "") != (after.get("description") or ""):
        out.append("Changed the short description")
    if before.get("max_turns") != after.get("max_turns"):
        out.append(f"Message limit changed from {before.get('max_turns')} to {after.get('max_turns')}")
    for key, label in (("setting", "the setting"), ("feedback_guidance", "the feedback focus")):
        if (b.get(key) or "") != (a.get(key) or ""):
            out.append(f"Changed {label}")
    for key, label in (("objectives", "objective"), ("boundaries", "boundary")):
        old, new = list(b.get(key) or []), list(a.get(key) or [])
        if old != new:
            added = [x for x in new if x not in old]
            removed = [x for x in old if x not in new]
            for x in added:
                out.append(f"Added {label} {_q(_short(x))}")
            for x in removed:
                out.append(f"Removed {label} {_q(_short(x))}")
            if not added and not removed:
                out.append(f"Reordered the {key}")

    bc = {c["id"]: c for c in b.get("characters") or []}
    ac = {c["id"]: c for c in a.get("characters") or []}
    for cid, c in ac.items():
        if cid not in bc:
            out.append(f"Added character {_q(c.get('name') or 'unnamed')}")
            continue
        old = bc[cid]
        what = [lab for k, lab in (("name", "name"), ("role", "role"), ("traits", "personality"))
                if (old.get(k) or "") != (c.get(k) or "")]
        if what:
            who = c.get("name") or old.get("name") or "a character"
            out.append(f"Edited character {_q(who)} ({', '.join(what)})")
    for cid, c in bc.items():
        if cid not in ac:
            out.append(f"Removed character {_q(c.get('name') or 'unnamed')}")

    bn, an = b.get("nodes") or {}, a.get("nodes") or {}
    if b.get("start") != a.get("start") and a.get("start") in an:
        out.append(f"Starting scene is now {_q(an[a['start']].get('title'))}")
    for nid, n in an.items():
        if nid not in bn:
            out.append(f"Added scene {_q(n.get('title'))}" + (" (an ending)" if n.get("ending") else ""))
            continue
        o = bn[nid]
        what: list[str] = []
        for k, lab in _SCENE_PARTS:
            if o.get(k) != n.get(k) and lab not in what:
                what.append(lab)
        if bool(o.get("ending")) != bool(n.get("ending")):
            what.append("now an ending" if n.get("ending") else "no longer an ending")
        elif n.get("ending") and o.get("ending") != n.get("ending"):
            what.append("the outcome")
        if (o.get("choices") or []) != (n.get("choices") or []):
            ol, nl = [c.get("label") for c in o.get("choices") or []], [c.get("label") for c in n.get("choices") or []]
            added = [x for x in nl if x not in ol]
            removed = [x for x in ol if x not in nl]
            bits = [f"added path {_q(_short(x, 40))}" for x in added] + [f"removed path {_q(_short(x, 40))}" for x in removed]
            what.extend(bits or ["paths"])
        if what:
            out.append(f"Edited scene {_q(n.get('title') or o.get('title'))}: {', '.join(what)}")
    for nid, o in bn.items():
        if nid not in an:
            out.append(f"Deleted scene {_q(o.get('title'))}")

    if (b.get("example_kept") or []) != (a.get("example_kept") or []):
        out.append("Marked parts copied from the example as checked")
    if len(out) > MAX_CHANGES:
        out = out[:MAX_CHANGES] + [f"…and {len(out) - MAX_CHANGES} more"]
    return out
