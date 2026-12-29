# Roadmap y plan de trabajo — Elite Trade Planner

- **Versión:** 1.6 (2026-12-29; Fases 0–5 del MVP completadas, Fase 6 siguiente; anexo Guía de Ingeniería con E0 aprobada y E1 implementado)
- **Objetivo del MVP:** estado del comandante vía EDMC/journals + estaciones UC con mercado + frescura como ítem + planificador local de `loops` con extremos estación/sistema en las 4 combinaciones.
- **Relacionados:** [Requisitos](REQUISITOS.md), [Arquitectura](ARQUITECTURA.md), [API](API.md), [Modelo de datos](MODELO_DATOS.md), [Brechas](BRECHAS.md), [Herramientas](HERRAMIENTAS.md), [Roadmap del anexo de Ingeniería](ingenieria/ROADMAP.md)

---

## Fase 0 — Fundaciones del proyecto

**Estado:** completada (2026-12-25).

**Objetivo:** repositorio y entorno listos para construir sin exponer secretos.

| Tarea | Entregable |
|---|---|
| Inicializar git y `.gitignore` (`INARA API.txt`, `.env`, `data/`, `*.db`, `bridge.json`, logs, `node_modules`, `.venv`) | Repo limpio; verificar `git status` sin secretos |
| Estructura de carpetas backend/frontend/edmc_plugin/scripts/docs | Árbol según [Arquitectura §3](ARQUITECTURA.md#3-estructura-propuesta-del-repositorio) |
| `pyproject.toml` Python 3.13+ (fastapi, uvicorn, httpx, pydantic, pytest) | `pip install -e .[dev]` funcional |
| Frontend Vite + React + TypeScript base | `npm run dev` y `npm run build` funcionando |
| Config de runtime `%LOCALAPPDATA%\EliteTradePlanner\` y generación de `bridge.json` | Token de 32 bytes y archivo con permisos de usuario |
| CI local/scripts: lint, typecheck, tests | `scripts/dev.ps1` o equivalente |

**Criterio de salida:** backend `/api/health` responde y frontend muestra estado vacío; ningún secreto versionado.

---

## Fase 1 — Backend base, SQLite y seguridad local

**Estado:** completada (2026-12-25).

- Migración `001_init.sql` y runner de migraciones.
- FastAPI en `127.0.0.1:8787`; configuración, CORS de desarrollo, logging redactado.
- Endpoints base: `GET /api/health`, `GET/PUT /api/settings`, `GET /api/diagnostics`.
- Dependencia de seguridad `X-Bridge-Token` y tests de 401/202.
- Tests unitarios de `freshness` y `danger` con casos límite.

**Criterio de salida:** tests verdes sin red; `GET /api/health` y `/api/settings` funcionales; token inválido rechazado.

---

## Fase 2 — EDMC desde el primer día (puente + estado)

**Estado:** completada (2026-12-25).

- Plugin `edmc_plugin/EliteTradeBridge/load.py` + `bridge.py`:
  - hooks `plugin_start3`, `plugin_stop`, `journal_entry`, `dashboard_entry`, `cmdr_data`;
  - sanitización, `event_uid`, cola persistente, worker con backoff y timeouts;
  - sin bloqueo de EDMC; log local del plugin sin tokens.
- Backend `POST /api/ingest/edmc`:
  - dedupe en `ingest_events`; actualización de `commander_state`;
  - `Market` event actualiza `markets` con timestamp del evento;
  - `GET /api/commander/state` con `is_stale` y etiqueta "última sesión conocida".
- Lector de journals (`journal_cursors` + reingesta de respaldo) y reconciliación con EDMC.
- Script `install_plugin.ps1` (copia el plugin a `%LOCALAPPDATA%\EDMarketConnector\plugins\EliteTradeBridge`).

**Criterio de salida:** con EDMC abierto, un evento de prueba aparece en `/api/commander/state`; con backend apagado el plugin guarda en outbox y reenvía al arrancar; `Loadout` real del 23/12 se reconstruye desde journals.

---

## Fase 3 — Universo Union Cosmos y mercados

**Estado:** completada y verificada (2026-12-25). Censo real: **522** sistemas UC (los 521 de `systems/search` + sistemas no UC añadidos), **1738** estaciones UC, **1529** con flag `has_market=true`, **1399** con datos de mercado, **266 940** cotas, **19** sistemas no UC con estaciones UC. Endpoints: `POST /api/sync/spansh`, `GET /api/sync/status`, `GET /api/stations`, `GET /api/stations/{market_id}`, `GET /api/stations/{market_id}/market`, `POST /api/stations/{market_id}/refresh`. Tests: `test_spansh_client.py`, `test_sync.py`, `test_stations.py`.

- Cliente Spansh con rate limiter único (≤1 req/s), reintentos y timeout.
- `POST /api/sync/spansh` + `GET /api/sync/status`: paginación `page=0...`, `size=100`, filtros `{value:...}`; upsert de sistemas/estaciones con campos de elegibilidad (planetary, carrier, permit, prohibited, services, visits); guarda `counts` reales (521 sistemas, 1738 estaciones, 1529 con flag `has_market=true`, 1399 con datos de mercado, 267 168 cotas).
- `stations/search` ya trae `market[]`, `market_updated_at`, `prohibited_commodities`, `export_commodities` e `import_commodities`: la sincronización guarda también los mercados (18 páginas + 6 de sistemas; ~140–150 MB, minutos a ≤1 req/s, progreso visible, en segundo plano).
- Tras sincronizar estaciones, obtener con `GET /api/system/{id64}` los sistemas no UC que contienen estaciones UC (27 estaciones en 15 sistemas el 2026-12-24) y guardar coords/seguridad.
- `has_market` (flag) y `has_market_data` (derivado; 32 estaciones tienen datos sin flag, 162 flag sin datos); parseo tolerante a campos nulos omitidos y `type` ausente.
- `GET /api/stations` con filtros de radio/frescura/pad/peligro/planetary/carrier/permit/distancia de llegada; `GET /api/stations/{market_id}`.
- `GET /api/stations/{market_id}/market` devuelve el mercado cacheado (de la sincronización o de `GET /api/station/{market_id}` si falta/TTL vencido); cola ≤1 req/s, dedupe y fallback a dato viejo marcado `cache_stale`.
- Cálculo de `freshness` (normalizando ISO vs epoch; `status` en inglés y etiqueta español) y `danger` (`security` + `controlling_minor_faction_state`; desconocido = null) como objetos de respuesta.

**Criterio de salida:** sincronización completa sin saltarse la página 0 y con mercados incluidos; estación de Rajito (Reeves Orbital, `market_id 3224557824`) muestra mercado y frescura; filtro por defecto de 30 días excluye datos viejos; se puede incluir explícitamente y se advierte.
- **Detalle de la fase:** sincronización única con mercados incluidos; refresco de estación bajo demanda con dedupe, TTL 6 h, progreso y fallback `cache_stale`; parseo con clave canónica de commodity + `display_name` + categoría; upsert por fecha/fuente; tests con fixtures de nombres Title Case vs minúsculas, timestamps ISO vs epoch, campos nulos, 32/162/27 casos especiales; nada de Spansh en el arranque.

---

## Fase 4 — Planificador `loops` (MVP)

**Estado:** completada (2026-12-25). Implementación real:

- Job local `local_loops` en tabla `jobs` con worker secuencial daemon; al arrancar se recuperan jobs interrumpidos y se limpian los antiguos (últimos 200/7 días).
- `POST /api/routes/loops` valida el request (`extra=forbid`), resuelve extremos y los valida en el POST (400 claros), y guarda `params_json={"request","effective"}` con las estaciones resueltas (máx. `max_candidates=5`). `GET /api/routes/jobs/{id}` y `POST /api/routes/jobs/{id}/cancel` (404/409). `route`/`enroute` → `501`.
- `max_price_age_days`/`max_danger`/`max_distance_to_arrival_ls`: omitido usa config; `null` explícito = sin límite. `cargo_capacity`/`credits`/`max_hop_distance_ly` omitidos usan `commander_state` o `simulation_overrides` si `simulation=true`.
- Grafo acotado: `MAX_GRAPH_STATIONS=500` candidatos, `MAX_TOP_EDGES=12` por estación, `MAX_OPPORTUNITIES_PER_EDGE=5`; búsqueda DFS con `MAX_LOOP_EVALUATIONS=100 000` y `MAX_LOOP_SECONDS=25`; refresco de mercados ausentes/vencidos con TTL, `PLANNER_MAX_FETCHES=10`, dedupe y fallback a caché.
- Resultado con `stops`, `hops` (compra/venta, toneladas, capital por tramo, profit/t, profit total, saltos, frescura, peligro), `totals` (profit, capital pico, saltos, distancia, peor frescura, peligro máximo), `warnings`, `reasons`, `suggestions` y `stats`; el destino obliga a que el ciclo pase por su estación.
- Tests: `test_routes.py` (19 tests sin red; total backend **117 passed**). Verificación en vivo (2026-12-25, base real): con los ajustes por defecto (30 días), origen Rajito (sistema) → 5 loops de 2 paradas (hasta 87 096 CR; ancla Koolhaas Orbital). Origen Wise Beacon (`market_id 4209187843`) → 3 loops de 2 paradas (57 024 CR, 27 320 CR de capital pico). Con origen Rajito y `max_price_age_days=null` (universo truncado a 500) devolvió 0 loops y explicó el motivo con `reasons`/`suggestions`: el límite de 12 tramos por estación puede dejar al ancla sin ciclo cerrado según los filtros.

- `POST /api/routes/loops` + job worker local (sin depender de `/api/trade/loops` de Spansh):
  - resolver extremos estación/sistema en las 4 combinaciones y devolver estación concreta;
  - usar mercados cacheados de la sincronización; pedir solo ausentes/vencidos (`GET /api/station/{market_id}`) con cola ≤1 req/s y progreso;
  - construir tramos entre estaciones UC con datos de mercado dentro de radio y `max_hop_distance_ly`, aplicando filtros (planetary, player-owned/restricted, permit, prohibited en destino, pads, distancia de llegada, frescura, peligro);
  - buscar loops de 2–5 paradas (default 2, búsqueda acotada con límite de candidatos y tiempo); simular caja secuencial (`cash=credits`; `tons=min(cargo, supply, demand, floor(cash/buy))`), calcular profit, capital inicial pico `max_i(C_i − Σ profit previos)`, saltos y totales;
  - validar todo localmente: todas las paradas UC con datos de mercado (`has_market_data`); nunca mostrar resultados crudos de Spansh con paradas no UC.
- `route` y `enroute`: contrato reservado (`501` en MVP); tests de que devuelven `NOT_IMPLEMENTED` con mensaje claro.
- Opcional post-MVP: usar `/api/trade/*` solo como comparador, nunca como fuente directa.

**Criterio de salida:** el planificador local devuelve loops con estaciones UC concretas, beneficio, capital, saltos, frescura por tramo/peor y peligro desde un origen con ciclo en el grafo; si no hay resultados (p. ej. Rajito con el límite top-12), explica el motivo y qué filtro relajar. Los tests usan fixtures de mercados/estaciones sin red. **Cumplido (2026-12-25).**

---

## Fase 5 — Frontend MVP

**Estado:** completada y verificada en navegador local (2026-12-25).

Implementación real (React 19 + TypeScript + Vite, sin librerías adicionales; `frontend/src/`):

- Cliente API tipado (`api.ts`) con manejo uniforme de errores `{error:{code,message}}`, tipos de estaciones, mercados, comandante, ajustes, sincronización, jobs y resultados; utilidades de formato español y exportación CSV/JSON (`format.ts`).
- Componentes reutilizables: `FreshnessItem` (fecha, edad, estado y fuente), `DangerBadge` (índice con desglose) y `JobProgress` (etapa, contadores, barra de progreso y estado).
- **Panel**: estado del comandante con etiqueta/fuente/antigüedad y overrides de simulación, salud del backend y puente EDMC, resumen de la última sincronización y accesos rápidos.
- **Estaciones UC**: filtros de origen, radio, antigüedad (ajuste/días/sin límite con aviso), pad, planetarias, portaaviones/acceso restringido, permiso, prohibidas, frescura desconocida, distancia de llegada y peligro; tabla paginada con frescura y peligro; detalle con mercado, refresco manual, avisos de `cache_stale` y botones «Origen»/«Destino» que abren el Planificador con la estación precargada.
- **Planificador**: modo `loops` (los otros dos como «próximamente»); extremos estación/sistema (market_id, id64 o nombres); destino opcional; búsqueda, bodega, créditos, rango y simulación; filtros y límites con semántica ajuste/sin límite/valor; polling del job, cancelación, barra de progreso; resultados con totales, capital pico, saltos, frescura/peligro por tramo, avisos, motivos/sugerencias sin resultados, copiar ruta y exportar CSV/JSON.
- **Ajustes**: edición de valores por defecto y de Spansh/TTL/polling; sincronización `all`/`systems`/`stations` con progreso automático; overrides de simulación (guardar/limpiar); diagnóstico con contadores, últimos jobs y log redactado.
- Build servido por FastAPI en `/` (`frontend/dist`, ignorado por git; requiere `npm run build` tras clonar). Verificado con `npm run lint`, `npm run build` (`tsc -b && vite build`) y navegador headless contra el backend real: Panel, Estaciones con detalle de mercado, Planificador lanzando un job real con resultados y Ajustes; el botón «Origen» precarga la estación en el Planificador.

- Cliente API tipado; vistas Panel, Estaciones UC, Planificador, Ajustes.
- `FreshnessItem` y `DangerBadge` reutilizables; frescura visible en todas las estaciones, tramos, ruta y tabla.
- Formulario de planificador: origen/destino estación-sistema, radio, bodega/créditos/rango reales o simulados, antigüedad, incluir antiguos/obsoletos, planetary, portaaviones/restricción, permiso, prohibidas, pad grande, distancia de llegada, peligro.
- Resultados con lista de compra/venta por tramo (commodity, toneladas, precios, profit), capital inicial pico, saltos, frescura y peligro; copiar sistema/estación; exportar CSV/JSON.
- Progreso de job, estados vacíos con motivo y filtros a relajar, error/reintento; polling de estado y jobs.
- Build servido por FastAPI en producción local; sin secretos en el bundle.

**Criterio de salida:** recorrido completo en navegador local: ver estado actual → listar estaciones UC cercanas con frescura → planificar loop → ver resultados con todos los ítems. **Cumplido (2026-12-25).**

---

## Fase 6 — Endurecimiento y release local

**Estado:** siguiente fase (pendiente).

- Tests de integración con fixtures Spansh (página 0/1, 400, job queued→done) y EDMC.
- Pruebas de outbox/replay, dedupe, estado obsoleto, datos viejos y seguridad (token, bind).
- Documentación de operaciones actualizada con comandos reales; scripts de arranque.
- Backups SQLite; limpieza de datos; revisión de logs sin secretos.
- Checklist de aceptación de [Requisitos §8](REQUISITOS.md#8-criterios-de-aceptación-del-mvp).

**Criterio de salida:** checklist MVP completo y reproducible desde cero en este equipo.

---

## Backlog post-MVP (sin bloqueo)

1. **`route` y `enroute`** con planificador local (mismos objetos de frescura/peligro y extremos cruzados); Spansh `/trade/*` solo como comparador opcional.
2. **EDDN `commodity-v3.0`** en vivo (filtrado por estaciones vigiladas) y actualización selectiva de mercados.
3. **Comparador opcional con Spansh `/trade/*`** (solo con validación local; nunca resultados crudos no UC).
4. **CAPI propia** (OAuth PKCE) si se necesita perfil fuera de EDMC; nunca extraer tokens de EDMC.
5. **Inara** (app registrada + key propia) solo perfil/CG, si aporta valor.
6. **Ruta de saltos exacta** con `generic/route`/NavRoute y consumo de combustible; planificación multi-salto.
7. **Alertas**: estación con mercado fresco detectada, cambios de precio, rutas nuevas.
8. **Mapa/gráfico** de sistemas UC y radio; exportar CSV.
9. **Overlay EDMC** o notificación al llegar a estación con frescura.
10. **Migración híbrida opcional a Railway (D-019):** backend + SQLite con volumen single replica, plugin EDMC local por HTTPS, autenticación de UI/API, TLS y backups; fuera del MVP local-first.

---

## Anexo — Guía de Ingeniería (módulo separado)

**Estado:** E0 aprobada y E1 (fundaciones locales) implementado el 2026-12-29; E2–E8 pendientes. No forma parte del MVP local ni modifica sus fases.

- **Qué es:** módulo anexo que importa builds de EDSY/SLEF/journal y calcula en vivo materiales, ingenieros y cadenas de desbloqueo usando los journals del comandante. Sustituye la consulta manual representada por [INGENIERIA_KRATI.md](INGENIERIA_KRATI.md).
- **Encuadre:** mismo repo, carpeta `engineering/`, backend/SQLite/frontend propios; prototipo 100 % local y sin auth (E1–E6); nube Railway + Supabase solo en E7 (D-024, D-029).
- **Documentación completa y fases E0–E8:** [docs/ingenieria/ROADMAP.md](ingenieria/ROADMAP.md), [requisitos](ingenieria/REQUISITOS.md), [arquitectura](ingenieria/ARQUITECTURA.md), [modelo de datos](ingenieria/MODELO_DATOS.md), [API](ingenieria/API.md), [fuentes](ingenieria/FUENTES_DATOS.md), [operaciones](ingenieria/OPERACIONES.md).

---

## Definición de terminado (DoD) para cada tarea

- Código tipado y con tests relevantes; sin red en tests.
- Sin secretos en código/logs/respuestas; `.gitignore` correcto.
- Errores de API con mensaje claro para el usuario.
- Actualización de documentación si cambia contrato/modelo.
- Verificación manual del flujo tocado en local.
