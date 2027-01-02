// Private triage page. Reads queue.json from the private repo and submits choices as a new file
// in decisions/. Everything not yet submitted is kept in this browser.
//
// Going past a paper reviews it: scrolling it off the top of the list, Next in card view, or
// "Mark as read" for a single paper.
// A reviewed paper without a category or star is skipped. "Later" keeps it in the queue.
import { API, DATA_REPO } from "../config.js";
import { absUrl, boardPicker, el, math, pdfUrl, shortAuthors } from "../common.js";

const main = document.getElementById("main");
const bar = document.getElementById("bar");
const dialog = document.getElementById("dialog");
const PAGE = 100;
const DAY = 24 * 3600 * 1000;
const CATEGORY_ORDER = ["astro-ph.GA", "astro-ph.SR", "astro-ph.HE", "astro-ph.IM", "astro-ph.CO", "astro-ph.EP"];

const saved = {
  get(key, fallback) {
    try { return JSON.parse(localStorage.getItem(`triage-${key}`)) ?? fallback; } catch { return fallback; }
  },
  set(key, value) { localStorage.setItem(`triage-${key}`, JSON.stringify(value)); },
};

let boards = [];
let queue = [];
let draft = saved.get("draft", {});            // id -> {boards, star, later}; only papers you touched
let seen = new Set(saved.get("seen", []));     // ids you have gone past
let view = saved.get("view", "list");
let openAbstracts = saved.get("abstracts", false);
let filter = "all";
let loadedAt = 0;                              // when the queue was last fetched; 0 if not shown
let reviewScroll = null;                       // called on scrolling down, in list view

// A restored scroll position would look like you had scrolled past everything above it
history.scrollRestoration = "manual";

// ---- GitHub -------------------------------------------------------------------------------

async function github(path, options = {}) {
  let res;
  try {
    res = await fetch(`${API}/repos/${DATA_REPO}/contents/${path}`, {
      cache: "no-store", ...options,
      headers: {
        Authorization: `Bearer ${saved.get("token", "")}`,
        Accept: "application/vnd.github.raw+json",
        "X-GitHub-Api-Version": "2022-11-28",
      },
    });
  } catch {
    throw new Error("No connection to GitHub. Your choices are saved on this device.");
  }
  if (res.ok) return res;
  const err = new Error({
    401: "GitHub did not accept the token. It may have expired.",
    403: "The token is not allowed to do this. It needs read and write access to Contents.",
    404: "Not found. Either the token has no access to the data repo, or the nightly job has not run yet.",
  }[res.status] ?? `GitHub answered with error ${res.status}. Try again in a minute.`);
  err.status = res.status;
  throw err;
}

function base64(text) {
  let bytes = "";
  for (const b of new TextEncoder().encode(text)) bytes += String.fromCharCode(b);
  return btoa(bytes);
}

function send(decisions, extra = {}, message = `Triage: ${decisions.length} papers`) {
  const submitted = new Date().toISOString().replace(/\.\d+Z$/, "Z");
  const name = `${submitted.replaceAll(":", "")}-${crypto.randomUUID().slice(0, 8)}.json`;
  return github(`decisions/${name}`, {
    method: "PUT",
    body: JSON.stringify({
      message,
      content: base64(JSON.stringify({ submitted, decisions, ...extra }, null, 1)),
    }),
  });
}

// ---- Choices ------------------------------------------------------------------------------

const preselected = (p) => (p.suggested ?? []).filter((s) => s.select).map((s) => s.board);
const choice = (p) => draft[p.id] ?? { boards: preselected(p), star: false, later: false };

// What Submit would do with this paper: "save", "skip", "later" (keep) or "unseen" (keep)
function status(p) {
  const c = choice(p);
  if (c.later) return "later";
  const picked = c.boards.length > 0 || c.star;
  if (picked && (draft[p.id] || seen.has(p.id))) return "save";
  return seen.has(p.id) ? "skip" : "unseen";
}

function change(p, edit) {
  const d = structuredClone(choice(p));
  edit(d);
  draft[p.id] = d;
  saved.set("draft", draft);
}

