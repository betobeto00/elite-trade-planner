# API — Elite Trade Planner (backend local)

- **Base:** `http://127.0.0.1:8787`
- **Formato:** JSON UTF-8; fechas ISO 8601 UTC; importes en créditos (enteros); distancias en años luz (números).
- **Autenticación:** solo `POST /api/ingest/edmc` exige `X-Bridge-Token` (secreto local). El resto es accesible únicamente desde loopback.
- **Acceso local:** se rechaza con `403` cualquier petición que no venga de loopback o cuyo `Host` no sea `127.0.0.1`, `localhost` o `[::1]` (mitiga DNS rebinding). CORS solo permite el origen exacto `http://127.0.0.1:5173` / `http://localhost:5173` de desarrollo.
- **Relacionados:** [Arquitectura](ARQUITECTURA.md), [Modelo de datos](MODELO_DATOS.md), [Requisitos](REQUISITOS.md), [Herramientas](HERRAMIENTAS.md), [Brechas](BRECHAS.md)
- **Anexo:** el módulo Guía de Ingeniería tiene su propio contrato en `http://127.0.0.1:8788/api` (servicio separado); ver [docs/ingenieria/API.md](ingenieria/API.md).

## 0. Objetos comunes

### Freshness (ítem obligatorio)

```json
{
  "market_updated_at": "2026-12-23T22:46:40Z",
  "age_days": 1.07,
  "status": "fresh",
  "label": "Actualizado hace 1 día",
  "source": "spansh"
}
```

- `status` (código API) y `label` (español): `fresh`/fresco (≤7 d) | `recent`/reciente (8–30 d) | `old`/antiguo (31–90 d) | `stale`/obsoleto (>90 d) | `unknown`/desconocido (sin fecha).
- `market_updated_at` y `source` pueden ser `null`/`"unknown"` si no hay dato; el ítem se muestra igual.
- `source`: `spansh` | `edmc` | `eddn` | `capi` | `unknown` (la fuente del dato más reciente que fija la fecha).
- `label` generado en backend en español (la UI puede reformatear).
- Normalización obligatoria: `stations/search` y `/station/{id}` de Spansh devuelven ISO UTC; los resultados de `/trade/*` devuelven `market_updated_at` en **epoch segundos**. Convertir todo a ISO UTC antes de comparar/guardar.
- La frescura de estación usa la **fecha máxima** entre `stations.market_updated_at` y `MAX(markets.quote_updated_at)` (la fuente es la de esa fecha); la de un commodity usa su `quote_updated_at`. La de un tramo es la **peor** de sus dos estaciones; la de la ruta es la peor de sus tramos; si falta fecha en algún elemento, la peor es `unknown` (con advertencia).
- No confundir `status="stale"` (frescura >90 días) con `cache_stale: true` (la caché de `/market` está vencida o se devolvió un dato previo porque Spansh falló).

### Danger

```json
{
  "score": 30,
  "label": "Medio",
  "security": "Low",
  "government": "Dictatorship",
  "state": "War",
  "unknown": false,
  "factors": [
    {"code": "security_low", "label": "Seguridad baja", "points": 30},
    {"code": "state_war", "label": "Estado de guerra de la facción controladora", "points": 10}
  ]
}
```

- `label`: `Bajo` | `Medio` | `Alto` | `Crítico` | `Desconocido`.
- `state` es `systems.controlling_minor_faction_state` (el campo `state` de `/systems/search` viene nulo en los 521 sistemas UC actuales). `War`/`CivilWar`/`Outbreak` suman +10 una sola vez.
- `unknown: true` y `score: null` cuando faltan datos de seguridad (no se asigna un 20 base). Ejemplo con `security: null`: `{"score": null, "label": "Desconocido", "unknown": true, "factors": []}`.

### StationSummary

```json
{
  "station_key": "spansh:3224557824",
  "market_id": 3224557824,
  "name": "Reeves Orbital",
  "type": "Orbis Starport",
  "system": {"id64": 3382588642010, "name": "Rajito", "security": "High", "government": "Dictatorship", "state": null, "needs_permit": false},
  "requires_permit": false,
  "distance_from_origin_ly": 0.0,
  "has_market": true,
  "has_market_data": true,
  "market_updated_at": "2026-12-23T22:46:40Z",
  "market_updated_source": "spansh",
  "has_large_pad": true,
  "large_pads": 7, "medium_pads": 12, "small_pads": 8,
  "distance_to_arrival_ls": 358.19,
  "is_planetary": false,
  "is_player_owned": false,
  "is_dssa_carrier": false,
  "carrier_name": null,
  "carrier_docking_access": null,
  "prohibited_commodities": ["Slaves"],
  "services": ["Dock", "Autodock", "Market", "Refuel", "..."],
  "economies": ["Industrial"],
  "visits": {"6h": 12, "24h": 45, "7d": 310, "30d": 900},
  "trending_24h": 1.02,
  "freshness": { "...": "Freshness" },
  "danger": { "...": "Danger" }
}
```

