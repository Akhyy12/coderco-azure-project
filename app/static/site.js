// Spåret – rörelsen på produktsidan.
// Allt här är utsmyckning: sidan går att läsa och använda utan JavaScript.

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// ---------- Menyn får en kant när man scrollat ----------
const nav = $("[data-site-nav]");
const onScrollNav = () => nav && nav.classList.toggle("is-scrolled", window.scrollY > 8);
window.addEventListener("scroll", onScrollNav, { passive: true });
onScrollNav();

// ---------- Saker som glider fram när de kommer in i bild ----------
const revealer = new IntersectionObserver((entries) => {
  entries.forEach((entry) => {
    if (!entry.isIntersecting) return;
    entry.target.classList.add("is-visible");
    const counter = entry.target.querySelector("[data-count-to]");
    if (counter) countUp(counter);
    revealer.unobserve(entry.target);
  });
}, { rootMargin: "0px 0px -12% 0px" });
$$("[data-reveal]").forEach((el) => revealer.observe(el));

function countUp(el) {
  const target = Number(el.dataset.countTo);
  if (calm || !target) return;
  const start = performance.now();
  const step = (now) => {
    const t = Math.min(1, (now - start) / 1100);
    el.textContent = Math.round(target * (1 - Math.pow(1 - t, 3)));
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

// ---------- Den levande tavlan i startsektionen ----------
(function liveBoard() {
  const root = $("[data-live-board]");
  if (!root || calm) return;
  const board = $(".mini-board", root);
  const original = board.innerHTML;
  const LABELS = { saved: "Sparad", applied: "Sökt", interview: "Intervju", offer: "Erbjudande", rejected: "Nej" };

  // Manus: vilket kort som flyttas vart, och vad kortet visar efteråt.
  const script = [
    ["Fjällsjö Bank", "interview", ["interview", "Intervju mån 14:00"]],
    ["Nordlink Energi", "applied", null],
    ["Läntrafiken Data", "offer", ["offer", "Erbjudande mottaget"]],
    ["Kvarnby Logistik", "applied", null],
    ["Sundsvik Spel", "rejected", null],
    ["Ekholm & Co", "interview", ["interview", "Intervju fre 09:30"]],
  ];

  let visible = true;
  new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; }).observe(root);

  // Elementen hämtas på nytt varje gång, eftersom tavlan återställs mellan varven.
  const cursor = () => $("[data-mini-cursor]", board);
  const toastEl = () => $("[data-mini-toast]", board);
  const find = (name) => $$(".mini-card", board).find((c) => c.querySelector("strong").textContent === name);
  const pointAt = (el) => {
    const r = el.getBoundingClientRect();
    const b = board.getBoundingClientRect();
    cursor().style.translate = `${r.left - b.left + r.width * 0.55}px ${r.top - b.top + r.height * 0.55}px`;
  };
  const updateCounts = () => $$(".mini-col", board).forEach((col) => {
    $("[data-mini-count]", col).textContent = $$(".mini-card", col).length;
  });

  async function move(name, to, signal) {
    const card = find(name);
    if (!card) return;
    cursor().style.opacity = "1";
    pointAt(card);
    await wait(750);
    card.classList.add("is-lifted");
    await wait(180);

    // FLIP: mät före, flytta i DOM:en, mät efter, animera skillnaden.
    const first = card.getBoundingClientRect();
    $(`[data-col="${to}"] .mini-cards`, board).prepend(card);
    const last = card.getBoundingClientRect();
    card.style.transition = "none";
    card.style.transform = `translate(${first.left - last.left}px, ${first.top - last.top}px)`;
    card.getBoundingClientRect();
    card.style.transition = "transform 850ms cubic-bezier(0.45, 0, 0.2, 1)";
    card.style.transform = "";
    pointAt(card);
    updateCounts();
    await wait(900);

    card.classList.remove("is-lifted");
    card.querySelector(".sig")?.remove();
    if (signal) {
      const em = document.createElement("em");
      em.className = `sig sig-${signal[0]}`;
      em.textContent = signal[1];
      card.appendChild(em);
    }
    const t = toastEl();
    t.textContent = `${name} flyttad till ${LABELS[to]}`;
    t.classList.add("is-on");
    await wait(1400);
    t.classList.remove("is-on");
  }

  (async function loop() {
    await wait(1200);
    for (;;) {
      for (const [name, to, signal] of script) {
        while (!visible || document.hidden) await wait(400);
        await move(name, to, signal);
        await wait(500);
      }
      cursor().style.opacity = "0";
      await wait(1500);
      board.style.transition = "opacity 400ms";
      board.style.opacity = "0";
      await wait(450);
      board.innerHTML = original;
      board.style.opacity = "1";
      await wait(1200);
    }
  })();
})();

