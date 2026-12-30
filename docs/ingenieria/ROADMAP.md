# Roadmap — Guía de Ingeniería (anexo)

- **Versión:** 0.16 (2026-12-30)
- **Estado:** E0 aprobada, E1–E7, E8 (incluida E8.6 de ingeniería a pie) y E9 (seguridad, rate-limiting, eficiencia, eficacia y caché) completados
- **Relacionados:** [README](README.md), [Requisitos](REQUISITOS.md), [Arquitectura](ARQUITECTURA.md), [Modelo de datos](MODELO_DATOS.md), [API](API.md), [Operaciones](OPERACIONES.md), [Roadmap del MVP](../ROADMAP.md)

---

## Resumen de fases

| Fase | Nombre | Estado | Salida principal |
|---|---|---|---|
| E0 | Documentación del módulo | Aprobada 2026-12-29 | Esta documentación revisada |
| E1 | Fundaciones locales del módulo | Completado 2026-12-29 | `engineering/` con FastAPI :8788, SQLite/migraciones, health, esqueleto frontend |
| E2 | Catálogo y seed | Completado 2026-12-29 | Snapshot EDEngineer + curaduría de ingenieros/módulos/alias + carga y tests |
| E3 | Importación de builds (EDSY/SLEF/Loadout) | Completado 2026-12-29 | Decodificador, normalizador, persistencia y endpoints de builds |
| E4 | Motor de plan de ingeniería | Completado 2026-12-29 | Motor de materiales, ingenieros, desbloqueos y `GET /api/builds/{id}/plan`; 7 tests nuevos (30 en total) |
| E5 | Estado del comandante + UI local | Completado 2026-12-29 | Lector de journals/upload, endpoints de comandante y ajustes, UI import/plan/comandante/ajustes; 6 tests nuevos (36 en total) |
| E6 | Endurecimiento del prototipo local | Completado 2026-12-29 | Límites, validación estricta, last_error en diagnósticos, logs redactados, fixture anonimizada, pruebas de retención/rendimiento y checklist §7; 5 tests nuevos (41 en total) |
| E7 | Nube: Railway + Supabase | Completado 2026-12-29 | Postgres/RLS, Auth magic link, Railway + Dockerfile, agente `engineering-sync`; 12 tests nuevos (53 en total) |
| E8 | Mejoras post-prototype | Completado 2026-12-30 | Descuento por `Loadout` (E8.1), rangos (E8.2), orígenes (E8.3), perfil CAPI/EDMC (E8.4), comparación de builds (E8.5), ingeniería a pie Odyssey (E8.6), exportación CSV/JSON (E8.7) y alerta de inventario completo (E8.8) |
| E9 | Seguridad, rate-limiting, eficiencia, eficacia y caché | Completado 2026-12-30 | Rate-limiting por cliente y bucket, cabeceras de tiempo, gzip, índices SQL 002 y ETag/caché en catálogo; 5 tests nuevos (77 en total) |

---

## Estado de traspaso (handoff) — 2026-12-30

**Última fase cerrada:** E9 (seguridad, rate-limiting, eficiencia, eficacia y caché) y E8.6 (ingeniería a pie Odyssey), 2026-12-30. **Siguiente trabajo:** sin fases abiertas; verificar despliegue de E8.4/E8.6/E9 en Railway.

- **Código E9 implementado:**
  - `engineering/app/security.py`: rate-limiting por ventana deslizante de 60 s por cliente (`X-Forwarded-For` o IP) y bucket (`api` 120/min; `heavy` 20/min para importar builds, refrescar comandante/catálogo y auth). Responde `429 RATE_LIMITED` con `Retry-After`; se reinicia al arrancar y se puede desactivar con `ETP_RATE_LIMIT_ENABLED=0` o ajustar con `ETP_RATE_LIMIT_PER_MINUTE` / `ETP_RATE_LIMIT_HEAVY_PER_MINUTE`. Añade `X-Response-Time-Ms` a las respuestas.
  - `engineering/app/main.py`: `GZipMiddleware` (respuestas ≥ 1 KB) dentro de `SecurityMiddleware`; mapeo HTTP 429.
  - `engineering/migrations/002_e9_indexes.sql` y `migrations_postgres/002_e9_indexes.sql`: índices para pares blueprint/experimental‑ingeniero, requisitos/referidos, materiales por tipo, builds/plan y tablas de snapshot.
  - `engineering/app/api/catalog.py`: `GET /api/materials` y `GET /api/engineers` devuelven `ETag` y `Cache-Control: private, max-age=60`, con `304` si `If-None-Match` coincide; el resto de `/api/*` sigue `no-store` y `/assets/*` inmutable.
  - `engineering/app/catalog_loader.py`: al arrancar se compara `catalog_sha256` con el seed empaquetado y se recarga el catálogo si cambió, para que la nube aplique seeds nuevos sin borrar datos.
  - `engineering/tests/test_e9.py`: 5 tests nuevos (límite general y pesado, desactivación, ETag/304/gzip/cabeceras, índices y recarga por cambio de seed). Suite completa **77 tests**.
- **Verificación E9:** `.venv/Scripts/python -m pytest tests -q` → **77 tests verdes**; `ruff check app tests` limpio. Sin cambios de contrato rompedores ni de frontend; la UI consume los mismos endpoints.
- **Código E8.6 implementado:**
  - `engineering/app/catalog_loader.py`: carga `OdysseyIngredient` como materiales existentes (`Group=Data` → `encoded`; resto → `manufactured`, sin migración de esquema), tolera el `FormattedName` duplicado `virologydata` y da origen genérico a los 6 consumibles sin `OriginDetails`. Las 34 filas `Suit`/`Weapon` con `Grade=None` se cargan como blueprints `domain='on_foot'`, grado 1; se siguen excluyendo las filas `@Merchant`, `Unlock`, `Guardian` y `Human`.
  - `engineering/data/`: 200 alias Odyssey en `material_aliases.json`, 9 ingenieros a pie en `engineers.json` (`needs_review=true`, sin sistema/estación verificados) y dos mappings `suit`/`weapon` en `modules.json`. Total: 339 materiales (28/147/164), 194 blueprints (160 nave + 34 a pie), 820 grados, 34 ingenieros, 63 requisitos, 937 mappings, 177 materiales usados.
  - `engineering/app/services/engineer_choice.py` y `planner.py`: la elegibilidad filtra por el `domain` del blueprint, de modo que las builds a pie eligen solo entre los 9 ingenieros a pie y las de nave entre los 25 de nave. Las builds normalizadas a pie usan `item_symbol` `suit`/`weapon` y se planifican con el motor existente (sin descuento por `Loadout` de nave).
  - `engineering/tests/test_e8_on_foot.py`: 2 tests nuevos (catálogo a pie y plan de traje/arma con ingenieros y materiales Odyssey); conteos y `engineer_id` de ingenieros a pie actualizados en el resto de tests.
