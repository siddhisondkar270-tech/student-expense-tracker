import csv
import io
import sqlite3
from contextlib import contextmanager
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from flask import Flask, flash, make_response, redirect, render_template, request, url_for


app = Flask(__name__)
app.config["SECRET_KEY"] = "student-expense-tracker-local"
app.config["DATABASE"] = Path(app.instance_path) / "expenses.db"

CATEGORIES = [
    "Food",
    "Transport",
    "Books & Supplies",
    "Housing",
    "Entertainment",
    "Health",
    "Other",
]


@contextmanager
def get_db():
    connection = sqlite3.connect(app.config["DATABASE"])
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init_db():
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    with get_db() as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                description TEXT NOT NULL,
                category TEXT NOT NULL,
                amount REAL NOT NULL CHECK (amount > 0),
                spent_on TEXT NOT NULL
            )
            """
        )
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value REAL NOT NULL
            )
            """
        )
        db.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES ('monthly_budget', 0)"
        )


init_db()


def filtered_expenses(category):
    with get_db() as db:
        if category in CATEGORIES:
            return db.execute(
                "SELECT * FROM expenses WHERE category = ? ORDER BY spent_on DESC, id DESC",
                (category,),
            ).fetchall()
        return db.execute(
            "SELECT * FROM expenses ORDER BY spent_on DESC, id DESC"
        ).fetchall()


@app.get("/")
def index():
    category = request.args.get("category", "")
    expenses = filtered_expenses(category)
    month = date.today().strftime("%Y-%m")
    with get_db() as db:
        spent = db.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE spent_on LIKE ?",
            (month + "-%",),
        ).fetchone()[0]
        budget = db.execute(
            "SELECT value FROM settings WHERE key = 'monthly_budget'"
        ).fetchone()[0]
    return render_template(
        "index.html",
        expenses=expenses,
        categories=CATEGORIES,
        selected_category=category if category in CATEGORIES else "",
        today=date.today().isoformat(),
        monthly_spent=spent,
        monthly_budget=budget,
        remaining=budget - spent,
    )


@app.post("/expenses")
def add_expense():
    description = request.form.get("description", "").strip()
    category = request.form.get("category", "")
    spent_on = request.form.get("spent_on", "")
    try:
        amount = Decimal(request.form.get("amount", "").strip())
        parsed_date = date.fromisoformat(spent_on)
        if amount <= 0 or not amount.is_finite():
            raise ValueError
    except (InvalidOperation, ValueError):
        flash("Enter a valid date and an amount greater than zero.", "error")
        return redirect(url_for("index"))

    if not description or len(description) > 120 or category not in CATEGORIES:
        flash("Add a description (up to 120 characters) and choose a category.", "error")
        return redirect(url_for("index"))

    with get_db() as db:
        db.execute(
            "INSERT INTO expenses (description, category, amount, spent_on) VALUES (?, ?, ?, ?)",
            (description, category, float(amount), parsed_date.isoformat()),
        )
    flash("Expense added.", "success")
    return redirect(url_for("index"))


@app.post("/expenses/<int:expense_id>/delete")
def delete_expense(expense_id):
    with get_db() as db:
        result = db.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
    if result.rowcount:
        flash("Expense deleted.", "success")
    else:
        flash("That expense could not be found.", "error")
    return redirect(url_for("index"))


@app.post("/budget")
def update_budget():
    try:
        budget = Decimal(request.form.get("monthly_budget", "").strip())
        if budget < 0 or not budget.is_finite():
            raise ValueError
    except (InvalidOperation, ValueError):
        flash("Enter a valid monthly budget of zero or more.", "error")
        return redirect(url_for("index"))

    with get_db() as db:
        db.execute(
            "UPDATE settings SET value = ? WHERE key = 'monthly_budget'",
            (float(budget),),
        )
    flash("Monthly budget updated.", "success")
    return redirect(url_for("index"))


@app.get("/export.csv")
def export_csv():
    category = request.args.get("category", "")
    expenses = filtered_expenses(category)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Date", "Description", "Category", "Amount (INR)"])
    for expense in expenses:
        writer.writerow(
            [
                expense["spent_on"],
                expense["description"],
                expense["category"],
                f'{expense["amount"]:.2f}',
            ]
        )
    response = make_response("\ufeff" + output.getvalue())
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    response.headers["Content-Disposition"] = "attachment; filename=student-expenses.csv"
    return response


if __name__ == "__main__":
    app.run(debug=True)