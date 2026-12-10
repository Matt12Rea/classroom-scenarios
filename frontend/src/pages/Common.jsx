// Sign-in, password change, help, and the student's home page.
import { useState } from "react";
import { api, fmtDate, navigate, OUTCOME_LABEL, useApi, useAuth, useBusy, useToast } from "../lib.jsx";
import { Empty, ErrorBanner, Field, Loading, Logo, PageHead, Status } from "../ui.jsx";

export function Login() {
  const { login, notice } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setErr(null);
    try { await login(email, password); } catch (x) { setErr(x); } finally { setBusy(false); }
  };
  return (
    <div className="login">
      <header className="masthead"><span className="wordmark"><Logo /><span>Scenarium</span></span></header>
      <main className="login-body" id="main">
        <div className="login-card">
          <form className="login-form stack" onSubmit={submit} noValidate={false}>
            <div>
              <h1>Sign in</h1>
              <p className="muted">Use the email and password your institution gave you.</p>
            </div>
            {notice && <div className="banner info" role="status">{notice}</div>}
            <ErrorBanner error={err} />
            <Field label="Email address">{(id) => <input id={id} type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />}</Field>
            <Field label="Password">{(id) => <input id={id} type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />}</Field>
            <button className="btn primary block" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
            <p className="small muted">Locked out after too many tries, or forgot your password? Ask IT support. A temporary password is emailed to you.</p>
          </form>
          <aside className="login-about">
            <Logo size={56} className="crest" />
            <h2>Scenarium</h2>
            <p>Role-play scenarios written by your instructors, where you put course material to work.</p>
          </aside>
        </div>
      </main>
      <footer className="login-foot">
        <span>Conversations are stored for instruction and safety review. Names and emails are never sent to the AI.</span>
      </footer>
    </div>
  );
}

export function ChangePassword({ forced }) {
  const { replaceToken } = useAuth();
  const toast = useToast();
  const [f, setF] = useState({ current_password: "", new_password: "", confirm: "" });
  const [err, setErr] = useState(null);
  const mismatch = f.confirm && f.confirm !== f.new_password;
  const submit = async (e) => {
    e.preventDefault(); setErr(null);
    try {
      const r = await api("/api/auth/password", { method: "POST", body: { current_password: f.current_password, new_password: f.new_password } });
      replaceToken(r); toast("Password changed."); navigate("/");
    } catch (x) { setErr(x); }
  };
  return (
    <div className="page" style={{ maxWidth: 480 }}>
      <PageHead title={forced ? "Choose a new password" : "Change password"}
        sub={forced ? "You signed in with a temporary password. Choose your own before continuing." : null} />
      <form className="panel stack" onSubmit={submit}>
        <ErrorBanner error={err} />
        <Field label={forced ? "Temporary password" : "Current password"}>{(id) => <input id={id} type="password" autoComplete="current-password" required value={f.current_password} onChange={(e) => setF({ ...f, current_password: e.target.value })} />}</Field>
        <Field label="New password" hint="At least 8 characters, mixing letters with numbers or symbols.">{(id) => <input id={id} type="password" autoComplete="new-password" required value={f.new_password} onChange={(e) => setF({ ...f, new_password: e.target.value })} />}</Field>
        <Field label="Repeat new password" error={mismatch ? "The passwords don't match." : null}>{(id) => <input id={id} type="password" autoComplete="new-password" required value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} />}</Field>
        <button className="btn primary" disabled={!f.new_password || mismatch}>Change password</button>
      </form>
    </div>
  );
}