- **Verificación E8.6:** incluida en la suite de **77 tests verdes** y `ruff` limpio; sin cambios de frontend.
- **Código E8.4 implementado:**
  - `engineering/app/sources/capi.py`: convierte un perfil CAPI de Frontier o un `cmdr_data` de EDMC (JSON, con o sin envoltorio `data`/`profile`) en un evento `Loadout` de journal: nave, identificador, nombre, módulos y su ingeniería (`recipeName`, `recipeLevel`, `engineerName`/`engineerId` y `specialModifications`). Valida que haya nave y módulos; no usa tokens OAuth ni llamadas a red.
  - `engineering/app/scripts/sync_agent.py`: nueva opción `--capi-profile <ruta>` (o `-` para stdin; env `ETP_CAPI_PROFILE`) que sustituye el `Loadout` de los journals por el del perfil CAPI y conserva los materiales e ingenieros leídos de los journals locales. El payload enviado a `POST /api/sync/commander` no cambia de formato; el backend sigue sin leer archivos locales.
  - `engineering/tests/test_e8_capi.py`: 4 tests nuevos (conversión del loadout dorado y resolución con el parser de journals, nave desde `ships` y errores/experimental, combinación con journals y envío a `/api/commander/import`, y CLI con `--capi-profile`). Suite completa **70 tests**.
- **Verificación E8.4:** `.venv/Scripts/python -m pytest tests -q` → **70 tests verdes**; `ruff check app tests` limpio. No hay cambios de frontend ni de contrato API; el prototipo local y el plugin EDMC del MVP quedan intactos.
- **Código E8.3 implementado:**
  - Backend: `materials.origin_notes` (de `OriginDetails` de EDEngineer) se expone en `GET /api/materials` y en los totales de `materials.totals`, `unlock_materials.totals` y `rank_upgrades.totals` del plan. Sin llamadas de red ni datos en vivo.
  - Frontend (`engineering/frontend/src/App.tsx` y `App.css`): columnas «Origen y enlaces» en las tablas de materiales de ingeniería, desbloqueo y subida de rangos, con los orígenes de EDEngineer traducidos al español y enlaces externos «Farmear» (búsqueda web del material) y «Traders» (estaciones de Inara). La exportación CSV/JSON incluye el campo `origen`.
  - Decisión sobre rutas del MVP: las rutas de comercio del MVP usan precios de mercado cacheados y no aportan datos de materiales de ingeniería; el módulo sigue aislado y solo añade enlaces externos. No integra `INARA API` ni credenciales.
  - `engineering/tests/test_e8.py`: 1 test nuevo de orígenes en catálogo y plan; `test_catalog.py`, `test_plan.py` y `test_e8.py` actualizados con `origin_notes`. Suite completa **66 tests**.
- **Verificación E8.3:** `.venv/Scripts/python -m pytest tests -q` → **66 tests verdes**; `ruff check app tests` limpio; `npm run lint` (0 errores/0 avisos) y `npm run build` OK. Chrome headless local (`:8796` aislado con la build dorada): tabla de 41 materiales con orígenes en español (p. ej. Arsenic: «Prospección en superficie · Minería · Recompensa de misión») y enlaces «Farmear»/«Traders»; CSV con cabecera `origen` y 48 filas; JSON con 48 items y campo `origen`; sin errores de consola.
- **Código E8.5 implementado:**
  - `engineering/frontend/src/App.tsx`: selector «Comparar con» en el Plan; carga el plan de la segunda build con los mismos `include_colonia`/`use_loadout` y muestra la comparación: materiales combinados (cantidades de A y B sumadas y descontadas una sola vez del inventario), compartidos/solo A/solo B, faltantes combinados, e ingenieros únicos con build(s), estado y rango. Avisa si las builds usan snapshots distintos.
  - `engineering/frontend/src/App.css`: estilos `.compare-box`.
  - Sin cambios de API ni de backend: usa los endpoints de plan existentes y el soporte de múltiples builds ya presente. La suite sigue en **65 tests**.
- **Verificación E8.5:** `npm run lint` (0 errores/0 avisos) y `npm run build` OK; Chrome headless local (`:8795` aislado con la build dorada «Dorada A» y una segunda build «Segunda B»): la comparación muestra 41 materiales combinados, 34 tipos faltantes, 25 compartidos, 0 solo A, 16 solo B, 9 ingenieros combinados, 4 compartidos y 2 desbloqueados; las cifras coinciden con la API y no hay errores de consola.
- **Código E8.7–E8.8 implementado:**
  - `engineering/frontend/src/App.tsx`: botones «Exportar CSV» y «Exportar JSON» en el Plan; exportan los materiales de ingeniería, desbloqueo y subida de rangos (columnas `seccion, clave, nombre, tipo, grupo, origen, necesario, tengo, falta, cubierto, ingenieros` (añadida `origen` en E8.3); JSON con `build_id`, `build_name`, `generated_at`, `snapshot_id` e `items`). Aviso de inventario cuando no falta ningún material de las tres secciones; si hay mercancías de desbloqueo manuales, indica cuántas revisar.
  - `engineering/frontend/src/App.css`: estilos de los botones de exportación y del aviso de inventario.
- **Verificación E8.7–E8.8:** `npm run lint` (0 errores/0 avisos) y `npm run build` OK; Chrome headless local (`:8794` aislado con la build dorada): CSV con cabecera y 48 filas, JSON con 48 `items`, y con inventario completo aparece el aviso «Materiales cubiertos. Revisa las 6 mercancía(s) de desbloqueo manualmente.». No hay cambios de backend; la suite sigue en **65 tests**.
- **Código E8.2 implementado:**
  - `engineering/app/services/rank_upgrade.py`: modelo `low_grade` (`rolls_at_rank`, `modifications_for_progress`, `modifications_to_finish_rank`) y `build_rank_upgrades`; calcula subidas pendientes `direct`/`referral`, `assumed_start_rank` cuando falta rango, pasos por rango, blueprint G1 más barato por ingeniero, materiales, totales con inventario, `by_kind`, `covered`, `warnings` y `assumption`/`summary`.
  - `engineering/app/services/planner.py`: añade `rank_upgrades` como objeto de primer nivel (después de `unlock_materials`), sin cambiar `assumptions` ni `summary`; sus avisos se suman a `warnings`.
  - `engineering/frontend/src/App.tsx`: sección «Materiales para subir rangos» en Plan (tarjetas por ingeniero con rango/progreso, motivo, blueprint G1, pasos y materiales; tabla por categoría y aviso de estimación).
  - `engineering/tests/test_e8.py`: 4 tests nuevos E8.2 (helpers del modelo, dorado con totales y Tod/The Dweller/Broo/Hera, reducción tras subir rangos y añadir inventario, expansión si baja el rango). Total de `test_e8.py`: 9 tests; suite completa **65 tests**.
