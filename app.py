import os, secrets, sqlite3
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, abort, jsonify, session
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "student-demo-secret")
DB = os.path.join(app.root_path, "food_rescue.db")

def connect_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with connect_db() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS donations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            donor_name TEXT NOT NULL, food_name TEXT NOT NULL,
            quantity TEXT NOT NULL, food_type TEXT NOT NULL,
            prepared_at TEXT NOT NULL, pickup_location TEXT NOT NULL,
            contact TEXT NOT NULL, description TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Available', created_at TEXT NOT NULL,
            donor_status_token TEXT UNIQUE,
            donor_account_id INTEGER REFERENCES portal_accounts(id),
            collector_account_id INTEGER REFERENCES portal_accounts(id)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS receiver_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT, donation_id INTEGER NOT NULL,
            receiver_name TEXT NOT NULL, receiver_kind TEXT NOT NULL,
            receiver_contact TEXT NOT NULL, message TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Pending', created_at TEXT NOT NULL,
            FOREIGN KEY(donation_id) REFERENCES donations(id)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS portal_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            display_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            role TEXT NOT NULL CHECK (role IN ('Donor', 'NGO', 'Volunteer')),
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""")
        account_sql = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='portal_accounts'").fetchone()[0]
        normalized_account_sql = "".join(account_sql.lower().split())
        if "check(rolein('ngo','volunteer'))" in normalized_account_sql:
            db.execute("""CREATE TABLE portal_accounts_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                display_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                role TEXT NOT NULL CHECK (role IN ('Donor', 'NGO', 'Volunteer')),
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )""")
            db.execute("""INSERT INTO portal_accounts_new (id, display_name, email, role, password_hash, created_at)
                SELECT id, display_name, email, role, password_hash, created_at FROM portal_accounts""")
            db.execute("DROP TABLE portal_accounts")
            db.execute("ALTER TABLE portal_accounts_new RENAME TO portal_accounts")
        donation_columns = {row[1] for row in db.execute("PRAGMA table_info(donations)")}
        if "donor_account_id" not in donation_columns:
            db.execute("ALTER TABLE donations ADD COLUMN donor_account_id INTEGER REFERENCES portal_accounts(id)")
        if "collector_account_id" not in donation_columns:
            db.execute("ALTER TABLE donations ADD COLUMN collector_account_id INTEGER REFERENCES portal_accounts(id)")
        if "donor_status_token" not in donation_columns:
            db.execute("ALTER TABLE donations ADD COLUMN donor_status_token TEXT")
        db.execute("""CREATE TABLE IF NOT EXISTS ngo_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id INTEGER,
            donation_id INTEGER NOT NULL,
            ngo_name TEXT NOT NULL,
            received_food TEXT NOT NULL,
            quantity TEXT NOT NULL,
            collection_date TEXT NOT NULL,
            distribution_area TEXT NOT NULL,
            people_served INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'Received',
            receiver_confirmed_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(donation_id) REFERENCES donations(id),
            FOREIGN KEY(account_id) REFERENCES portal_accounts(id)
        )""")
        # Upgrade databases created by earlier versions of this project.
        record_columns = {row[1] for row in db.execute("PRAGMA table_info(ngo_records)")}
        if "account_id" not in record_columns:
            db.execute("ALTER TABLE ngo_records ADD COLUMN account_id INTEGER REFERENCES portal_accounts(id)")
        if "receiver_confirmed_at" not in record_columns:
            db.execute("ALTER TABLE ngo_records ADD COLUMN receiver_confirmed_at TEXT")
        db.execute("""UPDATE ngo_records SET receiver_confirmed_at=updated_at
            WHERE receiver_confirmed_at IS NULL
            AND status IN ('Received','Distribution in Progress','Distributed')""")
        donation_columns = {row[1] for row in db.execute("PRAGMA table_info(donations)")}
        if "donor_status_token" not in donation_columns:
            db.execute("ALTER TABLE donations ADD COLUMN donor_status_token TEXT")

def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if session.get("account_id") is None:
            flash("Sign in with an NGO or volunteer account to continue.", "error")
            return redirect(url_for("login", next=request.full_path.rstrip("?")))
        if session.get("account_role") not in ["NGO", "Volunteer"]:
            flash("This page is only available to NGO and Volunteer accounts.", "error")
            return redirect(url_for("dashboard"))
        return view(*args, **kwargs)
    return wrapped_view

def any_account_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if session.get("account_id") is None or session.get("account_role") not in ["Donor", "NGO", "Volunteer"]:
            flash("Please sign in to view your dashboard.", "error")
            return redirect(url_for("login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)
    return wrapped_view

def donor_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if session.get("account_id") is None:
            flash("Sign in with a Donor account to continue.", "error")
            return redirect(url_for("login", next=request.full_path.rstrip("?")))
        if session.get("account_role") != "Donor":
            flash("This page is only available to Donor accounts.", "error")
            return redirect(url_for("dashboard"))
        return view(*args, **kwargs)
    return wrapped_view

def post_login_destination(role):
    destination = request.form.get("next") or request.args.get("next", "")
    allowed = ("/dashboard", "/donor", "/donate", "/donation-status/") if role == "Donor" else ("/dashboard", "/receiver", "/available", "/receiver-alerts", "/ngo", "/ngo-record/")
    if destination.startswith(allowed) and not destination.startswith("//") and "\\" not in destination:
        return destination
    return url_for("dashboard")

@app.route("/")
def home():
    with connect_db() as db:
        available = db.execute("SELECT COUNT(*) FROM donations WHERE status='Available'").fetchone()[0]
        completed = db.execute("SELECT COUNT(*) FROM donations WHERE status='Completed'").fetchone()[0]
        latest = db.execute("SELECT * FROM donations WHERE status='Available' ORDER BY id DESC LIMIT 3").fetchall()
        activity_count = completed
        activity_label = "Completed donations"
        if session.get("account_role") == "Donor":
            activity_count = db.execute("SELECT COUNT(*) FROM donations WHERE donor_account_id=?", (session["account_id"],)).fetchone()[0]
            activity_label = "Donations you made"
        elif session.get("account_role") in ["NGO", "Volunteer"]:
            activity_count = db.execute("SELECT COUNT(DISTINCT donation_id) FROM ngo_records WHERE account_id=? AND receiver_confirmed_at IS NOT NULL", (session["account_id"],)).fetchone()[0]
            activity_label = "Orders you received"
    return render_template("index.html", available=available, completed=completed, activity_count=activity_count, activity_label=activity_label, latest=latest)


@app.route("/donor")
@donor_required
def donor_portal():
    return redirect(url_for("donate"))

@app.route("/receiver")
@login_required
def receiver_portal():
    return render_template("receiver_portal.html")

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        display_name = request.form.get("display_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        role = request.form.get("role", "")
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        if not display_name or "@" not in email or role not in ["Donor", "NGO", "Volunteer"]:
            flash("Enter your name, a valid email, and choose Donor, NGO or Volunteer.", "error")
        elif len(password) < 8:
            flash("Password must be at least 8 characters.", "error")
        elif password != confirm_password:
            flash("The passwords do not match.", "error")
        else:
            try:
                with connect_db() as db:
                    cursor = db.execute("""INSERT INTO portal_accounts
                        (display_name, email, role, password_hash, created_at)
                        VALUES (?, ?, ?, ?, ?)""",
                        (display_name, email, role, generate_password_hash(password), datetime.now().strftime("%Y-%m-%d %H:%M")))
                    account_id = cursor.lastrowid
                session.clear()
                session["account_id"] = account_id
                session["display_name"] = display_name
                session["account_role"] = role
                flash("Your account is ready. You are signed in.", "success")
                return redirect(post_login_destination(role))
            except sqlite3.IntegrityError:
                flash("An account already uses that email. Please sign in instead.", "error")
    return render_template("signup.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with connect_db() as db:
            account = db.execute("SELECT * FROM portal_accounts WHERE email=?", (email,)).fetchone()
        if account is None or not check_password_hash(account["password_hash"], password):
            flash("Email or password is incorrect.", "error")
        else:
            session.clear()
            session["account_id"] = account["id"]
            session["display_name"] = account["display_name"]
            session["account_role"] = account["role"]
            flash("You are signed in.", "success")
            return redirect(post_login_destination(account["role"]))
    return render_template("login.html")

@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You are signed out.", "success")
    return redirect(url_for("home"))

@app.route("/ngo", methods=["GET", "POST"])
@login_required
def ngo_portal():
    if request.method == "POST":
        fields = ["donation_id", "ngo_name", "received_food", "quantity", "collection_date", "distribution_area", "people_served"]
        data = {field: request.form.get(field, "").strip() for field in fields}
        donation_id = request.form.get("donation_id", type=int)
        people_served = request.form.get("people_served", type=int)
        if not donation_id or any(not data[field] for field in fields[1:6]) or people_served is None or people_served < 0:
            flash("Complete all required NGO record fields with a valid people-served count.", "error")
            return redirect(url_for("ngo_portal"))
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        with connect_db() as db:
            donation = db.execute("SELECT * FROM donations WHERE id=? AND status IN ('Available','Requested')", (donation_id,)).fetchone()
            if donation is None:
                flash("Select a donation that is still available for receipt.", "error")
                return redirect(url_for("ngo_portal"))
            db.execute("""INSERT INTO ngo_records
                (account_id, donation_id, ngo_name, received_food, quantity, collection_date, distribution_area, people_served, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Awaiting Confirmation', ?, ?)""",
                (session["account_id"], donation_id, session["display_name"], data["received_food"], data["quantity"], data["collection_date"], data["distribution_area"], people_served, now, now))
            db.execute("UPDATE donations SET status='Awaiting Confirmation' WHERE id=?", (donation_id,))
        flash("Donation record saved. Confirm below when your team has received it.", "success")
        return redirect(url_for("ngo_portal"))
    with connect_db() as db:
        donations = db.execute("SELECT id, food_name, donor_name, quantity FROM donations WHERE status IN ('Available','Requested') ORDER BY id DESC").fetchall()
        records = db.execute("""SELECT ngo_records.*, donations.donor_name
            FROM ngo_records JOIN donations ON donations.id=ngo_records.donation_id
            WHERE ngo_records.account_id=? ORDER BY ngo_records.id DESC""", (session["account_id"],)).fetchall()
    return render_template("ngo_portal.html", donations=donations, records=records)

