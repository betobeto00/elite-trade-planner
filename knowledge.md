# knowledge.md — Problemas encontrados y soluciones

Base de conocimiento técnico del proyecto (Elite Dangerous UC Trade Planner).
Recoge los problemas reales detectados durante la investigación/implementación y la solución adoptada o recomendada. No contiene secretos.

Leyenda de estado: **Resuelto** = solución verificada; **Mitigado** = solución adoptada con seguimiento; **Norma** = regla de diseño obligatoria.

| ID | Área | Problema | Síntoma / evidencia | Solución | Estado |
|---|---|---|---|---|---|
| K-001 | Spansh | Filtros con formato incorrecto | Valores planos en `filters` → `400 {"error":"Invalid request"}` | Envolver cada filtro: `{"controlling_minor_faction":{"value":"Union Cosmos"}}` | Resuelto |
| K-002 | Spansh | Paginación desplazada | `page=1` devuelve `from=100`; `page=0` es la primera página. Paginar desde 1 pierde los primeros 100 resultados | Empezar en `page=0` y avanzar hasta `len(results) < size` o alcanzar `count` | Resuelto |
| K-003 | Spansh | `size` máximo real | `size=1000` devolvió 25 resultados; con 100 funciona | Usar `size=100` y paginar secuencialmente | Resuelto |
| K-004 | Spansh | `from` en el cuerpo no filtra | `{"from":500}` devolvió `from:0` | Usar solo `page`; ignorar `from` | Resuelto |
| K-005 | Spansh | `/trade/*` ignora JSON | `POST` JSON devolvió 202 con `parameters:{}` y resultados de toda la galaxia | Enviar `application/x-www-form-urlencoded`, booleanos `"0"`/`"1"` u omitir, y verificar `parameters` | Resuelto |
| K-006 | Spansh | Rutas asíncronas | `POST` devuelve `202 {"job":"...","status":"queued"}`; primer poll puede ser `state:"started"` | Polling `GET /api/results/{job}` hasta `state:"completed"`, `status:"ok"`; resultado en `result`; timeout 180 s | Norma |
| K-007 | Spansh | `/trade/loops` no filtra por facción | Anclado en Reeves Orbital (`market_id` 3224557824, UC), el job devolvió paradas no UC: QZF-89Z (Fleet Carrier), Dolgov Vision, Fabian City, Bolkow Terminal | **No usar `/trade/*` como motor**: planificador local sobre mercados cacheados; si se compara, validación local total | Resuelto |
| K-008 | Spansh | Límites de tasa desconocidos | Sin límites publicados ni cabeceras `X-RateLimit` | ≤1 req/s, peticiones secuenciales, caché SQLite, backoff exponencial ante 429/5xx | Norma |
| K-009 | Spansh | Paginación incompleta en pruebas | Un bucle con timeout corto dejó muestras parciales (421/521 sistemas, 1429/1529 estaciones) | Terminar el bucle con timeout holgado y persistir cada página; censo completo verificado 2026-12-24: 521 sistemas, 1738 estaciones, 1529 con flag, 1399 con datos de mercado; cargas en segundo plano con progreso | Resuelto |
| K-010 | Datos | Frescura de mercados | Censo 2026-12-24 (1399 estaciones UC con datos): 62 ≤7 d, 110 8–30 d, 238 31–90 d, 201 91–180 d, 788 >180 d; 162 con `has_market=true` sin datos | Ítem obligatorio "Frescura del mercado"; filtro por antigüedad (30 días por defecto; solo 172 estaciones con datos cumplen); priorizar EDMC/EDDN; cachear y no recalcular sobre datos viejos | Norma |
| K-011 | Inara | Key ligada a `appName` | Con `appName` propio: `{"eventStatus":400,"eventStatusText":"This application has no access allowed."}`; con `"E:D Market Connector"` funciona | No usar Inara para la app propia salvo registrar app y key vinculada; en MVP no depender de Inara | Resuelto |
| K-012 | Inara | Sin datos de mercado/facción | Docs solo ofrecen `getCommanderProfile` y `getCommunityGoalsRecent` como lecturas | Usar Spansh para sistemas/estaciones/mercados y journals/EDMC para estado | Resuelto |
| K-013 | Inara | Key en archivo plano | `INARA API.txt` contiene la key; `config.toml` de EDMC contiene credenciales | No imprimir/loguear; no versionar; usar variables de entorno/secretos locales; rotar si se comparte; crear `.gitignore` | Norma |
| K-014 | EDSM | Filtro por facción ignorado | `/api-v1/systems?faction=Union Cosmos` devolvió 55 846 sistemas e ignoró el filtro | No usar EDSM para listar sistemas UC; usar Spansh. EDSM solo enriquecimiento puntual | Resuelto |
| K-015 | EDSM/Inara web | Bloqueo anti-bot | `inara.cz` 503 y EDSM docs 403/Cloudflare; `websearch` MCP 403 | Usar APIs directas o `https://r.jina.ai/<url>` solo para documentación | Mitigado |
| K-016 | EDDB | Fuente extinta | README de EDDN indica EDDB difunto | No implementar EDDB | Resuelto |
| K-017 | EDDN | Esquemas/archivo pesado | Archivos históricos `.jsonl.bz2` por día/evento y base `eddn-lookup-v2` enorme | MVP sin EDDN histórico; después escucha selectiva `commodity-v3.0` y filtrado por estaciones vigiladas | Mitigado |
| K-018 | CAPI | Tokens OAuth | EDMC ya tiene sesión CAPI activa; tokens no localizados como archivo consumible; no deben extraerse | Plugin EDMC reenvía solo datos ya obtenidos; no copiar tokens; si se requiere OAuth propio, flujo PKCE con tokens propios cifrados | Norma |
| K-019 | CAPI | Respuestas parciales/retraso | Docs: `206` parcial (reintentar), `/journal` no se actualiza al momento, no abusar de llamadas | Respetar códigos y backoff; no duplicar llamadas; usar journal local como respaldo | Norma |
| K-020 | EDMC plugin | Bloqueo de UI | Los hooks de EDMC corren en el hilo de UI | Encolar eventos y enviar desde hilo worker; el hook solo hace `queue.put()` | Norma |
| K-021 | EDMC plugin | Eventos perdidos si la app no corre | App local apagada durante la sesión de juego | Outbox persistente en disco + reintentos; al arrancar la app, reenviar pendientes; journals como respaldo | Norma |
| K-022 | EDMC plugin | Carga de plugins en subcarpeta | Plugins locales como `BGS-Tally` usan `load.py` dentro de su carpeta | Estructura `plugins/EliteTradeBridge/load.py` con `plugin_start3` y hooks | Resuelto |
| K-023 | Estado | `Status.json` obsoleto | Revisado 2026-12-24: timestamp `2026-12-24T20:15:59Z`, `Flags 0` (juego cerrado; sesión 20:04Z–20:15Z sin eventos de vuelo) | Mostrar antigüedad del estado; no asumir tiempo real; usar último estado válido persistido y marcar "última sesión conocida" | Norma |
| K-024 | Estado | Journal más reciente sin vuelo | `Journal.2026-12-24T160505.01.log` solo tuvo `Fileheader`, `Friends`, `Shutdown` | Recorrer journals recientes hacia atrás hasta encontrar `Loadout`/`Location` válidos; guardar estado en SQLite | Norma |
| K-025 | Negocio | Bodega muy pequeña | Loadout real (2026-12-23): `CargoCapacity=8 t`, créditos 9 624 271, rango 53.51 ly | Usar datos reales por defecto y permitir simular bodega/créditos/rango en el planificador | Norma |
| K-026 | Frescura | Fuentes en conflicto | Spansh, EDMC y EDDN pueden dar fechas/precios distintos para la misma estación | Resolver por `quote_updated_at` más reciente; guardar `source` por mercado; frescura de estación = máx. fecha de sus commodities; mostrar fuente | Norma |
| K-027 | Dominio | Extremos sistema vs estación | Un "sistema" como origen/destino no identifica una estación concreta | Resolver sistema → estaciones UC con mercado elegibles; devolver siempre la estación concreta usada y permitir fijar estación; misma estación para cerrar loop | Norma |
| K-028 | Dominio | Distancia euclídea vs saltos | El radio en ly no equivale a "1 salto" | Radio = filtro geográfico de candidatos; `max_hop_distance_ly` = límite por tramo validado contra rango de salto | Norma |
| K-029 | Entorno | Versión de Python | Python 3.14.4 es el predeterminado; 3.13 también instalado | Probar en 3.13/3.14; si falla una dependencia, fijar 3.13 en `pyproject.toml`/venv | Mitigado |
| K-030 | Seguridad | Exposición local | Backend en localhost con ingesta EDMC | Bind `127.0.0.1`, token aleatorio en `X-Bridge-Token`, rechazar no-loopback, sin CORS abierto, logs redactados | Norma |
| K-031 | Spansh | Booleanos de formulario | Enviar `"false"` se interpretó como verdadero (`allow_planetary:1`, `allow_player_owned:1`); `"0"`/omitido se comporta como false | En form usar `"0"`/`"1"` u omitir; nunca `"false"`/`"true"` | Resuelto |
| K-032 | Spansh | `max_price_age` es epoch, no días | Enviado `now-30*86400` devolvió `parameters.max_price_age="1795555687"` (segundos) | Interno `max_price_age_days` → `int(now_ts - days*86400)` solo si se llama a Spansh; el planificador local filtra por fecha | Resuelto |
| K-033 | Spansh | Loops devuelven paradas no UC | Prueba real con Reeves Orbital (UC) incluyó Fleet Carrier y estaciones de otras facciones; con flags 0 también | Planificador local obligatorio (D-015); validación final de todas las paradas; fixture de regresión | Resuelto |
| K-034 | Datos | Timestamps mixtos | `stations/search` y `/station/{id}` dan ISO UTC; `/trade/*` da `market_updated_at` epoch segundos | Convertir todo a ISO UTC en adaptadores; nunca comparar cadenas sin normalizar | Norma |
| K-035 | Datos | Nombres de commodities inconsistentes | Spansh usa Title Case (`Gold`, `Advanced Medicines`, `Occupied Escape Pod`); EDMC/EDDN minúsculas | Guardar `commodity_key` canónica (minúsculas/normalizada) + `display_name` + `category`; no agrupar por texto visible | Norma |
| K-036 | Modelo | Elegibilidad no trivial en Spansh | `is_player_owned` no existe directo; `requires_permit` está en sistemas (`needs_permit`); planetary/carrier access/prohibited solo en detalle/campos | Derivar `is_player_owned` de `type`/`carrier_name`/`is_dssa_carrier`; `requires_permit` de `needs_permit`; defaults conservadores en UI/API | Norma |
| K-037 | Rendimiento | Descarga de mercados sin bloquear | `stations/search` ya devuelve `market` por estación: el universo completo son 16 páginas (`size=100`) ≈ 5 MB y ~20–40 s a ≤1 req/s; `GET /api/station/{id}` solo hace falta para detalle/refresco | Sincronizar con `stations/search` (incluye mercados y `market_updated_at`); caché SQLite con TTL 6 h para refresco de estación; cola ≤1 req/s, dedupe, progreso visible; nunca bloquear el arranque | Resuelto |
| K-038 | Ecosistema | Sin plugin oficial de Spansh | SPA web sin sistema de plugins; live journal interno; plugins EDMC revisados solo navegan (SpanshRouter/SpanshTools/Spanshgin/Copilot) | App propia con API Spansh + hooks EDMC; overlay opcional; revisar licencias antes de copiar código de terceros | Resuelto |
| K-039 | Negocio | Economía incompleta si solo se usa profit/t | Sin bodega/créditos/supply/demand reales se sobreestima el beneficio | `tons=min(cargo,supply,demand)` y `tons>0`; simular caja secuencialmente (cada tramo gasta compra y recupera venta antes del siguiente); `capital_needed` del loop = pico de caja `max_i(C_i - Σ_{j<i} profit_j)`; saltos `ceil(dist/max_hop)` o ruta exacta | Norma |
| K-041 | Spansh | `stations/search` ya trae el mercado | Verificado 2026-12-24: cada resultado con mercado incluye `market[]` (commodity, category, buy_price, sell_price, supply, demand), `market_updated_at`, `prohibited_commodities`, `export_commodities` e `import_commodities`; sin fecha → `market` vacío/ausente | Sincronizar universos y mercados en una sola pasada paginada (`page=0...`, `size=100`); usar `GET /api/station/{id}` solo para refresco/detalle; guardar `quote_updated_at = market_updated_at` con `source="spansh"` | Resuelto |
| K-042 | Spansh | Campos nulos omitidos | En resultados de `stations/search` los campos sin valor no aparecen (p. ej. `market_updated_at`, `carrier_name`, `is_dssa_carrier`, `prohibited_commodities`); `market` puede faltar aunque `has_market=true` | Parsear con `.get()` y valores por defecto; no asumir que una clave existe ni que `has_market=true` implica mercado descargable | Resuelto |
| K-040 | EDMC/CAPI | Mercado en `cmdr_data` no confirmado | CAPI resume perfil/nave/estación; no se validó que `cmdr_data` traiga mercado completo | Eventos `Market`/journal son la vía fiable; aceptar resumen CAPI sanitizado si llega; Spansh fallback; no bloquear MVP | Mitigado |
| K-043 | Planificador | Grafo acotado sin ciclo hacia el ancla | Verificado 2026-12-25 con datos reales: origen Rajito (sistema o Reeves Orbital, `market_id 3224557824`) con `max_price_age_days=null` y 500 estaciones (universo truncado) devolvió 0 loops (`evaluations=0`) porque sus 12 mejores tramos salientes no tenían vuelta entre los 12 mejores; desde Wise Beacon (`4209187843`) devolvió 3 loops de 2 paradas (57 024 CR, capital pico 27 320 CR). Con los ajustes por defecto (30 días, 114 candidatas) desde Rajito se obtuvieron 5 loops reales (ancla Koolhaas Orbital). | Aceptar el límite `MAX_TOP_EDGES=12` como coste de la búsqueda acotada; devolver siempre `reasons` y `suggestions` cuando `count=0`; documentar que el resultado depende de los filtros/truncado (D-021) | Resuelto |
| K-044 | Frescura/caché | Fecha de dato vs fecha de descarga | La frescura de la estación se calcula con `MAX(stations.market_updated_at, MAX(markets.quote_updated_at))`, pero el refresco bajo demanda usa `MAX(fetched_at)` (TTL de la caché); en fixtures de test, cotas con `quote_updated_at` viejo pero `fetched_at` nuevo parecen frescas si solo se envejece la estación | Separar ambos conceptos en tests y consultas: envejecer `quote_updated_at` para probar filtros de frescura y `fetched_at` para probar TTL/refresco; en producción Spansh fija ambos al sincronizar | Norma |
| K-045 | Planificador/jobs | Cancelación frente a finalización | Si el handler termina después de cancelar, un `UPDATE` normal podría sobrescribir `cancelled` | El worker comprueba `cancel_event` antes de pasar a `done`; las actualizaciones de progreso usan `WHERE status='running'`; los tests bloquean el refresco de Spansh para cancelar en vuelo y verifican que el job queda `cancelled` (409 al volver a cancelar) | Resuelto |

