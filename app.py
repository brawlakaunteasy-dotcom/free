"""AurexAi - Sun'iy intellekt chat platformasi.

Asosiy xususiyatlar:
  * Auth (admin = owner@aurexai.uz / BelizardjonAstro)
  * Multi-provider API tunnellari (OpenRouter, OpenAI-mos providerlar)
  * API key papkalari + random rotatsiya
  * Modellar (har biri provider + key-folder + tier ga bog'lanadi)
  * Obuna tariflari: ODDIY (bepul) / PRO (30k UZS) / PLUS (50k UZS)
  * Xotira limiti: 100MB / 500MB / 1GB - 3 kundan keyin auto-tozalash
  * Stream-chat (SSE) bilan AI javoblari
  * Admin paneli (sayt sozlamalari, foydalanuvchilar, modellar, providerlar, keylar)
  * Codex (PLUS) - GitHub token + AI bilan loyiha generatsiya + ZIP
"""

from __future__ import annotations

import base64
import io
import json
import os
import random
import secrets
import time
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from typing import Any

import requests
from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    stream_with_context,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

# ---------------------------------------------------------------------------
# konstantalar
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
UPLOAD_DIR = DATA_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
EXPORT_DIR = DATA_DIR / "exports"
EXPORT_DIR.mkdir(exist_ok=True)

USERS_FILE = DATA_DIR / "users.json"
CHATS_FILE = DATA_DIR / "chats.json"
PROVIDERS_FILE = DATA_DIR / "providers.json"
KEYS_FILE = DATA_DIR / "keys.json"
MODELS_FILE = DATA_DIR / "models.json"
CONFIG_FILE = DATA_DIR / "config.json"
CODEX_FILE = DATA_DIR / "codex.json"

ADMIN_EMAIL = "owner@aurexai.uz"
ADMIN_PASSWORD_DEFAULT = "BelizardjonAstro"

TIERS = ("oddiy", "pro", "plus")
TIER_RANK = {"oddiy": 0, "pro": 1, "plus": 2}
TIER_MEMORY_BYTES = {
    "oddiy": 100 * 1024 * 1024,
    "pro":   500 * 1024 * 1024,
    "plus":  1024 * 1024 * 1024,
}
TIER_PRICES = {
    "oddiy": "Bepul",
    "pro": "30 000 so'm / oy",
    "plus": "50 000 so'm / oy",
}
MEMORY_TTL_DAYS = 3
CODEX_DAILY_LIMIT_SECONDS = 4 * 60 * 60  # 4 soat

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "aurexai-dev-secret-please-change-me")
app.permanent_session_lifetime = timedelta(days=30)

# ---------------------------------------------------------------------------
# JSON saqlash yordamchilari
# ---------------------------------------------------------------------------

def _read_json(path: Path, default):
    if not path.exists():
        path.write_text(json.dumps(default, indent=2, ensure_ascii=False))
        return json.loads(json.dumps(default))
    try:
        return json.loads(path.read_text(encoding="utf-8") or json.dumps(default))
    except json.JSONDecodeError:
        return json.loads(json.dumps(default))


def _write_json(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def load_users() -> dict:        return _read_json(USERS_FILE, {})
def save_users(d) -> None:       _write_json(USERS_FILE, d)
def load_chats() -> dict:        return _read_json(CHATS_FILE, {})
def save_chats(d) -> None:       _write_json(CHATS_FILE, d)
def load_providers() -> list:    return _read_json(PROVIDERS_FILE, [])
def save_providers(d) -> None:   _write_json(PROVIDERS_FILE, d)
def load_keys() -> dict:         return _read_json(KEYS_FILE, {})
def save_keys(d) -> None:        _write_json(KEYS_FILE, d)
def load_models() -> list:       return _read_json(MODELS_FILE, [])
def save_models(d) -> None:      _write_json(MODELS_FILE, d)
def load_codex() -> dict:        return _read_json(CODEX_FILE, {})
def save_codex(d) -> None:       _write_json(CODEX_FILE, d)


def load_config() -> dict:
    default = {
        "site_name": "AurexAi",
        "site_tagline": "Sun'iy intellekt - sizning sherigingiz",
        "site_logo": "",          # URL yoki bo'sh (default neon-logo)
        "telegram_username": "AurexAiSupport",
        "footer_text": "AurexAi tomonidan yaratilgan. Faqat ma'lumot uchun.",
    }
    cfg = _read_json(CONFIG_FILE, default)
    for k, v in default.items():
        cfg.setdefault(k, v)
    return cfg


def save_config(cfg) -> None:
    _write_json(CONFIG_FILE, cfg)

# ---------------------------------------------------------------------------
# auth yordamchilari
# ---------------------------------------------------------------------------

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def current_user() -> dict | None:
    uid = session.get("uid")
    if not uid:
        return None
    return load_users().get(uid)


def login_required(view):
    @wraps(view)
    def w(*a, **kw):
        if not current_user():
            if request.path.startswith("/api/") or request.is_json:
                return jsonify({"error": "auth_required"}), 401
            return redirect(url_for("login_page"))
        return view(*a, **kw)
    return w


def admin_required(view):
    @wraps(view)
    def w(*a, **kw):
        u = current_user()
        if not u or not u.get("is_admin"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "admin_required"}), 403
            return redirect(url_for("login_page"))
        return view(*a, **kw)
    return w