function setSeen(papers, on) {
  papers.forEach((p) => (on ? seen.add(p.id) : seen.delete(p.id)));
  saved.set("seen", [...seen]);
}

// Papers already reviewed stay on top, so the "reviewed up to here" line has one clear place
function order(a, b) {
  const rank = (p) => [
    seen.has(p.id) ? 0 : 1, p.type === "citation" ? 0 : 1, -(p.relevance ?? 0), preselected(p).length ? 0 : 1, p.cites?.length ? 0 : 1,
    (CATEGORY_ORDER.indexOf(p.primary) + 99) % 99, p.type === "cross" ? 1 : 0,
  ];
  const x = rank(a), y = rank(b);
  for (let i = 0; i < x.length; i++) if (x[i] !== y[i]) return x[i] - y[i];
  return a.id < b.id ? 1 : -1;
}

const FILTERS = {
  all: ["All", () => true],
  open: ["Not reviewed", (p) => status(p) === "unseen"],
  save: ["To save", (p) => status(p) === "save"],
  cites: ["Cites me", (p) => p.cites?.length],
};

// ---- One paper ----------------------------------------------------------------------------

// Returns the element, with a refresh() method that redraws its state
function paperView(p, { card = false, onLater, onRead, onStartHere } = {}) {
  const node = el("article", { class: "paper" });
  const hints = (p.suggested ?? []).map((s) => s.board);
  const update = (edit) => { change(p, edit); node.refresh(); drawBar(); };
  const picker = boardPicker({
    boards, hints, title: "Categories", get: () => choice(p).boards,
    empty: hints.length ? `Add categories (suggested: ${hints.join(", ")})` : "Add categories",
    toggle: (b) => update((d) => {
      d.boards = d.boards.includes(b) ? d.boards.filter((x) => x !== b) : [...d.boards, b];
      d.later = false;
    }),
  });
  const star = el("button", {
    class: "star", onclick: () => update((d) => { d.star = !d.star; d.later = false; }),
  }, "★ Journal club");
  const later = el("button", {
    class: "later",
    onclick: () => {
      update((d) => { d.later = !d.later; if (d.later) { d.boards = []; d.star = false; } });
      if (choice(p).later) onLater?.();
    },
  }, "Later");
  // In card view, Next already does this
  const read = onRead && el("button", {
    class: "read",
    onclick: () => {
      const on = choice(p).later || !seen.has(p.id);
      if (choice(p).later) change(p, (d) => { d.later = false; });
      onRead(on);
    },
  }, "Mark as read");
  const startHere = onStartHere && el("button", { class: "plain", onclick: onStartHere }, "Start from here");

  node.refresh = () => {
    const c = choice(p);
    picker.refresh();
    star.setAttribute("aria-pressed", String(c.star));
    later.setAttribute("aria-pressed", String(c.later));
    read?.setAttribute("aria-pressed", String(seen.has(p.id) && !c.later));
    node.classList.toggle("skipped", status(p) === "skip");
    // Hidden without changing the layout, so text does not jump while you scroll
    if (startHere) startHere.style.visibility = seen.has(p.id) ? "visible" : "hidden";
  };

  const abstract = el("p");
  const fill = () => { if (!abstract.textContent) { abstract.textContent = p.abstract; math(abstract); } };
  if (card || openAbstracts) fill();
  node.append(
    math(el("h2", {}, el("a", { href: absUrl(p.id), target: "_blank", rel: "noopener" }, p.title))),
    el("p", { class: "small muted" }, shortAuthors(p.authors, card ? 12 : 6)),
    el("p", { class: "small muted" }, `${p.primary}${p.type === "cross" ? " (cross-list)" : ""} · ${p.id} · `,
      el("a", { href: pdfUrl(p.id), target: "_blank", rel: "noopener" }, "PDF"), startHere),
    p.type === "citation" ? el("p", { class: "small muted" }, "Monthly citation check: ",
      p.skipped_before ? `you skipped this on ${p.skipped_before.slice(0, 10)}` : "not in your list before") : "",
    ...(p.cites?.length ? [el("p", { class: "cites" }, "Cites your papers: ",
      p.cites.map((c, i) => [i ? ", " : "", el("a", {
        href: `https://ui.adsabs.harvard.edu/abs/${encodeURIComponent(c.bibcode)}`,
        target: "_blank", rel: "noopener", title: c.title,
      }, c.label)]).flat())] : []),
    card ? abstract : el("details", { open: openAbstracts, ontoggle: fill }, el("summary", {}, "Abstract"), abstract),
    el("div", { class: "row" }, picker, read, later, star));
  node.refresh();
  return node;
}

