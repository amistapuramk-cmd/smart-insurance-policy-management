"""Optional: load sample data.  Run:  python seed.py"""
from datetime import date, timedelta
import sqlite3
from app import init_db, DB_PATH, calculate_premium, calculate_age, add_years

init_db()
db = sqlite3.connect(DB_PATH)
people = [("Ravi Kumar", "ravi@example.com", "9876543210", "1990-05-14", "Hyderabad"),
          ("Anita Rao", "anita@example.com", "9123456780", "1968-11-02", "Secunderabad")]
for p in people:
    db.execute("INSERT INTO customers (name,email,phone,dob,address) VALUES (?,?,?,?,?)", p)
db.commit()
samples = [(1, "Health", 500000, "Medium", 1, date.today() - timedelta(days=350)),
           (2, "Life", 2000000, "Low", 3, date.today() - timedelta(days=30)),
           (1, "Vehicle", 800000, "High", 1, date.today() - timedelta(days=100))]
for cid, t, cov, risk, term, start in samples:
    dob = db.execute("SELECT dob FROM customers WHERE id=?", (cid,)).fetchone()[0]
    prem = calculate_premium(t, cov, calculate_age(dob), risk, term)
    cur = db.execute("""INSERT INTO policies (customer_id,policy_type,coverage_amount,risk_level,
        term_years,premium,start_date,end_date) VALUES (?,?,?,?,?,?,?,?)""",
        (cid, t, cov, risk, term, prem, start.isoformat(), add_years(start, term).isoformat()))
    db.execute("UPDATE policies SET policy_number=? WHERE id=?",
               (f"POL-{start.year}-{cur.lastrowid:05d}", cur.lastrowid))
db.commit()
print("Sample data loaded.")
