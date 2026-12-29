# Modelo de datos — Elite Trade Planner

- **Estado:** esquema implementado en `backend/migrations/001_init.sql` (Fases 1–4); datos reales sincronizados el 2026-12-25 (Fase 3)
- **Motor:** SQLite 3 (archivo local `%LOCALAPPDATA%\EliteTradePlanner\data\app.db`)
- **Anexo:** el módulo Guía de Ingeniería tiene esquema y BD propios en `engineering/` (`%LOCALAPPDATA%\EliteTradePlanner\engineering\engineering.db`); ver [docs/ingenieria/MODELO_DATOS.md](ingenieria/MODELO_DATOS.md)
- **Convenciones:**
  - Fechas/horas en texto ISO 8601 UTC (`YYYY-MM-DDTHH:MM:SSZ` o con milisegundos cuando la fuente los dé).
  - Booleanos como `INTEGER` 0/1.
  - JSON serializado en columnas `*_json`.
  - `source` ∈ `spansh | edmc | eddn | capi | journal | manual`.
  - Migraciones SQL versionadas en `backend/migrations/`; la app aplica pendientes al arrancar.
- **Relacionados:** [Arquitectura](ARQUITECTURA.md), [API](API.md), [Requisitos](REQUISITOS.md), [Brechas](BRECHAS.md), [Herramientas](HERRAMIENTAS.md)

---

## 1. Diagrama entidad-relación (resumen)

```mermaid
erDiagram
    SYSTEMS ||--o{ STATIONS : "contiene"
    STATIONS ||--o{ MARKETS : "tiene (market_id)"
    COMMANDER_STATE ||--o{ INGEST_EVENTS : "recibe"
    JOBS ||--o| SYNC_RUNS : "registra"
    SYSTEMS {
      INTEGER id64 PK
      TEXT name
      REAL x
      REAL y
      REAL z
      TEXT security
      TEXT government
      TEXT state
      TEXT controlling_minor_faction
    }
    STATIONS {
      TEXT station_key PK
      INTEGER market_id UK
      INTEGER system_id64 FK
      TEXT name
      TEXT type
      INTEGER has_market
      INTEGER has_large_pad
      TEXT market_updated_at
    }
    MARKETS {
      INTEGER market_id PK
      TEXT commodity PK
      INTEGER buy_price
      INTEGER sell_price
      INTEGER supply
      INTEGER demand
      TEXT quote_updated_at
      TEXT source
    }
    COMMANDER_STATE {
      TEXT commander PK
      TEXT system_name
      INTEGER system_id64
      TEXT station_name
      INTEGER market_id
      TEXT ship_type
      REAL max_jump_range
      INTEGER cargo_capacity
      INTEGER cargo_count
      INTEGER credits
      TEXT event_timestamp
      TEXT source
    }
    INGEST_EVENTS {
      TEXT event_uid PK
      TEXT commander
      TEXT kind
      TEXT event_type
      TEXT event_timestamp
      TEXT payload_json
    }
    JOBS {
      TEXT id PK
      TEXT kind
      TEXT status
      TEXT external_job_id
      TEXT params_json
      TEXT result_json
    }
```

---

## 2. DDL inicial (`migrations/001_init.sql`)

