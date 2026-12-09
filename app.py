"""Visual Finance Tracker - a Flask website.

Run:  python app.py   then open http://127.0.0.1:5000
"""
import calendar
import os
import random
import re
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("VFT_DB", os.path.join(BASE_DIR, "finance.db"))

CATEGORIES = ["Transportation", "Food", "Entertainment", "Phone Recharge", "Shopping",
              "Trips", "Rent", "Medications", "Other"]
SAVING_TYPES = ["Loan", "EMI", "PF", "Other"]
OCCUPATIONS = ["Student", "Working Professional"]
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

app = Flask(__name__)


def _secret_key():
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    path = os.path.join(BASE_DIR, ".secret_key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().strip()


app.secret_key = _secret_key()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

# ----------------------------------------------------------------- database
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE,
    password_hash TEXT,
    name TEXT NOT NULL,
    dob TEXT NOT NULL,
    occupation TEXT NOT NULL,
    organization TEXT NOT NULL,
    earning TEXT NOT NULL,
    is_demo INTEGER NOT NULL DEFAULT 0,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS balances(
    user_id INTEGER NOT NULL, month TEXT NOT NULL, amount REAL NOT NULL,
    PRIMARY KEY(user_id, month)
);
CREATE TABLE IF NOT EXISTS expenses(
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
    date TEXT NOT NULL, category TEXT NOT NULL, amount REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS savings(
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
    date TEXT NOT NULL, type TEXT NOT NULL, name TEXT NOT NULL, amount REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_exp ON expenses(user_id, date);
CREATE INDEX IF NOT EXISTS ix_sav ON savings(user_id, date);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    con.commit()
    con.close()


# ----------------------------------------------------------------- helpers
def calc_age(dob, today=None):
    today = today or date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def parse_amount(raw):
    try:
        x = float(raw)
    except (TypeError, ValueError):
        return None
    if x != x or x < 0 or x > 1e9:
        return None
    return round(x, 2)


def parse_date(raw):
    try:
        return date.fromisoformat(raw or "")
    except ValueError:
        return None


def current_month():
    return date.today().strftime("%Y-%m")


def requested_month():
    mk = request.args.get("month", "")
    return mk if MONTH_RE.match(mk) else current_month()


def user_months(uid, extra=()):
    rows = get_db().execute(
        "SELECT month AS m FROM balances WHERE user_id=? "
        "UNION SELECT substr(date,1,7) FROM expenses WHERE user_id=? "
        "UNION SELECT substr(date,1,7) FROM savings WHERE user_id=?", (uid, uid, uid)).fetchall()
    months = {r[0] for r in rows}
    months.add(current_month())
    months.update(extra)
    return sorted(months)


def month_progress(mk, today=None):
    today = today or date.today()
    y, m = int(mk[:4]), int(mk[5:7])
    dim = calendar.monthrange(y, m)[1]
    if (y, m) == (today.year, today.month):
        elapsed = today.day
    elif (y, m) < (today.year, today.month):
        elapsed = dim
    else:
        elapsed = 1
    return dim, elapsed, max(dim - elapsed, 0)


def summary(uid, mk):
    db = get_db()
    row = db.execute("SELECT amount FROM balances WHERE user_id=? AND month=?", (uid, mk)).fetchone()
    spent = db.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE user_id=? AND substr(date,1,7)=?",
                       (uid, mk)).fetchone()[0]
    saved = db.execute("SELECT COALESCE(SUM(amount),0) FROM savings WHERE user_id=? AND substr(date,1,7)=?",
                       (uid, mk)).fetchone()[0]
    bal = row["amount"] if row else 0.0
    return {"has_balance": row is not None, "balance": bal, "spent": spent, "saved": saved,
            "extra": bal - spent - saved}


def money(x):
    return "₹{:,.2f}".format(x or 0)


app.jinja_env.filters["money"] = money


def get_csrf():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


@app.context_processor
def inject():
    return {"csrf_token": get_csrf, "current_month": current_month()}


@app.before_request
def load_user():
    g.user = None
    uid = session.get("uid")
    if uid:
        g.user = get_db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if g.user is None:
            session.pop("uid", None)
    if request.method == "POST":
        token = session.get("csrf", "")
        if not token or not secrets.compare_digest(token, request.form.get("csrf_token", "")):
            abort(400)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def delete_user_data(uid):
    db = get_db()
    for table in ("balances", "expenses", "savings"):
        db.execute("DELETE FROM %s WHERE user_id=?" % table, (uid,))
    db.execute("DELETE FROM users WHERE id=?", (uid,))
    db.commit()


# ----------------------------------------------------------------- auth pages
@app.route("/")
def home():
    if g.user:
        return redirect(url_for("dashboard"))
    return render_template("landing.html")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if g.user:
        return redirect(url_for("dashboard"))
    form = request.form if request.method == "POST" else {}
    if request.method == "POST":
        name = form.get("name", "").strip()
        email = form.get("email", "").strip().lower()
        password = form.get("password", "")
        occupation = form.get("occupation", "")
        org = form.get("organization", "").strip()
        earning = form.get("earning", "")
        dob = parse_date(form.get("dob"))
        errors = []
        if not name or len(name) > 80:
            errors.append("Please enter your name.")
        if not EMAIL_RE.match(email):
            errors.append("Please enter a valid email address.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters.")
        if dob is None or dob >= date.today() or calc_age(dob) > 120:
            errors.append("Please enter a valid date of birth.")
        if occupation not in OCCUPATIONS:
            errors.append("Please choose student or working professional.")
        if not org or len(org) > 120:
            errors.append("Please enter your school or organization name.")
        if earning not in ("Yes", "No"):
            errors.append("Please say whether you are earning.")
        if not errors:
            try:
                db = get_db()
                cur = db.execute(
                    "INSERT INTO users(email,password_hash,name,dob,occupation,organization,earning,created) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (email, generate_password_hash(password), name, dob.isoformat(), occupation, org,
                     earning, datetime.now().isoformat()))
                db.commit()
            except sqlite3.IntegrityError:
                errors.append("An account with this email already exists. Please log in.")
            else:
                session.clear()
                session["uid"] = cur.lastrowid
                flash("Account created. Welcome!", "ok")
                return redirect(url_for("dashboard"))
        for e in errors:
            flash(e, "err")
    return render_template("signup.html", form=form, occupations=OCCUPATIONS)


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and user["password_hash"] and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session["uid"] = user["id"]
            return redirect(url_for("dashboard"))
        flash("Incorrect email or password.", "err")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    if g.user and g.user["is_demo"]:
        delete_user_data(g.user["id"])
    session.clear()
    return redirect(url_for("home"))


# ----------------------------------------------------------------- demo account
def create_demo_user():
    rnd = random.Random()
    db = get_db()
    # remove stale demo accounts (older than a day)
    cutoff = (datetime.now() - timedelta(days=1)).isoformat()
    for r in db.execute("SELECT id FROM users WHERE is_demo=1 AND created<?", (cutoff,)).fetchall():
        delete_user_data(r["id"])

    student = rnd.random() < 0.5
    dob = date(rnd.randint(1996, 2006), rnd.randint(1, 12), rnd.randint(1, 28))
    names = ["Aarav Sharma", "Priya Verma", "Rohan Mehta", "Ananya Singh", "Kavya Nair", "Arjun Reddy",
             "Isha Gupta", "Vihaan Joshi"]
    orgs = (["Delhi Public School", "Banasthali Vidyapith", "St. Xavier's College"] if student
            else ["TechNova Pvt. Ltd.", "BrightPath Solutions", "Orbit Systems"])
    cur = db.execute(
        "INSERT INTO users(email,password_hash,name,dob,occupation,organization,earning,is_demo,created) "
        "VALUES(NULL,NULL,?,?,?,?,?,1,?)",
        (rnd.choice(names), dob.isoformat(), "Student" if student else "Working Professional",
         rnd.choice(orgs), "No" if student else "Yes", datetime.now().isoformat()))
    uid = cur.lastrowid

    today = date.today()
    ranges = {"Transportation": (30, 200), "Food": (80, 450), "Entertainment": (30, 400),
              "Shopping": (50, 900), "Trips": (50, 700), "Medications": (20, 250), "Other": (20, 300)}
    for back in (2, 1, 0):
        y, m = today.year, today.month - back
        while m <= 0:
            m += 12
            y -= 1
        mk = "%04d-%02d" % (y, m)
        last = today.day if back == 0 else calendar.monthrange(y, m)[1]
        db.execute("INSERT INTO balances VALUES(?,?,?)", (uid, mk, float(rnd.randrange(30000, 70000, 500))))
        rows = []
        for day in range(1, last + 1):
            d = date(y, m, day).isoformat()
            for cat, (lo, hi) in ranges.items():
                if rnd.random() < 0.5:
                    rows.append((uid, d, cat, float(rnd.randrange(lo, hi, 10))))
        rows.append((uid, "%s-01" % mk, "Rent", float(rnd.choice([5000, 6500, 8000]))))
        if last >= 5:
            rows.append((uid, "%s-05" % mk, "Phone Recharge", float(rnd.choice([299, 399, 599]))))
        db.executemany("INSERT INTO expenses(user_id,date,category,amount) VALUES(?,?,?,?)", rows)
        sav = [(uid, "%s-03" % mk, "EMI", "Laptop EMI", float(rnd.choice([1500, 2000, 2500]))),
               (uid, "%s-07" % mk, "PF", "Provident Fund", float(rnd.choice([1000, 1500, 2000]))),
               (uid, "%s-15" % mk, "Other", "Emergency fund", float(rnd.randrange(500, 3000, 100)))]
        db.executemany("INSERT INTO savings(user_id,date,type,name,amount) VALUES(?,?,?,?,?)",
                       [s for s in sav if s[1] <= today.isoformat()])
    db.commit()
    return uid


@app.route("/demo", methods=["POST"])
def demo():
    uid = create_demo_user()
    session.clear()
    session["uid"] = uid
    return redirect(url_for("dashboard"))


# ----------------------------------------------------------------- app pages
@app.route("/dashboard")
@login_required
def dashboard():
    uid, mk = g.user["id"], requested_month()
    db = get_db()
    s = summary(uid, mk)
    dim, elapsed, left = month_progress(mk)
    avg = s["spent"] / max(elapsed, 1)

    if not s["has_balance"]:
        note = "Add your current balance in the Balance page to see your extra savings."
    elif s["extra"] < 0:
        note = "You are over budget by %s. Try cutting back on spendings." % money(-s["extra"])
    elif left > 0:
        note = ("You can spend about %s per day for the remaining %d days and still keep your extra savings."
                % (money(s["extra"] / left), left))
    else:
        note = "Month complete. Your extra savings are %s." % money(s["extra"])

    cats = db.execute("SELECT category, SUM(amount) t FROM expenses WHERE user_id=? AND substr(date,1,7)=? "
                      "GROUP BY category ORDER BY t DESC", (uid, mk)).fetchall()
    months = [m for m in user_months(uid, [mk]) if m <= mk][-6:]
    trend = [dict(month=m, **summary(uid, m)) for m in months]
    chart = {
        "cats": {"labels": [r["category"] for r in cats], "values": [round(r["t"], 2) for r in cats]},
        "split": {"labels": ["Balance", "Spent", "Saved", "Extra"],
                  "values": [round(s["balance"], 2), round(s["spent"], 2), round(s["saved"], 2), round(s["extra"], 2)]},
        "trend": {"labels": [t["month"] for t in trend],
                  "spent": [round(t["spent"], 2) for t in trend],
                  "saved": [round(t["saved"], 2) for t in trend],
                  "extra": [round(t["extra"], 2) for t in trend]},
    }
    return render_template("dashboard.html", s=s, mk=mk, months=user_months(uid, [mk]), avg=avg, note=note,
                           chart=chart, age=calc_age(date.fromisoformat(g.user["dob"])))


@app.route("/balance", methods=["GET", "POST"])
@login_required
def balance():
    uid, db = g.user["id"], get_db()
    if request.method == "POST":
        mk = request.form.get("month", "")
        amount = parse_amount(request.form.get("amount"))
        if not MONTH_RE.match(mk) or amount is None:
            flash("Choose a month and enter a balance of 0 or more.", "err")
        else:
            db.execute("INSERT INTO balances(user_id,month,amount) VALUES(?,?,?) "
                       "ON CONFLICT(user_id,month) DO UPDATE SET amount=excluded.amount", (uid, mk, amount))
            db.commit()
            flash("Saved balance for %s." % mk, "ok")
        return redirect(url_for("balance"))
    rows = db.execute("SELECT month, amount FROM balances WHERE user_id=? ORDER BY month DESC", (uid,)).fetchall()
    return render_template("balance.html", rows=rows)


@app.route("/spendings", methods=["GET", "POST"])
@login_required
def spendings():
    uid, db = g.user["id"], get_db()
    if request.method == "POST":
        d = parse_date(request.form.get("date"))
        if d is None:
            flash("Please choose a valid date.", "err")
            return redirect(url_for("spendings"))
        rows, bad = [], False
        for i, cat in enumerate(CATEGORIES):
            raw = request.form.get("amt_%d" % i, "").strip()
            if raw == "":
                continue
            amount = parse_amount(raw)
            if amount is None:
                bad = True
                break
            if amount > 0:
                rows.append((uid, d.isoformat(), cat, amount))
        if bad:
            flash("Amounts must be numbers of 0 or more.", "err")
        elif not rows:
            flash("Enter at least one amount above 0.", "err")
        else:
            db.executemany("INSERT INTO expenses(user_id,date,category,amount) VALUES(?,?,?,?)", rows)
            db.commit()
            flash("Saved %d spending entries for %s." % (len(rows), d.isoformat()), "ok")
        return redirect(url_for("spendings", month=d.strftime("%Y-%m")))

    mk = requested_month()
    entries = db.execute("SELECT * FROM expenses WHERE user_id=? AND substr(date,1,7)=? ORDER BY date DESC, id DESC",
                         (uid, mk)).fetchall()
    by_cat, by_day = {}, {}
    for e in entries:
        by_cat[e["category"]] = by_cat.get(e["category"], 0) + e["amount"]
        by_day[e["date"][8:]] = by_day.get(e["date"][8:], 0) + e["amount"]
    days = sorted(by_day)
    chart = {"cats": {"labels": list(by_cat), "values": [round(v, 2) for v in by_cat.values()]},
             "days": {"labels": days, "values": [round(by_day[d], 2) for d in days]}}
    return render_template("spendings.html", mk=mk, months=user_months(uid, [mk]), categories=CATEGORIES,
                           entries=entries, total=sum(by_cat.values()), chart=chart, today=date.today().isoformat())


@app.route("/spendings/<int:eid>/delete", methods=["POST"])
@login_required
def delete_expense(eid):
    db = get_db()
    row = db.execute("SELECT date FROM expenses WHERE id=? AND user_id=?", (eid, g.user["id"])).fetchone()
    if row is None:
        abort(404)
    db.execute("DELETE FROM expenses WHERE id=? AND user_id=?", (eid, g.user["id"]))
    db.commit()
    return redirect(url_for("spendings", month=row["date"][:7]))


@app.route("/savings", methods=["GET", "POST"])
@login_required
def savings():
    uid, db = g.user["id"], get_db()
    if request.method == "POST":
        d = parse_date(request.form.get("date"))
        stype = request.form.get("type", "")
        name = request.form.get("name", "").strip()
        amount = parse_amount(request.form.get("amount"))
        if d is None or stype not in SAVING_TYPES or not name or len(name) > 80 or not amount:
            flash("Enter a date, a type, a goal name and an amount above 0.", "err")
            return redirect(url_for("savings"))
        db.execute("INSERT INTO savings(user_id,date,type,name,amount) VALUES(?,?,?,?,?)",
                   (uid, d.isoformat(), stype, name, amount))
        db.commit()
        flash("Saved.", "ok")
        return redirect(url_for("savings", month=d.strftime("%Y-%m")))

    mk = requested_month()
    entries = db.execute("SELECT * FROM savings WHERE user_id=? AND substr(date,1,7)=? ORDER BY date ASC, id ASC",
                         (uid, mk)).fetchall()
    by_type, run, line = {}, 0, {"labels": [], "values": []}
    for e in entries:
        by_type[e["type"]] = by_type.get(e["type"], 0) + e["amount"]
        run += e["amount"]
        line["labels"].append(e["date"][8:])
        line["values"].append(round(run, 2))
    chart = {"types": {"labels": list(by_type), "values": [round(v, 2) for v in by_type.values()]}, "line": line}
    return render_template("savings.html", mk=mk, months=user_months(uid, [mk]), types=SAVING_TYPES,
                           entries=entries, total=run, chart=chart, today=date.today().isoformat())


@app.route("/savings/<int:sid>/delete", methods=["POST"])
@login_required
def delete_saving(sid):
    db = get_db()
    row = db.execute("SELECT date FROM savings WHERE id=? AND user_id=?", (sid, g.user["id"])).fetchone()
    if row is None:
        abort(404)
    db.execute("DELETE FROM savings WHERE id=? AND user_id=?", (sid, g.user["id"]))
    db.commit()
    return redirect(url_for("savings", month=row["date"][:7]))


@app.route("/profile")
@login_required
def profile():
    u = g.user
    return render_template("profile.html", u=u, age=calc_age(date.fromisoformat(u["dob"])))


@app.route("/profile/delete", methods=["POST"])
@login_required
def delete_account():
    delete_user_data(g.user["id"])
    session.clear()
    flash("Your account and data were deleted.", "ok")
    return redirect(url_for("home"))


init_db()

if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=int(os.environ.get("PORT", 5000)))