@app.route("/ngo-record/<int:record_id>/status", methods=["POST"])
@login_required
def update_ngo_record_status(record_id):
    status = request.form.get("status", "")
    allowed = ["Received", "Distribution in Progress", "Distributed"]
    if status not in allowed:
        abort(400)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    with connect_db() as db:
        record = db.execute("SELECT receiver_confirmed_at FROM ngo_records WHERE id=? AND account_id=?", (record_id, session["account_id"])).fetchone()
        if record is None:
            abort(404)
        if record["receiver_confirmed_at"] is None and status != "Received":
            flash("Confirm receipt before updating distribution progress.", "error")
            return redirect(url_for("ngo_portal"))
        db.execute("UPDATE ngo_records SET status=?, updated_at=? WHERE id=? AND account_id=?", (status, now, record_id, session["account_id"]))
    flash("NGO distribution status updated.", "success")
    return redirect(url_for("ngo_portal"))

@app.route("/ngo-record/<int:record_id>/confirm-received", methods=["POST"])
@login_required
def confirm_ngo_receipt(record_id):
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    with connect_db() as db:
        record = db.execute("SELECT donation_id, receiver_confirmed_at FROM ngo_records WHERE id=? AND account_id=?", (record_id, session["account_id"])).fetchone()
        if record is None:
            abort(404)
        if record["receiver_confirmed_at"] is None:
            db.execute("UPDATE ngo_records SET receiver_confirmed_at=?, updated_at=?, status='Received' WHERE id=? AND account_id=?", (now, now, record_id, session["account_id"]))
            db.execute("UPDATE donations SET status='Collected' WHERE id=?", (record["donation_id"],))
            db.execute("UPDATE receiver_requests SET status='Collected' WHERE donation_id=?", (record["donation_id"],))
    flash("Receipt confirmed. The donor can now see that the donation was received.", "success")
    return redirect(url_for("ngo_portal"))

