import os
import json
import sqlite3
import secrets
from datetime import datetime
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, session, flash, abort
from werkzeug.security import generate_password_hash, check_password_hash

# Optional AWS SDK. The app works locally without boto3 or AWS credentials.
try:
    import boto3
except ImportError:
    boto3 = None

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "smart_stitching.db"))

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "local-development-key-change-me")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("COOKIE_SECURE", "false").lower() == "true"

PRODUCTS = [
    {"id": 1, "name": "Classic Cotton Shirt", "category": "Shirts", "price": 699, "description": "Made-to-measure comfort for everyday wear.", "emoji": "👔", "tag": "Bestseller"},
    {"id": 2, "name": "Elegant Kurti", "category": "Kurtis", "price": 899, "description": "A graceful fit, tailored to your measurements.", "emoji": "👗", "tag": "Popular"},
    {"id": 3, "name": "Formal Trousers", "category": "Trousers", "price": 799, "description": "Sharp lines and a clean, custom fit.", "emoji": "👖", "tag": "Workwear"},
    {"id": 4, "name": "Custom Blouse", "category": "Blouses", "price": 599, "description": "Personalised stitching for your special look.", "emoji": "🧵", "tag": "Custom fit"},
    {"id": 5, "name": "Festive Anarkali", "category": "Kurtis", "price": 1499, "description": "A statement piece made just for you.", "emoji": "✨", "tag": "Premium"},
    {"id": 6, "name": "Everyday Salwar Set", "category": "Sets", "price": 1199, "description": "Your style, your measurements, your comfort.", "emoji": "🪡", "tag": "Comfort"},
]

def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                items_json TEXT NOT NULL,
                total REAL NOT NULL,
                address TEXT NOT NULL,
                phone TEXT NOT NULL,
                appointment_date TEXT NOT NULL,
                appointment_time TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Confirmed',
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)

def csrf_token():
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_urlsafe(32)
    return session["_csrf_token"]

app.jinja_env.globals["csrf_token"] = csrf_token

@app.before_request
def protect_post_requests():
    if request.method == "POST":
        sent = request.form.get("_csrf_token", "")
        saved = session.get("_csrf_token", "")
        if not saved or not secrets.compare_digest(sent, saved):
            abort(400, description="Invalid or expired form token. Please go back and try again.")

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "info")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped

def cart_items():
    cart = session.get("cart", {})
    result, total = [], 0
    for product in PRODUCTS:
        qty = int(cart.get(str(product["id"]), 0))
        if qty > 0:
            line_total = product["price"] * qty
            result.append({**product, "quantity": qty, "line_total": line_total})
            total += line_total
    return result, total

def aws_clients():
    """Create AWS clients only when the relevant environment settings are present."""
    if boto3 is None:
        return None, None
    region = os.environ.get("AWS_REGION", "ap-south-1")
    dynamodb = sns = None
    if os.environ.get("DYNAMODB_TABLE"):
        dynamodb = boto3.resource("dynamodb", region_name=region).Table(os.environ["DYNAMODB_TABLE"])
    if os.environ.get("SNS_TOPIC_ARN"):
        sns = boto3.client("sns", region_name=region)
    return dynamodb, sns

def send_order_to_aws(order_id, user_email, total, items):
    """Best-effort AWS integration; local checkout still succeeds if AWS is not configured."""
    try:
        dynamodb, sns = aws_clients()
        if dynamodb:
            dynamodb.put_item(Item={
                "order_id": str(order_id),
                "user_email": user_email,
                "total": str(total),
                "items": json.dumps(items),
                "created_at": datetime.utcnow().isoformat() + "Z",
                "status": "Confirmed",
            })
        if sns:
            sns.publish(
                TopicArn=os.environ["SNS_TOPIC_ARN"],
                Subject=f"Smart Stitching order #{order_id}",
                Message=f"New order #{order_id} from {user_email}. Total: INR {total:.2f}"
            )
    except Exception as exc:
        # Do not expose AWS credentials or infrastructure errors to the customer.
        app.logger.warning("AWS order integration was not completed: %s", exc)

@app.route("/")
def home():
    return render_template("home.html", products=PRODUCTS[:3])

