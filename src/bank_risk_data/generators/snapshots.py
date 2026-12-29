"""Build month-end loan snapshots from repayment events and allocations."""

import calendar
from datetime import date, datetime, time

import pandas as pd

from bank_risk_data.config import GenerationConfig
from bank_risk_data.generators.repayments import (
    ALLOCATION_COLUMNS,
    INSTALLMENT_COLUMNS,
    RepaymentSimulation,
)

SNAPSHOT_COLUMNS = [
    "snapshot_id",
    "loan_id",
    "snapshot_date",
    "opening_balance",
    "closing_balance",
    "scheduled_payment",
    "actual_payment",
    "days_past_due",
    "arrears_amount",
    "repayment_status",
    "default_flag",
    "loan_status",
    "created_at",
]


def _month_end(value: date) -> date:
    return date(value.year, value.month, calendar.monthrange(value.year, value.month)[1])


def _month_ends(start: date, end: date) -> list[date]:
    current = _month_end(start)
    dates: list[date] = []
    while current <= end:
        dates.append(current)
        if current.month == 12:
            current = date(current.year + 1, 1, 31)
        else:
            next_month = current.month + 1
            current = date(
                current.year,
                next_month,
                calendar.monthrange(current.year, next_month)[1],
            )
    return dates


def generate_loan_monthly_snapshots(
    loans: pd.DataFrame,
    repayment_simulation: RepaymentSimulation,
    config: GenerationConfig,
) -> pd.DataFrame:
    """Create snapshots from each loan's origination month through the cutoff.

    Snapshots are retained before the formal reporting window so default dates
    can be derived from complete available loan history. A loan's settlement
    month is included; snapshots stop after that month.
    """
    required = {"loan_id", "loan_amount", "origination_date"}
    missing = required - set(loans.columns)
    if missing:
        raise ValueError(f"loans is missing required columns: {sorted(missing)}")
    if loans["loan_id"].isna().any() or loans["loan_id"].duplicated().any():
        raise ValueError("loan_id values must be present and unique")

    installment_rows = repayment_simulation.installments
    event_rows = repayment_simulation.payment_events
    allocation_rows = repayment_simulation.allocations
    installments_by_loan = {
        loan_id: rows.copy()
        for loan_id, rows in installment_rows.groupby("loan_id", sort=False)
    }
    events_by_loan = {
        loan_id: rows.copy()
        for loan_id, rows in event_rows.groupby("loan_id", sort=False)
    }
    allocations_by_repayment: dict[str, list[dict[str, object]]] = {}
    for allocation in allocation_rows.to_dict("records"):
        allocations_by_repayment.setdefault(str(allocation["repayment_id"]), []).append(
            allocation
        )
    snapshot_rows: list[dict[str, object]] = []
    snapshot_counter = 0
    cutoff = config.dates.reporting_end

    for loan in loans.itertuples(index=False):
        origination = pd.to_datetime(loan.origination_date).date()
        if origination > cutoff:
            raise ValueError(f"loan {loan.loan_id} originates after the reporting cutoff")
        loan_installments = installments_by_loan.get(
            loan.loan_id, pd.DataFrame(columns=INSTALLMENT_COLUMNS)
        )
        loan_events = events_by_loan.get(
            loan.loan_id, pd.DataFrame(columns=event_rows.columns)
        )
        installment_records = loan_installments.to_dict("records")
        installment_by_id = {
            str(installment["repayment_id"]): installment
            for installment in installment_records
        }

        installments_by_month: dict[date, list[dict[str, object]]] = {}
        for installment in installment_records:
            due_date = installment["scheduled_due_date"]
            month_key = date(due_date.year, due_date.month, 1)
            installments_by_month.setdefault(month_key, []).append(installment)
        events_by_month: dict[date, float] = {}
        for event in loan_events.to_dict("records"):
            payment_date = event["payment_date"]
            month_key = date(payment_date.year, payment_date.month, 1)
            events_by_month[month_key] = events_by_month.get(month_key, 0.0) + float(
                event["amount"]
            )
        allocations_by_month: dict[date, list[dict[str, object]]] = {}
        for installment_id in loan_installments["repayment_id"]:
            for allocation in allocations_by_repayment.get(installment_id, []):
                payment_date = allocation["payment_date"]
                month_key = date(payment_date.year, payment_date.month, 1)
                allocations_by_month.setdefault(month_key, []).append(allocation)

        opening_balance = round(float(loan.loan_amount), 2)
        default_reached = False
        due_order: list[str] = []
        remaining_by_repayment: dict[str, float] = {}
        paid_by_repayment: dict[str, float] = {}
        for snapshot_date in _month_ends(origination, cutoff):
            month_start = date(snapshot_date.year, snapshot_date.month, 1)
            monthly_installments = installments_by_month.get(month_start, [])
            scheduled_payment = 0.0
            for installment in monthly_installments:
                repayment_id = str(installment["repayment_id"])
                scheduled_amount = float(installment["scheduled_amount"])
                due_order.append(repayment_id)
                remaining_by_repayment[repayment_id] = scheduled_amount
                paid_by_repayment[repayment_id] = 0.0
                scheduled_payment += scheduled_amount

            monthly_allocations = allocations_by_month.get(month_start, [])
            principal_paid = 0.0
            for allocation in monthly_allocations:
                repayment_id = str(allocation["repayment_id"])
                applied_amount = float(allocation["amount_applied"])
                outstanding_due = remaining_by_repayment.get(repayment_id, 0.0)
                paid_to_due = min(outstanding_due, applied_amount)
                remaining_by_repayment[repayment_id] = max(
                    0.0, outstanding_due - paid_to_due
                )
                paid_by_repayment[repayment_id] = (
                    paid_by_repayment.get(repayment_id, 0.0) + applied_amount
                )
                principal_paid += float(allocation["principal_applied"])

            actual_payment = events_by_month.get(month_start, 0.0)
            scheduled_payment = round(scheduled_payment, 2)
            actual_payment = round(actual_payment, 2)
            principal_paid = round(principal_paid, 2)
            closing_balance = max(0.0, round(opening_balance - principal_paid, 2))

            arrears = 0.0
            oldest_unpaid_due: date | None = None
            partially_paid_due_exists = False
            for repayment_id in due_order:
                remaining = remaining_by_repayment[repayment_id]
                if remaining > 0.005:
                    installment = installment_by_id[repayment_id]
                    due_date = installment["scheduled_due_date"]
                    arrears += remaining
                    if oldest_unpaid_due is None:
                        oldest_unpaid_due = due_date
                    if paid_by_repayment[repayment_id] > 0.005:
                        partially_paid_due_exists = True
            arrears = round(arrears, 2)
            days_past_due = (
                max(0, (snapshot_date - oldest_unpaid_due).days)
                if oldest_unpaid_due is not None
                else 0
            )
            default_reached = default_reached or days_past_due >= 90

            if arrears <= 0.005 and closing_balance <= 0.005:
                closing_balance = 0.0
                loan_status = "Settled"
            elif days_past_due >= 90:
                loan_status = "Defaulted"
            else:
                loan_status = "Active"

            if arrears <= 0.005:
                repayment_status = "Current"
            elif partially_paid_due_exists:
                repayment_status = "Partially paid"
            elif days_past_due < 30:
                repayment_status = "Late"
            else:
                repayment_status = "Unpaid"

            snapshot_counter += 1
            snapshot_rows.append(
                {
                    "snapshot_id": f"SNP{snapshot_counter:06d}",
                    "loan_id": loan.loan_id,
                    "snapshot_date": snapshot_date,
                    "opening_balance": round(opening_balance, 2),
                    "closing_balance": closing_balance,
                    "scheduled_payment": scheduled_payment,
                    "actual_payment": actual_payment,
                    "days_past_due": days_past_due,
                    "arrears_amount": arrears,
                    "repayment_status": repayment_status,
                    "default_flag": bool(default_reached),
                    "loan_status": loan_status,
                    "created_at": datetime.combine(snapshot_date, time(hour=23, minute=59)),
                }
            )
            if loan_status == "Settled":
                break
            opening_balance = closing_balance

    snapshots = pd.DataFrame(snapshot_rows, columns=SNAPSHOT_COLUMNS)
    if snapshots["snapshot_id"].duplicated().any():
        raise RuntimeError("snapshot_id generation produced duplicate identifiers")
    if snapshots.duplicated(["loan_id", "snapshot_date"]).any():
        raise RuntimeError("more than one snapshot was generated for a loan and month-end")
    return snapshots
