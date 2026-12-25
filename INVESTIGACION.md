# Investigación: datos públicos de Elite Dangerous para una app web de comercio

- **Fecha:** 2026-12-24 (revisión y verificación en vivo: 2026-12-24; estado del proyecto actualizado 2026-12-25)
- **Estado:** investigación cerrada; datos verificados y corregidos; proyecto implementado en Fases 0–5 (backend, frontend y plugin EDMC; Fase 6 pendiente). Este documento conserva los datos de investigación del 2026-12-24
- **Alcance:** fuentes de datos, APIs, límites de uso, estado del comandante, datos de la facción Union Cosmos y decisiones de diseño iniciales
- **Implementación:** ver [README](README.md) y [Roadmap](docs/ROADMAP.md)

Documentos relacionados: [README](README.md), [knowledge.md](knowledge.md), [Requisitos](docs/REQUISITOS.md), [Arquitectura](docs/ARQUITECTURA.md), [Modelo de datos](docs/MODELO_DATOS.md), [API](docs/API.md), [Roadmap](docs/ROADMAP.md), [Operaciones](docs/OPERACIONES.md), [Decisiones](docs/DECISIONES.md), [Herramientas](docs/HERRAMIENTAS.md), [Brechas](docs/BRECHAS.md).

---

## 0. Resumen ejecutivo

- **Fuente principal:** API pública de **Spansh** (sin autenticación) para sistemas, estaciones y mercados de **Union Cosmos**. `stations/search` ya devuelve el **mercado completo** por estación (verificado 2026-12-24), así que una sola pasada paginada sincroniza universo y mercados. El **cálculo de rutas es local** sobre mercados cacheados; los endpoints `/api/trade/*` no filtran por facción (ver 2.1.3 y D-015). Probada con datos reales.
- **Estado del comandante y la nave:** journals locales + **puente de EDMC desde el día 1** (plugin que reenvía eventos a la app local). CAPI de Frontier se usa a través de EDMC, sin extraer ni copiar tokens.
- **Spansh web/plugins:** no hay sistema de plugins oficial; su live journal es interno de su SPA. Los plugins EDMC existentes relacionados con Spansh son de navegación, no de comercio UC; ver [docs/HERRAMIENTAS.md](docs/HERRAMIENTAS.md).
- **Inara API:** no sirve para mercados, estaciones ni búsqueda por facción. Solo expone `getCommanderProfile` y `getCommunityGoalsRecent` como lecturas. La API key disponible está ligada al `appName` `"E:D Market Connector"`.
- **EDDN:** complemento útil para frescura de mercados; EDDB está extinto.
- **EDSM:** solo enriquecimiento; su filtro por facción no funciona.
- **Riesgo principal de calidad:** los mercados de Spansh pueden estar desactualizados: de 1399 estaciones UC con datos de mercado, 788 tienen más de 180 días (2026-12-24). La **frescura del mercado** será un ítem obligatorio en toda estación y ruta.
- **Volumen de Union Cosmos (censo completo verificado 2026-12-24):** 521 sistemas controlados por UC, 1738 estaciones UC (1529 con flag `has_market=true`; 1399 con datos de mercado reales; 162 con flag pero sin datos), 267 168 cotas de mercado. 27 estaciones con mercado están en 15 sistemas controlados por otra facción.
- **Estado actual del comandante:** nave Mandalay, rango de salto 53.514061 ly, bodega 8 t, créditos 9 624 271, sistema Rajito (controlado por Union Cosmos).

### Decisiones ya tomadas

1. **Extremos cruzados permitidos:** origen y destino pueden ser estación o sistema; los 4 pares son válidos:
   estación→estación, estación→sistema, sistema→estación y sistema→sistema.
2. **Tres modos de viaje:** `loops`, `route` y `enroute`. El **MVP empieza por `loops`**, pero la arquitectura y el modelo de datos soportan los tres.
3. **EDMC integrado desde el principio** mediante un plugin puente local.
4. **Peligrosidad:** índice explicable basado en seguridad del sistema (y factores adicionales documentados).
5. **Radio y antigüedad:** definidos en [docs/REQUISITOS.md](docs/REQUISITOS.md); resumen en la sección 8.
6. **Frescura del mercado:** sale como ítem visible con fecha, edad, estado y fuente en estaciones, tramos y rutas.
7. **Planificador UC local:** `loops` del MVP se calcula localmente sobre SQLite/mercados cacheados; Spansh `/trade/*` solo comparador opcional (no filtra por facción).
8. **Filtros de elegibilidad** explícitos con defaults conservadores (`allow_planetary=true`, `allow_player_owned=false`, `allow_restricted_access=false`, `allow_permit_systems=false`, `allow_prohibited=false`, `requires_large_pad=false`).
9. **Normalización estricta:** timestamps ISO/epoch, commodities con clave canónica, booleanos de Spansh `"0"`/`"1"` u omitir.

---

## 1. Entorno local y estado actual del comandante

### 1.1 Archivos y rutas relevantes