export function StudentHome() {
  const { user } = useAuth();
  const { data, error, loading, reload } = useApi("/api/student/assignments");
  const [err, setErr] = useState(null);
  const [run, busy] = useBusy();
  const open = (a, restart = false) => {
    if (a.session_id && a.status === "in_progress" && !restart) return navigate(`/play/${a.session_id}`);
    return run(async () => {
      setErr(null);
      try {
        const st = await api("/api/sessions", { method: "POST", body: { scenario_id: a.scenario_id, restart } });
        navigate(`/play/${st.id}`);
      } catch (x) { setErr(x); }
    });
  };
  const first = user.name.split(" ")[0];
  return (
    <div className="page">
      <PageHead title="My scenarios" sub={`Welcome, ${first}.`} />
      <ErrorBanner error={error || err} onRetry={error ? reload : null} />
      {loading && !data && <Loading />}
      {data && data.length === 0 && (
        <Empty title="Nothing assigned yet">Scenarios your instructors assign will appear here.</Empty>
      )}
      {data?.length > 0 && (
        <div className="assignments">
          {data.map((a) => (
            <article className="assignment" key={a.scenario_id}>
              <div className="assignment-main">
                <h2>{a.title}</h2>
                <p className="assignment-class">{a.class_name}{a.due_at && <> <span aria-hidden="true">/</span> Due {fmtDate(a.due_at)}</>}</p>
                {a.description && <p className="assignment-desc">{a.description}</p>}
              </div>
              <div className="assignment-side">
                <div className="row end">
                  {a.paused ? <span className="badge warn plain">Paused for review</span>
                    : a.outcome_type ? <span className={`badge ${a.outcome_type}`}>{OUTCOME_LABEL[a.outcome_type]}</span> : <Status value={a.status} />}
                </div>
                <div className="row end">
                  {a.status === "in_progress" && <button className="btn primary" onClick={() => open(a)}>{a.paused ? "Open" : "Continue"}</button>}
                  {a.status === "not_started" && <button className="btn primary" disabled={busy} onClick={() => open(a)}>Start scenario</button>}
                  {(a.status === "completed" || a.status === "abandoned") && <>
                    {a.session_id && <a className="btn" href={`/play/${a.session_id}`}>See result</a>}
                    <button className="btn primary" disabled={busy} onClick={() => open(a, true)}>Try again</button>
                  </>}
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}

export function Help() {
  const { user } = useAuth();
  return (
    <div className="page help">
      <PageHead title="Help" />
      {user.role === "student" && <>
        <h2>Playing a scenario</h2>
        <ol>
          <li>Open a scenario from <a href="/">My scenarios</a> and read the setting and your goals.</li>
          <li>Reply to the character as you would to a real person. You can describe actions, such as “I sketch a Punnett square.”</li>
          <li>When your approach is clear, the scene moves on and shows what it took from your messages.</li>
          <li>Each scenario has a message limit. At the end you'll get feedback and can try again.</li>
        </ol>
        <p>To report a character's message, hover over it and choose Report.</p>
        <p>Messages that try to make the AI break character are flagged. After several, the session pauses until an administrator reviews it.</p>
      </>}
      {(user.role === "teacher" || user.role === "admin") && <>
        <h2>Building a scenario</h2>
        <ol>
          <li><b>Overview</b>: title, setting, objectives and the message limit.</li>
          <li><b>Characters</b>: who the AI plays and how they behave.</li>
          <li><b>Scenes and paths</b>: the situations. For each scene, say what's happening and tick who is in it (a scene can have several characters). Then either make it an ending, or give it paths: “if the student does this, then go to that scene”.</li>
          <li><b>Review and publish</b>: read the list of every route from the first scene to each ending, preview, publish, then assign to a course.</li>
        </ol>
        <h2>Publishing is not enough: assign it</h2>
        <p>Students only see a scenario once it is <b>published and assigned to a course they're in</b>. After you publish, the builder takes you to the course picker. The scenario's header then says which courses it's assigned to, or warns “Not assigned to a course”. You can also assign from the course itself on the <a href="/classes">Courses</a> page, which lists every scenario its students can see.</p>
        <h2>Starting from the example</h2>
        <p>The example is a complete scenario about a community bank. If you start from it, rewrite every scene and character for your course. The builder marks anything still copied from the example (“From the example”) and asks before you publish, because a student who reaches an unchanged scene suddenly finds themselves in the bank story. If a part really is right for your scenario, choose “Keep it” and it won't be flagged again.</p>
        <h2>History</h2>
        <p>Choose History under a scenario's title to see who created it and every change since, grouped by person.</p>
        <h2>How scenes move on</h2>
        <p>Students never see your paths. After each message, an AI judge checks whether the student's words match one of them. It can only choose paths you wrote.</p>
        <p>Each scene has a minimum and a maximum number of messages. At the maximum, if no path was clearly taken, the scene's fallback path is used. By default that's the path toward the worst ending, so not engaging never pays off.</p>
        <p>In Preview, a panel below the message box lists the scene's paths, and each scene change explains why it happened. Students see neither.</p>
        <h2>Results</h2>
        <p>Results show who has started and finished, which paths and endings students reached, and each full conversation. Export downloads the results summary as CSV, or the conversations themselves as PDF or CSV. Any single conversation can be exported from its own page.</p>
      </>}
      {user.role === "admin" && <>
        <h2>Safety review</h2>
        <p>Flagged messages appear in Safety review, most serious first. Open one to see it in context, then dismiss it or act: hide the message, pause the session, or disable the account.</p>
        <p>Messages are checked by keyword and, when Claude is connected, by the AI judge. After 3 flagged messages in one session (set with <code>AUTO_PAUSE_AFTER_FLAGS</code>), the session pauses and a “Repeated misuse” flag appears.</p>
        <h2>Resuming a paused session</h2>
        <p>A paused student can't continue until an administrator resumes the session. Paused sessions are listed on the site overview and under Conversations (tick “Paused only”). Resume from any of these: the Resume button on the overview, the Resume button on the flag or the conversation, or the “Resume the session” tick box when you record your review. The student's page updates by itself, and the flag count starts again from zero.</p>
        <h2>Exporting conversations</h2>
        <p>Open a conversation and choose Export for a PDF or CSV of it. On the Conversations page, Export downloads everything the current search and filters show. Every export is recorded in the audit log.</p>
        <h2>Accounts</h2>
        <p>Add accounts one at a time or import a list. New accounts get a temporary password. Before deleting an instructor who owns scenarios, open Manage and choose “Move scenarios” to give them to someone else.</p>
        <h2>Audit log</h2>
        <p>The <a href="/audit">audit log</a> records sign-ins, account and role changes, every scenario created, edited, published or assigned, course changes, safety reviews, exports and AI settings. Read it as a timeline, <b>by person</b> (open someone to see what they did) or <b>by scenario, course or account</b> (see who created it, then open each person to see the changes they made). Open any entry for the details, such as exactly what changed in a scenario. IT support can read the log too, except your review notes.</p>
        <h2>AI connection</h2>
        <p>Characters are voiced by Claude using your institution's API key. Open <a href="/ai">AI connection</a> to add or replace the key, switch to demo mode, or turn the safety review on or off. IT support chooses the model. Keys are tested before saving and stored encrypted. If replies stop, that page shows why.</p>
      </>}
      {user.role === "it_support" && <>
        <h2>System status</h2>
        <p><a href="/">System status</a> shows whether the database and AI are answering, sign-ins in the last day, 14 days of activity, the server's settings, and what administrators have done recently. <b>Run system checks</b> looks for common problems (no secret key, only one administrator, demo accounts on a live site, PDF exports unavailable…) and says what to do about each one.</p>
        <h2>Help desk</h2>
        <p>The <a href="/accounts">help desk</a> finds any account and shows whether it can sign in. For students and instructors you can sign them out on every device or clear a lockout after too many wrong passwords. You reset forgotten passwords for any account but your own: the temporary password is emailed to the person, and you never see it, because whoever knows it has a way into the account and its conversations. Resets need the site's email to be set up (System checks shows whether it is). “Failed sign-ins” lists everyone who couldn't get in today, including emails with no account (often a typo). Administrator and IT accounts are managed by administrators, and only an administrator can enable a disabled account.</p>
        <h2>Audit log</h2>
        <p>The <a href="/audit">audit log</a> shows what administrators, instructors and IT support have done, and every sign-in. Filter by role to see only administrators, or switch to “By person”. Administrators' review notes are hidden from IT support. Your own help-desk actions are recorded there too.</p>
        <h2>AI connection</h2>
        <p><a href="/ai">AI connection</a> shows whether Claude is answering and can run a test. You choose the Claude model there; in live mode a new model is tried before it's saved. Only administrators can change the key, demo mode or the safety review.</p>
        <p>IT support can't see student conversations, safety flags or scenario content.</p>
      </>}
      <h2>Privacy</h2>
      <p>Conversations are stored so instructors can give feedback. Only the student, their instructors and administrators can read them. Messages go to the AI service; names and emails don't.</p>
    </div>
  );
}
