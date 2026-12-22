"use strict";

/* The CV check: the base CV beside the tailored one. It only reads; nothing here changes a CV. */

let checks = null; // role id -> comparison and checker result; also "loading" or "failed"
let wholeCv = false;

const VERDICTS = {
  fail: { group: "Fix before using", sign: "✕", word: "Fail" },
  warn: { group: "Read the warnings first", sign: "!", word: "Pass" },
  pass: { group: "Passed", sign: "✓", word: "Pass" },
  none: { group: "Not checked", sign: "?", word: "No result" },
};
const howMany = (check, level) => check.findings.filter((f) => f.level === level).length;

function verdict(role) {
  const check = checks[role.id];
  if (!check || !check.result) return "none";
  return check.result === "fail" ? "fail" : check.findings.length ? "warn" : "pass";
}

function verdictNote(role) {
  const check = checks[role.id];
  return { fail: () => plural(howMany(check, "problem"), "problem"), warn: () => plural(howMany(check, "warning"), "warning"),
    pass: () => "No warnings", none: () => "No result" }[verdict(role)]();
}

const ready = () => checks !== null && typeof checks === "object";
const cvOrder = () => (ready() ? Object.keys(VERDICTS).flatMap((v) => visible(pool()).filter((r) => verdict(r) === v)) : visible(pool()));

function renderViews() {
  $("views").hidden = !data.cv_check;
  document.body.classList.toggle("checking", view !== "roles"); // these screens use the right column too
  document.title = `${{ roles: "Today", cvs: "CV check", runs: "Run history" }[view]} | Job Application Assistant`;
  const focused = document.activeElement.dataset.view;
  const waiting = ready() ? everyRole().filter((r) => r.cv === "ready" && ["fail", "warn"].includes(verdict(r))) : [];
  const badge = waiting.length ? [el("span", { class: `badge ${waiting.some((r) => verdict(r) === "fail") ? "fail" : "warn"}`, "aria-hidden": "true" }, String(waiting.length)),
    el("span", { class: "spoken" }, `, ${plural(waiting.length, "CV")} with warnings or problems`)] : [];
  $("views").replaceChildren(...[["roles", "Roles", []], ["cvs", "CV check", badge], ...(data.history ? [["runs", "History", []]] : [])].map(([name, label, extra]) =>
    el("button", { type: "button", "data-view": name, "aria-current": view === name ? "page" : "false", onclick: () => setView(name) }, label, ...extra)));
  if (focused) document.querySelector(`[data-view="${focused}"]`).focus({ preventScroll: true });
}

function setView(name, id) {
  view = name;
  if (id) selected = id;
  else if (!visible(pool()).some((r) => r.id === selected)) selected = ((name === "cvs" ? cvOrder() : visible(pool()))[0] || {}).id || null;
  if (name === "runs" && !Array.isArray(runDays)) loadDays();
  if (name === "cvs" && !ready() && checks !== "loading") loadChecks();
  render();
  for (const pane of ["read", "detail", "needs"]) $(pane).scrollTop = 0;
  if (document.body.classList.contains("reading")) window.scrollTo(0, 0);
  const heading = $("detail").querySelector("h2");
  if (id && heading) heading.focus({ preventScroll: true });
  else if (!id) document.querySelector(`[data-view="${name}"]`).focus({ preventScroll: true });
}

async function loadChecks() {
  checks = "loading";
  try {
    const res = await fetch("/api/checks");
    if (!res.ok) throw new Error();
    checks = await res.json();
  } catch {
    checks = "failed";
  }
  renderViews();
  if (view === "cvs") {
    renderList();
    renderDetail();
    return;
  }
  // On the Roles screen only the CV tile changes, so focus and scrolling stay where they are.
  const role = everyRole().find((r) => r.id === selected);
  const shown = document.querySelector("#detail .tile.cv");
  if (role && shown) shown.replaceWith(cvTile(role));
}