---

## Detalle de problemas clave

### K-001 / K-002 / K-003 — Spansh search: filtros, páginas y tamaño

Consulta correcta (primera página):

```json
POST /api/stations/search
{
  "filters": {
    "controlling_minor_faction": { "value": "Union Cosmos" },
    "has_market": { "value": true }
  },
  "size": 100,
  "page": 0
}
```

Bucle correcto:

```python
page = 0
results = []
while True:
    data = post("/api/stations/search", {..., "size": 100, "page": page})
    batch = data["results"]
    results.extend(batch)
    if len(batch) < 100 or len(results) >= data["count"]:
        break
    page += 1
    sleep(1)  # rate limit conservador
```

Errores a evitar:

- `page = 1` como primera página (omite 100 resultados).
- `size = 1000` (la API devolvió 25).
- Filtros como `"has_market": true` en lugar de `{"value": true}`.
- Reintentar todo el bucle desde cero tras un timeout: persistir cada página.

### K-005 / K-006 — Spansh trade: formulario y job (solo comparador opcional)

```python
from time import time
from urllib.parse import urlencode

data = urlencode({
    "near_market_id": 3224557824,   # estación UC concreta; aun así devuelve no UC
    "within": 100,
    "loop_size": 2,
    "max_hop_distance": 53.514061,
    "max_price_age": int(time() - 30 * 86400),  # timestamp de corte, NO días
    "allow_planetary": 1,           # usar "0"/"1" u omitir; "false" se lee como verdadero
    "requires_large_pad": 0,
    "allow_player_owned": 0,
}).encode()
POST /api/trade/loops   (Content-Type: application/x-www-form-urlencoded)
# -> 202 {"job": "...", "status": "queued"}

# polling
GET /api/results/{job}  # hasta state == "completed" y status == "ok"; primer poll puede ser "started"
# respuesta: {created_at, job, parameters, result, state, status, updated_at}
# loops en result.loops[]; resultado en result (no results)
```

