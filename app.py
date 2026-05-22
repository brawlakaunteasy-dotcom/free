"""themcdomain.uz - free subdomain hosting with Cloudflare integration.

A small Flask app that lets users sign up and claim free subdomains
under root domains configured by the admin. Each user can claim up to
5 subdomains (non-removable) and point each one at an IP/port via TCP
forwarding records (intended for Minecraft servers).
"""

import json
import os
import secrets
import time
from datetime import datetime
from functools import wraps
from pathlib import Path

import requests
from flask import (
    Flask,
    abort,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

USERS_FILE = DATA_DIR / "users.json"
DOMAINS_FILE = DATA_DIR / "domains.json"
CONFIG_FILE = DATA_DIR / "config.json"

MAX_DOMAINS_PER_USER = 5
ADMIN_USERNAME_KEY = "admin_username"

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "themc-domain-uz-dev-secret-change-me")


# ---------------------------------------------------------------------------
# storage helpers
# ---------------------------------------------------------------------------
def _read_json(path: Path, default):
    if not path.exists():
        path.write_text(json.dumps(default, indent=2))
        return default
    try:
        return json.loads(path.read_text() or json.dumps(default))
    except json.JSONDecodeError:
        return default


def _write_json(path: Path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False))


def load_users():
    return _read_json(USERS_FILE, {})


def save_users(users):
    _write_json(USERS_FILE, users)


def load_domains():
    return _read_json(DOMAINS_FILE, [])


def save_domains(domains):
    _write_json(DOMAINS_FILE, domains)


def load_config():
    default = {
        "cloudflare_api_token": "",
        "root_domains": [
            # {"domain": "themcdomain.uz", "zone_id": "", "active": True}
        ],
        ADMIN_USERNAME_KEY: "admin",
    }
    cfg = _read_json(CONFIG_FILE, default)
    # backfill missing keys
    for k, v in default.items():
        cfg.setdefault(k, v)
    return cfg


def save_config(cfg):
    _write_json(CONFIG_FILE, cfg)


# ---------------------------------------------------------------------------
# auth helpers
# ---------------------------------------------------------------------------
def current_user():
    username = session.get("user")
    if not username:
        return None
    users = load_users()
    return users.get(username)


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not current_user():
            if request.is_json or request.path.startswith("/api/"):
                return jsonify({"error": "auth_required"}), 401
            return redirect(url_for("login_page"))
        return view(*args, **kwargs)

    return wrapper


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        cfg = load_config()
        if not user or user.get("username") != cfg.get(ADMIN_USERNAME_KEY):
            if request.is_json or request.path.startswith("/api/"):
                return jsonify({"error": "admin_required"}), 403
            return redirect(url_for("login_page"))
        return view(*args, **kwargs)

    return wrapper


# ---------------------------------------------------------------------------
# cloudflare helpers
# ---------------------------------------------------------------------------
def cf_request(method, path, token, json_body=None):
    """Call Cloudflare API. Returns (ok, payload)."""
    if not token:
        return False, {"error": "no_token"}
    url = f"https://api.cloudflare.com/client/v4{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    try:
        resp = requests.request(method, url, headers=headers, json=json_body, timeout=15)
        data = resp.json()
    except Exception as exc:  # network/JSON failure
        return False, {"error": "cf_request_failed", "detail": str(exc)}
    return data.get("success", False), data


def cf_create_record(zone_id, token, name, content, record_type="A"):
    body = {"type": record_type, "name": name, "content": content, "ttl": 1, "proxied": False}
    return cf_request("POST", f"/zones/{zone_id}/dns_records", token, body)


def cf_create_srv(zone_id, token, service_name, target_host, port, weight=5, priority=0):
    """Create an SRV record for a Minecraft TCP service."""
    body = {
        "type": "SRV",
        "data": {
            "service": "_minecraft",
            "proto": "_tcp",
            "name": service_name,
            "priority": priority,
            "weight": weight,
            "port": port,
            "target": target_host,
        },
        "ttl": 1,
    }
    return cf_request("POST", f"/zones/{zone_id}/dns_records", token, body)


# ---------------------------------------------------------------------------
# pages
# ---------------------------------------------------------------------------
@app.route("/")
def landing():
    cfg = load_config()
    users = load_users()
    domains = load_domains()
    return render_template(
        "landing.html",
        user=current_user(),
        users_count=len(users),
        domains_count=len(domains),
        root_domains=[r["domain"] for r in cfg["root_domains"] if r.get("active")],
    )


