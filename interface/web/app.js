"use strict";

const CV_LINE = 60; // the bot makes a tailored CV from this score up
const $ = (id) => document.getElementById(id);
const narrow = window.matchMedia("(max-width: 899px)");
let data = null;
let source = "All";
let selected = null;
let view = "roles"; // or "cvs", the CV check in cv.js, or "runs", the run history in history.js
let listScroll = 0;
let toastTimer = 0;
const applications = new Map(); // role id -> how to apply, draft email and CV path, loaded when a role is opened

// Text always goes in as text, never as HTML: adverts are written by strangers.
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  node.append(...children);
  return node;
}

const parseDay = (iso) => new Date(iso + "T00:00:00");
const daysFromToday = (iso) => Math.round((parseDay(iso) - parseDay(data.date)) / 86400000);
const shortDay = (iso) => parseDay(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
const longDay = (iso) => parseDay(iso).toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const everyRole = () => [...data.today, ...data.earlier];
const pool = () => (view === "cvs" ? everyRole().filter((r) => r.cv === "ready") : everyRole());
const visible = (roles) => roles.filter((r) => source === "All" || cameFrom(r) === source);
const cameFrom = (r) => r.site || r.source;
const rowFor = (id) => document.querySelector(`.role[data-id="${CSS.escape(id)}"]`);

function closesIn(iso) {
  const days = daysFromToday(iso);
  if (days < 0) return "closed";
  return days === 0 ? "today" : days === 1 ? "tomorrow" : `in ${days} days`;
}

/* ---------- list ---------- */

function roleRow(role) {
  const classes = ["role"];
  if (role.match < CV_LINE) classes.push("info");
  if (role.status !== "New") classes.push("done");
  let end;
  if (role.status !== "New") end = el("span", { class: `mark ${role.status.toLowerCase()}` }, role.status);
  else if (!role.closes) end = el("span", { class: "when" }, "No closing date");
  else end = el("span", { class: daysFromToday(role.closes) <= 3 ? "when soon" : "when" }, `Closes ${shortDay(role.closes)}`);
  return el("li", {}, el("button", {
    type: "button",
    class: classes.join(" "),
    "data-id": role.id,
    "aria-current": String(role.id === selected),
    onclick: () => openRole(role.id),
  },
  el("span", { class: "score" }, String(role.match), el("small", {}, "%")),
  el("span", { class: "title" }, role.title),
  el("span", { class: "employer" }, role.employer), end));
}

function group(title, aside, roles) {
  if (!roles.length) return [];
  const heading = el("h2", {}, title);
  if (aside) heading.append(el("span", {}, ` ${aside}`));
  return [el("section", { class: "group" }, heading, el("ol", {}, ...roles.map(roleRow)))];
}

function renderList() {
  const names = ["All", ...[...new Set(everyRole().map(cameFrom))].sort((a, b) => a.localeCompare(b))];
  $("filters").hidden = view === "runs" || names.length < 3; // nothing to filter with one site
  if (view === "runs") return renderDays();
  $("filters").replaceChildren(...names.map((name) => {
    const count = name === "All" ? pool().length : pool().filter((r) => cameFrom(r) === name).length;
    return el("button", {
      type: "button", "data-source": name, "aria-pressed": String(name === source), onclick: () => pickSource(name),
    }, `${name} ${count}`);
  }));
  if (view === "cvs") return renderCvList();
  const today = visible(data.today);
  const lists = [
    ...group("New today", "", today.filter((r) => r.match >= CV_LINE)),
    ...group("New today, below 60%", "for information", today.filter((r) => r.match < CV_LINE)),
    ...group("Earlier, not reviewed yet", "", visible(data.earlier)),
  ];
  if (!today.length) lists.unshift(el("p", { class: "note" }, noNewRoles()));
  $("lists").replaceChildren(...lists);
}

function pickSource(name) {
  source = name;
  const roles = view === "cvs" ? cvOrder() : visible(everyRole());
  if (!roles.some((r) => r.id === selected)) selected = roles.length ? roles[0].id : null;
  render();
  document.querySelector(`[data-source="${CSS.escape(name)}"]`).focus();
}

/* ---------- detail ---------- */

const tile = (name, title, ...content) => el("section", { class: `tile ${name}` }, el("h3", {}, title), ...content);

// The sheet holds one text per role. Split it only where it names the gaps itself.
function reasonTile(why) {
  const at = why.search(/\bGaps?:\s/);
  if (at < 1) return tile("reason", "Why this score", el("p", {}, why));
  const gaps = why.slice(at).replace(/^Gaps?:\s*/, "");
  return tile("reason", "Why this score",
    el("p", {}, why.slice(0, at).trim()),
    el("p", { class: "gaps" }, el("strong", {}, "Gaps "), gaps.charAt(0).toUpperCase() + gaps.slice(1)));
}

const summaryTile = (role) => tile("summary", "About the job",
  role.summary ? el("p", {}, role.summary) : el("p", { class: "absent" }, "No summary was saved for this role."));

/* What the job asks for, point by point. A tick or a cross appears only where a real comparison was saved. */
function needRow(point) {
  const [kind, sign, spoken] = {
    met: ["met", "✓", "Matches: "],
    part: ["part", "", "Partly matches: "],
    gap: ["unmet", "✕", "Does not match: "],
    unknown: ["ask-you", "?", "Check this yourself: "],
  }[point.verdict] || ["plain", "", ""];
  const words = el("div", {}, el("p", { class: "ask" }, el("span", { class: "spoken" }, spoken), point.text));
  if (point.quote) words.append(el("p", { class: "proof" }, `“${point.quote}”`));
  if (point.note || point.verdict === "gap") words.append(el("p", { class: "proof" }, point.note || "Not shown on your CV"));
  return el("li", { class: kind }, el("span", { class: "sign", "aria-hidden": "true" }, sign), words);
}

function renderNeeds(role) {
  $("needs").hidden = !role;
  if (!role) return;
  const points = role.requirements || [];
  const having = (verdict) => points.filter((p) => p.verdict === verdict).length;
  const checked = points.filter((p) => p.verdict && p.verdict !== "info").length;
  const title = el("h3", {}, "What the job asks for");
  if (!points.length) {
    $("needs").replaceChildren(title, el("p", { class: "absent" }, "No requirements were saved for this role."));
    return;
  }
  const more = [having("part") ? `${having("part")} partly` : "", having("unknown") ? `${having("unknown")} to check yourself` : ""];
  const count = checked
    ? el("p", { class: "count" }, [`${having("met")} of ${checked} match your CV`, ...more.filter(Boolean)].join(", "))
    : el("p", { class: "absent" }, "Not checked against your CV yet.");
  const labels = [...new Set(points.map((p) => p.label))];
  $("needs").replaceChildren(title, count, ...labels.map((label) => el("section", {}, el("h4", {}, label),
    el("ul", {}, ...points.filter((p) => p.label === label).map(needRow)))));
}

function closesTile(role) {
  if (!role.closes) return tile("closes", "Closes", el("p", { class: "value" }, role.closes_note || "No date given"));
  const when = closesIn(role.closes);
  return tile("closes", "Closes",
    el("p", { class: daysFromToday(role.closes) <= 3 ? "value soon" : "value" }, when.charAt(0).toUpperCase() + when.slice(1)),
    el("p", { class: "extra" }, longDay(role.closes)));
}

function cvTile(role) {
  const [value, extra] = {
    ready: ["Ready", ""],
    none: ["Not made", "None listed in the sheet"],
    missing: ["File not found", "The sheet lists one"],
  }[role.cv];
  const actions = role.cv === "ready" ? [el("p", { class: "actions" }, newTab(`/cv?id=${encodeURIComponent(role.id)}`, "Open CV"),
    ...(data.cv_check ? [el("button", { type: "button", class: "action", onclick: () => setView("cvs", role.id) }, "Check CV")] : []))] : [];
  return tile("cv", "Tailored CV", el("p", { class: "value" }, value), ...(extra ? [el("p", { class: "extra" }, extra)] : []), ...cvAlert(role), ...actions);
}

/* ---------- applying: nothing here sends anything, it only opens and copies ---------- */

const newTab = (href, text) => el("a", { class: "action", href, target: "_blank", rel: "noopener noreferrer" }, text);
const copyButton = (label, what, text) => el("button", { type: "button", class: "action", onclick: () => copy(what, text) }, label);

async function copy(what, text) {
  try {
    await navigator.clipboard.writeText(text);
    toast(`${what} copied.`);
  } catch {
    toast("The browser did not allow copying. Select the text and copy it yourself.");
  }
}

// Web addresses inside the sheet's text become links; everything else stays text.
function withLinks(text) {
  return text.split(/(https?:\/\/[^\s)]+)/).map((part, i) => (i % 2 ? newTab(part, part) : part)).map((part) => {
    if (typeof part !== "string") part.className = "inline";
    return part;
  });
}

