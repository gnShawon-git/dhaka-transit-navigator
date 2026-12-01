"""Dynamic Dhaka bus fare calculation engine grounded in BRTA Sept 2026 rules."""

from __future__ import annotations

import math
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

BRTA_RATE_PER_KM = 2.70
UNIVERSAL_MIN_FARE_TK = 10
ANCHOR_SNAP_MAX_KM = 1.5
STUDENT_POLICY_NOTE = "Valid Sun–Thu, 7:00 AM–8:00 PM (excl. Fri/Sat & govt. holidays)"


def round_half_up(value: float) -> int:
    """Round a positive number to the nearest integer using half-up arithmetic."""
    return int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def round_street_cash(raw_fare: float) -> tuple[int, list[int]]:
    """Return (expected_cash_tk, [lower_5, upper_5]) rounded to Tk 5 increments.

    Enforces the universal Tk 10 minimum floor on both expected_cash_tk and
    street_range_tk bounds. For exact multiples of 5 (e.g., 20), returns [20, 20].
    For intermediate values (e.g., 32.5 -> 33), returns bracket [30, 35].
    """
    floored = max(float(UNIVERSAL_MIN_FARE_TK), float(raw_fare))
    lower_5 = max(UNIVERSAL_MIN_FARE_TK, int(math.floor(floored / 5.0)) * 5)
    upper_5 = max(UNIVERSAL_MIN_FARE_TK, int(math.ceil(floored / 5.0)) * 5)
    nearest_5 = max(
        UNIVERSAL_MIN_FARE_TK,
        int(Decimal(str(floored / 5.0)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) * 5,
    )
    return nearest_5, [lower_5, upper_5]


def resolve_brta_anchor(
    stop_id: str,
    stops_by_id: dict[str, dict[str, Any]],
    bus_stop_km: dict[str, float],
) -> tuple[str, str | None]:
    """Resolve stop_id to its brta_anchor_id if snapped within <= 1.5 km on this corridor."""
    stop = stops_by_id[stop_id]
    anchor_id = stop.get("brta_anchor_id")
    anchor_dist = stop.get("anchor_distance_km")
    if (
        stop.get("source") == "osm_snapped"
        and anchor_id
        and anchor_dist is not None
        and float(anchor_dist) <= ANCHOR_SNAP_MAX_KM
        and anchor_id in bus_stop_km
    ):
        note = f"{stop_id}->{anchor_id} ({float(anchor_dist):.1f} km <= 1.5 km)"
        return anchor_id, note
    return stop_id, None


def _lookup_brta_matrix_fare(
    brta_route: dict[str, Any] | None,
    orig_stop: dict[str, Any],
    dest_stop: dict[str, Any],
    segment_km: float,
) -> int | None:
    """Look up official stop-to-stop matrix fare if both checkpoints match BRTA chart."""
    if not brta_route:
        return None
    orig_bn = orig_stop["name_bn"]
    dest_bn = dest_stop["name_bn"]
    stops = brta_route["stops"]

    orig_idx = next((i for i, s in enumerate(stops) if s["stop_bn"] == orig_bn), None)
    dest_idx = next((i for i, s in enumerate(stops) if s["stop_bn"] == dest_bn), None)
    if orig_idx is None or dest_idx is None:
        return None

    matrix_km = abs(stops[dest_idx]["km_from_origin"] - stops[orig_idx]["km_from_origin"])
    if abs(matrix_km - segment_km) > 0.2:
        return None
    return max(UNIVERSAL_MIN_FARE_TK, int(brta_route["fare_matrix"][orig_idx][dest_idx]))


def compute_fare_breakdown(
    segment_km: float,
    is_student: bool = False,
    matrix_fare_tk: int | None = None,
    snap_notes: list[str] | None = None,
    brta_route_code: str | None = None,
) -> dict[str, Any]:
    """Compute official BRTA, student half-pass, street cash rounding, and AC estimate."""
    clean_km = round(max(0.0, segment_km), 2)
    formula_raw = clean_km * BRTA_RATE_PER_KM
    formula_tk = max(UNIVERSAL_MIN_FARE_TK, round_half_up(formula_raw))

    if matrix_fare_tk is not None:
        official_brta_tk = max(UNIVERSAL_MIN_FARE_TK, int(matrix_fare_tk))
        basis = f"BRTA Chart {brta_route_code} Official Matrix"
    else:
        official_brta_tk = formula_tk
        basis = f"BRTA Sept 2026 Formula ({BRTA_RATE_PER_KM:.2f} Tk/km, min Tk {UNIVERSAL_MIN_FARE_TK})"

    if snap_notes:
        basis += f" [Anchor-snapped: {', '.join(snap_notes)}]"

    student_fare_tk = max(UNIVERSAL_MIN_FARE_TK, round_half_up(official_brta_tk * 0.5))
    payable_fare_tk = student_fare_tk if is_student else official_brta_tk

    expected_cash_tk, street_range_tk = round_street_cash(payable_fare_tk)

    ac_low = max(20, round_street_cash(clean_km * 4.5 + 10.0)[0])
    ac_high = max(ac_low + 5, round_street_cash(clean_km * 6.0 + 15.0)[0])

    return {
        "segment_km": clean_km,
        "official_brta_tk": official_brta_tk,
        "student_fare_tk": student_fare_tk,
        "payable_fare_tk": payable_fare_tk,
        "expected_cash_tk": expected_cash_tk,
        "street_range_tk": street_range_tk,
        "ac_estimate_range_tk": [ac_low, ac_high],
        "is_student": is_student,
        "student_policy_note": STUDENT_POLICY_NOTE,
        "fare_basis": basis,
    }


def calculate_bus_segment_fare(
    bus: dict[str, Any],
    origin_id: str,
    dest_id: str,
    stops_by_id: dict[str, dict[str, Any]],
    brta_routes_by_code: dict[str, dict[str, Any]] | None = None,
    is_student: bool = False,
) -> dict[str, Any]:
    """Resolve <=1.5 km anchors on a bus corridor and compute full BRTA fare breakdown."""
    bus_stop_km = bus["stop_km"]
    eff_orig, orig_note = resolve_brta_anchor(origin_id, stops_by_id, bus_stop_km)
    eff_dest, dest_note = resolve_brta_anchor(dest_id, stops_by_id, bus_stop_km)

    snap_notes = [n for n in (orig_note, dest_note) if n]
    segment_km = round(abs(bus_stop_km[eff_dest] - bus_stop_km[eff_orig]), 2)

    brta_code = bus.get("brta_route_code")
    brta_route = brta_routes_by_code.get(brta_code) if brta_routes_by_code and brta_code else None
    matrix_fare = _lookup_brta_matrix_fare(
        brta_route, stops_by_id[eff_orig], stops_by_id[eff_dest], segment_km
    )

    breakdown = compute_fare_breakdown(
        segment_km=segment_km,
        is_student=is_student,
        matrix_fare_tk=matrix_fare,
        snap_notes=snap_notes,
        brta_route_code=brta_code,
    )
    breakdown["effective_origin_id"] = eff_orig
    breakdown["effective_destination_id"] = eff_dest
    return breakdown