- `requires_permit` se deriva de `system.needs_permit`; no todos los sistemas UC están permitidos.
- `is_player_owned` se deriva de `type`/`carrier_name`/`is_dssa_carrier` (Spansh no lo da como booleano directo en `stations/search`). Los portaaviones de jugador se excluyen por defecto en planificación; se pueden incluir con `allow_player_owned=true`.
- `is_planetary`, `has_large_pad`, `large_pads`, `medium_pads`, `small_pads`, `distance_to_arrival_ls`, `carrier_docking_access`, `prohibited_commodities`, `services`, `economies`, `visits` y `trending_24h` vienen de los resultados de Spansh; `stations/search` ya incluye `prohibited_commodities`, `export_commodities`, `import_commodities` y `market[]` cuando hay datos.
- `has_market=true` es el flag de Spansh (1529 estaciones UC al 2026-12-24); `has_market_data=true` indica mercado real descargado (1399, incluye 32 sin flag). El planificador exige `has_market_data=true`. Los campos ausentes en Spansh (`type`, `market_updated_at`, `market`, `carrier_name`, ...) se normalizan a `null`/`false`.
- En el censo UC actual (2026-12-24) no hay estaciones con `is_player_owned=true` ni sistemas con `needs_permit=true`; la derivación de carriers (`type`/`carrier_name`/`is_dssa_carrier`) y del permiso debe probarse con fixtures.
- `visits`/`trending_24h` son actividad estimada de EDDN, no un indicador de peligro.

### EndpointUnit

```json
{ "type": "station", "market_id": 3224557824 }
{ "type": "system",  "system_id64": 3382588642010 }
{ "type": "system",  "system_name": "Rajito" }
```

Reglas: estación requiere `market_id` (o `system_name`+`station_name` como alternativa); sistema requiere `system_id64` o `system_name`. El backend resuelve siempre a estaciones concretas.

### Error estándar

```json
{
  "error": {
    "code": "INVALID_REQUEST",
    "message": "El sistema destino no tiene estaciones Union Cosmos con mercado",
    "details": {}
  }
}
```

Códigos: `INVALID_REQUEST` (400), `UNAUTHORIZED` (401), `FORBIDDEN` (403), `NOT_FOUND` (404), `CONFLICT` (409), `PAYLOAD_TOO_LARGE` (413), `RATE_LIMITED` (429), `UPSTREAM_ERROR` (502), `NOT_IMPLEMENTED` (501).

---

## 1. Salud

### `GET /api/health`

```json
{
  "status": "ok",
  "version": "0.1.0",
  "db": "ok",
  "edmc_bridge": {"last_event_at": "2026-12-24T20:01:02Z", "connected": true},
  "spansh": {"last_sync_at": "2026-12-24T18:00:00Z", "last_error": null}
}
```

- `edmc_bridge` refleja solo eventos del plugin (`source='edmc'`), no el backfill de journals; `connected=true` si hubo un evento en los últimos 5 min.
- `bridge.outbox_pending` en `/api/settings` cuenta las líneas de `plugin_outbox.jsonl` (caché por mtime/tamaño).

---

## 2. Ingesta EDMC

### `POST /api/ingest/edmc`

- **Cabecera:** `X-Bridge-Token: <token de bridge.json>`
- **Límites:** máx. 200 eventos o 2 MB por lote; lotes mayores → `413`.
- **Respuesta:** `202 Accepted`

```json
{
  "batch_id": "uuid",
  "plugin_version": "0.1.0",
  "commander": "TAJAPERRO",
  "events": [
    {
      "event_uid": "sha1-estable",
      "kind": "journal",
      "event_type": "FSDJump",
      "event_timestamp": "2026-12-23T12:30:00Z",
      "system": "Rajito",
      "station": null,
      "entry": { "event": "FSDJump", "StarSystem": "Rajito", "...": "..." },
      "state": { "ShipID": 3, "Fuel": { "FuelMain": 32.0, "FuelReserve": 0.5 }, "Cargo": 0, "Credits": 9624271 }
    },
    {
      "event_uid": "sha1-estable-2",
      "kind": "dashboard",
      "event_timestamp": "2026-12-23T12:31:00Z",
      "entry": { "Flags": 16809992, "Fuel": 32.0, "Cargo": 0 }
    },
    {
      "event_uid": "sha1-estable-3",
      "kind": "cmdr_data",
      "event_timestamp": "2026-12-23T12:32:00Z",
      "summary": { "commander": "TAJAPERRO", "credits": 9624271, "ship": "mandalay", "docked": true }
    }
  ]
}
```

