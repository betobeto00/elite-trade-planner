# Requisitos — Elite Trade Planner (Union Cosmos)

- **Versión:** 1.3 (2026-12-29; Fases 0–5 del MVP implementadas, Fase 6 pendiente; añadida referencia al anexo Guía de Ingeniería)
- **Estado:** requisitos del MVP implementados y verificados hasta Fase 5; ver "Estado de implementación" en §8. El anexo de Ingeniería tiene requisitos propios en [docs/ingenieria/REQUISITOS.md](ingenieria/REQUISITOS.md)
- **Documentos relacionados:** [Investigación](../INVESTIGACION.md), [Arquitectura](ARQUITECTURA.md), [API](API.md), [Modelo de datos](MODELO_DATOS.md), [Roadmap](ROADMAP.md), [Herramientas](HERRAMIENTAS.md), [Brechas](BRECHAS.md), [Guía de Ingeniería](ingenieria/README.md)

---

## 1. Propósito

Aplicación web **local** para un comandante de Elite Dangerous que:

1. Muestra el estado actual del comandante: ubicación, nave y rango de salto (y datos útiles de la sesión).
2. Descubre sistemas y estaciones controlados por la facción menor **Union Cosmos** que tengan **mercado de mercancías**.
3. Planifica y compara rutas comerciales entre esos sistemas/estaciones, mostrando costo, beneficio, número de saltos, **peligrosidad** y **frescura del mercado**.
4. Se integra con **EDMC desde el primer día** para recibir estado en vivo y mercados visitados.

La app corre solo en el equipo del usuario (`127.0.0.1`), sin backend remoto ni exposición a Internet.

---

## 2. Alcance

- **Usuario:** un comandante local (`TAJAPERRO`), miembro de Union Cosmos.
- **Facción objetivo:** `Union Cosmos` (configurable en el futuro).
- **Datos de universo:** Spansh para sistemas/estaciones/mercados; EDDN como mejora posterior.
- **Cálculo de rutas:** planificador **local** sobre mercados UC cacheados; Spansh `/trade/*` no filtra por facción y queda solo como comparador opcional.
- **Estado en vivo:** plugin puente de EDMC + lectura de journals/`Status.json` como respaldo.
- **Despliegue:** MVP **local-first** en `127.0.0.1`; Railway con volumen y multiusuario quedan fuera del MVP como posible migración híbrida futura (D-019).
- **Modos de ruta:** `loops`, `route`, `enroute`. **MVP: solo `loops`** (los otros dos quedan diseñados y en backlog).
- **Extremos de ruta:** origen y destino pueden ser **estación** o **sistema**, en cualquiera de las 4 combinaciones:
  - estación → estación
  - estación → sistema
  - sistema → estación
  - sistema → sistema

---

## 3. Glosario

| Término | Definición |
|---|---|
| **UC** | Facción menor `Union Cosmos` |
| **Sistema UC** | Sistema cuyo `controlling_minor_faction` es Union Cosmos |
| **Estación UC** | Estación cuyo `controlling_minor_faction` es Union Cosmos y `has_market=true` |
| **Extremo** | Origen o destino de una ruta; puede ser estación o sistema |
| **Loop** | Viaje que sale de una estación y regresa a ella (con destino opcional que debe visitar) |
| **Route** | Cadena de saltos comerciales con origen y destino final |
| **Enroute** | Ruta comercial hacia un destino final priorizando acercamiento/beneficio |
| **Radio (`search_radius_ly`)** | Distancia euclídea máxima en ly desde el origen para considerar candidatos |
| **Salto (`max_hop_distance_ly`)** | Distancia máxima permitida entre dos paradas consecutivas; debe caber en el rango de salto |
| **Frescura del mercado** | Antigüedad de los precios de una estación respecto a `market_updated_at` |
| **Peligrosidad** | Índice explicable 0–100 de riesgo relativo basado en datos del sistema |
| **Danger / freshness item** | Ambos son ítems visibles obligatorios en estación, tramo y ruta |

---

## 4. Requisitos funcionales

### RF-01 — Estado del comandante