```sql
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
    security                    TEXT,              -- High | Medium | Low | Anarchy | NULL
    government                  TEXT,
    primary_economy             TEXT,
    state                       TEXT,              -- reservado; systems/search.state viene nulo en UC (2026-12-24)
    population                  INTEGER,
    controlling_minor_faction   TEXT,
    controlling_minor_faction_influence REAL,
    controlling_minor_faction_state TEXT,          -- systems/search.controlling_minor_faction_state (usado por peligro; 'state' viene nulo)
    needs_permit                INTEGER NOT NULL DEFAULT 0,  -- systems/search.needs_permit
    known_permit                INTEGER NOT NULL DEFAULT 0,
    power                       TEXT,
    power_state                 TEXT,
    thargoid_war_state          TEXT,              -- reservado para peligro futuro; no entra en score MVP
    source_updated_at           TEXT,              -- updated_at de Spansh (ISO UTC)
    synced_at                   TEXT NOT NULL,
    raw_json                    TEXT
);

-- systems también guarda sistemas NO controlados por UC que contienen estaciones UC
-- (15 sistemas / 27 estaciones con mercado el 2026-12-24): obtener coords/seguridad con GET /api/system/{id64}.
CREATE INDEX IF NOT EXISTS idx_systems_faction ON systems(controlling_minor_faction);
CREATE INDEX IF NOT EXISTS idx_systems_name ON systems(name COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS stations (
    station_key                 TEXT PRIMARY KEY,  -- 'spansh:<market_id>' o 'spansh:nm:<system_id64>:<slug>'
    market_id                   INTEGER UNIQUE,
    system_id64                 INTEGER NOT NULL REFERENCES systems(id64) ON DELETE CASCADE,
    name                        TEXT NOT NULL,
    type                        TEXT,              -- Coriolis Starport, Outpost, Settlement...
    controlling_minor_faction   TEXT,
    controlling_minor_faction_influence REAL,
    government                  TEXT,
    has_market                  INTEGER NOT NULL DEFAULT 0,  -- flag de Spansh (ausente = 0; 1529 en UC)
    has_market_data             INTEGER NOT NULL DEFAULT 0,  -- 1 si hay market/market_updated_at (derivado; 1399 en UC; incluye 32 sin flag)
    has_large_pad               INTEGER NOT NULL DEFAULT 0,
    large_pads                  INTEGER,
    medium_pads                 INTEGER,
    small_pads                  INTEGER,
    distance_to_arrival         REAL,              -- LS (Spansh: distance_to_arrival)
    is_planetary                INTEGER NOT NULL DEFAULT 0,
    is_player_owned             INTEGER NOT NULL DEFAULT 0,  -- derivado de type/carrier/is_dssa_carrier
    is_dssa_carrier             INTEGER NOT NULL DEFAULT 0,
    carrier_name                TEXT,
    carrier_docking_access      TEXT,              -- All | Friends | None | Squadron | Squadron Friends
    requires_permit             INTEGER NOT NULL DEFAULT 0,  -- copiado de systems.needs_permit
    prohibited_commodities_json TEXT,              -- nombres normalizados (ver commodities)
    visits_6h                   INTEGER,
    visits_24h                  INTEGER,
    visits_7d                   INTEGER,
    visits_30d                  INTEGER,
    visits_all_time             INTEGER,
    trending_24h                REAL,
    primary_economy             TEXT,
    services_json               TEXT,
    economies_json              TEXT,
    market_updated_at           TEXT,              -- ISO UTC; última fecha conocida del mercado (cualquier fuente)
    market_updated_source       TEXT CHECK (market_updated_source IN ('spansh','edmc','eddn','capi','manual')),
    source_updated_at           TEXT,              -- updated_at de Spansh (ISO UTC)
    synced_at                   TEXT NOT NULL,
    raw_json                    TEXT,
    UNIQUE(system_id64, name)
);

CREATE INDEX IF NOT EXISTS idx_stations_system ON stations(system_id64);
CREATE INDEX IF NOT EXISTS idx_stations_market ON stations(has_market, controlling_minor_faction);
CREATE INDEX IF NOT EXISTS idx_stations_market_updated ON stations(market_updated_at);
CREATE INDEX IF NOT EXISTS idx_stations_planetary ON stations(has_market, is_planetary);
CREATE INDEX IF NOT EXISTS idx_stations_carrier ON stations(has_market, is_player_owned);

-- Clave canónica de commodity: minúsculas, espacios colapsados a '_', sin signos; display_name aparte.
-- Ej.: "Advanced Medicines" -> "advanced_medicines"; "Gold" y "gold" -> "gold".
-- La sincronización de stations/search inserta las cotas con quote_updated_at = stations.market_updated_at
-- y source = 'spansh'. Si una estación no tiene market/market_updated_at no se insertan filas (162 en UC).
CREATE TABLE IF NOT EXISTS commodities (
    commodity_key  TEXT PRIMARY KEY,
    display_name   TEXT NOT NULL,
    category       TEXT,
    is_mined       INTEGER,             -- opcional; null = desconocido
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS markets (
    market_id          INTEGER NOT NULL,
    commodity          TEXT NOT NULL,  -- commodity_key canónico
    buy_price          INTEGER,        -- precio que paga el jugador al comprar en esta estación
    sell_price         INTEGER,        -- precio que paga la estación al comprar al jugador
    supply             INTEGER,        -- >0 para poder comprar toneladas
    demand             INTEGER,        -- >0 para poder vender toneladas
    category           TEXT,
    quote_updated_at   TEXT NOT NULL,  -- ISO UTC; Spansh search = market_updated_at de la estación; reaprovechar en refresh
    source             TEXT NOT NULL CHECK (source IN ('spansh','edmc','eddn','capi','manual')),
    fetched_at         TEXT NOT NULL,  -- cuándo se descargó/cacheó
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
    event_uid        TEXT PRIMARY KEY,   -- hash estable para dedupe
    commander        TEXT,
    source           TEXT NOT NULL,      -- edmc | journal
    kind             TEXT NOT NULL,      -- journal | dashboard | cmdr_data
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
    id                TEXT PRIMARY KEY,   -- uuid interno (32 hex)
    kind              TEXT NOT NULL,      -- local_loops (MVP) | spansh_loops (comparador opcional) | spansh_route | spansh_enroute | generic_route
    status            TEXT NOT NULL CHECK (status IN ('queued','running','done','error','cancelled')),
    params_json       TEXT NOT NULL,      -- local_loops: {"request": ..., "effective": ...}
    external_job_id   TEXT,
    result_json       TEXT,               -- {count, results, warnings, reasons, suggestions, stats}
    error             TEXT,               -- JSON {code, message} si status=error
    progress_json     TEXT,               -- stage, mercados descargados/fallidos/cacheados, candidatos, tramos, anclas, evaluados, loops
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    finished_at       TEXT
);

CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, created_at);

CREATE TABLE IF NOT EXISTS sync_runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    kind          TEXT NOT NULL,          -- all | systems | stations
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
```

