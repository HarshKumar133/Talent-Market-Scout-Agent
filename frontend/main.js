import { $, all, api, esc, icon, money } from "./utils";
import { builder, nodes } from "./builder";
import { showSignal } from "./story";

const tabs = {
  Builder: "Workflow",
  Runs: "History",
  Brief: "FileText",
  Analytics: "ChartNoAxesColumn",
  Memory: "Brain",
  Settings: "Settings2",
};
const ui = {
  tab: "Builder",
  active: null,
  selected: 0,
  zoom: 100,
  busy: false,
};
let history = [],
  samples = [],
  pref = {},
  format = "Preview",
  mode = "demo",
  batch = 48,
  approval = true;
function uuid() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  return Array.from(
    bytes,
    (n, i) =>
      ([4, 6, 8, 10].includes(i) ? "-" : "") + n.toString(16).padStart(2, "0"),
  ).join("");
}
const user = (localStorage.scoutUser ||= uuid());
const prefPath = "preferences/" + user;
const select = (label, key, options, current) =>
  `<label>${label}<select name="${key}">${options.map((v) => `<option value="${v}" ${v === current ? "selected" : ""}>${v || "Local market"}</option>`).join("")}</select></label>`;
const tag = (value) =>
  `<span class="tag ${["Low", "Hard to fill"].includes(value) ? "dark" : ["Medium", "Competitive"].includes(value) ? "sand" : ""}">${esc(value)}</span>`;
const textBrief = (ext) =>
  ext === "json"
    ? JSON.stringify(ui.active.state.brief, null, 2)
    : ui.active.state.brief_markdown;

