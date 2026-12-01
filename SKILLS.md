# Engineering & Product Guardrails (`SKILLS.md`)

**Project:** Dhaka Transit & Fare Navigator (`dhaka-transit-navigator`)  
**Reference Specs:** [BRD.md](BRD.md) | [PRD.md](PRD.md)

Every contributor and coding agent working in this repository **must** follow the rules below.

---

## 1. Zero-Cost Stack Rule (`$0/month` Budget)
* **No Paid APIs or Services:** Never introduce Google Maps APIs, Mapbox paid tiers, commercial geocoders, or paid hosted databases.
* **Approved Stack Only:**
  * **Backend:** Python 3.11+, FastAPI, Pydantic, NetworkX (in-memory directed transit graph).
  * **Routing & Geocoding:** OSRM Public API (`router.project-osrm.org`) with deterministic **Haversine fallback** on timeout/error; Photon / Nominatim for geocoding.
  * **Frontend:** Static single-page HTML, Tailwind CSS, Leaflet.js with OpenStreetMap (`OSM`) tiles.
  * **Data Storage:** Static normalized JSON (`data/dhaka_routes.json`); no external database required.
  * **Hosting:** Vercel Hobby Tier (stateless serverless deployment; never depend on local writable filesystem state at runtime).

---

## 2. Dhaka Fare Domain Rule
All fare calculations must happen dynamically in backend logic—never statically stored inside route JSON—and adhere strictly to BRTA and Dhaka street cash conventions:
* **Official BRTA Non-AC Baseline (Sept 2026):**
  * `official_brta_tk = max(10, round(distance_km * 2.70))` (minimum `Tk 10`, rate `Tk 2.70/km`).
  * Where DTCA minibus applies, use `Tk 2.60/km` while preserving the universal `Tk 10` minimum payable fare floor.
* **Dhaka Street Cash Rounding (`Tk 5` Increment):**
  * Conductors rarely carry Tk 1–2 change. Every fare payload must compute and return:
    * `official_brta_tk` (nearest `Tk 1`, floor `Tk 10`)
    * `expected_cash_tk` (nearest `Tk 5` increment)
    * `street_range_tk` (`[lower_5, upper_5]` bracket around the unrounded/chart fare, e.g., `Tk 32.5` -> `BRTA: ৳33 | Expected Cash: ৳30–৳35`)
  * Use deterministic rounding rules and cover midpoint edge cases (e.g., `32.5`) in `pytest`.
* **Universal Minimum Fare Rule (`Tk 10` Floor for Everyone) & Student Half-Pass Schedule:**
  * Support `is_student: bool`.
  * The minimum payable bus fare is **`Tk 10` for all passengers**—including students using the 50% Student Half-Pass: compute `max(10, round(fare * 0.5))` (never `Tk 5`), plus corresponding `Tk 5` street cash rounding (also floored at `Tk 10`).
  * **Schedule Policy Notice:** Valid **Sunday–Thursday, 7:00 AM–8:00 PM** (excluding Fridays, Saturdays, and government holidays). Always surface `student_policy_note` clearly in the API response and UI rather than blocking off-hours or weekend demo testing.

---

## 3. Data Provenance & Schema Rule (`data/dhaka_routes.json`)
* **Normalized Structure:** Keep `data/dhaka_routes.json` strictly normalized into two top-level collections:
  * `stops`: dictionary keyed by canonical `stop_id`, where every stop contains:
    * `name_en` (string)
    * `name_bn` (string, Bengali script)
    * `lat` (float)
    * `lng` (float)
    * `source` (`"brta_official"` | `"osm_community"`)
    * `is_hub` (boolean; `true` for the 5 V1 arrival terminals: Hazrat Shahjalal Airport, Kamalapur Railway Station, Gabtoli, Mohakhali, Sayedabad)
  * `buses`: array of bus route objects referencing ordered `stop_id` lists.
* **No Stale Hardcoded Fares:** Never hardcode fare values inside `data/dhaka_routes.json`. Distance and fares must always be derived from stop geometry/OSRM road distance and the fare engine.
* **Corridor Grounding:** Core checkpoints and fares must stay anchored to the official BRTA Dhaka Metro Fare Chart (`brta_official`), enriched with OpenStreetMap coordinates (`osm_community`) where needed.

---

## 4. Routing & Resilience Guardrails
* **Route Ranking:** Prioritize **Direct** bus routes first; fall back automatically to the fastest **1-Transfer** interchange route when no direct route connects origin hub and destination stop.
* **Latency Budget:** Target `< 1.5s` end-to-end response time. Apply tight HTTP timeouts on external OSRM/geocoding calls and immediately degrade to Haversine road-factor estimation if OSRM is slow or unreachable.

---

## 5. UI, Copy & Mobile Standard
* **Mobile-First Layout:** Every view must render cleanly on **`375px`** viewports (and desktop `1440px`) with zero horizontal scroll and zero overlapping floating UI elements (map controls, legend, cards, and inputs must never collide).
* **Bilingual "Show Conductor" Drop-Off Card:** Provide a high-contrast card displaying prominent Bengali (`name_bn`) and English phonetic (`name_en`) boarding/drop-off stoppage names, expected cash fare, and intermediate landmarks before the drop-off stop.
* **Factual, Buzzword-Free Copy:** Never use unverified claims or AI buzzwords (e.g., avoid *"AI-powered"*, *"smart assistant"*, *"intelligent routing"*). Keep all UI copy direct, deterministic, and practical for travelers.

---

## 6. Environment & Verification Standard
* **Environment Rule (`dhaka-route` Conda + Vercel `requirements.txt`):** Use the `dhaka-route` Anaconda environment (`conda run -n dhaka-route ...` or activated `dhaka-route`) for all local Python, data extraction, and `pytest` commands, while keeping `requirements.txt` updated for Vercel deployment.
* **Automated Tests (`pytest`):** Maintain deterministic unit tests covering BRTA `Tk 2.70/km` (`min Tk 10`) math, `Tk 5` street rounding edge cases, `is_student` half-pass (`max(10, round(fare * 0.5))`, universal `min Tk 10`, never `Tk 5`), OSRM timeout -> Haversine fallback, and Direct vs. 1-Transfer NetworkX pathfinding.
* **No Secrets in Git:** Never commit `.env` files, personal tokens, or local IDE state.
