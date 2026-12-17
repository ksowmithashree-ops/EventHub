import os
import io
import uuid
from functools import wraps
from datetime import datetime
from decimal import Decimal

import mysql.connector
from mysql.connector import Error
from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, url_for, flash, session, send_file, abort
from werkzeug.security import generate_password_hash, check_password_hash
import qrcode

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-secret-before-deployment")

def get_db():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("DB_NAME", "eventhub"),
        port=int(os.getenv("DB_PORT", "3306")),
    )

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def role_required(*roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not session.get("user_id"):
                return redirect(url_for("login"))
            if session.get("role") not in roles:
                abort(403)
            return fn(*args, **kwargs)
        return wrapper
    return decorator

@app.context_processor
def inject_user():
    return {"current_user": session.get("user_name"), "current_role": session.get("role")}

@app.route("/")
def home():
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute("""
        SELECT event_id, event_name, description, category, event_date, event_time,
               venue_name, city, ticket_price, available_seats, banner_image
        FROM events
        WHERE status='approved' AND event_date >= CURDATE()
        ORDER BY event_date, event_time
    """)
    events = cur.fetchall()
    cur.close()
    conn.close()
    return render_template("home.html", events=events)

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "customer").strip().lower()
        if role not in ("customer", "organizer"):
            role = "customer"
        if not name or not email or len(password) < 8:
            flash("Enter your name, email and a password with at least 8 characters.", "danger")
            return render_template("register.html")
        conn = get_db()
        cur = conn.cursor()
        try:
            cur.execute(
                "INSERT INTO users (full_name,email,password,phone,role) VALUES (%s,%s,%s,%s,%s)",
                (name, email, generate_password_hash(password), phone or None, role)
            )
            conn.commit()
            flash("Account created. Please log in.", "success")
            return redirect(url_for("login"))
        except Error as exc:
            conn.rollback()
            flash("Could not create account. This email may already be registered.", "danger")
        finally:
            cur.close()
            conn.close()
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        conn = get_db()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT user_id,full_name,email,password,role FROM users WHERE email=%s", (email,))
        user = cur.fetchone()
        cur.close()
        conn.close()
        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["user_id"]
            session["user_name"] = user["full_name"]
            session["role"] = user["role"]
            flash(f"Welcome, {user['full_name']}!", "success")
            return redirect(url_for("home"))
        flash("Invalid email or password.", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))

@app.route("/event/<int:event_id>")
def event_detail(event_id):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM events WHERE event_id=%s AND status='approved'", (event_id,))
    event = cur.fetchone()
    cur.close()
    conn.close()
    if not event:
        abort(404)
    return render_template("event.html", event=event)

@app.route("/book/<int:event_id>", methods=["POST"])
@login_required
def book_event(event_id):
    # Starter booking flow: one ticket per booking. Paid checkout is deliberately not
    # marked as paid until a verified payment gateway is configured.
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    try:
        conn.start_transaction()
        cur.execute("SELECT * FROM events WHERE event_id=%s AND status='approved' FOR UPDATE", (event_id,))
        event = cur.fetchone()
        if not event or event["available_seats"] < 1:
            conn.rollback()
            flash("This event is not available or is sold out.", "danger")
            return redirect(url_for("home"))

        cur.execute("""
            SELECT s.seat_id FROM seats s
            JOIN venues v ON v.venue_id=s.venue_id
            WHERE v.venue_name=%s
              AND s.seat_id NOT IN (
                SELECT t.seat_id FROM tickets t
                JOIN bookings b ON b.booking_id=t.booking_id
                WHERE b.event_id=%s AND t.ticket_status IN ('valid','used')
              )
            ORDER BY s.seat_id LIMIT 1 FOR UPDATE
        """, (event["venue_name"], event_id))
        seat = cur.fetchone()
        if not seat:
            conn.rollback()
            flash("No configured seats are available for this venue. Please contact the organizer.", "danger")
            return redirect(url_for("event_detail", event_id=event_id))

        amount = Decimal(str(event["ticket_price"]))
        payment_status = "pending" if amount > 0 else "paid"
        booking_status = "pending" if amount > 0 else "confirmed"
        cur.execute("""
            INSERT INTO bookings (user_id,event_id,total_amount,booking_status,payment_status)
            VALUES (%s,%s,%s,%s,%s)
        """, (session["user_id"], event_id, amount, booking_status, payment_status))
        booking_id = cur.lastrowid
        ticket_code = "EH-" + uuid.uuid4().hex[:12].upper()
        cur.execute("""
            INSERT INTO tickets (booking_id,seat_id,ticket_code,ticket_status)
            VALUES (%s,%s,%s,'valid')
        """, (booking_id, seat["seat_id"], ticket_code))
        cur.execute("UPDATE events SET available_seats=available_seats-1 WHERE event_id=%s", (event_id,))
        conn.commit()
        if amount > 0:
            flash("Booking created, but payment is still pending. Configure a payment gateway before accepting real paid bookings.", "warning")
        else:
            flash("Free ticket booked successfully!", "success")
        return redirect(url_for("my_bookings"))
    except Error:
        conn.rollback()
        flash("Booking could not be completed. Please try again.", "danger")
        return redirect(url_for("event_detail", event_id=event_id))
    finally:
        cur.close()
        conn.close()

