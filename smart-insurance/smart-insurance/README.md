# Smart Insurance Policy Management

A simple base project built with **Python, Flask and SQLite**.

## Features
- Customer management (add / delete)
- Policy management (create, search, renew, delete) with auto policy numbers
- **Smart premium calculator** (policy type, customer age, risk level, coverage, multi-year discount) with live quote
- Policy status tracking: Active / Expiring Soon (30 days) / Expired
- Claims: file a claim (validated against coverage), approve / reject
- Dashboard with totals and upcoming renewals

## Run
```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python seed.py                  # optional sample data
python app.py
```
Open http://127.0.0.1:5000

## Structure
```
app.py          routes + business logic (premium rules in calculate_premium)
schema.sql      database tables
seed.py         sample data
templates/      HTML pages (Jinja2)
static/         CSS
```

## Ideas to extend
Login/roles, email renewal reminders, PDF policy documents, payment tracking, REST API, ML-based risk scoring.