def get_user_tier(user: dict) -> str:
    """Faol obuna tarif. Muddati tugagan bo'lsa - oddiy."""
    sub = user.get("subscription") or {}
    tier = sub.get("tier", "oddiy")
    exp = sub.get("expires_at")
    if tier == "oddiy":
        return "oddiy"
    if exp:
        try:
            exp_dt = datetime.fromisoformat(exp)
            if exp_dt < datetime.now(timezone.utc):
                return "oddiy"
        except Exception:
            return "oddiy"
    return tier if tier in TIERS else "oddiy"


def can_use_model(user: dict, model: dict) -> bool:
    if not model.get("enabled", True):
        return False
    need = model.get("min_tier", "oddiy")
    return TIER_RANK.get(get_user_tier(user), 0) >= TIER_RANK.get(need, 0)


def memory_limit(user: dict) -> int:
    return TIER_MEMORY_BYTES[get_user_tier(user)]

# ---------------------------------------------------------------------------
# chat / xotira yordamchilari
# ---------------------------------------------------------------------------

def user_chats(uid: str) -> list:
    chats = load_chats()
    return chats.get(uid, [])


def save_user_chats(uid: str, chat_list: list) -> None:
    chats = load_chats()
    chats[uid] = chat_list
    save_chats(chats)


def calc_memory_used(chat_list: list) -> int:
    total = 0
    for c in chat_list:
        for m in c.get("messages", []):
            total += len((m.get("content") or "").encode("utf-8"))
    return total


