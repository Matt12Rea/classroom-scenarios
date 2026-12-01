// The audit log, for administrators and IT support: what happened, who did it, in
// what role, and to which scenario, course or account. Three ways to read it:
//   Timeline   every entry, newest first; open one to see exactly what changed
//   By person  everyone in the log; open a person to see what they did
//   By item    every scenario, course or account; open one to see who created it,
//              and open each person under it to see the changes they made
// Also used in smaller pieces: AuditEntries (a list for any filter) appears in the
// scenario builder's History and on the IT System status page.
import { useEffect, useState } from "react";
import { api, dayRange, fmtAgo, fmtFull, plural, qs, ROLE_LABEL, useApi, useAuth, useDebounced } from "../../lib.jsx";
import { Empty, ErrorBanner, ExportMenu, Icon, Loading, PageHead } from "../../ui.jsx";

const PAGE = 50;
const ROLE_PLURAL = { student: "Students", teacher: "Instructors", admin: "Administrators", it_support: "IT support staff", system: "System (automatic)" };

// Friendlier names for the keys stored with each entry. Ids are left out: they mean
// nothing to a reader, and the item is already named and linked.
const DETAIL_LABEL = {
  changes: "What changed", email: "Email", role: "Role", name: "Name", title: "Scenario", class_name: "Course",
  due: "Due", status: "Decision", actions: "Actions taken", note: "Review note", ip: "Address", reason: "Reason",
  format: "Format", conversations: "Conversations", rows: "Rows", hint: "Key", verified: "Key tested",
  ok: "Worked", kind: "Problem", mode: "Mode", model: "Model", review_model: "Review model", ai_review: "Background review",
  added: "Added", not_found: "Not found", student_name: "Student", teacher: "Instructor", created: "Created",
  skipped: "Skipped", count: "Scenarios moved", from_name: "From", to_name: "To", titles: "Scenarios",
  sessions: "Conversations deleted", deleted: "Conversations deleted", older_than_days: "Older than (days)",
  problems: "Problems found", failed: "Problems", warnings: "Warnings", template: "Started from",
  source_title: "Copied from", active: "Account active", cleared: "Lockouts cleared", example_leftovers: "Example parts left",
};
const REASON = { password: "Wrong password", unknown: "No account with that email", disabled: "Account disabled", rate_limited: "Too many attempts" };

function value(k, v) {
  if (v === true) return "Yes";
  if (v === false) return "No";
  if (v == null || v === "") return "–";
  if (k === "role" && Array.isArray(v)) return v.map((r) => ROLE_LABEL[r] || r).join(" → ");
  if (k === "role") return ROLE_LABEL[v] || v;
  if (k === "reason") return REASON[v] || v;
  if (k === "template") return { example: "The example", blank: "Scratch", copy: "A copy" }[v] || v;
  if (Array.isArray(v)) return v.length ? v.join(", ") : "None";
  return String(v);
}

function Details({ e }) {
  const entries = Object.entries(e.detail || {}).filter(([k]) => !k.endsWith("_id") && k !== "changes");
  const changes = e.detail?.changes;
  return (
    <div className="audit-detail">
      {Array.isArray(changes) && changes.length > 0 && (
        <div><span className="label">What changed</span>
          <ul className="change-list">{changes.map((c, i) => <li key={i}>{c}</li>)}</ul></div>)}
      {entries.length > 0 && (
        <dl className="kv">{entries.map(([k, v]) => (
          <div key={k}><dt>{DETAIL_LABEL[k] || k.replace(/_/g, " ")}</dt><dd>{value(k, v)}</dd></div>))}</dl>)}
      <p className="small muted" style={{ margin: 0 }}>
        {fmtFull(e.created_at)} · {e.actor}{e.actor_email ? ` (${e.actor_email})` : ""}, {e.actor_role_label || "System"} · <code>{e.action}</code>
      </p>
    </div>
  );
}

/** One entry. Opens to show everything recorded with it. */
export function EntryRow({ e, showActor = true }) {
  const [open, setOpen] = useState(false);
  const id = `ae-${e.id}`;
  return (
    <li className={`audit-row ${open ? "open" : ""}`}>
      <button className="audit-line" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
        <span className="audit-when" title={fmtFull(e.created_at)}>{fmtAgo(e.created_at)}</span>
        <span className="audit-what">
          {showActor && <span className="audit-who">{e.actor}<span className={`role-tag ${e.actor_role || "system"}`}>{e.actor_role_label || "System"}</span></span>}
          <span className="audit-summary">{e.summary}</span>
        </span>
        <span className="chip">{e.category_label}</span>
        <Icon name={open ? "up" : "down"} size={16} />
      </button>
      {open && <div id={id}>
        {e.target_link && <p className="small" style={{ margin: "0 0 8px" }}><a href={e.target_link}>Open {e.target_label}</a></p>}
        <Details e={e} />
      </div>}
    </li>
  );
}