| Elemento | Ruta |
|---|---|
| Workspace | `C:\Users\DeadW\dev\Elite` |
| Journals | `%USERPROFILE%\Saved Games\Frontier Developments\Elite Dangerous` |
| EDMC | `C:\Program Files (x86)\EDMarketConnector` |
| Config EDMC (secretos) | `%LOCALAPPDATA%\EDMarketConnector\config.toml` |
| Logs EDMC | `%LOCALAPPDATA%\EDMarketConnector\logs\EDMarketConnector-debug.log` |
| Plugins locales EDMC | `%LOCALAPPDATA%\EDMarketConnector\plugins\` (verificado 2026-12-24: `BGS-Tally`, `EDMCModernOverlay`) |
| Key Inara | `INARA API.txt` en el workspace (secreto, no versionar) |

- Entorno disponible: Python 3.14.4 (y 3.13 instalado), Node 24.15.0, npm 11.12.1, git 2.54.0.
- El workspace **no es un repositorio git** actualmente.
- Plugins integrados de EDMC usados como referencia: `inara.py`, `eddn.py`, `edsm.py`, `spansh_core.py`, `coriolis.py`, `edsy.py`, `edastro_core.py`.
- EDMC ya está configurado con el comandante `TAJAPERRO`, envío a Inara activo y sesión CAPI de Frontier activa. El plugin puente convivirá con estas integraciones sin reemplazarlas.

### 1.2 Datos del comandante (Inara + locals)

- **Comandante:** `TAJAPERRO`
- **Inara:** `userID 548720`, rango `Recruit`, escuadrón **Union Cosmos** (`squadronID 878`, 1253 miembros), lealtad preferida `Independent`.
- **Journal más reciente:** `Journal.2026-12-24T160505.01.log` → sesión breve de ~20:04Z a 20:15:58Z con `Fileheader`, 2 `Friends` (20:05:48Z, 20:06:47Z) y `Shutdown` (20:15:58Z), sin eventos de vuelo. El jugador estaba fuera del juego o en menú; los últimos datos de vuelo son del día anterior.
- **Último `Loadout` válido** (`2026-12-23T12:32:37Z`, `Journal.2026-12-23T083043.01.log`):

| Campo | Valor |
|---|---|
| Nave | Mandalay (`ShipID 3`) |
| Identificador | `TA-22M` (nombre vacío) |
| Rango de salto actual | `53.514061 ly` |
| Capacidad de carga | `8 t` |
| Combustible | `32.0 t` principal + `0.5 t` reserva |
| Masa sin carga | `248.100006 t` |
| Valor casco / módulos | `17 639 220` / `10 483 921` CR |
| Rebuy | `1 406 157` CR |
| Módulos clave | FSD 5A con sobrecarga, fuel scoop 6C, escudo 3C, hangar SRV 2, ordenador de atraque avanzado |

- **Última ubicación conocida:**

| Campo | Valor |
|---|---|
| Sistema | Rajito (`SystemAddress 3382588642010`) |
| Coordenadas | `X=125.9375, Y=-109.96875, Z=21.28125` |
| Facción de sistema | **Union Cosmos** |
| Seguridad / gobierno | `High` / `Dictatorship` |
| Economía / población | `Agri` / `9 757 465 074` |
| Último atraque | `Baird Plant` (`CraterOutpost` / Planetary Outpost, `MarketID 3515448576`, servicios sin `market`; **sin mercado**) |
| Créditos | `9 624 271` CR (verificado en `LoadGame` 2026-12-23T12:32:21Z) |
| Carga actual | `0 t` |
| Estado `Status.json` | timestamp `2026-12-24T20:15:59Z`, `Flags 0` (juego cerrado; sesión sin vuelo) |

- **Consecuencias de diseño:**
  - Con 8 t de bodega y ~9.6 M CR, el beneficio total depende mucho del beneficio por tonelada; la UI debe usar datos reales del journal y permitir simular bodega/créditos futuros.
  - El rango de salto debe leerse del journal y permitir sobrecarga/inyecciones/neutron como opciones.
  - `Status.json` puede estar obsoleto cuando el juego está cerrado; mostrar siempre la antigüedad del estado y no confiar en un timestamp viejo.
  - El journal más reciente puede ser una sesión sin vuelo: hay que buscar el último estado válido (journal + estado persistido en la app).

### 1.3 Rajito como ejemplo de estaciones

- ~49 estaciones/portaaviones en el sistema (incluye FleetCarriers).
- Estaciones con mercado verificadas en la respuesta de Spansh:
  - `Reeves Orbital`: `market_id 3224557824`, Orbis, pads L7/M12/S8, actualizado `2026-12-23T22:46:40Z` (verificado de nuevo 2026-12-24; ~85 commodities en mercado).
  - `Orban Dock`: `market_id 3224558080`, Outpost.
  - `Smyth Orbital`, `Koolhaas Orbital`, `Bullialdus Hub` (Coriolis, actualizado `2026-12-08T02:41:39Z`), entre otras; también varios asentamientos/hubs planetarios con mercado.
- Sin mercado: `Sandage Port`, `Wickramasinghe Hub`, `Sheremetevsky Terminal`, `Baird Plant` (Planetary Outpost; `has_market` no presente y sin `market_updated_at`).
- Incluso dentro de Rajito las fechas de actualización varían mucho; la frescura debe mostrarse por estación y por ruta.

---

## 2. Fuentes de datos

### 2.1 Spansh API (fuente principal)

- **Base:** `https://www.spansh.co.uk/api`
- **Documentación:** `https://docs.spansh.co.uk/` (spec OpenAPI descargada durante la investigación; no se versiona aquí).
- **Autenticación:** ninguna.
- **Límites:** no se encontraron límites publicados ni cabeceras `X-RateLimit`. Política conservadora acordada: ≤1 req/s, caché persistente, peticiones secuenciales, backoff exponencial ante 429/5xx.
- **Trabajos asíncronos:** las rutas se encolan (en un ejemplo tardaron decenas de segundos); polling espaciado de 2–5 s.

#### 2.1.1 Búsqueda de sistemas y estaciones

- `POST /api/systems/search` (JSON)
- `POST /api/stations/search` (JSON)

Cuerpo:

```json
{
  "filters": {
    "controlling_minor_faction": { "value": "Union Cosmos" },
    "has_market": { "value": true }
  },
  "size": 100,
  "page": 0
}
```

Reglas verificadas:

- Los filtros **deben** ser objetos `{"value": ...}`; valores planos devuelven `400 {"error":"Invalid request"}`.
- `size` máximo real: **100**. Valores mayores se comportan de forma inesperada.
- **Paginación:** la primera página es `page=0`. `page=1` devuelve `from=100` (salta los primeros 100 resultados). El campo `from` del cuerpo no filtra. Paginar `page=0,1,2...` hasta agotar `count`.
- Respuesta: `{count, from, reference (Sol), results, search, search_reference, size}`.

Campos útiles reales de estación (`results` de `/stations/search`, de `searchable_fields`):