---

## 3. Vistas de apoyo

```sql
-- Frescura efectiva por estación: MÁXIMO entre stations.market_updated_at y MAX(markets.quote_updated_at).
-- Ojo: COALESCE no sirve aquí (si markets tiene una fecha más vieja que la estación, la taparía).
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
    END AS latest_source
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
```

La app calcula `age_days` y `freshness.status` al servir (o en SQL con `julianday('now') - julianday(...)`); no se almacena un estado derivado que quede obsoleto.

---

## 4. Consultas de ejemplo

**Estaciones UC con mercado dentro de un radio euclídeo de Rajito (100 ly):**

```sql
SELECT st.market_id, st.name, sy.name AS system_name,
       SQRT(POW(sy.x - 125.9375, 2) + POW(sy.y - (-109.96875), 2) + POW(sy.z - 21.28125, 2)) AS distance_ly,
       st.has_large_pad, f.market_updated_at
FROM stations st
JOIN systems sy ON sy.id64 = st.system_id64
JOIN v_station_freshness f ON f.station_key = st.station_key
WHERE st.controlling_minor_faction = 'Union Cosmos'
  AND st.has_market_data = 1
  AND distance_ly <= 100
ORDER BY distance_ly;
```

Nota: las funciones matemáticas (`SQRT`/`POW`) están disponibles en el SQLite de Python 3.14 en este equipo (3.50.4, verificado); si faltaran en otro build, calcular la distancia en Python.

**Último estado de un comandante:**

```sql
SELECT * FROM commander_state WHERE commander = 'TAJAPERRO';
```

**Mercado más fresco por commodity para una estación:** ya garantizado por `PRIMARY KEY (market_id, commodity)`; las inserciones hacen `INSERT ... ON CONFLICT DO UPDATE ... WHERE excluded.quote_updated_at >= markets.quote_updated_at`.

---

## 5. Políticas de actualización y retención