Comprobar siempre que `parameters` contiene lo enviado; si está vacío, el cuerpo no se interpretó (JSON en lugar de form). **El MVP no llama a `/trade/*`**; ver K-033 y D-015. Los resultados de `/trade/*` traen `market_updated_at` epoch; `stations/search` y `/station/{id}` traen ISO UTC.

### K-010 / K-026 — Frescura del mercado como ítem

Cada estación y cada tramo debe exponer y mostrar:

```json
"freshness": {
  "market_updated_at": "2026-12-23T22:46:40Z",
  "age_days": 1.1,
  "status": "fresh",
  "label": "Actualizado hace 1 día",
  "source": "spansh"
}
```

- `age_days = now_utc - market_updated_at`.
- Categorías (código API / etiqueta UI): `fresh`/fresco ≤7 d; `recent`/reciente 8–30 d; `old`/antiguo 31–90 d; `stale`/obsoleto >90 d; `unknown`/desconocido sin fecha. El código `stale` de frescura no es el flag `cache_stale` de caché vencida de `/market`.
- La frescura de estación es la fecha **máxima** entre `stations.market_updated_at` y `MAX(markets.quote_updated_at)`, con la fuente de esa fecha.
- La ruta muestra la **peor** frescura de sus tramos y el detalle por tramo.
- Precios de distintas fuentes: gana el `updated_at` más reciente por commodity; nunca mezclar sin registrar `source`.
- Si el usuario amplía `max_price_age_days`, los datos viejos se muestran con advertencia visible, nunca como si fueran recientes.

### K-011 / K-012 / K-013 — Inara

