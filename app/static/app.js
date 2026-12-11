// Spåret: everything that needs JavaScript. The page works without it; this makes it better.

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

// ---------- Light/dark theme ----------
$$("[data-theme-toggle]").forEach((button) => {
  button.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("theme", next); } catch (e) { /* private mode */ }
  });
});

// ---------- Small toast at the bottom ----------
const toastEl = $(".toast");
let toastTimer;
function toast(message, isError = false) {
  if (!toastEl) return;
  toastEl.textContent = message;
  toastEl.classList.toggle("is-error", isError);
  toastEl.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toastEl.hidden = true; }, isError ? 5000 : 2500);
}

// ---------- Confirm before deleting ----------
$$("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (event) => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
});

// ---------- Board: search and filter ----------
(function boardFilters() {
  const search = $("[data-board-search]");
  if (!search) return;
  const cards = $$(".card");
  const counter = $("[data-result-count]");
  const active = { modes: new Set(), tags: new Set() };

  function apply() {
    const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    cards.forEach((card) => {
      const text = card.dataset.search;
      const tags = card.dataset.tags ? card.dataset.tags.split(",") : [];
      const ok =
        words.every((w) => text.includes(w)) &&
        (active.modes.size === 0 || active.modes.has(card.dataset.mode)) &&
        [...active.tags].every((t) => tags.includes(t));
      card.hidden = !ok;
      if (ok) shown += 1;
    });
    const filtering = words.length || active.modes.size || active.tags.size;
    counter.hidden = !filtering;
    counter.textContent = `Showing ${shown} of ${cards.length}`;
  }

  search.addEventListener("input", apply);
  $$("[data-filter-mode], [data-filter-tag]").forEach((chip) => {
    chip.addEventListener("click", () => {
      const set = chip.dataset.filterMode ? active.modes : active.tags;
      const value = chip.dataset.filterMode || chip.dataset.filterTag;
      const on = chip.getAttribute("aria-pressed") !== "true";
      chip.setAttribute("aria-pressed", String(on));
      if (on) set.add(value); else set.delete(value);
      apply();
    });
  });
  // "/" jumps to the search box, like in many apps.
  document.addEventListener("keydown", (event) => {
    if (event.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) {
      event.preventDefault();
      search.focus();
    }
  });
})();

