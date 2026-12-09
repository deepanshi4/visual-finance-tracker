# Visual Finance Tracker (Python + Flask)

A website to track your monthly balance, daily spendings and savings, with charts and an
automatic **extra savings** calculation (balance - spendings - savings).

## Features
- Sign up / log in (name, email, password, date of birth, occupation, school or organization, earning yes/no)
- Welcome dashboard with Current Balance, Total Spendings, Total Savings and Extra Savings
- Balance page (monthly balance history)
- Spendings page: daily form for transportation, food, entertainment, phone recharge, shopping, trips, rent, medications and other, with category and per-day charts
- Savings page: loans, EMI, PF and other goals with bar and progress charts
- "Try demo account" button: random profile with three months of sample data (deleted on exit)
- Passwords are hashed, forms have CSRF protection, each user only sees their own data

## Run it on your computer
```
python -m venv venv
venv\Scripts\activate          (Windows)   |   source venv/bin/activate   (Mac/Linux)
pip install -r requirements.txt
python app.py
```
Open http://127.0.0.1:5000

Your data is stored in `finance.db` (SQLite) next to `app.py`.

## Put it online (free options)
- **PythonAnywhere:** upload the folder, create a Flask web app, point the WSGI file to `app.py` (`from app import app as application`).
- **Render / Railway:** connect a GitHub repo, build command `pip install -r requirements.txt`,
  start command `gunicorn app:app`. Set an environment variable `SECRET_KEY` to a long random value.
  Note: free hosts may reset the SQLite file on redeploy; use a persistent disk for real use.

## Project structure
```
app.py            all routes, database and calculations
templates/        HTML pages (Jinja)
static/           style.css, charts.js, chart.umd.js (Chart.js, bundled), logo.svg
requirements.txt  Flask and gunicorn
```