- La key disponible solo es válida como `appName "E:D Market Connector"`. No usar ese appName en una app de terceros.
- Inara no ofrece consultas de mercados/facciones; no intentar simularlo con eventos de escritura.
- La key está en texto plano: tratarla como contraseña; no incluirla en documentación, código, frontend ni logs.

### K-020 / K-021 — Puente EDMC sin bloquear ni perder eventos

Diseño del plugin `EliteTradeBridge`:

1. Hooks (`plugin_start3`, `journal_entry`, `dashboard_entry`, `cmdr_data`) solo hacen `outbox.put(evento)` en memoria/disco.
2. Un hilo worker envía por lotes a `POST http://127.0.0.1:8787/api/ingest/edmc` con `X-Bridge-Token`.
3. Si falla la conexión, guarda el lote en una cola persistente (p. ej. SQLite/JSONL en `%LOCALAPPDATA%\EliteTradePlanner\bridge_outbox.jsonl`) y reintenta con backoff.
4. Al iniciar la app, el backend reingiere journals recientes como respaldo y deduplica por `(commander, event, timestamp)`.

Config del puente: archivo local `bridge.json` generado por la app con `url` y `token`; nunca hardcodear tokens en el plugin.

### K-027 — Extremos estación/sistema (4 combinaciones)

| Origen | Destino | Resolución |
|---|---|---|
| Estación | Estación | Directa por `market_id` |
| Estación | Sistema | Origen fijo; destino se expande a estaciones UC con mercado del sistema destino y se elige la mejor (según beneficio/frescura/peligro) o se listan candidatas |
| Sistema | Estación | Origen se expande a estaciones UC con mercado del sistema origen; destino fijo |
| Sistema | Sistema | Ambos se expanden a sus estaciones UC con mercado; se evalúan combinaciones |

Reglas:

- Siempre se devuelve la **estación concreta** usada en cada extremo.
- En un loop, la estación de origen es también la de cierre del ciclo.
- Si un sistema no tiene estaciones UC con mercado, es inválido para ese extremo (mensaje claro en UI).
- La expansión está limitada por radio, frescura, pad y número máximo de candidatas para no multiplicar peticiones.

### K-028 — Radio vs distancia de salto

- `search_radius_ly` (radio): filtro geográfico de candidatos alrededor de la ubicación/sistema origen. Por defecto 100 ly. No implica ruta directa.
- `max_hop_distance_ly`: distancia máxima entre dos paradas consecutivas del plan; se valida contra el rango de salto de la nave (53.51 ly actual; configurable/simulable).
- La UI debe explicar la diferencia para evitar interpretar el radio como "saltos".

### K-033 / K-039 — Planificador UC local (regla del MVP)

- **Motor:** buscar loops localmente sobre mercados cacheados en SQLite (estaciones UC con `has_market_data=1`); no usar `/trade/loops` como motor. Evidencia K-033.
- **Extremos:** estación o sistema en las 4 combinaciones; sistema → estaciones UC con datos de mercado (`max_candidates=5`), siempre devolver estación concreta. Una estación UC puede estar en un sistema no controlado por UC (15 sistemas/27 estaciones hoy).
- **Caché:** la sincronización de `stations/search` ya trae los mercados (K-041); el planificador usa esa caché y solo pide ausentes/vencidos con cola global ≤1 req/s, dedupe, TTL 6 h y fallback `cache_stale`.
- **Filtros:** radio 100 ly, `max_hop_distance_ly` (rango real), `max_price_age_days`, planetary/player-owned/restricted/permit/prohibited, `requires_large_pad`, `max_distance_to_arrival_ls`, `min_supply`/`min_demand`, `max_danger`.
- **Búsqueda:** `loop_size` 2–5 (default 2), `top` 5; imponer límites de candidatos/tiempo.
- **Cálculo secuencial con caja:** simular los tramos en orden con `cash = credits`; en cada tramo `tons = min(cargo, supply, demand, floor(cash / buy_price))` (si `buy_price=0` o `tons=0`, descartar con motivo); `profit_total = tons * (sell_dest - buy_orig)`; `cash = cash - tons*buy_orig + tons*sell_dest`. `capital_needed` del loop = máximo déficit acumulado de caja `max_i(C_i - Σ_{j<i} profit_j)` (pico de caja), no suma ciega; `jumps=ceil(distance_ly/max_hop_distance_ly)` (0 si es el mismo sistema) o ruta exacta. Si `credits` no cubre el pico, limitar toneladas por tramo o devolver advertencia de déficit.
- **Salida:** por tramo incluye `freshness` (peor de sus estaciones), `danger` (máximo); loop con `worst_freshness`, `max_danger`, `source="local"`, lista de compra/venta y `warnings`.
- **Validación final:** todas las paradas UC con mercado y filtros; si no hay resultados, motivo desglosado.

### K-031 / K-032 / K-034 / K-035 — Normalización Spansh/EDMC

| Dato | Regla |
|---|---|
| Booleanos form Spansh | Enviar `"0"`/`"1"` u omitir; `"false"` se leyó como verdadero |
| `max_price_age` Spansh | Timestamp epoch de corte en segundos; nuestro campo interno es días y se convierte solo si se usa Spansh |
| Fechas | `stations/search` y `/station/{id}` ISO UTC; `/trade/*` epoch segundos; normalizar todo a ISO UTC |
| Commodities | `commodity_key` canónica (`advanced_medicines`) + `display_name` (`Advanced Medicines`) + `category`; no agrupar por texto visible |
| Mercado estación | Upsert por fecha más reciente; guardar `source`; `prohibited_commodities` puede venir como `[{"name":"Slaves"}]` |

### K-037 / K-038 — Caché de mercados y ecosistema

- Verificado 2026-12-24: `stations/search` devuelve `market[]` completo; 1738 estaciones UC = 18 páginas (`size=100`), ~140–150 MB en total y minutos a ≤1 req/s (1399 estaciones con datos, 267 168 cotas). La sincronización inicial ya deja todos los mercados en SQLite; no hay que descargar 1529 estaciones una a una.
- Mantener TTL 6 h y refresco por estación (`GET /api/station/{id}`) bajo demanda (detalle, refresco manual, o mercado ausente); cola ≤1 req/s, dedupe en vuelo, progreso visible y fallback a dato previo con `cache_stale=true`.
- Spansh web no tiene plugins oficiales; su live journal es interno. Plugins EDMC revisados (`EDMC_SpanshRouter`, `EDMC-SpanshTools`, `Spanshgin`, `EDMC-Copilot`) son de navegación; no cubren comercio UC. Construir planificador propio; overlay opcional (`EDMCModernOverlay`); respetar licencias.