@app.route("/login", methods=["GET"])
def login_page():
    if current_user():
        return redirect(url_for("dashboard"))
    return render_template("login.html")


@app.route("/register", methods=["GET"])
def register_page():
    if current_user():
        return redirect(url_for("dashboard"))
    return render_template("register.html")


@app.route("/welcome")
@login_required
def welcome_page():
    """First-login slideshow."""
    return render_template("welcome.html", user=current_user())


@app.route("/dashboard")
@login_required
def dashboard():
    return redirect(url_for("my_domains_page"))


@app.route("/dashboard/domains")
@login_required
def my_domains_page():
    user = current_user()
    domains = [d for d in load_domains() if d["owner"] == user["username"]]
    return render_template("dashboard.html", section="domains", user=user, domains=domains)


@app.route("/dashboard/order")
@login_required
def order_page():
    user = current_user()
    cfg = load_config()
    roots = [r for r in cfg["root_domains"] if r.get("active")]
    user_domain_count = sum(1 for d in load_domains() if d["owner"] == user["username"])
    return render_template(
        "dashboard.html",
        section="order",
        user=user,
        root_domains=roots,
        user_domain_count=user_domain_count,
        max_domains=MAX_DOMAINS_PER_USER,
    )


@app.route("/dashboard/settings")
@login_required
def settings_page():
    return render_template("dashboard.html", section="settings", user=current_user())


@app.route("/dashboard/profile")
@login_required
def profile_page():
    user = current_user()
    domains = [d for d in load_domains() if d["owner"] == user["username"]]
    return render_template("dashboard.html", section="profile", user=user, domains=domains)


@app.route("/dashboard/domain/<domain_id>")
@login_required
def domain_detail(domain_id):
    user = current_user()
    domains = load_domains()
    domain = next((d for d in domains if d["id"] == domain_id), None)
    if not domain or domain["owner"] != user["username"]:
        abort(404)
    return render_template("domain_detail.html", user=user, domain=domain)


@app.route("/admin")
@admin_required
def admin_page():
    cfg = load_config()
    users = load_users()
    domains = load_domains()
    return render_template(
        "admin.html",
        user=current_user(),
        config=cfg,
        users=users,
        domains=domains,
    )


# ---------------------------------------------------------------------------
# auth API
# ---------------------------------------------------------------------------
@app.post("/api/register")
def api_register():
    payload = request.get_json(silent=True) or request.form
    username = (payload.get("username") or "").strip().lower()
    email = (payload.get("email") or "").strip().lower()
    password = payload.get("password") or ""
    if not username or not password:
        return jsonify({"error": "username va parol shart"}), 400
    if len(username) < 3 or not username.replace("_", "").isalnum():
        return jsonify({"error": "username faqat harf/raqam, kamida 3 ta belgi"}), 400
    if len(password) < 6:
        return jsonify({"error": "parol kamida 6 ta belgi bo'lsin"}), 400
    users = load_users()
    if username in users:
        return jsonify({"error": "bu username band"}), 400
    users[username] = {
        "username": username,
        "email": email,
        "password_hash": generate_password_hash(password),
        "created_at": datetime.utcnow().isoformat(),
        "first_login": True,
        "settings": {"eco_mode": False},
    }
    save_users(users)
    session["user"] = username
    return jsonify({"ok": True, "redirect": url_for("welcome_page")})


@app.post("/api/login")
def api_login():
    payload = request.get_json(silent=True) or request.form
    identifier = (payload.get("username") or "").strip().lower()
    password = payload.get("password") or ""
    users = load_users()
    user = users.get(identifier)
    if not user:
        # try by email
        user = next((u for u in users.values() if u.get("email") == identifier), None)
    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "username yoki parol noto'g'ri"}), 401
    session["user"] = user["username"]
    redirect_url = url_for("welcome_page") if user.get("first_login") else url_for("dashboard")
    return jsonify({"ok": True, "redirect": redirect_url})


@app.post("/api/logout")
def api_logout():
    session.pop("user", None)
    return jsonify({"ok": True})


@app.post("/api/welcome/done")
@login_required
def api_welcome_done():
    users = load_users()
    user = users[session["user"]]
    user["first_login"] = False
    save_users(users)
    return jsonify({"ok": True, "redirect": url_for("dashboard")})