- Mostrar: comandante, sistema actual, estación atracada (o "en vuelo"), coordenadas, nave (`Ship`), `ShipIdent`, rango de salto (`MaxJumpRange`), capacidad de bodega y carga actual, créditos, combustible, estado atracado/en vuelo, timestamp del último dato y fuente (`edmc`, `journal`, `capi`).
- Si el estado viene de una sesión cerrada, etiquetarlo como **"última sesión conocida"** y mostrar antigüedad.
- Si el journal más reciente no contiene eventos de vuelo, conservar el último estado válido sin sobrescribirlo con vacío.
- Permitir **modo simulación**: editar nave/capacidad de bodega/créditos/rango para planificar sin cambiar el estado real.

### RF-02 — Sincronización de sistemas y estaciones UC

- Descargar de Spansh todos los sistemas y estaciones de Union Cosmos mediante las búsquedas paginadas (`page=0...`, `size=100`), respetando la política de rate limit. `systems/search` (6 páginas, 521 sistemas) y `stations/search` (18 páginas, 1738 estaciones) ya incluyen los **mercados** (`market[]`, `market_updated_at`, `prohibited_commodities`, `export_commodities`, `import_commodities`) de las estaciones con datos (1399).
- Guardar en SQLite sistemas, estaciones y metadatos (`market_id`, tipo, pads, `distance_to_arrival`, seguridad, gobierno, población, coords, `updated_at`, `market_updated_at` y su fuente, `is_planetary`, portaaviones/acceso, `needs_permit`/`requires_permit`, `prohibited_commodities`, servicios, `visits_*`, `trending_24h`); los campos ausentes en Spansh se guardan como `NULL`/0 por defecto (Spansh omite nulos).
- `has_market=true` es un flag (1529 estaciones), no la única verdad: 32 estaciones tienen datos de mercado sin flag y 162 tienen flag sin datos. Definir "estación con mercado operable" como `market` no vacío; guardar `has_market` y `has_market_data`.
- Las estaciones UC pueden estar en sistemas cuya facción controladora no es UC (27 estaciones en 15 sistemas, 2026-12-24). Para calcular radio/coords y seguridad, sincronizar también esos sistemas con `GET /api/system/{id64}` (o un `systems/search` por `id64`) y guardarlos en `systems`.
- Listar/filtrar estaciones UC **con datos de mercado** por sistema, radio, tipo, pad grande, planetary, portaaviones, permiso, frescura, distancia de llegada y peligro.
- Exponer la fecha de última sincronización y permitir refresco manual. La sincronización completa pesa ~140–150 MB y tarda minutos a ≤1 req/s; ejecutarse en segundo plano con progreso y nunca bloquear el arranque.

### RF-03 — Mercados y frescura

- La sincronización de `stations/search` guarda los mercados incluidos (`market[]`), usando `market_updated_at` de la estación como `quote_updated_at` de cada commodity (`source="spansh"`). No hace falta descargar 1529 estaciones una a una.
- Para detalle, refresco manual o mercado ausente/vencido, consultar `GET /api/station/{market_id}` en cola secuencial ≤1 req/s, con deduplicación de peticiones en curso, TTL (6 h por defecto), progreso visible y fallback a dato viejo marcado `cache_stale=true` (sin borrar el dato previo). Nunca descargar en bloque al arrancar.
- Guardar por commodity: clave canónica, nombre visible, categoría, `buy_price`, `sell_price`, `supply`, `demand`, fecha del dato normalizada a ISO UTC y fuente. Exigir `supply > 0` y `demand > 0` (o umbrales `min_supply`/`min_demand`) para considerar operable un tramo.
- Aceptar actualizaciones de mercado procedentes de EDMC (eventos `Market` y, si está disponible y sanitizado, mercado de `cmdr_data`/CAPI) y, en fase posterior, de EDDN.
- Resolver conflictos de datos por fecha más reciente; registrar siempre la fuente; nunca reemplazar un dato más nuevo por uno más viejo. En empate prefiere `edmc`/`capi` sobre `spansh`.
- **La frescura del mercado es un ítem obligatorio** en estaciones, tramos y rutas (ver RF-09).
- Normalizar fechas heterogéneas: `stations/search` y `/station/{id}` usan ISO UTC; los jobs `/trade/*` de Spansh usan epoch en segundos (no usar `/trade/*` como planificador, solo como referencia/comparador). El campo `stations/search` no trae timestamp por commodity: todas las cotas de una estación comparten `market_updated_at`.