/** A self-loading list of entries for any filter, with "Show older". */
export function AuditEntries({ filter = {}, showActor = true, limit = PAGE, empty = "Nothing recorded yet.", more = true }) {
  const key = qs({ ...filter, limit });
  const { data, error, loading, reload } = useApi(`/api/admin/audit${key}`, [key]);
  const [older, setOlder] = useState([]);
  const [olderErr, setOlderErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  useEffect(() => { setOlder([]); setDone(false); setOlderErr(null); }, [key]);
  const rows = [...(data || []), ...older];
  const loadOlder = async () => {
    setBusy(true); setOlderErr(null);
    try {
      const page = await api(`/api/admin/audit${qs({ ...filter, limit, before_id: rows.at(-1).id })}`);
      setOlder((o) => [...o, ...page]); if (page.length < limit) setDone(true);
    } catch (e) { setOlderErr(e); } finally { setBusy(false); }
  };
  if (loading && !data) return <Loading />;
  if (error && !data) return <ErrorBanner error={error} onRetry={reload} />;
  if (!rows.length) return <p className="muted small audit-empty">{empty}</p>;
  return <>
    <ul className="audit-list">{rows.map((e) => <EntryRow key={e.id} e={e} showActor={showActor} />)}</ul>
    <ErrorBanner error={olderErr} />
    {more && !done && rows.length >= limit && (data?.length || 0) >= limit &&
      <div className="row" style={{ marginTop: 12 }}><button className="btn small" disabled={busy} onClick={loadOlder}>{busy ? "Loading…" : "Show older entries"}</button></div>}
  </>;
}

export function Expand({ head, children, defaultOpen = false, className = "" }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className={`expand ${open ? "open" : ""} ${className}`}>
      <button className="expand-head" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="grow">{head}</span>
        <Icon name={open ? "up" : "down"} size={18} />
      </button>
      {open && <div className="expand-body">{children}</div>}
    </div>
  );
}

const personFilter = (p) => (p.actor_id == null ? { role: "system" } : { actor_id: p.actor_id });

function People({ filter }) {
  const key = qs(filter);
  const { data, error, loading, reload } = useApi(`/api/admin/audit/people${key}`, [key]);
  if (loading && !data) return <Loading />;
  if (error && !data) return <ErrorBanner error={error} onRetry={reload} />;
  if (!data?.length) return <Empty title="No one matches">Try a wider date range, or clear the filters.</Empty>;
  return (
    <div className="stack-tight">
      <p className="small muted" style={{ margin: 0 }}>{plural(data.length, "person", "people")}, most recently active first. Open a person to see what they did.</p>
      {data.map((p) => (
        <Expand key={p.actor_id ?? "system"} head={
          <span className="person-head">
            <span><b>{p.name}</b> <span className={`role-tag ${p.role || "system"}`}>{p.role_label || "System"}</span>{p.active === false && <span className="badge disabled" style={{ marginLeft: 6 }}>Disabled</span>}
              {p.email && <span className="small muted person-email">{p.email}</span>}</span>
            <span className="small muted">{plural(p.count, "action")}, last {fmtAgo(p.last_at)}</span>
            <span className="area-chips">{p.areas.map((a) => <span key={a.id} className="chip">{a.label} {a.count}</span>)}</span>
          </span>}>
          <AuditEntries filter={{ ...filter, ...personFilter(p) }} showActor={false} />
        </Expand>
      ))}
    </div>
  );
}

const KINDS = [["scenario", "Scenarios"], ["class", "Courses"], ["user", "Accounts"]];