@app.route("/donate", methods=["GET","POST"])
@donor_required
def donate():
    if request.method == "POST":
        fields = ["donor_name","food_name","quantity","food_type","prepared_at","pickup_location","contact","description"]
        data = {f: request.form.get(f,"").strip() for f in fields}
        data["donor_name"] = session["display_name"]
        required = fields[:-1]
        if any(not data[f] for f in required):
            flash("Please fill all required fields.", "error")
            return render_template("donate.html", data=data)
        donor_status_token = secrets.token_urlsafe(32)
        with connect_db() as db:
            db.execute("""INSERT INTO donations
            (donor_name,food_name,quantity,food_type,prepared_at,pickup_location,contact,description,status,created_at,donor_status_token,donor_account_id)
            VALUES(?,?,?,?,?,?,?,?, 'Available', ?, ?, ?)""",
            tuple(data[f] for f in fields) + (datetime.now().strftime("%Y-%m-%d %H:%M"), donor_status_token, session["account_id"]))
        flash("Donation posted! NGOs and volunteers can see it in Receiver Alerts and Food Listings.", "success")
        return redirect(url_for("donor_donation_status", token=donor_status_token))
    return render_template("donate.html", data={})

@app.route("/donation-status/<token>")
def donor_donation_status(token):
    with connect_db() as db:
        donation = db.execute("SELECT * FROM donations WHERE donor_status_token=?", (token,)).fetchone()
        if donation is None:
            abort(404)
        receipt = db.execute("""SELECT ngo_records.*, portal_accounts.role AS receiver_role
            FROM ngo_records LEFT JOIN portal_accounts ON portal_accounts.id=ngo_records.account_id
            WHERE ngo_records.donation_id=? ORDER BY ngo_records.id DESC LIMIT 1""", (donation["id"],)).fetchone()
    return render_template("donation_status.html", donation=donation, receipt=receipt)

