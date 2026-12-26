# Havenly — Design Reference (LOCKED)

> **Status:** Design locked 2026-04-03. This file is the single source of truth for building the application.

---

## 1. Product Summary

| Field | Value |
|---|---|
| **Name** | Havenly |
| **Tagline** | BC Neighbourhood Intelligence |
| **Domain target** | havenly.ca |
| **Scope** | British Columbia only (v1) |
| **Audience** | Public-facing polished product — shareable links, no login required |
| **Purpose** | Enter a BC postal code → get a persona-weighted livability score across 10 categories |

---

## 2. Tech Stack

| Layer | Technology | Hosting |
|---|---|---|
| Frontend | Next.js (React) | Vercel |
| Backend API | FastAPI (Python) | Railway or Render |
| Database | PostgreSQL + PostGIS | Railway or Render |
| ETL pipeline | Python scripts in `tools/` | Run manually or cron |

---

## 3. Architecture

**Approach:** On-demand scoring against a pre-loaded PostGIS database. No live API calls at query time.

### Request flow (per scan)
1. User enters BC postal code + selects persona → hits Next.js frontend
2. Frontend calls `GET /api/scan?postal=V6B1A1&persona=solo`
3. FastAPI looks up postal code → lat/lng from `postal_centroids` table
4. PostGIS spatial queries count POIs within radius per category
5. Scoring engine applies persona weight profile → computes 10 category scores + overall
6. Returns JSON → Next.js renders scorecard

### Why pre-loaded database (not live API)
- OpenStreetMap Overpass API is slow (2–8s) and rate-limited under load
- Neighbourhood data changes rarely (monthly refresh is more than sufficient)
- Database queries return in ~200–300ms → instant UX
- No external dependencies at query time → reliable

---

## 4. Data Sources (all free / open source)

| Source | What it provides | Refresh |
|---|---|---|
| OpenStreetMap (Overpass API) | POIs: cafes, restaurants, parks, schools, hospitals, rec centres, gyms, libraries, daycares | Monthly |
| TransLink & BC Transit (GTFS feeds) | Bus stops, SkyTrain stations, West Coast Express — locations and route metadata | Monthly |
| Statistics Canada | Crime incident rates by FSA, census demographics | Annually |
| Canada Post FSA data | Postal code → lat/lng centroid lookup table | As needed |

---

## 5. Database Schema

### `postal_centroids`
| Column | Type | Notes |
|---|---|---|
| postal_code | VARCHAR(7) | e.g. `V6B 1A1` |
| fsa | VARCHAR(3) | First 3 chars e.g. `V6B` |
| lat | FLOAT | Centroid latitude |
| lng | FLOAT | Centroid longitude |
| city | VARCHAR | e.g. `Vancouver` |

### `poi_points`
| Column | Type | Notes |
|---|---|---|
| id | SERIAL | Primary key |
| name | VARCHAR | POI name |
| category | VARCHAR | See category list below |
| lat | FLOAT | |
| lng | FLOAT | |
| geom | GEOMETRY(Point, 4326) | PostGIS spatial column — indexed |
| source | VARCHAR | `osm`, `gtfs`, etc. |
| last_updated | DATE | |

### `transit_stops`
| Column | Type | Notes |
|---|---|---|
| stop_id | VARCHAR | GTFS stop_id |
| stop_name | VARCHAR | |
| route_type | INT | 0=Tram, 1=Subway/SkyTrain, 3=Bus |
| lat | FLOAT | |
| lng | FLOAT | |
| geom | GEOMETRY(Point, 4326) | Indexed |

### `crime_stats`
| Column | Type | Notes |
|---|---|---|
| fsa | VARCHAR(3) | Forward Sortation Area |
| incident_type | VARCHAR | Category of crime |
| rate_per_100k | FLOAT | Incidents per 100k residents |
| year | INT | |

---

## 6. Scoring Model

### 10 Categories + Search Radii