- **Verificación E8.2:** `.venv/Scripts/python -m pytest tests -q` → **65 tests verdes** (61 previos + 4 nuevos); `ruff check app tests` limpio; frontend `npm run lint` (0 errores/0 avisos) y `npm run build` OK. La sección de UI de rangos no se verificó en navegador en esta sesión.
- **Documentación E8.2:** [API](API.md) 0.10 (ejemplo y reglas de `rank_upgrades`), [REQUISITOS](REQUISITOS.md) 0.3 (RF-GI-04/05/07, RN-GI-07 y criterio 10), [ARQUITECTURA](ARQUITECTURA.md) 0.8 (árbol, flujo y frontend), [README](README.md) 0.11, [ROADMAP](ROADMAP.md) 0.11 y [OPERACIONES](OPERACIONES.md) 0.10.
- **Código E8.1 implementado:**
  - `engineering/app/services/loadout_discount.py`: `LoadoutContext`, `ModuleDiscount`, `load_loadout_context` y `module_discount`; empareja nave activa/build por tipo normalizado y/o identificador, módulos por slot/artículo y blueprint; expone `current_grade`, `experimental_already_applied` y `satisfied`.
  - `engineering/app/services/recipes.py`: `blueprint_recipe` y `module_materials` aceptan `current_grade` y `apply_experimental`; las recetas empiezan en `current_grade+1` y no vuelven a cobrar un experimental ya aplicado.
  - `engineering/app/services/planner.py` y `engineering/app/api/plan.py`: query `use_loadout` (default `false`), assumptions `use_loadout`/`loadout_status`/`loadout_at`, nuevos campos por módulo, avisos de `missing`/`ship_mismatch` y omisión de ingeniero/desbloqueos para módulos `satisfied`.
  - `engineering/frontend/src/App.tsx`: checkbox «Descontar grados ya aplicados en la nave activa», query `use_loadout`, estado del `Loadout` en el resumen y badges/textos de módulo cumplido, grado actual y experimental ya aplicado.
  - `engineering/tests/test_e8.py`: 5 tests (plan base intacto, descuento completo, grado parcial y discrepancias de blueprint/experimental, `Loadout` ausente, nave distinta). `test_plan.py` actualizado con el contrato dorado por defecto.
- **Verificación E8.1:** `.venv/Scripts/python -m pytest tests -q` → **60 tests verdes**; `ruff check app tests` limpio; frontend `npm run lint` (0 errores/0 avisos) y `npm run build` OK. Verificación UI en `:8793` aislado con el journal fixture y la build dorada: checkbox desmarcado → `Loadout no usado` y plan base 4/9 directos/totales, 33 faltantes; marcado → `Loadout aplicado`, 9 módulos `satisfied`, 0 ingenieros y 0 materiales, sin errores de consola.
- **Hotfix de caché UI (2026-12-30):** entrada HTML con `Cache-Control: no-cache`, `/assets/*` immutable y `/api/*` `no-store`; suite **61 tests verdes**. Corrige que tras desplegar el navegador reutilizara la UI anterior (checkbox E8.1 ausente hasta refresco forzado).
- **Pendiente E8:** punto 6 (ingeniería a pie). E7 sin cambios pendientes.

---

## Estado de traspaso (handoff) — 2026-12-29 (E7)

**Última fase cerrada:** E7. **Siguiente fase:** E8 (backlog, sin iniciar).

- **Código E7 implementado:**
  - `engineering/app/db.py` y `engineering/migrations_postgres/001_init.sql`: adaptador `psycopg` para Postgres con `SET ROLE authenticated` + `request.jwt.claims` por conexión; tablas de usuario con `user_id uuid DEFAULT auth.uid()` y RLS (`USING`/`WITH CHECK`); catálogo compartido solo lectura autenticada; seed cargado con `executemany`.
  - `engineering/app/auth.py` y `engineering/app/api/auth.py`: `GET /api/auth/config` (modo local/nube y claves públicas de Supabase), `GET /api/me`; `require_user` asíncrono valida el JWT contra `GET /auth/v1/user` con la `SUPABASE_ANON_KEY` y fija el contexto RLS del usuario; `verify_sync_token` valida `SYNC_TOKEN` y resuelve `SYNC_USER_ID`.
  - `engineering/app/api/sync.py`: `POST /api/sync/commander` (bearer de sync, límite 2 MB, `source=api`, snapshot bajo RLS); agente local `app/scripts/sync_agent.py` y entry point `engineering-sync` (lee journals y envía el payload al backend).
  - Restricciones nube: `POST /api/commander/refresh`, `PUT /api/settings` con `journal_dir` y `POST /api/catalog/refresh` responden `400 LOCAL_ONLY`/`LOCAL_SETTING_ONLY`; health/diagnostics ocultan rutas locales; CORS con `ALLOWED_ORIGINS` y cabecera `Authorization`; CSP `connect-src` incluye la URL de Supabase; el middleware omite loopback/Host en nube.
  - Frontend (`engineering/frontend/src/App.tsx` y `App.css`): login por enlace mágico con REST de Supabase (`/auth/v1/otp`), tokens desde el hash al `localStorage`, cabecera `Authorization`, renovación/cierre de sesión, pantalla de login y ocultación de controles locales (releer journals, carpeta de journals, puerto local) en modo nube.
  - `engineering/Dockerfile` y `.dockerignore`: build multi-stage Node 24 + Python 3.13, frontend compilado estático, `uvicorn` en `0.0.0.0:$PORT`.
  - `engineering/tests/test_e7.py`: 12 tests offline de auth, validación de token, restricciones, CSP, round-trip de payload de journals, agente y definiciones RLS del SQL.
