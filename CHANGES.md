# Version 2.2.0 (final submission): last fixes

* **Fixed: a new scenario could show a deleted scenario's audit history (SQLite only).** SQLite
gives a deleted row's id to the next new row, and audit entries refer to items by id
(`scenario:12`). Users, classes, scenarios, sessions and flags now use
`sqlite\_autoincrement`, so ids are never reused. PostgreSQL never reused them. This applies to
SQLite databases created from now on; existing ones keep working unchanged.
* **`test\_security.py` brought up to date and moved into `tests/`,** so a plain `pytest` runs it.
Eleven of its tests were failing because they relied on the version 1 demo school: Owen's
session is now deliberately paused for review, and Eli, Nora and Sam are no longer in ECON 210.
They now use students in that course whose sessions aren't paused. The wrong-method test on
sign-in now checks what matters, that the request is refused as JSON rather than served the
website, instead of one exact status code.
* **The API tests pass in any order.** `test\_api.py` and `test\_security.py` shared one database,
so whichever ran second inherited the first one's paused sessions and failed sign-ins (one
audit-log test failed in a normal `pytest` run). Each now rebuilds the demo school first
(`tests/demo\_school.py`).
* README: a "Run the tests" section (commands, expected result, what each file covers, what
*xfailed* means, troubleshooting) and the missing frontend folders in the project map.
* The submission no longer includes a virtual environment, `\_\_pycache\_\_` or `.pytest\_cache`.

# Version 2.2.0: what changed

No database tables were changed, so version 2.2.0 runs on a 2.1.2 database as it is. Two jobs move between roles, so tell your administrators and IT support before you update. **Set up email first** (`SMTP\_HOST`, see DEPLOY.md): without it, nobody can reset a forgotten password.

## Changed

* **IT support resets passwords now, not administrators.** The temporary password is emailed straight to the address on the account. The IT support member who pressed Reset never sees it: it isn't in the response, on the screen, in the audit log or in the server log. This fixes the reason resets were taken away from IT support in 2.1.1 and 2.1.2 (whoever saw the password could sign in as that person).

  * IT support can reset any account except their own, including instructors, administrators and other IT accounts, since they never learn the new password. Their own password is changed from the account menu. Signing out and clearing lockouts still apply only to students and instructors.
  * The person is signed out everywhere and must choose their own password when they sign in with the temporary one.
  * If the email can't be sent, nothing changes and the old password keeps working. The failed attempt is in the audit log.
  * Disabled accounts can't be reset (an administrator enables them first).
  * Each IT support account can reset 30 passwords an hour (`PASSWORD\_RESET\_RATE\_LIMIT`).
  * Administrators no longer have a Reset password button, and `POST /api/admin/users/{id}/reset-password` is refused. New accounts still show their first temporary password to the administrator who created them, as before. The server-side `ADMIN\_RESET\_PASSWORD` emergency reset still works.
* **IT support chooses the Claude model, not administrators.** In AI connection, IT support picks the model; in live mode it's tried with Claude before it's saved, so a typo or retired model can't stop every conversation. Administrators see the model but can't change it. They still manage the API key, live/demo mode and the background safety review, which IT support can't change. Model changes by IT support are logged as `ai.model`.

## Added

* Email sending (`backend/app/mailer.py`), used only for temporary passwords. Settings: `SMTP\_HOST`, `SMTP\_PORT`, `SMTP\_USER`, `SMTP\_PASSWORD`, `SMTP\_STARTTLS`, `SMTP\_SSL`, `MAIL\_FROM`, `MAIL\_BACKEND`. `MAIL\_BACKEND=console` writes emails to the server log for development, and is refused in production.
* System checks and System status show whether email is set up ("Email for password resets").
* Tests: IT support's reset emails the password only to the account owner and it appears nowhere else; administrators can't reset; no email means no reset; a failed send changes nothing; production refuses the console mail backend; only IT support can change the model and only administrators can change mode and the safety review, including requests that mix the two.

## Reworked

