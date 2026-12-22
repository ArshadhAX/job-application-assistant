"use strict";

/* Run history: what each morning's runs did. A number that was never saved says so; it is never worked out by guessing. */

let runDays = null; // newest first; also "loading" or "failed"
let day = null;

const RUN_WORDS = {
  ok: ["pass", "✓", "Finished"], empty: ["pass", "✓", "Finished"], failed: ["fail", "✕", "Did not finish"],
  missed: ["fail", "✕", "Did not run"], none: ["none", "?", "Run not recorded"], unchecked: ["none", "?", "Run not recorded"],
  running: ["warn", "!", "Still running when checked"], waiting: ["warn", "!", "Waiting for you when checked"], unconfirmed: ["warn", "!", "Result not confirmed"],
};
const total = (runs, key) => runs.reduce((sum, r) => sum + (r[key] || 0), 0);
const broken = (d) => d.runs.filter((r) => ["failed", "missed"].includes(r.state));
const unrecorded = (d) => d.runs.every((r) => ["none", "unchecked"].includes(r.state));
const unsure = (d) => d.runs.filter((r) => !["ok", "empty", "failed", "missed"].includes(r.state));
const dayName = (iso) => ({ 0: "Today", "-1": "Yesterday" }[daysFromToday(iso)] || parseDay(iso).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }));

async function loadDays() {
  if (runDays === "loading") return;
  runDays = "loading";
  try {
    const res = await fetch("/api/history");
    if (!res.ok) throw new Error();
    runDays = (await res.json()).days;
    if (!runDays.some((d) => d.date === day)) day = runDays.length ? runDays[0].date : null;
  } catch {
    runDays = "failed";
  }
  if (view === "runs") {
    renderList();
    renderDetail();
  }
}

/* ---------- list of days ---------- */

function dayRow(d) {
  const state = broken(d).length ? "failed" : unrecorded(d) ? "none" : unsure(d).length ? "unconfirmed" : "ok";
  const [seal, sign, spoken] = RUN_WORDS[state];
  return el("li", {}, el("button", { type: "button", class: "role cv-row", "data-day": d.date, "aria-current": String(d.date === day), onclick: () => openDay(d.date) },
    el("span", { class: `seal ${seal}`, "aria-hidden": "true" }, sign),
    el("span", { class: "title" }, dayName(d.date), el("span", { class: "spoken" }, `, ${spoken}`)),
    el("span", { class: "employer" }, `${plural(total(d.runs, "added"), "role")} added`),
    el("span", { class: "when" }, plural(total(d.runs, "cvs"), "CV"))));
}

function renderDays() {
  if (runDays === null) loadDays();
  if (!Array.isArray(runDays)) {
    return $("lists").replaceChildren(el("p", { class: "note" }, runDays === "failed" ? "The run history could not be loaded." : "Loading run history…",
      ...(runDays === "failed" ? [el("button", { type: "button", onclick: () => { loadDays(); render(); } }, "Try again")] : [])));
  }
  $("lists").replaceChildren(runDays.length ? el("section", { class: "group" }, el("h2", {}, `Last ${plural(runDays.length, "day")}`), el("ol", {}, ...runDays.map(dayRow)))
    : el("p", { class: "note" }, "No runs to show yet."));
}

function openDay(iso) {
  day = iso;
  if (narrow.matches) {
    listScroll = window.scrollY;
    history.pushState({ reading: true }, "");
    document.body.classList.add("reading");
    window.scrollTo(0, 0);
  }
  render();
  for (const pane of ["read", "detail"]) $(pane).scrollTop = 0;
  (narrow.matches ? $("detail").querySelector("h2") : document.querySelector(`[data-day="${iso}"]`)).focus();
}

/* ---------- one day ---------- */

const figure = (label, value) => el("div", {}, el("dt", {}, label), el("dd", value === null ? { class: "unknown" } : {}, value === null ? "Not recorded" : String(value)));

function sourceTile(run, _, runs) {
  const [seal, sign, words] = RUN_WORDS[run.state];
  const when = run.time ? `, ran at ${run.time}` : ""; // the saved time is when the posts were fetched, not when the run ended
  return tile(["", "run alone", "run pair"][runs.length] || "run", run.source,
    el("p", { class: "alert" }, el("span", { class: `seal ${seal}`, "aria-hidden": "true" }, sign), el("strong", {}, words + when)),
    el("dl", { class: "numbers" }, figure("New posts found", run.found), figure("Left out", run.left), figure("Added to your sheet", run.added), figure("CVs made", run.cvs)));
}

function dayLine(d) {
  const bad = broken(d);
  if (unrecorded(d)) return d.date === data.date && !importedToday() ? "Today's run has not been checked yet." : "The run itself was not recorded on this day";
  if (bad.length) return `${bad.map((r) => r.source).join(" and ")} did not finish`;
  if (unsure(d).length) return `Not confirmed: ${unsure(d).map((r) => r.source).join(" and ")}`;
  return d.runs.length === 1 ? "The run finished" : (d.runs.length === 2 ? "Both runs finished" : `All ${d.runs.length} runs finished`);
}

function periodTile() {
  const all = runDays.flatMap((d) => d.runs);
  const known = runDays.filter((d) => d.runs.some((r) => r.found !== null));
  const item = (value, label, note) => el("li", {}, el("p", { class: "sum" }, String(value)), el("p", {}, label), ...(note ? [el("p", { class: "extra" }, note)] : []));
  return tile("period", `Last ${plural(runDays.length, "day")} together`, el("ul", {},
    item(known.length ? total(all, "found") : "Not recorded", "new posts found", known.length < runDays.length ? `Recorded on ${known.length} of ${runDays.length} days` : ""),
    item(total(all, "added"), "roles added"), item(total(all, "cvs"), "CVs made"),
    item(runDays.flatMap(broken).length, "runs not finished", known.length < runDays.length ? "On the recorded days" : "")));
}

const meaning = (term, text) => el("div", {}, el("dt", {}, term), el("dd", {}, text));
const meaningTile = () => tile("meaning", "What the numbers mean", el("dl", {},
  meaning("New posts found", "Posts the run had not seen before."),
  meaning("Left out", "New posts that were not added: they scored below 50%, were repeats, or did not fit your rules."),
  meaning("Added to your sheet", "Roles that scored 50% or more."),
  meaning("CVs made", "Tailored CVs made for the best of those roles."),
  meaning("Not recorded", "The number was not saved, or a run was missed, so it is not guessed.")));

function renderDay() {
  const back = el("button", { type: "button", class: "back", onclick: () => window.history.back() }, "‹ All days");
  $("needs").replaceChildren();
  const d = Array.isArray(runDays) && runDays.find((x) => x.date === day);
  if (!d) return $("detail").replaceChildren(back, el("p", { class: "note" }, runDays === "failed" ? "The run history could not be loaded." : Array.isArray(runDays) ? "No day to show here." : "Loading run history…"));
  const added = total(d.runs, "added");
  $("detail").replaceChildren(back,
    el("section", { class: "tile who" }, el("h2", { tabindex: "-1" }, longDay(d.date)), el("p", { class: broken(d).length ? "employer trouble" : "employer" }, dayLine(d))),
    el("section", { class: added ? "tile match" : "tile match info" }, el("p", { class: "figure" }, String(added)),
      el("p", { class: "label" }, `${added === 1 ? "role" : "roles"} added, ${plural(total(d.runs, "cvs"), "CV")} made`)),
    ...d.runs.map(sourceTile), periodTile(), meaningTile());
}