function Items({ filter }) {
  const [kind, setKind] = useState("scenario");
  const key = qs({ ...filter, kind });
  const { data, error, loading, reload } = useApi(`/api/admin/audit/items${key}`, [key]);
  return <>
    <div className="seg" role="radiogroup" aria-label="Kind of item" style={{ marginBottom: 16 }}>
      {KINDS.map(([k, label]) => <label key={k}><input type="radio" name="item-kind" checked={kind === k} onChange={() => setKind(k)} />{label}</label>)}
    </div>
    {loading && !data && <Loading />}
    {error && !data && <ErrorBanner error={error} onRetry={reload} />}
    {data?.length === 0 && <Empty title="Nothing recorded for these">Try a wider date range, or clear the filters.</Empty>}
    {data?.length > 0 && <div className="stack-tight">
      {data.map((it) => (
        <Expand key={it.target} head={
          <span className="person-head">
            <span><b>{it.label}</b>{!it.exists && <span className="chip" style={{ marginLeft: 6 }}>Deleted</span>}</span>
            <span className="small muted">
              {it.created_by ? <>Created by <b>{it.created_by.name}</b> ({it.created_by.role_label || "System"}), {fmtFull(it.created_by.at)}</> : "Created before these records began"}
            </span>
            <span className="small muted">{plural(it.count, "entry", "entries")} by {plural(it.people.length, "person", "people")}, last {fmtAgo(it.last_at)}</span>
          </span>}>
          {it.link && <p className="small" style={{ margin: "0 0 12px" }}><a href={it.link}>Open {it.label}</a></p>}
          <p className="label" style={{ marginBottom: 8 }}>Who worked on it</p>
          <div className="stack-tight">
            {it.people.map((p) => (
              <Expand key={p.actor_id ?? "system"} className="nested" head={
                <span className="row" style={{ gap: 8 }}><b>{p.name}</b><span className={`role-tag`}>{p.role_label || "System"}</span>
                  <span className="small muted">{plural(p.count, "change")}{it.created_by && it.created_by.actor_id === p.actor_id ? ", created it" : ""}</span></span>}>
                <AuditEntries filter={{ ...filter, target: it.target, ...personFilter(p) }} showActor={false} />
              </Expand>
            ))}
          </div>
          <Expand className="nested" head={<b>Every change, newest first</b>}>
            <AuditEntries filter={{ ...filter, target: it.target }} />
          </Expand>
        </Expand>
      ))}
    </div>}
  </>;
}

export default function AuditLog() {
  const { user } = useAuth();
  const params = new URLSearchParams(location.search);
  const { data: meta } = useApi("/api/admin/audit/areas");
  const [view, setView] = useState(params.get("view") || "timeline");
  const [f, setF] = useState({ q: params.get("q") || "", category: params.get("category") || "", role: params.get("role") || "", from: "", to: "" });
  const dq = useDebounced(f.q);
  const filter = { q: dq.trim(), category: f.category, role: f.role, ...dayRange(f.from, f.to) };
  const filtered = f.q || f.category || f.role || f.from || f.to;
  const it = user.role === "it_support";
  return (
    <div className="page">
      <PageHead title="Audit log" sub={it
        ? "What administrators, instructors and IT support have done on the site, and every sign-in. Administrators' review notes are hidden from IT support."
        : "Who did what, and when: accounts, scenarios, courses, safety reviews, exports, the AI connection and sign-ins."}>
        <ExportMenu label="Export" items={[{ label: "Spreadsheet (CSV)", hint: "The entries matching your filters", path: `/api/admin/audit/export.csv${qs(filter)}`, filename: "audit-log.csv" }]} />
      </PageHead>
      <div className="filters">
        <div className="grow" style={{ minWidth: 220 }}><label htmlFor="aq" className="sr-only">Search the log</label>
          <input id="aq" type="search" placeholder="Search names, emails, titles, actions" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} /></div>
        <label className="sr-only" htmlFor="aa">Area</label>
        <select id="aa" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} style={{ width: "auto" }}>
          <option value="">Every area</option>{meta?.areas.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
        </select>
        <label className="sr-only" htmlFor="ar">Role</label>
        <select id="ar" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} style={{ width: "auto" }}>
          <option value="">Everyone</option>{meta?.roles.map((r) => <option key={r.id} value={r.id}>{ROLE_PLURAL[r.id] || r.label}</option>)}
        </select>
        <span className="date-filter">
          <label className="date-filter"><span className="small muted">From</span><input type="date" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })} /></label>
          <label className="date-filter"><span className="small muted">to</span><input type="date" value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })} /></label>
        </span>
        {filtered && <button className="btn quiet" onClick={() => setF({ q: "", category: "", role: "", from: "", to: "" })}>Clear filters</button>}
      </div>
      <div className="tabs" role="tablist" aria-label="How to show the log">
        {[["timeline", "Timeline"], ["people", "By person"], ["items", "By scenario, course or account"]].map(([k, label]) => (
          <button key={k} role="tab" aria-selected={view === k} onClick={() => setView(k)}>{label}</button>))}
      </div>
      {view === "timeline" && <div className="panel" style={{ padding: 0 }}><AuditEntries filter={filter} empty="No entries match these filters." /></div>}
      {view === "people" && <People filter={filter} />}
      {view === "items" && <Items filter={filter} />}
    </div>
  );
}