@app.route("/products")
def products():
    category = request.args.get("category", "All")
    categories = ["All"] + sorted({p["category"] for p in PRODUCTS})
    shown = PRODUCTS if category == "All" else [p for p in PRODUCTS if p["category"] == category]
    return render_template("products.html", products=shown, categories=categories, selected=category)

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 8:
            flash("Enter your name, a valid email, and a password of at least 8 characters.", "error")
            return render_template("register.html")
        try:
            with get_db() as conn:
                conn.execute(
                    "INSERT INTO users(name,email,password_hash,created_at) VALUES(?,?,?,?)",
                    (name, email, generate_password_hash(password), datetime.utcnow().isoformat())
                )
            flash("Account created. Please log in.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("An account with that email already exists.", "error")
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with get_db() as conn:
            user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            session["user_email"] = user["email"]
            flash(f"Welcome back, {user['name']}!", "success")
            return redirect(url_for("products"))
        flash("Email or password is incorrect.", "error")
    return render_template("login.html")

@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))

@app.route("/cart")
def cart():
    items, total = cart_items()
    return render_template("cart.html", items=items, total=total)

@app.route("/cart/add/<int:product_id>", methods=["POST"])
def add_to_cart(product_id):
    if not any(p["id"] == product_id for p in PRODUCTS):
        abort(404)
    cart = session.get("cart", {})
    key = str(product_id)
    cart[key] = min(int(cart.get(key, 0)) + 1, 20)
    session["cart"] = cart
    flash("Added to your cart.", "success")
    return redirect(request.referrer or url_for("products"))

@app.route("/cart/update", methods=["POST"])
def update_cart():
    cart = session.get("cart", {})
    for key in list(cart.keys()):
        try:
            qty = int(request.form.get(f"qty_{key}", 0))
        except ValueError:
            qty = 0
        if qty <= 0:
            cart.pop(key, None)
        else:
            cart[key] = min(qty, 20)
    session["cart"] = cart
    flash("Cart updated.", "success")
    return redirect(url_for("cart"))

@app.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout():
    items, total = cart_items()
    if not items:
        flash("Your cart is empty.", "info")
        return redirect(url_for("products"))
    if request.method == "POST":
        address = request.form.get("address", "").strip()
        phone = request.form.get("phone", "").strip()
        appointment_date = request.form.get("appointment_date", "").strip()
        appointment_time = request.form.get("appointment_time", "").strip()
        if len(address) < 10 or len(phone) < 10 or not appointment_date or not appointment_time:
            flash("Please enter a complete delivery address and phone number.", "error")
            return render_template("checkout.html", items=items, total=total)
        with get_db() as conn:
            cursor = conn.execute(
                """INSERT INTO orders(user_id,items_json,total,address,phone,appointment_date,appointment_time,created_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (session["user_id"], json.dumps(items), total, address, phone, appointment_date, appointment_time, datetime.utcnow().isoformat())
            )
            order_id = cursor.lastrowid
        send_order_to_aws(order_id, session.get("user_email", ""), total, items)
        session["cart"] = {}
        flash("Your order has been placed successfully.", "success")
        return redirect(url_for("order_detail", order_id=order_id))
    return render_template("checkout.html", items=items, total=total)

@app.route("/orders")
@login_required
def orders():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM orders WHERE user_id=? ORDER BY id DESC", (session["user_id"],)
        ).fetchall()
    return render_template("orders.html", orders=rows)

@app.route("/orders/<int:order_id>")
@login_required
def order_detail(order_id):
    with get_db() as conn:
        order = conn.execute(
            "SELECT * FROM orders WHERE id=? AND user_id=?", (order_id, session["user_id"])
        ).fetchone()
    if not order:
        abort(404)
    return render_template("order_detail.html", order=order, items=json.loads(order["items_json"]))

@app.errorhandler(400)
def bad_request(error):
    return render_template("error.html", code=400, message=getattr(error, "description", "Bad request.")), 400

@app.errorhandler(404)
def not_found(error):
    return render_template("error.html", code=404, message="The page you requested could not be found."), 404

init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=os.environ.get("FLASK_DEBUG", "false").lower() == "true")
