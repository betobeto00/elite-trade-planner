# Arquitectura — Elite Trade Planner (Union Cosmos)

- **Versión:** 1.2 (2026-12-25; Fases 0–5 implementadas: backend, planificador local y frontend MVP)
- **Estado:** arquitectura implementada; Fase 6 (endurecimiento y release local) pendiente
- **Relacionados:** [Requisitos](REQUISITOS.md), [API](API.md), [Modelo de datos](MODELO_DATOS.md), [Operaciones](OPERACIONES.md), [Decisiones](DECISIONES.md), [Herramientas](HERRAMIENTAS.md), [Brechas](BRECHAS.md)

---

## 1. Vista general

Aplicación **local de un solo usuario** formada por tres piezas y una base de datos.

**Despliegue MVP (D-019):** local-first en `127.0.0.1`. Railway con volumen queda como **migración híbrida futura opcional** (backend + SQLite en Railway, plugin EDMC local enviando por HTTPS, una sola réplica, autenticación de UI/API, TLS y backups); no forma parte del MVP.

```mermaid
flowchart LR
    subgraph Game["Windows / Elite Dangerous"]
        J[Journals + Status.json]
        EDMC[EDMC + plugins integrados]
        P[EliteTradeBridge plugin]
    end

    subgraph Local["Equipo local (127.0.0.1)"]
        BE[Backend FastAPI :8787]
        DB[(SQLite)]
        FE[Frontend React/Vite]
    end

    subgraph Ext["APIs externas"]
        SP[Spansh API]
        EDDN[EDDN ZeroMQ / archivos]
    end

    J -. respaldo .-> BE
    EDMC --> P
    P -- HTTP + X-Bridge-Token --> BE
    BE --> DB
    BE -- HTTP solo backend --> SP
    BE -. fase posterior .-> EDDN
    FE -- /api interno --> BE
```

**Principios:**

1. El frontend nunca llama a APIs externas ni ve secretos; solo consume `/api/*` local.
2. EDMC es la fuente **en vivo** (eventos de journal/status/CAPI ya obtenidos por EDMC); los journals en disco son respaldo/reconciliación.
3. Spansh es la fuente del universo UC (sistemas, estaciones, mercados); el **cálculo de rutas es local** sobre mercados cacheados (Spansh `/trade/*` no filtra por facción; ver D-015). Todo se cachea en SQLite.
4. Cada dato persistido tiene `source` y timestamp; la **frescura** y la **peligrosidad** son ciudadanos de primera clase.
5. Sin servicios en la nube obligatorios; la app funciona sin conexión con datos cacheados.
6. No hay plugins oficiales de Spansh; se reutilizan su API y los hooks públicos de EDMC ([HERRAMIENTAS.md](HERRAMIENTAS.md)).

---

## 2. Stack propuesto

| Capa | Tecnología | Justificación |
|---|---|---|
| Backend | Python 3.13+ (probado también en 3.14), FastAPI, Uvicorn, Pydantic v2 | Rápido de desarrollar, tipado, asíncrono para clientes HTTP/jobs; el equipo ya tiene Python y EDMC usa Python |
| Cliente HTTP | `httpx` | Timeouts, async, fácil de testear con mocks |
| Base de datos | SQLite (stdlib `sqlite3`) + migraciones SQL versionadas | Local, cero administración, suficiente para ~521 sistemas / 1738 estaciones / ~267 000 cotas de mercado |
| Frontend | React + TypeScript + Vite | Ecosistema maduro; tablas/filtros y estados de job sencillos; build estático servido por FastAPI en producción local |
| Plugin EDMC | Python del propio EDMC; `requests` + stdlib (`queue`, `threading`, `json`, `sqlite3`) | Debe correr dentro de EDMC sin dependencias frágiles |
| Pruebas | pytest + httpx ASGI; Vitest para lógica frontend | Sin red en tests (fixtures de Spansh) |
| EDDN (fase 3) | `pyzmq` | Cliente ZeroMQ del stream `commodity-v3.0` |
| Empaquetado | Scripts `run.ps1`/`dev.ps1`; opcional PyInstaller después | Simplicidad local en Windows |

