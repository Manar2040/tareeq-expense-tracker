import asyncio
from datetime import date, datetime

import pandas as pd
import streamlit as st

from config import validate_config
from database import (
    create_table,
    export_to_excel,
    read_all_expenses,
    save_expenses,
)
from llm import (
    analyze_image,
    analyze_text,
    load_company_facts,
)
from models import (
    Expense,
    ExpenseMessageInput,
    clean_technician_id,
    create_empty_draft,
)


# -----------------------------------
# 1. Page Setup
# -----------------------------------

st.set_page_config(
    page_title="Tareeq Field Services — Expense Tracker",
    page_icon="🧾",
    layout="wide",
)

# Make sure the SQLite table exists (and has technician_id) when the app starts
try:
    create_table()
except Exception as db_error:
    st.error(f"Could not initialize the SQLite database: {db_error}")


# -----------------------------------
# 2. Helper Functions
# -----------------------------------

def init_session_state() -> None:
    if "draft" not in st.session_state:
        st.session_state.draft = create_empty_draft()

    if "current_user_id" not in st.session_state:
        st.session_state.current_user_id = ""

    if "current_user_name" not in st.session_state:
        st.session_state.current_user_name = ""

    if "uploader_key" not in st.session_state:
        st.session_state.uploader_key = 0


def clear_draft() -> None:
    """Reset the current draft for the next expense."""

    draft = st.session_state.draft
    draft["amount"] = None
    draft["category"] = None
    draft["expense_date"] = None
    draft["date_source"] = None
    draft["currency"] = "EGP"
    draft["proof"] = None
    draft["status"] = "saved"
    draft["needs_human_review"] = False
    draft["notes"] = ""
    st.session_state.draft = create_empty_draft()


APPROVED_CATEGORIES = ("fuel", "parking", "spare_parts", "meals")


def calculate_status(
    amount: float | None,
    category: str | None,
) -> tuple[str, bool]:
    """Calculate status and needs_human_review from amount and category."""

    if amount is None or amount <= 0 or category is None or category == "other":
        return "needs_review", True

    if category in APPROVED_CATEGORIES:
        return "saved", False

    return "needs_review", True


def merge_into_draft(
    draft: dict,
    expense: Expense,
    note_text: str | None,
    photo_name: str | None,
) -> dict:
    """Merge new non-empty fields into the current draft without resetting it."""

    if expense.amount is not None:
        draft["amount"] = expense.amount

    if expense.category is not None:
        draft["category"] = expense.category

    if expense.expense_date:
        draft["expense_date"] = expense.expense_date
        draft["date_source"] = expense.date_source or "from_message"

    if expense.currency and expense.currency.strip():
        draft["currency"] = expense.currency.strip()

    if photo_name:
        draft["proof"] = photo_name
    elif expense.proof:
        draft["proof"] = expense.proof

    status, needs_review = calculate_status(draft.get("amount"), draft.get("category"))
    draft["status"] = status
    draft["needs_human_review"] = needs_review

    note_piece = note_text.strip() if note_text and note_text.strip() else ""
    if not note_piece and photo_name:
        note_piece = f"Receipt photo: {photo_name}"

    if note_piece:
        if draft["notes"]:
            if note_piece not in draft["notes"]:
                draft["notes"] = f"{draft['notes']} | {note_piece}"
        else:
            draft["notes"] = note_piece

    return draft


def get_missing_required_fields(
    draft: dict,
    technician_id: str,
    technician_name: str,
) -> list[str]:
    """Return the list of required fields that are still missing."""

    missing = []

    if not clean_technician_id(technician_id):
        missing.append("technician_id")

    if not technician_name.strip():
        missing.append("technician_name")

    if draft.get("amount") is None:
        missing.append("amount")

    if draft.get("category") is None:
        missing.append("category")

    return missing


