import io
import sqlite3
from pathlib import Path

import pandas as pd

from models import Expense


# -----------------------------------
# 1. Database Configuration
# -----------------------------------

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "expenses.db"

EXPENSE_COLUMNS = [
    "id",
    "technician_id",
    "technician_name",
    "amount",
    "currency",
    "category",
    "expense_date",
    "date_source",
    "proof",
    "status",
    "needs_human_review",
    "notes",
    "created_at",
]


# -----------------------------------
# 2. Create Table
# -----------------------------------

def create_table(db_path: Path = DB_PATH) -> None:
    """Create the expenses table in SQLite if it does not exist."""

    connection = sqlite3.connect(db_path)

    try:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                technician_id TEXT NOT NULL DEFAULT '',
                technician_name TEXT NOT NULL,
                amount REAL,
                currency TEXT NOT NULL DEFAULT 'EGP',
                category TEXT NOT NULL,
                expense_date TEXT,
                date_source TEXT NOT NULL,
                proof TEXT,
                status TEXT NOT NULL DEFAULT 'saved',
                needs_human_review INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )

        # Safe migration for an older expenses.db created before technician_id existed
        columns = [
            row[1]
            for row in connection.execute("PRAGMA table_info(expenses)").fetchall()
        ]
        if "technician_id" not in columns:
            connection.execute(
                "ALTER TABLE expenses ADD COLUMN technician_id TEXT NOT NULL DEFAULT ''"
            )

        connection.commit()
    finally:
        connection.close()


# -----------------------------------
# 3. Save Expenses
# -----------------------------------

def save_expenses(expenses: list[Expense], db_path: Path = DB_PATH) -> int:
    """Save a list of Expense records into SQLite. One row per expense."""

    if not expenses:
        return 0

    create_table(db_path)

    connection = sqlite3.connect(db_path)

    try:
        rows = []

        for expense in expenses:
            rows.append(
                (
                    expense.technician_id,
                    expense.technician_name,
                    expense.amount,
                    expense.currency,
                    expense.category,
                    expense.expense_date,
                    expense.date_source,
                    expense.proof,
                    expense.status,
                    int(expense.needs_human_review),
                    expense.notes,
                    expense.created_at,
                )
            )

        connection.executemany(
            """
            INSERT INTO expenses (
                technician_id,
                technician_name,
                amount,
                currency,
                category,
                expense_date,
                date_source,
                proof,
                status,
                needs_human_review,
                notes,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        connection.commit()
        return len(rows)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


# -----------------------------------
# 4. Read All Expenses
# -----------------------------------

def read_all_expenses(db_path: Path = DB_PATH) -> pd.DataFrame:
    """Read all saved expenses from SQLite as a pandas DataFrame."""

    create_table(db_path)

    connection = sqlite3.connect(db_path)

    try:
        df = pd.read_sql_query(
            "SELECT * FROM expenses ORDER BY id DESC",
            connection,
        )
    finally:
        connection.close()

    if df.empty:
        return pd.DataFrame(columns=EXPENSE_COLUMNS)

    df["needs_human_review"] = df["needs_human_review"].astype(bool)
    return df


# -----------------------------------
# 5. Export to Excel
# -----------------------------------

def export_to_excel(expenses_df: pd.DataFrame) -> bytes:
    """Convert an expenses DataFrame into an Excel file in memory (bytes)."""

    output = io.BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        expenses_df.to_excel(writer, index=False, sheet_name="Expenses")

    return output.getvalue()