`name`, `system_name`, `system_id64`, `market_id`, `has_market`, `type`, `controlling_minor_faction`, `controlling_minor_faction_influence`, `government`, `has_large_pad`, `large_pads`, `medium_pads`, `small_pads`, `is_planetary`, `is_dssa_carrier`, `carrier_name`, `carrier_docking_access`, **`market`**, **`market_updated_at`**, **`prohibited_commodities`**, **`export_commodities`**, **`import_commodities`**, `distance_to_arrival`, `updated_at`, `economies`, `primary_economy`, `secondary_economy`, `services`, `visits_all_time`, `visits_6h/12h/24h/7d/30d`, `trending_24h`, `state` (estado de estación: `Construction`, `DamagedHuman`), `system_population`, `system_primary_economy`, `system_power`, `system_power_state`, `system_region`, `system_is_colonised`, `system_is_being_colonised`, `modules`, `ships`, etc.

Reglas reales verificadas 2026-12-24:

- **`market` viene en `stations/search`** cuando hay datos: `[{commodity, category, buy_price, sell_price, supply, demand}]` (sin timestamp por commodity). El `market_updated_at` de la estación aplica a todas sus cotas. También vienen `prohibited_commodities` (`[{"name":"Slaves"}]`), `export_commodities`, `import_commodities`.
- **Los campos nulos/ausentes se omiten:** `has_market` no aparece cuando es falso (1529 con `true`, 209 sin clave); `market_updated_at` y `market` faltan cuando no hay mercado; `is_dssa_carrier`, `carrier_name` y `carrier_docking_access` no aparecieron en ninguna de las 1738 estaciones UC (no hay portaaviones de jugador entre ellas). Parsear con `.get()` y valores por defecto.
- **`has_market` no es fiable al 100 %:** 32 estaciones tienen `market` y `market_updated_at` pero sin flag `has_market`; 162 tienen `has_market=true` y sin datos de mercado. El planificador debe basarse en datos de mercado reales (`market` no vacío), no solo en el flag.
- **`type` puede faltar** (94 estaciones UC, 20 con datos de mercado; incluye Construction Sites): guardar `NULL`/desconocido, no inventar tipo.
- **`is_player_owned` no existe** en `stations/search`; derivación propuesta de `type`/`carrier_name`/`is_dssa_carrier` (no verificable hoy con datos UC porque no hay carriers). `requires_permit` proviene de `systems.needs_permit` (0 sistemas UC actualmente con permiso).
- **`stations/search` no trae coords** del sistema (`system_x/y/z` no están); solo `distance` respecto a Sol y `system_id64`. Para distancia/radio usar las coords de `systems/search`; si el sistema no es UC (ver abajo), `GET /api/system/{id64}`.
- **Sistemas:** los resultados de `/systems/search` omiten `state` (nulo en los 521); el estado de la facción controladora está en `controlling_minor_faction_state` (`Expansion` 199, `Civil Unrest` 15, `Election` 9, `Boom` 5, `War` 4, nulo 283). Usar ese campo para el modificador de peligro.

Campos útiles de sistema (`results` de `/systems/search`, 44 `searchable_fields`):

`name`, `id64`, `security`, `population`, `government`, `primary_economy`, `secondary_economy`, `controlling_minor_faction`, `controlling_minor_faction_state`, `controlling_power`, `power`, `power_state`, `needs_permit`, `known_permit`, `is_colonised`, `is_being_colonised`, `stations`, `bodies`, `body_count`, `region`, coords `x/y/z`, `thargoid_war_state/progress/days_remaining/failure_state/ports_remaining/success_reached/success_state` (todos nulos en UC actualmente), etc.

Consultas probadas:

| Consulta | `count` |
|---|---:|
| Sistemas con `controlling_minor_faction = Union Cosmos` | **521** |
| Estaciones con `controlling_minor_faction = Union Cosmos` | **1738** |
| Estaciones UC con `has_market = true` | **1529** (1399 con datos de mercado reales: 1367 de ellas + 32 sin flag) |
| Sistemas no UC que contienen estaciones UC | **15 sistemas** (27 estaciones UC con mercado) |

#### 2.1.2 Detalle de estación y sistema

- `GET /api/station/{marketId}` → `{record: {..., market: [{commodity, buy_price, sell_price, demand, supply, category}], prohibited_commodities, export_commodities, import_commodities, services, modules, ships, ...}}`.
- `GET /api/system/{id64}` → registro del sistema con `stations`, `minor_faction_presences`, seguridad, coords `x/y/z`, `needs_permit`, `controlling_minor_faction_state`, etc.
- `GET /api/{kind}/searchable_fields` y `/api/{kind}/sortable_fields` funcionan. El detalle de estación pesa decenas de KB (p. ej. 112 KB en Paczynski Station); `stations/search` pesa más porque trae mercados de 100 estaciones por página (~9 MB por página; ~140 MB el universo UC completo).
- Ejemplo: `GET /api/station/3224432384` (Paczynski Station, Lwena) devolvió ~112 KB con mercado completo actualizado `2026-12-22`. `GET /api/station/3224557824` (Reeves Orbital) verificado 2026-12-24.

#### 2.1.3 Rutas comerciales de Spansh (asíncronas; **no usadas como motor MVP**)

- `POST /api/trade/loops`
- `POST /api/trade/route`
- `POST /api/trade/enroute`

**Formato obligatorio:** `application/x-www-form-urlencoded`. Enviar JSON devolvió `202` pero ignoró los parámetros (`parameters: {}`) y calculó con valores por defecto de toda la galaxia.

Parámetros de `loops` (form):

`near_market_id`, `within`, `loop_size`, `top`, `trips_per_station`, `min_supply`, `max_hop_distance`, `allow_mined`, `requires_large_pad`, `allow_prohibited`, `allow_planetary`, `allow_player_owned`, `allow_restricted_access`, `permit`, `max_system_distance`, `max_price_age`.

Semántica verificada (2026-12-24):

