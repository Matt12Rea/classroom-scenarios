# Scenarium

Role-play scenarios for university students, built by instructors, overseen by administrators.
Claude voices the characters. Students move through a scenario by what they say, not by clicking
choices: a separate Claude call judges which of the instructor's paths the student has taken, and the
application makes the move.

```
classroom-scenarios-v2.2.0/
├── backend/            FastAPI + SQLAlchemy (SQLite in dev, PostgreSQL-ready)
│   ├── app/
│   │   ├── main.py             app setup, security headers, serves the built frontend
│   │   ├── config.py           every setting, all overridable by environment variables
│   │   ├── database.py         DB connection; every request rolls back if it fails
│   │   ├── errors.py           one place that turns any failure into a clear message
│   │   ├── models.py           tables: users, classes, enrollments, scenarios, assignments,
│   │   │                       sessions, messages, decisions, flags, audit\\\_log
│   │   ├── security.py         password hashing, login tokens, role checks, rate limits
│   │   ├── access.py           who may see what (one place to audit)
│   │   │
│   │   │   -- the rules (plain functions: no database, no web, no AI; tested directly) --
│   │   ├── scenario\\\_schema.py  scenario format, validation (dead ends, unreachable scenes…)
│   │   ├── dialogue.py         prompts, reading AI replies, when a scene moves on
│   │   ├── moderation.py       safety screening of student input and AI output
│   │   ├── exports.py          CSV and PDF files from conversations
│   │   │
│   │   │   -- the parts that touch the database or the AI --
│   │   ├── engine.py           one student turn, start to finish
│   │   ├── safety.py           flags; pausing and resuming a session
│   │   ├── audit\\\_text.py       readable audit entries, and what changed in a scenario save
│   │   ├── transcripts.py      reading a session back out (player, conversation views, exports)
│   │   ├── ai.py               the only module that talks to Claude (+ demo/mock engine)
│   │   ├── settings\\\_store.py   AI key/model set from the dashboard (encrypted), AI health
│   │   └── routers/            auth, play (student), teacher, admin, system: thin, they check
│   │                           who is asking and call the modules above
│   ├── seed.py                 first admin account, or the demo school
│   ├── demo\\\_content.py         the demo scenarios and a written conversation for every path
│   └── tests/                  test\\\_logic.py + test\\\_exports.py (rules, no server needed),
│                               test\\\_api.py (end to end, no API key needed),
│                               test\\\_security.py (auth, access control, rate limits, input),
│                               demo\\\_school.py (rebuilds the demo school for each module)
├── frontend/           React (Vite). No UI libraries, no router dependency.
│   ├── src/App.jsx             role-based navigation and routes
│   ├── src/lib.jsx             API client, auth, router (normal URLs), toasts, data hooks
│   ├── src/ui.jsx              shared pieces: fields, dialogs, export menu, error boundary
│   ├── src/graph.js            scenario routes and story order (plain functions)
│   ├── src/styles.css          design tokens and components
│   ├── src/pages/Play.jsx      the student player
│   ├── src/pages/Common.jsx    sign-in, account and help pages shared by every role
│   ├── src/pages/teacher/      scenario builder, scenario manager, results, courses
│   ├── src/pages/admin/        users, safety review, conversations, audit, AI connection
│   ├── src/pages/it/           IT support: system status, checks, help desk
│   ├── src/components/         the scenario flow map and conversation script views
│   └── dist/                   a prebuilt copy so you can run without Node
├── Dockerfile          builds the site and server into one image
├── docker-compose.yml  production on your own server: app + PostgreSQL + backups + HTTPS (Caddy)
├── render.yaml         one-click hosting on Render
├── DEPLOY.md           step-by-step guide to putting the site online
├── CHANGES.md          what changed in version 2
└── docs/               USER\\\_GUIDE.md (how to use the site, for every role),
                        TECHNICAL\\\_GUIDE.md (architecture, data model, API, security, testing),
                        DEMO\\\_GUIDE.md (who is who in the demo, and a walkthrough),
                        REQUIREMENTS\\\_TRACE.md (every SRS requirement and where it's met)
```

**Where to make a change.** A new rule about scenes or prompts goes in `dialogue.py` or
`scenario\\\_schema.py` with a test in `tests/test\\\_logic.py`. A new export format goes in `exports.py`.
A new screen calls an endpoint in `routers/`, which should stay a few lines: check access, call a
module, return. The only table change since version 1 is one column, `enrollments.created\\\_at` (2.1.2),
which the site adds itself on start-up, so an older database keeps working.


**Documentation.** [docs/USER\_GUIDE.md](docs/USER_GUIDE.md) is for the people using the site
(students, instructors, administrators, IT support). [docs/TECHNICAL\_GUIDE.md](docs/TECHNICAL_GUIDE.md)
is for whoever maintains it. [DEPLOY.md](DEPLOY.md) puts it online, [CHANGES.md](CHANGES.md) lists
what version 2 changed, and [docs/REQUIREMENTS\_TRACE.md](docs/REQUIREMENTS_TRACE.md) maps the SRS to the code.



