/* themcdomain.uz - shared client-side helpers */

(function () {
  // ---------- eco mode ----------
  const body = document.body;
  if (body.dataset.eco === "1") body.classList.add("eco");

  window.applyEco = function (on) {
    if (on) body.classList.add("eco");
    else body.classList.remove("eco");
  };

  // ---------- toast ----------
  window.toast = function (msg, kind = "info", ms = 3500) {
    const wrap = document.getElementById("toastWrap");
    if (!wrap) return alert(msg);
    const el = document.createElement("div");
    el.className = "toast " + kind;
    el.textContent = msg;
    wrap.appendChild(el);
    setTimeout(() => {
      el.style.transition = "opacity 0.4s ease, transform 0.4s ease";
      el.style.opacity = "0";
      el.style.transform = "translateX(100%)";
      setTimeout(() => el.remove(), 400);
    }, ms);
  };

  // ---------- fetch helper ----------
  window.api = async function (url, opts = {}) {
    const init = {
      method: opts.method || "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
    };
    if (opts.body) init.body = JSON.stringify(opts.body);
    const resp = await fetch(url, init);
    let data = null;
    try { data = await resp.json(); } catch (_) { /* ignore */ }
    if (!resp.ok) {
      const msg = (data && (data.error || data.message)) || ("HTTP " + resp.status);
      throw new Error(msg);
    }
    return data || {};
  };

  // ---------- loader ----------
  const loader = document.getElementById("loader");
  if (loader) {
    const bar = document.getElementById("loaderBar");
    const txt = document.getElementById("loaderText");
    let pct = 0;
    const eco = body.classList.contains("eco");
    const total = eco ? 600 : 1900;
    const step = eco ? 80 : 60;
    const start = Date.now();
    const id = setInterval(() => {
      const elapsed = Date.now() - start;
      pct = Math.min(100, Math.round((elapsed / total) * 100));
      bar.style.width = pct + "%";
      txt.textContent = pct + "%";
      if (pct >= 100) {
        clearInterval(id);
        setTimeout(() => {
          loader.classList.add("hide");
          setTimeout(() => loader.remove(), 600);
        }, 200);
      }
    }, step);
  }

  // ---------- dropdown menu ----------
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
    if (!e.target.closest(".menu-pop")) {
      document.querySelectorAll(".menu-pop").forEach((m) => m.classList.remove("open"));
    }
  });

  // ---------- counter animation ----------
  window.countUp = function (el, target, duration = 1200) {
    if (body.classList.contains("eco")) {
      el.textContent = target;
      return;
    }
    const start = performance.now();
    const from = 0;
    function tick(now) {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      el.textContent = Math.round(from + (target - from) * eased);
      if (t < 1) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  };

  // ---------- logout helper ----------
  window.logout = async function () {
    try {
      await api("/api/logout", { method: "POST" });
      window.location.href = "/";
    } catch (e) {
      toast(e.message, "error");
    }
  };
})();