def cleanup_expired_messages(chat_list: list) -> list:
    """3 kundan oshgan xabarlarni AI xotirasidan tozalaydi (chat o'zi qoladi)."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=MEMORY_TTL_DAYS)
    for c in chat_list:
        kept = []
        cleared = 0
        for m in c.get("messages", []):
            try:
                ts = datetime.fromisoformat(m.get("ts", ""))
            except Exception:
                ts = datetime.now(timezone.utc)
            if ts >= cutoff or m.get("locked"):
                kept.append(m)
            else:
                cleared += 1
        if cleared and not any(m.get("system_note") for m in kept):
            kept.insert(0, {
                "id": secrets.token_hex(6),
                "role": "system",
                "content": f"[{cleared} ta xabar 3 kundan oshgani uchun xotiradan tozalandi]",
                "ts": now_iso(),
                "system_note": True,
                "locked": True,
            })
        c["messages"] = kept
    return chat_list

# ---------------------------------------------------------------------------
# providerlar / keylar / modellar
# ---------------------------------------------------------------------------

def find_provider(pid: str) -> dict | None:
    return next((p for p in load_providers() if p["id"] == pid), None)


def folder_keys(folder_id: str) -> list[str]:
    return load_keys().get(folder_id, {}).get("keys", [])


def random_key(folder_id: str) -> str | None:
    keys = folder_keys(folder_id)
    return random.choice(keys) if keys else None


def find_model(model_id: str) -> dict | None:
    return next((m for m in load_models() if m["id"] == model_id), None)

# ---------------------------------------------------------------------------
# AI provider chaqiruvi (stream)
# ---------------------------------------------------------------------------

def _provider_endpoint(provider: dict) -> str:
    base = (provider.get("base_url") or "").rstrip("/")
    return f"{base}/chat/completions"


def stream_completion(provider: dict, api_key: str, model_name: str, messages: list,
                      temperature: float = 0.7) -> "Iterable[str]":
    """OpenAI-mos chat completion stream'ini SSE chunk'larga aylantiradi."""
    url = _provider_endpoint(provider)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    # OpenRouter tavsiya qilingan headerlar
    if "openrouter" in (provider.get("base_url") or ""):
        headers["HTTP-Referer"] = "https://aurexai.uz"
        headers["X-Title"] = "AurexAi"
    payload = {
        "model": model_name,
        "messages": messages,
        "stream": True,
        "temperature": temperature,
    }
    try:
        with requests.post(url, headers=headers, json=payload, stream=True, timeout=120) as r:
            if r.status_code >= 400:
                err_body = r.text[:500]
                yield f"\n[Provider xato {r.status_code}: {err_body}]"
                return
            for raw in r.iter_lines(decode_unicode=True):
                if not raw:
                    continue
                if raw.startswith("data: "):
                    data = raw[6:].strip()
                    if data == "[DONE]":
                        return
                    try:
                        obj = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    delta = (((obj.get("choices") or [{}])[0]).get("delta") or {})
                    chunk = delta.get("content") or ""
                    if chunk:
                        yield chunk
    except requests.RequestException as e:
        yield f"\n[Tarmoq xato: {e}]"

# ---------------------------------------------------------------------------
# Saytlar (HTML)
# ---------------------------------------------------------------------------

@app.context_processor
def inject_globals():
    cfg = load_config()
    user = current_user()
    return {
        "site_name": cfg["site_name"],
        "site_tagline": cfg["site_tagline"],
        "site_logo": cfg["site_logo"],
        "telegram_username": cfg["telegram_username"],
        "footer_text": cfg["footer_text"],
        "current_user": user,
        "is_admin": bool(user and user.get("is_admin")),
        "tier": get_user_tier(user) if user else "oddiy",
        "year": datetime.now(timezone.utc).year,
        "tier_prices": TIER_PRICES,
    }


@app.route("/")
def landing():
    return render_template("landing.html", show_loader=True)


@app.route("/login", methods=["GET"])
def login_page():
    if current_user():
        return redirect(url_for("chat_page"))
    return render_template("login.html")


@app.route("/register", methods=["GET"])
def register_page():
    if current_user():
        return redirect(url_for("chat_page"))
    return render_template("register.html")


@app.route("/chat", defaults={"chat_id": None})
@app.route("/chat/<chat_id>")
@login_required
def chat_page(chat_id):
    user = current_user()
    chat_list = cleanup_expired_messages(user_chats(user["id"]))
    save_user_chats(user["id"], chat_list)
    models = [m for m in load_models() if can_use_model(user, m)]
    return render_template("chat.html",
                           chats=chat_list,
                           active_chat_id=chat_id,
                           models=models,
                           memory_used=calc_memory_used(chat_list),
                           memory_limit=memory_limit(user))


@app.route("/catalog")
def catalog_page():
    return render_template("catalog.html")


@app.route("/codex")
@login_required
def codex_page():
    user = current_user()
    if get_user_tier(user) != "plus":
        return render_template("codex.html", locked_tier=True)
    codex = load_codex().get(user["id"], {})
    return render_template("codex.html",
                           locked_tier=False,
                           github_connected=bool(codex.get("github_token")),
                           github_username=codex.get("github_username", ""),
                           used_seconds=codex_used_today(user["id"]),
                           daily_limit=CODEX_DAILY_LIMIT_SECONDS,
                           sessions=codex.get("sessions", []))


@app.route("/admin")
@admin_required
def admin_page():
    cfg = load_config()
    return render_template("admin.html",
                           cfg=cfg,
                           users=load_users(),
                           providers=load_providers(),
                           keys=load_keys(),
                           models=load_models())

# ---------------------------------------------------------------------------
# Auth API
# ---------------------------------------------------------------------------

def _user_by_email(email: str) -> tuple[str, dict] | tuple[None, None]:
    for uid, u in load_users().items():
        if (u.get("email") or "").lower() == email.lower():
            return uid, u
    return None, None


@app.post("/api/register")
def api_register():
    p = request.get_json(silent=True) or {}
    first = (p.get("first_name") or "").strip()
    last = (p.get("last_name") or "").strip()
    email = (p.get("email") or "").strip().lower()
    pwd = p.get("password") or ""
    pwd2 = p.get("password2") or ""
    if not first or not email or not pwd:
        return jsonify({"error": "Ism, email va parol shart"}), 400
    if "@" not in email or "." not in email:
        return jsonify({"error": "Email noto'g'ri"}), 400
    if len(pwd) < 6:
        return jsonify({"error": "Parol kamida 6 ta belgi"}), 400
    if pwd != pwd2:
        return jsonify({"error": "Parollar mos kelmadi"}), 400
    uid_existing, _ = _user_by_email(email)
    if uid_existing:
        return jsonify({"error": "Bu email allaqachon ro'yxatdan o'tgan"}), 400
    uid = uuid.uuid4().hex
    users = load_users()
    users[uid] = {
        "id": uid,
        "first_name": first,
        "last_name": last,
        "email": email,
        "password_hash": generate_password_hash(pwd),
        "created_at": now_iso(),
        "is_admin": False,
        "subscription": {"tier": "oddiy", "expires_at": None, "granted_by": None},
        "telegram": "",
    }
    save_users(users)
    session.permanent = True
    session["uid"] = uid
    return jsonify({"ok": True, "redirect": url_for("chat_page")})


@app.post("/api/login")
def api_login():
    p = request.get_json(silent=True) or {}
    email = (p.get("email") or "").strip().lower()
    pwd = p.get("password") or ""
    uid, user = _user_by_email(email)
    if not user or not check_password_hash(user["password_hash"], pwd):
        return jsonify({"error": "Email yoki parol noto'g'ri"}), 401
    session.permanent = bool(p.get("remember", True))
    session["uid"] = uid
    return jsonify({"ok": True, "redirect": url_for("chat_page")})


@app.post("/api/logout")
def api_logout():
    session.pop("uid", None)
    return jsonify({"ok": True})


@app.get("/api/me")
@login_required
def api_me():
    u = current_user()
    cu = cleanup_expired_messages(user_chats(u["id"]))
    save_user_chats(u["id"], cu)
    return jsonify({
        "id": u["id"],
        "email": u["email"],
        "first_name": u.get("first_name", ""),
        "last_name": u.get("last_name", ""),
        "is_admin": bool(u.get("is_admin")),
        "tier": get_user_tier(u),
        "subscription": u.get("subscription"),
        "memory_used": calc_memory_used(cu),
        "memory_limit": memory_limit(u),
    })

# ---------------------------------------------------------------------------
# Chat API
# ---------------------------------------------------------------------------

@app.get("/api/chats")
@login_required
def api_list_chats():
    u = current_user()
    chat_list = cleanup_expired_messages(user_chats(u["id"]))
    save_user_chats(u["id"], chat_list)
    summary = [{
        "id": c["id"],
        "title": c.get("title", "Yangi chat"),
        "updated_at": c.get("updated_at", c.get("created_at", "")),
        "msg_count": len(c.get("messages", [])),
        "model_id": c.get("model_id"),
    } for c in chat_list]
    summary.sort(key=lambda x: x["updated_at"], reverse=True)
    return jsonify({"chats": summary,
                    "memory_used": calc_memory_used(chat_list),
                    "memory_limit": memory_limit(u)})


@app.post("/api/chats")
@login_required
def api_create_chat():
    u = current_user()
    p = request.get_json(silent=True) or {}
    chat_list = user_chats(u["id"])
    chat = {
        "id": uuid.uuid4().hex,
        "title": p.get("title") or "Yangi chat",
        "model_id": p.get("model_id"),
        "messages": [],
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    chat_list.append(chat)
    save_user_chats(u["id"], chat_list)
    return jsonify({"ok": True, "chat": chat})


@app.get("/api/chats/<chat_id>")
@login_required
def api_get_chat(chat_id):
    u = current_user()
    chat_list = cleanup_expired_messages(user_chats(u["id"]))
    save_user_chats(u["id"], chat_list)
    c = next((x for x in chat_list if x["id"] == chat_id), None)
    if not c:
        return jsonify({"error": "topilmadi"}), 404
    return jsonify({"chat": c})


@app.post("/api/chats/<chat_id>/delete")
@login_required
def api_delete_chat(chat_id):
    u = current_user()
    chat_list = [c for c in user_chats(u["id"]) if c["id"] != chat_id]
    save_user_chats(u["id"], chat_list)
    return jsonify({"ok": True})


@app.post("/api/chats/<chat_id>/rename")
@login_required
def api_rename_chat(chat_id):
    u = current_user()
    p = request.get_json(silent=True) or {}
    title = (p.get("title") or "").strip()[:80]
    chat_list = user_chats(u["id"])
    c = next((x for x in chat_list if x["id"] == chat_id), None)
    if not c:
        return jsonify({"error": "topilmadi"}), 404
    if title:
        c["title"] = title
    save_user_chats(u["id"], chat_list)
    return jsonify({"ok": True})


@app.post("/api/chats/<chat_id>/send")
@login_required
def api_chat_send(chat_id):
    """Foydalanuvchi xabarini saqlaydi va AI javobini SSE bilan stream qiladi."""
    u = current_user()
    p = request.get_json(silent=True) or {}
    text = (p.get("content") or "").strip()
    model_id = p.get("model_id")
    if not text:
        return jsonify({"error": "Xabar bo'sh"}), 400

    chat_list = cleanup_expired_messages(user_chats(u["id"]))
    chat = next((c for c in chat_list if c["id"] == chat_id), None)
    if not chat:
        return jsonify({"error": "Chat topilmadi"}), 404

    if calc_memory_used(chat_list) + len(text.encode("utf-8")) > memory_limit(u):
        return jsonify({"error": "Xotira to'lib qoldi. Eski chatlarni o'chiring yoki obunani yangilang."}), 400

    model = find_model(model_id) if model_id else None
    if not model:
        return jsonify({"error": "Model tanlanmagan yoki topilmadi"}), 400
    if not can_use_model(u, model):
        return jsonify({"error": f"Bu model {model.get('min_tier', 'pro').upper()} obunasi uchun"}), 403

    provider = find_provider(model.get("provider_id"))
    if not provider:
        return jsonify({"error": "Provider topilmadi"}), 400
    api_key = random_key(model.get("key_folder_id"))
    if not api_key:
        return jsonify({"error": "Bu model uchun API key papkasi bo'sh"}), 400

    # foydalanuvchi xabarini saqla
    user_msg = {
        "id": secrets.token_hex(6),
        "role": "user",
        "content": text,
        "ts": now_iso(),
    }
    chat["messages"].append(user_msg)
    chat["model_id"] = model_id
    if chat.get("title", "Yangi chat") == "Yangi chat":
        chat["title"] = text[:48] + ("…" if len(text) > 48 else "")
    chat["updated_at"] = now_iso()
    save_user_chats(u["id"], chat_list)

    # context (system note va lock'larni filtirlab AI'ga)
    context_msgs = [
        {"role": m["role"], "content": m["content"]}
        for m in chat["messages"] if not m.get("system_note")
    ]

    def gen():
        full = ""
        # SSE meta
        yield "event: meta\ndata: " + json.dumps({"chat_id": chat_id, "model": model["display_name"]}) + "\n\n"
        # try with key, on failure fall back to other keys (max 3 attempts)
        attempts = 0
        keys_pool = list(folder_keys(model["key_folder_id"]))
        random.shuffle(keys_pool)
        succeeded = False
        for key in keys_pool[:3]:
            attempts += 1
            stream = stream_completion(provider, key, model["model_name"], context_msgs)
            chunk_received = False
            for chunk in stream:
                if chunk.startswith("\n[Provider xato") or chunk.startswith("\n[Tarmoq xato"):
                    if not chunk_received:
                        # bu key ishlamadi, keyingisiga
                        break
                    full += chunk
                    yield "event: delta\ndata: " + json.dumps({"text": chunk}) + "\n\n"
                else:
                    chunk_received = True
                    full += chunk
                    yield "event: delta\ndata: " + json.dumps({"text": chunk}) + "\n\n"
            if chunk_received:
                succeeded = True
                break
        if not succeeded and not full:
            full = "[Hech bir API key javob bermadi. Admin paneldan keylarni tekshiring.]"
            yield "event: delta\ndata: " + json.dumps({"text": full}) + "\n\n"

        # AI javobini saqla
        chats_now = load_chats()
        my_chats = chats_now.get(u["id"], [])
        c2 = next((c for c in my_chats if c["id"] == chat_id), None)
        if c2 is not None:
            c2["messages"].append({
                "id": secrets.token_hex(6),
                "role": "assistant",
                "content": full,
                "ts": now_iso(),
                "model": model["display_name"],
            })
            c2["updated_at"] = now_iso()
            chats_now[u["id"]] = my_chats
            save_chats(chats_now)
        yield "event: done\ndata: " + json.dumps({"ok": True}) + "\n\n"

    return Response(stream_with_context(gen()), mimetype="text/event-stream")

# ---------------------------------------------------------------------------
# Codex
# ---------------------------------------------------------------------------

def codex_used_today(uid: str) -> int:
    codex = load_codex().get(uid, {})
    today = datetime.now(timezone.utc).date().isoformat()
    return int(codex.get("usage", {}).get(today, 0))


def codex_add_usage(uid: str, seconds: int) -> None:
    codex = load_codex()
    rec = codex.setdefault(uid, {"usage": {}, "sessions": []})
    today = datetime.now(timezone.utc).date().isoformat()
    rec["usage"][today] = int(rec["usage"].get(today, 0)) + int(seconds)
    save_codex(codex)


@app.post("/api/codex/github")
@login_required
def api_codex_github():
    u = current_user()
    if get_user_tier(u) != "plus":
        return jsonify({"error": "Codex faqat PLUS obunada"}), 403
    p = request.get_json(silent=True) or {}
    token = (p.get("token") or "").strip()
    if not token:
        return jsonify({"error": "GitHub token kiriting"}), 400
    # tokenni tekshir
    r = requests.get("https://api.github.com/user", headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }, timeout=15)
    if r.status_code != 200:
        return jsonify({"error": f"GitHub token noto'g'ri ({r.status_code})"}), 400
    gh = r.json()
    codex = load_codex()
    rec = codex.setdefault(u["id"], {"usage": {}, "sessions": []})
    rec["github_token"] = token
    rec["github_username"] = gh.get("login", "")
    save_codex(codex)
    return jsonify({"ok": True, "username": gh.get("login", "")})


@app.post("/api/codex/disconnect")
@login_required
def api_codex_disconnect():
    u = current_user()
    codex = load_codex()
    rec = codex.get(u["id"], {})
    rec.pop("github_token", None)
    rec.pop("github_username", None)
    codex[u["id"]] = rec
    save_codex(codex)
    return jsonify({"ok": True})


@app.post("/api/codex/generate")
@login_required
def api_codex_generate():
    """AI orqali loyiha generatsiya, fayllar JSON dan ZIP'ga."""
    u = current_user()
    if get_user_tier(u) != "plus":
        return jsonify({"error": "Codex faqat PLUS obunada"}), 403
    used = codex_used_today(u["id"])
    if used >= CODEX_DAILY_LIMIT_SECONDS:
        return jsonify({"error": "Bugungi 4 soatlik Codex limiti tugadi. 24 soat ichida tiklanadi."}), 429

    p = request.get_json(silent=True) or {}
    spec = (p.get("spec") or "").strip()
    if not spec:
        return jsonify({"error": "Loyiha tavsifi shart"}), 400

    # Codex modelini topish - admin tomonidan codex_model bayrog'i qo'yilgan
    codex_model = next((m for m in load_models() if m.get("codex")), None)
    if not codex_model:
        return jsonify({"error": "Admin Codex modelini sozlamagan"}), 500
    provider = find_provider(codex_model["provider_id"])
    if not provider:
        return jsonify({"error": "Codex provider topilmadi"}), 500
    api_key = random_key(codex_model["key_folder_id"])
    if not api_key:
        return jsonify({"error": "Codex key papkasi bo'sh"}), 500

    sys_prompt = (
        "Siz AurexAi Codex agentisiz. Foydalanuvchi tavsifi asosida to'liq, ishlaydigan loyiha yarating. "
        "Javobni QAT'IY ravishda quyidagi JSON formatida bering (boshqa hech qanday matn qo'shmang):\n"
        "{\"name\": \"loyiha-nomi\", \"readme\": \"qisqa README matn\", "
        "\"files\": [{\"path\": \"src/index.html\", \"content\": \"...\"}, ...]}\n"
        "Kamida 3-10 ta fayl. Path'lar relativ. Fayllar ishlashi tekshirilgan bo'lsin."
    )
    msgs = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": spec},
    ]

    t0 = time.time()
    full = ""
    keys_pool = list(folder_keys(codex_model["key_folder_id"]))
    random.shuffle(keys_pool)
    for key in keys_pool[:3]:
        full = ""
        for chunk in stream_completion(provider, key, codex_model["model_name"], msgs, temperature=0.4):
            if chunk.startswith("\n[Provider xato") or chunk.startswith("\n[Tarmoq xato"):
                full = ""
                break
            full += chunk
        if full:
            break
    elapsed = int(time.time() - t0)
    codex_add_usage(u["id"], elapsed)

    if not full:
        return jsonify({"error": "AI javob bermadi. Boshqa keyga harakat qiling."}), 502

    # JSON ni tozalash (ba'zi modellar markdown ```json``` o'rab beradi)
    raw = full.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lower().startswith("json"):
            raw = raw[4:]
    try:
        spec_obj = json.loads(raw)
    except json.JSONDecodeError:
        # try to extract { ... } block
        try:
            start = raw.index("{")
            end = raw.rindex("}") + 1
            spec_obj = json.loads(raw[start:end])
        except Exception:
            return jsonify({"error": "Codex javobi JSON emas. Tavsifni boshqacha bering.", "raw": full[:1500]}), 502

    files = spec_obj.get("files") or []
    if not files:
        return jsonify({"error": "Codex bo'sh fayl ro'yxati qaytardi"}), 502

    proj_name = (spec_obj.get("name") or "aurexai-project").replace("/", "-")[:60]
    zip_id = secrets.token_hex(8)
    zip_path = EXPORT_DIR / f"{zip_id}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        if spec_obj.get("readme"):
            zf.writestr(f"{proj_name}/README.md", spec_obj["readme"])
        for f in files:
            path = (f.get("path") or "").lstrip("/").replace("..", "_")
            content = f.get("content") or ""
            zf.writestr(f"{proj_name}/{path}", content)

    sess = {
        "id": zip_id,
        "name": proj_name,
        "spec": spec[:300],
        "file_count": len(files),
        "created_at": now_iso(),
        "elapsed_seconds": elapsed,
        "download_url": url_for("codex_download", zip_id=zip_id),
    }
    codex = load_codex()
    rec = codex.setdefault(u["id"], {"usage": {}, "sessions": []})
    rec["sessions"].insert(0, sess)
    rec["sessions"] = rec["sessions"][:30]
    save_codex(codex)
    return jsonify({"ok": True, "session": sess, "used_seconds": codex_used_today(u["id"])})


