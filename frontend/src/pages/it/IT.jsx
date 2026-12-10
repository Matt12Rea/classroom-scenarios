// IT support: the health of the site (System status) and getting people signed in
// (Help desk). Administrators can open both too. IT support never sees student
// conversations or scenario content; the help desk shows accounts only.
import { useState } from "react";
import { api, fmtAgo, fmtDateTime, fmtFull, plural, qs, ROLE_LABEL, useApi, useAuth, useBusy, useDebounced, useToast } from "../../lib.jsx";
import { Confirm, Empty, ErrorBanner, Field, Icon, Loading, Modal, PageHead } from "../../ui.jsx";
import { AuditEntries } from "../admin/AuditLog.jsx";

const AI_STATE = { ok: ["Connected", "ok"], error: ["Failing", "bad"], demo: ["Demo mode", "warn"], unknown: ["Not used yet", "info"] };
const CHECK_TONE = { ok: "ok", warn: "warn", fail: "bad", info: "info" };

function uptime(s) {
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))} min`;
  if (s < 86400) return `${Math.round(s / 3600)} h`;
  return `${Math.round(s / 86400)} days`;
}
const bytes = (n) => (n == null ? null : n > 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.round(n / 1e3)} KB`);

// ============================================================ status ==
export function SystemStatus() {
  const { user } = useAuth();
  const { data: o, error, loading, reload } = useApi("/api/it/overview");
  const { data: u } = useApi("/api/it/usage?days=14");
  const [checks, setChecks] = useState(null);
  const [checkErr, setCheckErr] = useState(null);
  const [run, busy] = useBusy();
  const runChecks = () => run(async () => {
    setCheckErr(null);
    try { setChecks(await api("/api/it/checks", { method: "POST" })); } catch (e) { setCheckErr(e); }
  });
  if (loading && !o) return <Loading />;
  if (error && !o) return <ErrorBanner error={error} onRetry={reload} />;
  if (!o) return null;
  const [aiLabel, aiTone] = AI_STATE[o.ai.state] || AI_STATE.unknown;
  const roles = o.accounts.by_role;
  const max = Math.max(1, ...(u?.days || []).map((d) => d.ai_replies));
  return (
    <div className="page">
      <PageHead title="System status" sub="The health of the site, the AI service and sign-ins. Run the checks after any change to the server.">
        <button className="btn" onClick={reload}>Refresh</button>
        <button className="btn primary" disabled={busy} onClick={runChecks}><Icon name="check" size={16} />{busy ? "Checking…" : "Run system checks"}</button>
      </PageHead>

      <div className="stack-tight" style={{ marginBottom: 20 }}>
        <div className={`status-line ${o.database.ok ? "ok" : "bad"}`}><span className="status-dot" />
          <div><b>Database {o.database.ok ? "is answering" : "isn't answering"}</b>
            <p>{o.database.kind}{o.database.latency_ms != null ? `, ${o.database.latency_ms} ms` : ""}{o.database.size_bytes ? `, ${bytes(o.database.size_bytes)} on disk` : ""}.</p></div></div>
        <div className={`status-line ${aiTone}`}><span className="status-dot" />
          <div><b>AI connection: {aiLabel}</b>
            <p>{o.ai.message || (o.ai.state === "ok" ? `${o.ai.model}, last reply ${fmtAgo(o.ai.last_ok_at)}${o.ai.last_latency_ms ? ` in ${(o.ai.last_latency_ms / 1000).toFixed(1)}s` : ""}.`
              : o.ai.state === "demo" ? "Characters give canned replies until an administrator adds a Claude API key."
                : "No AI request since the site started. Run a test on the AI connection page.")} <a href="/ai">Open AI connection</a></p></div></div>
        <div className={`status-line ${o.signins_24h.failed > 20 ? "warn" : "info"}`}><span className="status-dot" />
          <div><b>Sign-ins in the last 24 hours: {o.signins_24h.ok} successful, {o.signins_24h.failed} failed</b>
            <p>{o.signins_24h.failed ? <>See who is having trouble on the <a href="/accounts?tab=failed">help desk</a>.</> : "Nobody has had trouble signing in."}</p></div></div>
      </div>

      <ErrorBanner error={checkErr} />
      {checks && (
        <section className="panel" aria-live="polite">
          <div className="panel-head"><h2>System checks</h2>
            <span className="small muted">{checks.failed ? `${plural(checks.failed, "problem")}, ` : ""}{plural(checks.warnings, "warning")}. Run {fmtDateTime(checks.ran_at)}.</span></div>
          <div className="stack-tight">
            {checks.checks.map((c) => (
              <div key={c.id} className={`status-line ${CHECK_TONE[c.status]}`}><span className="status-dot" />
                <div><b>{c.label}</b><p>{c.detail}{c.fix && <><br /><span className="small"><b>What to do:</b> {c.fix}</span></>}</p></div></div>
            ))}
          </div>
        </section>
      )}

      <div className="figures">
        <div className="figure"><b>{(roles.student || 0) + (roles.teacher || 0) + (roles.admin || 0) + (roles.it_support || 0)}</b><span>accounts: {roles.student || 0} students, {roles.teacher || 0} instructors, {roles.admin || 0} admins, {roles.it_support || 0} IT</span></div>
        <a className="figure" href="/accounts?problem=first_sign_in"><b>{o.accounts.awaiting_first_sign_in}</b><span>waiting to sign in for the first time</span></a>
        <a className="figure" href="/accounts?problem=disabled"><b>{o.accounts.disabled}</b><span>disabled accounts</span></a>
        <div className="figure"><b>{o.content.sessions_active}</b><span>attempts in progress{o.content.sessions_paused ? `, ${o.content.sessions_paused} paused` : ""}</span></div>
        <div className="figure"><b>{o.content.scenarios.published || 0}</b><span>published scenarios, {o.content.courses} courses</span></div>
      </div>

      <section className="panel">
        <div className="panel-head"><h2>Activity, last 14 days</h2><span className="small muted">Counts only. Times are UTC days.</span></div>
        {!u ? <Loading /> : (
          <div className="table-wrap" style={{ border: 0, boxShadow: "none" }}><table className="usage">
            <thead><tr><th>Day</th><th>AI replies</th><th className="num">Avg. reply</th><th className="num">Tokens</th><th className="num">Attempts started</th><th className="num">Finished</th><th className="num">Flags raised</th><th className="num">Failed sign-ins</th></tr></thead>
            <tbody>{[...u.days].reverse().map((d) => (
              <tr key={d.date}>
                <td className="nowrap">{new Date(d.date + "T12:00:00").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })}</td>
                <td><span className="mini-bar" aria-hidden="true"><span style={{ width: `${(d.ai_replies / max) * 100}%` }} /></span> <span className="num">{d.ai_replies}</span></td>
                <td className="num">{d.avg_latency_ms != null ? `${(d.avg_latency_ms / 1000).toFixed(1)}s` : "–"}</td>
                <td className="num">{d.tokens.toLocaleString()}</td>
                <td className="num">{d.started}</td><td className="num">{d.finished}</td><td className="num">{d.flags}</td>
                <td className="num">{d.failed_signins ? <b>{d.failed_signins}</b> : 0}</td>
              </tr>))}</tbody>
          </table></div>
        )}
      </section>

      <div style={{ marginTop: 16 }}>
        <section className="panel">
          <div className="panel-head"><h2>What administrators did recently</h2><a href="/audit?role=admin">See all</a></div>
          <AuditEntries filter={{ role: "admin" }} limit={8} more={false} empty="No administrator activity recorded yet." />
        </section>
        <section className="panel">
          <div className="panel-head"><h2>About this server</h2></div>
          <dl className="kv">
            <div><dt>Version</dt><dd>{o.version}</dd></div>
            <div><dt>Environment</dt><dd>{o.production ? "Production" : `Development (${o.environment})`}</dd></div>
            <div><dt>Running for</dt><dd>{uptime(o.uptime_seconds)}</dd></div>
            <div><dt>Server time</dt><dd>{fmtFull(o.server_time)}</dd></div>
            <div><dt>Python</dt><dd>{o.python}</dd></div>
            <div><dt>Background safety review</dt><dd>{o.ai.ai_review ? "On" : "Off"}</dd></div>
            {o.settings.map((s) => <div key={s.label}><dt>{s.label}</dt><dd>{s.value}</dd></div>)}
          </dl>
          {user.role === "it_support" && <p className="small muted" style={{ marginBottom: 0 }}>These are set on the server (see DEPLOY.md). Administrators change the AI settings on the AI connection page.</p>}
        </section>
      </div>
    </div>
  );
}

