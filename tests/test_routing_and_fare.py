"""Automated tests for Dhaka Transit routing, fare calculation, and API endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.fare import (
    STUDENT_POLICY_NOTE,
    UNIVERSAL_MIN_FARE_TK,
    compute_fare_breakdown,
    round_street_cash,
)
from app.main import app, engine

client = TestClient(app)

BENCHMARK_JOURNEYS = [
    # From Airport
    ("airport", "gulshan_1"),
    ("airport", "farmgate"),
    ("airport", "mirpur_10"),
    ("airport", "sayedabad"),
    # From Kamalapur
    ("kamalapur", "gulshan_2"),
    ("kamalapur", "mohakhali"),
    ("kamalapur", "dhanmondi_15"),
    ("kamalapur", "mirpur_10"),
    # From Gabtoli
    ("gabtoli", "motijheel"),
    ("gabtoli", "airport"),
    ("gabtoli", "banasree"),
    ("gabtoli", "science_lab"),
    # From Mohakhali
    ("mohakhali", "airport"),
    ("mohakhali", "mirpur_1"),
    ("mohakhali", "science_lab"),
    ("mohakhali", "jatrabari"),
    # From Sayedabad
    ("sayedabad", "uttara_hb"),
    ("sayedabad", "gabtoli"),
    ("sayedabad", "farmgate"),
    ("sayedabad", "gulshan_1"),
]


@pytest.mark.parametrize("origin_id,dest_id", BENCHMARK_JOURNEYS)
def test_benchmark_journeys_across_all_5_hubs(origin_id: str, dest_id: str) -> None:
    """All 20 benchmark journeys across 5 arrival hubs return valid routes and fares."""
    resp = client.post(
        "/api/route",
        json={"origin_id": origin_id, "destination_id": dest_id, "use_osrm": False},
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["routes_found"] >= 1
    top = payload["routes"][0]
    assert top["route_type"] in {"direct", "1_transfer"}
    assert top["official_brta_tk"] >= UNIVERSAL_MIN_FARE_TK
    assert top["expected_cash_tk"] >= UNIVERSAL_MIN_FARE_TK
    assert top["street_range_tk"][0] <= top["expected_cash_tk"] <= top["street_range_tk"][1]
    assert payload["student_policy_note"] == STUDENT_POLICY_NOTE
    for leg in top["legs"]:
        assert leg["boarding_stop"]["name_bn"]
        assert leg["dropoff_stop"]["name_bn"]


def test_anchor_snapping_airport_vs_jashimuddin_fare_parity() -> None:
    """Jashimuddin (<=1.5 km from Airport) shares canonical BRTA fare with Airport."""
    r_airport = client.post(
        "/api/route",
        json={"origin_id": "sayedabad", "destination_id": "airport", "use_osrm": False},
    ).json()["routes"][0]
    r_jashim = client.post(
        "/api/route",
        json={"origin_id": "sayedabad", "destination_id": "jashimuddin", "use_osrm": False},
    ).json()["routes"][0]

    assert r_jashim["total_km"] == r_airport["total_km"]
    assert r_jashim["official_brta_tk"] == r_airport["official_brta_tk"]
    assert r_jashim["expected_cash_tk"] == r_airport["expected_cash_tk"]
    assert "jashimuddin->airport" in r_jashim["fare_basis"]


def test_anchor_snapping_banani_and_rajlakshmi() -> None:
    """Banani (->Kakoli 1.3 km) and Rajlakshmi (->Uttara HB 1.1 km) snap to BRTA anchors."""
    r_kakoli = client.post(
        "/api/route",
        json={"origin_id": "mohakhali", "destination_id": "kakoli", "use_osrm": False},
    ).json()["routes"][0]
    r_banani = client.post(
        "/api/route",
        json={"origin_id": "mohakhali", "destination_id": "banani", "use_osrm": False},
    ).json()["routes"][0]
    assert r_banani["official_brta_tk"] == r_kakoli["official_brta_tk"]
    assert "banani->kakoli" in r_banani["fare_basis"]

    r_hb = client.post(
        "/api/route",
        json={"origin_id": "airport", "destination_id": "uttara_hb", "use_osrm": False},
    ).json()["routes"][0]
    r_raj = client.post(
        "/api/route",
        json={"origin_id": "airport", "destination_id": "rajlakshmi", "use_osrm": False},
    ).json()["routes"][0]
    assert r_raj["official_brta_tk"] == r_hb["official_brta_tk"]
    assert "rajlakshmi->uttara_hb" in r_raj["fare_basis"]


def test_street_cash_rounding_edge_cases() -> None:
    """Verify Tk 5 street cash rounding including Tk 32.5 -> [30, 35] and Tk 10 floor."""
    cash_32_5, range_32_5 = round_street_cash(32.5)
    assert range_32_5 == [30, 35]
    assert cash_32_5 in (30, 35)

    cash_33, range_33 = round_street_cash(33.0)
    assert (cash_33, range_33) == (35, [30, 35])

    cash_20, range_20 = round_street_cash(20.0)
    assert (cash_20, range_20) == (20, [20, 20])

    cash_low, range_low = round_street_cash(6.0)
    assert (cash_low, range_low) == (10, [10, 10])


def test_universal_tk10_minimum_floor_for_students_and_policy_note() -> None:
    """Student 50% Half-Pass never drops below universal Tk 10 minimum and surfaces schedule note."""
    short_trip = compute_fare_breakdown(segment_km=2.0, is_student=True)
    assert short_trip["official_brta_tk"] == 10
    assert short_trip["student_fare_tk"] == 10
    assert short_trip["payable_fare_tk"] == 10
    assert short_trip["expected_cash_tk"] == 10
    assert short_trip["street_range_tk"] == [10, 10]
    assert short_trip["student_policy_note"] == STUDENT_POLICY_NOTE

    mid_trip = compute_fare_breakdown(segment_km=5.2, is_student=True)  # 14 Tk full -> 7 half -> 10 floor
    assert mid_trip["official_brta_tk"] == 14
    assert mid_trip["student_fare_tk"] == 10
    assert mid_trip["payable_fare_tk"] == 10

    long_trip = compute_fare_breakdown(segment_km=18.5, is_student=True)  # 50 Tk full -> 25 half
    assert long_trip["official_brta_tk"] == 50
    assert long_trip["student_fare_tk"] == 25
    assert long_trip["payable_fare_tk"] == 25
    assert long_trip["expected_cash_tk"] == 25


def test_api_stops_regional_and_haversine_walk() -> None:
    """Verify /health, /api/stops, /api/regional, and Haversine last-mile walk fallback."""
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["hubs_count"] == 5
    assert health.json()["regional_routes_count"] == 38

    stops = client.get("/api/stops").json()
    assert len(stops["hubs"]) == 5
    assert stops["total"] == 200
    assert all(23.68 <= h["lat"] <= 23.92 and 90.32 <= h["lng"] <= 90.50 for h in stops["hubs"])
    assert all(23.35 <= s["lat"] <= 24.30 and 89.65 <= s["lng"] <= 90.75 for s in stops["stops"].values())

    regional = client.get("/api/regional").json()
    assert regional["total"] == 38
    mohakhali_ddr = client.get("/api/regional", params={"origin_hub": "Mohakhali"}).json()
    assert mohakhali_ddr["total"] == 16
    assert all("fare_51_seat" in r and "fare_40_seat" in r for r in mohakhali_ddr["routes"])

    # Verify coordinate-based destination snapping + Haversine last-mile fallback
    gulshan1 = engine.stops["gulshan_1"]
    route_resp = client.post(
        "/api/route",
        json={
            "origin_id": "airport",
            "dest_lat": gulshan1["lat"] + 0.003,
            "dest_lng": gulshan1["lng"] + 0.002,
            "is_student": True,
            "use_osrm": False,
        },
    )
    assert route_resp.status_code == 200
    body = route_resp.json()
    assert body["destination"]["stop_id"] == "gulshan_1"
    assert body["last_mile_walk"]["source"] == "haversine_fallback"
    assert body["last_mile_walk"]["distance_m"] > 0
    assert body["last_mile_walk"]["duration_min"] >= 1


def test_frontend_index_html_served() -> None:
    """GET / returns 200 HTML with free-text inputs (no fixed select), Leaflet, and DDR tab."""
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    html = resp.text
    assert "Dhaka Transit &amp; Fare Navigator" in html
    assert "<select" not in html.lower()
    assert 'id="originInput"' in html
    assert 'id="destInput"' in html
    assert "leaflet" in html.lower()
    assert "Show Conductor" in html
    assert "DDR-1 to DDR-38" in html
    assert "Valid Sun–Thu, 7:00 AM–8:00 PM" in html


def test_provati_banasree_operator_audit() -> None:
    """Provati Banasree is excluded from A-166 (Mohammadpur->Gulshan 1) and included on Fulbaria/Mohakhali->Airport/Uttara."""
    m_to_g = client.post(
        "/api/route",
        json={"origin_id": "mohammadpur", "destination_id": "gulshan_1", "use_osrm": False},
    )
    assert m_to_g.status_code == 200
    m_routes = m_to_g.json()["routes"]
    assert len(m_routes) >= 1
    assert all("Provati Banasree" not in leg["bus_name_en"] for r in m_routes for leg in r["legs"])

    a166 = next((r for r in m_routes if r["legs"][0]["brta_route_code"] == "A-166"), None)
    assert a166 is not None
    op_names = {op["name_en"] for op in a166["legs"][0]["operators"]}
    for expected in (
        "Akash",
        "Green Anabil",
        "Raida",
        "Supravat",
        "Airport Bangabandhu Avenue Paribahan",
        "Bikash Paribahan",
    ):
        assert expected in op_names

    for orig_id, dest_id in [
        ("gulistan", "airport"),
        ("gulistan", "uttara_hb"),
        ("mohakhali", "airport"),
        ("mohakhali", "uttara_hb"),
    ]:
        resp = client.post(
            "/api/route",
            json={"origin_id": orig_id, "destination_id": dest_id, "use_osrm": False},
        )
        assert resp.status_code == 200
        routes = resp.json()["routes"]
        assert any(
            "Provati Banasree" in leg["bus_name_en"]
            and leg["brta_route_code"] in {"A-219", "A-220", "A-222"}
            for r in routes
            for leg in r["legs"]
        ), f"Expected Provati Banasree for {orig_id} -> {dest_id}"


def test_unified_search_and_arbitrary_coordinate_routing() -> None:
    """Verify /api/search returns BRTA + Dhaka Map Place hits and /api/route supports both-end (lat, lng)."""
    s_stop = client.get("/api/search", params={"q": "Gulshan", "use_osm": False})
    assert s_stop.status_code == 200
    stop_results = s_stop.json()["results"]
    assert any(item["kind"] == "brta_stop" and item["stop_id"] == "gulshan_1" for item in stop_results)

    s_place = client.get("/api/search", params={"q": "Niketon", "use_osm": False})
    assert s_place.status_code == 200
    place_results = s_place.json()["results"]
    assert any(item["kind"] == "osm_place" and item["badge"] == "[Dhaka Map Place]" for item in place_results)

    s_dh27 = client.get("/api/search", params={"q": "Dhanmondi 27", "use_osm": False})
    assert s_dh27.status_code == 200
    assert any(item["kind"] == "osm_place" for item in s_dh27.json()["results"])

    # Arbitrary coordinate-to-coordinate journey (Niketon -> Uttara Sector 7)
    coord_route = client.post(
        "/api/route",
        json={
            "origin_lat": 23.7745,
            "origin_lng": 90.4136,
            "origin_label": "Niketon",
            "dest_lat": 23.8707,
            "dest_lng": 90.3982,
            "dest_label": "Uttara Sector 7",
            "use_osrm": False,
        },
    )
    assert coord_route.status_code == 200
    body = coord_route.json()
    assert body["origin_query"]["label"] == "Niketon"
    assert body["destination_query"]["label"] == "Uttara Sector 7"
    assert body["first_mile_walk"]["source"] == "haversine_fallback"
    assert body["first_mile_walk"]["distance_m"] > 0
    assert body["last_mile_walk"]["source"] == "haversine_fallback"
    assert body["last_mile_walk"]["distance_m"] > 0
    assert body["routes_found"] >= 1


def test_formatted_bengali_labels_and_raw_query_resolution() -> None:
    """Verify formatted labels like 'Jashimuddin (Uttara) (জসীমউদ্দিন)' and 'Banani (বনানী)' resolve cleanly."""
    resp = client.post(
        "/api/route",
        json={
            "origin_id": "Jashimuddin (Uttara) (জসীমউদ্দিন)",
            "destination_id": "Banani (বনানী)",
            "use_osrm": False,
        },
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["origin"]["stop_id"] == "jashimuddin"
    assert payload["destination"]["stop_id"] == "banani"
    assert len(payload["routes"]) >= 1
    top = payload["routes"][0]
    assert top["official_brta_tk"] >= 10
    assert top["expected_cash_tk"] >= 10
    assert "Anchor-snapped:" in top["fare_basis"]

    # Also verify landmark/label-only resolution when user submits raw text without dropdown click
    label_resp = client.post(
        "/api/route",
        json={
            "origin_label": "Niketon",
            "dest_label": "Banani (বনানী)",
            "use_osrm": False,
        },
    )
    assert label_resp.status_code == 200
    label_data = label_resp.json()
    assert label_data["destination"]["stop_id"] == "banani"
    assert len(label_data["routes"]) >= 1