@app.get("/codex/download/<zip_id>")
@login_required
def codex_download(zip_id):
    if not zip_id.isalnum():
        abort(400)
    fp = EXPORT_DIR / f"{zip_id}.zip"
    if not fp.exists():
        abort(404)
    return send_file(fp, as_attachment=True, download_name=f"{zip_id}.zip")


@app.post("/api/codex/push")
@login_required
def api_codex_push():
    """Generatsiya qilingan ZIP faylini yangi GitHub repo'ga yuklaydi."""
    user = current_user()
    if get_user_tier(user) != "plus":
        return jsonify({"error": "Codex faqat PLUS obunada"}), 403
    codex = load_codex()
    rec = codex.get(user["id"], {}) or {}
    token = rec.get("github_token")
    if not token:
        return jsonify({"error": "Avval GitHub tokenni ulang"}), 400

    p = request.get_json(silent=True) or {}
    session_id = (p.get("session_id") or "").strip()
    repo_name = (p.get("repo_name") or "").strip().replace(" ", "-")
    private = bool(p.get("private", False))
    if not session_id or not session_id.isalnum():
        return jsonify({"error": "session_id noto'g'ri"}), 400
    if not repo_name or not all(c.isalnum() or c in "-_." for c in repo_name) or len(repo_name) > 80:
        return jsonify({"error": "Repo nomi: 1-80 ta belgi, harf/raqam/-/_/. dan iborat"}), 400

    sess = next((s for s in rec.get("sessions", []) if s["id"] == session_id), None)
    if not sess:
        return jsonify({"error": "Session topilmadi"}), 404
    zip_path = EXPORT_DIR / f"{session_id}.zip"
    if not zip_path.exists():
        return jsonify({"error": "ZIP fayl topilmadi"}), 404

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    # 1) Repo yaratish (auto_init = True bo'lsa default branch va boshlang'ich commit yaratiladi)
    create = requests.post(
        "https://api.github.com/user/repos",
        headers=headers,
        json={
            "name": repo_name,
            "private": private,
            "auto_init": True,
            "description": f"AurexAi Codex: {sess.get('spec', '')[:80]}",
        },
        timeout=20,
    )
    if create.status_code not in (200, 201):
        return jsonify({
            "error": f"Repo yaratilmadi ({create.status_code})",
            "detail": create.text[:300],
        }), 502
    repo = create.json()
    owner_login = repo["owner"]["login"]
    repo_full = f"{owner_login}/{repo_name}"
    repo_url = repo["html_url"]
    default_branch = repo.get("default_branch", "main")

    # 2) Fayllarni Contents API orqali yuklash
    uploaded = 0
    failed = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        for entry in zf.namelist():
            if entry.endswith("/"):
                continue
            try:
                content = zf.read(entry)
            except KeyError:
                continue
            # ZIP ichida fayllar "{proj}/path/file" ko'rinishida — root prefiksini olib tashlaymiz
            parts = entry.split("/", 1)
            inner_path = parts[1] if len(parts) > 1 else parts[0]
            if not inner_path or inner_path == "README.md":
                # README.md auto_init tomonidan yaratilgan — uni almashtiramiz
                pass
            b64 = base64.b64encode(content).decode("ascii")
            put_url = f"https://api.github.com/repos/{repo_full}/contents/{inner_path}"
            # Mavjud bo'lsa SHA olish kerak
            sha = None
            existing = requests.get(put_url, headers=headers, params={"ref": default_branch}, timeout=15)
            if existing.status_code == 200:
                try:
                    sha = existing.json().get("sha")
                except Exception:
                    sha = None
            payload = {
                "message": f"Add {inner_path}",
                "content": b64,
                "branch": default_branch,
            }
            if sha:
                payload["sha"] = sha
            put = requests.put(put_url, headers=headers, json=payload, timeout=20)
            if put.status_code in (200, 201):
                uploaded += 1
            else:
                failed.append({"path": inner_path, "code": put.status_code})

    # 3) Sessionga repo URL'ini yozib qo'yamiz
    codex_all = load_codex()
    rec2 = codex_all.get(user["id"], {}) or {}
    for s in rec2.get("sessions", []):
        if s["id"] == session_id:
            s["repo_url"] = repo_url
            break
    codex_all[user["id"]] = rec2
    save_codex(codex_all)

    return jsonify({
        "ok": True,
        "repo_url": repo_url,
        "uploaded": uploaded,
        "failed": failed[:5],
    })

