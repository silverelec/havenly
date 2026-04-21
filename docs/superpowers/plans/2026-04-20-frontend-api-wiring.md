# Frontend → API Wiring Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace all mock data calls in the Next.js frontend with real FastAPI calls, and fix a schools icon bug in the backend.

**Architecture:** A new `frontend/lib/api.ts` module centralises all HTTP calls to the FastAPI backend. Both the scan result page and the picks page are Next.js server components — they `fetch()` the API at render time. The 24-hour `next: { revalidate }` cache matches the backend ETL cadence so repeated visits are fast without stale data.

**Tech Stack:** Next.js 16 App Router (server components), FastAPI, `NEXT_PUBLIC_API_URL` env var already set in `frontend/.env.local`.

---

## File Map

| Action | File | Change |
|---|---|---|
| Create | `frontend/lib/api.ts` | New API client — `fetchScan`, `fetchPicks` |
| Modify | `frontend/app/scan/[postal]/page.tsx` | Replace `getMockScan` with `fetchScan` |
| Modify | `frontend/app/picks/[city]/page.tsx` | Replace `getMockPicks` with `fetchPicks` |
| Modify | `api/routers/scan.py` | Fix schools icon from `transit.png` → `school.png` |

`frontend/lib/mockData.ts` is **not deleted** — it stays for local reference/fallback during development.

---

## Task 1: Fix backend schools icon bug

**Files:**
- Modify: `api/routers/scan.py:26`

- [ ] **Step 1: Open the file and find the bad icon**

In `api/routers/scan.py`, line 26, the `schools` category has `"icon": "transit.png"`. This is wrong — it falls through from a missing Schools entry in the icon mapping.

- [ ] **Step 2: Fix the icon reference**

Change:
```python
    {"id": "schools",     "name": "Schools",                         "icon": "transit.png"},
```
To:
```python
    {"id": "schools",     "name": "Schools",                         "icon": "school.png"},
```

Also fix `childcare` — it uses `"family.png"` but the design uses `"family.png"` which is actually the logo. Leave `childcare` as-is for now since there's no dedicated childcare icon in the set.

- [ ] **Step 3: Commit**

```bash
git add api/routers/scan.py
git commit -m "fix: use school.png icon for Schools category"
```

---

## Task 2: Create `frontend/lib/api.ts`

**Files:**
- Create: `frontend/lib/api.ts`

This module is the single place all backend communication lives. Pages import from here — nothing else talks to the API directly.

- [ ] **Step 1: Create the file**

```typescript
import type { ScanResult, PickItem, Persona } from './types';

const BASE = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000';

export async function fetchScan(
  postal: string,
  persona: Persona,
): Promise<ScanResult | null> {
  try {
    const res = await fetch(
      `${BASE}/api/scan?postal=${encodeURIComponent(postal)}&persona=${persona}`,
      { next: { revalidate: 86400 } },
    );
    if (!res.ok) return null;
    return res.json() as Promise<ScanResult>;
  } catch {
    return null;
  }
}

export async function fetchPicks(
  city: string,
  persona: Persona,
): Promise<PickItem[]> {
  try {
    const res = await fetch(
      `${BASE}/api/picks?city=${encodeURIComponent(city)}&persona=${persona}`,
      { next: { revalidate: 86400 } },
    );
    if (!res.ok) return [];
    return res.json() as Promise<PickItem[]>;
  } catch {
    return [];
  }
}
```

- [ ] **Step 2: Verify TypeScript compiles**

```bash
cd frontend && npx tsc --noEmit
```

Expected: no errors.

- [ ] **Step 3: Commit**

```bash
git add frontend/lib/api.ts
git commit -m "feat: add API client module with fetchScan and fetchPicks"
```

---

## Task 3: Wire scan page to real API

**Files:**
- Modify: `frontend/app/scan/[postal]/page.tsx`

Replace the two `getMockScan()` calls (one in `generateMetadata`, one in the page body) with `fetchScan()`.

- [ ] **Step 1: Replace the full file contents**

```typescript
import type { Metadata } from 'next';
import type { Persona } from '@/lib/types';
import { fetchScan } from '@/lib/api';
import ScanWidget from '@/components/ScanWidget';
import ScoreCard from '@/components/ScoreCard';
import styles from '../../scan.module.css';

export async function generateMetadata(props: PageProps<'/scan/[postal]'>): Promise<Metadata> {
  const { postal } = await props.params;
  const { persona = 'solo' } = await props.searchParams ?? {};
  const result = await fetchScan(postal, String(persona) as Persona);
  if (!result) return { title: 'Havenly' };
  return {
    title: `${result.neighbourhood} · ${result.overall_score}/100 — Havenly`,
    description: result.verdict,
    openGraph: {
      title: `${result.neighbourhood} scores ${result.overall_score}/100 — Havenly`,
      description: result.verdict,
      url: `https://havenly.ca/${postal.replace(/\s/g, '')}?persona=${persona}`,
    },
  };
}