### RF-04 — Planificador de rutas: modos y extremos

- Modos: `loops` (MVP), `route` y `enroute` (backlog inmediato; contrato reservado y `501` en MVP).
- Todos los extremos admiten las 4 combinaciones estación/sistema.
- Si un extremo es sistema, expandirlo a estaciones UC con mercado de ese sistema (aplicando filtros); devolver siempre la estación concreta elegida y permitir fijar una estación manualmente.
- **Motor local:** calcular rutas sobre mercados cacheados de estaciones UC; no usar `/api/trade/*` de Spansh como planificador (no filtra por facción; ver D-015). Spansh solo aporta datos de estaciones/mercados; `/trade/*` queda como comparador opcional post-MVP.
- En `loops`, la estación de origen se usa también como cierre; si se indica destino, el ciclo debe pasar por el extremo destino antes de volver.
- Búsqueda acotada a loops de 2–5 paradas (default 2), top N (default 5), candidatos por extremo `max_candidates=5`; aplicar radio geográfico `search_radius_ly=100`, `max_hop_distance_ly` (default rango de salto actual, p. ej. 53.51 ly), filtros de elegibilidad (RF-14), frescura y peligro.
- Calcular saltos por distancia euclídea/rango o validar con `generic/route`; permitir usar `NavRoute` del journal si existe.
- Mostrar resultados con: estación/sistema origen y destino resueltos, commodity, precio compra, precio venta, beneficio/t, toneladas, beneficio total estimado, capital inicial necesario (pico de caja), saltos totales, distancia, peligro y frescura por tramo y peor frescura.
- Si no hay resultados, indicar el motivo desglosado (radio, frescura, pad, permiso, carrier, peligro, sin mercados descargables) y qué filtro relajar.
- **Nunca mostrar resultados crudos de Spansh con paradas no UC**; los tests usan fixtures con paradas no UC como regresión.

### RF-05 — Radio de búsqueda (`search_radius_ly`)

- Filtro geográfico euclídeo (x,y,z) desde la ubicación actual o sistema origen.
- Valor por defecto: **100 ly**. Configurable (p. ej. 20, 50, 100, 200, 500 ly o solo sistema actual).
- No equivale a un salto ni a la longitud de la ruta; se muestra la distancia real de cada resultado.
- Se combina con `max_hop_distance_ly`, que valida cada tramo contra el rango de salto.

### RF-06 — Peligrosidad

- Índice 0–100 explicable por sistema (ver RN-04).
- Mostrar etiqueta (`Bajo`, `Medio`, `Alto`, `Crítico`, `Desconocido`) y factores que lo componen.
- En una ruta, `danger_score` = máximo de los sistemas implicados; mostrar desglose por parada.
- Permitir filtrar por umbral máximo de peligro.

### RF-07 — Integración EDMC (desde el MVP)

- Plugin `EliteTradeBridge` instalado en `%LOCALAPPDATA%\EDMarketConnector\plugins\EliteTradeBridge\load.py`.
- Hooks mínimos: `plugin_start3`, `plugin_stop`, `journal_entry`, `dashboard_entry`, `cmdr_data`.
- Reenviar al backend eventos relevantes: ubicación, saltos, atraque, desatraque, loadout, carga, créditos, mercado visitado, ruta de navegación y estado básico.
- Encolar y enviar desde un hilo de fondo con outbox persistente y reintentos; **nunca bloquear EDMC**.
- Autenticación con token local en cabecera `X-Bridge-Token`.
- El backend deduplica eventos y expone el estado actualizado al frontend.
- El plugin no accede ni extrae tokens OAuth; solo reenvía datos que EDMC ya obtuvo.

### RF-08 — Respaldo por journals

- Leer el journal más reciente y `Status.json` desde disco como fuente de respaldo/reconciliación si EDMC no está corriendo.
- Reingesta al arrancar para reconstruir el estado y detectar eventos perdidos.
- Resolver datos duplicados entre EDMC y journal (dedupe por timestamp/evento).

### RF-09 — Ítem obligatorio de frescura del mercado