- **Verificación E7:** `.venv/Scripts/python -m pytest tests -q` → **53 tests verdes** (41 previos + 12 nuevos); `ruff check app tests` limpio; frontend `npm run lint` (0 errores/0 avisos) y `npm run build` OK. Verificado en modo nube local contra Supabase (migración, seed 139/160/786/154/25, login, builds, plan, sync, restricciones) y desplegado en Railway: `https://engineering-api-production-fa725732.up.railway.app` (servicio `engineering-api`, proyecto `elite-engineering`), `/api/health` OK, CSP/CORS correctos, login por enlace mágico real verificado en Chrome headless, UI autenticada con snapshot y controles locales ocultos, agente `engineering-sync` real contra Railway. RLS comprobada con un segundo usuario temporal (creado y eliminado): aislamiento de builds/snapshots/settings y rechazo de escritura cruzada; datos de prueba del usuario principal limpiados al cerrar la verificación.
- **Operación E7:** Supabase `elite-engineering` (`fdjdtdakuatbjbudqyjv`, `us-west-1`) con `migrations_postgres/001_init.sql` aplicada, catálogo cargado, Auth por enlace mágico con registro público deshabilitado y redirect configurado a Railway; variables de Railway cargadas (secretos solo en Railway y en el directorio temporal local fuera de git). Runbook y checklist en [OPERACIONES §9](OPERACIONES.md#9-runbook-nube--railway--supabase-e7).
- **Pendiente E8:** descuento por grado actual, farmeo, EDMC, multi-build y mejoras del backlog; sin cambios pendientes de E7.

- **Código E6 implementado (en main):**
  - `engineering/app/security.py`: límite global de cuerpo de 8 MB (`413 PAYLOAD_TOO_LARGE`) con lectura limitada y replay del cuerpo para métodos con cuerpo; mantiene loopback, Host confiable, cabeceras y logs sin datos sensibles.
  - `engineering/app/api/commander.py`: límite de 2 MB para `POST /api/commander/import` (`413 PAYLOAD_TOO_LARGE` con `max_bytes`), registro/limpieza del último error del lector de journals (`record_journals_error`/`clear_journals_error`).
  - `engineering/app/services/commander.py`: helpers de `journals_last_error` en `meta` (`code`, `message`, `at`).
  - `engineering/app/api/health.py`: `GET /api/diagnostics` devuelve el último error real del lector de journals (o `null` tras un refresh correcto).
  - `engineering/frontend/src/App.tsx`: avisos con `role="status"`, errores con `role="alert"`.
  - `engineering/tests/fixtures/`: fixture de journals anonimizada de la build dorada (sin CMDR/FID/rutas/tokens) y su README.
  - `engineering/tests/test_e6.py`: 5 tests (retención 20/cascada/`plan_runs.snapshot_id=NULL`, límites 2 MB/8 MB y validación estricta, `last_error` y logs redactados, fixture solo lectura y dorada, rendimiento <2 s import / <500 ms plan).
- **Verificación E6:** `.venv/Scripts/python -m pytest tests -q` → **41 tests verdes**; `.venv/Scripts/python -m ruff check .` limpio; frontend `npm run lint` (0 errores/0 avisos) y `npm run build` correcto. Verificación manual desde cero en este equipo con `ETP_ENGINEERING_HOME`/`ETP_ENGINEERING_PORT` temporales: health/catálogo, settings, refresh de journals, build, plan, límites, diagnóstico y UI. En este equipo: import ~19 ms y plan ~5–13 ms con el catálogo completo.
- **Decisiones E6 para E7:**
  - El límite por payload de importación se mantiene en 2 MB (`commanders` responde `413`, builds conserva `422` para no romper el contrato E3); el middleware corta cuerpos >8 MB antes de parsear con `413`.
  - `journals.last_error` se guarda en `meta` (`journals_last_error`) y solo se actualiza/limpia en `POST /api/commander/refresh`; no guarda rutas ni datos del journal.
  - La fixture de journals es la fuente de verdad del flujo dorado en E6; las pruebas E1–E5 no usan red ni datos personales.
- **Código E5 implementado (en main):**
  - `engineering/app/sources/journals.py`: lector solo lectura de `Journal*.log` (JSON Lines tolerante a líneas inválidas) para `Materials`, `EngineerProgress` y `Loadout`; último `Materials`/`Loadout` por timestamp; acumulación de `EngineerProgress` por `EngineerID` y timestamp (lista o entrada individual; `Unlocked/Known/Invited/Acquainted/Barred`; `Rank` sin `Progress` = `unlocked` si no había estado o conserva `unlocked`); materiales desconocidos tolerados; parseo de importación para objeto con `materials`/`engineer_progress`/`loadout`, `{"events":[...]}`, lista o evento único; errores tipificados `JOURNAL_DIR_NOT_FOUND`, `JOURNAL_DIR_NOT_READABLE`, `NO_JOURNAL_DATA`, `INVALID_EVENT`, `EMPTY_SNAPSHOT`.
  - `engineering/app/services/commander.py`: persistencia de snapshots en `commander_snapshots`/`commander_materials`/`commander_engineers`/`commander_loadout_modules`, resolución de `engineer_id` por `EngineerID`/nombre (a pie o sin ficha = `null`, `in_catalog=false`), retención de los últimos 20 snapshots (cascada en hijos, `plan_runs.snapshot_id` queda `NULL`) y payloads de estado/inventario.
  - `engineering/app/api/commander.py`: `GET /api/commander/state` (`{"snapshot": null}` sin datos), `POST /api/commander/refresh` (body opcional `{"journal_dir": ...}` solo para esa llamada; `201` con `refreshed: true`), `POST /api/commander/import` (`201`, `source=upload`) y `GET /api/commander/materials` (`404 NO_SNAPSHOT`).
  - `engineering/app/api/settings.py`: `GET/PUT /api/settings` con precedencia `settings > config.json > defaults`, validación de `journal_dir` (`400 JOURNAL_DIR_NOT_FOUND`/`JOURNAL_DIR_NOT_READABLE`), `port` de solo lectura y `extra=forbid`.
  - Frontend (`engineering/frontend/src/App.tsx` y `App.css`): pestañas Importar/Builds (EDSY/SLEF/journal/normalizado, listar, abrir plan, renombrar, borrar), Plan (resumen, módulos, ingenieros/pasos/cadenas, materiales, cubiertos, desbloqueo, avisos), Comandante (estado, nave activa, ingenieros, inventario, releer journals, importar JSON) y Catálogo/Ajustes (conteos, versión/fuentes, ruta de journals, incluir Colonia, puerto). El plan se recalcula al refrescar/importar el estado del comandante.
  - `engineering/tests/test_commander.py`: 6 tests (lector y acumulación de journals, refresh + materiales + settings, directorio ilegible, variantes/errores de import, validación de ajustes y flujo completo con journals dorados `TA-27K` → plan → inventario/rangos actualizados → plan recalculado).
- **Verificación al cerrar sesión:** desde `engineering/`, `.venv/Scripts/python -m pytest tests -q` → **36 tests verdes**; `.venv/Scripts/python -m ruff check .` limpio. Frontend: `npm run lint` (0 errores, 0 avisos) y `npm run build` correcto. Flujo UI verificado con Chrome headless + DevTools Protocol sobre un entorno temporal aislado y journals de prueba: carga vacía, ajustes, refresh (#1), importación de build, plan dorado (41/33/8), refresh actualizado (#2), recálculo (41/0/41), importación de snapshot (#3) y recálculo (41/41/0); 9 capturas revisadas, sin errores de consola ni respuestas HTTP >=400. Sin migraciones nuevas; esquema `001_init.sql` intacto; MVP sin cambios.
- **Decisiones E5 para E6:**
  - `active_ship` es `null` en `/api/commander/state` si el snapshot no trae datos de nave; los ingenieros se devuelven ordenados por `ed_id` ascendente.
  - `GET /api/commander/materials` ordena por `kind` semántico (`raw`, `manufactured`, `encoded`), `group`, `key`; materiales desconocidos conservan la categoría del journal y usan `display_name=key`.
  - La verificación UI encontró y corrigió dos fallos: el estado de la carpeta no se refrescaba tras guardar ajustes y el pie fijaba el puerto 8788; ahora muestra el estado real y el puerto de ajustes. También añade estado vacío cuando un snapshot no trae ingenieros y elimina los avisos de lint de efectos.
- **Código E4 implementado (commit 497edbb):**
  - `engineering/app/services/recipes.py`: tiradas por grado del modelo `rank5` (G1=1..G5=5), receta por grado, experimental una vez por módulo y agregación total/por módulo.
  - `engineering/app/services/engineer_choice.py`: elegibilidad por `max_grade` y `experimental_engineers`, respeto del ingeniero declarado solo si es elegible, preferencia determinista (desbloqueado, rango suficiente, mayor rango, burbuja antes que Colonia, orden alfabético) y alternativas con estado/rango/región (incluye Colonia como alternativa). Colonia excluida como principal por defecto; `include_colonia=true` la permite (también si está declarada). Experimental inválido o no ofrecido → advertencia, `experimental: null`, sin sumar ingredientes y `unmatched`.
  - `engineering/app/services/unlock.py`: índice de estados del snapshot (`unlocked` es el único desbloqueado; ausente = `unknown`), `referral_ready` con rango 3 + 33.34 %, `rank_required` por ingeniero = máximo grado directo (`null` si solo refiere), `rank_ok`, cadenas `unlock_chain`, requisitos `material_item` vs inventario y `commodity` como `manual_check`, pasos `referral`/curados/`engineer_rank`, y `unlock_order` topológico estable solo con ingenieros no desbloqueados.
  - `engineering/app/services/planner.py` y `engineering/app/api/plan.py`: cruce build + último snapshot, `have/missing/covered`, totales y `by_kind`, `unlock_materials`, `summary`, `warnings`, `unmatched`, `assumptions`; endpoint `GET /api/builds/{id}/plan` con `include_colonia` (default `false`), `roll_model` (`rank5`), `404 BUILD_NOT_FOUND` y `409 NO_COMMANDER_STATE`. No persiste `plan_runs` (el plan se recalcula bajo demanda).
  - `engineering/tests/test_plan.py`: snapshot dorado congelado insertado en `commander_snapshots`/`commander_materials`/`commander_engineers` (45 materiales, 4 ingenieros de nave desbloqueados + 6 a pie), plan dorado `TA-27K` completo, determinismo, 404/409, Colonia por defecto vs `include_colonia=true`, actualización de rango/inventario y `unmatched`/experimental inválido.
- **Verificación E4 (commit 497edbb):** desde `engineering/`, `.venv/Scripts/python -m pytest tests -q` → **30 tests verdes**; `.venv/Scripts/python -m ruff check .` limpio. Sin migraciones nuevas; esquema `001_init.sql` intacto.
- **Decisiones E4 para E5/E6:**
  - `roll_model` distinto de `rank5` responde `422 VALIDATION_ERROR` (query tipada `Literal["rank5"]`).
  - La tabla `plan_runs` queda sin uso en el prototipo: cada `GET plan` recalcula y no escribe; el chequeo de conflicto de catálogo sigue escaneando `plan_runs` si existiera alguna fila.
  - `engineers[].rank_ok` es `false` cuando `rank_required` es `null` (ingeniero solo referidor); su paso de subida se decide con `referral_ready` y el umbral de referido.
  - Motivos `unmatched` adicionales: `experimental_unavailable`, `experimental_module_mismatch`, `grade_exceeds_blueprint`; los motivos de importación (`unknown_module`, `unknown_blueprint`, `invalid_grade`, `unknown_experimental`) se trasladan al plan.
- **Código E3 implementado (working tree):**
  - `engineering/app/sources/edsy.py` y `sources/__init__.py`: `decode_edsy_url` (fragmento `#/I=`, `=`, `%3D`, base64url/estándar, gzip → `Loadout`/SLEF), `parse_slef`, `parse_journal_loadout`, `ParsedBuild`/`ParsedModule` y `BuildImportError` tipificado.
  - `engineering/app/services/importer.py` y `services/__init__.py`: parser auxiliar `normalized` (listas `hardpoints`/`utilities`/`core`/`optional`, prefijos de cantidad `2×`, módulos estructurados, alias abreviados/singular/plural), resolución de módulos/blueprint/experimental/ingeniero declarado, persistencia en `builds`/`build_modules` y lectura/listado/renombrado/borrado.
  - `engineering/app/api/builds.py`: `POST /api/builds/import`, `GET /api/builds`, `GET/PATCH/DELETE /api/builds/{id}`; errores `INVALID_URL` 400, `INVALID_PAYLOAD` 400, `UNSUPPORTED_FORMAT` 422, `EMPTY_BUILD` 422, `PAYLOAD_TOO_LARGE` 422 (límite 2 MB) y `BUILD_NOT_FOUND` 404.
  - Integración en `engineering/app/schemas.py` (`ImportBuildRequest`, `BuildRenameRequest`) y `engineering/app/main.py` (router de builds).
  - `engineering/tests/test_builds.py`: 7 tests offline con helpers que generan enlace EDSY compatible (gzip+base64url, también `%3D`), SLEF, journal `Loadout`, JSON normalizado y build dorada `TA-27K` (9 módulos, 9 ingenierizados); cubre CRUD, errores tipificados, desconocidos y persistencia.
- **Esquema:** no se añadió migración en E3; se usan las tablas `builds`/`build_modules` ya creadas en `engineering/migrations/001_init.sql`.
- **Comportamiento acordado relevante para E4/E5:**
  - Un módulo con ingeniería guarda `engineered=1`; `engineering` en la respuesta incluye `blueprint_id`/`blueprint_name`, `target_grade`, `experimental_id`/`experimental_name` y `declared_engineer_id`.
  - Grado ausente → `target_grade` por defecto 1; grado fuera de 1–5 → `target_grade=null` y `unmatched_reason` con `invalid_grade`.
  - Módulo/blueprint/experimental desconocidos no rompen la importación: se guardan con `warnings` y `unmatched` (`[{"slot","item_symbol","reason"}]`); ingeniero desconocido solo genera aviso y queda `declared_engineer_id=null`.
  - `builds.raw_import_json` guarda el payload original serializado; `builds.normalized_json` guarda módulos normalizados, `warnings` y `unmatched`; `source_ref` EDSY es `edsy:<sha256[:16]>`.
- **Caveat para E5/E6:** los tests E3/E4 son offline y generan el enlace EDSY con el mismo algoritmo; no se añadió un enlace EDSY real externo como fixture. Validar con un enlace real exportado de EDSY cuando se pruebe el flujo manual/endurecimiento.
- **Siguiente paso exacto (E7):** nube según diseño: Railway + Supabase (Postgres/RLS, Auth magic link, deploy del backend+frontend), `POST /api/sync/commander` con bearer token y agente local de sync, migraciones Postgres y pruebas de aislamiento por usuario. Antes de desplegar, revisar [OPERACIONES §9](OPERACIONES.md#9-runbook-futuro--railway--supabase-fase-e7) y [ARQUITECTURA](ARQUITECTURA.md).

---

## E0 — Documentación del módulo

**Estado:** documentación creada, revisada y aprobada por el comandante el 2026-12-29.

- Documentos: [README](README.md), [Requisitos](REQUISITOS.md), [Arquitectura](ARQUITECTURA.md), [Modelo de datos](MODELO_DATOS.md), [API](API.md), [Fuentes](FUENTES_DATOS.md), [Operaciones](OPERACIONES.md), este roadmap.
- Actualización de documentos raíz: `README.md`, `docs/DECISIONES.md` (D-024 a D-030), `docs/ROADMAP.md`, `docs/REQUISITOS.md`, `docs/ARQUITECTURA.md`, `docs/API.md`, `docs/MODELO_DATOS.md`, `docs/BRECHAS.md`, `docs/HERRAMIENTAS.md`, `knowledge.md` (K-044 a K-049).
- Revisión 2026-12-29: corregidas cifras y contrato (41/33/8, 45 materiales de inventario, 139 materiales de catálogo, 160 blueprints de nave, 154 experimentales, 786 grados, 25 ingenieros de nave), alias faltantes (`fsdtelemetry`, `disruptedwakeechoes`, `scanarchives`, `shieldfrequencydata`), alias contextuales de blueprint/experimental e IDs únicos, regla de rango/referido unificada en porcentaje, manejo de materiales/ingenieros desconocidos, y estructura del paquete `app`/ignorados de git.
- **Criterio de salida:** documentación revisada y aprobada antes de escribir código.

---

## E1 — Fundaciones locales del módulo

**Estado:** completado 2026-12-29. `engineering/` creado con venv propio (`engineering/.venv`), `app` + `migrations/001_init.sql`, `/api/health` y `/api/diagnostics`, seguridad loopback/Host, frontend React/TS/Vite compilado y 7 tests verdes; MVP intacto.

- Crear `engineering/` con `pyproject.toml` (paquete `app`, layout plano; Python ≥3.13, FastAPI, uvicorn, pydantic v2, pytest/ruff en dev).
- `migrations/001_init.sql` con el esquema de [Modelo de datos](MODELO_DATOS.md) (SQLite), incluido `experimental_aliases`, `domain`/`engineered`/`needs_review` y columnas de snapshot/commander; `schema_version` en `meta`.
- Runtime en `%LOCALAPPDATA%\EliteTradePlanner\engineering\`; `config.json` (valores iniciales), `logs/`; `engineering.db`; tabla `settings` con precedencia sobre defaults.
- `GET /api/health` y `GET /api/diagnostics`; bind `127.0.0.1:8788`; validación de `Host` loopback.
- Esqueleto de frontend React/TS/Vite servido por FastAPI (página vacía con estado del catálogo).
- Ajustar `.gitignore` (ya preparado: `/data/` anclado, `engineering/frontend/dist/` ignorado) y verificar que `engineering/data/` se versiona.
- Runner de tests y lint (`pytest`, `ruff`, `oxlint`, `tsc -b`), con comandos desde `engineering/` (ver [OPERACIONES §3](OPERACIONES.md#3-puesta-en-marcha-local-cuando-existan-e1e5)).

**Criterio de salida:** backend y frontend vacíos arrancan en local; `/api/health` responde; tests base verdes; no se modificó el MVP.

---

## E2 — Catálogo y seed

**Estado:** completado 2026-12-29. Seed versionado en `engineering/data/` (EDEngineer `2cadd66` + `LICENSE`/`NOTICE`/`VERSION.json` y JSON curados); `catalog_loader` valida y carga en SQLite al arrancar; endpoints de catálogo/materiales/ingenieros y refresco con conflicto `409`; script `refresh_catalog.py` con `--download`; 16 tests verdes, ruff limpio; sin tocar el MVP.

- Descargar EDEngineer `blueprints.json` y `entryData.json`; fijar snapshot con `VERSION.json` (fecha, commit/URL, SHA-256) y `LICENSE`/`NOTICE` (MIT). Leer `entryData.json` con `utf-8-sig`.
- Script `app/scripts/refresh_catalog.py` (descarga/regeneración) y carga del seed a SQLite (`catalog_loader`), con upsert por IDs estables y aborto si desaparece un ID referenciado.
- Transformaciones (solo naves; reglas en [FUENTES_DATOS §2.2](FUENTES_DATOS.md)): descartar filas con `@...` y `Type` en `{Suit, Weapon, Unlock, Guardian, Human}`; 786 grados → 160 blueprints, 154 experimentales, 25 ingenieros de nave, 139 materiales (28/64/47), 104 materiales usados, 550/510 pares de ingenieros; IDs `slug(module_type + " " + name)` únicos; `blueprint_engineers` con `max_grade`.
- Alias: 10 alias de materiales no identidad (incluidos `fsdtelemetry`, `disruptedwakeechoes`, `scanarchives`, `shieldfrequencydata`), alias identidad para el resto; `blueprint_aliases` y `experimental_aliases` con PK `(module_type, alias_key)` (los nombres del journal son genéricos por tipo de módulo).
- Curar `engineers.json`: los 25 ingenieros de nave de `blueprints.json` (burbuja y Colonia); fuentes, `verified_at`, `ed_id`/`journal_name` contrastados con journals; sin fichas a pie; `needs_review=1` si falta algún dato.
- `modules.json`: símbolos journal/EDSY → `module_type`; validar con builds reales.
- Tests de integridad del seed (materiales resueltos, referidos existentes, cobertura, conteos, IDs únicos, `material_item` vs `commodity`).
- Endpoints `GET /api/catalog/status`, `POST /api/catalog/refresh`, `GET /api/materials`, `GET /api/engineers`, `GET /api/engineers/{id}`.

**Criterio de salida:** catálogo cargado sin red con los conteos esperados; todos los tipos de blueprint usados en la build dorada resuelven; no hay recetas con materiales desconocidos; avisos de curación visibles.

---

## E3 — Importación de builds (EDSY/SLEF/Loadout)

**Estado:** completado 2026-12-29. `app/sources/edsy.py` decodifica enlaces EDSY (gzip + base64url, `%3D`, base64 estándar) y parsea SLEF/journal con tolerancia de claves; `app/services/importer.py` normaliza módulos, blueprint, grado, experimental e ingeniero declarado, persiste `builds`/`build_modules` y devuelve `warnings`/`unmatched`; endpoints `POST /api/builds/import` y CRUD `/api/builds*`. 7 tests nuevos (23 en total), ruff limpio; build dorada `TA-27K` importada como 9 módulos ingenierizados.

- `sources/edsy.py`: `decode_edsy_url` (gzip + base64url, tolerante a `%3D`/base64 estándar), `parse_slef` y `parse_journal_loadout`; validación de payload.
- **Ampliación 2026-12-30:** EDSY pasó a exportar `#/L=` (hash compacto, `HASH_VERSION=20`). Se añadió `decode_edsy_hash` con `data/edsy_hash.json` (IDs y nombres de `eddb.js`), decodificación de ingeniería, `normalize_edsy_export_build` para símbolos FDev y soporte de JSON exportado `{header, data}`/SLEF en `edsy_url`/`slef`. Build real `TA-27K` (27 módulos, 20 ingenierizados) importada con 1 aviso (blueprint MRP ausente en EDEngineer). 2 tests nuevos (55 en total).
- `services/importer.py`: normalización a `builds`/`build_modules`; mapeo de módulos, blueprints, grados, experimentales e ingeniero declarado; avisos y `unmatched`.
- `POST /api/builds/import`, `GET /api/builds`, `GET/PATCH/DELETE /api/builds/{id}`.
- Pruebas: build dorada `TA-27K` vía EDSY/SLEF/journal/normalizado, payloads inválidos, módulo/blueprint/experimental desconocidos y CRUD. El enlace EDSY de test se genera offline con gzip+base64url; queda pendiente un fixture con enlace real exportado de EDSY para validación manual/E6.
- Test de tolerancia: módulo desconocido no rompe la build.

**Criterio de salida:** importar la build de referencia crea una build normalizada con 9 módulos ingenierizados y sus grados/experimentales; errores claros para entradas inválidas; tests offline.

---

## E4 — Motor de plan de ingeniería

**Estado:** completado 2026-12-29. `services/recipes.py`, `services/engineer_choice.py`, `services/unlock.py`, `services/planner.py` y `GET /api/builds/{id}/plan` implementados; el plan dorado `TA-27K` reproduce los totales, `by_kind`, cadenas, `unlock_order`, rangos y materiales de desbloqueo; 7 tests nuevos (30 en total) y ruff limpio. `plan_runs` no se persiste: el plan se recalcula bajo demanda. Detalle de decisiones y verificación en el handoff superior y en `knowledge.md` (K-052).

- `services/recipes.py`: modelo de tiradas rango 5, ingredientes por grado, experimentales una vez, agregación total y por módulo.
- `services/engineer_choice.py`: elegibilidad por `max_grade`, preferencias y alternativas (Colonia excluida por defecto).
- `services/unlock.py`: estados, rango actual/requerido, referidos, cadena de desbloqueo, requisitos materiales vs mercancías, orden topológico.
- `services/planner.py`: cruce con snapshot (`have/missing/covered`), `unlock_materials`, `summary`, `warnings`, `unmatched`, `assumptions`.
- `GET /api/builds/{id}/plan` según [API](API.md).
- Reglas de rango/referido: `rank_required = target_grade` (mín. 1; por ingeniero, máximo de sus módulos; `null` si solo refiere); `rank_ok`; referidor listo si `unlocked` y (`rank > 3` o `rank == 3` y `rank_progress >= 33.34`); `unlock_order` solo no desbloqueados; pasos `referral`/`engineer_rank` automáticos.
- Test dorado `TA-27K`: 41 tipos necesarios / 33 faltantes / 8 cubiertos; by_kind raw 12/12 (110/104), manufactured 24/17 (250/175), encoded 5/4 (45/33); cadenas Liz→Hera→Broo, Tod→Selene→Didi, Dweller→Lei→Ram Tah; `engineers_total=9`, `engineers_required=4`, `engineers_locked=7`, `engineers_rank_insufficient=1`; `unlock_order` de 7; Ram Tah 50 `scandatabanks` (12→38); 6 mercancías; Tod rango 3/2 % y Dweller rango 2/77 % con paso de subida.
- Tests de determinismo y orden estable.

**Criterio de salida:** plan de la build de referencia reproduce el informe (con snapshot congelado) y falla cualquier regresión de totales, cadenas, rangos o conteos.

---

## E5 — Estado del comandante + UI local

**Estado:** completado 2026-12-29. Lector de journals y de importación JSON, persistencia/retención de snapshots, endpoints de comandante y ajustes, y UI local con pestañas Importar/Builds, Plan, Comandante y Catálogo/Ajustes; 6 tests nuevos (36 en total), ruff limpio y frontend compilado. Detalle en el handoff superior y en `knowledge.md` (K-053).

- `sources/journals.py`: lector solo lectura de `Materials`, `EngineerProgress`, `Loadout`; acumulación por `EngineerID` y timestamps; estados `Unlocked/Known/Invited/Acquainted/Barred`; evento `Rank` sin `Progress` = `unlocked`; ingenieros a pie con `engineer_id=null`; materiales desconocidos tolerados; detección de ruta de journals.
- Endpoints `GET /api/commander/state`, `POST /api/commander/refresh`, `POST /api/commander/import`, `GET /api/commander/materials`, `GET/PUT /api/settings`.
- Frontend:
  - Importar/Builds (enlace EDSY, JSON, lista de builds);
  - Plan (módulos, ingenieros y cadenas, materiales necesario/tengo/falta, cubiertos, avisos);
  - Comandante (fechas de snapshot, refrescar journals, importar JSON, nave activa);
  - Catálogo/Ajustes (ruta journals, incluir Colonia, conteos y versión del seed).
- Sin autenticación; bind loopback; estilos y cliente `fetch` propios.
- Recalcular plan al refrescar estado.

**Criterio de salida:** flujo completo en navegador local: importar build → releer journals → ver plan y faltantes → cambiar inventario en fixture/import → plan actualizado.

---

## E6 — Endurecimiento del prototipo local

**Estado:** completado 2026-12-29. Tests E6 (retención, límites, validación estricta, `last_error`, logs redactados, fixture anonimizada, solo lectura y rendimiento), middleware de límite de cuerpo, checklist de aceptación §7 y operaciones desde cero. 41 tests verdes, ruff y lint limpios; detalle en el handoff y en `knowledge.md` (K-054).

- Cobertura de tests unitarios/integración; fixtures anonimizadas; sin red.
- Manejo de errores uniforme; validación Pydantic estricta; límites de tamaño; logs redactados.
- Rendimiento (< 2 s import, < 500 ms plan) con el catálogo completo.
- Documentación de operaciones actualizada con comandos reales; checklist de aceptación de [Requisitos §7](REQUISITOS.md#7-criterios-de-aceptación-del-prototipo-local).
- Revisión de seguridad local: bind loopback, `Host` permitido, sin secretos, journals solo lectura.
- Verificación manual desde cero en este equipo.

**Criterio de salida:** checklist del prototipo local completo y reproducible; release local del anexo.

---

## E7 — Nube: Railway + Supabase

- Provisionar Supabase (proyecto, Postgres, Auth por magic link) y Railway (servicio `engineering-api` + estático o frontend aparte).
- Migrar esquema a Postgres con `user_id` y RLS en tablas de usuario; catálogo en lectura.
- Backend: validación de JWT de Supabase, CORS restringido, variables de entorno (`SUPABASE_URL`, claves, `DATABASE_URL`); `SERVICE_ROLE_KEY` solo servidor.
- Agente local `engineering-sync`: lee journals y sube snapshot a `POST /api/sync/commander` con bearer token; documentado para ejecución manual/tarea programada.
- Desplegar frontend y backend en Railway; HTTPS; backups de Supabase; monitorización básica de logs.
- Tests específicos de auth/RLS; nunca exponer claves en el frontend.
- Opcional: enlace desde el Panel del MVP local a la Guía (sin acoplar procesos).

**Criterio de salida:** desde un navegador externo autenticado se importa una build y se consulta el plan actualizado por el agente local; usuario no autenticado no ve datos; RLS verificada.

---

## E8 — Mejoras post-prototype (en curso)

1. **Completado 2026-12-30 (E8.1):** descuento opt-in de grados y experimental ya aplicados en la nave activa comparando la build con `Loadout` (`use_loadout=true`, plan desde `current_grade`); por defecto el plan sigue desde G1.
2. **Completado 2026-12-30 (E8.2):** estimación de materiales para subir rangos de ingenieros desde rango actual (tiradas a rango bajo, modelo `low_grade`), separada en `rank_upgrades`; 4 tests nuevos (65 en total).
3. **Completado 2026-12-30 (E8.3):** orígenes de materiales de EDEngineer traducidos en las tablas del Plan y en la exportación, con enlaces externos a farmeo y traders; sin integración con rutas del MVP porque no aportan materiales de ingeniería.
4. **Completado 2026-12-30 (E8.4):** importación directa de un perfil CAPI/EDMC JSON con `engineering-sync --capi-profile`, combinada con los materiales e ingenieros de los journals locales.
5. **Completado 2026-12-30 (E8.5):** múltiples builds y comparación en el Plan (materiales combinados y ingenieros únicos de dos builds con el mismo inventario).
6. **Completado 2026-12-30 (E8.6):** ingeniería a pie (Odyssey): 34 modificaciones `Suit`/`Weapon` con `domain='on_foot'` y grado 1, 9 ingenieros a pie, 200 materiales Odyssey y planificación con builds normalizadas a pie.
7. **Completado 2026-12-30 (E8.7):** exportación de la lista de materiales (ingeniería, desbloqueo y subida de rangos) a CSV/JSON desde la UI.
8. **Completado 2026-12-30 (E8.8):** aviso cuando el inventario cubre todos los materiales de la build (con nota aparte si quedan mercancías de desbloqueo manuales).

---

## E9 — Seguridad, rate-limiting, eficiencia, eficacia y caché (completado 2026-12-30)

- **Seguridad:** se mantienen loopback/Host confiable, CSP y cabeceras, límite de cuerpo (8 MB), CORS, auth nube y logs; se añade rate-limiting por cliente y bucket con `429 RATE_LIMITED` + `Retry-After`.
- **Rate-limiting:** ventana deslizante de 60 s; 120 req/min general y 20 req/min pesado (importar builds, refrescar comandante/catálogo, auth). Configurable por entorno; desactivable con `ETP_RATE_LIMIT_ENABLED=0`.
- **Eficiencia:** compresión gzip (≥ 1 KB), cabecera `X-Response-Time-Ms` y migración `002` con índices para consultas de plan, catálogo y comandante en SQLite y Postgres.
- **Eficacia:** respuestas deterministas para límite (`429`), caché condicional (`ETag`/`304`) y pruebas de regresión de los límites y la caché.
- **Caché:** `GET /api/materials` y `GET /api/engineers` con `ETag` y `Cache-Control: private, max-age=60`; estáticos `/assets/*` inmutables; resto de API `no-store`.

**Criterio de salida:** suite sin red en verde (77 tests), `ruff` limpio y comportamiento verificado por tests de rate-limit, cabeceras, gzip, ETag/304 e índices.

---

## Definición de terminado (DoD) del módulo

- Código tipado, tests sin red y lint limpio.
- Sin secretos en repo/logs/respuestas; journals solo lectura; runtime fuera del repo.
- Errores claros en API y UI; documentación actualizada si cambia contrato/modelo.
- La build dorada `TA-27K` sigue reproduciendo el informe `INGENIERIA_KRATI.md`.
- El MVP local (backend/frontend/plugin) permanece intacto.