- **Booleanos:** enviar `"false"` se interpretó como verdadero (`allow_planetary:1`, `allow_player_owned:1`); usar `"0"`/`"1"` u **omitir** (omitido no aparece en `parameters` y equivale a false).
- **`max_price_age`:** es un **timestamp Unix de corte en segundos**, no días. Enviado `now - 30*86400` → devuelto `parameters.max_price_age="1795555687"`. Nuestro campo interno `max_price_age_days` se convierte a `int(now_ts - days*86400)`.
- **Filtros traducidos:** `allow_planetary` = "Include planetary stations in the route"; `allow_player_owned` = "Include Fleet Carriers owned by players"; `allow_restricted_access` = carriers con acceso restringido (solo relevante con player-owned); `allow_prohibited` = "Include goods which are illegal in the destination system"; `permit` = "Allow systems which require permits"; `requires_large_pad` = "Filter out stations which do not have a large pad"; `maximum_distance_to_arrival` (LS), `minimum_hop_distance`, `starting_capital`, `maximum_cargo`.
- **No filtra por facción:** un job anclado en la estación UC **Reeves Orbital** (`near_market_id=3224557824`, Rajito) devolvió paradas no UC: **QZF-89Z** (`market_id` 3705072384, Hyperborea, **Fleet Carrier**), **Dolgov Vision** (Coastakal), **Fabian City** (HIP 20277) y **Bolkow Terminal** (Calennero). Con flags 0 devolvió Fabian City / Bolkow Terminal. Conclusión: **no usar `/trade/loops` como planificador UC**; planificador local sobre mercados cacheados y, si se usa, validación local total.

Parámetros de `route` (form):

`starting_market_id`, `starting_capital`, `max_cargo`, `max_hops`, `max_hop_distance`, `unique`, etc.

`enroute` añade: `ending_market_id`, `min_hop_distance`, `min_closer`, etc.

Flujo:

1. `POST` → `202 {"job": "<id>", "status": "queued"}`
2. `GET /api/results/{job}` → poll hasta `state:"completed"`, `status:"ok"`; el primer poll puede devolver `state:"started"`. La respuesta completa tiene `{created_at, job, parameters, result, state, status, updated_at}`. El término es `result` (no `results`), con `result.loops[]`.
3. Resultado de `loops` (ejemplo real): `result.loops[]` con `average_profit`, `hops[]`; cada hop tiene `commodity {name, profit, source_commodity {buy_price, demand, sell_price, supply}, destination_commodity {buy_price, demand, sell_price, supply}}`, `source`/`destination {distance_to_arrival, market_id, market_updated_at (epoch segundos), station, system, system_id64, x, y, z}`, `distance` (ly), `profit`. Los parámetros enviados se devuelven en `parameters` para verificar que se interpretaron.
4. **Formatos de fecha mezclados:** `stations/search` y `GET /station/{id}` dan `market_updated_at` ISO UTC (`"2026-12-23T22:46:40Z"`); `/trade/*` da epoch en segundos. Normalizar siempre.
5. **Nombres de commodities:** Spansh usa Title Case (`Gold`, `Tritium`, `Advanced Medicines`, `Occupied Escape Pod`, `Slaves`); EDMC/EDDN usan minúsculas. Guardar clave canónica + `display_name`.
6. Los jobs terminaron en ~6 s en pruebas, pero no asumir latencia fija; para el MVP no hay jobs Spansh de rutas.

#### 2.1.3.1 Campos, filtros y detalle de estación (ampliación 2026-12-24)

- `GET /api/stations/searchable_fields` → `{"fields":[...]}` (65 campos); existen endpoints `/field_values/...` (p. ej. autocomplete de facción). `GET /api/systems/searchable_fields` (44 campos).
- `GET /api/station/3224557824` (Reeves Orbital, Rajito) confirmó: `market_updated_at` ISO `2026-12-23T22:46:40Z`, `prohibited_commodities:[{"name":"Slaves"}]`, `export_commodities`, `import_commodities`, `services` (29 entradas), `market` (~85 commodities), `is_planetary:false`, `has_large_pad:true`, `large_pads:7`, `medium_pads:12`, `small_pads:8`, `distance_to_arrival:358.19`, `controlling_minor_faction:"Union Cosmos"`, coords `system_x/y/z`.
- Datos de `stations/search` de la misma estación: incluye `market[]`, `market_updated_at`, `prohibited_commodities`, `type:"Orbis Starport"`, `system_id64:3382588642010`, `market_id:3224557824` (sin `system_x/y/z`); otra muestra: `Reeves Vision` (Paesui Xena, `market_id` 3224941056, Outpost, fecha `2026-08-28`).
- **Semántica de precios verificada:** `buy_price` = lo que paga el jugador al comprar en la estación (hay `supply`); `sell_price` = lo que paga la estación al jugador (hay `demand`). Ej.: Algae `buy_price 65 / sell_price 39 / supply 8743 / demand 1`; Advanced Medicines `buy_price 0 / sell_price 1733 / supply 0 / demand 580527`.
- La estación de ejemplo `Reeves Orbital` es útil como fixture de integración, no como garantía de frescura.

#### 2.1.4 Ruta de saltos exacta

`POST /api/generic/route` (form urlencoded):

`source_system`, `destination_system`, `algorithm` (por defecto `beam`), `base_mass`, `optimal_mass`, `tank_size`, `internal_tank_size`, `max_fuel_per_jump`, `fuel_multiplier`, `fuel_power`, `range_boost`, `ship_build` (SLEF/Coriolis), `cargo`, `reserve_size`, `is_supercharged`, `use_supercharge`, `use_injections`, `use_injections_when_required`, `exclude_secondary`, ...

Alternativa: usar `NavRoute.json`/eventos `NavRoute` del journal cuando el usuario traza la ruta en el juego.

#### 2.1.5 Dumps

- `https://downloads.spansh.co.uk/galaxy_1day.json.gz` (~1.09 GB, `HEAD 200`).
- No recomendado para tiempo real; solo si se necesita una copia completa. El MVP no los usa.

#### 2.1.6 Estadísticas reales de Union Cosmos (censo completo verificado 2026-12-24)

Descarga completa con paginación `page=0...`, `size=100`, ≤1 req/s (40 peticiones de verificación: 6 de sistemas, 18 de todas las estaciones UC y 16 de `has_market=true`; en producción bastan 6 + 18 porque `stations/search` ya trae los mercados). Totales confirmados por `count` y recuento real de resultados:

