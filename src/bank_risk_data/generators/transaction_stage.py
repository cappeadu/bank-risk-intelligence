"""Run transaction and monitoring-rule generation in dependency order."""

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from bank_risk_data.config import GenerationConfig
from bank_risk_data.generators.transactions import (
    generate_monitoring_rules,
    generate_transactions,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TransactionMonitoringStageResult:
    """The two datasets produced by the transaction-generation stage."""

    transactions: pd.DataFrame
    monitoring_rules: pd.DataFrame


def generate_transaction_monitoring(
    customers: pd.DataFrame,
    config: GenerationConfig,
    rng: np.random.Generator,
) -> TransactionMonitoringStageResult:
    """Generate transactions first, then the deterministic rule catalogue."""
    transactions = generate_transactions(customers, config, rng)
    monitoring_rules = generate_monitoring_rules(config)
    logger.info(
        "Generated %s transactions and %s monitoring rules",
        len(transactions),
        len(monitoring_rules),
    )
    return TransactionMonitoringStageResult(
        transactions=transactions,
        monitoring_rules=monitoring_rules,
    )