- Toda estación con mercado muestra un ítem **"Frescura del mercado"** con: fecha/hora UTC de actualización, edad legible, estado y fuente.
- Códigos API (etiqueta UI): `fresh` (fresco, ≤7 d), `recent` (reciente, 8–30 d), `old` (antiguo, 31–90 d), `stale` (obsoleto, >90 d), `unknown` (desconocido, sin fecha). El flag de caché vencida de `/market` se llama `cache_stale` para no confundirlo con `status="stale"`.
- Filtro por defecto: ≤30 días. Opciones de UI: incluir antiguos (31–90 d), incluir obsoletos (>90 d) o sin límite; siempre con advertencia visible.
- En rutas: frescura por tramo y **peor frescura** de la ruta; nunca ocultar un tramo viejo.
- No hay rutas con tramos excluidos por el filtro salvo que el usuario active explícitamente "incluir antiguos/obsoletos".

### RF-10 — Peligrosidad y frescura en resultados

- La tabla de rutas debe mostrar columnas/ítems de beneficio, saltos, frescura y peligro; el detalle muestra desglose de ambos.

### RF-11 — Interfaz web

- Vistas: **Panel** (estado del comandante + resumen), **Estaciones UC** (filtros/búsqueda), **Planificador** (formulario de ruta y resultados), **Ajustes** (radio, frescura, puerto, simulación, datos).
- Estados de UI: cargando, sin resultados con motivo, error de API con reintento, dato obsoleto, job en curso.
- Idioma español; formato de números/fechas local; sin emojis salvo que se pidan.
- No exponer claves ni tokens en el frontend.

### RF-12 — Persistencia y diagnóstico

- SQLite local con sistemas, estaciones, mercados, estado de comandante, eventos ingeridos, jobs de Spansh y configuración no secreta.
- Logs locales con niveles; nunca escribir claves/tokens; botón de exportar diagnóstico sin secretos.

### RF-13 — Inara (opcional, fuera del MVP)

- No se usa para mercados/rutas. Si en el futuro se integra, requiere app registrada y key propia; solo perfil/CG.

### RF-14 — Elegibilidad de estaciones y sistemas (filtros)

- Aplicar en listados y planificador: `allow_planetary` (default true), `allow_player_owned` (default false), `allow_restricted_access` (default false; solo con player-owned), `allow_permit_systems` (default false, según `needs_permit`), `allow_prohibited` (default false; si false, **no usar en un tramo** una commodity que esté en `prohibited_commodities` de la estación de venta/destino; la estación no se excluye por tener lista de prohibidas), `requires_large_pad` (default false), `max_distance_to_arrival_ls` (default null), `min_supply`/`min_demand` (default **1**; deben ser >0 para operar), `max_danger` (default null).
- Filtros restrictivos y datos desconocidos: si el usuario exige `requires_large_pad=true` o `allow_planetary=false`, excluir estaciones con dato ausente/desconocido (no asumir que cumple). `allow_prohibited=false` se justifica en el resultado con advertencia cuando se descarta una commodity prohibida en el destino.
- Derivar `is_player_owned` y `requires_permit` desde Spansh (`type`/`carrier_name`/`is_dssa_carrier`/`needs_permit`); en el censo UC actual (2026-12-24) no hay carriers de jugador ni sistemas con permiso, así que la derivación de carriers debe probarse con fixtures. Mostrar en UI los atributos de estación (pads, planetary, carrier/acceso, servicios, visitas/trending informativos); `type` puede ser desconocido (94 estaciones UC).
- Si un filtro deja una ruta/estación fuera, explicar el motivo y permitir relajarlo explícitamente.

### RF-15 — Economía operativa y lista de compra/venta

- Calcular por tramo con caja secuencial: `cash = credits` al inicio; en cada tramo `tons = min(cargo_capacity, supply_origen, demand_destino, floor(cash / buy_price_origen))` con `supply>0`, `demand>0`, `buy_price_origen>0`, `sell_price_destino>buy_price_origen` y `tons>0`; tras vender, `cash = cash - tons*buy_price_origen + tons*sell_price_destino`. Si `credits` no cubre el tramo, se reduce `tons` o se descarta con advertencia de déficit.
- `profit_per_ton = sell_price_destino - buy_price_origen` (por tramo); `profit_total` por tramo y suma del loop (cada tramo reutiliza la bodega; no multiplicar por tramos).
- `capital_needed` por tramo = `buy_price_origen * tons`; `capital_needed` del loop = **pico de caja** `max_i(buy_price_origen_i * tons_i − Σ_{j<i} profit_total_j)` (no suma ciega de compras).
- Mostrar lista de compra/venta por tramo (commodity clave+visible, toneladas, precios, profit) y advertencias por datos faltantes; los valores son estimaciones de una pasada (repetir el loop modifica supply/demand).

