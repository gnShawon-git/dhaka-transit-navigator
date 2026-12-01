"""Verify canonical BRTA Metro and Regional JSON files extracted from official PDFs."""

from __future__ import annotations

import json
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
METRO_PATH = ROOT_DIR / "data" / "brta_metro_routes.json"
REGIONAL_PATH = ROOT_DIR / "data" / "brta_regional_routes.json"

PRIORITIZED_METRO_CODES = [
    "A-101", "A-114", "A-115", "A-132", "A-137", "A-138", "A-141", "A-142",
    "A-143", "A-166", "A-190", "A-192", "A-202", "A-207", "A-219", "A-221",
    "A-222", "A-225", "A-240", "A-243", "A-245", "A-265", "A-270", "A-271",
    "A-273", "A-278", "A-280", "A-292", "A-294", "A-295", "A-299", "A-301",
    "A-302", "A-304", "A-309", "A-310", "A-314", "A-317", "A-319", "A-320",
    "A-324", "A-327", "A-330",
]

SAMPLE_SEGMENTS = [
    ("A-101", 0, 5),   # Kalshi -> Farmgate (11.4 km)
    ("A-101", 5, 10),  # Farmgate -> Sayedabad (7.5 km)
    ("A-101", 0, 13),  # Kalshi -> Kanchpur Bridge (28.8 km)
    ("A-137", 0, 6),   # Sayedabad -> Balughat (14.6 km)
    ("A-138", 0, 6),   # Uttara (Raniganj) -> Victoria Park (23.3 km)
    ("A-202", 1, 5),   # Gabtoli -> Gulshan-1 (14.9 km)
    ("A-270", 0, 12),  # Bosila -> Airport (23.4 km)
    ("A-292", 4, 6),   # Mohakhali -> Airport (9.3 km)
    ("A-310", 6, 12),  # Farmgate -> Sayedabad (9.7 km)
    ("A-330", 0, 4),   # Sample segment check
]


def verify_metro(metro_data: dict) -> dict[str, dict]:
    """Validate structure and statistics of data/brta_metro_routes.json."""
    routes = metro_data["routes"]
    required_route_keys = {
        "route_code",
        "origin_bn",
        "destination_bn",
        "total_km",
        "rate_per_km",
        "min_fare",
        "stops",
        "fare_matrix",
    }
    required_stop_keys = {"stop_bn", "stop_en", "km_from_origin"}

    by_code: dict[str, dict] = {}
    unique_bn: set[str] = set()
    unique_en: set[str] = set()
    total_pairs = 0
    exact_formula_matches = 0
    within_1tk_matches = 0

    for route in routes:
        missing = required_route_keys - route.keys()
        assert not missing, f"{route.get('route_code')} missing keys: {missing}"
        assert route["rate_per_km"] == 2.70
        assert route["min_fare"] == 10

        stops = route["stops"]
        matrix = route["fare_matrix"]
        n = len(stops)
        assert n >= 2, f"{route['route_code']} has fewer than 2 stops"
        assert len(matrix) == n and all(len(row) == n for row in matrix), (
            f"{route['route_code']} matrix dimensions mismatch"
        )

        for i, stop in enumerate(stops):
            assert required_stop_keys.issubset(stop.keys())
            assert stop["stop_bn"].strip() and stop["stop_en"].strip()
            unique_bn.add(stop["stop_bn"])
            unique_en.add(stop["stop_en"])
            assert matrix[i][i] == 0

            for j in range(i):
                assert matrix[i][j] == matrix[j][i], (
                    f"{route['route_code']} matrix not symmetric at ({i}, {j})"
                )
                seg_km = round(stops[i]["km_from_origin"] - stops[j]["km_from_origin"], 2)
                formula_fare = max(10, round(seg_km * 2.70))
                printed_fare = matrix[i][j]
                total_pairs += 1
                if printed_fare == formula_fare:
                    exact_formula_matches += 1
                if abs(printed_fare - formula_fare) <= 1:
                    within_1tk_matches += 1

        by_code[route["route_code"]] = route

    missing_priority = [code for code in PRIORITIZED_METRO_CODES if code not in by_code]
    assert not missing_priority, f"Missing prioritized routes: {missing_priority}"

    print("=== BRTA Metro Routes Verification ===")
    print(f"Total unique Metro routes extracted: {len(routes)} (from {metro_data['metadata']['pdf_page_count']} PDF pages)")
    print(f"Duplicate PDF pages merged: {metro_data['metadata']['duplicate_pdf_pages']}")
    print(f"Prioritized A-series routes verified: {len(PRIORITIZED_METRO_CODES)}/{len(PRIORITIZED_METRO_CODES)}")
    print(f"Total unique BRTA stoppages (stop_bn): {len(unique_bn)}")
    print(f"Total canonical English stoppages (stop_en): {len(unique_en)}")
    print(f"Corridor hub coverage: {metro_data['metadata']['hub_route_counts']}")
    print(
        f"Full matrix fare audit: {exact_formula_matches}/{total_pairs} exact matches, "
        f"{within_1tk_matches}/{total_pairs} within +-1 Tk of max(10, round(km * 2.70))"
    )
    return by_code