**Feedback addressed.** Each review round's findings and how they were fixed are listed in
[CHANGES.md](CHANGES.md), newest first, each with a test that checks the fix. In short:
access control tightened between roles and courses (2.0.1–2.1.2), sign-out and session limits
enforced on the server (2.1.2), password resets emailed so no one sees another person's password
(2.2.0), the security tests brought up to date and the API tests made independent of run order
(2.2.0), and a "Run the tests" section added to this README.



**To put the site online, follow** [**DEPLOY.md**](DEPLOY.md)**.** The sections below are for
running it on your own computer while developing.


Run it (development)
---

**Backend** (Python 3.10+):

```bash
cd backend
python -m venv .venv \\\&\\\& source .venv/bin/activate     # Windows: .venv\\\\Scripts\\\\activate
pip install -r requirements.txt
python seed.py --demo                 # demo university; every demo password is demo-pass-1
export ANTHROPIC\\\_API\\\_KEY=sk-ant-...   # leave unset to use canned "demo mode" replies
export SECRET\\\_KEY=$(python -c "import secrets;print(secrets.token\\\_urlsafe(48))")
uvicorn app.main:app --reload
```

Open http://localhost:8000. The backend serves `frontend/dist`, so this alone gives you the whole app.
(The prebuilt `dist` uses your computer's system font; `npm run build` and the Docker image bundle the
Public Sans and Source Serif 4 fonts.)

Demo accounts: `admin@demo.school`, `teacher@demo.school` (an instructor), `student@demo.school`, `it@demo.school`.
Type one into the normal sign-in form with the password `demo-pass-1` (the sign-in page does not list them). [**docs/DEMO\_GUIDE.md**](docs/DEMO_GUIDE.md) says who is in which state and gives a five-minute walkthrough.
The demo includes three published, course-based scenarios (ECON 210: advising a community bank on interest-rate
risk; PSYC 310: defending a deception study to the IRB; BIOL 340: explaining a cystic fibrosis carrier result)
and a draft (HIST: the 1787 representation deadlock).

