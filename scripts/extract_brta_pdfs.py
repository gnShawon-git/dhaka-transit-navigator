"""Extract and normalize official BRTA Dhaka Metro and Regional bus fare charts.

Reads source PDF metadata via pypdf, parses structured Bengali/numeric route
transcriptions extracted from the scanned BRTA September 2026 notifications,
validates fares and triangular matrices, and generates:
  - data/brta_metro_routes.json
  - data/brta_regional_routes.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from pypdf import PdfReader

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from brta_mappings import (  # noqa: E402
    HUB_EN_BY_STOP_EN,
    map_metro_bn,
    map_regional_bn,
    map_regional_origin_hub,
    normalize_bn,
)

METRO_PDF = ROOT_DIR / "docs" / "Bus-Fare.pdf"
REGIONAL_PDF = ROOT_DIR / "docs" / "Bus-Fare-Route51-40Seat.pdf"
RAW_TRANSCRIPTIONS = SCRIPTS_DIR / "raw_brta_transcriptions.json"
METRO_OUT = ROOT_DIR / "data" / "brta_metro_routes.json"
REGIONAL_OUT = ROOT_DIR / "data" / "brta_regional_routes.json"

V1_HUBS = ("Airport", "Kamalapur", "Gabtoli", "Mohakhali", "Sayedabad")


def inspect_source_pdfs() -> dict[str, Any]:
    """Inspect both source PDFs via pypdf and verify page counts."""
    metro_reader = PdfReader(str(METRO_PDF))
    regional_reader = PdfReader(str(REGIONAL_PDF))

    metro_pages = len(metro_reader.pages)
    regional_pages = len(regional_reader.pages)
    metro_text_pages = sum(1 for p in metro_reader.pages if (p.extract_text() or "").strip())
    regional_text_pages = sum(1 for p in regional_reader.pages if (p.extract_text() or "").strip())

    if metro_pages != 116:
        raise ValueError(f"Expected 116 pages in {METRO_PDF}, found {metro_pages}")
    if regional_pages != 3:
        raise ValueError(f"Expected 3 pages in {REGIONAL_PDF}, found {regional_pages}")

    return {
        "metro_pdf_pages": metro_pages,
        "metro_embedded_text_pages": metro_text_pages,
        "regional_pdf_pages": regional_pages,
        "regional_embedded_text_pages": regional_text_pages,
    }


def export_pdf_pages(output_dir: Path) -> None:
    """Export scanned page images from both source PDFs for visual audit."""
    from PIL import Image
    import io

    for pdf_path, subdir in [(METRO_PDF, "metro"), (REGIONAL_PDF, "regional")]:
        target = output_dir / subdir
        target.mkdir(parents=True, exist_ok=True)
        reader = PdfReader(str(pdf_path))
        for idx, page in enumerate(reader.pages, start=1):
            out_file = target / f"page_{idx:03d}.png"
            if not out_file.exists() and page.images:
                img = Image.open(io.BytesIO(page.images[0].data))
                img.save(out_file)


def build_symmetric_matrix(stops: list[dict[str, Any]]) -> list[list[int]]:
    """Expand lower-triangular row fares into a symmetric n x n fare matrix."""
    n = len(stops)
    matrix = [[0] * n for _ in range(n)]
    for i, stop in enumerate(stops):
        row_fares = stop["fares_from_prev_stops"]
        if len(row_fares) != i:
            raise ValueError(
                f"Row {i} ({stop['stop_bn']}) expected {i} matrix entries, got {len(row_fares)}"
            )
        for j, fare in enumerate(row_fares):
            fare_int = int(round(fare))
            matrix[i][j] = fare_int
            matrix[j][i] = fare_int
    return matrix


def build_metro_routes(raw_pages: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[int]]:
    """Normalize Metro A-series routes, deduplicating identical BRTA PDF rescans."""
    by_code: dict[str, dict[str, Any]] = {}
    duplicate_pages: list[int] = []

    for entry in sorted(raw_pages, key=lambda r: r["pdf_page"]):
        route_code = entry["route_code"].strip()
        origin_bn = normalize_bn(entry["origin_bn"])
        destination_bn = normalize_bn(entry["destination_bn"])
        matrix = build_symmetric_matrix(entry["stops"])

        stops_out: list[dict[str, Any]] = []
        corridor_hubs_seen: list[str] = []
        for s in entry["stops"]:
            stop_bn = normalize_bn(s["stop_bn"])
            stop_en = map_metro_bn(stop_bn)
            km_val = round(float(s["km_from_origin"]), 2)
            stops_out.append(
                {
                    "stop_bn": stop_bn,
                    "stop_en": stop_en,
                    "km_from_origin": km_val,
                }
            )
            hub = HUB_EN_BY_STOP_EN.get(stop_en)
            if hub and hub not in corridor_hubs_seen:
                corridor_hubs_seen.append(hub)

        origin_en = map_metro_bn(origin_bn)
        destination_en = map_metro_bn(destination_bn)
        for endpoint_en in (origin_en, destination_en):
            hub = HUB_EN_BY_STOP_EN.get(endpoint_en)
            if hub and hub not in corridor_hubs_seen:
                corridor_hubs_seen.append(hub)

        canonical_route = {
            "route_code": route_code,
            "pdf_page": int(entry["pdf_page"]),
            "pdf_pages": [int(entry["pdf_page"])],
            "origin_bn": origin_bn,
            "origin_en": origin_en,
            "destination_bn": destination_bn,
            "destination_en": destination_en,
            "total_km": round(float(entry["total_km"]), 2),
            "rate_per_km": 2.70,
            "min_fare": 10,
            "corridor_hubs": corridor_hubs_seen,
            "stops": stops_out,
            "fare_matrix": matrix,
        }

        if route_code in by_code:
            existing = by_code[route_code]
            if (
                existing["stops"] == canonical_route["stops"]
                and existing["fare_matrix"] == canonical_route["fare_matrix"]
            ):
                existing["pdf_pages"].append(canonical_route["pdf_page"])
                duplicate_pages.append(canonical_route["pdf_page"])
                continue
            raise ValueError(f"Conflicting duplicate route_code {route_code} on page {entry['pdf_page']}")

        by_code[route_code] = canonical_route

    routes = sorted(
        by_code.values(),
        key=lambda r: int(re.sub(r"\D", "", r["route_code"])),
    )
    return routes, duplicate_pages


def parse_ddr_description(description_bn: str) -> tuple[str, str, list[str]]:
    """Split a BRTA regional route description into (origin_bn, dest_bn, via_stops_bn)."""
    text = normalize_bn(description_bn).rstrip("।.")
    via_match = re.split(r",?\s*ভায়া[-:\s]*", text, maxsplit=1)
    head = via_match[0].strip()
    via_part = via_match[1].strip() if len(via_match) > 1 else ""

    # Handle routes like "ঢাকা (মহাখালী)- টাঙ্গাইল" or "ঢাকা (মহাখালী) কিশোরগঞ্জ"
    if "-" in head:
        left, right = head.split("-", 1)
        origin_bn = left.strip()
        dest_bn = right.strip()
    elif " " in head:
        # e.g. "ঢাকা (মহাখালী) কিশোরগঞ্জ"
        m = re.match(r"^(ঢাকা\s*\([^)]+\))\s+(.+)$", head)
        if not m:
            raise ValueError(f"Cannot parse origin/destination from {head!r}")
        origin_bn, dest_bn = m.group(1).strip(), m.group(2).strip()
    else:
        raise ValueError(f"Unexpected DDR header format: {head!r}")

    via_bn: list[str] = []
    if via_part:
        # DDR-38 ends with "সাহে প্রতাপ হয়ে নরসিংদী (ইটাখোলা)"
        via_part = re.sub(r"\s+হয়ে\s+.+$", "", via_part).strip()
        for part in via_part.split(","):
            token = part.strip()
            if not token:
                continue
            if token == "টঙ্গী নরসিংদী":
                via_bn.extend(["টঙ্গী", "নরসিংদী"])
            else:
                via_bn.append(token)

    return origin_bn, dest_bn, via_bn


def build_regional_routes(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize and validate all 38 DDR regional routes."""
    routes_out: list[dict[str, Any]] = []
    for row in sorted(raw_rows, key=lambda r: r["sl_no"]):
        desc_bn = normalize_bn(row["description_bn"])
        origin_bn, dest_bn, via_bn = parse_ddr_description(desc_bn)

        origin_hub = map_regional_origin_hub(origin_bn)
        destination = map_regional_bn(dest_bn)
        via_stops = [map_regional_bn(v) for v in via_bn]

        dist_km = float(row["distance_km"])
        rate = 2.40
        expected_ex_51 = round(dist_km * rate, 2)
        if abs(expected_ex_51 - float(row["fare_51_seat_ex_toll"])) > 0.02:
            raise ValueError(
                f"{row['route_no']}: fare_51_seat_ex_toll mismatch ({row['fare_51_seat_ex_toll']} vs {expected_ex_51})"
            )

        routes_out.append(
            {
                "route_no": row["route_no"],
                "old_route_no": row["old_route_no"],
                "sl_no": int(row["sl_no"]),
                "pdf_page": int(row["pdf_page"]),
                "description_bn": desc_bn,
                "origin_hub": origin_hub,
                "origin_hub_bn": origin_bn,
                "destination": destination,
                "destination_bn": dest_bn,
                "via_stops": via_stops,
                "via_stops_bn": via_bn,
                "distance_km": dist_km,
                "rate_per_km": rate,
                "fare_51_seat_ex_toll": float(row["fare_51_seat_ex_toll"]),
                "fare_40_seat_ex_toll": int(row["fare_40_seat_ex_toll"]),
                "bridge_toll_total": float(row["bridge_toll_total"]),
                "toll_per_pax_51": float(row["toll_per_pax_51"]),
                "toll_per_pax_40": float(row["toll_per_pax_40"]),
                "fare_51_seat": int(row["fare_51_seat"]),
                "fare_40_seat": int(row["fare_40_seat"]),
            }
        )

    if len(routes_out) != 38:
        raise ValueError(f"Expected 38 DDR routes, extracted {len(routes_out)}")
    return routes_out


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract BRTA Metro and Regional route JSON files.")
    parser.add_argument(
        "--export-pages",
        type=Path,
        default=None,
        help="Optional directory to export scanned PDF pages as PNGs.",
    )
    args = parser.parse_args()

    pdf_stats = inspect_source_pdfs()
    if args.export_pages is not None:
        export_pdf_pages(args.export_pages)

    raw_data = json.loads(RAW_TRANSCRIPTIONS.read_text(encoding="utf-8"))
    metro_routes, duplicate_pages = build_metro_routes(raw_data["metro_pdf_pages"])
    regional_routes = build_regional_routes(raw_data["regional_pdf_rows"])

    unique_stops = sorted({s["stop_bn"] for r in metro_routes for s in r["stops"]})
    hub_route_counts = {
        hub: sum(1 for r in metro_routes if hub in r["corridor_hubs"]) for hub in V1_HUBS
    }

    metro_payload = {
        "metadata": {
            "source_pdf": "docs/Bus-Fare.pdf",
            "notification": "35.00.0000.020.26.005.16-540",
            "effective_date": "2026-09-22",
            "rate_per_km": 2.70,
            "min_fare": 10,
            "pdf_page_count": pdf_stats["metro_pdf_pages"],
            "embedded_text_pages": pdf_stats["metro_embedded_text_pages"],
            "extraction_mode": "scanned_image_pdf_structured_transcription",
            "duplicate_pdf_pages": duplicate_pages,
            "total_routes": len(metro_routes),
            "unique_stoppages_bn": len(unique_stops),
            "hub_route_counts": hub_route_counts,
        },
        "routes": metro_routes,
    }

    regional_payload = {
        "metadata": {
            "source_pdf": "docs/Bus-Fare-Route51-40Seat.pdf",
            "notification": "35.00.0000.020.26.005.26-540",
            "effective_date": "2026-09-22",
            "rate_per_km": 2.40,
            "seat_capacities": [51, 40],
            "toll_load_factor": 0.70,
            "pdf_page_count": pdf_stats["regional_pdf_pages"],
            "embedded_text_pages": pdf_stats["regional_embedded_text_pages"],
            "extraction_mode": "scanned_image_pdf_structured_transcription",
            "total_routes": len(regional_routes),
        },
        "routes": regional_routes,
    }

    METRO_OUT.parent.mkdir(parents=True, exist_ok=True)
    METRO_OUT.write_text(json.dumps(metro_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    REGIONAL_OUT.write_text(json.dumps(regional_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(
        f"Generated {METRO_OUT.relative_to(ROOT_DIR)} ({len(metro_routes)} unique routes, "
        f"{len(unique_stops)} unique stop_bn) and {REGIONAL_OUT.relative_to(ROOT_DIR)} "
        f"({len(regional_routes)} DDR routes)."
    )


if __name__ == "__main__":
    main()