**Respuesta:**

```json
{"batch_id": "uuid", "accepted": 3, "duplicates": 0, "rejected": 0, "errors": []}
```

Reglas:

- Dedupe por `event_uid` en `ingest_events`; duplicados no son error.
- `journal` `Market` event actualiza `markets` con `source="edmc"` y `quote_updated_at = event_timestamp` solo si es más reciente. Solo aplica si el evento trae `Items[]` (algunas versiones del juego solo envían la cabecera; en ese caso no se toca el mercado).
- El lector de journals locales aplica la misma lógica con `source="journal"` para el estado y `source="edmc"` para las cotas de mercado (esquema permitido).
- La respuesta `202` implica que el estado del comandante ya quedó actualizado (precedencia por timestamp; empate `edmc` > `journal` > `capi` > `manual`).
- `cmdr_data` puede incluir un **resumen de mercado CAPI sanitizado** de la estación atracada (commodities, precios, stock, demanda, fecha); si no viene, el evento sigue siendo válido como estado del comandante. Aceptar solo campos permitidos; nunca tokens/cuerpos completos.
- Normalizar fechas a ISO UTC y commodities a `commodity_key`; guardar `display_name`.
- Un token inválido devuelve `401` sin revelar detalles.
- El plugin sanitiza y nunca envía tokens ni claves.

---

## 3. Estado del comandante

### `GET /api/commander/state`

```json
{
  "commander": "TAJAPERRO",
  "system": {"id64": 3382588642010, "name": "Rajito", "x": 125.9375, "y": -109.96875, "z": 21.28125},
  "station": {"name": "Baird Plant", "market_id": 3515448576},
  "docked": true,
  "on_foot": false,
  "ship": {"type": "mandalay", "id": 3, "name": "", "ident": "TA-22M"},
  "max_jump_range": 53.514061,
  "fuel": {"main": 32.0, "reserve": 0.5, "capacity_main": 32.0, "capacity_reserve": 0.5},
  "cargo": {"capacity": 8, "count": 0},
  "credits": 9624271,
  "event_timestamp": "2026-12-23T12:32:37Z",
  "source": "journal",
  "received_at": "2026-12-24T20:15:59Z",
  "is_stale": true,
  "age_minutes": 1903,
  "label": "Última sesión conocida"
}
```

- Si no hay estado: `404` con `code="NOT_FOUND"`.
- `is_stale=true` si han pasado >15 min desde la última evidencia (`event_timestamp`). `label` es `"En vivo"` cuando no está obsoleto y `"Última sesión conocida"` cuando sí.
- `source` ∈ `edmc` (plugin en vivo) | `journal` (lector local/backfill) | `capi` | `manual`.
- La respuesta incluye `simulation_overrides`: `null` o un objeto con los overrides fijados.

### `PUT /api/commander/state/simulation` (opcional MVP)

Permite fijar overrides de simulación devueltos junto al estado real (`simulation_overrides`); `DELETE` los limpia. Campos permitidos (lista blanca): `credits` (entero ≥0), `cargo_capacity` (entero ≥1), `cargo_count` (entero ≥0), `max_jump_range` (número >0). Valores inválidos o claves desconocidas → `400 INVALID_REQUEST`; sin estado → `404`. El frontend puede simular sin backend, pero este endpoint facilita compartir ajustes.

---

## 4. Sincronización Spansh

### `POST /api/sync/spansh`

Lanza sincronización de sistemas y estaciones UC (no bloquea).

```json
{"kind": "all"}
```

- `kind`: `all` | `systems` | `stations`. Por defecto `all`.
- Respuesta `202`:

```json
{"sync_id": 12, "status": "running"}
```

- Reglas: paginar desde `page=0`, `size=100`, rate limit ≤1 req/s; si ya hay una sincronización en curso → `409`. `kind` inválido o campos desconocidos → `400`.
- `stations` sincroniza primero `systems` si la BD aún no tiene sistemas UC; `all` hace sistemas, estaciones y luego los sistemas no UC con estaciones UC (`GET /api/system/{id64}`).

### `GET /api/sync/status`