### K-043 — Estaciones UC en sistemas no UC y campos omitidos

- 27 estaciones UC con mercado están en 15 sistemas cuya facción controladora no es Union Cosmos (p. ej. `HIP 19305` controlado por `He Qinga Fortune Co`). `systems/search` por facción no los devuelve y `stations/search` no trae coords del sistema: sincronizar esos sistemas con `GET /api/system/{id64}` (coords, seguridad, estado) antes de insertar las estaciones para cumplir la FK y calcular radio. Hasta entonces, excluirlas del radio con advertencia.
- `stations/search` omite campos nulos: `has_market` ausente = falso (209 estaciones UC), `type` ausente en 94 (incluye Construction Sites), `market`/`market_updated_at` ausentes en 162 con flag; 32 estaciones tienen mercado sin flag. Usar `has_market` y `has_market_data` por separado; las estrictas (`requires_large_pad=true`, `allow_planetary=false`) excluyen datos desconocidos.
- Los sistemas UC no traen `state` (nulo en los 521); el estado de la facción está en `controlling_minor_faction_state` (`War` 4, `Civil Unrest` 15, `Election` 9, `Boom` 5, nulo 283). Usarlo para el peligro.

### K-030 — Seguridad de la ingesta local

- Backend solo en `127.0.0.1` (no `0.0.0.0`).
- Token aleatorio de 32 bytes en `bridge.json`; el backend rechaza peticiones sin `X-Bridge-Token` válido.
- No registrar tokens, claves Inara ni cuerpos CAPI completos.
- Si se inicializa git: `.gitignore` con `INARA API.txt`, `.env`, `data/`, `*.db`, `bridge.json`, logs.

---

## Comprobaciones rápidas (smoke checks) para desarrollo

- `GET /api/health` responde `{"status":"ok"}` sin tocar APIs externas.
- `POST /api/ingest/edmc` sin token → `401`; con token y evento de prueba → `202` e inserta en SQLite.
- `GET /api/stations?faction=Union+Cosmos&within_ly=100&max_price_age_days=30` no dispara más de 1 req/s a Spansh.
- Un loop local devuelve solo estaciones UC con mercado (nunca QZF-89Z/Fabian City si no son UC), con `freshness` por tramo y `worst_freshness`; si un tramo supera la antigüedad, no aparece salvo `include_old`/`max_price_age_days` ampliado.
- `tons=0` nunca aparece; `capital_needed` total es pico de caja y respeta créditos.
- Fixtures con booleanos Spansh `"0"`/`"1"`, `max_price_age` epoch, timestamps ISO+epoch y commodities Title Case/minúsculas pasan normalización.
- Con `Status.json` viejo, la UI muestra la edad del estado y no "en vivo".
- Logs de backend no contienen la cadena de la API key de Inara ni tokens.

## Pendiente de validar durante la implementación

- Confirmar en EDMC real si `cmdr_data`/CAPI aporta resumen de mercado; si no, usar solo eventos `Market`/journal y Spansh.
- Definir el formato definitivo del outbox del plugin EDMC y el tamaño máximo de lote.
- Medir el tiempo real de descarga de mercados por radio de 100 ly y ajustar `max_candidates`/timeouts.
- Verificar el comportamiento de `dashboard_entry` con EDMC cerrado/abierto y el orden de eventos `cmdr_data` vs journal.
- Validar búsqueda local de loops 2–5 con los datos reales UC (calidad/frescura de mercados) y ajustar poda/rendimiento.

---

## Anexo Guía de Ingeniería — hallazgos (2026-12-29)