@app.route("/my-bookings")
@login_required
def my_bookings():
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute("""
        SELECT b.booking_id,b.booking_date,b.total_amount,b.booking_status,b.payment_status,
               e.event_name,e.event_date,e.event_time,e.venue_name,
               t.ticket_code,t.ticket_status,t.ticket_id
        FROM bookings b
        JOIN events e ON e.event_id=b.event_id
        LEFT JOIN tickets t ON t.booking_id=b.booking_id
        WHERE b.user_id=%s ORDER BY b.booking_date DESC
    """, (session["user_id"],))
    bookings = cur.fetchall()
    cur.close()
    conn.close()
    return render_template("bookings.html", bookings=bookings)

@app.route("/ticket/<int:ticket_id>/qr")
@login_required
def ticket_qr(ticket_id):
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute("""
        SELECT t.ticket_code FROM tickets t
        JOIN bookings b ON b.booking_id=t.booking_id
        WHERE t.ticket_id=%s AND b.user_id=%s
    """, (ticket_id, session["user_id"]))
    ticket = cur.fetchone()
    cur.close()
    conn.close()
    if not ticket:
        abort(404)
    img = qrcode.make(ticket["ticket_code"])
    output = io.BytesIO()
    img.save(output, format="PNG")
    output.seek(0)
    return send_file(output, mimetype="image/png", download_name="eventhub-ticket-qr.png")

@app.route("/organizer/events", methods=["GET", "POST"])
@role_required("organizer", "admin")
def organizer_events():
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    if request.method == "POST":
        name = request.form.get("event_name", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "Other").strip()
        date = request.form.get("event_date")
        time = request.form.get("event_time")
        venue_name = request.form.get("venue_name", "").strip()
        city = request.form.get("city", "").strip()
        price = request.form.get("ticket_price", "0")
        seats_count = int(request.form.get("total_seats", "0"))
        banner = request.form.get("banner_image", "").strip()
        try:
            if not name or not date or not time or not venue_name or not city or seats_count < 1:
                raise ValueError()
            cur.execute("""
                INSERT INTO events
                (organizer_id,event_name,description,category,event_date,event_time,venue_name,city,
                 ticket_price,total_seats,available_seats,banner_image,status)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'approved')
            """, (session["user_id"],name,description,category,date,time,venue_name,city,
                  Decimal(price),seats_count,seats_count,banner or None))
            event_id = cur.lastrowid
            cur.execute("SELECT venue_id FROM venues WHERE venue_name=%s AND city=%s LIMIT 1", (venue_name,city))
            venue = cur.fetchone()
            if venue:
                venue_id = venue["venue_id"]
                cur.execute("SELECT COUNT(*) AS n FROM seats WHERE venue_id=%s", (venue_id,))
                existing = cur.fetchone()["n"]
                start = existing + 1
            else:
                cur.execute("""
                    INSERT INTO venues (venue_name,address,city,state,capacity)
                    VALUES (%s,%s,%s,%s,%s)
                """, (venue_name,city,city,"",seats_count))
                venue_id = cur.lastrowid
                start = 1
            for n in range(start, seats_count + 1):
                cur.execute("INSERT IGNORE INTO seats (venue_id,seat_number,seat_type) VALUES (%s,%s,'regular')",
                            (venue_id, f"S{n:03d}"))
            conn.commit()
            flash("Event published successfully!", "success")
        except (Error, ValueError):
            conn.rollback()
            flash("Please check the event details and try again.", "danger")
        cur.close()
        conn.close()
        return redirect(url_for("organizer_events"))
    cur.execute("SELECT * FROM events WHERE organizer_id=%s ORDER BY created_at DESC", (session["user_id"],))
    events = cur.fetchall()
    cur.close()
    conn.close()
    return render_template("organizer.html", events=events)

@app.route("/admin")
@role_required("admin")
def admin_dashboard():
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM events WHERE status='pending' ORDER BY created_at")
    events = cur.fetchall()
    cur.close()
    conn.close()
    return render_template("admin.html", events=events)

@app.route("/admin/event/<int:event_id>/<action>", methods=["POST"])
@role_required("admin")
def admin_event_action(event_id, action):
    if action not in ("approve", "cancel"):
        abort(400)
    status = "approved" if action == "approve" else "cancelled"
    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE events SET status=%s WHERE event_id=%s AND status='pending'", (status,event_id))
    conn.commit()
    cur.close()
    conn.close()
    flash(f"Event {status}.", "success")
    return redirect(url_for("admin_dashboard"))

@app.errorhandler(403)
def forbidden(_):
    return render_template("error.html", code=403, message="You don't have permission to view this page."), 403

@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", code=404, message="The page or event could not be found."), 404

if __name__ == "__main__":
    app.run(debug=True)
