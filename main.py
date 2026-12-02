import os
import json
import random
import string
import re
from datetime import datetime
from flask import Flask, request, jsonify, render_template, session, redirect, url_for, send_from_directory
from werkzeug.utils import secure_filename
import sys
import traceback

app = Flask(__name__)
app.secret_key = 'hexzastore_2026_super_secret'

# --- PENANGKAP ERROR AGAR MUNCUL DI BROWSER ---
@app.errorhandler(Exception)
def handle_exception(e):
    return f"<h1 style='color:red;'>ERROR APLIKASI:</h1><pre>{traceback.format_exc()}</pre>", 500

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(BASE, "config.json")
INVOICES_DIR = os.path.join(BASE, "invoices")
UPLOAD_DIR = os.path.join(BASE, "uploads")
STOK_DIR = os.path.join(BASE, "stok")
os.makedirs(INVOICES_DIR, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(STOK_DIR, exist_ok=True)

# --- FUNGSI BANTU ---
def load_cfg():
    if not os.path.exists(CONFIG_FILE):
        # Buat config default jika hilang agar tidak crash
        default = {
            "admin_user": "admin", "admin_pass": "admin123",
            "wa_number": "6281340314783", "qris_image": "", "profile_url": "",
            "spin_wheel_color": "#ff2a55,#000000", "spin_wheel_limit": 1,
            "tutorial_cookie_hp": "", "tutorial_cookie_laptop": "", "tutorial_ress": "", "cara_cepat": "",
            "products": [], "spin_wheel_items": []
        }
        with open(CONFIG_FILE, "w") as f: json.dump(default, f)
        return default
    with open(CONFIG_FILE, encoding="utf-8") as f: return json.load(f)

def save_cfg(cfg):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f: json.dump(cfg, f, indent=2, ensure_ascii=False)

def count_stock(file_path):
    if not os.path.exists(file_path): return 0
    with open(file_path, encoding="utf-8") as f:
        return len([l for l in f.read().splitlines() if l.strip()])

def take_stock(file_path, qty):
    if not os.path.exists(file_path): return []
    with open(file_path, encoding="utf-8") as f:
        lines = [l for l in f.read().splitlines() if l.strip()]
    taken = lines[:qty]
    with open(file_path, "w", encoding="utf-8") as f: f.write("\n".join(lines[qty:]))
    return taken

# --- ROUTE PUBLIK ---
@app.route("/")
def index(): 
    return render_template("index.html")

@app.route("/api/config")
def api_config():
    cfg = load_cfg()
    products = []
    for p in cfg.get("products", []):
        sf = os.path.join(BASE, p.get("stock_file", ""))
        products.append({
            "id": p["id"], "name": p["name"], "desc": p.get("desc", ""),
            "price": p.get("price", 0), "min_order": p.get("min_order", 1),
            "stock": count_stock(sf)
        })
    return jsonify({
        "wa_number": cfg.get("wa_number", ""),
        "qris_image": cfg.get("qris_image", ""),
        "profile_url": cfg.get("profile_url", ""),
        "spin_wheel_color": cfg.get("spin_wheel_color", "#ff2a55,#000000"),
        "spin_wheel_limit": cfg.get("spin_wheel_limit", 1),
        "tutorial_cookie_hp": cfg.get("tutorial_cookie_hp", ""),
        "tutorial_cookie_laptop": cfg.get("tutorial_cookie_laptop", ""),
        "tutorial_ress": cfg.get("tutorial_ress", ""),
        "cara_cepat": cfg.get("cara_cepat", ""),
        "products": products,
        "spin_wheel_items": cfg.get("spin_wheel_items", [])
    })

@app.route("/api/create-invoice", methods=["POST"])
def create_invoice():
    data = request.get_json()
    items = data.get("items", [])
    wa = data.get("wa", "")
    if not items or not wa: return jsonify({"ok": False, "error": "Data tidak lengkap"}), 400
    cfg = load_cfg()
    prod_map = {p["id"]: p for p in cfg.get("products", [])}
    total = 0; detail = []
    for it in items:
        p = prod_map.get(it["id"])
        if not p: continue
        qty = int(it["qty"])
        sf = os.path.join(BASE, p.get("stock_file", ""))
        if count_stock(sf) < qty: return jsonify({"ok": False, "error": f"Stok {p['name']} habis"}), 400
        total += qty * p.get("price", 0)
        taken = take_stock(sf, qty)
        detail.append({"id": p["id"], "name": p["name"], "qty": qty, "price": p["price"], "items": taken})
    
    inv_id = "INV-" + ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
    inv = {"id": inv_id, "wa": wa, "items": detail, "total": total, "status": "PENDING", "created_at": datetime.now().isoformat(), "bukti": None}
    with open(os.path.join(INVOICES_DIR, f"{inv_id}.json"), "w") as f: json.dump(inv, f, indent=2)
    return jsonify({"ok": True, "invoice_id": inv_id})

@app.route("/api/upload-bukti/<inv_id>", methods=["POST"])
def upload_bukti(inv_id):
    f = request.files.get("file")
    if f: f.save(os.path.join(UPLOAD_DIR, f"bukti_{inv_id}_{secure_filename(f.filename)}"))
    return jsonify({"ok": True})

# --- ROUTE ADMIN ---
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        cfg = load_cfg()
        if request.form["username"] == cfg.get("admin_user") and request.form["password"] == cfg.get("admin_pass"):
            session["admin"] = True
            return redirect(url_for("admin"))
        return "Login Gagal!"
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
    cfg.update(data)
    save_cfg(cfg)
    return jsonify({"ok": True})

# --- JALANKAN ---
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)