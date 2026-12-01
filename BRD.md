# Business Requirements Document (BRD)
**Project:** Dhaka Transit & Fare Navigator (`dhaka-transit-navigator`)  
**Owner:** Golam Nobi Shawon  
**Version:** 1.0 (MVP)  
**Target Deployment:** Zero-Cost Web Prototype (`$0/month` on Vercel)

---

## 1. Executive Summary & Business Problem
First-time visitors, students, and job-seekers arriving in Dhaka at major entry terminals (Hazrat Shahjalal International Airport, Kamalapur Railway Station, Gabtoli, Mohakhali, and Sayedabad) face high friction navigating the city's public bus network:
* **Route Opacity:** Local buses display destinations primarily in Bengali without standardized route maps or transfer guidance.
* **Fare Asymmetry:** Newcomers do not know official Bangladesh Road Transport Authority (BRTA) per-kilometer rates or local cash-rounding conventions, leading to frequent overcharging or disputes.
* **Last-Mile Uncertainty:** Travelers do not know which exact stoppage to call out to the conductor or how far their final destination lies from the drop-off point.

## 2. Business Objectives & Value Proposition
* **Primary Objective:** Enable any newcomer arriving at a major Dhaka terminal to identify the fastest bus route, expected street cash fare, exact drop-off stoppage, and last-mile walking distance within **10 seconds**.
* **Portfolio & Career Objective:** Demonstrate end-to-end Product Management, Technical Business Analysis, and Applied Systems Engineering capability—translating messy local domain rules into a deterministic, zero-cost production prototype.

## 3. Target Users & Stakeholders
* **Primary Persona (Newcomer Traveler):** Unfamiliar with Dhaka bus operators, Bengali signage, and fare norms; accesses the app on mobile data immediately upon arrival.
* **Secondary Persona (Daily Commuter / Student):** Needs quick 1-transfer routing and Student Half-Pass fare verification.

## 4. Business Rules & Domain Constraints
* **BR-01 (Official Fare Baseline & Universal Minimum Floor):** Non-AC diesel city bus fares follow BRTA's September 2026 tariff (**Tk 2.70/km**, universal minimum payable fare **Tk 10** for all passengers); DTCA minibus fares follow **Tk 2.60/km** (also subject to the universal **Tk 10** minimum payable floor).
* **BR-02 (Street Cash Rounding Norm):** Because conductors rarely carry Tk 1–2 change, the system must display both the **exact BRTA chart fare** (nearest Tk 1) and the **expected street cash range** rounded to the nearest **Tk 5** increment (e.g., `Tk 32.5` -> `BRTA: ৳33 | Expected Cash: ৳30–৳35`).
* **BR-03 (Student Half-Pass & Schedule Rule):** Toggleable 50% discount calculated as `max(10, round(fare * 0.5))` (universal **Tk 10** minimum floor for everyone, never `Tk 5`). Valid **Sunday–Thursday, 7:00 AM–8:00 PM** (excluding Fridays, Saturdays, and government holidays); surfaced as a clear policy notice in API responses and UI without blocking off-hours or weekend demo testing.
* **BR-04 (Hybrid Data Grounding):** Core corridor checkpoints and fares must be anchored in the official BRTA Dhaka Metro Fare Chart (`verified_brta`), enriched with open-source bus operator lists and OpenStreetMap coordinates.
* **BR-05 (Zero Infrastructure Cost):** Must run entirely on `$0` open-source/public services (FastAPI, NetworkX, Leaflet.js, OpenStreetMap, OSRM, Vercel Hobby Tier) with zero paid API keys.
* **BR-06 (Runtime & Deployment Environment):** All local Python scripts and `pytest` runs must execute in the `dhaka-route` Anaconda environment (`conda run -n dhaka-route ...` or activated `dhaka-route`), while `requirements.txt` is kept updated for Vercel deployment.

## 5. Success Metrics (KPIs)
* **Route Accuracy:** 100% match against official BRTA stop sequences across 20 benchmark arrival-to-hub test journeys.
* **Performance:** End-to-end route + fare + map response under **1.5 seconds**.
* **Mobile Usability:** Full single-screen usability on `375px` mobile viewports with a high-contrast bilingual **"Show Conductor"** drop-off card.
