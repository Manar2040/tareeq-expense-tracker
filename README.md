# Tareeq Field Services — Expense Tracker

A small Streamlit app for **Tareeq Field Services** technicians to submit road expenses by chat message (Arabic or English) or receipt photo. Finance (Hala Mansour) can view, filter, review, and export saved expenses to Excel.

## Project Files

- `app.py` — Streamlit UI with two sidebar pages (`Expense Chat` and `Finance View`).
- `models.py` — Pydantic models (`ExpenseMessageInput`, `Expense`, `ExpenseList`) and validators.
- `config.py` — Reads `.env` settings and checks `GEMINI_API_KEY` with `validate_config()`.
- `llm.py` — Gemini Agent calls with retries (`analyze_text()` and `analyze_image()`).
- `database.py` — SQLite storage (`expenses.db`) and Excel export.
- `facts.md` — Company facts, categories, and never-guess rules.
- `.env` / `.env.example` — Environment variable files (never put real keys in code).
- `requirements.txt` — Required Python packages.

## 1. Install

Open a terminal inside `Expense Tracker`.

If you already have the `.venv` folder created for this project:

```powershell
.\.venv\Scripts\Activate.ps1
```

Otherwise, create one and install the packages:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 2. Set the `.env` file

Copy `.env.example` to `.env` (or edit the empty `.env` file already in the folder) and paste your Gemini API key:

```env
GEMINI_API_KEY=your_real_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite

LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
LANGFUSE_BASE_URL=https://cloud.langfuse.com
```

Langfuse keys are optional. The app works without them.

## 3. Run the app

```powershell
streamlit run app.py
```

(Or without activating `.venv` first: `.\.venv\Scripts\streamlit.exe run app.py`.)

## 4. Quick Test

1. **Test with a text message:**
   - Open the **Expense Chat** page.
   - Type a technician name in the sidebar (for example: `Omar`).
   - Send: `دفعت 120 بنزين`
   - Check that the app saves one `fuel` expense for `120.00 EGP` and shows it in the chat.
2. **Test with a receipt photo:**
   - Attach a clear (or blurry) receipt photo using **Attach a receipt photo (optional)**.
   - Click **Analyze Receipt Photo (no text)** (or type a short note and press Enter).
   - If the photo is readable, check the saved amount and category.
   - If the photo is blurry or the amount is unclear, check that the app marks it `needs_review`, never guesses the amount, and asks you to confirm.
3. **Check Finance View:**
   - Switch to **Finance View** in the sidebar.
   - Test the filters (technician, category, status, date), check the totals, and click **Export to Excel**.
