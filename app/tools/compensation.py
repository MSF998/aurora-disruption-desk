"""Deterministic compensation per the Aurora Air Disruption Compensation Policy. Unit-test this module thoroughly (evals/)."""
from __future__ import annotations

from dataclasses import dataclass

from app.contract import traced_tool


@dataclass(frozen=True)
class Band:
    code: str
    km_max: float | None
    eur: int
    reduce_if_arrival_delay_le_h: float


# TODO: type in from the policy p.2 (cite it), or parse once and review. Defend the choice.
BANDS: list[Band] = []
EXTRAORDINARY: set[str] = set()   # cause codes from p.4


@traced_tool("calculate_compensation")
def calculate_compensation(great_circle_km: float, disruption: str, cause_code: str, arrival_delay_min: int,
                           rerouted: bool, notice_days: float | None = None, passengers: int = 1) -> dict:
    """disruption: "cancellation" | "delay". arrival_delay_min is measured against the ORIGINAL scheduled arrival
    (compute it from API timestamps in code, not in the LLM).
    Return e.g. {"band": "B", "base_eur": 400, "reduction_pct": 50, "eur_per_passenger": 200, "eur_total": 200,
                 "eligible": True, "reason": "...", "policy_refs": ["p.2", "p.3"]}. TODO."""
    raise NotImplementedError


def arrival_delay_minutes(original_scheduled_arrival: str, actual_or_new_arrival: str) -> int:
    """ISO timestamps with offsets → whole minutes. TODO."""
    raise NotImplementedError