// ---- Page ---------------------------------------------------------------------------------

function count() {
  const by = { save: [], skip: [], later: [], unseen: [] };
  queue.forEach((p) => by[status(p)].push(p));
  return by;
}

function drawBar() {
  if (view === "saved") return drawEditBar();
  const by = count();
  bar.hidden = !queue.length;
  bar.replaceChildren(el("div", { class: "wrap" },
    el("span", { class: "count small" }, `${by.save.length} to save · ${by.skip.length} to skip · `
      + `${by.later.length ? `${by.later.length} later · ` : ""}${by.unseen.length} left`),
    el("button", { class: "primary", onclick: submitClicked }, "Submit")));
}

function draw({ resume = false } = {}) {
  const press = (on) => ({ class: "chip", "aria-pressed": String(on) });
  const setView = (v) => { view = v; saved.set("view", v); draw(); };
  reviewScroll = null;
  main.replaceChildren(
    el("div", { class: "row" },
      el("button", { ...press(view === "list"), onclick: () => setView("list") }, "List"),
      el("button", { ...press(view === "cards"), onclick: () => setView("cards") }, "Cards"),
      el("button", { ...press(view === "saved"), onclick: () => setView("saved") }, "Saved"),
      view === "list" && el("button", {
        ...press(openAbstracts),
        onclick: () => { openAbstracts = !openAbstracts; saved.set("abstracts", openAbstracts); draw({ resume: true }); },
      }, "Open abstracts"),
      el("button", { class: "chip", onclick: refreshQueue }, "Refresh"),
      el("button", { class: "chip", onclick: showSkipped }, "Recently skipped"),
      el("button", { class: "chip", onclick: showCitations }, "New citations"),
      el("button", { class: "chip", onclick: signOut }, "Sign out")),
    view === "saved" ? "" : el("div", { class: "row" }, Object.entries(FILTERS).map(([key, [label]]) =>
      el("button", { ...press(filter === key), onclick: () => { filter = key; draw(); } }, label))));
  scrollTo(0, 0);
  if (view === "saved") { drawSaved(); drawBar(); return; }
  const list = queue.filter(FILTERS[filter][1]);
  if (!list.length) {
    main.append(el("p", {}, queue.length ? "No papers match this filter."
      : "Nothing to review. New papers arrive overnight, Sunday to Thursday."));
  } else if (view === "cards") {
    drawCards(list);
  } else {
    drawList(list, resume);
  }
  drawBar();
}