// ========================================================= help desk ==
const PROBLEMS = [["", "All accounts"], ["locked", "Locked out now"], ["failing", "Failed sign-ins today"],
  ["first_sign_in", "Waiting for first sign-in"], ["never", "Never signed in"], ["disabled", "Disabled"]];

function signInState(u) {
  if (!u.active) return ["Disabled", "disabled"];
  if (u.locked) return ["Locked out", "bad"];
  if (u.must_change_password) return ["Waiting for first sign-in", "warn"];
  return ["Can sign in", "ok"];
}

export function HelpDesk() {
  const params = new URLSearchParams(location.search);
  const [tab, setTab] = useState(params.get("tab") === "failed" ? "failed" : "accounts");
  const [seed, setSeed] = useState({ q: params.get("q") || "", problem: params.get("problem") || "" });
  const openAccount = (email) => { setSeed({ q: email, problem: "" }); setTab("accounts"); };
  return (
    <div className="page">
      <PageHead title="Help desk" sub="Find an account, see why someone can't sign in, and get them back in. You can help students and instructors, and reset anyone's forgotten password (it's emailed to them, not shown to you)." />
      <div className="tabs" role="tablist">
        <button role="tab" aria-selected={tab === "accounts"} onClick={() => setTab("accounts")}>Accounts</button>
        <button role="tab" aria-selected={tab === "failed"} onClick={() => setTab("failed")}>Failed sign-ins</button>
      </div>
      {tab === "accounts" ? <Accounts key={`${seed.q}|${seed.problem}`} initialQ={seed.q} initialProblem={seed.problem} /> : <FailedSignins openAccount={openAccount} />}
      <UnlockByEmail />
    </div>
  );
}