// ---------- Sticky scroll-berättelsen ----------
(function story() {
  const grid = $("[data-story]");
  if (!grid) return;
  const stage = $("[data-stage]", grid);
  const steps = $$(".story-step", grid);
  stage.dataset.stage = "1";
  steps[0].classList.add("is-active");
  const observer = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      steps.forEach((s) => s.classList.toggle("is-active", s === entry.target));
      stage.dataset.stage = entry.target.dataset.step;
      $("[data-stage-badge]", stage).textContent =
        { 1: "Sökt", 2: "Sökt", 3: "Intervju", 4: "Erbjudande" }[entry.target.dataset.step];
    });
  }, { rootMargin: "-45% 0px -45% 0px" });
  steps.forEach((s) => observer.observe(s));
})();

// ---------- Bilder som rör sig och tåget i pipelinen ----------
(function scrollEffects() {
  const parallax = $$("[data-parallax]");
  const pipeline = $("[data-pipeline]");
  const fill = pipeline && $("[data-pl-fill]", pipeline);
  const train = pipeline && $("[data-pl-train]", pipeline);
  const stops = pipeline ? $$("[data-pl-stop]", pipeline) : [];
  const vertical = window.matchMedia("(max-width: 40rem)");
  let ticking = false;

  function update() {
    ticking = false;
    const vh = window.innerHeight;
    if (!calm) {
      parallax.forEach((el) => {
        const r = el.getBoundingClientRect();
        const offset = (r.top + r.height / 2 - vh / 2) * Number(el.dataset.parallax);
        el.style.transform = `translate3d(0, ${offset.toFixed(1)}px, 0)`;
      });
    }
    if (pipeline) {
      const r = pipeline.getBoundingClientRect();
      const p = calm ? 1 : Math.min(1, Math.max(0, (vh * 0.9 - r.top) / (vh * 0.75)));
      const pct = `${(p * 100).toFixed(1)}%`;
      if (vertical.matches) {
        fill.style.height = pct; fill.style.width = "";
        train.style.top = pct; train.style.left = "50%";
      } else {
        fill.style.width = pct; fill.style.height = "";
        train.style.left = pct; train.style.top = "50%";
      }
      stops.forEach((li, i) => li.classList.toggle("is-passed", p >= i / (stops.length - 1) - 0.02));
    }
  }
  const request = () => { if (!ticking) { ticking = true; requestAnimationFrame(update); } };
  window.addEventListener("scroll", request, { passive: true });
  window.addEventListener("resize", request);
  update();
})();

// ---------- Live-status från /status.json ----------
(async function liveStatus() {
  const pill = $("[data-live-status]");
  const link = $("[data-live-commit]");
  if (!pill && !link) return;
  try {
    const response = await fetch("/status.json", { headers: { Accept: "application/json" } });
    const data = await response.json();
    const commit = data.version.commit !== "lokal" ? data.version.commit.slice(0, 7) : null;
    if (pill) {
      $("[data-live-text]", pill).textContent = data.ok
        ? (commit ? `Live på Azure, version ${commit}` : "Live, allt fungerar")
        : "Driftstörning just nu";
      if (!data.ok) $(".status-dot", pill).classList.add("is-down");
    }
    if (link && data.ok) {
      link.textContent = commit
        ? `Allt fungerar just nu. Version ${commit} körs i produktion.`
        : "Allt fungerar just nu. Se version och flaggor live.";
    }
  } catch (e) { /* länken fungerar ändå */ }
})();