function applyTile(info) {
  const address = (info.apply.match(/[\w.+-]+@[\w-]+(\.[\w-]+)+/) || [])[0];
  const actions = [];
  if (info.link) actions.push(newTab(info.link, "Open advert"));
  if (address) actions.push(copyButton("Copy email address", "Email address", address));
  if (info.cv_path) actions.push(copyButton("Copy CV file location", "CV file location", info.cv_path));
  const lines = [info.apply ? el("p", { class: "how" }, ...withLinks(info.apply)) : el("p", { class: "absent" }, "The sheet does not say. Check the advert.")];
  if (info.link_text) lines.push(el("p", { class: "extra" }, "Found at: ", ...withLinks(info.link_text)));
  return tile("apply", "How to apply", ...lines, el("p", { class: "actions" }, ...actions));
}

function draftTile(info) {
  if (!info.letter) return tile("draft", "Draft email", el("p", { class: "absent" }, "No draft was made for this role."));
  const subject = info.subject ? [el("div", { class: "subject" }, el("p", {}, el("strong", {}, "Subject "), info.subject), copyButton("Copy subject", "Subject", info.subject))] : [];
  return tile("draft", "Draft email", el("p", { class: "extra" }, "Nothing is sent from here. Read it, copy it and send it yourself."), ...subject,
    el("section", { class: "letter" }, el("div", { class: "letter-top" }, el("h4", {}, "Email"), copyButton("Copy email", "Email", info.letter.trim())), el("p", {}, info.letter.trim())));
}