def ask_for_next_missing_field(draft: dict, missing_fields: list[str]) -> str:
    """Ask the technician for only ONE missing required field at a time."""

    next_field = missing_fields[0]

    if next_field == "technician_id":
        return "Please enter your Technician ID in the sidebar (for example: T001)."

    if next_field == "technician_name":
        return "Please enter your Technician Name in the sidebar."

    if next_field == "amount":
        if draft.get("category"):
            return f"How much did you pay for `{draft['category']}`?"
        return "How much did you pay?"

    if next_field == "category":
        if draft.get("amount") is not None:
            return (
                f"{draft['amount']:g} {draft.get('currency', 'EGP')} for what? "
                "(fuel, parking, spare_parts, meals, or other)"
            )
        return "What was this expense for? (fuel, parking, spare_parts, meals, or other)"

    return f"Please provide the missing field: {next_field}."


def build_expense_from_draft(
    draft: dict,
    technician_id: str,
    technician_name: str,
) -> Expense:
    """Build a complete Expense object ready to save into SQLite."""

    clean_id = clean_technician_id(technician_id)
    today_text = date.today().isoformat()
    now_text = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    expense_date = draft.get("expense_date")
    date_source = draft.get("date_source")

    if not expense_date:
        expense_date = today_text
        date_source = "today_not_in_message"
    elif date_source not in ("from_message", "today_not_in_message"):
        date_source = "from_message"

    status, needs_review = calculate_status(draft.get("amount"), draft.get("category"))

    notes = draft.get("notes") or (
        f"Receipt photo: {draft['proof']}" if draft.get("proof") else "Expense submitted via chat"
    )

    return Expense(
        technician_id=clean_id,
        technician_name=technician_name.strip(),
        amount=draft["amount"],
        currency=draft.get("currency") or "EGP",
        category=draft["category"],
        expense_date=expense_date,
        date_source=date_source,
        proof=draft.get("proof"),
        status=status,
        needs_human_review=needs_review,
        notes=notes,
        created_at=now_text,
    )


def format_error_message(error: Exception) -> str:
    """Turn technical errors into clear messages for the technician."""

    text = str(error)

    if "401" in text or "API_KEY_INVALID" in text or "Unauthorized" in text:
        return (
            "Authentication failed (401). Your GEMINI_API_KEY looks invalid. "
            "The app did NOT retry this request. Please check your .env file."
        )

    if "400" in text or "INVALID_ARGUMENT" in text:
        return (
            "The request was rejected as invalid (400). "
            "The app did NOT retry this request. "
            f"Details: {text}"
        )

    if any(code in text for code in ("429", "500", "502", "503", "504")) or "timeout" in text.lower():
        return (
            "The AI service had a temporary problem and failed after 3 tries. "
            "Please try sending your message again. "
            f"Details: {text}"
        )

    return (
        "Something went wrong while analyzing your expense. "
        "Please try sending your message again. "
        f"Details: {text}"
    )


def format_saved_expenses_reply(
    expenses: list[Expense],
    follow_up_question: str | None = None,
) -> str:
    """Build a clear summary of what was just saved."""

    lines = [f"Saved **{len(expenses)}** expense record(s). Please check each one:", ""]

    for index, expense in enumerate(expenses, start=1):
        amount_text = (
            f"{expense.amount:.2f} {expense.currency}"
            if expense.amount is not None
            else "Needs confirmation (never guessed)"
        )
        review_text = "Yes" if expense.needs_human_review else "No"

        lines.append(f"**Expense #{index}**")
        lines.append(f"- Technician ID: `{expense.technician_id}`")
        lines.append(f"- Technician Name: {expense.technician_name}")
        lines.append(f"- Amount: {amount_text}")
        lines.append(f"- Category: `{expense.category}`")
        lines.append(f"- Date: {expense.expense_date} (`{expense.date_source}`)")
        lines.append(f"- Proof: {expense.proof or 'None'}")
        lines.append(f"- Status: `{expense.status}`")
        lines.append(f"- Needs Human Review: {review_text}")
        lines.append(f"- Notes: {expense.notes}")
        lines.append("")

    if follow_up_question:
        lines.append(follow_up_question)
    else:
        lines.append("Saved. Do you have another expense?")

    return "\n".join(lines)


