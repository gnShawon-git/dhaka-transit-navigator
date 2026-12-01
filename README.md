# DhakaRoute — Dhaka Transit & Fare Navigator

**DhakaRoute** ([`gnShawon-git/dhaka-transit-navigator`](https://github.com/gnShawon-git/dhaka-transit-navigator)) is a deterministic, `$0/month` public bus routing and fare verification web application built for travelers arriving in Dhaka.

---

## Problem Statement & Target Personas

First-time visitors, students, and job-seekers arriving at Dhaka's five major entry terminals—**Hazrat Shahjalal International Airport**, **Kamalapur Railway Station**, **Gabtoli**, **Mohakhali**, and **Sayedabad**—face three immediate obstacles:

1. **Route Opacity:** Local buses display destinations predominantly in Bengali without standardized corridor maps or transfer guidance.
2. **Fare Asymmetry:** Newcomers do not know official Bangladesh Road Transport Authority (BRTA) per-kilometer fares or street cash rounding norms, creating friction with conductors.
3. **Last-Mile Uncertainty:** Travelers do not know which stoppage to call out to the bus helper or how far their final building lies from the drop-off point.

---

## Core Capabilities

- **Unified Free-Text Search (`GET /api/search`):** Searches across `200` canonical BRTA and anchor-snapped stops (English & Bengali, including fuzzy matching) alongside OpenStreetMap Dhaka places (`Photon` + `Nominatim` bounded to `23.68..23.92, 90.32..90.50` with landmark fallbacks).
- **Both-End Coordinate Routing (`POST /api/route`):** Accepts canonical stop IDs or arbitrary `(lat, lng)` coordinates for **both** origin and destination, snapping to the nearest walkable stops and computing first-mile and last-mile pedestrian legs via **OSRM** with **Haversine fallback**.
- **Direct & 1-Transfer NetworkX Graph:** Covers all **111 BRTA Dhaka Metro (`A-` series) routes** with audited Dhaka local bus operators (**Raida**, **Turag**, **Anabil**, **Balaka**, **Ajmeri Glory**, **Provati Banasree**, **Akash**, **Green Anabil**, **Supravat**, **Labbayek**, **Alif Enterprise**, **Projapoti**, **Shikhor**, **Bikash**, **Victor Classic**, **Midline**, **Bahon**, **Winner**, etc.), prioritizing direct routes and falling back to fastest 1-transfer interchanges across 12 major transit hubs.
- **High-Contrast Bilingual "Show Conductor" Card:** Displays prominent Bengali + English boarding and drop-off stoppage names (`বিমানবন্দর → গুলশান-১`) with a full-screen **Enlarge** modal and intermediate stop sequence.
- **Regional Bus Directory (`GET /api/regional`):** Searchable and hub-filterable table/cards of all **38 BRTA Dhaka Division (`DDR-1` to `DDR-38`)** routes with 51-seat vs. 40-seat fares and bridge/ferry tolls.

---

## Data Grounding & Domain Rules

All routes and fares are anchored directly to the **September 22, 2026 BRTA Notifications** stored in [`docs/`](docs/):

| Dataset / Rule | Specification |
| :--- | :--- |
| **Dhaka Metro Bus Charts** | `111` unique `A-` series routes (`408` unique Bengali stoppages) extracted from [`docs/Bus-Fare.pdf`](docs/Bus-Fare.pdf) at **`৳2.70/km`** (`data/brta_metro_routes.json`). |
| **Dhaka Division Regional Charts** | All `38` `DDR-1` to `DDR-38` routes extracted from [`docs/Bus-Fare-Route51-40Seat.pdf`](docs/Bus-Fare-Route51-40Seat.pdf) at **`৳2.40/km`** (`51`-seat baseline, `40`-seat scaled, plus 70% load-factor bridge/ferry tolls in `data/brta_regional_routes.json`). |
| **≤ 1.5 km BRTA Anchor-Snapping** | Nearby intermediate OSM stops (e.g., `Jashimuddin` snapped to `Airport` at `1.2 km`, `Banani` snapped to `Kakoli` at `1.3 km`, `Rajlakshmi` snapped to `Uttara HB` at `1.1 km`) inherit their canonical BRTA checkpoint distance and fare. |
| **Tk 5 Street Cash Rounding Norm** | Returns both primary **Expected Street Cash Fare** (nearest `Tk 5`) and secondary **Official BRTA Chart Fare** (nearest `Tk 1` + `[lower_5, upper_5]` range, e.g., `Tk 32.5 -> BRTA: ৳33 | Range: ৳30–৳35`). |
| **Universal Tk 10 Floor & Student Half-Pass** | Minimum payable bus fare is **`Tk 10` for everyone**—including the 50% Student Half-Pass (`max(10, round(fare * 0.5))`, never `Tk 5`). Valid **Sunday–Thursday, 7:00 AM–8:00 PM** (excl. Fridays, Saturdays, and government holidays), surfaced as a policy notice in the API and UI. |

---

## Zero-Cost (`$0/month`) Architecture

- **Backend:** Python 3.11+, FastAPI, Pydantic, NetworkX, `httpx`
- **Spatial & Routing:** OpenStreetMap (`Photon`, `Nominatim`), OSRM Public API (`router.project-osrm.org`) with Haversine fallback
- **Frontend:** Single-page static HTML (`static/index.html`) with Tailwind CSS (CDN) and Leaflet.js (`OpenStreetMap` tiles)
- **Deployment:** Vercel Hobby Tier (`vercel.json` + `requirements.txt`, zero paid APIs or external databases)

---

## Documentation & Specs

- [Business Requirements Document (`BRD.md`)](BRD.md)
- [Product Requirements Document (`PRD.md`)](PRD.md)
- [Engineering & Product Guardrails (`SKILLS.md`)](SKILLS.md)

---

## Project Structure

```text
dhaka-transit-navigator/
├── app/
│   ├── fare.py                 # BRTA tariff, <= 1.5 km anchor-snapping, Tk 5 rounding, Tk 10 floor
│   ├── routing.py              # NetworkX transit graph, unified search, OSRM/Haversine walk engine
│   └── main.py                 # FastAPI endpoints (/, /health, /api/stops, /api/search, /api/route, /api/regional)
├── data/
│   ├── brta_metro_routes.json  # 111 BRTA Metro A-series routes & stop-to-stop fare matrices
│   ├── brta_regional_routes.json # 38 BRTA Regional DDR routes (51-seat, 40-seat, bridge tolls)
│   └── dhaka_routes.json       # Normalized 200-stop, 111-corridor transit dataset with audited operators
├── docs/                       # Official Sept 2026 BRTA scanned PDF fare charts
├── scripts/
│   ├── extract_brta_pdfs.py    # Canonical Metro & Regional JSON generator
│   ├── verify_brta_json.py     # Schema, route count, and BRTA formula spot-check verification
│   └── build_dhaka_routes.py   # Normalized spatial & operator graph builder
├── static/
│   └── index.html              # Mobile-first (375px & 1440px) Leaflet + Tailwind UI
├── tests/
│   └── test_routing_and_fare.py # 28 automated pytest checks
├── requirements.txt            # Lean Vercel runtime dependencies
└── vercel.json                 # Vercel Python serverless configuration
```

---

## Local Setup & Verification

Use the `dhaka-route` Anaconda environment locally:

```bash
conda activate dhaka-route
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000` in your browser.

### Run Verification & Data Pipeline Checks

```bash
# Run full automated test suite (28 passed)
conda run -n dhaka-route pytest -v

# Re-verify extracted BRTA Metro & Regional JSON datasets
conda run -n dhaka-route python scripts/verify_brta_json.py
```
