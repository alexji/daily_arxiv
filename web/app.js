// Public pages: journal club (last month), everything, and one page per paper (?paper=ID).
import { GISCUS, NAME } from "./config.js";
import { absUrl, boardPicker, el, math, pdfUrl, shortAuthors } from "./common.js";

const main = document.getElementById("main");
const params = new URLSearchParams(location.search);
const PAGE = 50;

async function load(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`could not load ${path} (${res.status})`);
  return res.json();
}

const abstractsFor = (id) => load(`data/abstracts/${id.split("/").pop().slice(0, 4)}.json`);

const picked = (p) => p.star || p.by?.length > 0;

function paperView(p, { full = false } = {}) {
  const link = full ? absUrl(p.id) : `./?paper=${encodeURIComponent(p.id)}`;
  const body = el("p");
  const fill = async () => {
    if (body.textContent) return;
    try {
      body.textContent = p.abstract ?? (await abstractsFor(p.id))[p.id] ?? "";
      math(body);
    } catch (err) {
      body.textContent = `Abstract unavailable: ${err.message}`;
    }
  };
  if (full) fill();
  return el("article", { class: "paper" },
    math(el("h2", {}, picked(p) && el("span", { class: "star", title: "Journal club pick" }, "★ "),
      el("a", { href: link }, p.title))),
    el("p", { class: "small muted" }, full ? p.authors : shortAuthors(p.authors)),
    p.by?.length > 0 && el("p", { class: "small star" }, `Starred by ${[...(p.star ? [NAME] : []), ...p.by].join(", ")}`),
    el("div", { class: "chips" }, p.boards.map((b) => el("span", { class: "tag" }, b))),
    full ? body : el("details", { ontoggle: fill }, el("summary", {}, "Abstract"), body),
    el("p", { class: "small muted" },
      el("a", { href: absUrl(p.id) }, `arXiv:${p.id}`), " · ", el("a", { href: pdfUrl(p.id) }, "PDF"),
      !full && GISCUS && [" · ", el("a", { href: link }, "Comments")],
      ` · added ${p.added.slice(0, 10)}`));
}

function listPage(papers, boards, club) {
  document.querySelector(`[data-view="${club ? "club" : "all"}"]`).setAttribute("aria-current", "page");
  document.title = `${club ? "Journal club" : "All papers"} | ${NAME}`;
  const selected = new Set(params.getAll("board").filter((b) => boards.includes(b)));
  let search = params.get("q") ?? "";
  let showAll = !club || params.has("all");
  let shown = PAGE;
  const list = el("div");
  const status = el("p", { class: "small muted", role: "status" });

  const draw = () => {
    const words = search.toLowerCase().split(/\s+/).filter(Boolean);
    const hits = papers.filter((p) => (showAll || picked(p))
      && (!selected.size || p.boards.some((b) => selected.has(b)))
      && words.every((w) => `${p.title} ${p.authors} ${p.id}`.toLowerCase().includes(w)));
    status.textContent = `${hits.length} paper${hits.length === 1 ? "" : "s"}`;
    list.replaceChildren(...hits.slice(0, shown).map((p) => paperView(p)));
    if (hits.length > shown) {
      list.append(el("div", { class: "row" },
        el("button", { onclick: () => { shown += PAGE; draw(); } }, "Show more")));
    }
    if (!hits.length && !showAll) {
      list.append(el("p", {}, "No starred papers match. Turn on “Show all papers” to see the rest."));
    }
    // Keep filters in the address so Back and shared links work
    const q = new URLSearchParams();
    if (!club) q.set("view", "all");
    if (club && showAll) q.set("all", "1");
    selected.forEach((b) => q.append("board", b));
    if (search) q.set("q", search);
    history.replaceState(null, "", `${location.pathname}${q.size ? `?${q}` : ""}`);
  };
  const toggle = (label, get, set) => {
    const b = el("button", {
      class: "chip", "aria-pressed": String(get()),
      onclick: () => { set(!get()); b.setAttribute("aria-pressed", String(get())); shown = PAGE; draw(); },
    }, label);
    return b;
  };
  main.replaceChildren(
    el("h1", {}, club ? "Journal club" : "Everything"),
    el("p", { class: "muted" }, club
      ? "Papers from the last month. Starred papers are picked for discussion."
      : "All the arXiv papers I have filed, newest first."),
    el("input", {
      type: "search", placeholder: "Search titles and authors", "aria-label": "Search", value: search,
      oninput: (e) => { search = e.target.value; shown = PAGE; draw(); },
    }),
    el("div", { class: "row" },
      boardPicker({
        boards, title: "Show categories", empty: "All categories", get: () => [...selected],
        toggle: (b) => { if (!selected.delete(b)) selected.add(b); shown = PAGE; draw(); },
      }),
      club && toggle("Show all papers", () => showAll, (on) => { showAll = on; })),
    status, list);
  draw();
}

// giscus as a plain iframe. Its usual script is avoided because any script on this site could
// read the triage page's token. This follows the same sign-in steps as giscus's client.js.
function comments(p) {
  if (!GISCUS) return null;
  const KEY = "giscus-session";
  const here = new URL(location.href);
  const session = here.searchParams.get("giscus");
  here.searchParams.delete("giscus");
  here.hash = "";
  if (session) {
    localStorage.setItem(KEY, session);
    history.replaceState(null, "", here);
  }
  const src = () => `https://giscus.app/en/widget?${new URLSearchParams({
    origin: here.href, session: localStorage.getItem(KEY) ?? "", theme: "preferred_color_scheme",
    reactionsEnabled: "1", emitMetadata: "0", inputPosition: "top", strict: "1",
    repo: GISCUS.repo, repoId: GISCUS.repoId, category: GISCUS.category, categoryId: GISCUS.categoryId,
    description: p.title, backLink: here.href, term: `arXiv:${p.id}`,
  })}`;
  const frame = el("iframe", { class: "giscus-frame", title: "Comments", src: src() });
  addEventListener("message", (e) => {
    if (e.origin !== "https://giscus.app" || !e.data?.giscus) return;
    const { resizeHeight, signOut, error } = e.data.giscus;
    if (resizeHeight) frame.style.height = `${resizeHeight}px`;
    const expired = /Bad credentials|Invalid state value|State has expired/.test(error ?? "");
    if ((signOut || expired) && localStorage.getItem(KEY)) {
      localStorage.removeItem(KEY);
      frame.src = src();
    }
  });
  return el("section", {}, el("h2", {}, "Comments"),
    el("p", { class: "small muted" }, "Sign in with GitHub to comment or react. Comments are public."), frame);
}

async function start() {
  try {
    const id = params.get("paper");
    if (id) {
      let p;
      for (const file of ["recent", "all", "friends"]) {
        p ??= (await load(`data/${file}.json`)).find((x) => x.id === id);
        if (p) break;
      }
      if (!p) throw new Error(`arXiv:${id} is not in this list`);
      document.title = `${p.title} | ${NAME}`;
      main.replaceChildren(paperView(p, { full: true }), comments(p) ?? "");
      return;
    }
    const club = params.get("view") !== "all";
    const [papers, boards] = await Promise.all([
      load(club ? "data/recent.json" : "data/all.json"), load("boards.json")]);
    listPage(papers, boards, club);
  } catch (err) {
    main.replaceChildren(el("p", { class: "error" }, `Sorry, ${err.message}.`));
  }
}
start();