```json
{
  "running": false,
  "last_run": {
    "id": 12, "kind": "all", "status": "done",
    "started_at": "2026-12-24T18:00:00Z", "finished_at": "2026-12-24T18:01:10Z",
    "counts": {"stage": "completed", "systems_uc": 522, "stations_uc": 1738, "stations_with_market": 1529, "stations_with_market_data": 1399, "market_quotes": 266940, "extra_systems": 19, "skipped_stations": 0},
    "error": null
  }
}
```

- `last_run` es el último `sync_run` (también mientras está `running`, con progreso parcial: `stage` = `starting|systems|stations|extra_systems|completed|error`, `pages_systems`, `pages_stations`, `pending_systems`). Cifras de referencia verificadas 2026-12-25: 522 sistemas UC, 1738 estaciones, 1529 con flag, 1399 con datos, 266 940 cotas y 19 sistemas no UC.
- Si el backend se reinicia con una sincronización a medias, se marca `status="error"` (`Sincronización interrumpida...`) al arrancar o al consultar el estado. `last_run.error` contiene el motivo legible (sin secretos).

---

## 5. Estaciones y mercados

### `GET /api/stations`

Parámetros de consulta:

| Parámetro | Tipo | Defecto | Descripción |
|---|---|---|---|
| `faction` | string | `Union Cosmos` | Facción controladora |
| `origin` | `system_id64` o `system_name` | sistema actual del comandante | Centro para distancia/radio |
| `within_ly` | number | `100` | Radio geográfico de candidatos |
| `has_market` | bool | `null` | Filtra por el flag de Spansh `has_market` (1529 estaciones UC al 2026-12-24) |
| `has_market_data` | bool | `true` | `true`: solo con datos de mercado reales (`market` no vacío; 1399 en UC, incluye 32 sin flag); `false`: solo sin datos; `null`: sin filtro |
| `max_price_age_days` | number o `null` | `30` (ajuste) | Antigüedad máxima (días); en la query `null`/`none` = sin límite (con advertencia); omitido = ajuste guardado |
| `include_unknown_freshness` | bool | `false` | Incluir estaciones sin fecha |
| `requires_large_pad` | bool | `false` | Solo pad grande |
| `allow_planetary` | bool | `true` | Incluir estaciones planetarias |
| `allow_player_owned` | bool | `false` | Incluir portaaviones de jugadores (`Drake-Class Carrier`, etc.) |
| `allow_restricted_access` | bool | `false` | Incluir carriers con acceso restringido (solo aplica si `allow_player_owned=true`) |
| `allow_permit_systems` | bool | `false` | Incluir sistemas que requieren permiso (`needs_permit`) |
| `allow_prohibited` | bool | `false` | Si `false`, no ofertar commodities incluidas en `prohibited_commodities` de la estación de venta (la estación en sí no se excluye por tener lista de prohibidas; se informa en `warnings`) |
| `max_distance_to_arrival_ls` | number | `null` | Distancia máxima de la estación a la estrella de llegada (LS) |
| `min_visits_30d` / `min_trending_24h` | number | `null` | Filtros informativos de actividad (no peligro) |
| `max_danger` | number | `null` | Umbral de peligro (score ≤) |
| `system_id64` | int | `null` | Filtro por sistema |
| `type` | string | `null` | Tipo de estación |
| `limit` / `offset` | int | `50` / `0` | Paginación |
| `sort` | string | `distance_ly` | `distance_ly`, `name`, `freshness`, `danger`, `distance_to_arrival_ls` (no hay orden por beneficio en el listado de estaciones) |

Semántica de filtros con datos desconocidos: `allow_planetary=false` excluye `is_planetary=true` o desconocido; `requires_large_pad=true` excluye `has_large_pad=false` o desconocido; `max_price_age_days` exige fecha y edad ≤ umbral (las desconocidas solo entran con `include_unknown_freshness=true` y sin límite de edad o con advertencia explícita).

Respuesta:

```json
{
  "count": 14,
  "origin": {"id64": 3382588642010, "name": "Rajito", "x": 125.9375, "y": -109.96875, "z": 21.28125},
  "within_ly": 100,
  "max_price_age_days": 30,
  "warnings": [],
  "stations": [ { "...": "StationSummary" } ]
}
```

- `warnings` avisa cuando no hay límite de antigüedad, cuando el límite supera 90 días, cuando se piden desconocidas con límite de edad y cuando hay commodities prohibidas con `allow_prohibited=false`.
- Los parámetros omitidos toman el valor guardado en Ajustes (`defaults` / `spansh`).

### `GET /api/stations/{market_id}`