### RF-16 — Normalización de datos y commodities

- Clave canónica de commodity (`commodity_key`) estable entre Spansh (Title Case), EDMC/EDDN (minúsculas) y UI; guardar `display_name` y categoría; nunca agrupar por texto visible.
- Normalizar timestamps a ISO UTC (Spansh search/station ISO; resultados `/trade/*` epoch segundos) y validar tipos/booleanos de integración (Spansh form `"0"`/`"1"` u omitir).
- Tests/fixtures de normalización y de upsert por fecha más reciente conservando la fuente.

### RF-17 — Acciones y navegación

- Copiar nombre de sistema/estación y ruta de compra/venta; exportar resultados CSV/JSON.
- Copiar sistema/estación para plotear manualmente o acción "copiar ruta" (sin controlar el juego en MVP).
- Mostrar estimación de saltos por tramo (`ceil(distance_ly / max_hop_distance_ly)` o `generic/route` si se usa) y advertir si no es exacta.

---

## 5. Reglas de negocio

### RN-01 — Extremos estación/sistema

- Estación → estación: ambas deben existir, ser UC, tener mercado y pasar filtros.
- Estación → sistema: destino = sistema UC; se expanden sus estaciones UC con mercado; se elige la mejor para el plan (mayor beneficio, o según preferencia) o se devuelven candidatas.
- Sistema → estación: origen = sistema UC; se expanden sus estaciones UC con mercado y se elige una como estación de salida (en loop, también de regreso).
- Sistema → sistema: ambos se expanden; se evalúan combinaciones dentro de los límites de rendimiento y radio.
- Si un sistema no tiene estaciones UC con mercado, el extremo es inválido con mensaje claro.
- Siempre se muestra la estación concreta resuelta; la ambigüedad nunca queda oculta.

### RN-02 — Cálculo de beneficio (MVP local)

- Para un tramo simple de mercado: `beneficio_por_tonelada = precio_venta_destino - precio_compra_origen` (>0).
- `toneladas_operables = min(bodega, supply_origen, demand_destino, floor(caja_disponible / precio_compra_origen))` con `supply>0`, `demand_destino>0`; si falta demanda/stock advertir y no inventar toneladas.
- Caja secuencial: empezar con `cash = credits`; cada tramo compra (`- tons*precio_compra_origen`), vende (`+ tons*precio_venta_destino`) y pasa esa caja al siguiente tramo. Nunca asumir créditos ilimitados.
- `beneficio_total_tramo = toneladas_operables * beneficio_por_tonelada`.
- `capital_necesario_tramo = precio_compra_origen * toneladas_operables`; en loops multi-tramo, `capital_necesario` total = **pico de caja**: máximo de `C_i − Σ_{j<i} profit_total_j` a lo largo de la secuencia (lo mínimo que hay que tener al salir para comprar el tramo i tras los beneficios anteriores).
- `beneficio_total` del loop = suma de tramos; cada tramo reutiliza la bodega (el resultado es una pasada, no toneladas acumuladas).
- Todo cálculo es propio/local sobre mercados cacheados; no se usan valores de `/trade/*` como fuente. Indicar que son estimaciones sujetas a precios reales del mercado.

### RN-03 — Radio y saltos

- `search_radius_ly` (defecto 100): filtro geográfico euclídeo desde ubicación/sistema origen.
- `max_hop_distance_ly`: por defecto rango de salto actual (`MaxJumpRange` del journal, p. ej. 53.51 ly); configurable con margen (p. ej. 95 %).
- `max_jumps` opcional para limitar el resultado.
- Si un resultado requiere más saltos que los permitidos, descartarlo o mostrarlo como "no alcanzable".

### RN-04 — Peligrosidad (índice 0–100)

