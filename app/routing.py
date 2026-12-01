"""NetworkX transit graph routing, unified BRTA+OSM search, and OSRM/Haversine walk engine."""

from __future__ import annotations

import difflib
import json
import math
import re
from pathlib import Path
from typing import Any

import httpx
import networkx as nx

from app.fare import (
    STUDENT_POLICY_NOTE,
    calculate_bus_segment_fare,
    round_street_cash,
)

BASE_DIR = Path(__file__).resolve().parent.parent
DHAKA_ROUTES_PATH = BASE_DIR / "data" / "dhaka_routes.json"

DHAKA_LAT_BOUNDS = (23.68, 23.92)
DHAKA_LNG_BOUNDS = (90.32, 90.50)

INTERCHANGE_HUBS: frozenset[str] = frozenset(
    {
        "airport",
        "mohakhali",
        "farmgate",
        "kuril",
        "badda",
        "rampura",
        "gulistan",
        "mirpur_10",
        "asad_gate",
        "sayedabad",
        "kamalapur",
        "gabtoli",
    }
)

# Deterministic Dhaka landmark fallbacks when live Photon/Nominatim are offline or rate-limited
DHAKA_LANDMARK_FALLBACKS: list[dict[str, Any]] = [
    {"name_en": "Niketon", "lat": 23.7745, "lng": 90.4136, "area": "Gulshan-1 / Hatirjheel"},
    {"name_en": "Dhanmondi 27", "lat": 23.7538, "lng": 90.3761, "area": "Dhanmondi"},
    {"name_en": "Bashundhara R/A", "lat": 23.8165, "lng": 90.4316, "area": "Vatara"},
    {"name_en": "Uttara Sector 7", "lat": 23.8707, "lng": 90.3982, "area": "Uttara"},
    {"name_en": "Uttara Sector 10", "lat": 23.8842, "lng": 90.3894, "area": "Uttara"},
    {"name_en": "Banani Road 11", "lat": 23.7916, "lng": 90.4067, "area": "Banani"},
    {"name_en": "Gulshan Avenue", "lat": 23.7875, "lng": 90.4163, "area": "Gulshan"},
    {"name_en": "Baridhara Diplomatic Zone", "lat": 23.8022, "lng": 90.4215, "area": "Baridhara"},
    {"name_en": "Dhaka University (TSC)", "lat": 23.7327, "lng": 90.3953, "area": "Shahbagh"},
    {"name_en": "BSMMU (PG Hospital)", "lat": 23.7393, "lng": 90.3951, "area": "Shahbagh"},
    {"name_en": "Lalmatia", "lat": 23.7563, "lng": 90.3694, "area": "Mohammadpur"},
    {"name_en": "Shantinagar", "lat": 23.7385, "lng": 90.4126, "area": "Paltan"},
    {"name_en": "Eskaton", "lat": 23.7469, "lng": 90.3999, "area": "Banglamotor"},
    {"name_en": "Mohakhali DOHS", "lat": 23.7819, "lng": 90.3953, "area": "Mohakhali"},
]

OSRM_FOOT_URL = "https://router.project-osrm.org/route/v1/foot/{lng1},{lat1};{lng2},{lat2}"


_TRAILING_BN_PAREN_RE = re.compile(r"\s*\([^()]*[\u0980-\u09FF][^()]*\)\s*$")