@app.route("/available")
@login_required
def available_food():
    with connect_db() as db:
        rows = db.execute("SELECT * FROM donations WHERE status='Available' ORDER BY id DESC").fetchall()
    return render_template("listings.html", donations=rows, page_title="Available Food Listings")

@app.route("/receiver-alerts")
@login_required
def receiver_alerts():
    # Receiver alert board: new available donations appear here on page refresh.
    with connect_db() as db:
        rows = db.execute("SELECT * FROM donations WHERE status='Available' ORDER BY id DESC").fetchall()
    return render_template("listings.html", donations=rows, page_title="Receiver Alerts", receiver_live=True)

@app.route("/api/receiver-alerts")
@login_required
def receiver_alerts_api():
    with connect_db() as db:
        rows = db.execute("SELECT id, food_name, quantity, pickup_location, donor_name, created_at FROM donations WHERE status='Available' ORDER BY id DESC").fetchall()
    return jsonify([dict(row) for row in rows])

@app.route("/contact-donor/<int:donation_id>", methods=["POST"])
@login_required
def contact_donor(donation_id):
    name = session["display_name"]
    kind = session["account_role"]
    phone = request.form.get("receiver_contact","").strip()
    message = request.form.get("message","").strip()
    if not phone:
        flash("Enter contact details so the donor can coordinate pickup.", "error")
        return redirect(url_for("available_food"))
    with connect_db() as db:
        donation = db.execute("SELECT * FROM donations WHERE id=? AND status='Available'", (donation_id,)).fetchone()
        if donation is None:
            flash("This listing is no longer available.", "error")
            return redirect(url_for("available_food"))
        db.execute("""INSERT INTO receiver_requests
        (donation_id,receiver_name,receiver_kind,receiver_contact,message,status,created_at)
        VALUES(?,?,?,?,?,'Pending',?)""",
        (donation_id,name,kind,phone,message,datetime.now().strftime("%Y-%m-%d %H:%M")))
        db.execute("UPDATE donations SET status='Requested' WHERE id=?", (donation_id,))
    flash("Your interest was saved. Please contact the donor directly using the donor contact shown on the listing to arrange pickup.", "success")
    return redirect(url_for("available_food"))

