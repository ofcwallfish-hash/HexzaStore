import os, json, random, string, re
from datetime import datetime
from flask import Flask, request, jsonify, render_template, session, redirect, url_for
from werkzeug.utils import secure_filename
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

app = Flask(__name__)
app.secret_key = 'hexzastore_2026_' + os.urandom(16).hex()

@app.after_request
def add_security_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    response.headers['X-XSS-Protection'] = '1; mode=block'
    return response

limiter = Limiter(get_remote_address, app=app, default_limits=["200 per day", "50 per hour"])

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(BASE, "config.json")
INVOICES_DIR = os.path.join(BASE, "invoices")
UPLOAD_DIR = os.path.join(BASE, "uploads")
STOK_DIR = os.path.join(BASE, "stok")
os.makedirs(INVOICES_DIR, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(STOK_DIR, exist_ok=True)

ALLOWED_EXT = {'png', 'jpg', 'jpeg'}
ALLOWED_STOK_EXT = {'txt'}

def load_cfg():
    with open(CONFIG_FILE, encoding="utf-8") as f: return json.load(f)

def save_cfg(cfg):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f: json.dump(cfg, f, indent=2, ensure_ascii=False)

def allowed_file(filename, exts=ALLOWED_EXT):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in exts

def is_valid_phone(phone):
    return re.match(r'^(\+?62|0)8[1-9][0-9]{7,11}$', phone) is not None

def count_stock(file_path):
    if not os.path.exists(file_path): return 0
    with open(file_path, encoding="utf-8") as f:
        return len([l for l in f.read().splitlines() if l.strip()])

def take_stock(file_path, qty):
    if not os.path.exists(file_path): return []
    with open(file_path, encoding="utf-8") as f:
        lines = [l for l in f.read().splitlines() if l.strip()]
    taken = lines[:qty]
    remaining = lines[qty:]
    with open(file_path, "w", encoding="utf-8") as f:
        f.write("\n".join(remaining))
    return taken

# ================= ROUTE PUBLIK =================
@app.route("/")
def index(): return render_template("index.html")

@app.route("/api/config")
def api_config():
    cfg = load_cfg()
    products = []
    for p in cfg["products"]:
        sf = os.path.join(BASE, p["stock_file"])
        products.append({
            "id": p["id"], "name": p["name"], "desc": p.get("desc", ""),
            "price": p["price"], "min_order": p["min_order"],
            "stock": count_stock(sf)
        })
    return jsonify({
        "wa_number": cfg["wa_number"],
        "qris_image": cfg.get("qris_image", ""),
        "profile_url": cfg.get("profile_url", ""),
        "spin_wheel_color": cfg.get("spin_wheel_color", "#ff2a55,#000000"),
        "spin_wheel_limit": cfg.get("spin_wheel_limit", 1),
        "tutorial_cookie_hp": cfg.get("tutorial_cookie_hp", ""),
        "tutorial_cookie_laptop": cfg.get("tutorial_cookie_laptop", ""),
        "tutorial_ress": cfg.get("tutorial_ress", ""),
        "tutorial_cara_cepat": cfg.get("tutorial_cara_cepat", ""),
        "products": products,
        "spin_wheel_items": cfg.get("spin_wheel_items", []),
        "cara_cepat": cfg.get("cara_cepat", ""),
    })  

@app.route("/api/create-invoice", methods=["POST"])
def create_invoice():
    data = request.get_json()
    items = data.get("items", [])
    wa = data.get("wa", "")
    if not items or not is_valid_phone(wa):
        return jsonify({"ok": False, "error": "Data tidak lengkap / WA tidak valid"}), 400
    cfg = load_cfg()
    prod_map = {p["id"]: p for p in cfg["products"]}
    total = 0; detail = []; taken_items = []
    for it in items:
        p = prod_map.get(it["id"])
        if not p: return jsonify({"ok": False, "error": "Produk tidak valid"}), 400
        qty = int(it["qty"])
        if qty < p["min_order"]: return jsonify({"ok": False, "error": f"{p['name']} min {p['min_order']}"}), 400
        sf = os.path.join(BASE, p["stock_file"])
        if count_stock(sf) < qty: return jsonify({"ok": False, "error": f"Stok {p['name']} tidak cukup"}), 400
        total += qty * p["price"]
        taken = take_stock(sf, qty)
        detail.append({"id": p["id"], "name": p["name"], "qty": qty, "price": p["price"], "items": taken})
        taken_items.extend(taken)
    inv_id = "INV-" + ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
    inv = {"id": inv_id, "wa": wa, "items": detail, "total": total,
           "status": "PENDING", "created_at": datetime.now().isoformat(), "bukti": None}
    with open(os.path.join(INVOICES_DIR, f"{inv_id}.json"), "w") as f: json.dump(inv, f, indent=2)
    return jsonify({"ok": True, "invoice_id": inv_id, "taken_items": taken_items})

@app.route("/api/upload-bukti/<inv_id>", methods=["POST"])
def upload_bukti(inv_id):
    if not re.match(r'^INV-[A-Z0-9]{6}$', inv_id): return jsonify({"ok": False, "error": "ID tidak valid"}), 400
    f = request.files.get("file")
    if not f or not allowed_file(f.filename): return jsonify({"ok": False, "error": "File harus JPG/PNG"}), 400
    f.seek(0, os.SEEK_END)
    if f.tell() > 5 * 1024 * 1024: return jsonify({"ok": False, "error": "File maksimal 5MB"}), 400
    f.seek(0)
    safe_name = secure_filename(f.filename)
    fname = f"bukti_{inv_id}_{safe_name}"
    f.save(os.path.join(UPLOAD_DIR, fname))
    inv_path = os.path.join(INVOICES_DIR, f"{inv_id}.json")
    if os.path.exists(inv_path):
        with open(inv_path) as file: inv = json.load(file)
        inv["bukti"] = fname
        with open(inv_path, "w") as file: json.dump(inv, file, indent=2)
    return jsonify({"ok": True})

@app.route("/api/invoice/<inv_id>")
def get_invoice(inv_id):
    if not re.match(r'^INV-[A-Z0-9]{6}$', inv_id): return jsonify({"ok": False}), 400
    p = os.path.join(INVOICES_DIR, f"{inv_id}.json")
    if not os.path.exists(p): return jsonify({"ok": False}), 404
    with open(p) as f: return jsonify({"ok": True, "invoice": json.load(f)})

@app.route("/invoice/<inv_id>")
def invoice_page(inv_id):
    if not re.match(r'^INV-[A-Z0-9]{6}$', inv_id): return "Invoice tidak valid", 400
    return render_template("invoice.html", inv_id=inv_id)

# ================= ROUTE ADMIN =================
@app.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per minute")
def login():
    if request.method == "POST":
        cfg = load_cfg()
        if request.form["username"] == cfg["admin_user"] and request.form["password"] == cfg["admin_pass"]:
            session["admin"] = True
            return redirect(url_for("admin"))
        return "Username atau Password Salah!"
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.pop("admin", None)
    return redirect(url_for("index"))

@app.route("/admin")
def admin():
    if not session.get("admin"): return redirect(url_for("login"))
    return render_template("admin.html")

@app.route("/api/admin/save", methods=["POST"])
def admin_save():
    if not session.get("admin"): return jsonify({"ok": False}), 403
    data = request.get_json()
    cfg = load_cfg()
    for key in ["wa_number", "qris_image", "profile_url", "spin_wheel_color",
                "video_dashboard", "tutorial_cookie_hp", "tutorial_cookie_laptop",
                "tutorial_ress", "tutorial_cara_cepat"]:
        if key in data: cfg[key] = data[key]
    if "spin_wheel_limit" in data: cfg["spin_wheel_limit"] = int(data["spin_wheel_limit"])
    if "products" in data: cfg["products"] = data["products"]
    if "spin_wheel_items" in data: cfg["spin_wheel_items"] = data["spin_wheel_items"]
    if "admin_pass" in data and data["admin_pass"]: cfg["admin_pass"] = data["admin_pass"]
    if "cara_cepat" in data: cfg["cara_cepat"] = data["cara_cepat"]
    save_cfg(cfg)
    return jsonify({"ok": True})

@app.route("/api/admin/upload-stok", methods=["POST"])
def admin_upload_stok():
    if not session.get("admin"): return jsonify({"ok": False}), 403
    f = request.files.get("file")
    product_id = request.form.get("product_id")
    if not f or not product_id: return jsonify({"ok": False, "error": "Data tidak lengkap"}), 400
    cfg = load_cfg()
    p = next((x for x in cfg["products"] if x["id"] == product_id), None)
    if not p: return jsonify({"ok": False, "error": "Produk tidak ditemukan"}), 404
    content = f.read().decode("utf-8", errors="ignore").strip()
    with open(os.path.join(BASE, p["stock_file"]), "w", encoding="utf-8") as out:
        out.write(content)
    return jsonify({"ok": True, "count": len(content.splitlines())})

@app.route("/api/admin/pending")
def admin_pending():
    if not session.get("admin"): return jsonify({"ok": False}), 403
    invoices = []
    for f in os.listdir(INVOICES_DIR):
        if f.endswith(".json"):
            with open(os.path.join(INVOICES_DIR, f)) as file:
                inv = json.load(file)
                if inv["status"] == "PENDING": invoices.append(inv)
    return jsonify({"ok": True, "invoices": invoices})

@app.route("/api/admin/verify", methods=["POST"])
def admin_verify():
    if not session.get("admin"): return jsonify({"ok": False}), 403
    data = request.get_json()
    inv_id = data.get("inv_id")
    if not re.match(r'^INV-[A-Z0-9]{6}$', inv_id): return jsonify({"ok": False, "error": "ID tidak valid"}), 400
    inv_path = os.path.join(INVOICES_DIR, f"{inv_id}.json")
    if not os.path.exists(inv_path): return jsonify({"ok": False}), 404
    with open(inv_path) as f: inv = json.load(f)
    inv["status"] = "PAID"
    with open(inv_path, "w") as f: json.dump(inv, f, indent=2)
    return jsonify({"ok": True})

if __name__ == "__main__":
    app.run(debug=False, port=5000)