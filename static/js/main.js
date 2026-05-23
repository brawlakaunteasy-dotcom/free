/* AurexAi - shared client helpers (theme, loader, api, toast, menus) */

(function () {
  // ---------------- THEME ----------------
  const THEME_KEY = "aurexai-theme";
  const root = document.documentElement;

  function systemTheme() {
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches
      ? "light" : "dark";
  }

  window.applyTheme = function (mode) {
    // mode: "light" | "dark" | "auto"
    const eff = mode === "auto" ? systemTheme() : mode;
    root.setAttribute("data-theme", eff);
    if (mode) localStorage.setItem(THEME_KEY, mode);
  };

  // initial theme
  const saved = localStorage.getItem(THEME_KEY) || "auto";
  window.applyTheme(saved);

  // OS theme listener (if user is in auto)
  if (window.matchMedia) {
    window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => {
      if ((localStorage.getItem(THEME_KEY) || "auto") === "auto") window.applyTheme("auto");
    });
  }

  window.toggleTheme = function () {
    const cur = root.getAttribute("data-theme") === "light" ? "light" : "dark";
    const next = cur === "light" ? "dark" : "light";
    window.applyTheme(next);
  };

  // ---------------- TOAST ----------------
  window.toast = function (msg, kind = "info", ms = 3500) {
    let wrap = document.getElementById("toastWrap");
    if (!wrap) {
      wrap = document.createElement("div");
      wrap.id = "toastWrap";
      wrap.className = "toast-wrap";
      document.body.appendChild(wrap);
    }
    const el = document.createElement("div");
    el.className = "toast " + kind;
    el.textContent = msg;
    wrap.appendChild(el);
    setTimeout(() => {
      el.style.transition = "opacity .35s, transform .35s";
      el.style.opacity = "0";
      el.style.transform = "translateX(120%)";
      setTimeout(() => el.remove(), 380);
    }, ms);
  };

  // ---------------- FETCH HELPER ----------------
  window.api = async function (url, opts = {}) {
    const init = {
      method: opts.method || "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
    };
    if (opts.body !== undefined) init.body = JSON.stringify(opts.body);
    const r = await fetch(url, init);
    let data = null;
    try { data = await r.json(); } catch (_) { /* empty */ }
    if (!r.ok) {
      const msg = (data && (data.error || data.message)) || ("HTTP " + r.status);
      const err = new Error(msg);
      err.status = r.status;
      err.data = data;
      throw err;
    }
    return data || {};
  };

  // ---------------- LOADER (4 STAGE) ----------------
  // expects #loader, #loaderBar, #loaderText, #stageList
  async function runLoader() {
    const loader = document.getElementById("loader");
    if (!loader) return;
    const bar = document.getElementById("loaderBar");
    const txt = document.getElementById("loaderText");
    const stageEls = [...document.querySelectorAll("#stageList li")];

    function setPct(p, label) {
      bar.style.width = p + "%";
      txt.innerHTML = `<strong>${p}%</strong> · ${label}`;
    }
    function activate(idx) {
      stageEls.forEach((el, i) => {
        el.classList.toggle("active", i === idx);
        el.classList.toggle("done", i < idx);
      });
    }

    // STAGE 1 — Internet tezligini tekshirish (simulyatsiya: ping ga kichik fayl)
    activate(0);
    const t0 = performance.now();
    try {
      await fetch("/static/css/style.css?_=" + Date.now(), { cache: "no-store" });
    } catch (_) {}
    const elapsed = Math.max(40, performance.now() - t0);
    const speedLabel = elapsed < 200 ? "Tez" : elapsed < 600 ? "Yaxshi" : "Sekin";
    for (let i = 0; i <= 25; i++) {
      setPct(i, `Tarmoq tezligi (${speedLabel})`);
      await sleep(14);
    }

    // STAGE 2 — Saytni yuklash
    activate(1);
    for (let i = 26; i <= 60; i++) {
      setPct(i, "Sayt fayllari yuklanmoqda");
      await sleep(12);
    }

    // STAGE 3 — Qurilma turini aniqlash
    activate(2);
    const isMobile = /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent) || window.innerWidth < 760;
    const dev = isMobile ? "Mobil qurilma" : "Kompyuter";
    for (let i = 61; i <= 85; i++) {
      setPct(i, `Qurilma: ${dev}`);
      await sleep(12);
    }

    // STAGE 4 — Animatsiyalar
    activate(3);
    for (let i = 86; i <= 100; i++) {
      setPct(i, "Animatsiyalar tayyorlanmoqda");
      await sleep(16);
    }
    stageEls.forEach((el, i) => { if (i === stageEls.length - 1) el.classList.add("done"); });
    await sleep(280);
    loader.classList.add("hide");
    setTimeout(() => loader.remove(), 700);
  }
  function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", runLoader);
  } else {
    runLoader();
  }

  // ---------------- DROPDOWN MENUS ----------------
  document.addEventListener("click", (e) => {
    const trigger = e.target.closest("[data-menu-toggle]");
    if (trigger) {
      const id = trigger.dataset.menuToggle;
      document.querySelectorAll(".menu-pop").forEach((m) => {
        if (m.id !== id) m.classList.remove("open");
      });
      const target = document.getElementById(id);
      if (target) target.classList.toggle("open");
      e.stopPropagation();
      return;
    }
    if (!e.target.closest(".menu-pop") && !e.target.closest(".model-popover")) {
      document.querySelectorAll(".menu-pop, .model-popover").forEach((m) => m.classList.remove("open"));
    }
  });

  // ---------------- LOGOUT HELPER ----------------
  window.logout = async function () {
    try {
      await window.api("/api/logout", { method: "POST" });
      window.location.href = "/";
    } catch (e) {
      window.toast(e.message, "error");
    }
  };

  // ---------------- HUMAN BYTES ----------------
  window.fmtBytes = function (n) {
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
    if (n < 1024 * 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + " MB";
    return (n / 1024 / 1024 / 1024).toFixed(2) + " GB";
  };

  // ---------------- SECONDS -> H:M:S ----------------
  window.fmtDuration = function (s) {
    s = Math.max(0, parseInt(s, 10) || 0);
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = s % 60;
    return `${h}s ${m}d ${sec}s`;
  };
})();