export default async function ScanResultPage(props: PageProps<'/scan/[postal]'>) {
  const { postal } = await props.params;
  const { persona = 'solo' } = await props.searchParams ?? {};
  const personaVal = String(persona) as Persona;

  const result = await fetchScan(postal, personaVal);

  return (
    <div className={styles.page}>
      <ScanWidget initialPostal={postal} initialPersona={personaVal} />
      {result ? (
        <>
          <ScoreCard result={result} />
          <div className={styles.footer}>Powered by open source data · Updated monthly</div>
        </>
      ) : (
        <div className={styles.emptyState}>
          <div className={styles.emptyIcon}>🔍</div>
          <div className={styles.emptyTitle}>No data for {postal}</div>
          <p className={styles.emptyDesc}>
            We don&apos;t have data for this postal code yet — it may be outside BC or not yet
            in our database. Try V6B 1A1 (Downtown Vancouver) or V5K 0A1 (East Vancouver).
          </p>
        </div>
      )}
    </div>
  );
}
```

- [ ] **Step 2: Verify TypeScript**

```bash
cd frontend && npx tsc --noEmit
```

Expected: no errors.

- [ ] **Step 3: Smoke test with the dev server**

In one terminal:
```bash
cd api && uvicorn main:app --reload --port 8000
```

In another:
```bash
cd frontend && npm run dev
```

Visit `http://localhost:3000/scan/V6B1A1?persona=solo`.

Expected: Real scorecard renders. No mock neighbourhood name ("Downtown Vancouver · V6B" should come from the API, city pulled from `postal_centroids`).

If the backend DB is not seeded yet, `fetchScan` returns `null` and the "No data" fallback shows — that is correct behaviour.

- [ ] **Step 4: Commit**

```bash
git add frontend/app/scan/\[postal\]/page.tsx
git commit -m "feat: wire scan page to real API, add OG meta tags"
```

---

## Task 4: Wire picks page to real API

**Files:**
- Modify: `frontend/app/picks/[city]/page.tsx`

Replace `getMockPicks()` with `fetchPicks()`.

- [ ] **Step 1: Replace the full file contents**

```typescript
import type { Metadata } from 'next';
import type { Persona } from '@/lib/types';
import { CITIES, PERSONAS } from '@/lib/types';
import { fetchPicks } from '@/lib/api';
import PicksClient from './PicksClient';

export async function generateMetadata(props: PageProps<'/picks/[city]'>): Promise<Metadata> {
  const { city } = await props.params;
  const display = city.charAt(0).toUpperCase() + city.slice(1).replace(/-/g, ' ');
  return {
    title: `Our Picks · ${display} — Havenly`,
    description: `Top-rated BC neighbourhoods in ${display} by lifestyle persona.`,
  };
}

export default async function PicksPage(props: PageProps<'/picks/[city]'>) {
  const { city } = await props.params;
  const { persona = 'family' } = await props.searchParams ?? {};
  const personaVal = String(persona) as Persona;

  const picks = await fetchPicks(city, personaVal);

  return (
    <PicksClient
      city={city}
      persona={personaVal}
      picks={picks}
      cities={CITIES}
      personas={PERSONAS}
    />
  );
}
```

- [ ] **Step 2: Verify TypeScript**

```bash
cd frontend && npx tsc --noEmit
```

Expected: no errors.

- [ ] **Step 3: Smoke test**

With both servers running (from Task 3), visit `http://localhost:3000/picks/vancouver?persona=family`.

Expected: Top 5 list renders from real DB. If DB not seeded, renders an empty list (PicksClient handles empty `picks` array — no crash).

- [ ] **Step 4: Commit**

```bash
git add frontend/app/picks/\[city\]/page.tsx
git commit -m "feat: wire picks page to real API"
```

---

## Manual steps after code changes (not automated)

These require real credentials and infra — do these yourself:

### A. Run ETL to populate the database

```bash
# From project root with DB running and .env set:
cd tools
python fetch_osm_pois.py       # ~10-20 min, BC bounding box
python fetch_gtfs_transit.py   # downloads TransLink + BC Transit GTFS
python fetch_statscan_crime.py # StatCan FSA crime data
python load_postal_centroids.py
python load_to_postgres.py
python score_fsa.py            # populates fsa_scores table
```

### B. Deploy

| Service | What to deploy | Env var needed |
|---|---|---|
| Railway or Render | FastAPI (`api/`) | `DATABASE_URL` |
| Vercel | Next.js (`frontend/`) | `NEXT_PUBLIC_API_URL` = Railway/Render URL |

Update `api/main.py` CORS `allow_origins` to include the Vercel production URL before deploying.

---

*Plan written: 2026-04-20*