function runs() {
  function sampleLabel(r, index) {
    if (index < history.length) return r.state.mode;
    if (r.state.mode === "live")
      return "Adzuna · " + r.node_trace[0].timestamp.slice(0, 10);
    return Object.keys(r.state.clarifying_questions).length
      ? "Ambiguous demo"
      : "Clear demo";
  }
  return `<h3>Scout runs</h3>${[...history, ...samples].map((r, i) => `<button class="runrow" data-run="${i}"><b>${esc(r.state.raw_request)}</b><small>${esc(sampleLabel(r, i))}</small>${tag(r.status)}${icon("ChevronRight")}</button>`).join("")}
<h4>Execution trace</h4>${(ui.active?.node_trace || []).map((t) => `<div class="event"><code>${t.node}</code><span>${t.status}</span><code>${t.count}</code><time>${t.timestamp.slice(11, 19)} UTC</time></div>`).join("")}`;
}
function brief(s) {
  const b = s.brief,
    r = b.recommendations,
    o = b.hiring_outlook,
    ext = format === "JSON" ? "json" : "md";
  return `<div class="row"><h3>Market brief</h3>${tag(s.mode === "demo" ? "Synthetic demo" : "Adzuna")}</div>
<div class="tools"><div class="switch">${["Preview", "JSON", "Markdown"].map((v) => `<button class="${format === v ? "on" : ""}" data-format="${v}">${v}</button>`).join("")}</div>
<button class="btn" data-copy="${ext}">${icon("Copy")} Copy</button>
<button class="btn" data-download="json">${icon("Download")} JSON</button>
<button class="btn" data-download="md">${icon("Download")} Markdown</button></div>
${
  format !== "Preview"
    ? `<pre>${esc(textBrief(ext))}</pre>`
    : `<p>${esc(b.summary)}</p><h4>Insights</h4>${b.insights.map((i) => `<p>${tag(i.confidence)} <code>${i.posting_count} ads</code> &nbsp;${esc(i.finding)}</p>`).join("")}
<h4>Recommendations</h4><p>${esc(r.job_title)} · ${esc(r.salary_band)}<br>${esc(r.skills.join(" · "))}</p>
<h4>Hiring outlook</h4><p>${tag(o.label)} ${esc(o.reason)}</p><h4>Run notes</h4>
${b.run_notes.map((n) => `<p>${esc(n)}</p>`).join("")}`
}`;
}
function evidence(s) {
  const sources = new Map(s.deduped_postings?.map((p) => [p.id, p.url]));
  const rows = s.evidence || s.batch_analyses?.flatMap((b) => b.records) || [];
  return (
    "<details><summary>Posting evidence (" +
    rows.length +
    ")</summary>" +
    rows
      .map((r) => {
        const url = r.url || sources.get(r.id) || "";
        const title = [r.title, r.employer, r.location, r.id]
          .filter(Boolean)
          .map(esc)
          .join(" · ");
        const source =
          s.mode === "live" && /^https?:\/\//.test(url)
            ? '<a class="source" href="' +
              esc(url) +
              '" target="_blank" rel="noopener noreferrer">' +
              title +
              "</a>"
            : title;
        return (
          "<p>" +
          source +
          "<br><code>" +
          esc(
            r.annual == null
              ? r.disclosed
                ? "Incomparable pay"
                : "No pay"
              : s.merged_analysis.currency + " " + r.annual,
          ) +
          "</code> · " +
          esc(r.skills.join(", ")) +
          "</p>"
        );
      })
      .join("") +
    "</details>"
  );
}
function analytics(s) {
  const m = s.merged_analysis,
    monthly = s.preferences?.salary_period === "monthly",
    div = monthly ? 12 : 1;
  const list = (title, data) =>
    `<div><h4>${title}</h4>${Object.entries(data)
      .map(
        ([k, n]) =>
          `<div class="stat"><span>${esc(k)}</span><meter min="0" max="${m.count || 1}" value="${n}"></meter><code>${n}</code></div>`,
      )
      .join("")}</div>`;
  return `<h3>Market analytics</h3><p>${m.count} ads · ${m.disclosed} disclosed pay (${m.disclosure_pct.toFixed(2)}%) · ${m.paid} comparable · ${monthly ? "Monthly equivalent" : "Annual pay"}</p>
${m.percentiles.p50 == null ? `<p>Salary percentiles need at least ${m.pay_required} comparable ads.</p>` : `<div class="metrics">${["p25", "p50", "p75"].map((k, i) => `<div>${["P25", "Median", "P75"][i]}<code>${money(m, k, div)}</code></div>`).join("")}</div>`}
<div class="stats"><div>${list("Skills", m.skills)}${list("Matching titles", m.title_counts || {})}</div><div>${list("Recency", m.recency)}${list("Employers", m.employers)}</div></div>${evidence(s)}`;
}
function panel() {
  const s = ui.active?.state || {};
  switch (ui.tab) {
    case "Runs":
      return runs();
    case "Brief":
    case "Analytics":
      return s.brief
        ? ui.tab === "Brief"
          ? brief(s)
          : analytics(s)
        : '<h3>Awaiting a completed run</h3><button class="btn" data-tab="Builder">Return to Builder</button>';
    case "Memory":
      return `<form id="memory"><h3>Memory</h3><p>Save defaults for your next search in this server session. A currency in the request takes precedence.</p>
${select("Preferred currency", "currency", ["", "USD", "INR", "GBP", "EUR", "CAD", "AUD"], pref.currency || "")}
${select("Analytics pay period", "salary_period", ["annual", "monthly"], pref.salary_period)}
${select("Default work mode", "work_mode", ["any", "remote", "hybrid", "on-site"], pref.work_mode)}
<button class="btn primary">Save preferences</button></form>`;
    case "Settings":
      return `<form id="settings"><h3>Run settings</h3><p>These choices apply to new runs. Test run always uses synthetic data. Run live requires server credentials.</p>
${select("Default mode for Enter", "mode", ["demo", "live"], mode)}
<label>Postings per batch<input name="size" type="number" required min="10" max="50" value="${batch}"></label>
<label class="check"><input type="checkbox" name="approval" ${approval ? "checked" : ""}> Pause to approve the search plan</label>
<button class="btn primary">Apply settings</button></form>`;
  }
}
function render() {
  $("#mode").innerHTML =
    `<i></i>${mode === "demo" ? "Offline Demo" : "Live API"}${icon("ChevronDown")}`;
  $("aside").innerHTML = Object.entries(tabs)
    .map(
      ([t, img]) =>
        `<button data-tab="${t}" class="${ui.tab === t ? "on" : ""}">${icon(img)}${t}</button>`,
    )
    .join("");
  $("main").innerHTML =
    ui.tab === "Builder" ? builder(ui) : `<div class="panel">${panel()}</div>`;
  all("#run button,#demo,#resume button").forEach(
    (el) => (el.disabled = ui.busy),
  );
  const pan = $(".pan");
  if (pan) pan.scrollLeft = (pan.scrollWidth - pan.clientWidth) / 2;
}
function notice(text = "") {
  $("#notice").textContent = text;
  $("#notice").hidden = !text;
}
function scrollConsole() {
  $("#console").scrollIntoView({ block: "start" });
}
function activate(r, tab = "Builder") {
  ui.active = r;
  ui.tab = tab;
  ui.selected =
    r.interrupt_payload?.kind === "clarify" ? 1 : r.interrupt_payload ? 3 : 0;
  $("#query").value = r.state.raw_request;
  if (r.state.brief) showSignal(r.state);
  render();
}
async function execute(resume) {
  if (ui.busy) return;
  const request = $("#query").value.trim();
  if (!resume && !request) return notice("Enter a role and location.");
  const previous = ui.active;
  if (!resume) ui.active = null;
  else {
    mode = previous.state.mode;
    ui.active = { ...previous, interrupt_payload: null };
  }
  const ticket = uuid();
  let done = false;
  async function poll() {
    if (done) return;
    try {
      const snapshot = await api("progress/" + ticket);
      if (!done && snapshot.next?.length) {
        const next = snapshot.next[0];
        ui.active = snapshot;
        ui.selected = ["analyze_batch", "merge_analyses"].includes(next)
          ? 6
          : Math.max(
              0,
              nodes.findIndex((n) => n[0] === next),
            );
        if (ui.tab === "Builder") render();
      }
    } catch {
      /* The original POST still carries the authoritative result. */
    }
    if (!done) setTimeout(poll, 850);
  }
  if (mode === "live") setTimeout(poll, 500);

  ui.busy = true;
  ui.tab = "Builder";
  ui.selected = resume ? 4 : 0;
  notice(mode === "live" ? "Running the live graph…" : "");
  render();
  scrollConsole();
  try {
    const r = await (resume
      ? api("runs/" + previous.thread_id + "/resume?ticket=" + ticket, resume)
      : api("runs?ticket=" + ticket, {
          raw_request: request,
          user_id: user,
          mode,
          batch_size: batch,
          enable_plan_approval: approval,
        }));
    history = [r, ...history.filter((v) => v.thread_id !== r.thread_id)].slice(
      0,
      15,
    );
    notice(r.state.api_warnings?.join(" ") || "");
    activate(r, r.state.brief ? "Brief" : "Builder");
  } catch (e) {
    ui.active = previous;
    notice(e.message);
  } finally {
    done = true;
    ui.busy = false;
    render();
  }
}
$("#run").onsubmit = (e) => {
  e.preventDefault();
  if (e.submitter) mode = e.submitter.value;
  execute();
};
$("#query").onkeydown = (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    execute();
  }
};
$("#demo").onclick = () => {
  mode = "demo";
  $("#query").value = "Engineer, Texas";
  execute();
};
$("#focus").onclick = () => {
  ui.tab = "Builder";
  render();
  $("#query").focus({ preventScroll: true });
  $("#query").select();
};
$("main").onsubmit = async (e) => {
  e.preventDefault();
  const form = e.target,
    data = Object.fromEntries(new FormData(form));
  if (form.id === "resume") {
    if ("title_variants" in data) {
      data.title_variants = data.title_variants
        .split(",")
        .map((v) => v.trim())
        .filter(Boolean);
      for (const key of ["date_range_days", "radius_km", "target_postings"])
        data[key] = Number(data[key]);
      await execute({ plan: data });
    } else await execute({ answers: data });
  }
  if (form.id === "settings") {
    mode = data.mode;
    batch = Number(data.size);
    approval = !!data.approval;
    render();
    notice("Settings applied to new runs.");
  }
  if (form.id === "memory") {
    try {
      pref = await api(
        prefPath,
        { ...data, currency: data.currency || null },
        "PUT",
      );
      notice("Preferences saved for future runs.");
    } catch (e) {
      notice(e.message);
    }
  }
};
document.addEventListener("click", async (e) => {
  const btn = e.target.closest("button,a");
  $("#menu").hidden = btn?.id === "mode" ? !$("#menu").hidden : true;
  $("#mode").setAttribute("aria-expanded", String(!$("#menu").hidden));
  if (!btn) return;
  const d = btn.dataset;
  if (d.mode) {
    mode = d.mode;
    render();
  }
  if (d.tab) {
    ui.tab = d.tab;
    notice();
    render();
  }
  if (d.node != null) {
    ui.selected = Number(d.node);
    render();
    if (innerWidth < 760) $(".inspector").scrollIntoView({ block: "nearest" });
  }
  if (d.zoom) {
    ui.zoom =
      d.zoom === "+"
        ? Math.min(180, ui.zoom + 10)
        : d.zoom === "-"
          ? Math.max(60, ui.zoom - 10)
          : 100;
    render();
    if (d.zoom === "fit") {
      const pan = $(".pan"),
        g = $(".graph");
      ui.zoom = Math.min(
        100,
        Math.floor((100 * pan.clientWidth) / g.scrollWidth),
      );
      render();
    }
  }
  if (d.run != null) {
    const r = [...history, ...samples][Number(d.run)];
    activate(r, r.interrupt_payload ? "Builder" : "Brief");
  }
  if (d.format) {
    format = d.format;
    render();
  }
  if (d.copy) {
    try {
      await navigator.clipboard.writeText(textBrief(d.copy));
      btn.textContent = "Copied";
    } catch {
      notice("Clipboard unavailable. Use the download buttons.");
    }
  }
  if (d.download) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(
      new Blob([textBrief(d.download)], { type: "text/plain" }),
    );
    link.download = "brief." + d.download;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 2000);
  }
});
all("[data-icon]").forEach((el) => (el.outerHTML = icon(el.dataset.icon)));
$("#close").onclick = () => $("dialog").close();
$("#repo").onclick = async () => {
  const { repo } = await api("config");
  if (repo) location.href = repo;
  else $("dialog").showModal();
};
render();
Promise.all([api("samples?include_live=true"), api(prefPath)])
  .then(([items, p]) => {
    samples = items;
    pref = p;
    if (!ui.active && !ui.busy && items.length) activate(items[0], ui.tab);
  })
  .catch(() => notice("Start the local Scout API to load runs."));