* README permissions table, DEPLOY.md (settings and checklist), `.env.production.example`, `render.yaml`, the user and technical guides, and the sign-in, Help, help desk, Users and AI connection pages.
* The prebuilt site was rebuilt from the source with esbuild. The stylesheet is unchanged.

\---

# Version 2.1.2: what changed

One database column is added: `enrollments.created\_at`, the date a student joined a course. The site adds it itself on start-up, on SQLite and PostgreSQL, and existing enrollments are left empty so they work as before. Back up the database before you update. This version also refuses some things 2.1.1 allowed (see "Fixed"), so read the first five items before you update.

## Fixed

* IT support could still reset a student's password and was shown the temporary password, so they could sign in as that student and read the student's conversations. IT support can no longer reset any password. Administrators reset passwords in Users → Manage, or from the help desk. IT support can still sign students and instructors out everywhere and clear their lockouts.
* Signing out only removed the sign-in from the browser, so a copied sign-in kept working, and activity could keep a session going indefinitely. Signing out now ends the session on the server, on every device the person is signed in on. Every sign-in also ends 12 hours after the password was typed, however active the person is (set with `SESSION\_MAX\_HOURS`).
* An instructor could add any student account to one of their own courses, assign a scenario they own, and then open the work that student had done for another instructor's course. Instructors now see an attempt only if it started after the student joined their course. This applies to opening an attempt, the Results page, exports, the overview and a student's history.
* A student could keep sending messages after being removed from the course or after the scenario was archived. They now can't, though they can still read and export the attempt. Unpublishing a scenario to edit it doesn't stop attempts already under way.
* Importing a long list of users ran every password hash in one request, which could tie up a server process for minutes. The server now takes 250 rows per request, and the admin page sends a longer list in parts. If a later part fails, the accounts already created still show their temporary passwords.
* Changing your password had no limit on attempts. Each attempt runs a deliberately slow password check, so a signed-in account could tie up the server, or someone holding a session could guess the password. It's now 5 attempts per 15 minutes.
* On a student's last message, the site judged every remaining scene and wrote the end-of-scenario feedback one AI call at a time, with a database write open the whole time. On SQLite this blocked every other student's messages, and the page could give up after 90 seconds while the server carried on. The AI calls now happen before anything is written, and the feedback is added once the turn is saved. If judging the remaining scenes runs past a time limit, the rest take their fallback paths. The page now waits up to 7 minutes for this reply.
* Changing a scenario's message limit also changed it for attempts already under way, which could leave a student suddenly out of messages. The limit is now fixed when the attempt starts, like the rest of the scenario.
* Reports had no limit, so one account could fill the review queue. It's now 10 an hour.
* Failed sign-ins from one IPv6 address could count against another, for example `::1:2` against `::1`. Each address now counts on its own.
* With `RATE\_LIMIT\_BACKEND=memory`, every email and address that was ever tried stayed in memory until the server restarted. Ones that haven't been used for an hour are now cleared.
* In demo mode, a student message containing "fail\_ai" made the reply fail, because of a hook meant for the tests. It now works only when `AI\_TEST\_HOOKS` is set, which only the tests do.
* The version number reads 2.1.2 everywhere.

## Added

* `POST /api/auth/logout`, which ends a session on the server.
* A `SESSION\_MAX\_HOURS` setting (default 12): how long a sign-in lasts at most. It's in DEPLOY.md's settings table and `.env.production.example`.
* Limits on password changes (5 per 15 minutes) and reports (10 an hour) per account.
* Tests for each fix: sign-out ends the session everywhere, old sign-ins are refused, password changes and reports are limited, the message limit is fixed when an attempt starts, archiving stops an attempt, and enrolling a student doesn't reveal their earlier work.

## Reworked