# ---------------------------------------------------------------------------
# ADMIN: site config
# ---------------------------------------------------------------------------

@app.post("/api/admin/site")
@admin_required
def api_admin_site():
    p = request.get_json(silent=True) or {}
    cfg = load_config()
    for k in ("site_name", "site_tagline", "site_logo", "telegram_username", "footer_text"):
        if k in p:
            cfg[k] = (p[k] or "").strip()
    save_config(cfg)
    return jsonify({"ok": True, "config": cfg})

# ---------------------------------------------------------------------------
# ADMIN: providerlar
# ---------------------------------------------------------------------------

@app.post("/api/admin/providers")
@admin_required
def api_admin_add_provider():
    p = request.get_json(silent=True) or {}
    name = (p.get("name") or "").strip()
    base_url = (p.get("base_url") or "").strip().rstrip("/")
    if not name or not base_url:
        return jsonify({"error": "Nom va base_url shart"}), 400
    providers = load_providers()
    pid = uuid.uuid4().hex[:10]
    providers.append({"id": pid, "name": name, "base_url": base_url})
    save_providers(providers)
    return jsonify({"ok": True, "provider": {"id": pid, "name": name, "base_url": base_url}})


@app.post("/api/admin/providers/<pid>/delete")
@admin_required
def api_admin_delete_provider(pid):
    providers = [p for p in load_providers() if p["id"] != pid]
    save_providers(providers)
    return jsonify({"ok": True})