| # | Category | OSM tags / data source | Radius |
|---|---|---|---|
| 1 | Transit & Mobility | `transit_stops` table (bus + SkyTrain) | 500m |
| 2 | Groceries & Errands | `shop=supermarket`, `shop=convenience`, `amenity=pharmacy` | 800m |
| 3 | Dining & Cafes | `amenity=restaurant`, `amenity=cafe`, `amenity=fast_food` | 500m |
| 4 | Nightlife & Entertainment | `amenity=bar`, `amenity=nightclub`, `amenity=cinema`, `amenity=theatre` | 500m |
| 5 | Schools | `amenity=school` (K-12, public + private, French immersion) | 1.5km |
| 6 | Childcare | `amenity=childcare`, `amenity=kindergarten` | 1km |
| 7 | Health & Medical | `amenity=hospital`, `amenity=clinic`, `amenity=doctors`, `amenity=dentist` | 2km |
| 8 | Recreation, Fitness & Libraries | `leisure=fitness_centre`, `amenity=community_centre`, `amenity=library`, `leisure=sports_centre` | 1km |
| 9 | Parks & Green Space | `leisure=park`, `leisure=nature_reserve`, `leisure=dog_park` | 1km |
| 10 | Safety | `crime_stats` table — FSA-level crime rate (inverted: lower crime = higher score) | FSA |

### Scoring formula per category
```
raw_score = min(poi_count / expected_count, 1.0) * 100
```
`expected_count` is a calibrated baseline per category (e.g. 3 grocery stores = 100 for groceries). Tuned against known neighbourhoods.

### Persona Weight Profiles

| Category | Family | Solo | Couple | Retiree |
|---|---|---|---|---|
| Transit & Mobility | 10% | 15% | 15% | 15% |
| Groceries & Errands | 15% | 10% | 10% | 20% |
| Dining & Cafes | 5% | 20% | 20% | 10% |
| Nightlife & Entertainment | 0% | 20% | 15% | 0% |
| Schools | 20% | 0% | 0% | 0% |
| Childcare | 15% | 0% | 0% | 0% |
| Health & Medical | 10% | 10% | 10% | 25% |
| Recreation, Fitness & Libraries | 5% | 15% | 15% | 15% |
| Parks & Green Space | 10% | 5% | 10% | 5% |
| Safety | 10% | 5% | 5% | 10% |
| **Total** | **100%** | **100%** | **100%** | **100%** |

### Score colour thresholds
- **Green** — 70 and above
- **Amber** — 40 to 69
- **Red** — below 40

---

## 7. Pages & Navigation

### Sidebar navigation
```
TOOLS
  🗺  Scan Neighbourhood       (active by default)
  🏆  Our Picks                (NEW badge)
  ⚖️  Compare Areas

INFO
  ℹ️  About
```

---

### Page 1 — Scan Neighbourhood

**URL:** `/` and `/scan/[postal]?persona=[family|solo|couple|retiree]`

**Unified scan widget** (purple gradient card):
- Top row: postal code input field + "Scan →" button
- Divider: "I am a..."
- Bottom row: 4 persona cards (Family, Solo, Couple, Retiree) with 3D icon + name + short desc
- Persona cards: unselected = translucent white on purple; selected = solid white card with purple text

**4 stat highlight cards** (after widget):
- Overall Score, Transit, Safety, Dining — top performers surfaced

**Bottom two-column grid:**
- Left — Category Breakdown table: icon + category name + score bar (colour coded) + numeric score + annotation (e.g. "SkyTrain station 350m")
- Right — Hero panel:
  - Ring chart (SVG conic gradient, purple) with score in centre
  - Neighbourhood name + postal code
  - Verdict blurb (1–2 sentence plain language summary)
  - "Score by Persona" — 4 rows (Family/Solo/Couple/Retiree) with mini bars + scores; active persona highlighted with left accent border + accent-light background
  - "Copy shareable link" button → `havenly.ca/V6B1A1?persona=solo`

**Footer note:** "Powered by open source data · Updated monthly"

---

### Page 2 — Our Picks

**URL:** `/picks/[city]?persona=[family|solo|couple|retiree]`

**Filter bar** (single card):
- City dropdown: Vancouver, Richmond, Burnaby, Surrey, North Vancouver, Coquitlam, New Westminster, Langley, Delta, Abbotsford
- Persona mini selector: 4 compact cards (icon + name) — selecting either filter updates the results label live

**Results label:** "Top 5 for [Persona] · [City]"