`StationSummary` + servicios, economías, `raw` resumido y `freshness`. `404` si no existe en BD o no es UC con mercado (`has_market` o `has_market_data`; incluye estaciones con flag sin datos, con frescura `unknown`).

### `GET /api/stations/{market_id}/market`

Devuelve el mercado cacheado (normalmente ya cargado por la sincronización de `stations/search`); si no existe o está vencido (TTL `market_cache_ttl_hours`, 6 h por defecto, medido desde `fetched_at`), lo pide a `GET /api/station/{market_id}` de Spansh (sujeto a rate limit) y lo guarda. Si Spansh falla o ya hay un refresco en vuelo del mismo mercado, devuelve el último dato cacheado con `"cache_stale": true` y `error` informativo; si no hay caché previa, responde `502 UPSTREAM_ERROR`.

- `cached`: `true` si se sirvió desde SQLite sin descargar; `false` si se acaba de refrescar.
- `cache_stale`: `true` solo cuando se usa caché vencida o se devuelve un dato previo tras un fallo/refresco en curso.

```json
{
  "station": { "...": "StationSummary" },
  "freshness": { "...": "Freshness" },
  "cached": true,
  "cache_stale": false,
  "commodities": [
    {"commodity": "gold", "buy_price": 0, "sell_price": 48000, "supply": 0, "demand": 123456, "category": "Metals", "quote_updated_at": "2026-12-23T22:46:40Z", "source": "spansh"}
  ],
  "export_commodities": ["gold"],
  "import_commodities": ["..."],
  "updated_at": "2026-12-24T18:05:00Z"
}
```

### `POST /api/stations/{market_id}/refresh`

Fuerza consulta a Spansh del mercado; síncrono, devuelve `200` con el mismo objeto que `GET /api/stations/{market_id}/market` (`cached=false`). Respeta el rate limit global y devuelve `429 RATE_LIMITED` si ya hay un refresco en vuelo del mismo mercado o la cola (máx. 4) está llena. Si Spansh falla con caché previa devuelve `200` con `cache_stale=true` y `error`; sin caché previa, `502`.

---

## 6. Rutas

Los cálculos son **asíncronos y locales** (pueden tardar por la descarga de mercados bajo demanda; nunca por cálculos de Spansh). El cliente crea un job y hace polling de `GET /api/routes/jobs/{job_id}`. El planificador **no usa** `/api/trade/*` de Spansh como motor (ver D-015).

### `POST /api/routes/loops` (MVP)

```json
{
  "origin": {"type": "system", "system_id64": 3382588642010},
  "destination": null,
  "search_radius_ly": 100,
  "max_hop_distance_ly": 53.514061,
  "cargo_capacity": 8,
  "credits": 9624271,
  "max_price_age_days": 30,
  "include_unknown_freshness": false,
  "requires_large_pad": false,
  "allow_planetary": true,
  "allow_player_owned": false,
  "allow_restricted_access": false,
  "allow_permit_systems": false,
  "allow_prohibited": false,
  "max_distance_to_arrival_ls": null,
  "min_supply": 1,
  "min_demand": 1,
  "max_danger": null,
  "loop_size": 2,
  "top": 5,
  "simulation": false
}
```

- `origin`/`destination`: `EndpointUnit` (las 4 combinaciones): `{"type":"station","market_id"}` o `{"type":"station","system_name","station_name"}` o `{"type":"station","system_id64","station_name"}` o `{"type":"system","system_id64"}` / `{"type":"system","system_name"}`. `destination` puede ser `null` (loop cierra en el origen). Campos extra → `400 INVALID_REQUEST` (`extra=forbid`).
- Si `origin`/`destination` es sistema, se expanden sus estaciones UC con mercado (máx. `max_candidates` configurable, por defecto 5) y `effective` incluye `stations` con la estación concreta. Origen y destino se resuelven y validan en el `POST` (400 claro si no existe, no es UC, no tiene datos, no cumple filtros o está fuera del radio); el job guarda `request` original y `effective` calculado.
- `loop_size`: 2–5 paradas (default 2). `top`: número máximo de loops (default 5, 1–50). `search_radius_ly`: 1–500 (default 100).
- `max_price_age_days`, `max_danger`, `max_distance_to_arrival_ls`: **omitir** usa el valor de configuración (30 días para frescura; sin límite para peligro/llegada); **`null` explícito** = sin límite. La UI mapea "incluir antiguos" (90), "incluir obsoletos" (null/180) a `max_price_age_days` y muestra advertencia. **No** es `max_price_age` de Spansh (ese es un timestamp de corte).
- `cargo_capacity`, `credits`, `max_hop_distance_ly`: si se omiten, backend usa el estado real del comandante; con `simulation=true` usa `simulation_overrides` si existe. El request puede pasar valores explícitos que tienen prioridad.
- `min_supply`/`min_demand`: `supply` y `demand` deben ser ≥ valor (default 1) en el mercado de compra/venta.
- `allow_restricted_access` solo aplica si `allow_player_owned=true`; `allow_prohibited` controla si se permite vender/buscar en estaciones con commodities prohibidas (por defecto se omite la commodity y se advierte).
- Respuesta `202`:

```json
{"job_id": "9f1c...", "status": "queued", "mode": "loops"}
```

El job se ejecuta en un worker secuencial en segundo plano. Mercados ausentes o con edad > `market_cache_ttl_hours` se refrescan bajo demanda (máx. 10 por job, ≤1 req/s, deduplicados); si faltan datos del ancla o de un extremo obligatorio → job `error` `INVALID_REQUEST`; si falla un refresco con caché previa, se usa la caché y se advierte. Grafo acotado: máx. 500 estaciones candidatas, 12 tramos por estación y 5 oportunidades por tramo; búsqueda DFS de ciclos con máx. 100 000 evaluaciones y 25 s.

### `POST /api/routes/route` y `POST /api/routes/enroute`

Mismo esquema base con campos adicionales:

- `route`: `max_hops` (int), `loop_size` no aplica, `destination` obligatorio (estación/sistema).
- `enroute`: `destination` obligatorio, `min_hop_distance`, `min_closer`.

En el MVP estos endpoints existen en el contrato pero responden `501 NOT_IMPLEMENTED` con `{"error":{"code":"NOT_IMPLEMENTED","message":"Modo disponible después del MVP (loops)"}}`. El modelo de datos y el frontend ya los contemplan. No validan el cuerpo.

### `GET /api/routes/jobs/{job_id}`

```json
{
  "job_id": "9f1c...",
  "status": "done",
  "mode": "loops",
  "progress": {"stage": "completed", "poll_count": 7},
  "request": { "...": "request original" },
  "effective": {
    "origin": {"type": "station", "market_id": 3224557824, "station_name": "Reeves Orbital", "system": "Rajito", "system_id64": 3382588642010},
    "destination": null,
    "search_radius_ly": 100,
    "max_hop_distance_ly": 53.514061,
    "cargo_capacity": 8,
    "credits": 9624271,
    "max_price_age_days": 30,
    "include_unknown_freshness": false,
    "requires_large_pad": false,
    "allow_planetary": true,
    "allow_player_owned": false,
    "allow_restricted_access": false,
    "allow_permit_systems": false,
    "allow_prohibited": false,
    "max_distance_to_arrival_ls": null,
    "min_supply": 1,
    "min_demand": 1,
    "max_danger": null,
    "loop_size": 2,
    "top": 5,
    "simulation": false,
    "source": "local"
  },
  "result": {
    "count": 1,
    "results": [
      {
        "id": "loop-1",
        "mode": "loops",
        "origin": {"market_id": 3224557824, "station_name": "Reeves Orbital", "system": "Rajito"},
        "destination": {"market_id": 3224558080, "station_name": "Orban Dock", "system": "Rajito"},
        "stops": [
          {"market_id": 3224557824, "station_name": "Reeves Orbital", "system": "Rajito", "freshness": { "...": "Freshness" }, "danger": { "...": "Danger" }, "distance_origin_ly": 0.0},
          {"market_id": 3224558080, "station_name": "Orban Dock", "system": "Rajito", "freshness": { "...": "Freshness" }, "danger": { "...": "Danger" }, "distance_origin_ly": 0.0}
        ],
        "hops": [
          {
            "from": {"market_id": 3224557824, "station_name": "Reeves Orbital", "system": "Rajito", "freshness": { "...": "Freshness" }, "danger": { "...": "Danger" }},
            "to":   {"market_id": 3224558080, "station_name": "Orban Dock", "system": "Rajito", "freshness": { "...": "Freshness" }, "danger": { "...": "Danger" }},
            "commodity": "gold", "display_name": "Gold", "category": "Metals",
            "buy_price": 38000, "sell_price": 42000,
            "supply": 500, "demand": 2000,
            "tons": 8, "capital_needed": 304000,
            "profit_per_ton": 4000, "profit_total": 32000,
            "distance_ly": 0.0, "jumps": 0,
            "freshness": { "...": "Freshness (peor del tramo)" },
            "danger": { "...": "Danger (máximo del tramo)" }
          }
        ],
        "totals": {
          "profit_total": 64000, "capital_needed": 304000,
          "hops": 2, "jumps": 0, "distance_ly": 0.0,
          "worst_freshness": { "...": "Freshness" },
          "max_danger": { "...": "Danger" }
        },
        "source": "local",
        "warnings": []
      }
    ],
    "warnings": [],
    "reasons": [],
    "suggestions": [],
    "stats": {
      "candidates": 500, "candidates_total": 901, "edges": 5916,
      "evaluations": 5, "loops_found": 5, "anchors": 1,
      "markets_total": 500, "markets_cached": 500, "markets_fetched": 0,
      "markets_failed": 0, "markets_deferred": 0, "markets_stale_cache": 0
    }
  },
  "error": null,
  "created_at": "2026-12-24T18:10:00Z",
  "finished_at": "2026-12-24T18:10:42Z"
}
```