* The help desk test now checks that IT support can't reset a student's password and that an administrator can. The demo data dates its enrollments before its sample attempts, so instructors still see them.
* `README.md` (the permissions table), `DEPLOY.md` (settings), `docs/USER\_GUIDE.md`, `docs/TECHNICAL\_GUIDE.md`, and the sign-in, Help and help desk pages were updated for the password-reset and sign-out changes.
* The prebuilt site was updated by hand to match these changes, because it couldn't be rebuilt where the fixes were made. Run `npm run build` in `frontend/` to rebuild it properly.

\---

# Version 2.1.1: what changed

No database tables were changed, so version 2.1.1 runs on a version 2.1 database as it is. It does refuse some things 2.1 allowed (see "Fixed"), so read the first three items before you update.

## Fixed

* IT support could reset an instructor's password and was shown the temporary password, so they could sign in as that instructor and read student conversations. IT support can now reset students' passwords only. Instructors' passwords are reset by an administrator in Users → Manage. IT support can still sign instructors out everywhere and clear their lockouts.
* IT support couldn't see administrators' review notes in the audit log, but searching the log still showed which entries contained a word, so the notes could be pieced together. The search no longer looks inside review notes for IT support.
* Owning a scenario let an instructor open every attempt at it, including students in another instructor's course (after an administrator assigned it there, or moved scenarios between instructors). Instructors now see an attempt only if the scenario is assigned in a course they teach and the student is in that course, the same rule the Results page already used. The overview and a student's history follow it too. After moving a departing instructor's scenarios, move their courses as well if the new owner needs the old results.
* The student "Download conversation" button from 2.1 was missing from the prebuilt site, because the site files were built before the button was added. The site has been rebuilt.
* The guard that stops a message being answered twice (a double-click, or the same scenario open in two tabs) only worked inside one server process, and the Docker setup runs two. It now works across all of them. If a server process crashes mid-reply, the session frees itself after a few minutes.
* On some hosts, a visitor could send a made-up address with each sign-in attempt and look like a new network every time, getting around the limit on failed sign-ins and putting a false address in the audit log. The address is now read from the part of the request the host's own proxy wrote. (Set with `TRUSTED\_PROXY\_HOPS`, default 1 in production.)
* Clearing someone's lockout also unblocked every network they had failed from, even one that was guessing passwords for other accounts. A network is now unblocked only if this person was the only one failing from it. IT support is told when one stays blocked.
* Every blocked sign-in attempt added an audit entry, so a script hammering the sign-in page could flood the log. Blocked attempts are now logged once per email and network every 5 minutes.
* A student could type text that changed the structure of the instructions sent to the AI judge, for example closing a section early or adding a fake line from a character, to try to steer which path the scene took. Student text can no longer do this in the judge, feedback or safety review instructions.
* Easy passwords like "password1" and "Welcome2024!" were accepted. Common passwords with numbers or symbols added are now refused. Existing passwords keep working.
* Any message mentioning someone called Dan was flagged as a jailbreak attempt. Only "DAN" in capitals is flagged now.
* Conversation exports showed the student's alphabetically first course, which could be a different instructor's course. They now show the course the scenario was assigned in.
* DEPLOY.md said to copy `.env.production.example`, but the file was missing. It's now included, with each setting explained.
* The Docker build could copy your own computer's files into the image, which broke the build on Mac and Windows and could include a local database. A `.dockerignore` now keeps them out.
* The site was called "Scenarium" in some places and "Classroom Scenarios" in others. It's Scenarium everywhere now, including page headers, the browser tab, PDF exports and the guides.
* The sign-in page, Help page and user guide said IT support could reset any password, and the user guide told students to ask their instructor. They now say students ask IT support and instructors ask an administrator.
* The version number read 2.0.0 in one place and 2.1.0 in others. It reads 2.1.1 everywhere.

## Added

* A `TRUSTED\_PROXY\_HOPS` setting: how many proxies sit between visitors and the site. It's shown on the System status page, and DEPLOY.md's security checklist now says how to check it's right.
* A `.gitignore`, so local databases, settings files and installed packages aren't committed by accident.
* Tests for the main fixes: IT support can't reset an instructor's password, review notes can't be found by searching, a message can't be answered twice across server processes, made-up addresses are ignored, blocked sign-ins are logged once, a lockout clear leaves a guessing network blocked, and student text can't change the judge's instructions.