- **Normalización obligatoria antes de comparar:** timestamps siempre ISO UTC (`spansh search/station` ya ISO; `/trade/*` epoch segundos; fechas sin zona se asumen UTC); commodities por `commodity_key` canónica + `display_name`.
- **Upsert por fecha:** nunca sobrescribir un dato más nuevo con uno más viejo. Para `markets`, actualizar solo si `excluded.quote_updated_at >= markets.quote_updated_at` (en empate exacto de fecha, preferir fuente `edmc`/`capi` sobre `spansh`).
- **`stations.market_updated_at` y `market_updated_source`:** actualizar solo si la fecha nueva es mayor; en empate, conservar la fuente ya registrada salvo prioridad de fuente. La sincronización de `stations/search` rellena ambos con `market_updated_at` y `source='spansh'`.
- **Sincronización:** `stations/search` trae `market[]`; se insertan las cotas directamente (`quote_updated_at = stations.market_updated_at`). `has_market` (flag) y `has_market_data` (derivado de `market` no vacío) se guardan por separado; 32 estaciones UC tienen datos sin flag y 162 tienen flag sin datos (2026-12-24).
- **Sistemas no UC con estaciones UC:** el censo 2026-12-24 detectó 27 estaciones con mercado en 15 sistemas no controlados por UC; la sincronización real 2026-12-25 añadió 19 sistemas no UC extra (`extra_systems=19`) con coords/seguridad de `GET /api/system/{id64}` antes de las estaciones para cumplir la FK y calcular radio.
- **`commodities`:** upsert de `display_name`/`category` sin perder la clave canónica; cambio de nombre visible no crea nueva commodity.
- **Mercados bajo demanda:** `fetched_at` registra la descarga/caché; TTL por defecto 6 h; el refresco de una estación usa `GET /api/station/{id}` y upsert por fecha; si la descarga falla se conserva el dato previo y se marca `cache_stale=true` en la respuesta (no se borra).
- **Estaciones sin mercado:** se sincronizan con `has_market=0`/`has_market_data=0` (209 sin flag en UC) para conteo/análisis; no participan en rutas.
- **`ingest_events`:** dedupe por `event_uid`; retención sugerida 30 días (los eventos relevantes ya actualizan `commander_state`/`markets`). Configurable.
- **`journal_cursors`:** permite reanudar lectura incremental por archivo; si el archivo cambia de tamaño se procesa desde el offset.
- **`jobs`:** conservar últimos 200 jobs o 7 días; se limpian al arrancar (`cleanup_jobs`). `kind=local_loops` guarda `params_json={"request","effective"}`, `result_json={count,results,warnings,reasons,suggestions,stats}`, `progress_json` por etapas y `error` como JSON `{code,message}` si `status=error`.
- **`sync_runs`:** conservar últimos 100; `kind=all|systems|stations` y `counts_json` con el progreso/recuentos de la sincronización.
- **`app_settings`:** guarda ajustes internos; en particular `key='simulation_overrides'` con el JSON de overrides de simulación del comandante (`credits`, `cargo_capacity`, `cargo_count`, `max_jump_range`). La tabla `sim_profiles` existe en la migración pero no se usa en el MVP.
- **Backup:** copia del archivo SQLite con la app cerrada (o `VACUUM INTO 'backup.db'` con la CLI de SQLite).
- **Datos personales:** el único dato personal es el nombre del comandante y su estado; todo queda local.

---

## 6. Cálculos derivados que no se almacenan

| Dato | Cómo se obtiene |
|---|---|
| `age_days` de frescura | `now_utc - market_updated_at`; normalizar antes ISO UTC vs epoch segundos |
| `freshness.status` | umbrales 7/30/90 días: `fresh`/fresco, `recent`/reciente, `old`/antiguo, `stale`/obsoleto, `unknown`/desconocido |
| `danger_score` | calculado desde `systems.security` y `systems.controlling_minor_faction_state`; `systems.state` viene nulo en UC; sin `security` → `null`/`Desconocido`; no se persiste |
| `distance_ly` | euclídea con coords `x,y,z` del origen y destino |
| `profit_per_ton` | `sell_price_destino - buy_price_origen` |
| `tons` | `min(cargo_capacity, supply_origen, demand_destino)` con `supply>0`, `demand>0` y `tons>0`; si `credits` no cubre, limitar `floor(credits / buy_price_origen)` y advertir |
| `profit_total` | `tons * profit_per_ton` por tramo; total del loop = suma de tramos (cada tramo reutiliza la bodega; no se multiplica por tramos) |
| `capital_needed` por tramo | `buy_price_origen * tons` |
| `capital_needed` total del loop | **pico de caja**: `max_i(C_i − Σ_{j<i} profit_total_j)` (no suma ciega de compras). Simulación: `cash = credits`; por tramo `tons = min(cargo, supply, demand, floor(cash/buy_price))`, luego `cash += tons*(sell_price − buy_price)` |
| `is_stale` del estado | `received_at/event_timestamp` mayor a 15 min |
| `jumps` por tramo | `ceil(distance_ly / max_hop_distance_ly)` o ruta exacta `generic/route`; ruta = suma |

Estos cálculos están cubiertos por tests unitarios (ver [Arquitectura](ARQUITECTURA.md#7-testing-y-calidad)).