# ---------------------------------------------------------------------------
# stats
# ---------------------------------------------------------------------------
@app.get("/api/stats")
def api_stats():
    users = load_users()
    domains = load_domains()
    cfg = load_config()
    return jsonify(
        {
            "users": len(users),
            "domains": len(domains),
            "active_domains": sum(1 for d in domains if d.get("ip")),
            "root_domains": [r["domain"] for r in cfg["root_domains"] if r.get("active")],
            "max_per_user": MAX_DOMAINS_PER_USER,
        }
    )


# ---------------------------------------------------------------------------
# user settings
# ---------------------------------------------------------------------------
@app.post("/api/settings")
@login_required
def api_settings():
    payload = request.get_json(silent=True) or {}
    users = load_users()
    user = users[session["user"]]
    user.setdefault("settings", {})
    if "eco_mode" in payload:
        user["settings"]["eco_mode"] = bool(payload["eco_mode"])
    save_users(users)
    return jsonify({"ok": True, "settings": user["settings"]})


# ---------------------------------------------------------------------------
# domains
# ---------------------------------------------------------------------------
def _is_subdomain_taken(full_name, domains):
    return any(d["full_name"].lower() == full_name.lower() for d in domains)


@app.get("/api/domains")
@login_required
def api_my_domains():
    user = current_user()
    domains = [d for d in load_domains() if d["owner"] == user["username"]]
    return jsonify({"domains": domains, "max": MAX_DOMAINS_PER_USER})


@app.post("/api/domains")
@login_required
def api_create_domain():
    user = current_user()
    payload = request.get_json(silent=True) or {}
    sub = (payload.get("subdomain") or "").strip().lower()
    root = (payload.get("root") or "").strip().lower()
    if not sub or not root:
        return jsonify({"error": "subdomain va root shart"}), 400
    if not sub.replace("-", "").isalnum() or len(sub) > 32 or len(sub) < 2:
        return jsonify({"error": "subdomain 2-32 belgi, faqat harf/raqam/-"}), 400
    cfg = load_config()
    root_entry = next(
        (r for r in cfg["root_domains"] if r["domain"].lower() == root and r.get("active")),
        None,
    )
    if not root_entry:
        return jsonify({"error": "bunday root domain mavjud emas"}), 400
    domains = load_domains()
    user_domains = [d for d in domains if d["owner"] == user["username"]]
    if len(user_domains) >= MAX_DOMAINS_PER_USER:
        return jsonify({"error": f"maksimum {MAX_DOMAINS_PER_USER} ta domain olish mumkin"}), 400
    full_name = f"{sub}.{root}"
    if _is_subdomain_taken(full_name, domains):
        return jsonify({"error": "bu subdomain allaqachon band"}), 400
    domain_id = secrets.token_hex(8)
    new_domain = {
        "id": domain_id,
        "owner": user["username"],
        "subdomain": sub,
        "root": root,
        "full_name": full_name,
        "ip": "",
        "port": 25565,
        "created_at": datetime.utcnow().isoformat(),
        "cf_record_id": "",
        "cf_srv_id": "",
    }
    domains.append(new_domain)
    save_domains(domains)
    return jsonify({"ok": True, "domain": new_domain})


