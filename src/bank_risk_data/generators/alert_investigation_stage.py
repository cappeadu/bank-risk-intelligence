"""Run transaction rule evaluation followed by alert-linked investigations."""

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from bank_risk_data.config import GenerationConfig
from bank_risk_data.generators.alerts import evaluate_monitoring_rules
from bank_risk_data.generators.investigations import generate_investigations

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AlertInvestigationStageResult:
    """The two datasets created after transaction and rule generation."""

    alerts: pd.DataFrame
    investigations: pd.DataFrame


def generate_alerts_and_investigations(
    transactions: pd.DataFrame,
    monitoring_rules: pd.DataFrame,
    customers: pd.DataFrame,
    config: GenerationConfig,
    rng: np.random.Generator,
) -> AlertInvestigationStageResult:
    """Evaluate rules, then select and generate the associated case records."""
    alerts = evaluate_monitoring_rules(transactions, monitoring_rules, customers, config)
    investigations = generate_investigations(alerts, transactions, config, rng)
    logger.info(
        "Generated %s rule-matched alerts and %s investigations (%s closed, %s open/in progress)",
        len(alerts),
        len(investigations),
        investigations["investigation_status"].eq("Closed").sum(),
        investigations["investigation_status"].ne("Closed").sum(),
    )
    return AlertInvestigationStageResult(alerts=alerts, investigations=investigations)