// What the checker said, on the role itself, so a warning is seen before the CV is used.
function cvAlert(role) {
  if (!data.cv_check || role.cv !== "ready") return [];
  if (!ready()) return [el("p", { class: "extra" }, checks === "failed" ? "The CV could not be checked" : "Checking…")];
  const v = verdict(role);
  if (v === "pass") return [el("p", { class: "extra" }, "Passed, no warnings")];
  if (v === "none") return [el("p", { class: "alert" }, el("span", { class: "seal none", "aria-hidden": "true" }, "?"), el("strong", {}, "Not checked"))];
  const level = v === "fail" ? "problem" : "warning";
  return [el("p", { class: "alert" }, el("span", { class: `seal ${v}`, "aria-hidden": "true" }, VERDICTS[v].sign), el("strong", {}, `${plural(howMany(checks[role.id], level), level)} to ${v === "fail" ? "fix" : "read"}`)),
    ...checks[role.id].findings.map((f) => el("p", { class: "alert-text" }, f.text))];
}

/* ---------- list ---------- */

function cvRow(role) {
  const v = verdict(role);
  return el("li", {}, el("button", { type: "button", class: "role cv-row", "data-id": role.id, "aria-current": String(role.id === selected), onclick: () => openRole(role.id) },
    el("span", { class: `seal ${v}`, "aria-hidden": "true" }, VERDICTS[v].sign),
    el("span", { class: "title" }, role.title),
    el("span", { class: "employer" }, role.employer),
    el("span", { class: v === "fail" ? "when soon" : "when" }, verdictNote(role))));
}

function renderCvList() {
  if (!ready()) {
    return $("lists").replaceChildren(el("p", { class: "note" }, checks === "failed" ? "The CV checks could not be loaded." : "Checking CVs…",
      ...(checks === "failed" ? [el("button", { type: "button", onclick: () => { loadChecks(); render(); } }, "Try again")] : [])));
  }
  const groups = Object.entries(VERDICTS).map(([v, { group: title }]) => [title, cvOrder().filter((r) => verdict(r) === v)]).filter(([, roles]) => roles.length);
  $("lists").replaceChildren(...(groups.length ? groups.map(([title, roles]) => el("section", { class: "group" }, el("h2", {}, title), el("ol", {}, ...roles.map(cvRow))))
    : [el("p", { class: "note" }, "No tailored CVs here.")]));
}

/* ---------- one CV ---------- */

function resultTile(role, check) {
  const v = verdict(role);
  const label = { fail: `${plural(howMany(check, "problem"), "problem")} to fix`, warn: `${plural(howMany(check, "warning"), "warning")} to read`,
    pass: "no warnings", none: "The checker gave no result" }[v];
  return el("section", { class: `tile match result ${v}` }, el("p", { class: "figure" }, VERDICTS[v].word),
    el("p", { class: "label" }, label, el("small", {}, `Checked at ${check.checked}`)));
}

function findingsTile(check) {
  const items = check.findings.map((f) => el("li", { class: f.level }, el("span", { class: `seal ${f.level === "problem" ? "fail" : "warn"}`, "aria-hidden": "true" }, f.level === "problem" ? "✕" : "!"),
    el("p", {}, el("span", { class: "spoken" }, f.level === "problem" ? "Problem: " : "Warning: "), f.text)));
  return tile("found", "What the checker found",
    items.length ? el("ul", {}, ...items) : el("p", { class: "clean" }, check.result ? "Nothing to fix and no warnings." : "The checker did not finish, so treat this CV as unchecked."),
    ...(check.base_changed ? [el("p", { class: "edited" }, `Your base CV was edited ${check.base_changed === data.date ? "today" : `on ${longDay(check.base_changed)}`}, after this CV was made. Some differences may come from that edit.`)] : []),
    el("p", { class: "extra" }, "It compares words, numbers, dates and job titles. It cannot tell if the new wording is fair, so read the changed lines yourself."));
}

