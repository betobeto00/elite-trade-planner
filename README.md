# Elite Trade Planner — Union Cosmos

Aplicación web **local** para Elite Dangerous que muestra el estado del comandante (ubicación, nave, rango de salto) y planifica rutas comerciales entre sistemas/estaciones controlados por la facción menor **Union Cosmos** con **mercado de mercancías**, mostrando costo, beneficio, saltos, **peligro** y **frescura del mercado**.

- **Estado:** Fases 0–5 implementadas: backend local con SQLite, seguridad, ingesta EDMC, estado del comandante, lector de journals, plugin `EliteTradeBridge`, sincronización UC desde Spansh con mercados, API de estaciones/mercados, planificador local de `loops` con jobs asíncronos y frontend MVP (Panel, Estaciones UC, Planificador y Ajustes) (2026-12-25). **Anexo Guía de Ingeniería E0–E7 completado:** módulo separado local (`engineering/`) y despliegue nube Railway + Supabase con Auth magic link, RLS y agente `engineering-sync`; ver [docs/ingenieria/README.md](docs/ingenieria/README.md) (2026-12-29)
- **Fecha:** 2026-12-25 (actualizado 2026-12-29 con el cierre E7 del anexo de Ingeniería)
- **Objetivo del MVP:** estado vía EDMC/journals + estaciones UC con mercado + frescura como ítem + planificador de `loops` con extremos estación/sistema, usable desde el navegador local en `http://127.0.0.1:8787`
- **Entorno objetivo:** Windows, `127.0.0.1:8787`, Python 3.13+, Node 24+, EDMC

---

## Documentación

| Documento | Contenido |
|---|---|
| [INVESTIGACION.md](INVESTIGACION.md) | Investigación de fuentes, APIs, estado del comandante, estadísticas de Union Cosmos, rate limits y hallazgos |
| [knowledge.md](knowledge.md) | Problemas encontrados y soluciones (Spansh, Inara, EDMC, frescura, paginación, seguridad...) |
| [docs/REQUISITOS.md](docs/REQUISITOS.md) | Alcance, requisitos funcionales/no funcionales, reglas de negocio, criterios de aceptación |
| [docs/ARQUITECTURA.md](docs/ARQUITECTURA.md) | Componentes, stack, puente EDMC, flujos, planificador, testing y configuración |
| [docs/MODELO_DATOS.md](docs/MODELO_DATOS.md) | Esquema SQLite (`migrations/001_init.sql`), vistas, políticas de actualización y retención |
| [docs/API.md](docs/API.md) | Contrato REST interno, ingesta EDMC, frescura, peligro, estaciones y rutas |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Fases 0–6 con entregables y criterios de salida; backlog post-MVP |
| [docs/OPERACIONES.md](docs/OPERACIONES.md) | Instalación local, plugin EDMC, backups, diagnóstico y seguridad operativa |
| [docs/DECISIONES.md](docs/DECISIONES.md) | Registro de decisiones (ADR) y valores por defecto |
| [docs/HERRAMIENTAS.md](docs/HERRAMIENTAS.md) | Spansh web/plugins, plugins EDMC y apps existentes: qué se puede reutilizar y qué no |
| [docs/BRECHAS.md](docs/BRECHAS.md) | Análisis de “qué más no puede faltar” y prioridades para el MVP |
| [docs/ingenieria/README.md](docs/ingenieria/README.md) | **Anexo — Guía de Ingeniería:** módulo separado que importa builds de EDSY y calcula materiales, ingenieros y cadenas de desbloqueo en vivo. Incluye [requisitos](docs/ingenieria/REQUISITOS.md), [arquitectura](docs/ingenieria/ARQUITECTURA.md), [modelo de datos](docs/ingenieria/MODELO_DATOS.md), [API](docs/ingenieria/API.md), [fuentes](docs/ingenieria/FUENTES_DATOS.md), [roadmap](docs/ingenieria/ROADMAP.md) y [operaciones](docs/ingenieria/OPERACIONES.md) |
| [docs/INGENIERIA_KRATI.md](docs/INGENIERIA_KRATI.md) | Informe de referencia de ingeniería de la Krait Mk II `TA-27K` (caso dorado del anexo) |

---

## Resumen de decisiones