**Directorio de ejecución/datos:** `%LOCALAPPDATA%\EliteTradePlanner\` (configuración no secreta, `bridge.json`, `data/app.db`, logs). El código vive en `C:\Users\DeadW\dev\Elite`; los datos no se versionan.

---

## 3. Estructura propuesta del repositorio

```text
Elite/
├─ README.md
├─ INVESTIGACION.md
├─ knowledge.md
├─ .gitignore                     (si se inicializa git)
├─ docs/
│  ├─ REQUISITOS.md
│  ├─ ARQUITECTURA.md
│  ├─ MODELO_DATOS.md
│  ├─ API.md
│  ├─ ROADMAP.md
│  ├─ OPERACIONES.md
│  ├─ DECISIONES.md
│  ├─ HERRAMIENTAS.md
│  └─ BRECHAS.md
├─ backend/
│  ├─ pyproject.toml
│  ├─ app/
│  │  ├─ main.py                  (FastAPI, static frontend, health)
│  │  ├─ config.py                (rutas, puerto, límites; sin secretos en repo)
│  │  ├─ db.py                    (conexión SQLite, migraciones)
│  │  ├─ security.py              (token puente, bind loopback)
│  │  ├─ schemas.py               (modelos Pydantic de E/S)
│  │  ├─ sources/
│  │  │  ├─ spansh.py             (SpanshClient: rate limiter ≤1 req/s, reintentos, timeout)
│  │  │  ├─ journals.py           (lector de journals/Status)
│  │  │  └─ edmc.py               (normalización de eventos del puente)
│  │  ├─ services/
│  │  │  ├─ commander.py          (estado actual y simulación)
│  │  │  ├─ universe.py           (sync Spansh: sistemas, estaciones, mercados, refresh)
│  │  │  ├─ stations.py           (filtros, resolución, mercados, frescura, peligro)
│  │  │  ├─ freshness.py          (cálculo/etiquetas y normalización UTC)
│  │  │  ├─ danger.py             (índice de peligro)
│  │  │  ├─ routes.py             (planificador local de loops; resolución extremos)
│  │  │  └─ jobs.py               (cola persistente y worker secuencial de jobs)
│  │  └─ api/
│  │     ├─ ingest.py
│  │     ├─ commander.py
│  │     ├─ sync.py               (POST /api/sync/spansh, GET /api/sync/status)
│  │     ├─ stations.py           (estaciones, mercado, refresco)
│  │     ├─ routes.py             (loops, jobs, cancelación, 501 route/enroute)
│  │     ├─ settings.py
│  │     └─ diagnostics.py
│  ├─ migrations/001_init.sql
│  └─ tests/
├─ edmc_plugin/
│  └─ EliteTradeBridge/
│     ├─ load.py                  (hooks EDMC)
│     └─ bridge.py                (worker, outbox, sanitización)
├─ frontend/
│  ├─ package.json
│  ├─ vite.config.ts
│  └─ src/
│     ├─ api/                     (cliente /api)
│     ├─ pages/                   (Panel, Estaciones, Planificador, Ajustes)
│     └─ components/              (FreshnessBadge, DangerBadge, RouteTable...)
└─ scripts/
   ├─ dev.ps1
   ├─ run.ps1
   └─ install_plugin.ps1