// ---------- Board: drag and drop ----------
(function boardDrag() {
  const board = $("[data-board]");
  if (!board) return;
  const csrf = board.dataset.csrf;
  let drag = null;       // drag in progress
  let pending = null;    // pressed but not dragging yet
  let swallowClick = false;

  function cardPosition(card) {
    return card ? Number(card.dataset.position) : null;
  }

  function neighbours(card) {
    let before = card.previousElementSibling;
    let after = card.nextElementSibling;
    while (before && before.classList.contains("drag-ghost")) before = before.previousElementSibling;
    while (after && after.classList.contains("drag-ghost")) after = after.nextElementSibling;
    return { before, after };
  }

  function updateCounts(counts) {
    Object.entries(counts).forEach(([status, n]) => {
      const el = $(`[data-count="${status}"]`, board);
      if (el) el.textContent = n;
    });
  }

  function start(event) {
    const card = pending.card;
    const rect = card.getBoundingClientRect();
    const ghost = card.cloneNode(true);
    ghost.classList.add("drag-ghost");
    ghost.style.width = `${rect.width}px`;
    document.body.appendChild(ghost);
    drag = {
      card,
      ghost,
      dx: pending.x - rect.left,
      dy: pending.y - rect.top,
      fromList: card.parentElement,
      fromNext: card.nextElementSibling,
      fromStatus: card.closest(".column").dataset.status,
    };
    card.classList.add("is-placeholder");
    document.body.classList.add("is-dragging");
    move(event);
  }

  function move(event) {
    const { ghost, card } = drag;
    ghost.style.left = `${event.clientX - drag.dx}px`;
    ghost.style.top = `${event.clientY - drag.dy}px`;

    // Scroll the board sideways when a card is dragged near the edge.
    const box = board.getBoundingClientRect();
    if (event.clientX > box.right - 60) board.scrollLeft += 14;
    if (event.clientX < box.left + 60) board.scrollLeft -= 14;

    const under = document.elementFromPoint(event.clientX, event.clientY);
    const column = under && under.closest(".column");
    $$(".column.is-target", board).forEach((c) => c !== column && c.classList.remove("is-target"));
    if (!column) return;
    column.classList.add("is-target");

    const list = $("[data-cards]", column);
    const others = $$(".card:not(.is-placeholder):not([hidden])", list);
    const next = others.find((c) => {
      const r = c.getBoundingClientRect();
      return event.clientY < r.top + r.height / 2;
    });
    if (next) {
      if (card.nextElementSibling !== next) list.insertBefore(card, next);
    } else if (list.lastElementChild !== card) {
      list.appendChild(card);
    }
  }

  async function finish() {
    const { card, ghost, fromList, fromNext, fromStatus } = drag;
    ghost.remove();
    card.classList.remove("is-placeholder");
    document.body.classList.remove("is-dragging");
    $$(".column.is-target", board).forEach((c) => c.classList.remove("is-target"));
    drag = null;
    swallowClick = true;
    setTimeout(() => { swallowClick = false; }, 0);

    const column = card.closest(".column");
    const status = column.dataset.status;
    if (card.parentElement === fromList && card.nextElementSibling === fromNext) return;

    const { before, after } = neighbours(card);
    const undo = () => fromList.insertBefore(card, fromNext);
    try {
      const response = await fetch(`/api/applications/${card.dataset.id}/move`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ status, before: cardPosition(before), after: cardPosition(after) }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.error || "Could not move the card.");
      card.dataset.position = result.position;
      updateCounts(result.counts);
      if (status !== fromStatus) toast(`Moved to ${$("h2", column).textContent}`);
    } catch (err) {
      undo();
      toast(err.message, true);
    }
  }

  board.addEventListener("pointerdown", (event) => {
    const card = event.target.closest(".card");
    if (!card || event.button !== 0) return;
    pending = { card, x: event.clientX, y: event.clientY, touch: event.pointerType === "touch", ready: false };
    // On mobile you start dragging by holding the card, otherwise the page scrolls as usual.
    if (pending.touch) {
      pending.timer = setTimeout(() => {
        if (pending) { pending.ready = true; navigator.vibrate?.(15); start(event); }
      }, 350);
    }
  });

  window.addEventListener("pointermove", (event) => {
    if (drag) { move(event); return; }
    if (!pending) return;
    const moved = Math.hypot(event.clientX - pending.x, event.clientY - pending.y) > 6;
    if (!moved) return;
    if (pending.touch) { clearTimeout(pending.timer); pending = null; return; }
    start(event);
  });

  // Stop the page scrolling while a card is dragged with a finger.
  window.addEventListener("touchmove", (event) => { if (drag) event.preventDefault(); }, { passive: false });

  const end = () => {
    if (pending) clearTimeout(pending.timer);
    pending = null;
    if (drag) finish();
  };
  window.addEventListener("pointerup", end);
  window.addEventListener("pointercancel", end);

  // A drag must not count as a click on the card.
  board.addEventListener("click", (event) => {
    if (swallowClick) { event.preventDefault(); event.stopPropagation(); }
  }, true);
  board.addEventListener("dragstart", (event) => event.preventDefault());
  board.addEventListener("contextmenu", (event) => { if (drag) event.preventDefault(); });
})();

// ---------- Detail page: the train on the line ----------
(function placeTrain() {
  const journey = $(".journey");
  const train = journey && $(".journey-train", journey);
  if (!train) return;

  const progress = $(".journey-progress", journey);
  const dots = $$(".journey-dot", journey);
  const stops = $$(".journey-stop", journey);
  const current = Number(journey.dataset.current);
  // The track is drawn from the first station the application actually passed.
  const first = Math.max(0, stops.findIndex((li) => li.classList.contains("is-reached")));
  const from = journey.dataset.from === "" ? null : Number(journey.dataset.from);

  function centerOf(index) {
    const dot = dots[index].getBoundingClientRect();
    const box = journey.getBoundingClientRect();
    return dot.left + dot.width / 2 - box.left;
  }

  function place(index) {
    const start = centerOf(first);
    train.style.left = `${centerOf(index)}px`;
    progress.style.left = `${start}px`;
    progress.style.width = `${Math.max(0, centerOf(index) - start)}px`;
  }

  if (from !== null && from !== current) {
    place(from);
    train.classList.add("is-placed");
    requestAnimationFrame(() => requestAnimationFrame(() => {
      train.classList.add("is-moving");
      progress.classList.add("is-moving");
      place(current);
    }));
    // Remove ?from= so the animation does not replay on reload.
    history.replaceState(null, "", location.pathname + location.hash);
  } else {
    place(current);
    train.classList.add("is-placed");
  }

  window.addEventListener("resize", () => {
    train.classList.remove("is-moving");
    progress.classList.remove("is-moving");
    place(current);
  });
})();