TRACKING_SELECT = """SELECT donations.*,
    (SELECT receiver_name FROM receiver_requests WHERE donation_id=donations.id ORDER BY id DESC LIMIT 1) AS receiver_name,
    (SELECT receiver_kind FROM receiver_requests WHERE donation_id=donations.id ORDER BY id DESC LIMIT 1) AS receiver_kind,
    (SELECT receiver_contact FROM receiver_requests WHERE donation_id=donations.id ORDER BY id DESC LIMIT 1) AS receiver_contact,
    (SELECT ngo_name FROM ngo_records WHERE donation_id=donations.id ORDER BY id DESC LIMIT 1) AS receiving_org,
    (SELECT portal_accounts.role FROM ngo_records LEFT JOIN portal_accounts ON portal_accounts.id=ngo_records.account_id WHERE ngo_records.donation_id=donations.id ORDER BY ngo_records.id DESC LIMIT 1) AS receiver_level,
    (SELECT portal_accounts.email FROM ngo_records LEFT JOIN portal_accounts ON portal_accounts.id=ngo_records.account_id WHERE ngo_records.donation_id=donations.id ORDER BY ngo_records.id DESC LIMIT 1) AS receiver_email,
    (SELECT account_id FROM ngo_records WHERE donation_id=donations.id ORDER BY id DESC LIMIT 1) AS ngo_account_id,
    (SELECT display_name FROM portal_accounts WHERE id=donations.collector_account_id) AS collector_name,
    (SELECT role FROM portal_accounts WHERE id=donations.collector_account_id) AS collector_role,
    donations.collector_account_id AS collector_account_id,
    (SELECT receiver_confirmed_at FROM ngo_records WHERE donation_id=donations.id ORDER BY id DESC LIMIT 1) AS receiver_confirmed_at,
    (SELECT status FROM ngo_records WHERE donation_id=donations.id ORDER BY id DESC LIMIT 1) AS distribution_status,
    (SELECT id FROM ngo_records WHERE donation_id=donations.id ORDER BY id DESC LIMIT 1) AS ngo_record_id
    FROM donations ORDER BY donations.id DESC"""