def handle_submission(
    technician_id: str,
    technician_name: str,
    message_text: str | None,
    uploaded_file,
) -> None:
    """Send only the latest message + current draft + facts.md to llm.py."""

    clean_id = clean_technician_id(technician_id)
    clean_name = technician_name.strip()
    clean_text = message_text.strip() if message_text and message_text.strip() else None

    if not clean_id:
        st.warning("Please enter your Technician ID in the sidebar before sending (for example: T001).")
        return

    if not clean_name:
        st.warning("Please enter your Technician Name in the sidebar before sending.")
        return

    if not clean_text and uploaded_file is None:
        st.warning("Please type a message or attach a receipt photo.")
        return

    draft = st.session_state.draft
    photo_name = uploaded_file.name if uploaded_file is not None else None

    try:
        validate_config()
        company_facts = load_company_facts()

        expense_input = ExpenseMessageInput(
            technician_id=clean_id,
            technician_name=clean_name,
            message_text=clean_text,
            photo_name=photo_name,
        )

        with st.spinner("Analyzing your expense..."):
            if uploaded_file is not None:
                image_bytes = uploaded_file.getvalue()
                media_type = uploaded_file.type or "image/jpeg"
                expense_list = asyncio.run(
                    analyze_image(
                        expense_input=expense_input,
                        image_bytes=image_bytes,
                        media_type=media_type,
                        company_facts=company_facts,
                        draft=draft,
                        fill_missing_date=False,
                    )
                )
            else:
                expense_list = asyncio.run(
                    analyze_text(
                        expense_input=expense_input,
                        company_facts=company_facts,
                        draft=draft,
                        fill_missing_date=False,
                    )
                )

    except FileNotFoundError as error:
        st.error(f"Company facts file error: {error}")
        return

    except ValueError as error:
        st.error(f"Configuration or Validation Error: {error}")
        return

    except Exception as error:
        st.error(format_error_message(error))
        return

    # Case 1: Multiple expenses in one message
    if len(expense_list.expenses) > 1:
        complete_to_save = []
        incomplete_items = []
        today_text = date.today().isoformat()
        now_text = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        for item in expense_list.expenses:
            if item.amount is not None and item.category is not None:
                item.technician_id = clean_id
                item.technician_name = clean_name
                item.created_at = now_text
                if not item.expense_date:
                    item.expense_date = today_text
                    item.date_source = "today_not_in_message"
                item.status, item.needs_human_review = calculate_status(
                    item.amount,
                    item.category,
                )
                complete_to_save.append(item)
            else:
                incomplete_items.append(item)

        if incomplete_items:
            merge_into_draft(draft, incomplete_items[0], clean_text, photo_name)

        if complete_to_save:
            try:
                save_expenses(complete_to_save)
            except Exception as save_error:
                st.error(
                    "Your message was analyzed, **but saving to the database FAILED**. "
                    "Nothing was saved. Please tell Hala Mansour or try again.\n\n"
                    f"Error details: {save_error}"
                )
                return

            follow_up = None
            if incomplete_items:
                missing = get_missing_required_fields(draft, clean_id, clean_name)
                if missing:
                    follow_up = ask_for_next_missing_field(draft, missing)
            else:
                # All expenses saved — clear the draft completely
                clear_draft()

            reply_text = format_saved_expenses_reply(complete_to_save, follow_up)
            has_review = any(
                item.status == "needs_review" or item.needs_human_review
                for item in complete_to_save
            ) or bool(follow_up)

            if uploaded_file is not None:
                st.session_state.uploader_key += 1

            if has_review:
                st.warning(reply_text)
            else:
                st.success(reply_text)
            return

    # Case 2: Single expense (normal slot-filling flow)
    if len(expense_list.expenses) == 1:
        merge_into_draft(draft, expense_list.expenses[0], clean_text, photo_name)
    elif photo_name:
        draft["proof"] = photo_name
        if not draft["notes"]:
            draft["notes"] = f"Receipt photo: {photo_name}"

    missing_fields = get_missing_required_fields(draft, clean_id, clean_name)

    # If any required field is missing, DO NOT save — ask for one field at a time
    if missing_fields:
        question_text = ask_for_next_missing_field(draft, missing_fields)
        if uploaded_file is not None:
            st.session_state.uploader_key += 1
        st.warning(question_text)
        return

    # All required fields are filled — build and save the expense to SQLite
    complete_expense = build_expense_from_draft(draft, clean_id, clean_name)

    try:
        save_expenses([complete_expense])
    except Exception as save_error:
        st.error(
            "Your expense is complete, **but saving to the database FAILED**. "
            "Nothing was saved. Your draft is still kept. Please tell Hala Mansour or try again.\n\n"
            f"Error details: {save_error}"
        )
        return

    # Saved successfully — clear draft so the chat is fresh and empty for the next expense
    clear_draft()

    if uploaded_file is not None:
        st.session_state.uploader_key += 1

    reply_text = format_saved_expenses_reply([complete_expense])
    has_review = (
        complete_expense.status == "needs_review"
        or complete_expense.needs_human_review
    )

    if has_review:
        st.warning(reply_text)
    else:
        st.success(reply_text)