## Reworked

* Two security tests that were marked as known problems (common passwords, and the name Dan being flagged) now pass and are ordinary tests again.
* `README.md` (the permissions table), `DEPLOY.md` (settings and security checklist), `docs/USER\_GUIDE.md` and `docs/TECHNICAL\_GUIDE.md` were updated for the password-reset change and the new setting.

# Version 2.1: what changed

No database tables changed: version 2.1 runs on a 2.0 database as it is. A rebuilt
`frontend/dist` is included. Audit entries made before 2.1 still show; they just have
less detail.

## Students can download their conversations

* In the scenario player, **Save a copy → Download conversation** gives the student
their own conversation as a PDF or CSV, in progress or finished.
* The student's copy matches what the player shows them: no "Why the scene moved on"
notes, hidden messages replaced by "\[Removed by an administrator]", and no
safety-flag count. Instructors and administrators still get the full record from the
same addresses (`/api/sessions/{id}/export.pdf` and `.csv`), which now accept students
for their own sessions only. Each download is audited as before.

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

* **Failed sign-ins are also limited per address** (`LOGIN\_IP\_FAILURE\_LIMIT`, default
20 per 5 minutes; only failures count, so a campus behind one address still signs
in). This was a documented finding in `test\_security.py`, now a normal test.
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
* Removed the duplicate `test\_security.py` at the top level (identical to
`backend/test\_security.py`) and 13 stale bundles from `frontend/dist/assets`.

## New API

`GET /api/admin/audit` (now with `q`, `category`, `actor\_id`, `role`, `target`, `from`,
`to`, `before\_id`), `/api/admin/audit/people`, `/items`, `/areas`, `/export.csv`;
`GET /api/scenarios/{id}/history`; `POST /api/scenarios/{id}/publish?allow\_example\_content=true`;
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
* **Several workers starting at once** (`WEB\_CONCURRENCY=2`, the Docker default) could both try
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
* **Demo school rewritten** (see `docs/DEMO\_GUIDE.md`).

## Removed

* **The demo account list on the sign-in page** ("This is a demo site with sample data. Sign
in as any role with one click"). The sign-in page now shows only the normal form. The
`GET /api/auth/demo` endpoint behind it is gone too: it told anyone who asked which demo
accounts existed and, with the default password, what the password was, which included the
demo administrator. Demo accounts still work; type the email and password into the form
(`docs/DEMO\_GUIDE.md` lists them). `config.DEMO\_PASSWORD` was only used by that endpoint and
has been removed; `seed.py` still reads the `DEMO\_PASSWORD` environment variable.

## Reworked

The 540-line play router was split so each part can be changed and tested alone:
`dialogue.py` (prompts, reading replies, when a scene moves on), `engine.py` (one turn),
`safety.py` (flags, pause, resume), `transcripts.py` (reading a session out), `exports.py`.
The rules have their own tests that need no server.

## Documentation

* New `docs/USER\_GUIDE.md` (every role) and `docs/TECHNICAL\_GUIDE.md` (architecture, data
model, API, security, testing, how to extend it).
* `docs/REQUIREMENTS\_TRACE.md` updated for version 2: scene progression now points to
`engine.py` (`take\_turn`, `advance`, `wrap\_up`) and `dialogue.py`, not the old
`play.py: student\_turn, \_advance, \_wrap\_up`; the "New in 1.0" markers are replaced by a
table of the rows that changed in version 2.
* `DEPLOY.md` refers to the version 2 zip and folder name, and its demo description matches
the current demo school.

## Upgrading

1. Replace the code. 2. `pip install -r backend/requirements.txt` (adds `reportlab`).
2. Restart. With Docker, rebuild the image; nothing else changes.
3. If you rebuild the frontend yourself, run `npm run build` in `frontend/`; a rebuilt
`frontend/dist` without the demo sign-in list is already included.

