import { $, all, icon, money } from "./utils";
function route(n) {
  all("[data-route]").forEach((b, i) => b.classList.toggle("on", n === i));
  $("#example").textContent = n ? "Engineer, Texas" : "Data Analyst, Bangalore";
  $("#explanation").textContent = n
    ? "Pause 1 · Ask for a specialty and city before drafting a plan."
    : "Skip clarification. Pause 2 lets you review titles and geography.";
}
all("[data-route]").forEach((b, i) => (b.onclick = () => route(i)));
route(1);
function volume(high, idx) {
  all("[data-volume]").forEach((b, i) => b.classList.toggle("on", high === i));
  $(".flow").innerHTML = ["Plan", "Fetch & dedupe", "Batch Send", "Brief"]
    .map(
      (title, i) =>
        `<button class="${idx === i ? "on" : ""}">${icon(["ClipboardList", "Database", "Layers", "FileText"][i])}${title}</button>`,
    )
    .join("");
  all(".flow button").forEach((b, i) => (b.onclick = () => volume(high, i)));
  $("#step").textContent = [
    "Search for equivalent titles in a 30-day window.",
    high
      ? "240 relevant postings after removing duplicates."
      : "Retry 1/2 · Expand the radius and date window.",
    high
      ? "240 postings / 5 batches · Send 48 ads to each worker."
      : "Send the available ads to one worker after two retries.",
    high
      ? "Merge individual salaries and skills into one brief."
      : "Flag the small sample and lower confidence.",
  ][idx];
}
all("[data-volume]").forEach(
  (b, i) => (b.onclick = () => volume(i, i ? 2 : 1)),
);
volume(1, 2);
const chart = $("#chart"),
  keys = ["p10", "p25", "p50", "p75", "p90"];
export function showSignal(s) {
  const m = s.merged_analysis;
  const available = keys.every((key) => Number.isFinite(m.percentiles[key]));
  $("#caption").textContent = [
    s.role,
    s.location,
    m.count + " postings analysed",
    s.mode === "demo" ? "Synthetic demo" : "Adzuna",
    available
      ? "Annual pay"
      : "Pay withheld · " +
        m.paid +
        " of " +
        m.pay_required +
        " required comparable ads",
  ].join(" · ");
  chart.hidden = !available;
  if (!available) return;
  const vals = keys.map((k) => m.percentiles[k]),
    ys = vals.map((v) =>
      vals[0] === vals[4]
        ? 90
        : 165 - (140 * (v - vals[0])) / (vals[4] - vals[0]),
    );
  $("#chart path").setAttribute(
    "d",
    "M0 " +
      ys[0] +
      ys
        .slice(1)
        .map(
          (y, i) =>
            ` C${250 * i + 110} ${ys[i]} ${250 * i + 140} ${y} ${250 * i + 250} ${y}`,
        )
        .join(""),
  );
  let selected = 2;
  function draw(n) {
    selected = Math.max(0, Math.min(4, n));
    const marker = $(".marker");
    marker.style.left = selected * 25 + "%";
    marker.style.top = ys[selected] / 1.8 + "%";
    marker.className = "marker pos" + selected;
    $("output").textContent =
      (selected === 2 ? "Median" : keys[selected].toUpperCase()) +
      " · " +
      money(m, keys[selected]);
    chart.setAttribute("aria-valuenow", selected);
    chart.setAttribute("aria-valuetext", $("output").textContent);
  }
  const pointer = (e) => {
    const rect = chart.getBoundingClientRect();
    draw(Math.round((4 * (e.clientX - rect.left)) / rect.width));
  };
  chart.onpointerdown = (e) => {
    chart.setPointerCapture(e.pointerId);
    pointer(e);
  };
  chart.onpointermove = (e) => {
    if (e.pointerType === "mouse" || e.buttons) pointer(e);
  };
  chart.onkeydown = (e) => {
    const val = {
      ArrowLeft: selected - 1,
      ArrowRight: selected + 1,
      Home: 0,
      End: 4,
    }[e.key];
    if (val != null) {
      e.preventDefault();
      draw(val);
    }
  };
  draw(2);
}