- **521 sistemas** controlados por Union Cosmos (`systems/search`).
- **1738 estaciones** con `controlling_minor_faction = Union Cosmos` (`stations/search`).
- **1529 estaciones** con `has_market=true`; **1399** con `market` y `market_updated_at` reales (1367 de las anteriores + 32 sin flag); **162** con flag pero sin datos de mercado.
- **267 168 cotas** de mercado en las 1399 estaciones con datos; **27** estaciones con mercado están en **15 sistemas controlados por otra facción** (p. ej. `HIP 19305`, `Col 285 Sector XK-O d6-155`).
- Ninguna estación UC es portaaviones de jugador (`carrier_name`/`is_dssa_carrier`/`carrier_docking_access` ausentes en las 1738) y ningún sistema UC requiere permiso (`needs_permit` falso en los 521).
- 94 estaciones UC no tienen `type` (incluyen Construction Sites); 20 de ellas tienen datos de mercado.

**Seguridad de sistemas (n=521):**

| Seguridad | Sistemas |
|---|---:|
| Low | 368 |
| Medium | 98 |
| High | 52 |
| Anarchy | 3 |

**Distancias desde Rajito (n=521):**

| Radio | Sistemas UC |
|---|---:|
| ≤30 ly | 35 |
| ≤50 ly | 97 |
| ≤100 ly | 160 |
| ≤200 ly | 237 |
| ≤500 ly | 482 |
| ≤1000 ly | 484 |

- Mínima 0 ly (Rajito), máxima 7578.8 ly.
- Sistemas UC más cercanos: Rajito (High), 4.7 ly `ICZ IW-W c1-13` (Low), 5.5 ly `ICZ KR-V b2-1` (High), 6.0 ly `ICZ KR-V b2-5` (Low), 6.2 ly `ICZ IW-W c1-14` (Low), 7.0 ly `ICZ KR-V b2-3` (Medium), 7.3 ly `Kharaitis` (Medium), 7.5 ly `ICZ KR-V b2-4` (Low), 12.0 ly `HIP 18387` (Low), 13.9 ly `Sippi` (Medium), 14.5 ly `Hranbi` (Low). Otros: 29.2 ly `Ambo` (Medium), 42.5 ly `Potres` (High), 48.5 ly `Lwena` (Medium), 55.4 ly `Arikara` (High), 68.4 ly `Jimara` (High). Gobierno `Dictatorship` en los revisados.

**Estaciones con datos de mercado (n=1399):**

| Tipo | Estaciones |
|---|---:|
| Settlement | 592 |
| Outpost | 317 |
| Coriolis Starport | 140 |
| Planetary Outpost | 131 |
| Orbis Starport | 74 |
| Planetary Construction Depot | 37 |
| Dodec Starport | 30 |
| Asteroid base | 20 |
| Planetary Port | 19 |
| Ocellus Starport | 15 |
| Space Construction Depot | 4 |
| Sin `type` (desconocido) | 20 |

- Con pad grande: **840**; planetarias (`is_planetary=true`): **765**.
- Frescura del mercado (`market_updated_at`, referencia 2026-12-24):

| Antigüedad | Estaciones |
|---|---:|
| ≤7 días | 62 |
| 8–30 días | 110 |
| 31–90 días | 238 |
| 91–180 días | 201 |
| >180 días | 788 |
| Sin datos de mercado (`market` vacío/ausente; `has_market=true`) | 162 |

- Estaciones UC con datos de mercado dentro de 50/100/200/500 ly de Rajito (solo 1373 con coords en el conjunto de sistemas UC; faltan 26 en los 15 sistemas no UC): `615 / 897 / 997 / 1355`.

**Conclusión:** hay volumen suficiente de sistemas y estaciones UC, pero la frescura es el gran problema: solo 172 estaciones con datos tienen ≤30 días y 788 superan 180 días. La app debe priorizar mercados frescos, integrar EDMC/EDDN para actualizar los visitados y mostrar advertencias claras. Además, `stations/search` ya entrega los mercados: la sincronización completa es una sola pasada de ~140–150 MB (18 páginas de estaciones + 6 de sistemas), no 1529 peticiones.

### 2.2 Inara API (complementaria, no para mercados)

- **Endpoint:** `https://inara.cz/inapi/v1/`
- **Formato:** cabecera/JSON con `{appName, appVersion, isBeingDeveloped, commanderName, APIkey}` + `events`.
- **Docs:** `https://inara.cz/elite/inara-api-docs/` y guía `https://inara.cz/elite/inara-api-devguide` (verificadas 2026-12-24).
- **Lecturas disponibles:** `getCommanderProfile` (acepta API key genérica) y `getCommunityGoalsRecent`. El resto son eventos de escritura (perfil, BGS, naves, etc.). La propia guía de desarrolladores indica que la API "no incluye mercados, influencias de facciones menores, sistemas estelares, estaciones ni salidas similares". (En foros aparecen nombres como `getCommodity`/`getStationMarket`, pero no están en la lista oficial de eventos; no usarlos.)
- **Restricción de la key:** la key del workspace funciona con `appName "E:D Market Connector"` y `commanderName "TAJAPERRO"`; con cualquier otro `appName` devuelve `{"eventStatus":400,"eventStatusText":"This application has no access allowed."}`. Para una app propia hay que registrar app y generar/vincular una key nueva en la configuración API de Inara.
- **EDMC:** ya envía a Inara con el appName integrado. Hay errores esporádicos `KeyError 'Hot'` en `inara.py:808` (evento de mercado); no bloquean la app.
- **Uso previsto:** opcional para identidad/escuadrón y objetivos comunitarios. **No** se usa para precios ni rutas.
- **Seguridad:** la key está en un `.txt` plano; mantenerla fuera de código, frontend, logs y repositorio; rotarla si se comparte el equipo.

### 2.3 EDSM API (enriquecimiento)