- **K-044 — Formato de enlace de EDSY:** `https://edsy.org/#/I=` + `Loadout`/SLEF JSON comprimido con gzip y base64url (`=` puede venir como `%3D`); confirmado en el cliente de EDSY (`processURLHash` → `importData`), plugin de EDMC y PR de EDNexus. No hay API oficial: decodificar en local, sin pedir nada a edsy.org, y aceptar SLEF/`Loadout` pegado como fallback. Validar con builds reales en E3 porque el formato puede cambiar.
- **K-045 — EDEngineer como catálogo:** `blueprints.json` mezcla grados (`Grade` numérico), experimentales (`Grade` nulo, `Type` de módulo, `Engineers` sin `@`) y filas que no son de ingeniero (`Type` en `{Unlock, Human, Guardian, Suit, Weapon}` o `Engineers` con `@Technology/@Merchant/@Bartender/@Synthesis`). Los ingenieros por grado varían: derivar `max_grade` por ingeniero desde las filas de grados. Fijar snapshot con versión/hash y licencia MIT.
- **K-046 — Alias de materiales EDEngineer → journal:** 10 alias no identidad verificados contra el inventario real: `aberrantshieldpatternanalysis→shieldpatternanalysis`, `strangewakesolutions→wakesolutions`, `eccentrichyperspacetrajectories→hyperspacetrajectories`, `dataminedwakeexceptions→dataminedwake`, `anomalousbulkscandata→bulkscandata`, `inconsistentshieldsoakanalysis→shieldsoakanalysis`, `anomalousfsdtelemetry→fsdtelemetry`, `atypicaldisruptedwakeechoes→disruptedwakeechoes`, `unidentifiedscanarchives→scanarchives`, `peculiarshieldfrequencydata→shieldfrequencydata`; `shielddensityreports` y `uncutfocuscrystals` coinciden (identidad). **No existe** `FormattedName="shieldpatternanalysis"` en EDEngineer. El `Name` del evento `Materials` es la clave canónica; `Name_Localised` solo es presentación (p. ej. `fsdtelemetry` = "Telemetría de MDD anómala"). Las recetas referencian el `Name` inglés de `entryData`, no el `FormattedName`.
- **K-047 — Estado del comandante en journals:** `EngineerProgress` puede venir como lista en `Engineers[]` o entradas individuales y repetirse: acumular por `EngineerID` con el timestamp más reciente; `Progress` `Unlocked/Known/Invited`, `Rank` 0–5, `RankProgress` 0–100 (1/3 para referir). `Loadout` usa `Ship` o `ShipType` según versión; `Engineering.BlueprintName` puede necesitar alias. `Materials` es un snapshot completo por categorías.
- **K-048 — Cálculo de materiales del caso `TA-27K`:** con rango 5 del ingeniero las tiradas fijas son G1=1, G2=2, G3=3, G4=4, G5=5; desde G1 a G5 son 15 tiradas. Los experimentales se pagan una vez por módulo. El caso de referencia (build del 2026-12-29 + snapshot `Materials` 18:58:21Z) da 41 tipos necesarios / 33 faltantes / 8 cubiertos (Raw 12/12, Manufactured 24/17, Encoded 5/4); sirve de test dorado del motor.
- **K-049 — Revisión de datos 2026-12-29 (correcciones al diseño):**
  - `entryData.json` trae BOM (`utf-8-sig`): 371 filas = 139 materiales (28 Raw, 64 Manufactured, 47 Encoded) + 31 Commodity + 201 OdysseyIngredient; solo 104 materiales se usan en recetas de nave.
  - `blueprints.json`: 1172 filas, 265 sin grado. Descartando filas con algún `@` (121 filas de grados de síntesis/tecnología/mercader) y `Type` en `{Suit, Weapon, Unlock, Guardian, Human}` quedan 786 filas de grados → 160 blueprints, 154 experimentales, 25 ingenieros de nave, 550/510 pares blueprint/experimental-ingeniero. IDs `slug(module_type + " " + name)` únicos (p. ej. `multi-cannon-overcharged-weapon`, `multi-cannon-auto-loader`); `Flow Control` y otros experimentales se repiten entre módulos y necesitan el tipo en el ID.
  - El journal usa `BlueprintName` genérico por tipo de módulo (`Weapon_Efficient`, `FSD_LongRange`) y `ExperimentalEffect` simbólico (`special_multicannon_autoloader`): los alias deben ser por `(module_type, alias_key)` (`blueprint_aliases`, `experimental_aliases`).
  - Regla de rango/referido: desbloquear da G1; `rank_required` por módulo = `target_grade` (mín. 1; nunca “5 si aplica”); referidor listo si `unlocked` y (`rank > 3` o `rank == 3` y `rank_progress >= 33.34` en %). Snapshot: Tod rango 3/2 % (necesita rango 5 y 1/3 para Selene), Dweller rango 2/77 % (necesita rango 3 + 1/3 para Lei); `RankProgress` es entero 0–100. `EngineerProgress` puede traer `Acquainted`/`Barred` y eventos con `Rank` sin `Progress` (= `unlocked`).
  - Etiquetas de ingenieros: `EngineerID` verificados solo para Liz 300080, Farseer 300100, Elvira 300160, Dweller 300180, Tod 300260; a pie 400001+. El resto se obtiene de FDevIDs/journals en E2, sin inventar.
  - `Materials` del snapshot: 45 claves (1 Raw, 29 Manufactured, 15 Encoded). El plan dorado: 9 módulos, 5 grupos, 9 ingenieros totales (4 directos, 7 bloqueados en `unlock_order`), 1 directo con rango insuficiente; `unlock_materials`: 1 `material_item` (`scandatabanks` 50 → faltan 38) + 6 mercancías `manual_check` (Landmines 200, Kamitra Cigars 50, Fujin Tea 50, Painite 10 minado, Lavian Brandy 50, Gold 200).
  - Paquete y operación: `engineering/` usa layout plano con paquete `app` (ejecutar desde `engineering/` con `.venv\Scripts\python -m app.main` / `-m app.scripts.refresh_catalog`), no `engineering.app`. `.gitignore`: `/data/` anclado a raíz y `engineering/frontend/dist/` añadido; `engineering/data/` debe versionarse.
  - **Venv propio obligatorio:** el backend del MVP y `engineering/` exportan ambos el paquete de nivel superior `app`; instalarlos editables en el mismo `.venv` pisa el mapeo de `app`. `engineering/.venv` es independiente (ignorado por `.gitignore`).
  - **E1 implementado (2026-12-29):** `engineering/` con FastAPI `:8788`, migración `001_init.sql` (25 tablas + `schema_version=1`), runtime `%LOCALAPPDATA%\EliteTradePlanner\engineering\` (override `ETP_ENGINEERING_HOME`), `ETP_ENGINEERING_PORT`, precedencia `settings > config.json > defaults`, `/api/health` y `/api/diagnostics`, middleware loopback/Host con cabeceras de seguridad, frontend React/TS/Vite mínimo que consulta `/api/health`, 7 tests verdes + ruff/oxlint/build. El MVP no se modificó.

- **K-050 — E2 implementado (2026-12-29):** seed versionado en `engineering/data/` (EDEngineer commit `2cadd66d19509221ea2e5c2c132b8f04dc8167c8` con MIT `LICENSE`/`NOTICE`/`VERSION.json`; `engineers.json`, `modules.json`, `material_aliases.json`, `blueprint_aliases.json`, `experimental_aliases.json`). Carga automática al arrancar (`ensure_catalog_loaded`) y validación Pydantic; 139 materiales (28/64/47), 160 blueprints, 786 grados, 1885 ingredientes de blueprint + 508 de experimentales (2393), 154 experimentales, 25 ingenieros, 550/510 pares, 935 símbolos de módulo con los 38 tipos de blueprint cubiertos y sin avisos. Alias contextuales por `(module_type, alias_key)`: 238 de blueprint (incluye `Weapon_Efficient/Focused/Overcharged` por tipo de arma, p. ej. `hpt_pulselaserburst_gimbal_large` = Burst Laser + `Weapon_Focused`) y 163 de experimental (`special_fsd_heavy` → Deep Charge). `catalog_sources.version` coincide con el DDL; refresh hace upsert, aborta con `409 CATALOG_REFRESH_CONFLICT` si `build_modules` o `plan_runs.result_json` referencian IDs desaparecidos, y endpoints `/api/catalog/status`, `/api/catalog/refresh`, `/api/materials`, `/api/engineers`, `/api/engineers/{id}` (estado/inventario del último snapshot si existe). Script `refresh_catalog --download` resuelve commit de master, descarga raw files/LICENSE y registra SHA-256/filas. 16 tests verdes y ruff limpio.

- **K-051 — E3 implementado (2026-12-29):** `engineering/app/sources/edsy.py` (`decode_edsy_url` tolerante a fragmento `#/I=`, `=`, `%3D`, base64url/estándar, gzip y JSON `Loadout`/SLEF; `parse_slef`/`parse_journal_loadout` con claves tolerantes y `BuildImportError`), `engineering/app/services/importer.py` (normalización a `builds`/`build_modules`, alias contextuales de blueprint/experimental, ingeniero por `EngineerID`/nombre, parser auxiliar `normalized` best-effort con `Overcharged`/`Efficient` abreviados y singular/plural de experimentales, `warnings`/`unmatched`) y `engineering/app/api/builds.py` (`POST /api/builds/import`, `GET/PATCH/DELETE /api/builds`). Límite 2 MB con `PAYLOAD_TOO_LARGE` 422; correlación de `source_ref` EDSY por SHA-256. La build dorada `TA-27K` se importa desde EDSY/SLEF/journal/normalizado con 9 módulos, 9 ingenierizados y sin avisos; módulos/blueprints/experimentales desconocidos se guardan con avisos. 7 tests nuevos (23 en total) y ruff limpio.

