"""Smart Insurance Policy Management - base project (Flask + SQLite)."""
import os
import sqlite3
from datetime import date, datetime, timedelta

from flask import (Flask, flash, g, jsonify, redirect, render_template,
                   request, url_for)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "insurance.db")

app = Flask(__name__)
app.secret_key = "change-this-secret-key"

POLICY_TYPES = ["Health", "Life", "Vehicle", "Home", "Travel"]
RISK_LEVELS = ["Low", "Medium", "High"]
CLAIM_STATUSES = ["Pending", "Approved", "Rejected"]
EXPIRY_WARNING_DAYS = 30


# ---------------------------------------------------------------- database
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    with sqlite3.connect(DB_PATH) as db, open(os.path.join(BASE_DIR, "schema.sql")) as f:
        db.executescript(f.read())


# ------------------------------------------------------------ business logic
def calculate_age(dob_str):
    dob = datetime.strptime(dob_str, "%Y-%m-%d").date()
    today = date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def calculate_premium(policy_type, coverage, age, risk, term_years):
    """Rule-based 'smart' premium: annual rate x age x risk, minus multi-year discount."""
    base_rate = {"Health": 0.025, "Life": 0.012, "Vehicle": 0.030,
                 "Home": 0.008, "Travel": 0.010}.get(policy_type, 0.02)

    age_factor = 1.0
    if policy_type in ("Health", "Life"):
        if age < 25:
            age_factor = 0.9
        elif age <= 40:
            age_factor = 1.0
        elif age <= 55:
            age_factor = 1.3
        else:
            age_factor = 1.7
    elif policy_type == "Vehicle" and age < 25:
        age_factor = 1.25  # young drivers

    risk_factor = {"Low": 0.9, "Medium": 1.0, "High": 1.35}.get(risk, 1.0)
    discount = min(0.05 * (term_years - 1), 0.15)  # 5% per extra year, max 15%

    annual = coverage * base_rate * age_factor * risk_factor * (1 - discount)
    return round(annual * term_years, 2)


def add_years(d, years):
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 Feb
        return d.replace(year=d.year + years, day=28)


def policy_status(end_date_str):
    end = datetime.strptime(end_date_str, "%Y-%m-%d").date()
    days_left = (end - date.today()).days
    if days_left < 0:
        return "Expired", days_left
    if days_left <= EXPIRY_WARNING_DAYS:
        return "Expiring Soon", days_left
    return "Active", days_left


def enrich(rows):
    out = []
    for r in rows:
        d = dict(r)
        d["status"], d["days_left"] = policy_status(d["end_date"])
        out.append(d)
    return out


POLICY_SELECT = """SELECT p.*, c.name AS customer_name, c.dob AS customer_dob
                   FROM policies p JOIN customers c ON c.id = p.customer_id"""


# ------------------------------------------------------------------ routes
@app.route("/")
def dashboard():
    db = get_db()
    policies = enrich(db.execute(POLICY_SELECT + " ORDER BY p.end_date").fetchall())
    stats = {
        "customers": db.execute("SELECT COUNT(*) FROM customers").fetchone()[0],
        "policies": len(policies),
        "active": sum(1 for p in policies if p["status"] != "Expired"),
        "premium": sum(p["premium"] for p in policies if p["status"] != "Expired"),
        "pending_claims": db.execute(
            "SELECT COUNT(*) FROM claims WHERE status='Pending'").fetchone()[0],
    }
    expiring = [p for p in policies if p["status"] == "Expiring Soon"]
    return render_template("dashboard.html", stats=stats, expiring=expiring)


# ---- customers
@app.route("/customers", methods=["GET", "POST"])
def customers():
    db = get_db()
    if request.method == "POST":
        f = request.form
        if not f.get("name") or not f.get("dob"):
            flash("Name and date of birth are required.", "error")
        else:
            db.execute("INSERT INTO customers (name,email,phone,dob,address) VALUES (?,?,?,?,?)",
                       (f["name"].strip(), f.get("email"), f.get("phone"), f["dob"], f.get("address")))
            db.commit()
            flash("Customer added.", "success")
        return redirect(url_for("customers"))
    rows = db.execute("SELECT * FROM customers ORDER BY name").fetchall()
    return render_template("customers.html", customers=rows)


@app.route("/customers/<int:cid>/delete", methods=["POST"])
def delete_customer(cid):
    db = get_db()
    db.execute("DELETE FROM customers WHERE id=?", (cid,))
    db.commit()
    flash("Customer (and their policies/claims) deleted.", "success")
    return redirect(url_for("customers"))


# ---- policies
@app.route("/policies")
def policies():
    q = request.args.get("q", "").strip()
    db = get_db()
    sql, args = POLICY_SELECT, []
    if q:
        sql += " WHERE c.name LIKE ? OR p.policy_number LIKE ? OR p.policy_type LIKE ?"
        args = [f"%{q}%"] * 3
    rows = enrich(db.execute(sql + " ORDER BY p.id DESC", args).fetchall())
    return render_template("policies.html", policies=rows, q=q)