- `stops`: secuencia de paradas del ciclo sin repetir el origen al final; `destination` es la estación destino pedida si se indicó (el ciclo debe pasar por ella) o la última parada.
- `result.warnings`: advertencias globales (truncado de candidatos, sin límite de antigüedad, refresco fallido/omitido, saltos estimados); cada loop tiene sus propias `warnings`.
- `result.reasons` y `result.suggestions`: explicación y pistas cuando `count=0`.
- `progress.stage`: `resolving` → `markets` → `building_edges` → `searching` → `completed`; incluye contadores de mercados descargados/fallidos/cacheados y candidatos/tramos/anclas/evaluados/loops.
- Estados del job: `queued` | `running` | `done` | `error` | `cancelled`. En error: `{"error":{"code":"...","message":"..."}}`, por ejemplo `INVALID_REQUEST` (sin datos de mercado en un extremo obligatorio), `UPSTREAM_ERROR` o `INTERNAL_ERROR`.

**Reglas de validación de resultados:**

- **Planificador 100 % local** sobre SQLite; no se llama a `/api/trade/*` de Spansh en el MVP. Si en el futuro se usa como comparador, sus resultados se descartan salvo validación local completa.
- Origen y destino (y todas las paradas) pertenecen a Union Cosmos (`stations.controlling_minor_faction='Union Cosmos'`), tienen **datos de mercado** (`has_market_data=true`, no basta el flag `has_market`) y cumplen filtros de elegibilidad (planetary, carrier/restricted, permit, prohibited), `max_price_age_days`/`include_unknown_freshness`, pad, `max_distance_to_arrival_ls`, `min_supply`/`min_demand` y `max_danger`. Una estación UC puede estar en un sistema no controlado por UC (15 sistemas/27 estaciones hoy); sigue siendo válida si cumple los filtros y se conoce su coords/seguridad.
- Cada tramo cumple `max_hop_distance_ly`; los candidatos están dentro de `search_radius_ly` del origen; `tons > 0`; `profit_per_ton > 0`; `buy_price > 0`; `sell_price > buy_price`; si la commodity está en `prohibited_commodities` del destino y `allow_prohibited=false`, el tramo no se usa.
- Cálculo secuencial: `cash=credits`; por tramo `tons=min(cargo_capacity, supply_origen, demand_destino, floor(cash/buy_price))`; tras vender, `cash += tons*(sell_price - buy_price)`. Si `credits` no cubre un tramo, se reduce `tons` o se descarta con advertencia de déficit.
- `capital_needed` total es el pico de caja `max_i(C_i − Σ_{j<i} profit_total_j)`; `profit_total` del loop es la suma de tramos (cada tramo reutiliza la bodega; no hay `totals.profit_per_ton`).
- `worst_freshness` es la peor de los tramos (si una estación es `unknown`, el tramo y la ruta son `unknown` con advertencia); `max_danger` el máximo (si un sistema es desconocido, `unknown=true`).
- `warnings`: p. ej. "precio sin fecha", "demanda insuficiente", "créditos insuficientes para todo el tramo", "commodity prohibida en destino omitida", "sistema sin coords/seguridad (no evaluable en radio)", "sin datos de salto exactos (estimación euclídea)", "resultados Spansh descartados por paradas no UC" (solo comparador).
- El progreso del job (`progress`) informa etapa, mercados descargados/cacheados y candidatos evaluados; `status="error"` con motivo claro si falta base o no hay datos.

### `POST /api/routes/jobs/{job_id}/cancel`

Marca el job como `cancelled` si aún está pendiente o en ejecución (el worker lo detiene en el siguiente punto de control); `404 NOT_FOUND` si no existe; `409 CONFLICT` si ya terminó. `GET /api/routes/jobs/{job_id}` devuelve `404 NOT_FOUND` para ids inexistentes o con formato inválido.

