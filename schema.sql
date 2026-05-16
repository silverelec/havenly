-- Havenly database schema
-- Run against the 'havenly' database after enabling PostGIS.
-- Order matters: extensions first, then tables, then indexes.

-- ── Extensions ────────────────────────────────────────────────────────────────
CREATE EXTENSION IF NOT EXISTS postgis;

-- ── postal_centroids ──────────────────────────────────────────────────────────
-- Canada Post FSA centroid lookup.  Postal codes normalised: no space, uppercase.
CREATE TABLE IF NOT EXISTS postal_centroids (
    postal_code VARCHAR(7)   NOT NULL PRIMARY KEY,  -- e.g. V6B1A1
    fsa         VARCHAR(3)   NOT NULL,               -- first 3 chars e.g. V6B
    lat         FLOAT        NOT NULL,
    lng         FLOAT        NOT NULL,
    city        VARCHAR(100)
);

CREATE INDEX IF NOT EXISTS idx_centroids_fsa ON postal_centroids(fsa);

-- ── poi_points ────────────────────────────────────────────────────────────────
-- Points of interest from OpenStreetMap (Overpass API).
-- category matches the keys in scoring/weights.py:
--   groceries | dining | nightlife | schools | childcare | health | recreation | parks
CREATE TABLE IF NOT EXISTS poi_points (
    id           SERIAL       PRIMARY KEY,
    name         VARCHAR(255),
    category     VARCHAR(50)  NOT NULL,
    lat          FLOAT        NOT NULL,
    lng          FLOAT        NOT NULL,
    geom         GEOMETRY(Point, 4326) NOT NULL,
    source       VARCHAR(20)  DEFAULT 'osm',
    last_updated DATE         DEFAULT CURRENT_DATE
);

-- GiST index on geom is critical — ST_DWithin queries won't be usable without it.
CREATE INDEX IF NOT EXISTS idx_poi_geom     ON poi_points USING GIST(geom);
CREATE INDEX IF NOT EXISTS idx_poi_category ON poi_points(category);

-- ── transit_stops ─────────────────────────────────────────────────────────────
-- Bus stops and SkyTrain stations from TransLink + BC Transit GTFS feeds.
-- route_type: 0=Tram/LRT, 1=Subway/SkyTrain, 3=Bus (standard GTFS encoding)
CREATE TABLE IF NOT EXISTS transit_stops (
    stop_id    VARCHAR(50)  NOT NULL PRIMARY KEY,
    stop_name  VARCHAR(255),
    route_type INT          NOT NULL DEFAULT 3,
    lat        FLOAT        NOT NULL,
    lng        FLOAT        NOT NULL,
    geom       GEOMETRY(Point, 4326) NOT NULL,
    source     VARCHAR(20)  DEFAULT 'gtfs'
);

CREATE INDEX IF NOT EXISTS idx_transit_geom ON transit_stops USING GIST(geom);
CREATE INDEX IF NOT EXISTS idx_transit_type ON transit_stops(route_type);

-- ── crime_stats ───────────────────────────────────────────────────────────────
-- FSA-level crime rates from Statistics Canada Table 35-10-0177-01.
-- rate_per_100k: incidents per 100,000 residents in the FSA for that year.
CREATE TABLE IF NOT EXISTS crime_stats (
    fsa            VARCHAR(3)   NOT NULL,
    incident_type  TEXT         NOT NULL,
    rate_per_100k  FLOAT        NOT NULL,
    year           INT          NOT NULL,
    PRIMARY KEY (fsa, incident_type, year)
);

CREATE INDEX IF NOT EXISTS idx_crime_fsa  ON crime_stats(fsa);
CREATE INDEX IF NOT EXISTS idx_crime_year ON crime_stats(year);

-- ── fsa_scores ────────────────────────────────────────────────────────────────
-- Pre-computed neighbourhood scores per full postal code. Written by tools/score_fsa.py
-- after every ETL run. Picked up directly by /api/picks and cached by /api/scan.
CREATE TABLE IF NOT EXISTS fsa_scores (
    postal_code      VARCHAR(6)   NOT NULL PRIMARY KEY,  -- e.g. V5C0L5
    fsa              VARCHAR(3)   NOT NULL,               -- first 3 chars, e.g. V5C
    city             VARCHAR(100),
    lat              FLOAT        NOT NULL,
    lng              FLOAT        NOT NULL,
    transit_score    INT          NOT NULL,
    groceries_score  INT          NOT NULL,
    dining_score     INT          NOT NULL,
    nightlife_score  INT          NOT NULL,
    schools_score    INT          NOT NULL,
    childcare_score  INT          NOT NULL,
    health_score     INT          NOT NULL,
    recreation_score INT          NOT NULL,
    parks_score      INT          NOT NULL,
    safety_score     INT          NOT NULL,
    solo_score       INT          NOT NULL,
    family_score     INT          NOT NULL,
    couple_score     INT          NOT NULL,
    retiree_score    INT          NOT NULL,
    overall_score    INT          NOT NULL,
    computed_at      TIMESTAMP    NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_fsa_scores_fsa          ON fsa_scores(fsa);
-- One index per persona so ORDER BY {persona}_score DESC on a city filter is a single index scan.
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_solo    ON fsa_scores(city, solo_score    DESC);
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_family  ON fsa_scores(city, family_score  DESC);
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_couple  ON fsa_scores(city, couple_score  DESC);
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_retiree ON fsa_scores(city, retiree_score DESC);

-- ── postal_geocache ───────────────────────────────────────────────────────────
-- Persisted geocoding results for 6-char BC postal codes.
-- source: 'nominatim' = precise coordinate from Nominatim API
--         'fsa_fallback' = FSA centroid used when Nominatim was unavailable
-- No TTL: postal code coordinates are stable. Populated on-demand by /api/scan.
CREATE TABLE IF NOT EXISTS postal_geocache (
    postal_code  VARCHAR(6)        NOT NULL PRIMARY KEY,
    lat          DOUBLE PRECISION  NOT NULL,
    lng          DOUBLE PRECISION  NOT NULL,
    fsa          CHAR(3)           NOT NULL,
    source       VARCHAR(20)       NOT NULL,
    created_at   TIMESTAMPTZ       DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_geocache_fsa ON postal_geocache(fsa);