def verify_regional(regional_data: dict) -> None:
    """Validate structure and counts of data/brta_regional_routes.json."""
    routes = regional_data["routes"]
    assert len(routes) == 38, f"Expected 38 DDR routes, found {len(routes)}"

    required_keys = {
        "route_no",
        "old_route_no",
        "description_bn",
        "origin_hub",
        "destination",
        "via_stops",
        "distance_km",
        "rate_per_km",
        "fare_51_seat",
        "fare_40_seat",
        "bridge_toll_total",
        "toll_per_pax_51",
        "toll_per_pax_40",
    }

    expected_nos = [f"DDR-{i}" for i in range(1, 39)]
    actual_nos = [r["route_no"] for r in routes]
    assert actual_nos == expected_nos, "DDR route sequence mismatch"

    for r in routes:
        missing = required_keys - r.keys()
        assert not missing, f"{r['route_no']} missing keys: {missing}"
        assert r["rate_per_km"] == 2.40
        calc_ex_51 = round(r["distance_km"] * 2.40, 2)
        calc_51_total = round(calc_ex_51 + r["toll_per_pax_51"])
        assert abs(calc_51_total - r["fare_51_seat"]) <= 1, (
            f"{r['route_no']} 51-seat total mismatch: {r['fare_51_seat']} vs {calc_51_total}"
        )

    hub_counts: dict[str, int] = {}
    for r in routes:
        hub_counts[r["origin_hub"]] = hub_counts.get(r["origin_hub"], 0) + 1

    print("\n=== BRTA Regional Routes Verification ===")
    print(f"Total regional DDR routes extracted: {len(routes)} (DDR-1 to DDR-38)")
    print(f"Origin hub distribution: {hub_counts}")


def run_spot_checks(by_code: dict[str, dict]) -> None:
    """Spot-check sample segments against max(10, round(segment_km * 2.70))."""
    print("\n=== Spot-Check Segments: matrix_fare vs max(10, round(segment_km * 2.70)) ===")
    for code, i, j in SAMPLE_SEGMENTS:
        route = by_code[code]
        stops = route["stops"]
        if j >= len(stops):
            j = len(stops) - 1
        s_from = stops[i]
        s_to = stops[j]
        seg_km = round(abs(s_to["km_from_origin"] - s_from["km_from_origin"]), 2)
        formula_fare = max(10, round(seg_km * 2.70))
        matrix_fare = route["fare_matrix"][i][j]
        status = "MATCH" if matrix_fare == formula_fare else f"DIFF({matrix_fare - formula_fare:+d})"
        assert matrix_fare == formula_fare, (
            f"Spot check failed for {code} ({s_from['stop_en']} -> {s_to['stop_en']}): "
            f"matrix={matrix_fare}, formula={formula_fare}"
        )
        print(
            f"  [{status}] {code}: {s_from['stop_en']} -> {s_to['stop_en']} | "
            f"{seg_km:.1f} km | formula=Tk {formula_fare} | matrix=Tk {matrix_fare}"
        )


def main() -> None:
    metro_data = json.loads(METRO_PATH.read_text(encoding="utf-8"))
    regional_data = json.loads(REGIONAL_PATH.read_text(encoding="utf-8"))
    by_code = verify_metro(metro_data)
    verify_regional(regional_data)
    run_spot_checks(by_code)
    print("\nALL BRTA PDF EXTRACTION CHECKS PASSED.")


if __name__ == "__main__":
    main()
