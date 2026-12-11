"""Deterministic compensation per the Aurora Air Disruption Compensation Policy. Unit tested in tests/.

Constants are typed in from the policy and cited, so they can be reviewed against the PDF.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from app.contract import traced_tool


@dataclass(frozen=True)
class Band:
    code: str
    km_max: float | None
    eur: int
    reduce_if_arrival_delay_le_h: float


# Aurora_Compensation_Policy_2026.pdf p.2
BANDS: list[Band] = [Band("A", 1500, 250, 2), Band("B", 3500, 400, 3), Band("C", None, 600, 4)]
NOTICE_DAYS = 14
DELAY_PAYABLE_MIN = 180
BAND_C_HALF_BELOW_MIN = 240
# Aurora_Compensation_Policy_2026.pdf p.4
EXTRAORDINARY: set[str] = {"WX", "ATC", "SEC", "BIRD", "MED"}


@traced_tool("calculate_compensation")
def calculate_compensation(great_circle_km: float, disruption: str, cause_code: str | None,
                           arrival_delay_min: int | None, rerouted: bool, notice_days: float | None = None,
                           passengers: int = 1) -> dict:
    """disruption: "cancellation" | "delay". arrival_delay_min is measured against the ORIGINAL scheduled arrival.

    arrival_delay_min is None while the passenger has no arrival time yet; the amount is then provisional.
    A missing notice_days counts as short notice.
    """
    if disruption not in ("cancellation", "delay"):
        raise ValueError(f"unknown disruption {disruption!r}")
    band = next(b for b in BANDS if b.km_max is None or great_circle_km <= b.km_max)
    threshold = int(band.reduce_if_arrival_delay_le_h * 60)

    def result(amount: int | None, reason: str, refs: list[str], reduction: int = 0, provisional: bool = False) -> dict:
        return {"band": band.code, "base_eur": band.eur, "reduction_pct": reduction, "eur_per_passenger": amount,
                "eur_total": None if amount is None else amount * passengers,
                "eligible": None if amount is None else amount > 0, "provisional": provisional,
                "reason": reason, "policy_refs": refs}

    if disruption == "delay" and arrival_delay_min is not None and arrival_delay_min < DELAY_PAYABLE_MIN:
        return result(0, "arrival delay is under 3 hours", ["p.2", "p.3"])
    if not cause_code:
        return result(None, "the cause of the disruption has not been published yet", ["p.4"], provisional=True)
    if cause_code in EXTRAORDINARY:
        return result(0, f"cause {cause_code} is an extraordinary circumstance", ["p.4"])

    if disruption == "cancellation":
        if notice_days is not None and notice_days >= NOTICE_DAYS:
            return result(0, "the cancellation was announced 14 days or more before departure", ["p.2"])
        if rerouted and arrival_delay_min is not None and arrival_delay_min <= threshold:
            return result(band.eur // 2, f"rerouted and arriving within {threshold} minutes of the original time",
                          ["p.2", "p.3"], reduction=50)
        return result(band.eur, "cancellation at short notice", ["p.2"],
                      provisional=not rerouted or arrival_delay_min is None)

    if arrival_delay_min is None:
        return result(None, "the arrival time is not known yet", ["p.2", "p.3"], provisional=True)
    if arrival_delay_min < DELAY_PAYABLE_MIN:
        return result(0, "arrival delay is under 3 hours", ["p.2", "p.3"])
    if band.code == "C" and arrival_delay_min < BAND_C_HALF_BELOW_MIN:
        return result(band.eur // 2, "band C delay of 3 to under 4 hours", ["p.2", "p.3"], reduction=50)
    if rerouted and arrival_delay_min <= threshold:
        return result(band.eur // 2, f"rerouted and arriving within {threshold} minutes of the original time",
                      ["p.2", "p.3"], reduction=50)
    return result(band.eur, "arrival delay of 3 hours or more", ["p.2", "p.3"])


def arrival_delay_minutes(original_scheduled_arrival: str, actual_or_new_arrival: str) -> int:
    """ISO timestamps with offsets -> whole minutes."""
    def parse(s: str) -> dt.datetime:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))

    return int((parse(actual_or_new_arrival) - parse(original_scheduled_arrival)).total_seconds() // 60)