# ---------------------------------------------------------------------------
# ADMIN: API key papkalari
# ---------------------------------------------------------------------------

@app.post("/api/admin/keys/folders")
@admin_required
def api_admin_create_folder():
    p = request.get_json(silent=True) or {}
    name = (p.get("name") or "").strip()
    provider_id = (p.get("provider_id") or "").strip()
    if not name or not provider_id:
        return jsonify({"error": "Papka nomi va provider shart"}), 400
    if not find_provider(provider_id):
        return jsonify({"error": "Provider topilmadi"}), 400
    keys = load_keys()
    fid = uuid.uuid4().hex[:10]
    keys[fid] = {"id": fid, "name": name, "provider_id": provider_id, "keys": []}
    save_keys(keys)
    return jsonify({"ok": True, "folder": keys[fid]})


@app.post("/api/admin/keys/folders/<fid>/delete")
@admin_required
def api_admin_delete_folder(fid):
    keys = load_keys()
    keys.pop(fid, None)
    save_keys(keys)
    return jsonify({"ok": True})


@app.post("/api/admin/keys/folders/<fid>/keys")
@admin_required
def api_admin_add_key(fid):
    p = request.get_json(silent=True) or {}
    key = (p.get("key") or "").strip()
    if not key:
        return jsonify({"error": "Key bo'sh"}), 400
    keys = load_keys()
    if fid not in keys:
        return jsonify({"error": "Papka topilmadi"}), 404
    if key in keys[fid]["keys"]:
        return jsonify({"error": "Bu key allaqachon mavjud"}), 400
    keys[fid]["keys"].append(key)
    save_keys(keys)
    return jsonify({"ok": True, "count": len(keys[fid]["keys"])})


