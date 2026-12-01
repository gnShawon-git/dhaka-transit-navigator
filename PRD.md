# Product Requirements Document (PRD)
**Product:** Dhaka Transit & Fare Navigator (V1 MVP)  
**Author:** Golam Nobi Shawon  
**Status:** Approved for V1 Build  

---

## 1. MVP Scope & Guardrails
### In-Scope (V1)
* **5 Arrival Hubs:** Hazrat Shahjalal Airport, Kamalapur Railway Station, Gabtoli, Mohakhali, and Sayedabad.
* **25–30 Core Destinations:** Gulshan 1 & 2, Banani, Uttara (House Building / Sector 7), Mirpur 10 & 1, Dhanmondi 27 / Science Lab, Farmgate, Shahbagh, Motijheel, Bashundhara Gate, Badda, Rampura, Jatrabari.
* **Routing Engine:** Direct routes prioritized; automatic fallback to fastest **1-transfer** interchange routes.
* **Fare Engine:** Official BRTA Non-AC fare + Tk 5 street cash range + Student Half-Pass toggle + AC bus estimate range.
* **Bilingual Drop-Off & Map UI:** Interactive Leaflet map + English/Bengali drop-off card + last-mile walking distance/time.

### Explicit Non-Goals (Out of Scope for V1)
* Live GPS bus location tracking or real-time traffic ETA predictions.
* In-app ticket booking, mobile financial service (bKash/Nagad) payments, or user accounts.
* CNG auto-rickshaw or cycle-rickshaw fare negotiation engines.
* Unverified crowd-sourced routes outside the core Dhaka metro corridors.

---

## 2. User Stories & Acceptance Criteria

| ID | User Story | Acceptance Criteria |
| :--- | :--- | :--- |
| **US-01** | As a newcomer at Airport/Kamalapur, I want to pick my arrival terminal and type my destination so I see valid bus options immediately. | • Dropdown for 5 arrival hubs + destination autocomplete.<br>• Returns ranked Direct or 1-Transfer bus options in `<1.5s`. |
| **US-02** | As a passenger, I want to see both the official BRTA fare and the 5-Taka street cash amount so I am not overcharged. | • Displays primary **Expected Cash Fare** (nearest Tk 5) and secondary **BRTA Chart Fare** (nearest Tk 1) + `[lower_5, upper_5]` range.<br>• Student toggle halves fare with universal **Tk 10** floor (`max(10, round(fare * 0.5))`, never `Tk 5`) and surfaces the Sun–Thu 7:00 AM–8:00 PM (excl. Fri/Sat & govt. holidays) policy notice without blocking weekend demo testing. |
| **US-03** | As a non-Bengali speaker or newcomer, I want a clear drop-off card showing the Bengali stoppage name so I can show the bus helper where to stop. | • Displays prominent Bengali (`বিমানবন্দর` -> `গুলশান ১`) + English phonetic stoppage name.<br>• Lists intermediate landmarks before drop-off. |
| **US-04** | As a traveler with luggage, I want to know how far my final building is from the bus drop-off stop. | • Renders boarding pin, bus route line, drop-off pin, and dashed last-mile walking path on Leaflet.<br>• Displays walking distance in meters and estimated walk minutes. |

---

## 3. Technical Architecture & Data Schema
* **Backend:** Python 3.11+, FastAPI, Pydantic, NetworkX (directed transit graph). Local execution uses the `dhaka-route` Anaconda environment (`conda run -n dhaka-route ...` or activated `dhaka-route`), while `requirements.txt` stays updated for Vercel deployment.
* **Spatial & Routing Services:** OSRM Public API (`router.project-osrm.org`) for road km and last-mile walk; Photon/Nominatim for geocoding; Haversine fallback if external OSRM times out.
* **Frontend:** Single-page HTML + Tailwind CSS + Leaflet.js (`OpenStreetMap` tiles), mobile-first layout.
* **Data Schema (`data/dhaka_routes.json`):** Normalized `stops` dictionary (with `name_en`, `name_bn`, `lat`, `lng`, `source: "brta_official" | "osm_community"`, `is_hub`) + `buses` array with ordered stop IDs.

---

## 4. Verification & Test Plan
* **Unit Tests (`pytest`):** Run via `conda run -n dhaka-route pytest` to verify BRTA fare math (`Tk 2.70/km`, universal `Tk 10` minimum), `Tk 5` street rounding edge cases (e.g., `Tk 32.5` -> `30/35`), Student Half-Pass universal floor (`max(10, round(fare * 0.5))`, never `Tk 5`), and direct vs. 1-transfer pathfinding.
* **End-to-End Smoke Tests:** Validate 5 benchmark journeys (e.g., *Airport -> Gulshan 1*, *Kamalapur -> Mirpur 10*, *Gabtoli -> Motijheel*) on desktop (`1440px`) and mobile (`375px`).