- **K-052 — E4 implementado (2026-12-29):** motor de plan en `engineering/app/services/` (`recipes.py`: tiradas G1=1..G5=5, receta por grado, experimental una vez y agregación por módulo/total; `engineer_choice.py`: elegibilidad por `blueprint_engineers.max_grade` y `experimental_engineers`, ingeniero declarado solo si es elegible, preferencia desbloqueado > rango suficiente > mayor rango > burbuja > alfabético, Colonia excluida como principal salvo `include_colonia=true` y siempre listada como alternativa; `unlock.py`: estados del snapshot con `unlocked` como único desbloqueado y ausentes `unknown`, `referral_ready` rango 3 + 33.34 %, `rank_required` por ingeniero = máximo grado directo o `null` si solo refiere, `rank_ok`, cadenas `unlock_chain`, requisitos `material_item` vs inventario y `commodity` `manual_check`, pasos `referral`/curados/`engineer_rank`, `unlock_order` topológico estable solo no desbloqueados; `planner.py`: cruce build + último snapshot, `have/missing/covered`, `by_kind`, `unlock_materials`, `summary`, `warnings`, `unmatched`, `assumptions`) y endpoint `GET /api/builds/{id}/plan` (`include_colonia` default `false`, `roll_model` solo `rank5`, `404 BUILD_NOT_FOUND`, `409 NO_COMMANDER_STATE` con mensaje "Primero actualiza el estado del comandante"). Decisiones: `roll_model` inválido → `422 VALIDATION_ERROR`; `engineers[].rank_ok=false` si `rank_required=null`; Colonia declarada se ignora como principal si `include_colonia=false` con aviso; motivos `unmatched` añadidos `experimental_unavailable`, `experimental_module_mismatch`, `grade_exceeds_blueprint`; `plan_runs` no se escribe (recalculo bajo demanda). Verificación: `engineering/tests/test_plan.py` inserta snapshot congelado (45 materiales, 4 ingenieros de nave + 6 a pie) y reproduce el dorado `TA-27K` (9 módulos, 41/33/8 tipos, raw 12/12 110/104, manufactured 24/17 250/175, encoded 5/4 45/33, cadenas Liz→Hera→Broo / Tod→Selene→Didi / Dweller→Lei→Ram, `unlock_order` de 7, Ram 50 `scandatabanks` 12→38, 6 mercancías, Tod rango 3/2 % y Dweller rango 2/77 % con paso de subida, `warnings=[]`, `unmatched=[]`), más determinismo, 404/409, Colonia, cambio de snapshot e inválidos. 30 tests verdes y ruff limpio; sin migraciones ni cambios al MVP.