function applicationTiles(role) {
  const info = applications.get(role.id);
  if (info === "failed") {
    return [tile("apply", "How to apply", el("p", { class: "absent" }, "These details could not be loaded. "),
      el("p", { class: "actions" }, el("button", { type: "button", class: "action", onclick: () => { applications.delete(role.id); renderDetail(); } }, "Try again")))];
  }
  if (info && info !== "loading") return [applyTile(info), draftTile(info)];
  if (!info) loadApplication(role.id);
  return [tile("apply", "How to apply", el("p", { class: "absent" }, "Loading…"))];
}

async function loadApplication(id) {
  applications.set(id, "loading");
  try {
    const res = await fetch(`/api/role?id=${encodeURIComponent(id)}`);
    if (!res.ok) throw new Error();
    applications.set(id, await res.json());
  } catch {
    applications.set(id, "failed");
  }
  if (selected !== id || view !== "roles") return;
  // Only the last tiles change, so focus and scrolling stay where they are.
  const role = everyRole().find((r) => r.id === id);
  document.querySelectorAll("#detail .apply, #detail .draft").forEach((node) => node.remove());
  $("detail").append(...applicationTiles(role));
}

function renderDetail() {
  if (view === "cvs") return renderCv();
  if (view === "runs") return renderDay();
  const role = everyRole().find((r) => r.id === selected);
  renderNeeds(role);
  if (!role) {
    $("detail").replaceChildren(el("p", { class: "note" }, "No role to show here."));
    return;
  }
  const status = el("div", { class: "status", role: "group", "aria-label": "Status" }, ...data.statuses.map((name) =>
    el("button", { type: "button", "data-status": name, "aria-pressed": String(role.status === name), onclick: () => setStatus(role, name) }, name)));
  const found = role.found === data.date ? "today" : `on ${longDay(role.found)}`;
  $("detail").replaceChildren(
    el("button", { type: "button", class: "back", onclick: () => history.back() }, "‹ All roles"),
    el("section", { class: "tile who" },
      el("h2", { tabindex: "-1" }, role.title),
      el("p", { class: "employer" }, role.employer),
      el("p", { class: "origin" }, `From ${cameFrom(role)}, found ${found}`),
      status),
    el("section", { class: role.match < CV_LINE ? "tile match info" : "tile match" },
      el("p", { class: "figure" }, String(role.match), el("small", {}, "%")),
      el("p", { class: "label" }, "match with your CV")),
    summaryTile(role),
    reasonTile(role.why),
    closesTile(role),
    tile("place", "Location", el("p", { class: "value" }, role.location || "Not stated")),
    cvTile(role),
    ...applicationTiles(role));
}

function openRole(id) {
  selected = id;
  if (narrow.matches) {
    listScroll = window.scrollY;
    history.pushState({ reading: true }, "");
    document.body.classList.add("reading");
    window.scrollTo(0, 0);
  }
  render();
  for (const pane of ["read", "detail", "needs"]) $(pane).scrollTop = 0;
  if (narrow.matches) $("detail").querySelector("h2").focus();
  else rowFor(id).focus();
}

function closeRole() {
  document.body.classList.remove("reading");
  window.scrollTo(0, listScroll);
  const row = view === "runs" ? document.querySelector('.role[aria-current="true"]') : selected && rowFor(selected);
  if (row) row.focus({ preventScroll: true });
}

