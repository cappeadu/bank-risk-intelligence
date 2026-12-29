"""Run the repayment, monthly snapshot, and loan-performance stage."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from bank_risk_data.config import GenerationConfig
from bank_risk_data.generators.loan_performance import derive_loan_performance
from bank_risk_data.generators.repayments import (
    RepaymentSimulation,
    simulate_repayment_history,
)
from bank_risk_data.generators.snapshots import generate_loan_monthly_snapshots


@dataclass(frozen=True)
class LoanHistoryStageResult:
    """The three core datasets produced or completed by this stage."""

    loans: pd.DataFrame
    repayments: pd.DataFrame
    loan_monthly_snapshots: pd.DataFrame


def generate_loan_history(
    loans: pd.DataFrame,
    customers: pd.DataFrame,
    config: GenerationConfig,
    rng: np.random.Generator,
) -> LoanHistoryStageResult:
    """Generate repayments, snapshots, then derived loan performance fields."""
    simulation: RepaymentSimulation = simulate_repayment_history(
        loans, customers, config, rng
    )
    snapshots = generate_loan_monthly_snapshots(loans, simulation, config)
    completed_loans = derive_loan_performance(
        loans, simulation.repayments, snapshots, config
    )
    return LoanHistoryStageResult(
        loans=completed_loans,
        repayments=simulation.repayments,
        loan_monthly_snapshots=snapshots,
    )