- **K-053 — E5 implementado (2026-12-29):** lector de journals en `engineering/app/sources/journals.py` (solo lectura de `Journal*.log`; último `Materials`/`Loadout` por timestamp; `EngineerProgress` acumulado por `EngineerID` y timestamp con listas/entradas individuales, estados `Unlocked/Known/Invited/Acquainted/Barred` y `Rank` sin `Progress` que infiere `unlocked` si no había estado o conserva `unlocked`; materiales desconocidos tolerados; parser de importación para objeto envoltorio, `events`, lista o evento único; errores `JOURNAL_DIR_NOT_FOUND`, `JOURNAL_DIR_NOT_READABLE`, `NO_JOURNAL_DATA`, `INVALID_EVENT`, `EMPTY_SNAPSHOT`), persistencia en `engineering/app/services/commander.py` (resolución de `engineer_id` por `EngineerID`/nombre; a pie/sin ficha `null` con `in_catalog=false`; retención de 20 snapshots con cascada) y endpoints `engineering/app/api/commander.py` + `settings.py` (`GET/PUT /api/settings`, `GET /api/commander/state`, `POST /api/commander/refresh`, `POST /api/commander/import`, `GET /api/commander/materials`). UI local en `engineering/frontend/src/App.tsx`/`App.css` con 4 pestañas: Importar/Builds, Plan (resumen, módulos, ingenieros/cadenas/pasos, materiales/cubiertos/desbloqueo/avisos, recálculo al refrescar estado), Comandante (fechas, nave activa, ingenieros, inventario, releer journals, importar JSON) y Catálogo/Ajustes (conteos, seed, ruta journals, incluir Colonia, puerto). Decisiones: `active_ship=null` sin datos de loadout; ingenieros ordenados por `ed_id`; inventario `commander/materials` ordenado por `kind` semántico (`raw`, `manufactured`, `encoded`), `group`, `key`; `PUT /api/settings` valida carpeta (`400 JOURNAL_DIR_NOT_FOUND`/`JOURNAL_DIR_NOT_READABLE`) y rechaza `port`/extras con `422`. UI verificada visualmente en Chrome headless con DevTools Protocol sobre entorno temporal y journals de prueba: 10 pasos (carga vacía, ajustes, refresh #1, importación `journal_loadout`, plan 41/33/8, refresh #2, plan 41/0/41, import snapshot #3, plan 41/41/0, sin errores de consola ni HTTP >=400) y 9 capturas revisadas; la revisión encontró y corrigió el refresco del estado de la carpeta tras guardar ajustes, el puerto real en el pie (antes fijo 8788), el estado vacío de ingenieros y refactorizó los efectos para eliminar los 4 avisos `set-state-in-effect`. Verificación: 6 tests nuevos en `test_commander.py` (lector/acumulación, refresh+materiales+ajustes, directorio ilegible, variantes/errores de import, validación de ajustes, flujo completo con journals dorados `TA-27K` → plan → inventario/rangos actualizados → plan recalculado): **36 tests verdes**, ruff limpio, frontend `npm run lint` (0 errores, 0 avisos) y `npm run build` OK. Commit previo de E1–E4 subido a `main` (`497edbb`); E5 subido en `main` (`9729c08`).

- **K-054 — E6 implementado (2026-12-29):** endurecimiento del prototipo local. `engineering/app/security.py` añade límite global de cuerpo de 8 MB con lectura limitada/replay y `413 PAYLOAD_TOO_LARGE`; `engineering/app/api/commander.py` limita `POST /api/commander/import` a 2 MB (`413 PAYLOAD_TOO_LARGE`, `details.max_bytes`) y registra/limpia el último error del lector de journals; `engineering/app/services/commander.py` persiste `journals_last_error` en `meta` con `{code,message,at}` (sin rutas ni datos del journal); `engineering/app/api/health.py` lo expone en `GET /api/diagnostics` (`journals.last_error`, `null` tras refresh correcto). UI: `role="status"` en avisos y `role="alert"` en errores. Fixture anonimizada `engineering/tests/fixtures/journals/Journal.2026-12-29T18.58.21.01.log` (sin CMDR/FID/rutas/tokens) y `engineering/tests/test_e6.py` con 5 tests: retención de últimos 20 snapshots con cascada y `plan_runs.snapshot_id=NULL`; límites 2 MB/8 MB y `extra=forbid` estricto; `last_error` y logs redactados; fixture en solo lectura y flujo dorado; rendimiento (en este equipo import ~19 ms <2 s y plan ~5–13 ms <500 ms con catálogo completo). Decisiones: se mantiene `422 PAYLOAD_TOO_LARGE` en builds para no romper el contrato E3 y `413` en commander/middleware; `last_error` solo se actualiza en refresh de journals. Verificación: **41 tests verdes**, ruff limpio, frontend `npm run lint` (0 errores, 0 avisos) y `npm run build` OK; verificación manual desde cero en este equipo con `ETP_ENGINEERING_HOME`/`ETP_ENGINEERING_PORT` temporales y UI en Chrome. Checklist de aceptación §7 completo en `docs/ingenieria/OPERACIONES.md` §5.1.

- **K-055 — E7 implementado (2026-12-29):** nube Railway + Supabase. `engineering/app/db.py` añade adaptador `psycopg` con `SET ROLE authenticated` + `request.jwt.claims` por conexión de usuario (RLS automática) y migración `engineering/migrations_postgres/001_init.sql` con `user_id uuid NOT NULL DEFAULT auth.uid()`, RLS de aislamiento por usuario y catálogo solo lectura para `authenticated`; el seed se carga con `executemany` (la carga fila a fila por el pooler superaba 3 minutos). `require_user` es una dependencia **asíncrona** (`run_in_threadpool` para validar el JWT contra Supabase): una dependencia síncrona fijaba el `ContextVar` en otro hilo, el endpoint no lo veía y `_pg_connect` caía en la conexión propietaria sin RLS; los tokens de `ContextVar` tampoco deben resetearse entre contextos FastAPI (`set(None)` en su lugar). Endpoints nuevos: `GET /api/auth/config`, `GET /api/me`, `POST /api/sync/commander` (bearer `SYNC_TOKEN` + `SYNC_USER_ID`), agente `engineering-sync` (`app/scripts/sync_agent.py`); en nube `commander/refresh`, `catalog/refresh` y `settings.journal_dir` son solo locales. Frontend sin `supabase-js`: magic link REST (`/auth/v1/otp`), tokens desde el hash a `localStorage`, `Authorization` en `api()`, logout y controles locales ocultos; `Dockerfile` multi-stage Node 24 + Python 3.13. Desplegado en Railway (`elite-engineering` / `engineering-api`, `https://engineering-api-production-fa725732.up.railway.app`) y Supabase (`elite-engineering`, `fdjdtdakuatbjbudqyjv`, `us-west-1`), Auth con registro deshabilitado, redirect a Railway y un usuario permitido; pooler `aws-1-us-west-1.pooler.supabase.com:5432` con `sslmode=require`. Verificación: **53 tests verdes** (12 nuevos `test_e7.py`), ruff limpio, lint/build frontend; nube local y externa con enlace mágico real en Chrome headless, UI autenticada con snapshot y controles locales ocultos, agente real contra Railway y RLS comprobada con segundo usuario temporal eliminado después; datos de prueba del usuario principal limpiados. Runbook y checklist en `docs/ingenieria/OPERACIONES.md` §9. Secreto: nunca versionar `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL` ni `SYNC_TOKEN`; `SUPABASE_ANON_KEY` es pública y se sirve en `/api/auth/config`.
- **K-056 — EDSY cambió a enlaces `#/L=` (2026-12-30):** EDSY exporta ahora `https://edsy.org/#/L=<hash>` con `HASH_VERSION=20` (`K` inicial); `#/I=` (gzip+base64) es el formato antiguo. El hash usa IDs internos de `eddb.js`: nave (1 car.), grupos hardpoint/utility/component/military/internal separados por comas, `slotbits`, coste/descuento, ingeniería (índices de blueprint/experimental del `mtype`, grado, roll) y nombre/identificador codificados con `hashEncodeT`. Se añadieron `decode_edsy_hash`, `normalize_edsy_export_build` y `engineering/data/edsy_hash.json` (89 KB, derivado de `eddb.js`, CC BY-NC 4.0). El export JSON de EDSY (`{header, data}` o lista SLEF) usa símbolos FDev (`Weapon_Overcharged`, `special_auto_loader`, `Misc_HeatSinkCapacity`) distintos de los del journal: se traducen a nombres visibles antes de resolver alias; se añadieron aliases `dirty-tuning` y `increased-range`, y un fallback de módulos pasivos no ingenierizables (fuel tank, fighter bay, MRP, meta alloy HRP, advanced docking computer, cargo hatch). La build real `TA-27K` se importa desde `#/L=` y desde el JSON de EDSY con 27 módulos / 20 ingenierizados; queda 1 aviso `unknown_blueprint` para `MRP_HeavyDuty` porque EDEngineer no trae blueprints de Module Reinforcement Package. `ETP_SYNC_URL` y `ETP_SYNC_TOKEN` se definieron como variables de usuario en Windows y `engineering-sync` subió un snapshot real (`synced: true`, 45 materiales, 11 ingenieros).
