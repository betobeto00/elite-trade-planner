# Roadmap — Guía de Ingeniería (anexo)

- **Versión:** 0.6 (2026-12-29)
- **Estado:** E0 aprobada, E1, E2, E3 y E4 completados el 2026-12-29; E5–E8 pendientes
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
| E5 | Estado del comandante + UI local | Pendiente | Lector de journals/upload, UI import/plan/comandante/ajustes, sin auth |
| E6 | Endurecimiento del prototipo local | Pendiente | Tests, errores, docs de operaciones y checklist de aceptación |
| E7 | Nube: Railway + Supabase | Pendiente | Postgres/RLS, Auth magic link, deploy y agente local de sync |
| E8 | Mejoras post-prototype | Backlog | Descuento por grado actual, farmeo, EDMC, multi-build, etc. |

---

## Estado de traspaso (handoff) — 2026-12-29

**Última fase cerrada:** E4. **No se ha iniciado E5.**

- **Código E4 implementado (working tree, sin commit):**
  - `engineering/app/services/recipes.py`: tiradas por grado del modelo `rank5` (G1=1..G5=5), receta por grado, experimental una vez por módulo y agregación total/por módulo.
  - `engineering/app/services/engineer_choice.py`: elegibilidad por `max_grade` y `experimental_engineers`, respeto del ingeniero declarado solo si es elegible, preferencia determinista (desbloqueado, rango suficiente, mayor rango, burbuja antes que Colonia, orden alfabético) y alternativas con estado/rango/región (incluye Colonia como alternativa). Colonia excluida como principal por defecto; `include_colonia=true` la permite (también si está declarada). Experimental inválido o no ofrecido → advertencia, `experimental: null`, sin sumar ingredientes y `unmatched`.
  - `engineering/app/services/unlock.py`: índice de estados del snapshot (`unlocked` es el único desbloqueado; ausente = `unknown`), `referral_ready` con rango 3 + 33.34 %, `rank_required` por ingeniero = máximo grado directo (`null` si solo refiere), `rank_ok`, cadenas `unlock_chain`, requisitos `material_item` vs inventario y `commodity` como `manual_check`, pasos `referral`/curados/`engineer_rank`, y `unlock_order` topológico estable solo con ingenieros no desbloqueados.
  - `engineering/app/services/planner.py` y `engineering/app/api/plan.py`: cruce build + último snapshot, `have/missing/covered`, totales y `by_kind`, `unlock_materials`, `summary`, `warnings`, `unmatched`, `assumptions`; endpoint `GET /api/builds/{id}/plan` con `include_colonia` (default `false`), `roll_model` (`rank5`), `404 BUILD_NOT_FOUND` y `409 NO_COMMANDER_STATE`. No persiste `plan_runs` (el plan se recalcula bajo demanda).
  - `engineering/tests/test_plan.py`: snapshot dorado congelado insertado en `commander_snapshots`/`commander_materials`/`commander_engineers` (45 materiales, 4 ingenieros de nave desbloqueados + 6 a pie), plan dorado `TA-27K` completo, determinismo, 404/409, Colonia por defecto vs `include_colonia=true`, actualización de rango/inventario y `unmatched`/experimental inválido.
- **Verificación al cerrar sesión:** desde `engineering/`, `.venv/Scripts/python -m pytest tests -q` → **30 tests verdes**; `.venv/Scripts/python -m ruff check .` limpio. Sin migraciones nuevas; esquema `001_init.sql` intacto. Frontend sin cambios.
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
- **Siguiente paso exacto (E5):** implementar el lector de journals (`app/sources/journals.py`, solo lectura, estados acumulados por `EngineerID`, `Loadout` activo, materiales desconocidos tolerados), los endpoints `GET /api/commander/state`, `POST /api/commander/refresh`, `POST /api/commander/import`, `GET /api/commander/materials`, `GET/PUT /api/settings`, y la UI local (Importar/Builds, Plan, Comandante, Catálogo/Ajustes) que consuma `GET /api/builds/{id}/plan`. El plan E4 ya relee el último snapshot de la BD en cada petición.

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

## E8 — Mejoras post-prototype (backlog)

1. Descontar grados ya aplicados en la nave activa comparando build objetivo con `Loadout` (plan desde grado actual).
2. Estimación de materiales para subir rangos de ingenieros desde rango actual (tiradas a rango bajo).
3. Ubicación de materiales / enlaces a farmeo y traders; integración con rutas de comercio del MVP si aporta.
4. Importación directa desde EDMC/CAPI o extensión del plugin `EliteTradeBridge` (modo nube).
5. Múltiples builds, comparación de builds y objetivos de ingeniería.
6. Ingeniería a pie (Odyssey): requiere cargar filas `Suit`/`Weapon` con `domain='on_foot'`, ingenieros a pie (9) y sus alias/recetas; el esquema ya reserva la columna `domain`.
7. Exportar lista de compras/materiales a CSV/JSON desde la UI.
8. Alertas cuando el inventario cubre todos los materiales de una build.

---

## Definición de terminado (DoD) del módulo

- Código tipado, tests sin red y lint limpio.
- Sin secretos en repo/logs/respuestas; journals solo lectura; runtime fuera del repo.
- Errores claros en API y UI; documentación actualizada si cambia contrato/modelo.
- La build dorada `TA-27K` sigue reproduciendo el informe `INGENIERIA_KRATI.md`.
- El MVP local (backend/frontend/plugin) permanece intacto.
