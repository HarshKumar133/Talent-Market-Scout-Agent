import { esc, icon } from "./utils";

export const nodes = [
  [
    "intake",
    "Intake",
    "TextCursorInput",
    "Parse the request and load saved preferences.",
  ],
  [
    "clarify_request",
    "Clarify?",
    "MessageCircleQuestion",
    "Ask once if the role or region is too broad. Record assumptions for vague replies.",
  ],
  [
    "plan_search",
    "Plan",
    "ClipboardList",
    "Choose equivalent titles, a search area and a target number of postings.",
  ],
  [
    "approve_plan",
    "Approve?",
    "FileCheck2",
    "Pause for edits before contacting Adzuna when approval is enabled.",
  ],
  [
    "fetch_postings",
    "Fetch & dedupe",
    "Database",
    "Match approved titles and remove duplicate URLs or company, title and location triples.",
  ],
  [
    "broaden_search",
    "Broaden?",
    "GitBranch",
    "Expand the radius, date window and titles up to twice if volume is low.",
  ],
  [
    "dispatch_batches",
    "Parallel Send",
    "Layers",
    "Fan out bounded batches with Send. Merge per-ad records before computing percentiles.",
  ],
  [
    "write_brief",
    "Brief",
    "FileText",
    "High requires 50 ads and 60% consistency. Medium requires 15 and 30%. Below either threshold use Low.",
  ],
];
const pretty = (v) => esc(JSON.stringify(v, null, 2));
export function builder({ active, selected, zoom, busy }) {
  const s = active?.state || {},
    p = s.search_plan,
    m = s.merged_analysis,
    trace = active?.node_trace || [];
  const node = nodes[selected];
  const event = trace.findLast((t) => t.node === node[0]);
  const status = event?.status || (s.brief ? "skipped" : "pending");
  const values = [
    {
      Role: s.role,
      Location: s.location,
      Seniority: s.seniority || "Any",
      "Work mode": s.work_mode || "Any",
      Currency: s.currency || m?.currency,
    },
    {
      Questions: Object.keys(s.clarifying_questions || {}).length,
      Route:
        s.clarifying_questions && Object.keys(s.clarifying_questions).length
          ? "Clarified"
          : "Direct",
    },
    {
      "Title variants": p?.title_variants.length,
      Location: p?.location,
      Window: p?.date_range_days + " days",
      Target: p?.target_postings,
    },
    {
      Approval: s.enable_plan_approval ? "Enabled" : "Disabled",
      Market: p?.country?.toUpperCase(),
    },
    {
      "Raw ads":
        s.raw_postings?.length ??
        s.search_history?.reduce((n, h) => n + h.received, 0),
      "Unique ads": m?.count ?? s.deduped_postings?.length,
      Source: s.mode === "demo" ? "Demo" : "Adzuna",
    },
    { Retries: (s.retry_count || 0) + "/2", Radius: p?.radius_km + " km" },
    {
      Batches: trace.filter((t) => t.node === "analyze_batch").length,
      "Batch size": s.batch_size,
      Analysed: m?.count,
    },
    {
      Insights: s.brief?.insights.length,
      Outlook: s.brief?.hiring_outlook.label,
    },
  ][selected];
  const detail = [
    { raw_request: s.raw_request, preferences: s.preferences, ...values },
    {
      questions: s.clarifying_questions,
      answers: s.clarifying_answers,
      assumptions: s.assumptions,
    },
    p,
    p,
    s.search_history,
    s.search_history,
    m,
    s.brief,
  ][selected];
  return `<div class="canvas">
<div class="toolbar"><b>Workflow canvas</b><div class="zoom"><button data-zoom="-" aria-label="Zoom out">${icon("Minus")}</button><button data-zoom="reset">${zoom}%</button><button data-zoom="+" aria-label="Zoom in">${icon("Plus")}</button><button data-zoom="fit">${icon("Scan")} Fit</button></div></div>
<div class="pan"><div class="graph" style="zoom:${zoom}%">
${nodes
  .map(([id, name, img], i) => {
    const t = trace.findLast((t) => t.node === id);
    const skipped = !t && !!s.brief;
    return `<button class="node n${i} ${skipped ? "skip" : ""} ${selected === i ? "selected" : ""} ${t?.status === "interrupted" || (busy && selected === i) ? "pulse" : ""}" data-node="${i}" aria-pressed="${selected === i}">
 ${t && t.status !== "interrupted" ? `<span class="done">${icon("Check")}</span>` : ""}
 ${icon(img)}<b>${name}</b>${i === 5 ? `<small>${s.retry_count || 0}/2</small>` : ""}
 ${i !== 7 ? '<span class="edge"></span>' : ""}</button>`;
  })
  .join("")}
</div></div>
<div class="canvasfoot"><span><i></i>${busy ? "Running" : active?.interrupt_payload ? "Paused" : s.brief ? "Completed" : "Ready"}</span>
<button data-tab="Runs">${icon("Activity")}${trace.length} events</button>
<span>${icon("RotateCw")} Retries ${s.retry_count || 0}/2</span></div>
</div>
<div class="inspector">
<div class="row"><b>${icon("PanelRight")}Node inspector</b><span class="tag">${busy ? "running" : status}</span></div>
<h4><span>${icon(node[2])}</span>${node[1]}</h4><code>${node[0]}</code>
<p>${node[3]}</p>
<dl>${Object.entries(values)
    .filter(([, v]) => v != null && !String(v).startsWith("undefined"))
    .map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`)
    .join("")}</dl>
<details><summary>Typed state</summary><pre>${pretty(detail || {})}</pre></details>
</div>${active?.interrupt_payload ? drawer(active.interrupt_payload) : ""}`;
}

function drawer(pause) {
  const p = pause.plan;
  const num = (key, title, min, max) =>
    `<label>${title}<input name="${key}" value="${p[key]}" required type="number" min="${min}" max="${max}"></label>`;
  return `<div class="pause"><form id="resume">
 <div class="row"><span class="eyebrow">Paused · ${p ? "02" : "01"}</span><button type="button" data-tab="Runs" aria-label="View runs">${icon("History")} Runs</button></div>
 <h3>${p ? "Review search plan" : "Clarify the request"}</h3>
 ${
   p
     ? `<label>Job titles, separated by commas<input required name="title_variants" value="${esc(p.title_variants.join(", "))}"></label>
 <div class="fields"><label>Location<input name="location" required maxlength="120" value="${esc(p.location)}"></label>
 <label>Country<select name="country">${["us", "in", "gb", "ca", "au", "fr", "de", "nl"].map((k) => `<option ${k === p.country ? "selected" : ""}>${k}</option>`).join("")}</select></label></div>
 <div class="fields">${num("date_range_days", "Days", 1, 180)}${num("target_postings", "Target ads", 1, 300)}${num("radius_km", "Radius (km)", 0, 200)}</div>`
     : Object.entries(pause.questions)
         .map(
           ([k, q]) =>
             `<label>${esc(q)}<input name="${k}" maxlength="200" placeholder="${k === "role" ? "Software Engineer" : "Austin, Texas"}"></label>`,
         )
         .join("")
 }
 <button class="btn primary">${icon("Play")}Resume Graph</button></form></div>`;
}