function drawList(list, resume) {
  const nodes = [];
  const line = el("p", { class: "line small" }, "Reviewed up to here");
  const box = el("div", {}, line);
  const more = el("button", { onclick: () => grow() }, "Show more");
  main.append(box, more);

  const firstUnseen = () => {
    const i = list.findIndex((p) => !seen.has(p.id));
    return i < 0 ? list.length : i;
  };
  const moveLine = () => {
    const i = firstUnseen();
    line.style.visibility = i ? "visible" : "hidden";
    box.insertBefore(line, nodes[i] ?? null);
  };
  const grow = (to = nodes.length + PAGE) => {
    while (nodes.length < Math.min(to, list.length)) {
      const i = nodes.length;
      const node = paperView(list[i], {
        onRead: (on) => review([list[i]], on),
        onStartHere: () => review(list.slice(i), false),
      });
      nodes.push(node);
      box.append(node);
    }
    more.hidden = nodes.length >= list.length;
    moveLine();
  };
  const review = (papers, on) => {
    setSeen(papers, on);
    nodes.forEach((n) => n.refresh());
    moveLine();
    drawBar();
  };
  grow(Math.max(PAGE, firstUnseen() + 20));

  reviewScroll = () => {
    const passed = [];
    const atEnd = more.hidden && innerHeight + scrollY >= document.documentElement.scrollHeight - 4;
    for (let i = firstUnseen(); i < nodes.length; i++) {
      // The last papers can never leave the top, so reaching the end counts for them
      if (!atEnd && nodes[i].getBoundingClientRect().bottom > 0) break;
      if (!seen.has(list[i].id)) passed.push(list[i]);
    }
    if (passed.length) review(passed, true);
  };
  if (resume && firstUnseen()) line.scrollIntoView({ block: "start" });
}

let lastY = 0;
addEventListener("scroll", () => {
  const down = scrollY > lastY;
  lastY = scrollY;
  if (down && !document.querySelector("dialog[open]")) reviewScroll?.();
}, { passive: true });

function drawCards(list) {
  const box = el("div");
  main.append(box);
  let position = list.findIndex((p) => !seen.has(p.id));
  if (position < 0) position = list.length;
  const go = (step) => {
    if (step > 0 && position < list.length) setSeen([list[position]], true);
    position = Math.min(Math.max(position + step, 0), list.length);
    show();
    drawBar();
    scrollTo(0, 0);
  };
  const show = () => {
    const end = position >= list.length;
    box.replaceChildren(
      el("div", { class: "row" },
        el("button", { disabled: position === 0, onclick: () => go(-1) }, "← Back"),
        el("span", { class: "muted" }, end ? "Done" : `${position + 1} of ${list.length}`),
        el("button", { disabled: end, onclick: () => go(1) }, "Next →")),
      end ? el("p", {}, "That was the last one. Press Submit when you are ready.")
        : paperView(list[position], { card: true, onLater: () => go(1) }));
  };
  let from = null;
  box.addEventListener("touchstart", (e) => {
    from = e.touches.length === 1 ? [e.touches[0].clientX, e.touches[0].clientY] : null;
  }, { passive: true });
  box.addEventListener("touchend", (e) => {
    if (!from) return;
    const dx = e.changedTouches[0].clientX - from[0], dy = e.changedTouches[0].clientY - from[1];
    from = null;
    if (Math.abs(dx) > 80 && Math.abs(dx) > 2.5 * Math.abs(dy)) go(dx < 0 ? 1 : -1);
  }, { passive: true });
  show();
}

// ---- Saved papers -------------------------------------------------------------------------
// The list comes from the public site, which trails the private repo by a few minutes, so
// changes sent from here are remembered for a while and shown on top of it.

let edits = saved.get("edits", {});            // id -> {boards, star}, not sent yet
let savedPapers = [];

const sentEdits = () => Object.fromEntries(Object.entries(saved.get("sent-edits", {}))
  .filter(([, e]) => Date.now() - e.at < 30 * 60 * 1000));

function drawEditBar() {
  const n = Object.keys(edits).length;
  bar.hidden = !n;
  const error = el("span", { class: "count small", role: "alert" }, `${n} change${n === 1 ? "" : "s"} not saved yet`);
  const save = el("button", {
    class: "primary",
    onclick: async () => {
      save.disabled = true;
      const sending = edits;
      try {
        await send(Object.entries(sending).map(([id, e]) => ({ id, edit: true, ...e })));
      } catch (err) {
        error.textContent = err.message;
        save.disabled = false;
        return;
      }
      const at = Date.now();
      saved.set("sent-edits", { ...sentEdits(),
        ...Object.fromEntries(Object.entries(sending).map(([id, e]) => [id, { ...e, at }])) });
      for (const p of savedPapers) if (sending[p.id]) Object.assign(p, sending[p.id]);
      // Anything changed while sending stays for the next save
      edits = Object.fromEntries(Object.entries(edits).filter(([id, e]) => sending[id] !== e));
      saved.set("edits", edits);
      drawEditBar();
    },
  }, "Save changes");
  bar.replaceChildren(el("div", { class: "wrap" }, error, save));
}