function Accounts({ initialQ, initialProblem }) {
  const [q, setQ] = useState(initialQ), [role, setRole] = useState(""), [problem, setProblem] = useState(initialProblem);
  const dq = useDebounced(q);
  const { data, error, loading, reload } = useApi(`/api/it/users${qs({ q: dq.trim(), role, problem })}`);
  const [helping, setHelping] = useState(null);
  return <>
    <div className="filters">
      <div className="grow" style={{ minWidth: 220 }}><label htmlFor="hq" className="sr-only">Search accounts</label>
        <input id="hq" type="search" placeholder="Search by name or email" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      <label className="sr-only" htmlFor="hr">Role</label>
      <select id="hr" value={role} onChange={(e) => setRole(e.target.value)} style={{ width: "auto" }}>
        <option value="">All roles</option>{Object.entries(ROLE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      <label className="sr-only" htmlFor="hp">Show</label>
      <select id="hp" value={problem} onChange={(e) => setProblem(e.target.value)} style={{ width: "auto" }}>
        {PROBLEMS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
    </div>
    <ErrorBanner error={error} onRetry={reload} />
    {loading && !data && <Loading />}
    {data?.length === 0 && <Empty title="No accounts match">Check the spelling, or try another filter. People can only sign in once an administrator has created their account.</Empty>}
    {data?.length > 0 && (
      <div className="table-wrap"><table>
        <thead><tr><th>Name</th><th>Role</th><th>Sign-in</th><th>Last sign-in</th><th className="num">Failed today</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>{data.map((u) => {
          const [label, tone] = signInState(u);
          return (
            <tr key={u.id}>
              <td><b>{u.name}</b><div className="small muted">{u.email}</div></td>
              <td>{ROLE_LABEL[u.role]}</td>
              <td><span className={`badge ${tone}`}>{label}</span></td>
              <td className="nowrap small">{u.last_login ? fmtDateTime(u.last_login) : <span className="muted">Never</span>}</td>
              <td className="num">{u.failed_24h || <span className="muted">0</span>}</td>
              <td className="nowrap"><button className="btn small" onClick={() => setHelping(u)}>{u.can_help || u.can_reset ? "Help" : "Details"}</button></td>
            </tr>);
        })}</tbody>
      </table></div>
    )}
    {data?.length === 300 && <p className="small muted">Showing the first 300. Search to narrow the list.</p>}
    {helping && <HelpAccount u={helping} onClose={() => setHelping(null)} onDone={reload} />}
  </>;
}

function HelpAccount({ u, onClose, onDone }) {
  const toast = useToast();
  const [confirm, setConfirm] = useState(null);
  const [sent, setSent] = useState(null);
  const [err, setErr] = useState(null);
  const [label, tone] = signInState(u);
  const unlock = async () => {
    setErr(null);
    try { const r = await api("/api/it/unlock", { method: "POST", body: { email: u.email } }); toast(r.message); onDone(); onClose(); }
    catch (e) { setErr(e); }
  };
  return (
    <Modal title={u.name} onClose={onClose}>
      <ErrorBanner error={err} />
      <dl className="kv">
        <div><dt>Email</dt><dd>{u.email}</dd></div>
        <div><dt>Role</dt><dd>{ROLE_LABEL[u.role]}</dd></div>
        <div><dt>Sign-in</dt><dd><span className={`badge ${tone}`}>{label}</span></dd></div>
        <div><dt>Last sign-in</dt><dd>{u.last_login ? fmtFull(u.last_login) : "Never"}</dd></div>
        <div><dt>Failed sign-ins today</dt><dd>{u.failed_24h}{u.last_failed_at ? `, last ${fmtAgo(u.last_failed_at)}` : ""}</dd></div>
        <div><dt>Account created</dt><dd>{fmtFull(u.created_at)}</dd></div>
      </dl>
      {sent && <div className="banner ok" role="status">{sent}</div>}
      {!u.active && <div className="banner info">An administrator disabled this account. Only an administrator can enable it again.</div>}
      {!u.can_help && !u.can_reset && <div className="banner info">Administrator and IT accounts are managed by administrators.</div>}
      {(u.can_help || u.can_reset) && !sent && (
        <div className="help-actions">
          {u.can_help && u.locked && <div><button className="btn primary" onClick={unlock}>Clear the lockout</button><p className="small muted">After too many wrong passwords, sign-in is blocked for a few minutes. This lets them try again now.</p></div>}
          {u.can_reset && u.active && (u.email_ready
            ? <div><button className="btn" onClick={() => setConfirm("reset")}>Reset password</button><p className="small muted">For a forgotten password. A temporary password is emailed to {u.email}. You won't see it. They're signed out everywhere.</p></div>
            : <div><p className="small muted">Forgotten password? Resets need email, which isn't set up on this site yet, so the temporary password can't be sent only to them. See System checks.</p></div>)}
          {!u.can_reset && u.can_help && <div><p className="small muted">Forgotten password? IT support resets it, and the temporary password is emailed to them.</p></div>}
          {u.can_help && <div><button className="btn" onClick={() => setConfirm("signout")}>Sign out everywhere</button><p className="small muted">For a lost device, or a shared computer left signed in.</p></div>}
          {!u.can_help && <p className="small muted">Other changes to administrator and IT accounts are made by administrators.</p>}
        </div>
      )}
      <div className="modal-foot"><button className="btn primary" onClick={onClose}>Done</button></div>
      {confirm === "reset" && <Confirm title={`Reset ${u.name}'s password?`} confirmLabel="Reset password" onClose={() => setConfirm(null)} onConfirm={async () => {
        const r = await api(`/api/it/users/${u.id}/reset-password`, { method: "POST" }); setSent(r.message); onDone();
      }}><p>Check it's really them first (for example, ask for their student ID). A temporary password is emailed to <b>{u.email}</b>, and only they will see it. Their current password stops working, and they're signed out on every device.</p></Confirm>}
      {confirm === "signout" && <Confirm title={`Sign ${u.name} out everywhere?`} confirmLabel="Sign out" onClose={() => setConfirm(null)} onConfirm={async () => {
        await api(`/api/it/users/${u.id}/sign-out`, { method: "POST" }); toast(`${u.name} was signed out on every device.`); onDone();
      }}><p>They'll need to sign in again. Their password doesn't change, and nothing they've done is lost.</p></Confirm>}
    </Modal>
  );
}

const REASON = { password: "wrong password", unknown: "no account", disabled: "disabled account", rate_limited: "locked out" };

function FailedSignins({ openAccount }) {
  const toast = useToast();
  const { data, error, loading, reload } = useApi("/api/it/signins?hours=24");
  const [err, setErr] = useState(null);
  const [run, busy] = useBusy();
  const unlock = (email) => run(async () => {
    setErr(null);
    try { const r = await api("/api/it/unlock", { method: "POST", body: { email } }); toast(r.message); reload(); }
    catch (e) { setErr(e); }
  });
  return <>
    <p className="small muted">Failed sign-ins in the last 24 hours, by the email that was typed. Many attempts at one account from many addresses can mean someone is guessing; tell an administrator.</p>
    <ErrorBanner error={error || err} onRetry={error ? reload : null} />
    {loading && !data && <Loading />}
    {data?.length === 0 && <Empty title="No failed sign-ins">Nobody has had trouble signing in today.</Empty>}
    {data?.length > 0 && (
      <div className="table-wrap"><table>
        <thead><tr><th>Email typed</th><th>Account</th><th className="num">Attempts</th><th>Why</th><th className="num">Addresses</th><th>Last attempt</th><th><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>{data.map((g) => (
          <tr key={g.email}>
            <td>{g.email}</td>
            <td className="small">{g.account ? <>{g.account.name}<div className="muted">{ROLE_LABEL[g.account.role]}{!g.account.active && ", disabled"}</div></> : <span className="muted">No account with this email</span>}</td>
            <td className="num">{g.count}</td>
            <td className="small">{Object.entries(g.reasons).map(([k, n]) => `${REASON[k] || k} ×${n}`).join(", ")}</td>
            <td className="num" title={g.addresses.join(", ")}>{g.address_count}</td>
            <td className="nowrap small">{fmtAgo(g.last_at)}</td>
            <td className="nowrap">{g.locked ? <button className="btn small primary" disabled={busy} onClick={() => unlock(g.email)}>Clear lockout</button>
              : g.account && <button className="btn small" onClick={() => openAccount(g.email)}>Open account</button>}</td>
          </tr>))}</tbody>
      </table></div>
    )}
  </>;
}

function UnlockByEmail() {
  const toast = useToast();
  const [email, setEmail] = useState("");
  const [err, setErr] = useState(null);
  const [run, busy] = useBusy();
  const go = () => run(async () => {
    setErr(null);
    try { const r = await api("/api/it/unlock", { method: "POST", body: { email } }); toast(r.message); setEmail(""); }
    catch (e) { setErr(e); }
  });
  return (
    <section className="panel" style={{ marginTop: 24 }}>
      <h2 style={{ fontSize: "1.05rem", marginBottom: 8 }}>Someone says they're locked out?</h2>
      <p className="small muted">“Too many sign-in attempts” clears by itself after a few minutes. To let them try again straight away, enter the email they're using.</p>
      <ErrorBanner error={err} />
      <div className="row" style={{ alignItems: "flex-end" }}>
        <div className="grow" style={{ maxWidth: 360 }}><Field label="Email">{(id) => <input id={id} type="email" value={email} onChange={(e) => setEmail(e.target.value)} />}</Field></div>
        <button className="btn" disabled={!email.includes("@") || busy} onClick={go}>Clear lockout</button>
      </div>
    </section>
  );
}