@app.route("/dashboard", methods=["GET","POST"])
@any_account_required
def dashboard():
    if session["account_role"] == "Donor":
        if request.method == "POST":
            abort(403)
        with connect_db() as db:
            donations = db.execute("""SELECT donations.*,
                (SELECT ngo_name FROM ngo_records WHERE donation_id=donations.id ORDER BY id DESC LIMIT 1) AS receiving_org,
                (SELECT portal_accounts.role FROM ngo_records LEFT JOIN portal_accounts ON portal_accounts.id=ngo_records.account_id WHERE ngo_records.donation_id=donations.id ORDER BY ngo_records.id DESC LIMIT 1) AS receiver_level,
                (SELECT receiver_confirmed_at FROM ngo_records WHERE donation_id=donations.id ORDER BY id DESC LIMIT 1) AS receiver_confirmed_at,
                (SELECT status FROM ngo_records WHERE donation_id=donations.id ORDER BY id DESC LIMIT 1) AS distribution_status
                FROM donations WHERE donor_account_id=? ORDER BY donations.id DESC""", (session["account_id"],)).fetchall()
        return render_template("donor_dashboard.html", donations=donations)
    if request.method == "POST":
        donation_id = request.form.get("donation_id", type=int)
        status = request.form.get("status","")
        if not donation_id or status not in ["Available","Requested","Awaiting Confirmation","Collected","Completed","Cancelled"]:
            abort(400)
        with connect_db() as db:
            collector = db.execute("SELECT collector_account_id FROM donations WHERE id=?", (donation_id,)).fetchone()
            if collector is None:
                abort(404)
            if collector["collector_account_id"] != session["account_id"]:
                flash("Only the assigned collector can update this donation status.", "error")
                return redirect(url_for("dashboard"))
            db.execute("UPDATE donations SET status=? WHERE id=?", (status,donation_id))
            if status in ["Collected","Completed"]:
                db.execute("UPDATE receiver_requests SET status=? WHERE donation_id=?", (status,donation_id))
        flash("Donation status updated.", "success")
        return redirect(url_for("dashboard"))
    with connect_db() as db:
        donations = db.execute(TRACKING_SELECT).fetchall()
        requests = db.execute("""SELECT receiver_requests.*, donations.food_name, donations.donor_name,
        donations.contact AS donor_contact, donations.pickup_location
        FROM receiver_requests JOIN donations ON donations.id=receiver_requests.donation_id
        ORDER BY receiver_requests.id DESC""").fetchall()
        ngo_records = db.execute("""SELECT ngo_records.*, donations.donor_name
        FROM ngo_records JOIN donations ON donations.id=ngo_records.donation_id
        ORDER BY ngo_records.id DESC""").fetchall()
        stats = [db.execute("SELECT COUNT(*) FROM donations").fetchone()[0],
                 db.execute("SELECT COUNT(*) FROM donations WHERE status='Available'").fetchone()[0],
                 db.execute("SELECT COUNT(*) FROM donations WHERE status='Requested'").fetchone()[0],
                 db.execute("SELECT COUNT(*) FROM donations WHERE status='Completed'").fetchone()[0]]
        collectors = db.execute("SELECT id, display_name, role FROM portal_accounts WHERE role IN ('NGO','Volunteer') ORDER BY display_name COLLATE NOCASE").fetchall()
    dashboard_snapshot = [{"id": d["id"], "status": d["status"], "confirmed": d["receiver_confirmed_at"], "distribution": d["distribution_status"], "collector": d["collector_account_id"]} for d in donations]
    return render_template("dashboard.html", donations=donations, requests=requests, ngo_records=ngo_records, stats=stats, dashboard_snapshot=dashboard_snapshot, collectors=collectors)

@app.route("/donation/<int:donation_id>/assign-collector", methods=["POST"])
@login_required
def assign_collector(donation_id):
    collector_id = request.form.get("collector_account_id", type=int)
    if collector_id is None:
        flash("Choose an NGO or volunteer account as collector.", "error")
        return redirect(url_for("dashboard"))
    with connect_db() as db:
        collector = db.execute("SELECT id FROM portal_accounts WHERE id=? AND role IN ('NGO','Volunteer')", (collector_id,)).fetchone()
        donation = db.execute("SELECT id FROM donations WHERE id=?", (donation_id,)).fetchone()
        if collector is None or donation is None:
            abort(400)
        db.execute("UPDATE donations SET collector_account_id=? WHERE id=?", (collector_id, donation_id))
    flash("Collector assigned. Only this account can update the donation status.", "success")
    return redirect(url_for("dashboard"))

@app.route("/api/dashboard-tracking")
@login_required
def dashboard_tracking_api():
    with connect_db() as db:
        rows = db.execute(TRACKING_SELECT).fetchall()
    return jsonify([{"id": row["id"], "status": row["status"], "confirmed": row["receiver_confirmed_at"], "distribution": row["distribution_status"], "collector": row["collector_account_id"]} for row in rows])

if __name__ == "__main__":
    init_db()
    app.run(debug=True)

# Initialize the SQLite schema for Flask CLI and WSGI deployments too.
with app.app_context():
    init_db()