async function drawSaved() {
  const box = el("div", {}, el("p", { class: "muted" }, "Loading…"));
  main.append(box);
  let papers;
  try {
    const res = await fetch("../data/all.json", { cache: "no-cache" });
    if (!res.ok) throw new Error();
    papers = await res.json();
  } catch {
    box.replaceChildren(el("p", { class: "error" }, "Could not load the saved papers. Reload the page to try again."));
    return;
  }
  const sent = sentEdits();
  papers.forEach((p) => { if (sent[p.id]) Object.assign(p, { boards: sent[p.id].boards, star: sent[p.id].star }); });
  savedPapers = papers;
  let words = [], only = [], starred = false, shown = 50;
  const list = el("div");
  const count = el("p", { class: "small muted", role: "status" });
  const now = (p) => edits[p.id] ?? { boards: p.boards, star: p.star };

  const savedView = (p) => {
    const node = el("article", { class: "paper" });
    const update = (edit) => {
      const e = structuredClone(now(p));
      edit(e);
      const same = e.star === p.star && [...e.boards].sort().join("|") === [...p.boards].sort().join("|");
      const { [p.id]: _, ...others } = edits;
      edits = same ? others : { ...others, [p.id]: e };
      saved.set("edits", edits);
      refresh();
      drawEditBar();
    };
    const picker = boardPicker({
      boards, title: "Categories", empty: "No categories", get: () => now(p).boards,
      toggle: (b) => update((e) => { e.boards = e.boards.includes(b) ? e.boards.filter((x) => x !== b) : [...e.boards, b]; }),
    });
    const star = el("button", { class: "star", onclick: () => update((e) => { e.star = !e.star; }) }, "★ Journal club");
    const remove = el("button", {
      class: "later",
      onclick: () => update((e) => {
        const gone = !e.boards.length && !e.star;
        Object.assign(e, gone ? { boards: p.boards, star: p.star } : { boards: [], star: false });
      }),
    }, "Remove");
    const refresh = () => {
      const e = now(p), gone = !e.boards.length && !e.star;
      picker.refresh();
      star.setAttribute("aria-pressed", String(e.star));
      remove.setAttribute("aria-pressed", String(gone));
      node.classList.toggle("skipped", gone);
    };
    node.append(
      math(el("h2", {}, el("a", { href: absUrl(p.id), target: "_blank", rel: "noopener" }, p.title))),
      el("p", { class: "small muted" }, shortAuthors(p.authors, 4)),
      el("p", { class: "small muted" }, `${p.id} · added ${p.added.slice(0, 10)}`),
      el("div", { class: "row" }, picker, star, remove));
    refresh();
    return node;
  };
  const show = () => {
    const hits = papers.filter((p) => (!starred || now(p).star)
      && (!only.length || now(p).boards.some((b) => only.includes(b)))
      && words.every((w) => `${p.title} ${p.authors} ${p.id}`.toLowerCase().includes(w)));
    count.textContent = `${hits.length} papers, newest first`;
    list.replaceChildren(...hits.slice(0, shown).map(savedView));
    if (hits.length > shown) list.append(el("button", { onclick: () => { shown += 50; show(); } }, "Show more"));
  };
  const onlyStars = el("button", {
    class: "chip", "aria-pressed": "false",
    onclick: () => { starred = !starred; onlyStars.setAttribute("aria-pressed", String(starred)); shown = 50; show(); },
  }, "Starred only");
  box.replaceChildren(
    el("p", { class: "small muted" }, "Papers you just submitted appear here after a few minutes."),
    el("input", {
      type: "search", placeholder: "Search titles and authors", "aria-label": "Search saved papers",
      oninput: (e) => { words = e.target.value.toLowerCase().split(/\s+/).filter(Boolean); shown = 50; show(); },
    }),
    el("div", { class: "row" }, boardPicker({
      boards, title: "Show categories", empty: "All categories", get: () => only,
      toggle: (b) => { only = only.includes(b) ? only.filter((x) => x !== b) : [...only, b]; shown = 50; show(); },
    }), onlyStars),
    count, list);
  show();
}