@app.post("/api/admin/keys/folders/<fid>/keys/delete")
@admin_required
def api_admin_remove_key(fid):
    p = request.get_json(silent=True) or {}
    idx = p.get("index")
    keys = load_keys()
    if fid not in keys:
        return jsonify({"error": "Papka topilmadi"}), 404
    try:
        idx = int(idx)
        keys[fid]["keys"].pop(idx)
    except Exception:
        return jsonify({"error": "Index xato"}), 400
    save_keys(keys)
    return jsonify({"ok": True})

# ---------------------------------------------------------------------------
# ADMIN: modellar
# ---------------------------------------------------------------------------

@app.post("/api/admin/models")
@admin_required
def api_admin_add_model():
    p = request.get_json(silent=True) or {}
    display = (p.get("display_name") or "").strip()
    model_name = (p.get("model_name") or "").strip()
    provider_id = (p.get("provider_id") or "").strip()
    folder_id = (p.get("key_folder_id") or "").strip()
    min_tier = (p.get("min_tier") or "oddiy").strip()
    enabled = bool(p.get("enabled", True))
    codex = bool(p.get("codex", False))
    if not display or not model_name or not provider_id or not folder_id:
        return jsonify({"error": "Barcha maydonlar shart"}), 400
    if min_tier not in TIERS:
        return jsonify({"error": "tier noto'g'ri"}), 400
    if not find_provider(provider_id):
        return jsonify({"error": "Provider topilmadi"}), 400
    if folder_id not in load_keys():
        return jsonify({"error": "Key papka topilmadi"}), 400
    models = load_models()
    if codex:
        for m in models:
            m["codex"] = False
    mid = uuid.uuid4().hex[:10]
    models.append({
        "id": mid,
        "display_name": display,
        "model_name": model_name,
        "provider_id": provider_id,
        "key_folder_id": folder_id,
        "min_tier": min_tier,
        "enabled": enabled,
        "codex": codex,
    })
    save_models(models)
    return jsonify({"ok": True})


