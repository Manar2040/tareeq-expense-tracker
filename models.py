from typing import Literal

from pydantic import BaseModel, Field, field_validator


# -----------------------------------
# 0. Helper Functions
# -----------------------------------

def clean_technician_id(value: str) -> str:
    """Remove extra spaces and convert Technician ID to uppercase."""
    return value.strip().upper()


def create_empty_draft() -> dict:
    """Create a fresh empty draft expense for a technician."""
    return {
        "amount": None,
        "category": None,
        "expense_date": None,
        "date_source": None,
        "currency": "EGP",
        "proof": None,
        "status": "saved",
        "needs_human_review": False,
        "notes": "",
    }


# -----------------------------------
# 1. Input Model
# -----------------------------------

class ExpenseMessageInput(BaseModel):
    technician_id: str = Field(
        description="Unique uppercase Technician ID (for example: T001)"
    )

    technician_name: str = Field(
        description="Display name of the technician who sent the expense message"
    )

    message_text: str | None = Field(
        default=None,
        description="Original chat message written by the technician, if provided"
    )

    photo_name: str | None = Field(
        default=None,
        description="File name of the attached receipt photo, if provided"
    )

    @field_validator("technician_id")
    @classmethod
    def check_technician_id(cls, value: str) -> str:
        cleaned = clean_technician_id(value)
        if not cleaned:
            raise ValueError("Technician ID cannot be empty")

        return cleaned

    @field_validator("technician_name")
    @classmethod
    def check_not_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("This field cannot be empty")

        return value.strip()


# -----------------------------------
# 2. Single Expense Model
# -----------------------------------

class Expense(BaseModel):
    technician_id: str = Field(
        description="Unique uppercase Technician ID (for example: T001)"
    )

    technician_name: str = Field(
        description="Display name of the technician who paid for the expense"
    )

    amount: float | None = Field(
        default=None,
        description=(
            "Expense amount as a number greater than 0. "
            "Use None if the amount is blurry, missing, or not sure. "
            "Never guess an amount."
        )
    )

    currency: str = Field(
        default="EGP",
        description="Currency code of the expense, default is EGP"
    )

    category: Literal[
        "fuel",
        "parking",
        "spare_parts",
        "meals",
        "other"
    ] | None = Field(
        default=None,
        description=(
            "Expense category. Must be one of: fuel, parking, spare_parts, "
            "meals, or other. Use None if the category has not been mentioned yet "
            "or if you are not sure. Never guess."
        )
    )

    expense_date: str | None = Field(
        default=None,
        description="Date of the expense in YYYY-MM-DD format if clearly stated, otherwise None"
    )

    date_source: Literal[
        "from_message",
        "today_not_in_message"
    ] | None = Field(
        default=None,
        description=(
            "Use 'from_message' if the date appeared in the message or receipt. "
            "Use 'today_not_in_message' if no date was mentioned."
        )
    )

    proof: str | None = Field(
        default=None,
        description="File name of the receipt photo if one was attached, otherwise None"
    )

    status: Literal[
        "saved",
        "needs_review"
    ] = Field(
        default="saved",
        description=(
            "Use 'needs_review' if the amount is unsure/missing, the photo is blurry, "
            "the category is unsure, or the category is 'other'. Otherwise use 'saved'."
        )
    )

    needs_human_review: bool = Field(
        default=False,
        description=(
            "True if a finance manager must review this expense "
            "(for example: unsure amount, blurry receipt, unsure category, or category is 'other')."
        )
    )

    notes: str = Field(
        description="The original message text written by the technician, or a short photo note if no text was sent"
    )

    created_at: str = Field(
        default="",
        description="Timestamp when the app saved this expense, filled automatically by the app"
    )

    @field_validator("technician_id")
    @classmethod
    def check_technician_id(cls, value: str) -> str:
        cleaned = clean_technician_id(value)
        if not cleaned:
            raise ValueError("Technician ID cannot be empty")

        return cleaned

    @field_validator("technician_name", "currency", "notes")
    @classmethod
    def check_not_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("This field cannot be empty")

        return value.strip()

    @field_validator("amount")
    @classmethod
    def check_amount_positive(cls, value: float | None) -> float | None:
        if value is not None and value <= 0:
            raise ValueError("Amount must be greater than 0")

        return value


# -----------------------------------
# 3. Expense List Output Model
# -----------------------------------

class ExpenseList(BaseModel):
    expenses: list[Expense] = Field(
        description="List of all expenses found in the message or receipt photo (one item per expense)"
    )

    missing_info_questions: list[str] = Field(
        default_factory=list,
        description=(
            "Clear questions to ask the technician right away when an amount, "
            "category, or detail is missing, blurry, or not sure. Ask only one question at a time."
        )
    )