// ---- Submit -------------------------------------------------------------------------------

async function submitClicked(e) {
  e.currentTarget.disabled = true;
  await sync();                          // another device may have submitted meanwhile
  drawBar();
  askSubmit();
}

function askSubmit() {
  const by = count();
  const error = el("p", { class: "error", role: "alert" });
  const suggestedLeft = by.unseen.filter((p) => preselected(p).length).length;
  const run = async (finish) => {
    const decisions = [
      ...by.save.map((p) => ({ id: p.id, boards: choice(p).boards, star: choice(p).star })),
      ...[...by.skip, ...(finish ? by.unseen : [])].map((p) => ({ id: p.id, boards: [], star: false })),
    ];
    buttons.forEach((b) => { b.disabled = true; });
    error.textContent = "";
    try {
      await send(decisions);
    } catch (err) {
      error.textContent = err.message;
      buttons.forEach((b) => { b.disabled = b === submit && nothing; });
      return;
    }
    forget(decisions.map((d) => d.id), by.later.map((p) => p.id));
    dialog.close();
    draw();
    main.prepend(el("p", { role: "status" },
      `Submitted: ${by.save.length} saved, ${decisions.length - by.save.length} skipped. The website updates in a few minutes.`));
  };
  const nothing = !by.save.length && !by.skip.length;
  const submit = el("button", { class: "primary", disabled: nothing, onclick: () => run(false) }, "Submit");
  const finish = by.unseen.length > 0 && el("button", { onclick: () => run(true) }, "Finish: skip the rest too");
  const buttons = [submit, finish].filter(Boolean);
  dialog.replaceChildren(
    el("h2", {}, "Submit"),
    el("ul", {},
      el("li", {}, `Save ${by.save.length}`),
      el("li", {}, `Skip ${by.skip.length} you went past`),
      by.later.length > 0 && el("li", {}, `Keep ${by.later.length} marked Later`),
      by.unseen.length > 0 && el("li", {}, `Keep ${by.unseen.length} you haven't reached`)),
    suggestedLeft ? el("p", { class: "small muted" },
      `${suggestedLeft} of those you haven't reached have suggested categories. Finish would skip them.`) : "",
    error,
    el("div", { class: "row" }, ...buttons, el("button", { onclick: () => dialog.close() }, "Cancel")));
  dialog.showModal();
}

// After a submit: hide the papers until the merge job removes them; Later papers start afresh
function forget(done, later) {
  const hidden = saved.get("submitted", {});
  done.forEach((id) => { hidden[id] = Date.now(); });
  saved.set("submitted", hidden);
  [...done, ...later].forEach((id) => { delete draft[id]; seen.delete(id); });
  saved.set("draft", draft);
  saved.set("seen", [...seen]);
  queue = queue.filter((p) => !(p.id in hidden)).sort(order);
}

// ---- Pop-up lists -------------------------------------------------------------------------

async function showList(title, load) {
  dialog.replaceChildren(el("p", {}, "Loading…"));
  dialog.showModal();
  let content;
  try {
    content = await load();
  } catch (err) {
    content = [el("p", { class: "error" }, err.message)];
  }
  dialog.replaceChildren(el("h2", {}, title), ...content,
    el("div", { class: "row" }, el("button", { onclick: () => dialog.close() }, "Close")));
}

const outside = (id, text) => el("a", { href: absUrl(id), target: "_blank", rel: "noopener" }, text);

