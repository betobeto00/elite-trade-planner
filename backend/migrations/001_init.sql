PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version     INTEGER PRIMARY KEY,
    applied_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS systems (
    id64                        INTEGER PRIMARY KEY,
    name                        TEXT NOT NULL,
    x                           REAL NOT NULL,
    y                           REAL NOT NULL,
    z                           REAL NOT NULL,
    security                    TEXT,
    government                  TEXT,
    primary_economy             TEXT,
    state                       TEXT,
    population                  INTEGER,
    controlling_minor_faction   TEXT,
    controlling_minor_faction_influence REAL,
    controlling_minor_faction_state TEXT,
    needs_permit                INTEGER NOT NULL DEFAULT 0,
    known_permit                INTEGER NOT NULL DEFAULT 0,
    power                       TEXT,
    power_state                 TEXT,
    thargoid_war_state          TEXT,
    source_updated_at           TEXT,
    synced_at                   TEXT NOT NULL,
    raw_json                    TEXT
);

CREATE INDEX IF NOT EXISTS idx_systems_faction ON systems(controlling_minor_faction);
CREATE INDEX IF NOT EXISTS idx_systems_name ON systems(name COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS stations (
    station_key                 TEXT PRIMARY KEY,
    market_id                   INTEGER UNIQUE,
    system_id64                 INTEGER NOT NULL REFERENCES systems(id64) ON DELETE CASCADE,
    name                        TEXT NOT NULL,
    type                        TEXT,
    controlling_minor_faction   TEXT,
    controlling_minor_faction_influence REAL,
    government                  TEXT,
    has_market                  INTEGER NOT NULL DEFAULT 0,
    has_market_data             INTEGER NOT NULL DEFAULT 0,
    has_large_pad               INTEGER NOT NULL DEFAULT 0,
    large_pads                  INTEGER,
    medium_pads                 INTEGER,
    small_pads                  INTEGER,
    distance_to_arrival         REAL,
    is_planetary                INTEGER NOT NULL DEFAULT 0,
    is_player_owned             INTEGER NOT NULL DEFAULT 0,
    is_dssa_carrier             INTEGER NOT NULL DEFAULT 0,
    carrier_name                TEXT,
    carrier_docking_access      TEXT,
    requires_permit             INTEGER NOT NULL DEFAULT 0,
    prohibited_commodities_json TEXT,
    visits_6h                   INTEGER,
    visits_24h                  INTEGER,
    visits_7d                   INTEGER,
    visits_30d                  INTEGER,
    visits_all_time             INTEGER,
    trending_24h                REAL,
    primary_economy             TEXT,
    services_json               TEXT,
    economies_json              TEXT,
    market_updated_at           TEXT,
    market_updated_source       TEXT CHECK (market_updated_source IN ('spansh','edmc','eddn','capi','manual')),
    source_updated_at           TEXT,
    synced_at                   TEXT NOT NULL,
    raw_json                    TEXT,
    UNIQUE(system_id64, name)
);

CREATE INDEX IF NOT EXISTS idx_stations_system ON stations(system_id64);
CREATE INDEX IF NOT EXISTS idx_stations_market ON stations(has_market, controlling_minor_faction);
CREATE INDEX IF NOT EXISTS idx_stations_market_updated ON stations(market_updated_at);
CREATE INDEX IF NOT EXISTS idx_stations_planetary ON stations(has_market, is_planetary);
CREATE INDEX IF NOT EXISTS idx_stations_carrier ON stations(has_market, is_player_owned);

CREATE TABLE IF NOT EXISTS commodities (
    commodity_key  TEXT PRIMARY KEY,
    display_name   TEXT NOT NULL,
    category       TEXT,
    is_mined       INTEGER,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS markets (
    market_id          INTEGER NOT NULL,
    commodity          TEXT NOT NULL,
    buy_price          INTEGER,
    sell_price         INTEGER,
    supply             INTEGER,
    demand             INTEGER,
    category           TEXT,
    quote_updated_at   TEXT NOT NULL,
    source             TEXT NOT NULL CHECK (source IN ('spansh','edmc','eddn','capi','manual')),
    fetched_at         TEXT NOT NULL,
    raw_json           TEXT,
    PRIMARY KEY (market_id, commodity),
    FOREIGN KEY (market_id) REFERENCES stations(market_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_markets_commodity ON markets(commodity);

CREATE TABLE IF NOT EXISTS commander_state (
    commander              TEXT PRIMARY KEY,
    system_name            TEXT,
    system_id64            INTEGER,
    station_name           TEXT,
    market_id              INTEGER,
    x                      REAL,
    y                      REAL,
    z                      REAL,
    ship_type              TEXT,
    ship_id                INTEGER,
    ship_name              TEXT,
    ship_ident             TEXT,
    max_jump_range         REAL,
    fuel_main              REAL,
    fuel_reserve           REAL,
    fuel_capacity_main     REAL,
    fuel_capacity_reserve  REAL,
    cargo_capacity         INTEGER,
    cargo_count            INTEGER,
    credits                INTEGER,
    docked                 INTEGER,
    on_foot                INTEGER,
    event_timestamp        TEXT NOT NULL,
    source                 TEXT NOT NULL CHECK (source IN ('edmc','journal','capi','manual')),
    received_at            TEXT NOT NULL,
    raw_json               TEXT
);

CREATE TABLE IF NOT EXISTS ingest_events (
    event_uid        TEXT PRIMARY KEY,
    commander        TEXT,
    source           TEXT NOT NULL,
    kind             TEXT NOT NULL,
    event_type       TEXT,
    event_timestamp  TEXT,
    payload_json     TEXT NOT NULL,
    received_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ingest_time ON ingest_events(event_timestamp);
CREATE INDEX IF NOT EXISTS idx_ingest_kind ON ingest_events(kind, event_type);

CREATE TABLE IF NOT EXISTS journal_cursors (
    journal_file   TEXT PRIMARY KEY,
    byte_offset    INTEGER NOT NULL DEFAULT 0,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    id                TEXT PRIMARY KEY,
    kind              TEXT NOT NULL,
    status            TEXT NOT NULL CHECK (status IN ('queued','running','done','error','cancelled')),
    params_json       TEXT NOT NULL,
    external_job_id   TEXT,
    result_json       TEXT,
    error             TEXT,
    progress_json     TEXT,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    finished_at       TEXT
);

CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, created_at);

CREATE TABLE IF NOT EXISTS sync_runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    kind          TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('running','done','error')),
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    counts_json   TEXT,
    error         TEXT
);

CREATE TABLE IF NOT EXISTS sim_profiles (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    name             TEXT NOT NULL UNIQUE,
    cargo_capacity   INTEGER,
    max_jump_range   REAL,
    credits          INTEGER,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key         TEXT PRIMARY KEY,
    value_json  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE VIEW IF NOT EXISTS v_station_freshness AS
SELECT
    s.station_key,
    s.market_id,
    s.system_id64,
    s.name AS station_name,
    s.controlling_minor_faction,
    s.has_market,
    s.has_market_data,
    s.has_large_pad,
    CASE
        WHEN s.market_updated_at IS NULL THEN
            (SELECT MAX(m.quote_updated_at) FROM markets m WHERE m.market_id = s.market_id)
        WHEN NOT EXISTS (SELECT 1 FROM markets m WHERE m.market_id = s.market_id) THEN
            s.market_updated_at
        ELSE MAX(
            s.market_updated_at,
            (SELECT MAX(m.quote_updated_at) FROM markets m WHERE m.market_id = s.market_id)
        )
    END AS market_updated_at,
    CASE
        WHEN s.market_updated_at IS NULL THEN
            (SELECT m.source FROM markets m WHERE m.market_id = s.market_id
              ORDER BY m.quote_updated_at DESC LIMIT 1)
        WHEN NOT EXISTS (SELECT 1 FROM markets m WHERE m.market_id = s.market_id) THEN
            s.market_updated_source
        WHEN s.market_updated_at >= (SELECT MAX(m.quote_updated_at) FROM markets m WHERE m.market_id = s.market_id) THEN
            s.market_updated_source
        ELSE
            (SELECT m.source FROM markets m WHERE m.market_id = s.market_id
              ORDER BY m.quote_updated_at DESC LIMIT 1)
    END AS latest_source,
    s.is_planetary,
    s.is_player_owned,
    s.requires_permit
FROM stations s;

CREATE VIEW IF NOT EXISTS v_stations_full AS
SELECT
    st.*,
    sy.name AS system_name,
    sy.x AS system_x,
    sy.y AS system_y,
    sy.z AS system_z,
    sy.security AS system_security,
    sy.government AS system_government,
    sy.state AS system_state,
    sy.population AS system_population,
    sy.primary_economy AS system_primary_economy
FROM stations st
JOIN systems sy ON sy.id64 = st.system_id64;
