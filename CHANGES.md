# Version 2.1: what changed

No database tables changed: version 2.1 runs on a 2.0 database as it is. A rebuilt
`frontend/dist` is included. Audit entries made before 2.1 still show; they just have
less detail.

## Audit log (administrators and IT support)

* **Far more is recorded.** New: sign-ins and failed sign-ins (with the reason and
  address, never the password), every scenario save (with a list of exactly what
  changed: “Edited scene “Options”: description, added path “…””), copies, assigning
  and unassigning a scenario to a course and due-date changes, course renames and
  instructor changes, user imports, reports from students and instructors, moving an
  instructor's scenarios, and every IT support action. Saving without changing
  anything adds nothing. Each entry keeps the person's role and name at the time, so
  it still reads correctly after a role change or after the account is deleted.
* **Readable.** Every entry is a sentence (“Assigned “Friday night triage” to NURS 220,
  due 2026-12-12”), with an area, the person's role and a link to the item. Open any
  entry for the details.
* **Three views.** *Timeline*; *By person* (open someone to see everything they did);
  *By scenario, course or account* (who created it, then open each person under it to
  see the changes they made). Filters for text, area, role and dates, paging, and a
  CSV export (itself audited).
* **Scenario history in the builder.** Under a scenario's title: “Created by …” and a
  History link showing every change grouped by person. Instructors see this for
  their own scenarios.

## IT support

* **Audit log** in IT support's navigation, including what administrators did.
  Administrators' free-text review notes are hidden from IT support (they can quote
  students).
* **System status, rebuilt:** database and AI health, sign-ins in the last 24 hours,
  account and content counts, 14 days of activity (AI replies, reply time, tokens,
  attempts, flags raised, failed sign-ins: counts only), the server's settings, and
  “What administrators did recently”.
* **Run system checks:** database read and write, secret key, HTTPS, AI connection,
  a stored key that can't be decrypted, background review, number of
  administrators, PDF exports, website files, demo accounts on a production site,
  shared rate limits, paused sessions waiting. Each problem says what to do.
* **Help desk:** find any account and see whether it can sign in (locked out, waiting
  for first sign-in, disabled, failed attempts today). For students and instructors:
  reset a password, sign out on every device, clear a lockout. A *Failed sign-ins*
  tab lists everyone who couldn't get in, including emails with no account. Admin and
  IT accounts, and enabling disabled accounts, stay with administrators.
* Administrators get the same System status page (Administration → System status).

## Scenarios started from the example

* Scenarios made from the example are marked, and the builder now finds every scene,
  character and overview field still holding the example's text, including partly
  rewritten scenes (“still has the example's path “…””). It says where the student
  will jump back into the bank story (“Students who reach it from “Who goes first?”…”).
* A yellow box lists them with *Go there* and *Keep it*; the scene list marks them
  “From the example”; each scene, character and the overview shows the note in place,
  with *Delete this scene* where it helps. The review checklist has a new line for it.
* **Publishing asks first** when example parts remain, and lists them. Choosing *Keep
  it* on a part stops it being flagged. The scenario list shows “Ready, but N parts
  still from the example”. The demo bank scenario isn't affected.
* Fixed: new example scenarios were built from the shared example object itself, not
  a copy.

## Assigning to a course is clearer

* After publishing, the builder goes straight to the course picker and says that no
  student can see it until it's assigned.
* Assigning shows a confirmation box: “Assigned to NURS 220. The 24 students in this
  course can now see “…” on their My scenarios page, due Dec 12.” The new row is
  highlighted. Each assigned course shows its student count and due date; unassigning
  asks first.
* The builder's header shows “Assigned to NURS 220” (or a warning, “Not assigned to a
  course”); published-but-unassigned scenarios get a banner and an *Assign to a
  course* button on the scenario list.
* **Courses page:** each course lists the scenarios its students can see (and warns
  about any that were unpublished), with *Assign a scenario* right there.

## Cleanup and fixes

