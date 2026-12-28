// Helpers used by both pages. Text from arXiv is only ever inserted as text, never as HTML.

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "class") node.className = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

export function math(node) {
  window.renderMathInElement?.(node, {
    delimiters: [
      { left: "$$", right: "$$", display: false },
      { left: "$", right: "$", display: false },
      { left: "\\(", right: "\\)", display: false },
      { left: "\\[", right: "\\]", display: false },
    ],
    throwOnError: false,
    errorColor: "currentColor",
  });
  return node;
}

export function shortAuthors(authors, max = 6) {
  const names = authors.split(", ");
  return names.length > max ? `${names.slice(0, max).join(", ")}, … (${names.length} authors)` : authors;
}

// One button that lists the selected categories and opens a pop-up with checkboxes.
// get() returns the selected names; toggle(name) changes one. Call button.refresh() after
// changing the selection some other way.
export function boardPicker({ boards, get, toggle, hints = [], empty, title }) {
  const button = el("button", { class: "picker", "aria-haspopup": "dialog", onclick: open });
  button.refresh = () => {
    const names = boards.filter((b) => get().includes(b));
    button.classList.toggle("on", names.length > 0);
    button.replaceChildren(el("span", {}, names.length ? names.join(" · ") : empty), el("span", { "aria-hidden": "true" }, "▾"));
  };
  function open() {
    const dialog = el("dialog", { class: "menu", "aria-label": title, onclose: () => dialog.remove() },
      el("h2", {}, title),
      el("div", { class: "options" }, boards.map((b) => el("label", {},
        el("input", { type: "checkbox", checked: get().includes(b), onchange: () => { toggle(b); button.refresh(); } }),
        el("span", {}, b, hints.includes(b) && el("span", { class: "tag" }, "suggested"))))),
      el("button", { class: "primary", onclick: () => dialog.close() }, "Done"));
    // A tap outside the box lands on the dialog element itself
    dialog.addEventListener("click", (e) => {
      const r = dialog.getBoundingClientRect();
      if (e.target === dialog && (e.clientY < r.top || e.clientY > r.bottom || e.clientX < r.left || e.clientX > r.right)) dialog.close();
    });
    document.body.append(dialog);
    dialog.showModal();
  }
  button.refresh();
  return button;
}

export const absUrl = (id) => `https://arxiv.org/abs/${id}`;
export const pdfUrl = (id) => `https://arxiv.org/pdf/${id}`;