- **Base:** `https://www.edsm.net`
- Funciona: `/api-v1/system?systemName=Rajito&showId=1&showCoordinates=1&showFaction=1` (ID 8081, id64 3382588642010) y `/api-system-v1/factions?systemName=Rajito` (`controllingFaction Union Cosmos`, id 15503, influence ~0.650246).
- **No funciona como filtro de facción:** `/api-v1/systems?faction=Union Cosmos` devuelve 55 846 sistemas e ignora el parámetro (Rajito no aparece).
- La web documental bloquea bots (403/Cloudflare); la API responde.
- Uso: enriquecimiento histórico de facción/influencia; no es fuente primaria.

### 2.4 EDDN (frescura e histórico)

- **Red ZeroMQ:** `tcp://eddn.edcd.io:9500` (listener); subida HTTPS `https://eddn.edcd.io:4430/upload/` (beta `tcp://beta.eddn.edcd.io:9510` / `https://beta.eddn.edcd.io:4431/upload/`). Verificado en el README de EDCD/EDDN (2026-12-24). El servicio no almacena datos; los archivos y dumps los mantienen terceros.
- **Esquemas** (rama `live` de `https://github.com/EDCD/EDDN`): `commodity-v3.0`, `journal-v1.0`, `outfitting-v2.0`, `shipyard-v2.0`, `navroute-v1.0`, `blackmarket-v1.0`, `approachsettlement`, `dockingdenied`/`dockinggranted`, `fcmaterials_*`, `fss*`, `codexentry`, etc.
- **Archivos históricos:** `https://edgalaxydata.space/EDDN/YYYY-MM/` en `.jsonl.bz2` por evento y día (`Commodity-YYYY-MM-DD.jsonl.bz2`, `Journal.Docked`, `Journal.FSDJump`, `Journal.Location`, `BlackMarket`, etc.). También `/EDSM/`, `/EDDB/` (legado), `/spansh/` y la base `eddn-lookup-v2` (muy grande).
- **Uso previsto:** escucha selectiva de `commodity-v3.0` para refrescar precios de estaciones UC vigiladas/cercanas; los mercados visitados por el usuario llegan por EDMC/journal. No reenviar nada a EDDN sin consentimiento expreso.
- **EDDB:** extinto (cerrado en 2023; el README de EDDN lo llama "now defunct"). Existe `eddb2.io` como continuación comunitaria basada en EDDN (2026), solo como referencia opcional; el MVP no lo usa.

### 2.5 EDMC y Frontier CAPI (integración desde el MVP)

#### 2.5.1 EDMC plugin API (verificada en plugins locales e integrados)

Hooks disponibles en plugins de EDMC:

| Hook | Uso |
|---|---|
| `plugin_start3(plugin_dir)` | Arranque del plugin; devuelve nombre |
| `plugin_stop()` | Cierre de EDMC |
| `plugin_app(parent)` | Frame Tk opcional en la ventana principal |
| `plugin_prefs(parent, cmdr, is_beta)` / `prefs_changed(cmdr, is_beta)` | Preferencias |
| `journal_entry(cmdr, is_beta, system, station, entry, state)` | Cada evento del journal; `state` contiene flags/estado (p. ej. `ShipID`, `OnFoot`, `Raw`, etc.) |
| `dashboard_entry(cmdr, is_beta, entry)` | Entradas del dashboard/status (`Status.json`) |
| `cmdr_data(data, is_beta)` | Datos CAPI de Frontier (`CAPIData`) |
| `capi_fleetcarrier(data)` | Datos CAPI de portaaviones |

- EDMC carga plugins locales en `%LOCALAPPDATA%\EDMarketConnector\plugins\`; los plugins en subcarpeta usan `load.py` (ver `BGS-Tally/load.py`).
- Los hooks se ejecutan en el hilo de la UI de EDMC; el plugin puente debe encolar y enviar en un hilo de fondo para no bloquear EDMC. Si la app no está corriendo, reintentar con una cola local (outbox) sin perder eventos.
- El plugin `cmdr_data` de EDDN se usa como referencia de qué trae CAPI; los tokens OAuth no se exponen a la app: EDMC gestiona la sesión y entrega datos ya resumidos.

#### 2.5.2 Endpoints CAPI documentados

Documentación de referencia: repo `Athanasius/fd-api` (`FrontierDevelopments-CAPI-endpoints.md`, `FrontierDevelopments-oAuth2-notes.md`).

- **Base:** `https://companion.orerve.net`
- `GET /profile` — perfil del comandante (rangos, créditos, localización, nave activa, etc.)
- `GET /market` — mercado de la estación actual
- `GET /shipyard` — astillero
- `GET /fleetcarrier` — portaaviones propio (`204` si no tiene)
- `GET /journal` y `GET /journal/YYYY/MM/DD` — journal de Frontier
- Códigos: `200 OK`, `204` sin contenido, `206` parcial (reintentar hasta 200), `401` no autorizado.
- OAuth2 con PKCE y refresh tokens; no abusar de peticiones; `/journal` no se actualiza al instante; espaciar llamadas.

**Decisión de integración:** el plugin de EDMC reenvía a la app local:
- eventos de journal relevantes: `Location`, `FSDJump`, `Docked`, `Undocked`, `Loadout`, `Cargo`, `Market`, `NavRoute`, `MarketSell`, `MarketBuy`, `CarrierJump`, `Shutdown`, etc. (en realidad el bridge puede reenviar los eventos que la app necesite; para el MVP: ubicación, nave, rango, carga, créditos, atraque y mercados visitados);
- entradas de `dashboard_entry` para estado/fuel/cargo en vivo;
- un resumen de `cmdr_data` (perfil/nave localización, sin tokens) cuando EDMC lo tenga.

La app **también** lee journals directamente como respaldo y para recuperar estado si EDMC no estaba abierto; la fuente de cada dato se marca como `edmc` o `journal`.

---

### 2.6 Spansh web, plugins y reutilización (2026-12-24)