function showCitations() {
  return showList("New citations to your papers", async () => {
    const [found, ignored] = await Promise.all([readJson("citations.json", {}), readJson("citation_ignore.json", [])]);
    const all = Object.values(found)
      .map((c) => ({ ...c, cites: c.cites.filter((x) => !ignored.includes(x.bibcode)) }))
      .filter((c) => c.cites.length);
    const choose = el("button", { onclick: showIgnored }, `Papers to ignore (${ignored.length})`);
    all.sort((a, b) => (a.found === b.found ? (a.id < b.id ? 1 : -1) : a.found < b.found ? 1 : -1));
    if (!all.length) return [choose, el("p", {}, "None yet.")];
    return [choose, ...all.slice(0, 40).map((c) => el("div", { class: "paper" }, outside(c.id, `${c.by}: ${c.title}`),
      el("p", { class: "small muted" }, `cites ${c.cites.map((x) => x.label).join(", ")} · found ${c.found.slice(0, 10)}`)))];
  });
}

// A file that a job has not made yet counts as empty
async function readJson(path, empty) {
  try {
    return await (await github(path)).json();
  } catch (err) {
    if (err.status === 404) return empty;
    throw err;
  }
}

// Your papers that everybody cites: ticked ones give no "Cites your papers" note
function showIgnored() {
  return showList("Ignore citations to", async () => {
    const [library, found, before] = await Promise.all([
      readJson("library.json", []), readJson("citations.json", {}), readJson("citation_ignore.json", [])]);
    const times = {};
    Object.values(found).forEach((c) => c.cites.forEach((x) => { times[x.bibcode] = (times[x.bibcode] ?? 0) + 1; }));
    library.sort((a, b) => (times[b.bibcode] ?? 0) - (times[a.bibcode] ?? 0) || (a.bibcode < b.bibcode ? 1 : -1));
    const now = new Set(before);
    const error = el("p", { class: "error", role: "alert" });
    const save = el("button", {
      class: "primary",
      onclick: async () => {
        const ignore = [...now].filter((b) => !before.includes(b));
        const unignore = before.filter((b) => !now.has(b));
        if (!ignore.length && !unignore.length) return dialog.close();
        save.disabled = true;
        try {
          await send([], { ignore, unignore }, "Change ignored citations");
        } catch (err) {
          error.textContent = err.message;
          save.disabled = false;
          return;
        }
        queue.forEach((p) => { if (p.cites) p.cites = p.cites.filter((c) => !now.has(c.bibcode)); });
        dialog.close();
        draw({ resume: true });
      },
    }, "Save");
    const rows = library.map((p) => el("label", { class: "ignore" },
      el("input", {
        type: "checkbox", checked: now.has(p.bibcode),
        onchange: (e) => { if (e.target.checked) now.add(p.bibcode); else now.delete(p.bibcode); },
      }),
      el("span", {}, `${p.label}: ${p.title}`,
        el("span", { class: "small muted" }, ` · ${times[p.bibcode] ?? 0} recent`))));
    return [el("p", { class: "small muted" }, "A paper that cites only ticked ones is not marked or checked. "
      + "Most cited first. Changes take about a minute."), el("div", { class: "row" }, save), error, ...rows];
  });
}

function showSkipped() {
  return showList("Recently skipped", async () => {
    let papers;
    try {
      papers = (await (await github("skipped.json")).json()).papers;
    } catch (err) {
      if (err.status !== 404) throw err;
      papers = [];                       // the file appears with the first skip
    }
    const note = el("p", { class: "small muted" },
      "The last two weeks, newest first. Papers appear here a few minutes after you submit.");
    if (!papers.length) return [note, el("p", {}, "None yet.")];
    const error = el("p", { class: "error", role: "alert" });
    const rows = papers.map((p) => {
      const back = el("button", {
        onclick: async () => {
          back.disabled = true;
          error.textContent = "";
          try {
            await send([{ id: p.id, requeue: true }]);
            const hidden = saved.get("submitted", {});
            delete hidden[p.id];
            saved.set("submitted", hidden);
            back.textContent = "Returning in a few minutes";
          } catch (err) {
            error.textContent = err.message;
            back.disabled = false;
          }
        },
      }, "Put back");
      const text = `${p.title} ${p.authors}`.toLowerCase();
      return { text, node: el("div", { class: "paper" }, math(outside(p.id, p.title)),
        el("p", { class: "small muted" }, shortAuthors(p.authors, 3)), back) };
    });
    const box = el("div");
    const show = (words) => box.replaceChildren(
      ...rows.filter((r) => words.every((w) => r.text.includes(w))).slice(0, 100).map((r) => r.node));
    show([]);
    return [note, el("input", {
      type: "search", placeholder: "Search titles and authors", "aria-label": "Search skipped papers",
      oninput: (e) => show(e.target.value.toLowerCase().split(/\s+/).filter(Boolean)),
    }), error, box];
  });
}