* **Failed sign-ins are also limited per address** (`LOGIN_IP_FAILURE_LIMIT`, default
  20 per 5 minutes; only failures count, so a campus behind one address still signs
  in). This was a documented finding in `test_security.py`, now a normal test.
* **Move scenarios** (Users → Manage) gives an instructor's scenarios to someone else.
  Deleting an instructor who owned scenarios told you to “transfer the scenarios
  first”, but there was no way to.
* The navigation's open-flag badge loaded the whole safety queue on every page change;
  it now uses a small count endpoint. The scenario list and user list no longer make
  several queries per row.
* IT support's System status embedded a second copy of the audit page (two page
  headings); replaced by the pages above.
* Text: the sign-in page said instructors can reset passwords (they can't; IT support
  and administrators can). “scenarios in progress” on the admin overview now reads
  “attempts in progress”. Admins' Results filter said “All my courses”. Reports now
  read “Reported by an instructor” rather than “Reported by teacher”.
* Removed the duplicate `test_security.py` at the top level (identical to
  `backend/test_security.py`) and 13 stale bundles from `frontend/dist/assets`.

## New API

`GET /api/admin/audit` (now with `q`, `category`, `actor_id`, `role`, `target`, `from`,
`to`, `before_id`), `/api/admin/audit/people`, `/items`, `/areas`, `/export.csv`;
`GET /api/scenarios/{id}/history`; `POST /api/scenarios/{id}/publish?allow_example_content=true`;
`POST /api/admin/users/{id}/transfer-scenarios`; `GET /api/admin/flags/summary`;
`/api/it/overview`, `/usage`, `/checks`, `/users`, `/signins`, `/users/{id}/reset-password`,
`/users/{id}/sign-out`, `/unlock`. `validate()` now also returns `leftovers`.

# Version 2: what changed

## Fixes after review (2.0.1)

No database changes. Rebuilt `frontend/dist` is included.

* **Temporary passwords are now enforced by the server.** The forced password change was only
  enforced by the sign-in screen: an account with a temporary password could call every API
  endpoint directly. Until the password is changed, only `/api/auth/me`, `/api/auth/refresh`
  and `/api/auth/password` work; everything else answers 403.
* **Personal-info matches no longer pause sessions or hold scenes back.** Personal-info flags
  counted as misuse: a student who typed something like "the buyer at 412 Elm Street" (the
  street-address pattern) couldn't move the scene on with that message, and three such
  messages paused the session. These are still flagged for administrators, but they no longer
  count towards a pause.