const MARKS = { gone: "del", new: "ins", flag: "mark" };

function side(parts, name, other) {
  const cell = el("td", { "data-side": name });
  if (!parts) cell.append(el("span", { class: "nothing" }, other));
  else parts.forEach(([text, kind], i) => cell.append(i ? " " : "", MARKS[kind] ? el(MARKS[kind], {}, text) : text));
  return cell;
}

function compareTile(check) {
  const rows = check.rows;
  const changed = rows.filter((r) => !["same", "section"].includes(r.kind)).length;
  // A section heading is only worth showing if one of its lines is on screen.
  const shown = rows.filter((row, i) => {
    if (wholeCv || !["same", "section"].includes(row.kind)) return true;
    if (row.kind === "same") return false;
    const end = rows.findIndex((r, n) => n > i && r.kind === "section");
    return rows.slice(i + 1, end < 0 ? rows.length : end).some((r) => r.kind !== "same");
  });
  const missing = { added: "Not on the base CV", removed: "Left out", moved: "Moved to another place" };
  const body = shown.map((row) => (row.kind === "section"
    ? el("tr", { class: "section" }, el("th", { colspan: "2", scope: "colgroup" }, row.base[0][0]))
    : el("tr", { class: row.kind }, side(row.base, "Base", missing[row.kind]), side(row.new, "Tailored", missing[row.kind]))));
  const toggle = el("div", { class: "status span-choice", role: "group", "aria-label": "Lines to show" }, ...[[false, "Changes"], [true, "Whole CV"]].map(([whole, label]) =>
    el("button", { type: "button", "aria-pressed": String(whole === wholeCv), onclick: () => {
      wholeCv = whole;
      document.querySelector("#detail .compare").replaceWith(compareTile(check));
      document.querySelector('.span-choice [aria-pressed="true"]').focus({ preventScroll: true });
    } }, label)));
  const flagged = rows.some((r) => (r.new || []).some(([, kind]) => kind === "flag"));
  return el("section", { class: "tile compare" },
    el("div", { class: "compare-top" }, el("div", {}, el("h3", {}, "Line by line"),
      el("p", { class: "extra" }, changed ? `${plural(changed, "line")} changed, ${rows.filter((r) => r.kind === "same").length} the same` : "No lines changed")), toggle),
    ...(changed ? [el("p", { class: "legend" }, el("del", {}, "Taken out"), " ", el("ins", {}, "Put in"), ...(flagged ? [" ", el("mark", {}, "Named by the checker")] : []))] : []),
    ...(shown.length ? [el("table", {}, el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "Base CV"), el("th", { scope: "col" }, "Tailored CV"))), el("tbody", {}, ...body))] : []));
}

function renderCv() {
  const role = visible(pool()).find((r) => r.id === selected);
  const back = el("button", { type: "button", class: "back", onclick: () => history.back() }, "‹ All CVs");
  $("needs").replaceChildren();
  if (!role || !ready()) return $("detail").replaceChildren(back, el("p", { class: "note" }, !role ? "No tailored CV to show here." : checks === "failed" ? "The CV checks could not be loaded." : "Checking CVs…"));
  const check = checks[role.id];
  const who = el("section", { class: "tile who" },
    el("h2", { tabindex: "-1" }, role.title),
    el("p", { class: "employer" }, role.employer),
    el("p", { class: "origin" }, check ? `Compared with your base CV “${check.base_name}”` : "No check is available for this CV"),
    el("p", { class: "actions" }, newTab(`/cv?id=${encodeURIComponent(role.id)}`, "Open CV"),
      el("button", { type: "button", class: "action", onclick: () => setView("roles", role.id) }, "See the role")));
  $("detail").replaceChildren(back, who, ...(check ? [resultTile(role, check), findingsTile(check), compareTile(check)] : []));
}