- Spansh web (`spansh.co.uk`) es una SPA Ember con live journal interno (`/api/user/journal/consent`, `/api/user/import/journals`, `/api/user/journals`; File System Access API) solo para su UI. **No hay sistema de plugins/extensiones oficial ni webhooks**; no conviene depender de ello.
- Plugins EDMC revisados: `EDMC_SpanshRouter` (copia el siguiente waypoint de rutas Spansh Plotter al portapapeles; solo navegación), `EDMC-SpanshTools` (plotters, visor, import/export, overlays con EDMCModernOverlay; sin comercio UC), `Spanshgin` (portapapeles), `EDMC-Copilot` (navegación). Apps de referencia: `EliteNexus`, `frameshift`; ninguna resuelve planificador UC.
- Conclusión: construir el planificador local propio y reutilizar los hooks públicos de EDMC; overlay opcional (`EDMCModernOverlay`) solo como mejora. Detalle en [docs/HERRAMIENTAS.md](docs/HERRAMIENTAS.md) y [docs/BRECHAS.md](docs/BRECHAS.md).

## 3. Rate limits y buenas prácticas

| Fuente | Política acordada |
|---|---|
| Spansh | ≤1 req/s, secuencial, caché persistente, backoff en 429/5xx, no descargar dumps en MVP, jobs de rutas con polling 2–5 s |
| Inara | Sin uso en MVP; si se usa, mínimo de llamadas y cachear (el envío normal de EDMC ya consume cuota) |
| EDDN | Escucha/descarga respetuosa y filtrada; no procesar todo el histórico en el MVP |
| EDSM | ≤1 req/s, solo enriquecimiento puntual |
| CAPI (vía EDMC) | El plugin no llama a CAPI directamente; solo reenvía lo que EDMC ya obtiene. No duplicar llamadas OAuth |
| Backend propio | Todas las llamadas externas pasan por el backend; el frontend nunca llama a APIs externas ni ve secretos |

---

## 4. Arquitectura propuesta (resumen)

Detalle en [docs/ARQUITECTURA.md](docs/ARQUITECTURA.md).