- **Fuente principal:** Spansh para sistemas/estaciones UC y mercados. Censo de investigación 2026-12-24: **521 sistemas** UC, **1738 estaciones** UC (1529 con flag `has_market=true`; **1399 con datos de mercado** reales y 267 168 cotas; 162 con flag sin datos; 27 en 15 sistemas no UC). Sincronización real verificada 2026-12-25: **522 sistemas** UC, **1738 estaciones**, **1399 con datos**, **266 940 cotas** y **19 sistemas no UC extra** (los sistemas con estaciones UC no controladas por UC). `stations/search` **ya incluye el mercado**, así que una sola pasada paginada sincroniza todo. El planificador de rutas es **local** sobre mercados cacheados (los endpoints `/trade/*` de Spansh no filtran por facción; ver [BRECHAS](docs/BRECHAS.md)).
- **Estado en vivo:** EDMC desde el primer día mediante plugin puente local (`EliteTradeBridge`) + journals locales como respaldo.
- **Inara:** fuera del MVP; su API no da mercados/facciones y la key actual está ligada a `E:D Market Connector`.
- **Spansh web/plugins:** sin sistema de plugins oficial; los plugins EDMC existentes son de navegación; ver [HERRAMIENTAS](docs/HERRAMIENTAS.md).
- **Filtros de estación/ruta:** planetary, portaaviones de jugador y acceso restringido, permiso de sistema, mercancías prohibidas, pad, distancia de llegada, supply/demand mínimos (defaults conservadores en [DECISIONES](docs/DECISIONES.md)).
- **Economía:** toneladas limitadas por bodega/supply/demand; capital inicial pico; lista de compra/venta por tramo; advertencias si faltan datos.
- **Extremos de ruta:** estación o sistema, en las **4 combinaciones** (estación→estación, estación→sistema, sistema→estación, sistema→sistema). Un sistema se resuelve a estaciones UC con mercado y se devuelve la estación concreta.
- **Planificador:** **local** sobre mercados cacheados bajo demanda (Spansh solo aporta datos); `loops` es el modo MVP, 2–5 paradas (default 2), top 5, búsqueda acotada; validación final obligatoria de que todas las paradas sean UC con mercado.
- **Modos:** `loops`, `route` y `enroute`; el **MVP implementa `loops`** (los otros responden `501`).
- **Frescura del mercado:** ítem obligatorio en estaciones, tramos y rutas con fecha, edad, estado (`status` API `fresh/recent/old/stale/unknown`; etiquetas `fresco/reciente/antiguo/obsoleto/desconocido`), fuente y label en español. Filtro por defecto: **≤30 días**; la ruta muestra la **peor** frescura. 788 de 1399 estaciones con datos superan 180 días; solo 172 tienen ≤30 días.
- **Radio:** `search_radius_ly` (defecto **100 ly**) es un filtro geográfico euclídeo de candidatos; **no** es un salto. `max_hop_distance_ly` (defecto rango de salto actual, 53.51 ly) valida cada tramo.
- **Peligrosidad:** índice explicable 0–100 (seguridad del sistema + `controlling_minor_faction_state`); seguridad ausente → score `null`/Desconocido; ruta = máximo; etiquetas Bajo/Medio/Alto/Crítico/Desconocido.
- **Stack:** FastAPI + SQLite (backend), React + TypeScript + Vite (frontend), plugin Python para EDMC; datos en `%LOCALAPPDATA%\EliteTradePlanner\`.
- **Despliegue:** MVP **local-first** en `127.0.0.1:8787`; Railway con volumen queda como migración híbrida futura opcional (ADR D-019), no como opción principal.

## Estado actual conocido del comandante

- Comandante `TAJAPERRO`, escuadrón Union Cosmos (1253 miembros).
- Nave **Mandalay**, rango de salto **53.514061 ly**, bodega **8 t** (carga 0), créditos **9 603 626**, sistema **Rajito** (Union Cosmos, seguridad High), estación **Baird Plant**. Último evento de journal: `2026-12-25T05:33:44Z`; recibido `2026-12-25T12:08:38Z`; etiqueta **"Última sesión conocida"** (estado de referencia, cambia al jugar o abrir EDMC).

## Seguridad

- `INARA API.txt` contiene un secreto local: **no** debe versionarse, imprimirse en logs ni incluirse en respuestas o documentación.
- El backend escucha solo en `127.0.0.1`; la ingesta EDMC usa token local (`bridge.json`).
- `.gitignore` excluye `INARA API.txt`, `bridge.json`, logs, bases de datos, `frontend/dist`, `node_modules` y `.venv`; comprobar `git status` antes de cada commit.

## Arranque rápido (Fases 0–5)

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\pip install -e .\backend[dev]
cd frontend; npm install; npm run build; cd ..
.\scripts\run.ps1   # http://127.0.0.1:8787

# En otra terminal, tras el primer arranque del backend (crea bridge.json):
.\scripts\install_plugin.ps1   # copia el plugin a EDMC; reiniciar EDMC
```

