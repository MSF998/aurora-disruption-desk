"""Facts derived from bookings and live flight records. No I/O."""
from __future__ import annotations

import datetime as dt

DISRUPTION_DELAY_MIN = 180  # Conditions of Carriage §9.1 / §9.4 (departure delay)


def _ts(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def departure_delay_minutes(flight: dict) -> int:
    new = flight.get("actual_departure") or flight.get("estimated_departure")
    if not new:
        return 0
    return int((_ts(new) - _ts(flight["scheduled_departure"])).total_seconds() // 60)


def is_disrupted(flight: dict) -> bool:
    return flight.get("status") == "cancelled" or departure_delay_minutes(flight) >= DISRUPTION_DELAY_MIN


def current_segments(booking: dict) -> dict[str, dict]:
    """pax_id -> the latest segment that passenger is on."""
    return {pax: seg for seg in booking["segments"] for pax in seg["pax_ids"]}


def disrupted_segments(booking: dict) -> dict[str, tuple[dict, dict | None]]:
    """pax_id -> (original segment, segment they were rerouted onto or None)."""
    out: dict[str, tuple[dict, dict | None]] = {}
    for pax, latest in current_segments(booking).items():
        source = latest.get("rebooked_from")
        original = next((s for s in booking["segments"] if s["flight_no"] == source and pax in s["pax_ids"]), None)
        out[pax] = (original, latest) if original else (latest, None)
    return out