# -----------------------------------
# 3. Page 1: Expense Chat
# -----------------------------------

def show_chat_page(technician_id: str, technician_name: str) -> None:
    st.title("Tareeq Field Services — Expense Chat")
    st.caption(
        "Send a message (Arabic or English) or attach a receipt photo. "
        "No old chat history is kept — each expense starts fresh after saving."
    )

    clean_id = clean_technician_id(technician_id)

    if clean_id:
        st.caption(f"Active Technician: **`{clean_id}`** ({technician_name or 'Enter name in sidebar'})")
    else:
        st.info("Enter your **Technician ID** (for example `T001`) and **Technician Name** in the sidebar to start.")

    uploaded_file = st.file_uploader(
        "Attach a receipt photo (optional)",
        type=["png", "jpg", "jpeg", "webp"],
        key=f"receipt_uploader_{st.session_state.uploader_key}",
    )

    if uploaded_file is not None:
        st.image(uploaded_file, caption=f"Attached: {uploaded_file.name}", width=250)
        if st.button("Analyze Receipt Photo (no text)"):
            handle_submission(
                technician_id=technician_id,
                technician_name=technician_name,
                message_text=None,
                uploaded_file=uploaded_file,
            )

    # Show current draft ONLY while an expense is still in progress
    draft = st.session_state.draft
    has_draft_data = any(
        [
            draft.get("amount") is not None,
            draft.get("category") is not None,
            draft.get("expense_date") is not None,
            draft.get("proof") is not None,
        ]
    )
    if has_draft_data:
        st.info(
            "Current draft (not saved yet): "
            f"amount={draft.get('amount')}, "
            f"category={draft.get('category')}, "
            f"date={draft.get('expense_date')}, "
            f"proof={draft.get('proof')}"
        )

    message_text = st.chat_input(
        "Write your expense message here (e.g. I paid 50 or دفعت 120 بنزين)..."
    )

    if message_text:
        handle_submission(
            technician_id=technician_id,
            technician_name=technician_name,
            message_text=message_text,
            uploaded_file=uploaded_file,
        )


# -----------------------------------
# 4. Page 2: Finance View
# -----------------------------------

