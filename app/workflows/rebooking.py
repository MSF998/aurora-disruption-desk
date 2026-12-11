"""Group rebooking state machine.

The LLM may help *extract* the user's plan ("me and Ananya on the 16:30, Rohan later") into assignments,
but validating the plan, holding seats and deciding whether `rebook` may run happen here, in code.
"""
from __future__ import annotations

from dataclasses import dataclass, field

CHILD_MAX_AGE = 11          # "under 12"  (Conditions of Carriage §11.1)
COMPANION_MIN_AGE = 16


@dataclass
class RebookingDraft:
    stage: str = "options"                     # options | holding | confirm | done | failed
    assignments: dict[str, str] = field(default_factory=dict)   # pax_id -> flight_no
    hold_ids: list[str] = field(default_factory=list)

    def as_state(self) -> dict:
        return {"stage": self.stage, "assignments": dict(self.assignments), "hold_ids": list(self.hold_ids)}


def validate_plan(passengers: list[dict], assignments: dict[str, str],
                  current: dict[str, str] | None = None) -> list[str]:
    """Return problems ([] = ok): every child under 12 shares a flight with a passenger aged 16+ from the booking.

    current: pax_id -> flight_no for where passengers are now; those not in assignments stay there.
    """
    final = {**(current or {}), **assignments}
    ages = {p["pax_id"]: p["age"] for p in passengers}
    problems = []
    for p in passengers:
        flight = final.get(p["pax_id"])
        if p["age"] > CHILD_MAX_AGE or flight is None:
            continue
        if not any(f == flight and ages[other] >= COMPANION_MIN_AGE for other, f in final.items()):
            problems.append(f"{p['name']} (age {p['age']}) would be on {flight} with no passenger aged "
                            f"{COMPANION_MIN_AGE} or over from this booking (Conditions of Carriage §11).")
    return problems


def can_rebook(draft: RebookingDraft, user_confirmed: bool) -> bool:
    return draft.stage == "confirm" and bool(draft.hold_ids) and user_confirmed