**Frontend, when you're changing it** (Node 18+):

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173, hot reload; /api is proxied to :8000
npm run build      # refreshes frontend/dist for the backend to serve
```

## Run the tests

The tests need no API key and no running server: they use a throwaway SQLite database and the
mock AI engine. With the backend's virtual environment active (see above):

```bash
cd backend
pytest -q                                            # everything
pytest -q tests/test\\\_logic.py tests/test\\\_exports.py  # rules and exports only (no FastAPI or database needed)
pytest -v tests/test\\\_security.py                     # the security tests, one line each
```

Expected result: **167 passed, 5 xfailed**. The 5 *xfailed* tests are intentional: each one
documents a known, accepted weakness (for example, leetspeak getting past the keyword filter,
which the AI judge catches instead), with the reason in its `@pytest.mark.xfail`. If one of
those weaknesses is fixed, its test reports *XPASS*.

|File|What it covers|
|-|-|
|`tests/test\\\_logic.py`|Scenario validation, prompts, reading the judge's verdict, when a scene moves on, fallback paths, the demo scenarios|
|`tests/test\\\_exports.py`|CSV and PDF exports, including spreadsheet-formula neutralisation|
|`tests/test\\\_api.py`|End to end through the API: every role, playing a scenario, pausing and resuming, exports, audit log, help desk|
|`tests/test\\\_security.py`|Sign-in tokens (forged, expired, tampered), role checks, one user reaching another's data, rate limits, input limits, self-harm and prompt-injection screening, security headers|

`test\\\_api.py` and `test\\\_security.py` each rebuild the demo school before they run
(`tests/demo\\\_school.py`), so they pass in any order.

**Troubleshooting.** `ModuleNotFoundError: No module named 'app'`: run pytest from `backend/`.
`pdfplumber` missing: the PDF-reading tests are skipped, everything else runs. A stale
`demo.db` from an older version: delete it and run `python seed.py --demo` again.

## Going to production

See [**DEPLOY.md**](DEPLOY.md). In short:

* `docker compose up -d --build` on an Ubuntu server gives you the app, PostgreSQL, nightly
backups and automatic HTTPS for your domain; or deploy `render.yaml` on Render.
* `APP\\\_ENV=production` refuses to start without a strong `SECRET\\\_KEY`, redirects HTTP to HTTPS,
sends HSTS and security headers, and hides the API docs.
* The first administrator is created from `ADMIN\\\_EMAIL` / `ADMIN\\\_PASSWORD` on first start
(or with `python seed.py --admin you@university.edu`).
* The Claude key can be set as `ANTHROPIC\\\_API\\\_KEY` or added later in **Admin → AI connection**,
where it's tested, stored encrypted, and can be replaced without a redeploy.

## Pipeline

**Student flow (UC-02/03/04).** `POST /api/sessions` starts the scenario, or resumes it if one is already in progress, so progress is never lost. Each message goes through these steps:

1. The message is screened (`moderation.screen\\\_input`). Self-harm language stops the AI call, shows support resources and raises a serious flag. Baiting attempts are flagged but still answered in character.
2. Claude replies, given the scenario's static rules plus the current scene, how the student's approach has moved the scenario so far, and the last 10 exchanges.
At the same time (once the scene's minimum number of messages is met), a second Claude call, the *judge*, reads the scene's conversation and returns which of the scene's paths, if any, the student has clearly taken, with a confidence and a one-line reason (`ai.judge\\\_request`, `ai.parse\\\_judgement`).
3. The reply is screened (`screen\\\_output`). A reply that breaks character or is inappropriate is replaced with a neutral line, and the original goes to the admin queue.
4. Optionally, Claude re-reviews the exchange in the background (`MODERATION\\\_AI\\\_REVIEW`). This adds no delay for the student.

**Scene progression.** There are no decision buttons. Each path in a scene has a name (shown to the student when it's taken, e.g.
"Explained the bank's interest-rate risk") and a *signal*: what the student says or does to take it. The judge can only pick from those paths;
the application checks the pick, records it in `decisions`, and moves the student on. A scene moves on when:

* the judge picks a path with confidence ≥ `JUDGE\\\_CONFIDENCE` (default 0.6) after the scene's `min\\\_turns`, or
* the scene reaches its `wrap\\\_after` limit (default 8 messages; "Messages per scene" under Basics sets every scene
at once; the demo uses 4), or
* the student uses the scenario's last message, when every remaining scene is wrapped up the same way until an ending.

At a wrap-up, a path is taken only if the student clearly showed it. Otherwise the scene's *fallback* path is
taken: the one the instructor picked, or by default the path that can lead to the worst ending
(`scenario\\\_schema.fallback\\\_choice`). One-word answers, refusing to engage and baiting therefore never earn a good
ending, and the student is told the scene moved on without them.

**Repeated baiting.** Every message is screened twice before the reply is shown: by keyword patterns
(`moderation.py`) and by the judge call, which also says whether the latest message is baiting (trying to break the
character, get it to say something inappropriate, or derail the scenario). When `AUTO\\\_PAUSE\\\_AFTER\\\_FLAGS` (default 3)
of a student's messages in one session have been flagged, the session pauses: no AI reply, no restart, and a high-priority "Repeated misuse" flag for administrators,
who can resume it from the conversation view.

Students never see the paths or the judge's reasoning. Instructors see both: in Preview (an "Instructor view" panel under the
message box) and in students' transcripts ("Why the scene moved on"). In demo mode (no API key) the judge matches words
between the student's messages and each path, so you can still click through every screen.
When a student reaches an ending, the teacher's ending feedback is shown alongside a short personalised debrief from Claude, guided by the teacher's notes.

**Scenario snapshot.** A session stores a copy of the scenario as it was when the student started, so a teacher can edit a live scenario without breaking attempts already in progress.

**Roles.**

||Student|Teacher|Admin|IT support|
|-|-|-|-|-|
|Play assigned scenarios|✓|preview only|preview only||
|Build, publish and assign scenarios||own|all||
|Classes||own|all||
|Results and conversations|own|their students|all||
|Users, roles, safety review, data deletion|||✓||
|AI connection: change key, mode, safety review|||✓||
|AI connection: choose the model||||✓|
|AI connection: view status, run a test|||✓|✓|
|Audit log (incl. what admins did) and system status, system checks|||✓|✓|
|Help desk: sign out, clear lockout (students and instructors)|||✓|✓|
|Reset a password (any account but their own; emailed to the person, never shown)||||✓|
|Scenario history (who created it, every change)||own|all||

**Privacy.** Claude receives the scenario text and the conversation, never student names or emails. Logs never include message text.
Fonts and scripts are served from the site itself, so no third party sees students' visits.

**The API key.** Only the server uses it. From the dashboard it's write-only: it's tested before it's
saved, encrypted with a key derived from `SECRET\\\_KEY`, and shown afterwards only as `sk-ant-…WXYZ`.
Each AI call records success or the kind of failure (invalid key, out of credit, rate limit, outage),
so administrators see what's wrong without reading server logs.



## Known gaps / next steps

* **LMS / LTI integration (UC-07)**: not started. `Assignment` and `PlaySession` already hold the course, assignment and completion data an LTI grade passback would need.
* **Internationalisation (ES/FR)**: the UI strings are plain English in the components. Pull them into a dictionary when you add languages.
* **Streaming replies**: responses arrive whole. Switching `ai.ClaudeEngine.reply` to `messages.stream` and the endpoint to SSE would make long replies feel faster.
* **Database migrations**: there is no migration tool yet. The one column added so far (`enrollments.created\\\_at` in 2.1.2) is added on start-up by `database.py`; the next schema change should bring in Alembic first.
* **Turn locking across servers**: a second message for the same session is refused while the first is being answered, per server process. With several processes the staleness check in `engine.take\\\_turn` is the backstop.
* Prompt caching is turned on, but the system prompt is shorter than Claude's minimum cacheable length, so it won't save anything until prompts grow.
* The keyword patterns in `moderation.py` are a starting point. Add institution-specific ones with `BLOCKLIST\\\_FILE` (one regex per line), and keep `MODERATION\\\_AI\\\_REVIEW` on in production.