/* ---------- page ---------- */

function runTile(run) {
  const found = data.today.filter((r) => r.source === run.source).length;
  const [result, detail] = {
    ok: [plural(found, "role"), `Ran at ${run.time}`],
    empty: ["No new roles", `Ran at ${run.time}`],
    unconfirmed: ["Not confirmed", `Started at ${run.time}`],
    running: ["Still running", "At the last update"],
    waiting: ["Waiting for you", "Open the run in Claude"],
    failed: ["Did not finish", "Today"],
    missed: ["Did not run", "Today"],
    unchecked: ["Not checked yet", "Today"],
  }[run.state];
  const warn = ["unconfirmed", "waiting", "failed", "missed"].includes(run.state);
  return el("li", warn ? { class: "missed" } : {}, el("p", {}, run.source), el("p", { class: "result" }, result), el("p", {}, detail));
}

function updatedLine() {
  if (!data.updated) return "No data imported yet";
  const [day, time] = data.updated.split("T");
  return day === data.date ? `Data updated at ${time}` : `Data last updated ${shortDay(day)} at ${time}`;
}

const importedToday = () => Boolean(data.updated) && data.updated.startsWith(data.date);

function noNewRoles() {
  if (!data.updated) return "Your sheet has not been imported yet.";
  if (!importedToday()) return "Today's roles have not been imported yet.";
  return source === "All" ? "No new roles today." : `No new roles from ${source} today.`;
}

function renderNotes() {
  const n = data.notes.length;
  $("notes").hidden = !n;
  if (n) $("notes").replaceChildren(el("summary", {}, `${plural(n, "note")} from the last import`), el("ul", {}, ...data.notes.map((t) => el("li", {}, t))));
}

function render() {
  $("sample").hidden = !data.sample;
  $("heading").textContent = longDay(data.date);
  $("runs").replaceChildren(...data.runs.map(runTile));
  $("updated").textContent = updatedLine();
  renderNotes();
  renderViews();
  renderList();
  renderDetail();
  $("main").setAttribute("aria-busy", "false");
}

function toast(message) {
  $("toast").textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").textContent = ""; }, 5000);
}

async function setStatus(role, status) {
  if (role.status === status) return;
  try {
    const res = await fetch("/api/status", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: role.id, status }),
    });
    if (!res.ok) throw new Error();
  } catch {
    toast("Status not saved. Check that the assistant is still running, then try again.");
    return;
  }
  role.status = status; // the role stays in the list until the page is reloaded, so a mis-click is easy to undo
  render();
  if (selected === role.id) document.querySelector(`[data-status="${status}"]`).focus({ preventScroll: true });
}

async function load() {
  try {
    const res = await fetch("/api/today");
    if (!res.ok) throw new Error();
    data = await res.json();
  } catch {
    $("lists").replaceChildren(el("p", { class: "note" }, "The roles could not be loaded. Check that the assistant is still running.",
      el("button", { type: "button", onclick: load }, "Try again")));
    return;
  }
  selected = everyRole().length ? everyRole()[0].id : null;
  render();
  if (data.cv_check) loadChecks();
}

// Up and down arrows move through the list on a computer.
$("lists").addEventListener("keydown", (e) => {
  if (narrow.matches || !["ArrowDown", "ArrowUp"].includes(e.key) || !e.target.closest(".role")) return;
  const rows = [...document.querySelectorAll(".role")];
  const next = rows[rows.indexOf(e.target.closest(".role")) + (e.key === "ArrowDown" ? 1 : -1)];
  e.preventDefault();
  if (next) next.click();
});
window.addEventListener("popstate", closeRole);
// Coming back to an open tab: pick up a new day or a new import, and otherwise leave the page alone.
document.addEventListener("visibilitychange", async () => {
  if (document.hidden || !data || document.body.classList.contains("reading")) return;
  try {
    const fresh = await (await fetch("/api/today")).json();
    if (fresh.date && (fresh.date !== data.date || fresh.updated !== data.updated)) {
      data = fresh;
      applications.clear();
      checks = null;
      runDays = null;
      if (!everyRole().some((r) => r.id === selected)) selected = everyRole().length ? everyRole()[0].id : null;
      render();
      if (data.cv_check) loadChecks();
    }
  } catch { /* the assistant is stopped; the next action will say so */ }
});
narrow.addEventListener("change", () => {
  if (narrow.matches) return;
  document.body.classList.remove("reading");
});

window.addEventListener("load", load); // once cv.js is there too