- Base por seguridad del sistema:
  - `High` → 0
  - `Medium` → 15
  - `Low` → 30
  - `Anarchy` → 50
  - desconocida/ausente → `null` (no se asigna un número; resultado `unknown=true`, etiqueta `Desconocido`)
- Modificadores si existe estado de la facción controladora (`systems.controlling_minor_faction_state`; el campo `state` de `/systems/search` viene nulo en los 521 sistemas UC actuales):
  - `War`, `CivilWar`, `Outbreak` → +10 (una sola vez aunque coincidan varios)
  - `Boom`, `Expansion`, `Investment`, `Retreat`, `Lockdown`, `Civil Unrest`, `Election` → sin cambio por ahora
- Resultado limitado a `[0, 100]`.
- Etiquetas: `Bajo` 0–24, `Medio` 25–49, `Alto` 50–74, `Crítico` 75–100; `Desconocido` (score `null`, `unknown=true`) si faltan datos de seguridad. Con la fórmula actual el máximo es 60 (`Anarchy` + estado de guerra); `Crítico` queda reservado.
- Documentar siempre los factores junto al número; es una heurística, no una garantía. Incluir `state` y `government` usados en el desglose.

### RN-05 — Frescura

- `age_days = now_utc - market_updated_at` (normalizar antes ISO UTC vs epoch segundos).
- Umbrales y estados: ver RF-09 (`fresh`/`recent`/`old`/`stale`/`unknown`; etiquetas español).
- Por defecto solo `fresh` y `recent` (≤30 días). `include_unknown_freshness=false` excluye las estaciones sin fecha; con `max_price_age_days=null` (sin límite) se incluyen también las desconocidas solo si `include_unknown_freshness=true`.
- `source` ∈ `spansh | edmc | eddn | capi | unknown`; guardar `market_updated_source` en la estación además del `source` de cada cota.
- En empate de precios, preferir la fuente más reciente; registrar ambas marcas de tiempo (y en empate exacto de fecha, `edmc`/`capi` > `eddn` > `spansh`).
- La frescura de estación es la **fecha máxima** entre `stations.market_updated_at` y `MAX(markets.quote_updated_at)` (la fuente es la de esa fecha máxima); la de un tramo es la peor de sus dos estaciones (si una es `unknown`, el tramo es `unknown` con advertencia); la de ruta es la peor de sus tramos. El flag `cache_stale` de `/market` indica caché vencida/fallback, no un estado de frescura.

### RN-06 — Estado del comandante

- El estado en vivo más reciente gana por timestamp.
- Si no hay datos en vivo, conservar el último estado válido; mostrar "última sesión conocida" y antigüedad.
- Nunca asumir que `Status.json` es actual sin verificar su timestamp.

---

## 6. Requisitos no funcionales

| ID | Requisito |
|---|---|
| RNF-01 | Todo el tráfico a APIs externas sale del backend; el frontend solo habla con `127.0.0.1` |
| RNF-02 | Cumplir la política de rate limit (Spansh ≤1 req/s, caché, backoff); sin bucles de reintento agresivos |
| RNF-03 | La app debe seguir usable sin conexión usando datos cacheados, marcándolos como tales |
| RNF-04 | Arranque local sencillo (un comando/script de desarrollo); sin servicios en la nube obligatorios |
| RNF-05 | Seguridad: bind `127.0.0.1`, token para ingesta, secretos fuera del repo, logs redactados |
| RNF-06 | Rendimiento objetivo: panel carga <1 s con datos locales; filtros de estaciones <500 ms; jobs locales siempre asíncronos con progreso; descarga de mercados ≤1 req/s y nunca masiva al arrancar |
| RNF-07 | Observabilidad: logs estructurados locales, errores de API visibles en UI, estado de sincronización/jobs |
| RNF-08 | Pruebas: unitarias para cálculo de beneficio/frescura/peligro, integración para ingesta y endpoints, fixtures de respuestas Spansh (sin red en tests) |
| RNF-09 | Mantenibilidad: código tipado (Python type hints; TypeScript strict), módulos separados por dominio |
| RNF-10 | Compatibilidad: Windows (equipo actual); backend Python 3.13+; navegador moderno |

---

## 7. Fuera de alcance (MVP)

