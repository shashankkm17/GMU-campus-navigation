import os
import sqlite3
import io
import qrcode

from functools import wraps
from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, session, send_file
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.middleware.proxy_fix import ProxyFix

app = Flask(__name__)

app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key")
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", BASE_DIR)
os.makedirs(DATA_DIR, exist_ok=True)

DATABASE = os.path.join(DATA_DIR, "campus.db")


# ---------------- DATABASE ----------------

def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS places (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT,
            building TEXT,
            floor TEXT,
            latitude TEXT,
            longitude TEXT,
            description TEXT
        )
    """)

    admin_username = os.environ.get("ADMIN_USERNAME", "admin")
    admin_password = os.environ.get("ADMIN_PASSWORD", "admin123")

    existing_admin = conn.execute(
        "SELECT id FROM admins WHERE username = ?",
        (admin_username,)
    ).fetchone()

    if not existing_admin:
        conn.execute(
            "INSERT INTO admins (username, password) VALUES (?, ?)",
            (
                admin_username,
                generate_password_hash(admin_password)
            )
        )

    conn.commit()
    conn.close()


init_db()


# ---------------- LOGIN CHECK ----------------

def login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if "admin_id" not in session:
            flash("Please login first.")
            return redirect(url_for("login"))
        return function(*args, **kwargs)

    return wrapper


# ---------------- HOME ----------------

@app.route("/")
def home():
    return redirect(url_for("locations"))


# ---------------- ADMIN LOGIN ----------------

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        conn = get_db()

        admin = conn.execute(
            "SELECT * FROM admins WHERE username = ?",
            (username,)
        ).fetchone()

        conn.close()

        if admin and check_password_hash(admin["password"], password):
            session["admin_id"] = admin["id"]
            session["admin_username"] = admin["username"]

            return redirect(url_for("admin"))

        flash("Invalid username or password.")

    return render_template("login.html")


# ---------------- ADMIN DASHBOARD ----------------

@app.route("/admin")
@login_required
def admin():

    conn = get_db()

    places = conn.execute(
        "SELECT * FROM places ORDER BY id DESC"
    ).fetchall()

    conn.close()

    return render_template("admin.html", places=places)


# ---------------- ADD LOCATION ----------------

@app.route("/add_place", methods=["POST"])
@login_required
def add_place():

    name = request.form.get("name", "").strip()
    category = request.form.get("category", "").strip()
    building = request.form.get("building", "").strip()
    floor = request.form.get("floor", "").strip()
    latitude = request.form.get("latitude", "").strip()
    longitude = request.form.get("longitude", "").strip()
    description = request.form.get("description", "").strip()

    if not name:
        flash("Please enter a location name.")
        return redirect(url_for("admin"))

    conn = get_db()

    conn.execute("""
        INSERT INTO places
        (name, category, building, floor, latitude, longitude, description)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        name, category, building, floor,
        latitude, longitude, description
    ))

    conn.commit()
    conn.close()

    flash("Location added successfully.")
    return redirect(url_for("admin"))


# ---------------- EDIT LOCATION ----------------

@app.route("/edit_place/<int:place_id>", methods=["GET", "POST"])
@login_required
def edit_place(place_id):

    conn = get_db()

    place = conn.execute(
        "SELECT * FROM places WHERE id = ?",
        (place_id,)
    ).fetchone()

    if not place:
        conn.close()
        flash("Location not found.")
        return redirect(url_for("admin"))

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        category = request.form.get("category", "").strip()
        building = request.form.get("building", "").strip()
        floor = request.form.get("floor", "").strip()
        latitude = request.form.get("latitude", "").strip()
        longitude = request.form.get("longitude", "").strip()
        description = request.form.get("description", "").strip()

        if not name:
            conn.close()
            flash("Location name is required.")
            return redirect(url_for("edit_place", place_id=place_id))

        conn.execute("""
            UPDATE places
            SET name = ?, category = ?, building = ?,
                floor = ?, latitude = ?, longitude = ?,
                description = ?
            WHERE id = ?
        """, (
            name, category, building, floor,
            latitude, longitude, description, place_id
        ))

        conn.commit()
        conn.close()

        flash("Location updated successfully.")
        return redirect(url_for("admin"))

    conn.close()

    return render_template("edit_place.html", place=place)


# ---------------- DELETE LOCATION ----------------

@app.route("/delete_place/<int:place_id>", methods=["POST"])
@login_required
def delete_place(place_id):

    conn = get_db()

    conn.execute(
        "DELETE FROM places WHERE id = ?",
        (place_id,)
    )

    conn.commit()
    conn.close()

    flash("Location deleted successfully.")
    return redirect(url_for("admin"))


# ---------------- COMMON QR CODE ----------------

@app.route("/common-qr.png")
@login_required
def common_qr():

    student_url = url_for("locations", _external=True)

    qr = qrcode.QRCode(
        version=1,
        box_size=10,
        border=4
    )

    qr.add_data(student_url)
    qr.make(fit=True)

    image = qr.make_image(
        fill_color="black",
        back_color="white"
    )

    image_data = io.BytesIO()
    image.save(image_data, format="PNG")
    image_data.seek(0)

    return send_file(
        image_data,
        mimetype="image/png",
        download_name="GMU_Common_QR.png"
    )


# ---------------- STUDENT LOCATIONS ----------------

@app.route("/locations")
def locations():

    search = request.args.get("search", "").strip()

    conn = get_db()

    if search:
        places = conn.execute("""
            SELECT * FROM places
            WHERE name LIKE ?
               OR category LIKE ?
               OR building LIKE ?
            ORDER BY name
        """, (
            f"%{search}%",
            f"%{search}%",
            f"%{search}%"
        )).fetchall()
    else:
        places = conn.execute(
            "SELECT * FROM places ORDER BY name"
        ).fetchall()

    conn.close()

    return render_template(
        "locations.html",
        places=places,
        search=search
    )


# ---------------- LOCATION DETAILS ----------------

@app.route("/location/<int:place_id>")
def location_detail(place_id):

    conn = get_db()

    place = conn.execute(
        "SELECT * FROM places WHERE id = ?",
        (place_id,)
    ).fetchone()

    conn.close()

    if not place:
        flash("Location not found.")
        return redirect(url_for("locations"))

    google_maps_url = None

    if place["latitude"] and place["longitude"]:
        google_maps_url = (
            "https://www.google.com/maps/dir/?api=1"
            f"&destination={place['latitude']},{place['longitude']}"
        )

    return render_template(
        "location_detail.html",
        place=place,
        google_maps_url=google_maps_url
    )


# ---------------- LOGOUT ----------------

@app.route("/logout")
def logout():

    session.clear()
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)