def strip_bengali_parens(text: str) -> str:
    """Strip trailing Bengali parentheticals such as ' (জসীমউদ্দিন)' from formatted labels."""
    return _TRAILING_BN_PAREN_RE.sub("", (text or "").strip()).strip()


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS84 points."""
    r = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def in_dhaka_bounds(lat: float, lng: float) -> bool:
    """Return True if coordinates fall inside Dhaka city search bounds."""
    return (
        DHAKA_LAT_BOUNDS[0] <= lat <= DHAKA_LAT_BOUNDS[1]
        and DHAKA_LNG_BOUNDS[0] <= lng <= DHAKA_LNG_BOUNDS[1]
    )


def estimate_walk(
    from_lat: float,
    from_lng: float,
    to_lat: float,
    to_lng: float,
    use_osrm: bool = True,
) -> dict[str, Any]:
    """Get walking distance, duration, and path via OSRM with Haversine fallback."""
    direct_m = round(haversine_km(from_lat, from_lng, to_lat, to_lng) * 1000.0)
    if direct_m <= 15:
        return {
            "distance_m": 0,
            "duration_min": 0,
            "source": "same_stop",
            "path": [[from_lat, from_lng]],
        }

    if use_osrm:
        url = OSRM_FOOT_URL.format(lng1=from_lng, lat1=from_lat, lng2=to_lng, lat2=to_lat)
        try:
            with httpx.Client(timeout=1.0) as client:
                resp = client.get(url, params={"overview": "full", "geometries": "geojson"})
                resp.raise_for_status()
                payload = resp.json()
                routes = payload.get("routes") or []
                if routes:
                    route0 = routes[0]
                    dist_m = max(1, round(float(route0["distance"])))
                    dur_min = max(1, round(float(route0["duration"]) / 60.0))
                    coords = route0["geometry"]["coordinates"]
                    path = [[round(lat, 6), round(lng, 6)] for lng, lat in coords]
                    return {
                        "distance_m": dist_m,
                        "duration_min": dur_min,
                        "source": "osrm_foot",
                        "path": path,
                    }
        except Exception:
            pass

    walk_m = max(1, round(direct_m * 1.25))
    walk_min = max(1, round(walk_m / 75.0))
    return {
        "distance_m": walk_m,
        "duration_min": walk_min,
        "source": "haversine_fallback",
        "path": [[from_lat, from_lng], [to_lat, to_lng]],
    }


def _slice_corridor_stops(
    bus: dict[str, Any],
    origin_id: str,
    dest_id: str,
) -> list[str] | None:
    """Return ordered stop_ids from origin_id to dest_id along bus, or None if invalid."""
    stops = bus["stops"]
    if origin_id not in stops or dest_id not in stops or origin_id == dest_id:
        return None
    i = stops.index(origin_id)
    j = stops.index(dest_id)
    if i < j:
        return stops[i : j + 1]
    if bus.get("bidirectional", True):
        return list(reversed(stops[j : i + 1]))
    return None


class TransitEngine:
    """In-memory NetworkX transit graph, unified search, and route ranking engine."""

    def __init__(
        self,
        dhaka_routes_path: Path = DHAKA_ROUTES_PATH,
    ) -> None:
        self.dhaka_data = json.loads(dhaka_routes_path.read_text(encoding="utf-8"))
        self.stops: dict[str, dict[str, Any]] = self.dhaka_data["stops"]
        self.buses: list[dict[str, Any]] = self.dhaka_data["buses"]
        self.brta_routes_by_code: dict[str, dict[str, Any]] = {}

        self.graph: nx.DiGraph = self._build_graph()

    def _build_graph(self) -> nx.DiGraph:
        g = nx.DiGraph()
        for stop_id, meta in self.stops.items():
            g.add_node(stop_id, **meta)

        for bus in self.buses:
            stops = bus["stops"]
            stop_km = bus["stop_km"]
            for idx in range(len(stops) - 1):
                u, v = stops[idx], stops[idx + 1]
                seg_km = round(abs(stop_km[v] - stop_km[u]), 2)
                self._add_edge(g, u, v, bus["id"], seg_km)
                if bus.get("bidirectional", True):
                    self._add_edge(g, v, u, bus["id"], seg_km)
        return g

    @staticmethod
    def _add_edge(g: nx.DiGraph, u: str, v: str, bus_id: str, seg_km: float) -> None:
        if g.has_edge(u, v):
            g[u][v]["bus_ids"].add(bus_id)
            g[u][v]["weight"] = min(g[u][v]["weight"], seg_km)
        else:
            g.add_edge(u, v, bus_ids={bus_id}, weight=seg_km)

    def find_nearest_stop(self, lat: float, lng: float) -> tuple[str, float]:
        """Return (nearest_stop_id, straight_line_km) to given coordinates."""
        best_id = ""
        best_km = float("inf")
        for stop_id, s in self.stops.items():
            d = haversine_km(lat, lng, s["lat"], s["lng"])
            if d < best_km:
                best_km = d
                best_id = stop_id
        return best_id, round(best_km, 3)

    def _search_brta_stops(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        """Rank matching BRTA & anchor-snapped stops by exact/prefix/substring/fuzzy score."""
        raw_q = query.strip().lower()
        stripped_q = strip_bengali_parens(query).lower() or raw_q
        query_variants = list(dict.fromkeys(v for v in (stripped_q, raw_q) if v))
        scored: list[tuple[float, dict[str, Any]]] = []

        for sid, s in self.stops.items():
            aliases = [a.lower() for a in s.get("brta_aliases", [])]
            en = s["name_en"].lower()
            bn = s["name_bn"].lower()
            candidates = [en, bn, sid.lower(), sid.replace("_", " ").lower(), *aliases]

            score = 0.0
            for q in query_variants:
                if any(c == q for c in candidates):
                    score = max(score, 100.0)
                elif any(c.startswith(q) for c in candidates):
                    score = max(score, 85.0)
                elif any(q in c for c in candidates):
                    score = max(score, 70.0)
                else:
                    best_ratio = max(difflib.SequenceMatcher(None, q, c).ratio() for c in candidates)
                    if best_ratio >= 0.74:
                        score = max(score, best_ratio * 55.0)

            if score > 0:
                if s.get("is_hub"):
                    score += 3.0
                scored.append(
                    (
                        score,
                        {
                            "kind": "brta_stop",
                            "badge": "[BRTA Stop]",
                            "stop_id": sid,
                            "label": f"{s['name_en']} ({s['name_bn']})",
                            "name_en": s["name_en"],
                            "name_bn": s["name_bn"],
                            "lat": s["lat"],
                            "lng": s["lng"],
                            "source": s["source"],
                            "is_hub": s["is_hub"],
                            "brta_anchor_id": s.get("brta_anchor_id"),
                            "anchor_distance_km": s.get("anchor_distance_km"),
                        },
                    )
                )

        scored.sort(key=lambda item: (-item[0], item[1]["name_en"]))
        return [item[1] for item in scored[:limit]]

    def _query_osm_places(
        self, query: str, use_live_osm: bool = True, limit: int = 5
    ) -> list[dict[str, Any]]:
        """Query Photon and Nominatim bounded to Dhaka; fall back to local landmarks if offline."""
        hits: list[dict[str, Any]] = []
        seen_names: set[str] = set()

        def _append_hit(name: str, lat: float, lng: float, source: str) -> None:
            if not in_dhaka_bounds(lat, lng):
                return
            key = name.strip().lower()
            if not key or key in seen_names:
                return
            seen_names.add(key)
            nearest_id, walk_km = self.find_nearest_stop(lat, lng)
            hits.append(
                {
                    "kind": "osm_place",
                    "badge": "[Dhaka Map Place]",
                    "stop_id": None,
                    "label": name,
                    "name_en": name,
                    "name_bn": "",
                    "lat": round(lat, 5),
                    "lng": round(lng, 5),
                    "source": source,
                    "nearest_stop_id": nearest_id,
                    "nearest_stop_name_en": self.stops[nearest_id]["name_en"],
                    "walk_km": walk_km,
                }
            )

        # 1. Curated Dhaka neighborhood/landmark matches (instant & accurate for well-known zones)
        q_low = query.strip().lower()
        for lm in DHAKA_LANDMARK_FALLBACKS:
            if q_low in lm["name_en"].lower() or q_low in lm["area"].lower():
                _append_hit(
                    f"{lm['name_en']} ({lm['area']})",
                    lm["lat"],
                    lm["lng"],
                    "dhaka_landmark_fallback",
                )

        if use_live_osm:
            # 2. Photon (komoot)
            try:
                with httpx.Client(timeout=0.7) as client:
                    resp = client.get(
                        "https://photon.komoot.io/api/",
                        params={
                            "q": f"{query} Dhaka",
                            "lat": 23.7808,
                            "lon": 90.4020,
                            "limit": limit,
                            "bbox": f"{DHAKA_LNG_BOUNDS[0]},{DHAKA_LAT_BOUNDS[0]},{DHAKA_LNG_BOUNDS[1]},{DHAKA_LAT_BOUNDS[1]}",
                        },
                    )
                    if resp.status_code == 200:
                        for feat in resp.json().get("features", []):
                            lng, lat = feat["geometry"]["coordinates"]
                            props = feat.get("properties", {})
                            parts = [
                                p
                                for p in (props.get("name"), props.get("district") or props.get("city"))
                                if p
                            ]
                            _append_hit(", ".join(dict.fromkeys(parts)) or query, float(lat), float(lng), "osm_photon")
            except Exception:
                pass

            # 3. Nominatim fallback / supplement
            if len(hits) < 3:
                try:
                    with httpx.Client(
                        timeout=1.5,
                        headers={"User-Agent": "DhakaTransitNavigator/1.0"},
                    ) as client:
                        resp = client.get(
                            "https://nominatim.openstreetmap.org/search",
                            params={
                                "q": f"{query}, Dhaka, Bangladesh",
                                "format": "jsonv2",
                                "limit": limit,
                                "viewbox": f"{DHAKA_LNG_BOUNDS[0]},{DHAKA_LAT_BOUNDS[1]},{DHAKA_LNG_BOUNDS[1]},{DHAKA_LAT_BOUNDS[0]}",
                                "bounded": 1,
                            },
                        )
                        if resp.status_code == 200:
                            for item in resp.json():
                                parts = [p.strip() for p in item.get("display_name", "").split(",")[:2] if p.strip()]
                                title = ", ".join(parts) or query
                                _append_hit(title, float(item["lat"]), float(item["lon"]), "osm_nominatim")
                except Exception:
                    pass

        return hits[:limit]

    def search_places(self, query: str, use_osm: bool = True, limit: int = 12) -> list[dict[str, Any]]:
        """Unified search combining [BRTA Stop] matches and [Dhaka Map Place] OSM hits."""
        brta_hits = self._search_brta_stops(query, limit=min(8, limit))
        results = list(brta_hits)

        if len(query.strip()) >= 2 and len(results) < limit:
            osm_hits = self._query_osm_places(query, use_live_osm=use_osm, limit=limit - len(results))
            for hit in osm_hits:
                is_dup = any(
                    haversine_km(hit["lat"], hit["lng"], b["lat"], b["lng"]) < 0.12
                    and b["name_en"].lower().split("(")[0].strip() in hit["name_en"].lower()
                    for b in brta_hits
                )
                if not is_dup:
                    results.append(hit)

        return results[:limit]

    def resolve_stop_reference(
        self,
        ref: str,
        use_osm: bool = True,
    ) -> dict[str, Any] | None:
        """Resolve a stop_id, formatted display label, stop name, or Dhaka landmark."""
        raw = (ref or "").strip()
        if not raw:
            return None
        stripped = strip_bengali_parens(raw) or raw
        variants = list(dict.fromkeys(v.lower() for v in (raw, stripped, stripped.replace(" ", "_")) if v))

        # 1. Exact stop_id match (case-insensitive)
        for v in variants:
            if v in self.stops:
                s = self.stops[v]
                return {"stop_id": v, "lat": None, "lng": None, "label": f"{s['name_en']} ({s['name_bn']})"}

        # 2. Exact match against name_en, name_bn, or brta_aliases
        for sid, s in self.stops.items():
            candidates = {
                s["name_en"].strip().lower(),
                s["name_bn"].strip().lower(),
                *(a.strip().lower() for a in s.get("brta_aliases", [])),
            }
            if any(v in candidates for v in variants):
                return {"stop_id": sid, "lat": None, "lng": None, "label": f"{s['name_en']} ({s['name_bn']})"}

        # 3. Substring / prefix match across all 200 BRTA stops
        brta_hits = self._search_brta_stops(stripped, limit=1)
        if brta_hits:
            hit = brta_hits[0]
            return {"stop_id": hit["stop_id"], "lat": None, "lng": None, "label": hit["label"]}

        # 4. Fallback to full search_places (landmarks + OSM Photon/Nominatim)
        place_hits = self.search_places(stripped, use_osm=use_osm, limit=1)
        if place_hits:
            hit = place_hits[0]
            if hit.get("stop_id"):
                return {"stop_id": hit["stop_id"], "lat": None, "lng": None, "label": hit["label"]}
            if hit.get("nearest_stop_id"):
                return {
                    "stop_id": hit["nearest_stop_id"],
                    "lat": hit["lat"],
                    "lng": hit["lng"],
                    "label": hit["label"],
                }

        return None

    def _serialize_stop_list(self, stop_ids: list[str]) -> list[dict[str, Any]]:
        return [
            {
                "stop_id": sid,
                "name_en": self.stops[sid]["name_en"],
                "name_bn": self.stops[sid]["name_bn"],
                "lat": self.stops[sid]["lat"],
                "lng": self.stops[sid]["lng"],
                "source": self.stops[sid]["source"],
            }
            for sid in stop_ids
        ]

    def _build_leg(
        self,
        bus: dict[str, Any],
        stop_ids: list[str],
        is_student: bool,
    ) -> dict[str, Any]:
        orig_id, dest_id = stop_ids[0], stop_ids[-1]
        fare = calculate_bus_segment_fare(
            bus=bus,
            origin_id=orig_id,
            dest_id=dest_id,
            stops_by_id=self.stops,
            brta_routes_by_code=self.brta_routes_by_code,
            is_student=is_student,
        )
        est_minutes = max(5, round(fare["segment_km"] / 16.0 * 60.0) + max(0, len(stop_ids) - 2))
        return {
            "bus_id": bus["id"],
            "bus_name_en": bus["name_en"],
            "bus_name_bn": bus["name_bn"],
            "operators": bus.get("operators", [{"name_en": bus["name_en"], "name_bn": bus["name_bn"]}]),
            "brta_route_code": bus["brta_route_code"],
            "service_type": bus["service_type"],
            "boarding_stop": self._serialize_stop_list([orig_id])[0],
            "dropoff_stop": self._serialize_stop_list([dest_id])[0],
            "intermediate_stops": self._serialize_stop_list(stop_ids[1:-1]),
            "stops": self._serialize_stop_list(stop_ids),
            "stop_count": len(stop_ids),
            "estimated_ride_min": est_minutes,
            "fare": fare,
        }

    def find_routes(
        self,
        origin_id: str,
        destination_id: str,
        is_student: bool = False,
        include_transfer_fallback: bool = True,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        """Rank direct bus routes first, falling back to fastest 1-transfer routes."""
        if origin_id not in self.stops:
            raise KeyError(f"Unknown origin stop_id: {origin_id!r}")
        if destination_id not in self.stops:
            raise KeyError(f"Unknown destination stop_id: {destination_id!r}")
        if origin_id == destination_id:
            return []

        direct_options: list[dict[str, Any]] = []
        for bus in self.buses:
            seg_stops = _slice_corridor_stops(bus, origin_id, destination_id)
            if not seg_stops:
                continue
            leg = self._build_leg(bus, seg_stops, is_student)
            fare = leg["fare"]
            direct_options.append(
                {
                    "route_type": "direct",
                    "transfers": 0,
                    "transfer_hub": None,
                    "total_km": fare["segment_km"],
                    "total_stops": leg["stop_count"],
                    "estimated_ride_min": leg["estimated_ride_min"],
                    "official_brta_tk": fare["official_brta_tk"],
                    "payable_fare_tk": fare["payable_fare_tk"],
                    "expected_cash_tk": fare["expected_cash_tk"],
                    "street_range_tk": fare["street_range_tk"],
                    "ac_estimate_range_tk": fare["ac_estimate_range_tk"],
                    "is_student": is_student,
                    "student_policy_note": STUDENT_POLICY_NOTE,
                    "fare_basis": fare["fare_basis"],
                    "legs": [leg],
                }
            )

        # Prefer named local Dhaka bus operators over generic BRTA-only corridors
        direct_options.sort(
            key=lambda r: (
                r["legs"][0]["bus_name_en"].startswith("BRTA Route "),
                r["total_km"],
                r["total_stops"],
                r["official_brta_tk"],
            )
        )
        if direct_options:
            return direct_options[:limit]

        if not include_transfer_fallback or not nx.has_path(self.graph, origin_id, destination_id):
            return []

        transfer_options: list[dict[str, Any]] = []
        seen_pairs: set[tuple[str, str, str]] = set()

        for hub_id in sorted(INTERCHANGE_HUBS):
            if hub_id in (origin_id, destination_id) or hub_id not in self.stops:
                continue

            leg1_candidates = []
            for bus1 in self.buses:
                seg1 = _slice_corridor_stops(bus1, origin_id, hub_id)
                if seg1:
                    leg1_candidates.append((bus1, seg1))
            if not leg1_candidates:
                continue

            leg2_candidates = []
            for bus2 in self.buses:
                seg2 = _slice_corridor_stops(bus2, hub_id, destination_id)
                if seg2:
                    leg2_candidates.append((bus2, seg2))
            if not leg2_candidates:
                continue

            leg1_candidates.sort(
                key=lambda item: (
                    item[0]["name_en"].startswith("BRTA Route "),
                    abs(item[0]["stop_km"][hub_id] - item[0]["stop_km"][origin_id]),
                    len(item[1]),
                )
            )
            leg2_candidates.sort(
                key=lambda item: (
                    item[0]["name_en"].startswith("BRTA Route "),
                    abs(item[0]["stop_km"][destination_id] - item[0]["stop_km"][hub_id]),
                    len(item[1]),
                )
            )

            for bus1, seg1 in leg1_candidates[:2]:
                for bus2, seg2 in leg2_candidates[:2]:
                    if bus1["id"] == bus2["id"]:
                        continue
                    key = (bus1["id"], hub_id, bus2["id"])
                    if key in seen_pairs:
                        continue
                    seen_pairs.add(key)

                    l1 = self._build_leg(bus1, seg1, is_student)
                    l2 = self._build_leg(bus2, seg2, is_student)
                    f1, f2 = l1["fare"], l2["fare"]

                    total_km = round(f1["segment_km"] + f2["segment_km"], 2)
                    total_official = f1["official_brta_tk"] + f2["official_brta_tk"]
                    total_payable = f1["payable_fare_tk"] + f2["payable_fare_tk"]
                    expected_cash = f1["expected_cash_tk"] + f2["expected_cash_tk"]
                    street_range = [
                        f1["street_range_tk"][0] + f2["street_range_tk"][0],
                        f1["street_range_tk"][1] + f2["street_range_tk"][1],
                    ]
                    ac_low = f1["ac_estimate_range_tk"][0] + f2["ac_estimate_range_tk"][0]
                    ac_high = f1["ac_estimate_range_tk"][1] + f2["ac_estimate_range_tk"][1]

                    transfer_options.append(
                        {
                            "route_type": "1_transfer",
                            "transfers": 1,
                            "transfer_hub": self._serialize_stop_list([hub_id])[0],
                            "total_km": total_km,
                            "total_stops": l1["stop_count"] + l2["stop_count"] - 1,
                            "estimated_ride_min": l1["estimated_ride_min"] + l2["estimated_ride_min"] + 8,
                            "official_brta_tk": total_official,
                            "payable_fare_tk": total_payable,
                            "expected_cash_tk": expected_cash,
                            "street_range_tk": street_range,
                            "ac_estimate_range_tk": [ac_low, ac_high],
                            "is_student": is_student,
                            "student_policy_note": STUDENT_POLICY_NOTE,
                            "fare_basis": f"1-Transfer via {self.stops[hub_id]['name_en']}: {f1['fare_basis']} + {f2['fare_basis']}",
                            "legs": [l1, l2],
                        }
                    )

        transfer_options.sort(key=lambda r: (r["total_km"], r["total_stops"], r["official_brta_tk"]))
        return transfer_options[:limit]