- Escritura a Inara/EDDN (más allá de lo que ya hace EDMC).
- `route` y `enroute` completos (se implementan después de `loops`, mismo modelo/API).
- Descarga de dumps galácticos de Spansh (~1.09 GB).
- Multiusuario, acceso remoto, autenticación de usuarios web y despliegue cloud (Railway con volumen solo como migración híbrida futura, D-019).
- Peligro basado en datos Thargoid en vivo (se puede añadir como factor futuro).
- Optimización de naves/outfitting, ingeniería, materiales, exploración en el MVP. La **Guía de Ingeniería** (importar builds EDSY, materiales, ingenieros y desbloqueos) es un **módulo anexo separado**, con su propia documentación en [docs/ingenieria/REQUISITOS.md](ingenieria/REQUISITOS.md) y su propio roadmap (E0–E8), fuera de las fases de este MVP.

---

## 8. Criterios de aceptación del MVP

1. La app arranca en local y muestra el estado actual del comandante leyendo EDMC/journal (con timestamp y fuente).
2. Se sincronizan al menos los 521 sistemas UC y las 1738 estaciones UC (paginado correctamente desde `page=0`, cacheado), incluyendo los mercados de las 1399 estaciones con datos y los 15 sistemas no UC que contienen estaciones UC. Se guarda `has_market` y `has_market_data`; el planificador usa solo estaciones UC con datos de mercado.
3. Una estación UC muestra su mercado, precios y el **ítem "Frescura del mercado"** con fecha, edad, estado y fuente.
4. El planificador `loops` es **local** (sin `/api/trade/*`), acepta origen/destino estación o sistema en las 4 combinaciones, resuelve estación concreta y devuelve loops válidos (2–5 paradas) solo con paradas UC.
5. Cada resultado incluye lista de compra/venta por tramo, beneficio/t, beneficio total estimado (con bodega real o simulada), toneladas, capital inicial pico, saltos, distancia, peligro y frescura por tramo/peor frescura.
5b. Los filtros de elegibilidad (planetary, player-owned, restricted, permit, prohibited, pad, distancia de llegada, supply/demand) se aplican y explican; una prueba con estaciones de ejemplo (Reeves Orbital y no-UC) nunca muestra paradas no UC; con `allow_prohibited=false` no se oferta una commodity prohibida en el destino.
6. El filtro de frescura por defecto (≤30 días) excluye tramos viejos salvo que el usuario lo desactive explícitamente; los descartes son explicables en UI. Fechas ISO/epoch, campos nulos omitidos y nombres de commodities se normalizan correctamente en tests.
7. El plugin EDMC envía eventos al backend con token; si el backend no está, encola y reenvía al volver; no bloquea EDMC.
8. Los tests unitarios/integración pasan sin red externa (fixtures de Spansh: página 0/1, booleanos 0/1, `max_price_age` epoch, timestamps mixtos, paradas no UC).
9. No hay secretos en el repositorio, frontend, respuestas HTTP ni logs.
10. La documentación de operaciones permite a otra persona instalar y ejecutar el MVP en este equipo.

---

### Estado de implementación (2026-12-25)

- **Fases 0–5 completadas**: criterios 1–10 cubiertos en backend y frontend (frontend MVP con Panel, Estaciones UC, Planificador y Ajustes), verificados con tests backend sin red (117 tests), `npm run lint`/`npm run build` y navegador headless contra la base real. En el Planificador el grafo acotado puede devolver 0 loops desde algunas anclas según filtros/truncado (p. ej. Rajito con `max_price_age_days=null` y 500 candidatas); en ese caso la UI muestra `reasons`/`suggestions`, y con los ajustes por defecto desde Rajito se obtuvieron 5 loops reales.
- **Pendiente de Fase 6**: endurecimiento y release local (tests de integración adicionales con fixtures Spansh/EDMC, outbox/replay, checklist reproducible desde cero y revisión final de operaciones).

---

## 9. Decisiones menores abiertas (no bloquean el inicio)

- Nombre visible de la app (temporal: **Elite Trade Planner — Union Cosmos**).
- Puerto por defecto (propuesto: `8787`; configurable).
- Persistencia de mercados visitados de EDMC: TTL sugerido 6 h (alineado con caché Spansh); siempre prevalece la fecha más nueva entre fuentes.
- Estilo visual del frontend (se definirá al implementar UI; no hay mockup todavía).