@app.post("/api/admin/models/<mid>/update")
@admin_required
def api_admin_update_model(mid):
    p = request.get_json(silent=True) or {}
    models = load_models()
    m = next((x for x in models if x["id"] == mid), None)
    if not m:
        return jsonify({"error": "Topilmadi"}), 404
    for k in ("display_name", "model_name", "provider_id", "key_folder_id", "min_tier"):
        if k in p:
            m[k] = (p[k] or "").strip()
    if "enabled" in p:
        m["enabled"] = bool(p["enabled"])
    if "codex" in p and p["codex"]:
        for x in models:
            x["codex"] = False
        m["codex"] = True
    elif "codex" in p:
        m["codex"] = False
    save_models(models)
    return jsonify({"ok": True})


@app.post("/api/admin/models/<mid>/delete")
@admin_required
def api_admin_delete_model(mid):
    models = [x for x in load_models() if x["id"] != mid]
    save_models(models)
    return jsonify({"ok": True})

# ---------------------------------------------------------------------------
# ADMIN: foydalanuvchilar va obunalar
# ---------------------------------------------------------------------------

@app.post("/api/admin/users/<uid>/subscription")
@admin_required
def api_admin_grant_subscription(uid):
    p = request.get_json(silent=True) or {}
    tier = (p.get("tier") or "oddiy").strip()
    days = int(p.get("days") or 30)
    if tier not in TIERS:
        return jsonify({"error": "tier noto'g'ri"}), 400
    users = load_users()
    if uid not in users:
        return jsonify({"error": "Foydalanuvchi topilmadi"}), 404
    if tier == "oddiy":
        users[uid]["subscription"] = {"tier": "oddiy", "expires_at": None, "granted_by": current_user()["id"]}
    else:
        exp = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()
        users[uid]["subscription"] = {"tier": tier, "expires_at": exp, "granted_by": current_user()["id"]}
    save_users(users)
    return jsonify({"ok": True, "subscription": users[uid]["subscription"]})


@app.post("/api/admin/users/<uid>/clear_chats")
@admin_required
def api_admin_clear_chats(uid):
    chats = load_chats()
    chats[uid] = []
    save_chats(chats)
    return jsonify({"ok": True})


@app.post("/api/admin/users/<uid>/delete")
@admin_required
def api_admin_delete_user(uid):
    users = load_users()
    if uid in users:
        if users[uid].get("is_admin"):
            return jsonify({"error": "Adminni o'chirib bo'lmaydi"}), 400
        users.pop(uid)
        save_users(users)
    chats = load_chats()
    chats.pop(uid, None)
    save_chats(chats)
    return jsonify({"ok": True})

# ---------------------------------------------------------------------------
# Bootstrap
# ---------------------------------------------------------------------------

def _bootstrap():
    save_config(load_config())
    users = load_users()
    if not any(u.get("is_admin") for u in users.values()):
        uid = uuid.uuid4().hex
        users[uid] = {
            "id": uid,
            "first_name": "Admin",
            "last_name": "AurexAi",
            "email": ADMIN_EMAIL,
            "password_hash": generate_password_hash(ADMIN_PASSWORD_DEFAULT),
            "created_at": now_iso(),
            "is_admin": True,
            "subscription": {"tier": "plus", "expires_at": None, "granted_by": None},
            "telegram": "",
        }
        save_users(users)
    # boshlang'ich provider/papka (faqat ko'rsatish uchun, key admin tomonidan qo'shiladi)
    if not load_providers():
        save_providers([{
            "id": "openrouter",
            "name": "OpenRouter",
            "base_url": "https://openrouter.ai/api/v1",
        }])
    if not load_keys():
        save_keys({"default": {"id": "default", "name": "Default papka",
                               "provider_id": "openrouter", "keys": []}})


_bootstrap()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=True)