def show_finance_view_page() -> None:
    st.title("Tareeq Field Services — Finance View")
    st.caption("All expenses from all technicians saved in SQLite.")

    try:
        df = read_all_expenses()
    except Exception as error:
        st.error(f"Could not read expenses from the database: {error}")
        return

    if df.empty:
        st.info("No expenses have been saved yet.")
        return

    # Filters
    st.subheader("Filters")
    col1, col2, col3, col4, col5 = st.columns(5)

    tech_ids = ["All"] + sorted(
        [tid for tid in df["technician_id"].dropna().unique().tolist() if str(tid).strip()]
    )
    technicians = ["All"] + sorted(df["technician_name"].dropna().unique().tolist())
    categories = ["All"] + sorted(df["category"].dropna().unique().tolist())
    statuses = ["All", "saved", "needs_review"]

    with col1:
        selected_tech_id = st.selectbox("Technician ID", tech_ids)

    with col2:
        selected_technician = st.selectbox("Technician Name", technicians)

    with col3:
        selected_category = st.selectbox("Category", categories)

    with col4:
        selected_status = st.selectbox("Status", statuses)

    with col5:
        use_date_filter = st.checkbox("Filter by date", value=False)
        selected_dates = None
        if use_date_filter:
            selected_dates = st.date_input(
                "Date range",
                value=(date.today(), date.today()),
            )

    filtered_df = df.copy()

    if selected_tech_id != "All":
        filtered_df = filtered_df[filtered_df["technician_id"] == selected_tech_id]

    if selected_technician != "All":
        filtered_df = filtered_df[filtered_df["technician_name"] == selected_technician]

    if selected_category != "All":
        filtered_df = filtered_df[filtered_df["category"] == selected_category]

    if selected_status != "All":
        filtered_df = filtered_df[filtered_df["status"] == selected_status]

    if use_date_filter and selected_dates:
        parsed_dates = pd.to_datetime(filtered_df["expense_date"], errors="coerce").dt.date

        if isinstance(selected_dates, tuple) and len(selected_dates) == 2:
            start_date, end_date = selected_dates
            filtered_df = filtered_df[
                parsed_dates.notna()
                & (parsed_dates >= start_date)
                & (parsed_dates <= end_date)
            ]
        elif isinstance(selected_dates, date):
            filtered_df = filtered_df[parsed_dates == selected_dates]

    # Totals
    saved_df = filtered_df[
        (filtered_df["status"] == "saved") & (filtered_df["amount"].notna())
    ]

    needs_review_count = int(
        (
            (filtered_df["status"] == "needs_review")
            | (filtered_df["needs_human_review"] == True)  # noqa: E712
        ).sum()
    )

    st.subheader("Totals")
    metric1, metric2, metric3 = st.columns(3)

    with metric1:
        currencies = sorted(saved_df["currency"].dropna().unique().tolist())
        if len(currencies) <= 1:
            currency_label = currencies[0] if currencies else "EGP"
            total_saved = float(saved_df["amount"].sum()) if not saved_df.empty else 0.0
            st.metric("Total Saved Amount", f"{total_saved:,.2f} {currency_label}")
        else:
            parts = []
            for curr in currencies:
                curr_total = float(saved_df.loc[saved_df["currency"] == curr, "amount"].sum())
                parts.append(f"{curr_total:,.2f} {curr}")
            st.metric("Total Saved Amount", " | ".join(parts))

    with metric2:
        st.metric("Expenses Needing Review", needs_review_count)

    with metric3:
        st.metric("Total Records Shown", len(filtered_df))

    # Table view (shows both Technician ID and Technician Name)
    st.subheader("Saved Expenses")
    display_columns = [
        "technician_id",
        "technician_name",
        "category",
        "expense_date",
        "amount",
        "currency",
        "status",
        "needs_human_review",
        "date_source",
        "proof",
        "notes",
        "created_at",
    ]
    st.dataframe(filtered_df[display_columns], width="stretch", hide_index=True)

    # Export to Excel button
    try:
        excel_bytes = export_to_excel(filtered_df[display_columns])
        st.download_button(
            label="Export to Excel",
            data=excel_bytes,
            file_name=f"tareeq_expenses_{date.today().isoformat()}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    except Exception as export_error:
        st.error(f"Could not create Excel file: {export_error}")


# -----------------------------------
# 5. Main App Entry Point
# -----------------------------------

def main() -> None:
    init_session_state()

    st.sidebar.title("Tareeq Expense Tracker")
    page = st.sidebar.radio(
        "Go to",
        ["Expense Chat", "Finance View"],
    )

    st.sidebar.divider()
    raw_id = st.sidebar.text_input(
        "Technician ID (required)",
        value=st.session_state.current_user_id,
        placeholder="e.g. T001",
    )
    raw_name = st.sidebar.text_input(
        "Technician Name (required)",
        value=st.session_state.current_user_name,
        placeholder="e.g. Manar or منار",
    )

    clean_id = clean_technician_id(raw_id)

    # When Technician ID changes, clear the current draft (never touch SQLite)
    if clean_id != st.session_state.current_user_id:
        clear_draft()
        st.session_state.uploader_key += 1
        st.session_state.current_user_id = clean_id

    st.session_state.current_user_name = raw_name.strip()

    if page == "Expense Chat":
        show_chat_page(
            technician_id=clean_id,
            technician_name=st.session_state.current_user_name,
        )
    else:
        show_finance_view_page()


if __name__ == "__main__":
    main()