@app.post("/api/domains/<domain_id>/ip")
@login_required
def api_set_domain_ip(domain_id):
    user = current_user()
    payload = request.get_json(silent=True) or {}
    ip = (payload.get("ip") or "").strip()
    try:
        port = int(payload.get("port") or 25565)
    except (TypeError, ValueError):
        return jsonify({"error": "port noto'g'ri"}), 400
    if not ip:
        return jsonify({"error": "IP shart"}), 400
    if not (1 <= port <= 65535):
        return jsonify({"error": "port 1-65535 oraliqda bo'lsin"}), 400

    domains = load_domains()
    domain = next((d for d in domains if d["id"] == domain_id), None)
    if not domain or domain["owner"] != user["username"]:
        return jsonify({"error": "domain topilmadi"}), 404

    cfg = load_config()
    root_entry = next(
        (r for r in cfg["root_domains"] if r["domain"].lower() == domain["root"]),
        None,
    )
    cf_status = {"synced": False, "message": "Cloudflare sozlanmagan, faqat lokal saqlandi"}
    if root_entry and cfg.get("cloudflare_api_token") and root_entry.get("zone_id"):
        token = cfg["cloudflare_api_token"]
        zone_id = root_entry["zone_id"]
        ok_a, data_a = cf_create_record(zone_id, token, domain["full_name"], ip)
        if ok_a:
            domain["cf_record_id"] = data_a.get("result", {}).get("id", "")
            ok_srv, data_srv = cf_create_srv(zone_id, token, domain["full_name"], domain["full_name"], port)
            if ok_srv:
                domain["cf_srv_id"] = data_srv.get("result", {}).get("id", "")
                cf_status = {"synced": True, "message": "Cloudflare ga sinxronlandi (A + SRV TCP)"}
            else:
                cf_status = {"synced": False, "message": f"A yozildi, SRV xato: {data_srv}"}
        else:
            cf_status = {"synced": False, "message": f"Cloudflare xato: {data_a}"}

    domain["ip"] = ip
    domain["port"] = port
    domain["protocol"] = "TCP"
    domain["service"] = "minecraft"
    domain["updated_at"] = datetime.utcnow().isoformat()
    save_domains(domains)
    return jsonify({"ok": True, "domain": domain, "cloudflare": cf_status})


# ---------------------------------------------------------------------------
# admin api
# ---------------------------------------------------------------------------
@app.post("/api/admin/cloudflare")
@admin_required
def api_admin_cloudflare():
    payload = request.get_json(silent=True) or {}
    cfg = load_config()
    if "token" in payload:
        cfg["cloudflare_api_token"] = (payload.get("token") or "").strip()
    save_config(cfg)
    return jsonify({"ok": True})


@app.post("/api/admin/roots")
@admin_required
def api_admin_add_root():
    payload = request.get_json(silent=True) or {}
    domain = (payload.get("domain") or "").strip().lower()
    zone_id = (payload.get("zone_id") or "").strip()
    if not domain:
        return jsonify({"error": "domain shart"}), 400
    cfg = load_config()
    existing = next((r for r in cfg["root_domains"] if r["domain"] == domain), None)
    if existing:
        existing["zone_id"] = zone_id or existing.get("zone_id", "")
        existing["active"] = True
    else:
        cfg["root_domains"].append({"domain": domain, "zone_id": zone_id, "active": True})
    save_config(cfg)
    return jsonify({"ok": True, "roots": cfg["root_domains"]})


@app.post("/api/admin/roots/<domain>/toggle")
@admin_required
def api_admin_toggle_root(domain):
    cfg = load_config()
    entry = next((r for r in cfg["root_domains"] if r["domain"] == domain.lower()), None)
    if not entry:
        return jsonify({"error": "topilmadi"}), 404
    entry["active"] = not entry.get("active", True)
    save_config(cfg)
    return jsonify({"ok": True, "active": entry["active"]})


@app.post("/api/admin/roots/<domain>/delete")
@admin_required
def api_admin_delete_root(domain):
    cfg = load_config()
    cfg["root_domains"] = [r for r in cfg["root_domains"] if r["domain"] != domain.lower()]
    save_config(cfg)
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# bootstrap
# ---------------------------------------------------------------------------
def _bootstrap_admin():
    """Ensure config exists and create default admin if no users."""
    cfg = load_config()
    save_config(cfg)
    users = load_users()
    admin_name = cfg.get(ADMIN_USERNAME_KEY, "admin")
    if admin_name not in users:
        users[admin_name] = {
            "username": admin_name,
            "email": "admin@themcdomain.uz",
            "password_hash": generate_password_hash("admin123"),
            "created_at": datetime.utcnow().isoformat(),
            "first_login": False,
            "settings": {"eco_mode": False},
            "is_admin": True,
        }
        save_users(users)
    if not cfg["root_domains"]:
        cfg["root_domains"] = [
            {"domain": "themcdomain.uz", "zone_id": "", "active": True},
        ]
        save_config(cfg)


_bootstrap_admin()


@app.context_processor
def inject_globals():
    user = current_user()
    cfg = load_config()
    return {
        "site_name": "themcdomain.uz",
        "current_user": user,
        "is_admin": bool(user and user["username"] == cfg.get(ADMIN_USERNAME_KEY)),
        "year": datetime.utcnow().year,
    }


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=True)