- **Backend local Python** (FastAPI + SQLite) en `127.0.0.1:8787`; sirve también el frontend en producción local.
- **Frontend** React + TypeScript + Vite (tablas y gráficos; estado del comandante, estaciones, rutas, frescura y peligro).
- **Plugin puente EDMC** `EliteTradeBridge` en `%LOCALAPPDATA%\EDMarketConnector\plugins\` con `load.py` y cola de envío; autenticación local con token compartido; sin dependencias externas raras (stdlib + requests).
- **SQLite** con sistemas, estaciones UC, mercados por commodity, estado del comandante, eventos ingeridos, jobs de Spansh y configuración.
- **Actualización:**
  - Dinámica: EDMC → backend (eventos, estado, mercados visitados).
  - Universo UC/mercados: Spansh bajo demanda + caché y refresco; EDDN opcional en fase posterior.
- **Seguridad:** bind solo loopback, token para ingesta, secretos fuera del repo, logs redactados, sin CORS abierto, sin exponer `INARA API.txt`.

---

## 5. Frescura del mercado y radio de búsqueda

Definición normativa en [docs/REQUISITOS.md](docs/REQUISITOS.md); resumen:

### 5.1 Frescura (obligatoria como ítem)

- `market_updated_at`: última fecha UTC conocida del mercado de la estación (Spansh) o del último evento de mercado recibido (EDMC/EDDN).
- `age_days = now_utc - market_updated_at`, en días con decimales.
- `freshness_status`:

| Estado API | Etiqueta UI | Edad | Color/UI | ¿Se usa por defecto? |
|---|---|---|---|---|
| `fresh` | fresco | ≤7 días | verde | Sí |
| `recent` | reciente | 8–30 días | lima/amarillo suave | Sí |
| `old` | antiguo | 31–90 días | ámbar | Solo si se activa "incluir antiguos" |
| `stale` | obsoleto | >90 días | rojo | No por defecto |
| `unknown` | desconocido | sin fecha | gris | No por defecto |

- Filtro por defecto: `max_price_age_days = 30` (solo `fresh`/fresco y `recent`/reciente). Configurable; se puede ampliar hasta 90/180/sin límite bajo advertencia. `status` API en inglés (`fresh/recent/old/stale/unknown`); etiquetas UI en español.
- Cada estación, cada tramo de ruta y la ruta completa deben mostrar el ítem **"Frescura del mercado"** con: fecha/hora UTC, edad legible ("hace 2 días"), estado y fuente (`spansh`, `edmc`, `eddn`).
- La frescura de una ruta es la **peor** de sus tramos (la más antigua); no se debe esconder un tramo viejo bajo un promedio.
- Si no hay fecha, el ítem debe aparecer igualmente como "Sin fecha de actualización".

### 5.2 Radio de búsqueda

- `search_radius_ly`: distancia euclídea máxima en años luz desde la **ubicación actual** (o sistema de origen elegido) a las estaciones/sistemas UC candidatos.
- Se calcula con las coordenadas `x,y,z` de Spansh/EDSM: `sqrt((x1-x2)^2 + (y1-y2)^2 + (z1-z2)^2)`.
- **No es** la distancia de ruta ni garantiza un solo salto: es un filtro geográfico de candidatos. El planificador verifica aparte que cada tramo cumpla `max_hop_distance_ly`.
- Valor propuesto por defecto: **100 ly** (configurable, p. ej. 20/50/100/200/500 ly, o "solo sistema actual"). El radio acota exploración y peticiones.
- Para `loops`: los extremos (y estaciones intermedias del bucle) deben caer dentro del radio respecto del origen; `max_hop_distance_ly` por defecto = rango de salto actual (53.51 ly) con margen opcional (p. ej. 95 %).

---

## 6. Peligrosidad (resumen)

No existe una métrica oficial de "peligro". Se define un índice transparente 0–100 (detalle en Requisitos):

- Seguridad del sistema: High 0, Medium 15, Low 30, Anarchy 50; desconocida → `null` (`Desconocido`, `unknown=true`).
- Modificadores por estado de la facción controladora (`controlling_minor_faction_state`; `state` viene nulo en UC): War/CivilWar/Outbreak +10 una sola vez. `Expansion` (199), `Civil Unrest` (15), `Election` (9) y `Boom` (5) no suman de momento.
- Etiquetas: Bajo (0–24), Medio (25–49), Alto (50–74), Crítico (75–100); sin datos suficientes → "Desconocido".
- Se muestra el desglose de factores; el índice de una ruta es el máximo de los sistemas implicados.

---

## 7. Riesgos y advertencias

- **Frescura:** gran parte de mercados UC de Spansh supera 180 días; precios viejos pueden producir beneficios irreales. Mitigación: ítem de frescura, filtro de antigüedad, EDMC/EDDN.
- **Dependencia de terceros:** Spansh no es oficial; cambios de esquema o caídas. Mitigación: caché, errores claros, últimos datos conocidos marcados como tales.
- **Rate limits no documentados:** backoff, caché y cola obligatorios.
- **Inara:** la key actual no sirve para app propia; no usar eventos inexistentes.
- **CAPI:** OAuth caduca; no extraer tokens de EDMC; el plugin solo recibe datos ya obtenidos por EDMC.
- **Peligro:** métrica subjetiva y explicable, no promesa de seguridad.
- **Seguridad local:** solo `127.0.0.1`, token de ingesta, secretos fuera del repo (crear `.gitignore` si se inicia git), no mostrar `INARA API.txt` en logs.
- **Estado obsoleto:** si el juego/EDMC están cerrados, mostrar timestamp y "última sesión conocida"; no aparentar tiempo real.
- **Sesiones cortas:** el journal más reciente puede no tener eventos de vuelo; conservar el último estado válido.

---

## 8. Decisiones y siguiente paso

- Decisiones de producto: ver sección 0 y [docs/DECISIONES.md](docs/DECISIONES.md).
- Plan de ejecución: [docs/ROADMAP.md](docs/ROADMAP.md), comenzando por backend + EDMC bridge + Spansh UC + mercados bajo demanda + planificador local `loops`.
- Antes de codificar no quedan bloqueos funcionales; los detalles de stack y contrato de API están en [docs/ARQUITECTURA.md](docs/ARQUITECTURA.md) y [docs/API.md](docs/API.md). Revisar también [docs/HERRAMIENTAS.md](docs/HERRAMIENTAS.md) y [docs/BRECHAS.md](docs/BRECHAS.md).

## 9. Brechas y siguientes prioridades

Resumen de [docs/BRECHAS.md](docs/BRECHAS.md) (prioridad alta para el MVP):

1. **Planificador UC local** (B-01): no usar `/trade/*` como motor; búsqueda acotada y validación final UC.
2. **Sincronización y caché de mercados** (B-02): `stations/search` ya trae `market[]` (18 páginas, ~140–150 MB, minutos a ≤1 req/s); refresco por estación con TTL 6 h, `cache_stale` y progreso.
3. **Frescura obligatoria** (B-03): ISO/epoch, por estación/tramo/ruta, peor frescura.
4. **Elegibilidad** (B-04): planetary, carrier/restricted, permit, prohibidas, pads, distancia de llegada, supply/demand.
5. **Economía** (B-05): `tons` con supply/demand/créditos, profit total, capital pico, lista compra/venta.
6. **Normalización** (B-06): clave canónica de commodity + display, timestamps, booleanos.
7. **EDMC/CAPI** (B-07): mercado en vivo y opcional resumen CAPI sanitizado.
8. **Navegación/acciones** (B-10): copiar, exportar, saltos estimados/exactos.
9. **Estados y degradados** (B-11): sin resultados con motivo, offline, datos viejos, errores.
10. **Verificación Spansh** (B-12): semántica 0/1, `max_price_age` epoch, loops no UC, campos nulos, fixtures.
11. **Peligro** (B-09): usar `controlling_minor_faction_state`; `state` del sistema viene nulo.

## Anexo A — Ejemplos técnicos probados (sin credenciales)

```http
POST https://inara.cz/inapi/v1/
{
  "header": {
    "appName": "E:D Market Connector",
    "appVersion": "x",
    "isBeingDeveloped": true,
    "commanderName": "TAJAPERRO",
    "APIkey": "<REDACTADO>"
  },
  "events": [
    {"eventName": "getCommanderProfile", "eventTimestamp": "...", "eventData": {}}
  ]
}
```

```http
POST https://www.spansh.co.uk/api/stations/search
Content-Type: application/json

{"filters":{"controlling_minor_faction":{"value":"Union Cosmos"},"has_market":{"value":true}},"size":100,"page":0}
```

```http
GET https://www.spansh.co.uk/api/station/3224557824
POST https://www.spansh.co.uk/api/trade/loops        (opcional/comparador; form-urlencoded; no motor MVP)
POST https://www.spansh.co.uk/api/generic/route      (form-urlencoded)
```

Ejemplo correcto de formulario para `/api/trade/loops` (solo comparador opcional; booleanos `0`/`1`, `max_price_age` epoch de corte):

```python
from time import time
from urllib.parse import urlencode

form = urlencode({
    "near_market_id": 3224557824,
    "within": 100,
    "loop_size": 2,
    "top": 5,
    "max_hop_distance": 53.514061,
    "max_price_age": int(time() - 30 * 86400),
    "allow_planetary": 1,
    "requires_large_pad": 0,
    "allow_player_owned": 0,
    "allow_restricted_access": 0,
    "allow_prohibited": 0,
    "permit": 0,
}).encode()
# POST Content-Type: application/x-www-form-urlencoded
# -> 202 {"job":"...","status":"queued"}; GET /api/results/{job} hasta state == "completed"
```

```http
GET https://www.edsm.net/api-v1/system?systemName=Rajito&showId=1&showCoordinates=1&showFaction=1
GET https://www.edsm.net/api-system-v1/factions?systemName=Rajito
```

```http
GET https://companion.orerve.net/profile              (Bearer token vía EDMC/OAuth)
GET https://companion.orerve.net/market
GET https://companion.orerve.net/shipyard
GET https://companion.orerve.net/fleetcarrier
GET https://companion.orerve.net/journal/YYYY/MM/DD
```