```

---

## 4. Componentes del backend

### 4.1 Configuración y seguridad

- `config.py`: carga `%LOCALAPPDATA%\EliteTradePlanner\config.json` (no secreto): puerto, intervalo Spansh, TTLs, valores por defecto de radio/frescura, límites de candidatos.
- `bridge.json`: `{ "url": "http://127.0.0.1:8787", "token": "<32 bytes hex>" }`; se crea al primer arranque con permisos de usuario. El plugin lo lee y no hardcodea host/puerto, lo que habilita la migración híbrida futura (D-019).
- `security.py`:
  - Bind exclusivo a `127.0.0.1`; middleware que rechaza (`403`) conexiones que no sean loopback y cabeceras `Host` distintas de `127.0.0.1`, `localhost` o `[::1]` (mitiga DNS rebinding).
  - Dependencia FastAPI que exige exactamente una cabecera `X-Bridge-Token` en `/api/ingest/edmc` (comparación en tiempo constante sobre SHA-256); ausente/inválida/duplicada → `401 UNAUTHORIZED`.
  - Límites de ingesta: 2 MB y 200 eventos por lote (`413 PAYLOAD_TOO_LARGE`), validación Pydantic con lista blanca de campos y dedupe por `event_uid` en `ingest_events`.
  - CORS: solo origen exacto del frontend en desarrollo (`http://127.0.0.1:5173` / `http://localhost:5173`); producción es mismo origen.
  - Cabeceras de seguridad (`nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, CSP, `Cache-Control: no-store` en `/api/*`).
  - Logs: nunca loguear `INARA API.txt`, tokens, cabeceras de autorización ni cuerpos CAPI; filtro de redacción en `etp` y handlers de uvicorn, rotación `backend.log` (1 MB × 3).
  - SQLite: conexiones cortas por operación (se cierran siempre), WAL, `synchronous=NORMAL`, `busy_timeout=5 s`, caché ~2 MB por conexión; sin llamadas externas en el arranque.

### 4.2 Cliente Spansh (`sources/spansh.py`)

- `SpanshClient` con:
  - `search_systems(filters, page=0, size=100)`, `search_stations(...)`: **`stations/search` ya devuelve `market[]`, `market_updated_at`, `prohibited_commodities`, `export_commodities` e `import_commodities`** (verificado 2026-12-24). Los campos nulos se omiten: parsear con `.get()` y no asumir claves; `has_market` ausente = falso; 32 estaciones tienen mercado sin flag y 162 tienen flag sin datos. `stations/search` no trae coords del sistema.
  - `get_station(market_id)` (detalle/refresco: mercado, prohibidas, pads, servicios, `market_updated_at` ISO).
  - `get_system(id64)` (coords/seguridad/estado para los 15 sistemas no UC que contienen estaciones UC; el campo `state` de search viene nulo, usar `controlling_minor_faction_state`).
  - `generic_route(...)` (saltos exactos opcional).
  - Comparador opcional post-MVP: `trade_loops(...)` (form-urlencoded), `trade_route(...)`, `trade_enroute(...)`.
- **Rate limiter global**: una única cola para Spansh con intervalo mínimo `1.0 s` entre peticiones (configurable, nunca menor de 0.5 s). No paralelizar llamadas a Spansh.
- **Reintentos**: backoff exponencial con jitter para 429/5xx/timeouts (máx. 3–4 intentos); errores 4xx de validación no se reintentan.
- **Formularios (solo comparador opcional):** `application/x-www-form-urlencoded`; booleanos como `"0"`/`"1"` u omitir (`"false"` se interpreta como verdadero); `max_price_age` es timestamp epoch de corte (`now - days*86400`), no días. El planificador MVP es local y no depende de `/trade/*`.
- **Normalización:** fechas ISO UTC en search/station; epoch segundos en resultados `/trade/*`; convertir todo a ISO UTC; commodities con clave canónica + `display_name`.
- **Jobs Spansh (opcional):** guardar `external_job_id`; polling `GET /api/results/{job}` hasta `state="completed"`; el resultado viene en `result`. No usar `/trade/loops` como motor del MVP.
- **Sin credenciales**: no hay secretos en este cliente.

### 4.3 Lector de journals (`sources/journals.py`)

- **Implementado:** `backend/app/sources/journals.py` con backfill de los últimos 10 journals al arrancar y monitor daemon cada 2 s (conexiones SQLite cortas); `journal_cursors` se actualiza en la misma transacción que los eventos. Sobrescribe el estado con `source="journal"`; las cotas de `Market` se guardan con `source="edmc"` (el CHECK de `markets` no admite `journal`). Los eventos `Market` sin `Items[]` no modifican el mercado.
- Localiza `%USERPROFILE%\Saved Games\Frontier Developments\Elite Dangerous` (override `ETP_JOURNALS_DIR` para tests).
- Lee el journal más reciente y, al arrancar, hace un recorrido hacia atrás (p. ej. últimos 10 journals) hasta reconstruir último `Loadout`, `Location`/`FSDJump`/`Docked`, `Cargo`, créditos.
- Vigila cambios (polling 1–2 s o `watchdog`; para MVP polling es suficiente) y `Status.json`.
- Eventos relevantes: `Fileheader`, `Loadout`, `Location`, `FSDJump`, `Docked`, `Undocked`, `Cargo`, `Market`, `MarketBuy`, `MarketSell`, `NavRoute`, `Shutdown`, `Commander`, `Statistics` (solo subset).
- Marca cada dato con `source="journal"` y timestamp del evento (no confundir con hora de lectura).
- Si `Status.json` es más viejo que el último evento de journal, no usarlo para sobrescribir estado; mostrar antigüedad.

### 4.4 Puente EDMC (`sources/edmc.py` + `edmc_plugin/`)

**Flujo:**

```mermaid
sequenceDiagram
    participant EDMC
    participant Plugin as EliteTradeBridge (EDMC)
    participant BE as Backend FastAPI
    participant DB as SQLite
    participant FE as Frontend

    EDMC->>Plugin: journal_entry(...) / dashboard_entry(...) / cmdr_data(...)
    Plugin->>Plugin: sanitizar + encolar (no bloquea)
    Plugin->>BE: POST /api/ingest/edmc (lote) + X-Bridge-Token
    alt app apagada o error
        Plugin->>Plugin: outbox persistente, reintento backoff
    else OK 202
        BE->>DB: dedupe + guardar evento + actualizar estado/mercados
        BE-->>Plugin: 202 {"accepted":n,"duplicates":m}
    end
    FE->>BE: GET /api/commander/state (polling/SSE)
    BE-->>FE: estado actualizado
```

**Hooks EDMC utilizados** (verificados en `BGS-Tally/load.py` y plugins integrados):

- `plugin_start3(plugin_dir)`: arranca worker y devuelve nombre.
- `plugin_stop()`: cierra limpiamente (flush del outbox).
- `journal_entry(cmdr, is_beta, system, station, entry, state)`: encola journal event + `system`/`station` del estado EDMC + subset seguro de `state`.
- `dashboard_entry(cmdr, is_beta, entry)`: encola estado/status (flags, fuel, cargo, etc.).
- `cmdr_data(data, is_beta)`: extrae **resumen** (commander name, créditos, nave/localización si está) desde `CAPIData`; **nunca** tokens ni objetos completos innecesarios.
- Opcional: `plugin_app(parent)` para mostrar estado "conectado/outbox pendiente" en EDMC; no requerido en MVP.

**Diseño interno del plugin:**

- `queue.Queue` en memoria + archivo `outbox.jsonl` en `%LOCALAPPDATA%\EliteTradePlanner\plugin_outbox.jsonl` para persistencia.
- Hilo `daemon` worker: agrupa hasta N eventos (p. ej. 20) o 1 s; envía con `requests.post(..., timeout=2)`; si falla, conserva en outbox y reintenta con backoff (1, 2, 5, 15, 30 s máx.).
- Sanitización: lista blanca de campos por tipo; nunca reenviar tokens, contraseñas, API keys, datos de cuentas de terceros.
- Deduplicación: `event_uid` estable = hash de `(cmdr, kind, event_type, timestamp, ship_id/market_id)` o `batch_id+seq`; el backend también deduplica por `(cmdr, event_type, event_timestamp, clave)`.
- Instalación: copiar `edmc_plugin/EliteTradeBridge/` a `%LOCALAPPDATA%\EDMarketConnector\plugins\EliteTradeBridge\` y reiniciar EDMC.
- Compatibilidad: no modificar `config.toml` de EDMC; leer `bridge.json` propio.

### 4.5 Servicio de estaciones y mercados

- **Sincronización UC**:
  - `systems/search` y `stations/search` con `controlling_minor_faction=Union Cosmos`; paginar desde `page=0`, `size=100`; no confiar en `from`. Totales verificados 2026-12-24: 521 sistemas (6 páginas), 1738 estaciones (18 páginas), 1529 con flag `has_market=true`, 1399 con datos de mercado, 267 168 cotas. `stations/search` incluye los mercados, así que **una pasada** deja universo y precios en SQLite (~140–150 MB, minutos a ≤1 req/s; progreso visible, nunca bloquear arranque).
  - Upsert por `market_id`/`id64`; conservar `updated_at`, `market_updated_at` + `market_updated_source`, `market[]` → `markets`, `has_market`, `has_market_data`, `type` (puede faltar), `security`, `controlling_minor_faction_state`, `needs_permit`, `is_planetary`, pads, `carrier_docking_access`, `prohibited_commodities`, servicios, `visits_*`, `trending_24h`.
  - `is_player_owned` se deriva de `type`/`carrier_name`/`is_dssa_carrier` (sin casos UC actuales: probar con fixtures); `requires_permit` de `needs_permit` (0 en UC hoy).
  - 27 estaciones con mercado están en 15 sistemas no controlados por UC: sincronizar esos sistemas con `GET /api/system/{id64}` para coords/seguridad y cumplir la FK de `stations`.
  - Job de sincronización lanzado manualmente (Ajustes/Estaciones) o programado (p. ej. cada 24 h); progreso visible.
- **Mercado de estación**:
  - La sincronización deja los mercados en caché; `GET /api/station/{market_id}` se usa para detalle, refresco manual o mercado ausente/vencido, con **TTL** configurable (6 h por defecto), cola secuencial ≤1 req/s y dedupe en vuelo. No se descargan 1529 estaciones una a una.
  - Upsert en `markets`; normalizar precio/stock y fecha; `commodity_key` canónica + `display_name`; `freshness` derivada; el timestamp por commodity de Spansh es el `market_updated_at` de la estación.
  - Fallback a dato viejo marcado `cache_stale=true` si Spansh falla; nunca borrar un dato más nuevo.
  - EDDN/EDMC pueden actualizar mercados antes del TTL; su fecha más reciente prevalece.
  - Cálculo de filtros y expansión sistema→estaciones en SQL/local; las estaciones sin coords de sistema (hasta sincronizar los 15 sistemas) se excluyen del radio con advertencia.
- **Resolución de extremos** (`routes.py`):
  - `resolve_endpoint(unit)` → lista ordenada de estaciones UC con mercado:
    - estación: valida existencia/UC/mercado/pad/permiso/carrier/frescura; devuelve 1.
    - sistema: todas las estaciones UC con mercado del sistema; aplica radio, pad, frescura, `requires_permit`, carriers y danger; ordena por beneficio estimado y limita a `max_candidates` (p. ej. 5) para no multiplicar llamadas.

### 4.6 Planificador de rutas (`services/routes.py`)

**MVP: `loops` local (implementado en Fase 4).**

Implementación concreta:

- El request Pydantic `LoopsRequest` usa `extra=forbid`; `POST /api/routes/loops` prepara y valida el request, resuelve extremos, guarda `params_json={"request","effective"}` y encola un job `local_loops` (202 + `job_id`); el worker secuencial lo ejecuta en segundo plano y el cliente hace polling de `GET /api/routes/jobs/{job_id}`. `POST /api/routes/jobs/{job_id}/cancel` cancela jobs pendientes o en ejecución (409 si ya terminó); `route`/`enroute` responden `501 NOT_IMPLEMENTED`.
- Semántica de campos: `max_price_age_days`, `max_danger`, `max_distance_to_arrival_ls` omitidos usan configuración (`null` explícito = sin límite); `cargo_capacity`, `credits`, `max_hop_distance_ly` omitidos usan `commander_state` o `simulation_overrides` si `simulation=true`; los valores explícitos tienen prioridad.
- Límites del planificador: `MAX_GRAPH_STATIONS=500` candidatos (priorizando anclas/destino), `MAX_TOP_EDGES=12` por estación, `MAX_OPPORTUNITIES_PER_EDGE=5`, `PLANNER_MAX_FETCHES=10` refrescos por job, `MAX_LOOP_EVALUATIONS=100 000`, `MAX_LOOP_SECONDS=25`. Si el destino se indica, el ciclo debe pasar por una de sus estaciones antes de cerrar; `destination` del resultado es la estación destino pedida o la última parada si no hay destino.
- El job persiste `result={count, results, warnings, reasons, suggestions, stats}` y `progress` por etapas (`resolving` → `markets` → `building_edges` → `searching` → `completed`).

1. Resolver origen (estación o sistema → estaciones ancla candidatas, ≤`max_candidates`); solo estaciones UC con `has_market_data=true` y filtros aplicables.
2. Resolver destino (si existe: estación o sistema → conjunto de estaciones destino; si no existe: el loop cierra en el ancla).
3. Usar los mercados ya cacheados por la sincronización; solo pedir a Spansh (`GET /api/station/{market_id}`) los ausentes o vencidos, en cola global ≤1 req/s, TTL 6 h, dedupe y fallback `cache_stale`. Nada de descargas masivas al arrancar.
4. Construir grafo de tramos entre estaciones UC con datos de mercado dentro de `search_radius_ly`, aplicando `max_hop_distance_ly`, filtros de elegibilidad, frescura, `max_distance_to_arrival_ls`, `min_supply`/`min_demand`, `allow_prohibited` (commodity prohibida en el destino), pad y danger.
5. Buscar loops de `loop_size` (2–5, default 2) con búsqueda acotada (límite de candidatos/tiempo); recalcular localmente con caja secuencial: `tons=min(cargo, supply, demand, floor(cash/buy))`, `profit_per_ton`, `profit_total`, `capital_needed` (por tramo y pico de caja total `max_i(C_i − Σ_{j<i} profit_j)`), `distance_ly`, `jumps`.
6. Adjuntar `freshness` por parada/tramo, `worst_freshness`, `danger` por sistema/parada, `max_danger`, `source="local"` y parámetros efectivos; incluir lista de compra/venta por tramo. Frescura desconocida = `unknown` (tramo/ruta con advertencia), nunca `fresh`.
7. Persistir job/resultado en la tabla `jobs` con progreso (`stage`, mercados descargados/fallidos/cacheados, candidatos, tramos, anclas, evaluados, loops) y limpiar los antiguos (últimos 200/7 días).
8. **Validación final obligatoria:** todas las paradas son UC con mercado y fecha/filtros válidos; nunca aceptar paradas no UC (evidencia real de `/trade/*` de Spansh).

**`route` y `enroute` (post-MVP):** mismo motor local con restricciones de destino, `max_hops`, `min_hop_distance`, `min_closer`; contrato reservado y `501` en MVP.

**Comportamiento si no hay resultados:** devolver motivo desglosado (sin estaciones UC con mercado en el sistema, sin mercados frescos en radio, pad/permiso/carrier incompatibles, filtro de frescura, umbral de peligro, sin tramos rentables) y ofrecer relajar filtros.

### 4.7 Frescura (`services/freshness.py`)

Función pura y testeable:

```python
def classify_freshness(market_updated_at: datetime | None, now: datetime) -> Freshness:
    # age_days = (now - market_updated_at) / 1 day
    # fresh <= 7, recent <= 30, old <= 90, stale > 90, unknown si None
```

- Devuelve `{market_updated_at, age_days, status, label, source}`.
- `label` en español: "Actualizado hace X horas/días", "Sin fecha de actualización".
- Para una estación con múltiples commodities: fecha de frescura = máximo `quote_updated_at`; si todas desconocidas → `unknown`.
- Para una ruta: `worst_freshness = max age` entre tramos; si algún tramo es `unknown`, la ruta es `unknown` (advertencia).

### 4.8 Peligrosidad (`services/danger.py`)

- Implementa RN-04 con función pura `danger_for_system(system) -> Danger`.
- Entrada: `security` y `controlling_minor_faction_state` (no `state`, que viene nulo en UC); si falta `security` → `score=null`, `label="Desconocido"`, `unknown=true` (sin 20 base).
- Salida: `{score, label, security, government, state, unknown, factors[]}`, `state` = `controlling_minor_faction_state`.
- Ruta: agregación por máximo; incluir lista de sistemas con su score.

### 4.9 Estado del comandante (`services/commander.py`)

- Mantiene un `cmdr_state` actualizado por eventos EDMC y por el lector de journals.
- Regla de precedencia: mayor timestamp gana; si empatan, `edmc` > `journal`; nunca reemplazar un estado con datos vacíos.
- Campos: `commander_name`, `system_name`, `system_id64`, `station_name`, `market_id`, `coords`, `ship_type`, `ship_id`, `ship_name`, `ship_ident`, `max_jump_range`, `fuel_main`, `fuel_reserve`, `fuel_capacity_main`, `fuel_capacity_reserve`, `cargo_capacity`, `cargo_count`, `credits`, `docked`, `on_foot`, `timestamp`, `source`, `received_at`, `is_stale`.
- `is_stale`: p. ej. timestamp > 15 min sin actualización o juego cerrado; la UI lo indica.

### 4.10 Jobs y tareas

- Tabla `jobs` con `id`, `kind` (`local_loops` MVP; `spansh_loops` solo comparador opcional), `status` (`queued|running|done|error|cancelled`), `params_json` (para `local_loops`: `{"request","effective"}`), `result_json`, `error`, `progress_json`, `created_at`, `updated_at`, `finished_at`.
- Implementado en `services/jobs.py`: cola persistente en SQLite y un worker daemon secuencial (concurrencia 1). Al arrancar, `recover_interrupted_jobs()` marca como `error` los jobs que quedaron `running`/`queued` y `cleanup_jobs()` conserva los últimos 200 jobs/7 días. Cancelación por `threading.Event`; el handler comprueba la cancelación en los puntos de control y `JobCancelled` mantiene el estado `cancelled`.
- Progreso del job local (`progress_json`): etapa (`resolving`, `markets`, `building_edges`, `searching`, `completed`), mercados descargados/fallidos/cacheados, candidatos, tramos, anclas, evaluados, loops y `poll_count` (contador en memoria del número de consultas).
- Errores del job: `JobError` con código (`INVALID_REQUEST` si falta el mercado de un extremo obligatorio, `UPSTREAM_ERROR`, `INTERNAL_ERROR`) y mensaje claro; el endpoint de cancelación responde 404/409.

---

## 5. Frontend

**Implementado en Fase 5** (`frontend/src/`): `App.tsx` con pestañas y estado de precarga origen/destino; `api.ts` (cliente tipado y errores); `format.ts` (créditos/fechas/CSV/descargas); `components/FreshnessItem.tsx`, `DangerBadge.tsx`, `JobProgress.tsx`; `pages/Panel.tsx`, `Stations.tsx`, `Planner.tsx`, `Settings.tsx`. Sin router ni librerías extra: React 19 + TypeScript + Vite. El planificador hace polling de `GET /api/routes/jobs/{id}` con el intervalo `spansh.job_poll_seconds` y permite cancelar; el build (`frontend/dist`, ignorado por git) lo sirve FastAPI en `/`.

- **Vistas:**
  - **Panel:** estado del comandante (con badges de fuente y antigüedad), resumen de UC (nº sistemas/estaciones), accesos rápidos.
  - **Estaciones UC:** tabla filtrable (radio, sistema, tipo, pad grande, frescura, peligro, distancia); detalle con mercado y badges; botón "usar como origen/destino".
  - **Planificador:** modo `loops` activo (los otros deshabilitados "próximamente"), extremo origen/destino con selector estación/sistema, radio, bodega/créditos/rango (reales o simulación), frescura máxima, incluir antiguos/obsoletos, planetary, portaaviones/restricción, permiso de sistema, prohibidas, pad grande, distancia de llegada, supply/demand mínimos, peligro máximo; barra de progreso del job (mercados descargados/cacheados); tabla de resultados, tabla de compra/venta por tramo, capital inicial pico, frescura y peligro, copiar ruta y exportar CSV/JSON.
  - **Ajustes:** sincronización Spansh, TTL, simulación, estado del puente EDMC, logs/diagnóstico, datos.
- **Componentes clave:** `FreshnessItem` (siempre visible), `DangerBadge`, `RouteResultCard`, `StationMarketTable`, `JobProgress`, `CmdrStateCard`.
- **Gestión de estado:** fetch tipado con `AbortController`; polling ligero del estado y jobs (o SSE en fase posterior). Sin librería extra obligatoria; se puede usar TanStack Query si simplifica.
- **Producción:** `npm run build` → `frontend/dist` servido por FastAPI en `/`; en desarrollo Vite en `5173` con proxy a `127.0.0.1:8787`.
- **Sin secretos en el bundle**; no se muestran tokens ni rutas de archivos sensibles.

---

## 6. Flujos de datos y frescura

1. **Arranque:** cargar config, abrir SQLite/migrar, generar `bridge.json` si falta, iniciar lector de journals + API + worker; reingesta de journals recientes; el plugin EDMC empieza a enviar. **No** se llama a Spansh en el arranque.
2. **Sesión de juego:** EDMC recibe eventos → plugin encola → backend actualiza estado y, si llega `Market`, actualiza `markets` con `source="edmc"` y timestamp del evento; `cmdr_data`/CAPI se acepta solo sanitizado (mercado opcional a validar).
3. **Consulta de estaciones:** backend lee SQLite (incluye mercados ya sincronizados); no llama a Spansh salvo sincronización explícita, detalle/refresco o mercado ausente/TTL.
4. **Planificación de loop:** backend resuelve extremos, usa mercados cacheados (y pide solo ausentes/vencidos ≤1 req/s), construye grafo local y busca loops acotados → respuesta con lista compra/venta, frescura, peligro, saltos y capital pico. Nunca usa `/trade/loops` como motor.
5. **Sincronización Spansh:** `systems/search` (6 páginas) + `stations/search` (18 páginas, ya con mercados) + `GET /api/system/{id64}` para los sistemas no UC con estaciones UC (~15); progreso visible, ≤1 req/s, en segundo plano.
6. **Refresco:** si el usuario pide precios de una estación, backend consulta Spansh si el dato cacheado es más viejo que el TTL; si Spansh devuelve una fecha más antigua que la de EDMC, prevalece EDMC; si Spansh falla, devuelve lo cacheado marcado `cache_stale=true`.

---

## 7. Testing y calidad

- **Unit tests:** `freshness.classify` (límites 7/30/90, fechas nulas, zonas UTC, normalización ISO vs epoch), `danger`, cálculo de beneficio/toneladas/capital pico, resolución de extremos, parser de journals con fixtures reales anonimizados, canonicalización de commodities.
- **Integration tests:** endpoints FastAPI con `httpx.AsyncClient`; ingesta EDMC (token válido/inválido, dedupe, outbox-replay); Spansh con fixtures grabados (página 0/1, error 400, job `state:"started"`→`completed`, booleanos 0/1, `max_price_age` epoch, timestamps mixtos, paradas no UC, campos nulos omitidos, `market[]` en `stations/search`, `has_market=true` sin datos y datos sin flag, estación UC en sistema no UC, `type` ausente).
- **Planificador local:** tests con mercados/estaciones fixture sin red; casos de `allow_planetary/player_owned/restricted/permit/prohibited`, `requires_large_pad`, radio vs `max_hop_distance_ly`, loops 2–5, capital pico, sin resultados con motivo.
- **Frontend:** tests de componentes de frescura/peligro y de la lógica de filtros; sin snapshots frágiles innecesarios.
- **Sin red en CI/tests**; todos los clientes externos mockeados.
- **Lint/typecheck:** `ruff`/`mypy` o `pyright` en backend; `eslint`/`tsc --noEmit` en frontend.

---

## 8. Riesgos técnicos y mitigaciones

| Riesgo | Mitigación |
|---|---|
| Spansh cambia esquema o cae | Cliente aislado, fixtures, caché con "última sincronización", errores claros y modo offline |
| Datos de mercado viejos | Ítem de frescura obligatorio, filtros por defecto estrictos, EDMC/EDDN, avisos al relajar |
| Rate limit no documentado | Cola única Spansh, ≤1 req/s, backoff, concurrencia 1 |
| Bloqueo de EDMC por el plugin | Hooks solo encolan; worker con timeouts; outbox persistente |
| Pérdida de eventos con app cerrada | Outbox + reingesta de journals + dedupe |
| `Status.json` obsoleto | Timestamp check, etiqueta "última sesión conocida" |
| Extremos sistema ambiguos | Resolución determinista a estación concreta; mostrar siempre la resuelta |
| Resultados con paradas no UC | Planificador local sobre SQLite; validación final obligatoria; fixture de regresión con salidas reales de `/trade/loops` |
| Descarga masiva accidental de mercados | Caché lazy, cola ≤1 req/s, dedupe, TTL, candidatos limitados, progreso visible |
| Timestamps/commodities inconsistentes | Adaptadores de normalización con tests (ISO/epoch; Title Case/minúsculas) |
| Secretos filtrados | `.gitignore`, archivos de secretos fuera del repo, logs redactados, revisión previa a commits |

---

## 9. Configuración por defecto implementada

| Ajuste | Valor por defecto |
|---|---|
| Bind / puerto | `127.0.0.1:8787` |
| Directorio de datos | `%LOCALAPPDATA%\EliteTradePlanner\` |
| Intervalo mínimo Spansh | `1.0 s` |
| TTL mercado en caché | `6 h` (prevalece fecha más reciente de EDMC/EDDN) |
| Radio de búsqueda | `100 ly` |
| Antigüedad máxima de precio | `30 días` (solo fresco/reciente) |
| Filtros por defecto | `allow_planetary=true`, `allow_player_owned=false`, `allow_restricted_access=false`, `allow_permit_systems=false`, `allow_prohibited=false`, `requires_large_pad=false`, `max_distance_to_arrival_ls=null`, `max_danger=null`, `min_supply=1`, `min_demand=1` |
| `loop_size` | `2` (rango 2–5) |
| `max_candidates` por sistema | `5` |
| `top` loops | `5` |
| Planificador MVP | local; sin llamadas `/trade/*`; `/trade/*` solo comparador opcional |
| Polling job local (Planificador) | `spansh.job_poll_seconds` (`2 s` por defecto) |
| Polling job Spansh (comparador opcional) | `2 s` inicial, backoff hasta `5 s`, timeout `180 s` |
| Polling de sincronización en Ajustes | `3 s` (mientras la pestaña está abierta) |
| Límites del planificador | 500 candidatos, 12 tramos/estación, 5 oportunidades/tramo, 100 000 evaluaciones, 25 s, 10 refrescos/job |
| Estaleness del estado | `15 min` sin actualización → "última sesión conocida" |

Todos configurables desde Ajustes (sin editar código).

---

## 10. Anexo — Guía de Ingeniería (módulo separado)

El anexo de ingeniería **no forma parte de esta arquitectura del MVP local**: vive en `engineering/` como servicio FastAPI propio (`127.0.0.1:8788`), con SQLite, frontend y runtime separados (`%LOCALAPPDATA%\EliteTradePlanner\engineering\`), sin importar `backend/app` ni tocar la BD del MVP. Su diseño (prototipo local sin auth y evolución a Railway + Supabase) está en [docs/ingenieria/ARQUITECTURA.md](ingenieria/ARQUITECTURA.md); decisiones D-024 a D-030 en [DECISIONES.md](DECISIONES.md).