**Top 5 neighbourhood cards** (vertical list):
- Rank badge (#1 gold, #2 silver, #3 bronze, #4–5 grey)
- Neighbourhood name + postal prefix
- Lifestyle tags (3 emoji tags e.g. "🚇 SkyTrain", "🏖️ Beach access")
- Persona score badge (icon + score for selected persona)
- Overall score ring (small conic gradient circle)

> **v1 note:** Our Picks data is curated/static per city. In v2, dynamically computed from the scoring engine for all FSAs.

---

### Page 3 — Compare Areas *(v2)*

**URL:** `/compare?a=[postal]&b=[postal]&persona=[persona]`

**v1:** Placeholder page showing planned feature with description and bullet points.

**v2 planned features:**
- Enter two BC postal codes + select a persona
- Side-by-side category breakdown table with winner highlighted per row
- Overall winner verdict
- Shareable comparison link

---

### Page 4 — About

**URL:** `/about`

Single page combining:
- "How it works" — plain language explanation of scoring and persona weighting
- "Data sources" — OpenStreetMap, TransLink GTFS, Statistics Canada, Canada Post FSA data, each with icon and description
- Footer: "Powered by open source data · All sources publicly available and free"

---

## 8. URL Structure

| Route | Description |
|---|---|
| `/` | Landing page — Scan |
| `/scan/[postal]?persona=solo` | Shareable scan result |
| `/picks/[city]?persona=family` | Our Picks for a city + persona |
| `/compare?a=[postal]&b=[postal]&persona=couple` | Compare two postcodes (v2) |
| `/about` | About page |

Postal codes in URLs are normalised to uppercase, no space: `V6B1A1`.

---

## 9. UI Design

### Visual style
- Inspired by clean SaaS analytics dashboards
- Card-based layout with consistent 14px border-radius
- Purple/indigo accent: `#6366f1` → `#8b5cf6` gradient
- Full dark mode via CSS custom properties (`data-theme="dark"` on `<html>`)

### Layout
- Fixed left sidebar (228px) + main content area
- Topbar: page title + subtitle + dark mode toggle + Share button
- Content area scrolls independently

### Colour tokens
```css
--accent:       #6366f1   /* primary purple */
--accent2:      #8b5cf6   /* secondary purple */
--accent-light: #eef2ff   /* tinted background for selected states */
--green:        #10b981   /* score 70+ */
--amber:        #f59e0b   /* score 40–69 */
--red:          #ef4444   /* score < 40 */
```

### Scan widget
- Background: `linear-gradient(135deg, #6366f1, #8b5cf6)`
- Shadow: `0 8px 32px rgba(99,102,241,0.28)`
- Postal input: `rgba(255,255,255,0.18)` glass effect

### Icon white background fix
All icons have white backgrounds (not transparent PNGs). Fix applied via CSS blend modes:
```css
/* On light backgrounds — white disappears */
img.icon { mix-blend-mode: multiply; }

/* On dark backgrounds — black disappears */
[data-theme="dark"] img.icon { mix-blend-mode: screen; }

/* Exception: icon on white/active card — render normally */
.persona-card.active img { mix-blend-mode: normal; }
```
> **Long-term fix:** Export all icon PNGs with transparent backgrounds. The blend mode trick works but `screen` in dark mode is imperfect.

---

## 10. Icon Mapping

All icons live in `icons/` at the project root. In Next.js, copy to `public/icons/` and reference as `/icons/<filename>.png`.

| UI element | Filename |
|---|---|
| Logo / Family persona | `main logo (2).png` |
| Solo persona | `single persona.png` |
| Couple persona | `couple persona.png` |
| Retiree persona | `retiree persona.png` |
| Scan nav item + search widget | `Scan icon.png` |
| Our Picks nav item | `Top Neighbourhoods.png` |
| Compare Areas nav item | `Compare areas.png` |
| About nav item | `how it works.png` |
| Dark mode toggle button | `dark mode.png` |
| Postal code input | `postal code.png` |
| Transit & Mobility category | `subway.png` |
| Groceries & Errands category | `grocery.png` |
| Dining & Cafes category | `dining.png` |
| Nightlife & Entertainment category | `nightlife.png` |
| Health & Medical category | `hospital.png` |
| Recreation, Fitness & Libraries category | `recreation.png` |
| Parks & Green Space category | `Park.png` |
| Safety category | `safety.png` |

> **Missing icon:** No dedicated "Family" persona icon in the set. Currently using `main logo (2).png` (house with family). Add a dedicated family persona icon to `icons/` if available.

---

## 11. ETL Pipeline (tools/)

Run monthly. Scripts go in `tools/`:

```
tools/
  fetch_osm_pois.py         # Pull all BC POIs from Overpass API by bounding box
  fetch_gtfs_transit.py     # Download TransLink + BC Transit GTFS zip feeds
  fetch_statscan_crime.py   # Pull FSA crime stats from Statistics Canada open data
  load_postal_centroids.py  # Load Canada Post FSA centroid CSV into postgres
  load_to_postgres.py       # Upsert all fetched data into PostGIS tables
```

### BC bounding box for OSM queries
```
south: 48.30, north: 56.00, west: -139.05, east: -114.05
```
Filter to Metro Vancouver / BC interior cities as needed for v1.

### GTFS sources
- TransLink (Metro Vancouver): `https://www.translink.ca/about-us/doing-business-with-translink/app-developer-resources/gtfs`
- BC Transit: `https://www.bcregulator.gov.bc.ca/gtfs` (or direct GTFS endpoint)

---

## 12. API Endpoints (FastAPI)

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/scan` | `?postal=V6B1A1&persona=solo` → returns full scorecard JSON |
| GET | `/api/picks` | `?city=vancouver&persona=family` → returns top 5 neighbourhood list |
| GET | `/api/health` | Health check |

### Scan response shape (JSON)
```json
{
  "postal": "V6B 1A1",
  "fsa": "V6B",
  "neighbourhood": "Downtown Vancouver",
  "city": "Vancouver",
  "lat": 49.2827,
  "lng": -123.1207,
  "persona": "solo",
  "overall_score": 74,
  "verdict": "Great for solo living. Excellent transit and dining. Safety and green space are the weak spots.",
  "categories": [
    {
      "id": "transit",
      "name": "Transit & Mobility",
      "icon": "subway.png",
      "score": 88,
      "colour": "green",
      "annotation": "SkyTrain station 350m away"
    }
    // ... 9 more
  ],
  "persona_scores": {
    "family": 62,
    "solo": 74,
    "couple": 71,
    "retiree": 58
  }
}
```

---

## 13. Shareable Links

Format: `havenly.ca/V6B1A1?persona=solo`

- Postal code: uppercase, no space
- Persona: lowercase (`family`, `solo`, `couple`, `retiree`)
- No login required to view
- Next.js SSR pre-renders the scorecard server-side for clean social previews (Open Graph meta tags with score + neighbourhood name)

---

## 14. Development Notes

### Local icon serving (mockup only)
```bash
# From project root — serves icons at http://localhost:8765/icons/
python -m http.server 8765 --bind 127.0.0.1
```

### Production icons (Next.js)
Copy `icons/` → `public/icons/`. Reference as `/icons/subway.png` etc.

### Environment variables (.env)
```
DATABASE_URL=postgresql://user:pass@host:5432/havenly
```

### Recommended folder structure
```
/
├── icons/                    # 3D icon assets (source)
├── tools/                    # Python ETL scripts
│   ├── fetch_osm_pois.py
│   ├── fetch_gtfs_transit.py
│   ├── fetch_statscan_crime.py
│   ├── load_postal_centroids.py
│   └── load_to_postgres.py
├── workflows/                # Markdown SOPs for running ETL
├── frontend/                 # Next.js app
│   ├── public/icons/         # Icons served statically
│   ├── app/                  # Next.js app router pages
│   │   ├── page.tsx          # / → Scan page
│   │   ├── scan/[postal]/    # Shareable scan result
│   │   ├── picks/[city]/     # Our Picks
│   │   ├── compare/          # Compare (v2)
│   │   └── about/            # About
│   └── components/
│       ├── ScanWidget.tsx
│       ├── ScoreCard.tsx
│       ├── CategoryBreakdown.tsx
│       ├── HeroScore.tsx
│       ├── PersonaSelector.tsx
│       └── PicksList.tsx
├── api/                      # FastAPI backend
│   ├── main.py
│   ├── routers/
│   │   ├── scan.py
│   │   └── picks.py
│   ├── scoring/
│   │   ├── engine.py         # Applies persona weights, computes overall
│   │   └── weights.py        # Persona weight profiles
│   └── db/
│       ├── connection.py
│       └── queries.py        # PostGIS spatial queries
├── .env
├── design-reference.md       # THIS FILE
└── CLAUDE.md
```

---

*Design locked: 2026-04-03*
