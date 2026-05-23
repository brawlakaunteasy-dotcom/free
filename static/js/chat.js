/* AurexAi - chat dashboard interactions
 * Handles model picker, message rendering, SSE streaming, and chat-list updates.
 */

(function () {
  const state = {
    chats: [],
    activeId: null,
    models: [],
    currentModel: null,
    streaming: false,
    memoryLimit: 0,
    memoryUsed: 0,
  };

  // ---- DOM
  const $ = (q, p = document) => p.querySelector(q);
  const $$ = (q, p = document) => [...p.querySelectorAll(q)];

  function el(tag, props = {}, children = []) {
    const e = document.createElement(tag);
    Object.entries(props).forEach(([k, v]) => {
      if (k === "class") e.className = v;
      else if (k === "dataset") Object.entries(v).forEach(([dk, dv]) => (e.dataset[dk] = dv));
      else if (k === "html") e.innerHTML = v;
      else if (k === "text") e.textContent = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2).toLowerCase(), v);
      else e.setAttribute(k, v);
    });
    children.forEach((c) => e.appendChild(typeof c === "string" ? document.createTextNode(c) : c));
    return e;
  }

  // ---- INIT
  document.addEventListener("DOMContentLoaded", init);

  async function init() {
    state.models = window.__MODELS__ || [];
    state.activeId = window.__ACTIVE_CHAT_ID__ || null;
    state.memoryLimit = window.__MEMORY_LIMIT__ || 0;
    state.memoryUsed = window.__MEMORY_USED__ || 0;
    if (state.models.length) {
      // restore last picked
      const last = localStorage.getItem("aurexai-last-model");
      state.currentModel = state.models.find((m) => m.id === last) || state.models[0];
    }
    bindUI();
    renderModelPicker();
    updateMemoryBar();
    await refreshChats();
    if (state.activeId) await openChat(state.activeId);
    autoGrow($("#composerInput"));
  }

  // ---- UI BINDINGS
  function bindUI() {
    $("#newChatBtn").addEventListener("click", onNewChat);
    $("#composerForm").addEventListener("submit", onSend);
    const ti = $("#composerInput");
    ti.addEventListener("input", () => autoGrow(ti));
    ti.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        $("#composerForm").requestSubmit();
      }
    });
    $("#modelPickBtn").addEventListener("click", (e) => {
      e.stopPropagation();
      $("#modelPopover").classList.toggle("open");
    });
  }

  function autoGrow(ta) {
    if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = Math.min(200, ta.scrollHeight) + "px";
  }

  // ---- MODEL PICKER
  function renderModelPicker() {
    const btn = $("#modelPickBtn");
    const pop = $("#modelPopover");
    pop.innerHTML = "";
    if (!state.models.length) {
      btn.querySelector(".name").textContent = "Model yo'q";
      pop.appendChild(el("div", { class: "model-row", text: "Admin model qo'shmagan" }));
      return;
    }
    btn.querySelector(".name").textContent = state.currentModel ? state.currentModel.display_name : "Model tanlang";
    state.models.forEach((m) => {
      const row = el("div", {
        class: "model-row" + (state.currentModel && m.id === state.currentModel.id ? " active" : ""),
        onclick: () => {
          state.currentModel = m;
          localStorage.setItem("aurexai-last-model", m.id);
          renderModelPicker();
          pop.classList.remove("open");
        },
      }, [
        el("div", { class: "nm", text: m.display_name }),
        el("div", { class: "me", text: m.model_name }),
        el("span", { class: "badge " + (m.min_tier || "oddiy"), text: (m.min_tier || "oddiy").toUpperCase() }),
      ]);
      pop.appendChild(row);
    });
  }

  // ---- CHAT LIST
  async function refreshChats() {
    try {
      const r = await window.api("/api/chats");
      state.chats = r.chats || [];
      state.memoryUsed = r.memory_used || 0;
      state.memoryLimit = r.memory_limit || state.memoryLimit;
      renderChatList();
      updateMemoryBar();
    } catch (e) { window.toast(e.message, "error"); }
  }

  function renderChatList() {
    const list = $("#chatList");
    list.innerHTML = "";
    if (!state.chats.length) {
      list.appendChild(el("div", {
        class: "section-title",
        text: "Hech qanday chat yo'q. + tugmasi bilan boshlang.",
      }));
      return;
    }
    state.chats.forEach((c) => {
      const row = el("div", {
        class: "chat-item" + (c.id === state.activeId ? " active" : ""),
        onclick: () => openChat(c.id),
      }, [
        el("span", { class: "title", text: c.title }),
        el("button", {
          class: "del",
          title: "O'chirish",
          onclick: (ev) => {
            ev.stopPropagation();
            deleteChat(c.id);
          },
          html: "✕",
        }),
      ]);
      list.appendChild(row);
    });
  }

  function updateMemoryBar() {
    const bar = $("#memoryBar");
    if (!bar) return;
    const pct = state.memoryLimit ? Math.min(100, (state.memoryUsed / state.memoryLimit) * 100) : 0;
    bar.classList.toggle("warn", pct > 85);
    $("#memoryFill").style.width = pct + "%";
    $("#memoryText").textContent =
      `Xotira: ${window.fmtBytes(state.memoryUsed)} / ${window.fmtBytes(state.memoryLimit)}`;
  }

  // ---- OPEN CHAT
  async function openChat(id) {
    state.activeId = id;
    history.replaceState(null, "", "/chat/" + id);
    renderChatList();
    try {
      const r = await window.api("/api/chats/" + id);
      const chat = r.chat;
      $("#chatTitle").textContent = chat.title || "Chat";
      $("#chatMeta").textContent = `${chat.messages.length} ta xabar`;
      const body = $("#chatBody");
      body.innerHTML = "";
      if (!chat.messages.length) {
        body.appendChild(emptyState());
      } else {
        chat.messages.forEach((m) => body.appendChild(renderMessage(m)));
        body.scrollTop = body.scrollHeight;
      }
    } catch (e) { window.toast(e.message, "error"); }
  }

  function emptyState() {
    return el("div", { class: "chat-empty" }, [
      el("h2", { text: "Bu chat bo'sh" }),
      el("p", { text: "Quyidagi maydonchaga savol yoki vazifa yozing — AurexAi javob beradi." }),
    ]);
  }

  function renderMessage(m) {
    const row = el("div", { class: "bubble-row " + (m.role === "user" ? "user" : "") });
    const cls = "bubble " + (m.system_note ? "system" : m.role);
    const bub = el("div", { class: cls, dataset: { id: m.id } }, [
      el("div", { class: "role", text: m.system_note ? "TIZIM" : (m.role === "user" ? "SIZ" : (m.model || "AI")) }),
      el("div", { class: "content", text: m.content || "" }),
    ]);
    row.appendChild(bub);
    return row;
  }

  // ---- NEW CHAT
  async function onNewChat() {
    if (!state.currentModel) {
      window.toast("Avval model tanlang yoki adminni so'rang", "warn");
      return;
    }
    try {
      const r = await window.api("/api/chats", {
        method: "POST",
        body: { model_id: state.currentModel.id },
      });
      state.activeId = r.chat.id;
      await refreshChats();
      await openChat(r.chat.id);
      $("#composerInput").focus();
    } catch (e) { window.toast(e.message, "error"); }
  }

  // ---- DELETE CHAT
  async function deleteChat(id) {
    if (!confirm("Bu chat o'chirilsinmi?")) return;
    try {
      await window.api("/api/chats/" + id + "/delete", { method: "POST" });
      if (state.activeId === id) state.activeId = null;
      await refreshChats();
      if (!state.activeId) {
        $("#chatBody").innerHTML = "";
        $("#chatBody").appendChild(welcomeBlock());
        $("#chatTitle").textContent = "AurexAi";
        $("#chatMeta").textContent = "Yangi suhbat boshlash uchun + tugmasini bosing";
      }
    } catch (e) { window.toast(e.message, "error"); }
  }

  function welcomeBlock() {
    return el("div", { class: "chat-empty" }, [
      el("h2", { text: "AurexAi'ga xush kelibsiz" }),
      el("p", { text: "Yuqoridagi + tugmasi bilan yangi chat yarating va savol bering." }),
    ]);
  }

  // ---- SEND MESSAGE (SSE)
  async function onSend(e) {
    e.preventDefault();
    if (state.streaming) return;
    const ti = $("#composerInput");
    const text = ti.value.trim();
    if (!text) return;
    if (!state.currentModel) {
      window.toast("Model tanlang", "warn");
      return;
    }
    if (!state.activeId) {
      // auto-create chat
      try {
        const r = await window.api("/api/chats", {
          method: "POST",
          body: { model_id: state.currentModel.id },
        });
        state.activeId = r.chat.id;
      } catch (ex) { window.toast(ex.message, "error"); return; }
    }

    // optimistic render of user message
    const body = $("#chatBody");
    if (body.querySelector(".chat-empty")) body.innerHTML = "";
    const userMsg = { id: "tmp" + Date.now(), role: "user", content: text, ts: new Date().toISOString() };
    body.appendChild(renderMessage(userMsg));
    ti.value = "";
    autoGrow(ti);
    body.scrollTop = body.scrollHeight;

    // assistant placeholder
    const aRow = el("div", { class: "bubble-row" });
    const aBub = el("div", { class: "bubble assistant streaming" }, [
      el("div", { class: "role", text: state.currentModel.display_name }),
      el("div", { class: "content", text: "" }),
    ]);
    aRow.appendChild(aBub);
    body.appendChild(aRow);
    body.scrollTop = body.scrollHeight;

    state.streaming = true;
    setSendDisabled(true);
    try {
      await streamSend(state.activeId, text, state.currentModel.id, aBub.querySelector(".content"));
      aBub.classList.remove("streaming");
      await refreshChats();
    } catch (ex) {
      aBub.classList.remove("streaming");
      aBub.querySelector(".content").textContent += "\n[Xato: " + ex.message + "]";
      window.toast(ex.message, "error");
    } finally {
      state.streaming = false;
      setSendDisabled(false);
      body.scrollTop = body.scrollHeight;
    }
  }

  function setSendDisabled(on) {
    const btn = $("#composerSend");
    if (!btn) return;
    btn.disabled = !!on;
  }

  async function streamSend(chatId, content, modelId, target) {
    const r = await fetch("/api/chats/" + chatId + "/send", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "text/event-stream" },
      credentials: "same-origin",
      body: JSON.stringify({ content, model_id: modelId }),
    });
    if (!r.ok || !r.body) {
      let msg = "HTTP " + r.status;
      try { const j = await r.json(); if (j && j.error) msg = j.error; } catch (_) {}
      throw new Error(msg);
    }
    const reader = r.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      const events = buf.split("\n\n");
      buf = events.pop();
      for (const evt of events) {
        const lines = evt.split("\n");
        let event = "message";
        let data = "";
        for (const ln of lines) {
          if (ln.startsWith("event:")) event = ln.slice(6).trim();
          else if (ln.startsWith("data:")) data += ln.slice(5).trim();
        }
        if (!data) continue;
        let obj;
        try { obj = JSON.parse(data); } catch (_) { continue; }
        if (event === "delta" && obj.text) {
          // human-like typing: append progressively (model already streams chunks)
          target.textContent += obj.text;
          $("#chatBody").scrollTop = $("#chatBody").scrollHeight;
        } else if (event === "done") {
          return;
        }
      }
    }
  }
})();