@app.route("/policies/new", methods=["GET", "POST"])
def new_policy():
    db = get_db()
    customers_ = db.execute("SELECT * FROM customers ORDER BY name").fetchall()
    if request.method == "POST":
        f = request.form
        try:
            customer = db.execute("SELECT * FROM customers WHERE id=?",
                                  (f["customer_id"],)).fetchone()
            coverage = float(f["coverage_amount"])
            term = int(f["term_years"])
            start = datetime.strptime(f["start_date"], "%Y-%m-%d").date()
            if coverage <= 0 or term < 1:
                raise ValueError
        except (KeyError, ValueError, TypeError):
            flash("Please enter valid policy details.", "error")
            return render_template("policy_form.html", customers=customers_, types=POLICY_TYPES,
                                   risks=RISK_LEVELS, today=date.today().isoformat())
        premium = calculate_premium(f["policy_type"], coverage,
                                    calculate_age(customer["dob"]), f["risk_level"], term)
        end = add_years(start, term)
        cur = db.execute(
            """INSERT INTO policies (customer_id,policy_type,coverage_amount,risk_level,
               term_years,premium,start_date,end_date) VALUES (?,?,?,?,?,?,?,?)""",
            (customer["id"], f["policy_type"], coverage, f["risk_level"], term,
             premium, start.isoformat(), end.isoformat()))
        db.execute("UPDATE policies SET policy_number=? WHERE id=?",
                   (f"POL-{start.year}-{cur.lastrowid:05d}", cur.lastrowid))
        db.commit()
        flash("Policy created.", "success")
        return redirect(url_for("policies"))
    return render_template("policy_form.html", customers=customers_, types=POLICY_TYPES,
                           risks=RISK_LEVELS, today=date.today().isoformat())


@app.route("/policies/<int:pid>/renew", methods=["POST"])
def renew_policy(pid):
    db = get_db()
    p = db.execute("SELECT * FROM policies WHERE id=?", (pid,)).fetchone()
    if p:
        old_end = datetime.strptime(p["end_date"], "%Y-%m-%d").date()
        new_start = max(old_end, date.today())
        new_end = add_years(new_start, p["term_years"])
        db.execute("UPDATE policies SET start_date=?, end_date=? WHERE id=?",
                   (new_start.isoformat(), new_end.isoformat(), pid))
        db.commit()
        flash(f"Policy renewed until {new_end.isoformat()}.", "success")
    return redirect(url_for("policies"))


@app.route("/policies/<int:pid>/delete", methods=["POST"])
def delete_policy(pid):
    db = get_db()
    db.execute("DELETE FROM policies WHERE id=?", (pid,))
    db.commit()
    flash("Policy deleted.", "success")
    return redirect(url_for("policies"))


@app.route("/api/premium")
def api_premium():
    """Live premium quote used by the policy form."""
    try:
        db = get_db()
        c = db.execute("SELECT dob FROM customers WHERE id=?",
                       (request.args["customer_id"],)).fetchone()
        premium = calculate_premium(request.args["policy_type"],
                                    float(request.args["coverage_amount"]),
                                    calculate_age(c["dob"]),
                                    request.args["risk_level"],
                                    int(request.args["term_years"]))
        return jsonify(premium=premium)
    except (KeyError, ValueError, TypeError):
        return jsonify(premium=None), 400


# ---- claims
@app.route("/claims")
def claims():
    rows = get_db().execute(
        """SELECT cl.*, p.policy_number, c.name AS customer_name
           FROM claims cl JOIN policies p ON p.id=cl.policy_id
           JOIN customers c ON c.id=p.customer_id ORDER BY cl.id DESC""").fetchall()
    return render_template("claims.html", claims=rows, statuses=CLAIM_STATUSES)


@app.route("/claims/new", methods=["GET", "POST"])
def new_claim():
    db = get_db()
    pols = enrich(db.execute(POLICY_SELECT + " ORDER BY c.name").fetchall())
    pols = [p for p in pols if p["status"] != "Expired"]
    if request.method == "POST":
        f = request.form
        policy = db.execute("SELECT * FROM policies WHERE id=?", (f.get("policy_id"),)).fetchone()
        try:
            amount = float(f["amount"])
        except (KeyError, ValueError):
            amount = 0
        if not policy or amount <= 0:
            flash("Choose a policy and enter a valid amount.", "error")
        elif amount > policy["coverage_amount"]:
            flash("Claim amount exceeds the policy coverage.", "error")
        else:
            db.execute("INSERT INTO claims (policy_id,claim_date,amount,description) VALUES (?,?,?,?)",
                       (policy["id"], f["claim_date"], amount, f.get("description")))
            db.commit()
            flash("Claim filed.", "success")
            return redirect(url_for("claims"))
    return render_template("claim_form.html", policies=pols, today=date.today().isoformat())


@app.route("/claims/<int:cid>/status", methods=["POST"])
def claim_status(cid):
    status = request.form.get("status")
    if status in CLAIM_STATUSES:
        db = get_db()
        db.execute("UPDATE claims SET status=? WHERE id=?", (status, cid))
        db.commit()
        flash("Claim status updated.", "success")
    return redirect(url_for("claims"))


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
