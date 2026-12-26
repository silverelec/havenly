# Havenly

Havenly scores British Columbia neighbourhoods by postal code. Enter a code, pick the kind of household you are, and get a 0–100 score across ten categories, weighted for that household.

## What it does

- **Scan:** scores one postal code across transit, groceries, dining, nightlife, schools, childcare, health, recreation, parks and safety.
- **Personas:** family, solo, couple and retiree. Each weights the categories differently (see [`api/scoring/weights.py`](api/scoring/weights.py)).
- **Top picks:** the five highest-scoring postal codes in a city, for Metro Vancouver cities and Abbotsford.
- **Compare:** not built yet.

## How scoring works

Each category counts what lies within a set radius of the postal code. For shops and services, closer places count for more. Rail and SkyTrain stops count three times as much as bus stops. The count goes on a curve:

```
score = min(70 × ln(count + 1) / ln(expected + 1), 100)
```

Reaching the expected count for a category scores 70. Safety is different: it comes from violent and property crime rates. These are published for metropolitan areas, so every postal code in the same area gets the same rates.

The scores are a rough guide, not advice on where to buy or rent.

## Stack

- **Frontend:** Next.js 16, React 19, TypeScript
- **API:** FastAPI, asyncpg
- **Database:** PostgreSQL with PostGIS
- **Data pipeline:** Python scripts in [`tools/`](tools/)

## Setup

You need Python 3.11, Node.js 20.9 or later, and PostgreSQL with the PostGIS extension.

### 1. Database

```bash
createdb -U postgres havenly
psql -U postgres -d havenly -f schema.sql
```

Create two files, `.env` in the project root (used by the data pipeline) and `api/.env` (used by the API), each containing:

```
DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@localhost:5432/havenly
```

### 2. Data

Two inputs are not included in this repository:

- **Postal codes:** save a CSV as `data/CanadianPostalCodes202403.csv` with the columns `POSTAL_CODE`, `CITY`, `PROVINCE_ABBR`, `LATITUDE` and `LONGITUDE`.
- **Transit feeds:** put GTFS zip files (for example from TransLink or BC Transit) in `data/gtfs/`.

Then run the pipeline in this order:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r tools/requirements.txt

python tools/load_postal_codes.py
python tools/fetch_osm_pois.py
python tools/fetch_gtfs_transit.py
python tools/fetch_statscan_crime.py
python tools/load_to_postgres.py
python tools/score_fsa.py
```

### 3. API

With the same virtual environment active:

```bash
pip install -r api/requirements.txt
cd api
uvicorn main:app --reload --port 8000
```

### 4. Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. The frontend calls the API at `http://localhost:8000`; set `NEXT_PUBLIC_API_URL` in `frontend/.env.local` to change that.

## Tests

From the project root, with both requirements files installed:

```bash
pip install pytest
python -m pytest tests
```

## API

| Endpoint | Example |
| --- | --- |
| Scan a postal code | `GET /api/scan?postal=V6B1A1&persona=solo` |
| Top picks for a city | `GET /api/picks?city=burnaby&persona=family` |
| Health check | `GET /api/health` |

The API has no rate limit. Add one before exposing it publicly. It also calls the public [Nominatim](https://operations.osmfoundation.org/policies/nominatim/) service, which limits how heavily it may be used.

## Data sources

- Points of interest: © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, available under the ODbL
- Crime statistics: Statistics Canada, table 35-10-0177-01
- Transit stops: GTFS feeds from the transit operators

Each source has its own terms.

## Licence

The source code is released under the [MIT Licence](LICENSE). The licence does not cover third-party data or the icon images.