---

## 7. Ajustes y diagnóstico

### `GET /api/settings`

Devuelve solo ajustes no secretos: radio por defecto, antigüedad máxima, TTL, intervalo Spansh, puerto, simulaciones, límites, etc. **Nunca** tokens ni keys.

```json
{
  "defaults": {"search_radius_ly": 100, "max_price_age_days": 30, "loop_size": 2, "max_candidates": 5},
  "spansh": {"min_interval_seconds": 1.0, "market_cache_ttl_hours": 6, "job_poll_seconds": 2.0},
  "bridge": {"connected": true, "last_event_at": "2026-12-24T20:01:02Z", "outbox_pending": 0}
}
```

### `PUT /api/settings`

Actualiza ajustes permitidos (lista blanca: `defaults` y `spansh`); valores inválidos o claves desconocidas → `400 INVALID_REQUEST`. Persiste en `config.json` de forma atómica y devuelve la misma estructura que `GET /api/settings`; nunca tokens. `server.port` es de solo lectura.

### `GET /api/diagnostics`

Resumen para soporte: versión, estado DB (versión de esquema y tamaño), últimas sincronizaciones, últimos jobs, contadores de ingesta, últimas 30 líneas de log redactadas. Sin secretos, tokens ni rutas de archivos.

---

## 8. Integraciones externas usadas por el backend

| Integración | Uso | Notas de implementación |
|---|---|---|
| Spansh `/api/systems/search`, `/api/stations/search` | Sincronización UC; `stations/search` ya incluye `market[]`, `market_updated_at`, `prohibited_commodities` | JSON; filtros `{"value":...}`; `size=100`; `page` desde 0; ≤1 req/s; campos nulos omitidos; sin coords de sistema en estaciones (usar systems/search o `/system/{id64}`) |
| Spansh `/api/station/{market_id}` | Detalle/refresco de estación y mercado (TTL) | Cachear con TTL; normalizar ISO/epoch; mostrar `freshness`; fallback `cache_stale` |
| Spansh `/api/system/{id64}` | Coords/seguridad de sistemas no UC con estaciones UC (15 hoy) | Usar coords `x/y/z`, `security`, `needs_permit`, `controlling_minor_faction_state` |
| Spansh `/api/trade/loops` | **No usado en MVP** (solo comparador opcional) | No filtra por facción; si se usa, validación local total; form-urlencoded; `202 job`; polling `/api/results/{job}`; `max_price_age` epoch; booleanos `"0"`/`"1"` |
| Spansh `/api/trade/route`, `/enroute` | Post-MVP | Mismo flujo async y mismas advertencias; no motor MVP |
| Spansh `/api/generic/route` | Saltos exactos (opcional) | form-urlencoded; parámetros de nave |
| EDMC plugin | Estado en vivo y mercados (`Market`; CAPI resumen opcional) | Hooks públicos de EDMC; outbox local; token |
| Journals locales | Respaldo/reconciliación | Polling de archivo + `Status.json`; cursors en DB |
| Inara API | **No usado en MVP** | La key disponible está ligada a "E:D Market Connector" |
| EDDN | Fase posterior | `commodity-v3.0` selectivo por estaciones vigiladas |

### 8.1 Contrato con el plugin EDMC (resumen para implementación)

- El plugin lee `%LOCALAPPDATA%\EliteTradePlanner\bridge.json` (`url`, `token`).
- Encola eventos con `event_uid` determinista; agrupa y hace `POST /api/ingest/edmc`.
- Ante `401`, registra error local sin mostrar el token; ante `5xx`/timeout, reintenta con backoff desde el outbox.
- En `journal_entry`: whitelist de campos de `state` (Ship, ShipID, Fuel, Cargo, Credits, Docked, OnFoot, LegalState) para no enviar inventarios completos.
- En `cmdr_data`: solo resumen (commander, credits, ship, docked, system/station si están); opcionalmente resumen de mercado CAPI sanitizado si está disponible; nunca tokens.
- En `dashboard_entry`: Flags, Fuel, Cargo, LegalState, timestamp.
- `plugin_start3` debe ser rápido: no hacer red síncrona en el arranque; el worker se inicia en hilo daemon.
- El plugin solo envía por HTTP a loopback (o HTTPS si la URL no es loopback), sin proxies del sistema, con timeout de 2 s y lotes de hasta 20 eventos / 512 KB.
- El outbox `plugin_outbox.jsonl` guarda `{"commander": ..., "event": {...}}` por línea, se compacta tras `202` y tiene límites de 5000 eventos / 5 MB; nunca contiene el token.
