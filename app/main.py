"""FastAPI application for Dhaka Transit & Fare Navigator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.fare import STUDENT_POLICY_NOTE
from app.routing import TransitEngine, estimate_walk

BASE_DIR = Path(__file__).resolve().parent.parent
PUBLIC_DIR = BASE_DIR / "public"
STATIC_DIR = BASE_DIR / "static"
REGIONAL_PATH = BASE_DIR / "data" / "brta_regional_routes.json"

app = FastAPI(
    title="Dhaka Transit & Fare Navigator",
    version="1.0.0",
    description="BRTA September 2026 bus route, fare, and last-mile navigator for Dhaka.",
)

engine = TransitEngine()
regional_data: dict[str, Any] = (
    json.loads(REGIONAL_PATH.read_text(encoding="utf-8"))
    if REGIONAL_PATH.exists()
    else {"metadata": {}, "routes": []}
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class RouteRequest(BaseModel):
    """Input payload supporting canonical stop IDs or arbitrary (lat, lng) coordinates."""

    origin_id: str | None = Field(default=None, description="Canonical boarding stop/hub ID")
    origin_lat: float | None = Field(default=None, description="Optional starting latitude")
    origin_lng: float | None = Field(default=None, description="Optional starting longitude")
    origin_label: str | None = Field(default=None, description="Optional starting place label")
    destination_id: str | None = Field(default=None, description="Canonical destination stop ID")
    dest_lat: float | None = Field(default=None, description="Optional destination latitude")
    dest_lng: float | None = Field(default=None, description="Optional destination longitude")
    dest_label: str | None = Field(default=None, description="Optional destination place label")
    is_student: bool = Field(default=False, description="Apply 50% Student Half-Pass (min Tk 10)")
    use_osrm: bool = Field(default=True, description="Use OSRM public router for walk segments")
    include_transfer_fallback: bool = Field(
        default=True, description="Fall back to fastest 1-transfer routes if no direct bus exists"
    )


@app.get("/")
def serve_index() -> Any:
    """Serve static frontend from public/ (or static/), otherwise return API summary."""
    for folder in (PUBLIC_DIR, STATIC_DIR):
        index_file = folder / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file), media_type="text/html; charset=utf-8")
    return {
        "service": "Dhaka Transit & Fare Navigator API",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health")
@app.get("/api/health")
def health_check() -> dict[str, Any]:
    """Return service readiness and loaded dataset counts."""
    return {
        "status": "ok",
        "stops_count": len(engine.stops),
        "hubs_count": sum(1 for s in engine.stops.values() if s["is_hub"]),
        "buses_count": len(engine.buses),
        "regional_routes_count": len(regional_data.get("routes", [])),
    }


@app.get("/api/stops")
def list_stops() -> dict[str, Any]:
    """Return normalized Dhaka arrival hubs and destination stoppages."""
    items = [
        {"stop_id": sid, **meta}
        for sid, meta in sorted(engine.stops.items(), key=lambda kv: (not kv[1]["is_hub"], kv[1]["name_en"]))
    ]
    hubs = [item for item in items if item["is_hub"]]
    destinations = [item for item in items if not item["is_hub"]]
    return {
        "total": len(items),
        "hubs": hubs,
        "destinations": destinations,
        "stops": engine.stops,
    }


@app.get("/api/search")
def search_places(
    q: str = Query(..., min_length=1, description="Search BRTA stops or Dhaka places"),
    use_osm: bool = Query(default=True, description="Include OSM Photon/Nominatim Dhaka search"),
    limit: int = Query(default=12, ge=1, le=25),
) -> dict[str, Any]:
    """Search verified BRTA stops and Dhaka OpenStreetMap places in one unified response."""
    results = engine.search_places(query=q, use_osm=use_osm, limit=limit)
    return {
        "query": q,
        "total": len(results),
        "results": results,
    }


@app.post("/api/route")
def plan_route(req: RouteRequest) -> dict[str, Any]:
    """Find ranked direct or 1-transfer bus routes for stop IDs or arbitrary coordinates."""
    resolved_origin_id = req.origin_id
    if resolved_origin_id is None:
        if req.origin_lat is None or req.origin_lng is None:
            raise HTTPException(
                status_code=400,
                detail="Provide origin_id or both origin_lat and origin_lng.",
            )
        resolved_origin_id, _ = engine.find_nearest_stop(req.origin_lat, req.origin_lng)

    if resolved_origin_id not in engine.stops:
        raise HTTPException(status_code=404, detail=f"Unknown origin_id: {resolved_origin_id}")

    resolved_dest_id = req.destination_id
    if resolved_dest_id is None:
        if req.dest_lat is None or req.dest_lng is None:
            raise HTTPException(
                status_code=400,
                detail="Provide destination_id or both dest_lat and dest_lng.",
            )
        resolved_dest_id, _ = engine.find_nearest_stop(req.dest_lat, req.dest_lng)

    if resolved_dest_id not in engine.stops:
        raise HTTPException(status_code=404, detail=f"Unknown destination_id: {resolved_dest_id}")

    if resolved_origin_id == resolved_dest_id:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Origin and destination both map to {engine.stops[resolved_origin_id]['name_en']} "
                "— within short walking distance."
            ),
        )

    routes = engine.find_routes(
        origin_id=resolved_origin_id,
        destination_id=resolved_dest_id,
        is_student=req.is_student,
        include_transfer_fallback=req.include_transfer_fallback,
    )

    orig_stop = engine.stops[resolved_origin_id]
    if req.origin_lat is not None and req.origin_lng is not None:
        first_mile = estimate_walk(
            req.origin_lat,
            req.origin_lng,
            orig_stop["lat"],
            orig_stop["lng"],
            use_osrm=req.use_osrm,
        )
    else:
        first_mile = {
            "distance_m": 0,
            "duration_min": 0,
            "source": "same_stop",
            "path": [[orig_stop["lat"], orig_stop["lng"]]],
        }

    dest_stop = engine.stops[resolved_dest_id]
    if req.dest_lat is not None and req.dest_lng is not None:
        last_mile = estimate_walk(
            dest_stop["lat"],
            dest_stop["lng"],
            req.dest_lat,
            req.dest_lng,
            use_osrm=req.use_osrm,
        )
    else:
        last_mile = {
            "distance_m": 0,
            "duration_min": 0,
            "source": "same_stop",
            "path": [[dest_stop["lat"], dest_stop["lng"]]],
        }

    return {
        "origin": {"stop_id": resolved_origin_id, **orig_stop},
        "destination": {"stop_id": resolved_dest_id, **dest_stop},
        "origin_query": (
            {"label": req.origin_label or "Selected Location", "lat": req.origin_lat, "lng": req.origin_lng}
            if req.origin_lat is not None and req.origin_lng is not None
            else None
        ),
        "destination_query": (
            {"label": req.dest_label or "Selected Destination", "lat": req.dest_lat, "lng": req.dest_lng}
            if req.dest_lat is not None and req.dest_lng is not None
            else None
        ),
        "is_student": req.is_student,
        "student_policy_note": STUDENT_POLICY_NOTE,
        "first_mile_walk": first_mile,
        "last_mile_walk": last_mile,
        "routes_found": len(routes),
        "routes": routes,
    }


@app.get("/api/regional")
def list_regional_routes(
    origin_hub: str | None = Query(default=None, description="Filter by origin hub (e.g., Mohakhali)"),
    q: str | None = Query(default=None, description="Search destination, route_no, or via stops"),
) -> dict[str, Any]:
    """Serve BRTA regional DDR routes with 51-seat vs. 40-seat and toll breakdowns."""
    routes = regional_data.get("routes", [])
    if origin_hub:
        hub_lower = origin_hub.strip().lower()
        routes = [r for r in routes if r["origin_hub"].lower() == hub_lower]
    if q:
        needle = q.strip().lower()
        routes = [
            r
            for r in routes
            if needle in r["route_no"].lower()
            or needle in r["destination"].lower()
            or needle in r["description_bn"].lower()
            or any(needle in v.lower() for v in r["via_stops"])
        ]

    return {
        "metadata": regional_data.get("metadata", {}),
        "total": len(routes),
        "routes": routes,
    }