* **Some confirm dialogs still closed when their action failed** (delete course, remove student,
  delete a student's conversations, remove the saved AI key). Each one caught its own error, so
  the dialog never saw the failure. They now stay open and say why.
* **Results date filter.** The "Started from" date was read as midnight UTC, not local
  midnight, so the start of the range was shifted by the time-zone offset. Both ends now use
  the viewer's time zone.
* **Dialogs.** A dialog no longer moves focus back to its first field when the page behind it
  re-renders. With a dialog opened from another dialog, Escape now closes only the top one.
* **AI status** kept the old "consecutive errors" count in the stored record after the
  connection recovered.
* **Several workers starting at once** (`WEB_CONCURRENCY=2`, the Docker default) could both try
  to create the first administrator, and one would crash at start-up. That case is now handled.
* **`.env.production.example` was missing.** `DEPLOY.md` (Route B) and `docker-compose.yml`
  tell you to copy it. It's now included.

No database tables changed. Version 2 runs on a version 1 database as it is, and attempts that
were in progress under version 1 can be continued.

## Fixed

* **Paused sessions could not be resumed from Safety review.** The server could resume a
  session, but the flag screen had no control for it and the only button was on a page the
  flag did not link to. A paused session can now be resumed from the flag (button, or a tick
  box in the review), the conversation, the site overview, and the Conversations list.
* **A resumed session paused again on the next flag.** Old flags kept counting towards the
  limit. The count now restarts at each resume.
* An attempt that ran out of messages in a scene with no way out stayed "in progress" for
  ever. It now ends with a clear outcome.
* Two messages sent at once for one session (a double click, two tabs) could save out of
  order. The second is refused while the first is being answered.
* Adding the same email twice to a course, or importing accounts into a course that no longer
  exists, returned a server error. Both are handled.
* An unexpected error from the AI library, or a failed judge call, could lose the student's
  turn. Both now fall back safely, and the student can resend.
* A confirm dialog closed even when its action failed. It now stays open and says why.
* A slow early search could overwrite a newer one on screen. Search boxes wait for typing to
  stop, and stale answers are ignored.
* Running a plain `pytest` in `backend/` failed with "No module named 'app'" (only
  `python -m pytest` worked). `backend/pytest.ini` now sets the import path, so both work.
* The two PDF export tests were skipped on a fresh install because `pdfplumber`, which they
  use to read the PDF back, wasn't in `requirements.txt`. It is now.
* An instructor could open a student's conversations from another instructor's course if they
  taught that student elsewhere. Access now follows the scenario and the course.

## New

* **Several characters in one scene.** Tick who is present; the AI decides who answers each
  message, and sometimes two do. Each line is stored and shown under its own speaker.
* **Scenario builder, rebuilt.** Four steps. Paths are written as rules ("If the student…,
  then go to…"), the "if no path is clear" rule is always visible, and the review step lists
  every route from the first scene to each ending, with a labelled map.
* **Scenario manager.** Each scenario shows its stage (still being built, ready to publish,
  published but not assigned, live), its contents and its next actions. Archive can be undone.
* **Export of logged conversations as PDF or CSV**: one conversation, a whole scenario, or an
  administrator's filtered list. Spreadsheet cells can't run as formulas. Every export is in
  the audit log. PDF needs the new `reportlab` requirement.
* **Error handling in one place** (`errors.py`): form problems name the field in plain words,
  database trouble says to retry, anything unexpected gives a reference that matches the log.
  A page that crashes shows a message instead of a blank screen.
* **Demo school rewritten** (see `docs/DEMO_GUIDE.md`).

## Removed

* **The demo account list on the sign-in page** ("This is a demo site with sample data. Sign
  in as any role with one click"). The sign-in page now shows only the normal form. The
  `GET /api/auth/demo` endpoint behind it is gone too: it told anyone who asked which demo
  accounts existed and, with the default password, what the password was, which included the
  demo administrator. Demo accounts still work; type the email and password into the form
  (`docs/DEMO_GUIDE.md` lists them). `config.DEMO_PASSWORD` was only used by that endpoint and
  has been removed; `seed.py` still reads the `DEMO_PASSWORD` environment variable.

## Reworked

The 540-line play router was split so each part can be changed and tested alone:
`dialogue.py` (prompts, reading replies, when a scene moves on), `engine.py` (one turn),
`safety.py` (flags, pause, resume), `transcripts.py` (reading a session out), `exports.py`.
The rules have their own tests that need no server.

## Documentation

* New `docs/USER_GUIDE.md` (every role) and `docs/TECHNICAL_GUIDE.md` (architecture, data
  model, API, security, testing, how to extend it).
* `docs/REQUIREMENTS_TRACE.md` updated for version 2: scene progression now points to
  `engine.py` (`take_turn`, `advance`, `wrap_up`) and `dialogue.py`, not the old
  `play.py: student_turn, _advance, _wrap_up`; the "New in 1.0" markers are replaced by a
  table of the rows that changed in version 2.
* `DEPLOY.md` refers to the version 2 zip and folder name, and its demo description matches
  the current demo school.

## Upgrading

1. Replace the code. 2. `pip install -r backend/requirements.txt` (adds `reportlab`).
3. Restart. With Docker, rebuild the image; nothing else changes.
4. If you rebuild the frontend yourself, run `npm run build` in `frontend/`; a rebuilt
   `frontend/dist` without the demo sign-in list is already included.