// ---- Start --------------------------------------------------------------------------------

async function fetchQueue() {
  const papers = (await (await github("queue.json")).json()).papers;
  const queuedAt = new Map(papers.map((p) => [p.id, Date.parse(p.queued) || 0]));
  // Shown again if it was put back in the queue since, or after three days if the merge never
  // happened, so nothing is lost silently
  const hidden = Object.fromEntries(Object.entries(saved.get("submitted", {}))
    .filter(([id, at]) => queuedAt.has(id) && queuedAt.get(id) < at && Date.now() - at < 3 * DAY));
  saved.set("submitted", hidden);
  loadedAt = Date.now();
  return papers.filter((p) => !(p.id in hidden));
}

function useQueue(papers) {
  const ids = new Set(papers.map((p) => p.id));
  draft = Object.fromEntries(Object.entries(draft).filter(([id]) => ids.has(id)));
  saved.set("draft", draft);
  seen = new Set([...seen].filter((id) => ids.has(id)));
  saved.set("seen", [...seen]);
  queue = papers.sort(order);
  draw({ resume: true });
}

async function refreshQueue() {
  bar.hidden = true;
  reviewScroll = null;
  loadedAt = 0;
  main.replaceChildren(el("p", { class: "muted" }, "Loading…"));
  try {
    useQueue(await fetchQueue());
  } catch (err) {
    if (err.status === 401) return signIn(err.message);
    main.replaceChildren(el("p", { class: "error" }, err.message),
      el("div", { class: "row" }, el("button", { onclick: refreshQueue }, "Try again"),
        el("button", { onclick: signOut }, "Use another token")));
  }
}

// Quietly pick up changes made elsewhere. The page is redrawn only if the list of papers changed.
async function sync() {
  let papers;
  try {
    papers = await fetchQueue();
  } catch {
    return;                              // offline: carry on with what we have
  }
  // Keep papers you picked here even if another device skipped them
  const ids = new Set(papers.map((p) => p.id));
  papers.push(...queue.filter((p) => !ids.has(p.id) && draft[p.id] && status(p) === "save"));
  const before = new Set(queue.map((p) => p.id));
  if (papers.length !== before.size || papers.some((p) => !before.has(p.id))) useQueue(papers);
}

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && view !== "saved" && loadedAt && Date.now() - loadedAt > 30000
    && !document.querySelector("dialog[open]")) sync();
});

function signOut() {
  localStorage.removeItem("triage-token");
  signIn();
}

function signIn(message) {
  loadedAt = 0;
  bar.hidden = true;
  reviewScroll = null;
  const input = el("input", { type: "password", "aria-label": "GitHub token", autocomplete: "off" });
  main.replaceChildren(
    el("h1", {}, "Sign in"),
    el("p", {}, "Paste the GitHub token for this device. It stays in this browser and is only sent to GitHub."),
    message ? el("p", { class: "error" }, message) : "",
    input,
    el("div", { class: "row" }, el("button", {
      class: "primary",
      onclick: () => { if (input.value.trim()) { saved.set("token", input.value.trim()); refreshQueue(); } },
    }, "Continue")));
}

async function start() {
  try {
    boards = await (await fetch("../boards.json")).json();
  } catch {
    main.replaceChildren(el("p", { class: "error" }, "Could not load the board list. Reload the page."));
    return;
  }
  if (saved.get("token", "")) refreshQueue(); else signIn();
}
start();