- Desarrollo con recarga: `scripts\dev.ps1` (backend 8787 + Vite 5173).
- Al primer arranque se crean `config.json`, `bridge.json` (secreto local) y `data/`/`logs/` en `%LOCALAPPDATA%\EliteTradePlanner\`.
- El backend lee los journals locales como respaldo (backfill de los últimos 10 al arrancar y luego cada 2 s) y el plugin EDMC envía estado en vivo con outbox persistente.
- Frontend (React + TypeScript + Vite, sin librerías extra): pestañas **Panel** (estado del comandante, salud, resumen UC), **Estaciones UC** (filtros, tabla con frescura/peligro, detalle con mercado y refresco, usar como origen/destino), **Planificador** (`loops` con extremos estación/sistema, filtros, bodega/créditos/rango reales o simulación, progreso del job, cancelación, resultados con compras/ventas por tramo, frescura, peligro, exportar CSV/JSON) y **Ajustes** (valores por defecto, intervalo Spansh/TTL/polling, sincronización, simulación del comandante y diagnóstico). `route`/`enroute` se muestran como próximamente.
- Endpoints: `GET /api/health`, `GET /api/commander/state`, `GET/PUT /api/settings`, `GET /api/diagnostics`, `PUT/DELETE /api/commander/state/simulation`, `POST /api/ingest/edmc` (requiere `X-Bridge-Token`), `POST /api/sync/spansh`, `GET /api/sync/status`, `GET /api/stations`, `GET /api/stations/{market_id}`, `GET /api/stations/{market_id}/market`, `POST /api/stations/{market_id}/refresh`, `POST /api/routes/loops` (202 + `job_id`), `GET /api/routes/jobs/{job_id}`, `POST /api/routes/jobs/{job_id}/cancel`; `POST /api/routes/route` y `/enroute` responden `501` en el MVP. Ninguna respuesta devuelve el token.
- Sincronización UC inicial (≈1–2 min, ≤1 req/s): `POST /api/sync/spansh` con `{"kind":"all"}`; el progreso se consulta en `GET /api/sync/status`.
- Planificador de loops: crear job con `POST /api/routes/loops` (p. ej. `{"origin":{"type":"system","system_id64":3382588642010},"loop_size":2,"top":5}`) y consultar `GET /api/routes/jobs/{job_id}` hasta `status=done`; `cargo_capacity`, `credits` y `max_hop_distance_ly` omitidos usan el estado del comandante (`simulation=true` usa `simulation_overrides`). Si no hay resultados, la respuesta incluye `reasons` y `suggestions`.
- Tests y comprobaciones: backend sin red `cd backend; ..\.venv\Scripts\python -m pytest -q` (117 tests) y `..\.venv\Scripts\python -m ruff check . ..\edmc_plugin`; frontend `cd frontend; npm run lint; npm run build`.

## Próximo paso

- **MVP:** Fase 6 (endurecimiento y release local: tests de integración con fixtures Spansh/EDMC, pruebas de outbox/replay y seguridad, scripts y checklist de aceptación del MVP). Antes de continuar, revisar [docs/BRECHAS.md](docs/BRECHAS.md) y [docs/DECISIONES.md](docs/DECISIONES.md).
- **Anexo Guía de Ingeniería:** E0–E7 completados (2026-12-29) según [docs/ingenieria/ROADMAP.md](docs/ingenieria/ROADMAP.md); siguiente E8 (backlog). Incluye prototipo local sin auth y nube Railway + Supabase (`https://engineering-api-production-fa725732.up.railway.app`).
