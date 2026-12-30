# Operaciones — Guía de Ingeniería (anexo)

- **Versión:** 0.6 (2026-12-29) — runbook del prototipo local y de la futura fase cloud
- **Estado:** E1–E5 implementados (fundaciones, catálogo/seed, importación de builds, motor de plan y estado del comandante + UI local); E6 pendiente; la sección cloud es diseño (E7). Estado exacto y siguientes pasos: [ROADMAP § Estado de traspaso](ROADMAP.md).
- **Relacionados:** [README](README.md), [Arquitectura](ARQUITECTURA.md), [API](API.md), [Roadmap](ROADMAP.md), [Operaciones del MVP](../OPERACIONES.md)

---

## 1. Requisitos del prototipo local

- Windows (equipo actual), Python 3.13+, Node 24+ (solo para compilar frontend).
- Elite Dangerous con journals locales en `%USERPROFILE%\Saved Games\Frontier Developments\Elite Dangerous` (se leen en solo lectura).
- No requiere EDMC, Internet ni credenciales para funcionar; no usa `INARA API.txt`.
- Puertos locales: `8788` (backend + frontend compilado) y `5173` (Vite en desarrollo).

---

## 2. Directorios y datos

| Ruta | Contenido | Se versiona |
|---|---|---|
| `engineering/` | Código, migraciones, seed, frontend, tests | Sí |
| `engineering/data/` | Seed: EDEngineer fijado + JSON curados | Sí (con licencias) |
| `%LOCALAPPDATA%\EliteTradePlanner\engineering\` | `engineering.db`, `config.json`, `logs/` | No |
| `%USERPROFILE%\Saved Games\Frontier Developments\Elite Dangerous` | Journals del juego | No (solo lectura) |

- La BD del módulo es independiente de `%LOCALAPPDATA%\EliteTradePlanner\data\app.db` del MVP; no se debe copiar ni mezclar.
- `config.json` no contiene secretos: `journal_dir`, `include_colonia_default`, `port` (valores iniciales; el puerto es de solo lectura para la API). Los cambios hechos en **Ajustes** (`PUT /api/settings`) se guardan en la tabla `settings` de la BD y prevalecen sobre `config.json`.
- `.gitignore` ignora `/data/` solo en la raíz y `engineering/frontend/dist/`; `engineering/data/` (seed) sí se versiona.

---

## 3. Puesta en marcha local (E1–E5)

> Comandos verificados en E1; endpoints de catálogo/importación desde E2–E3, `GET /api/builds/{id}/plan` desde E4 y lector de journals/ajustes/UI completa desde E5.

```powershell
# Desde la raíz del repo: venv propio del módulo (no usar el .venv del MVP:
# ambos proyectos exportan el paquete `app` de nivel superior)
py -3.13 -m venv engineering\.venv
.\engineering\.venv\Scripts\pip install -e .\engineering[dev]

# Frontend (solo la primera vez o tras cambios)
cd engineering\frontend
npm install
npm run build

# Arrancar el módulo (backend + frontend en http://127.0.0.1:8788)
cd ..
.venv\Scripts\python -m app.main
```

- Desarrollo con recarga: desde `engineering\`, backend `.venv\Scripts\python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8788` y, en otra terminal, Vite en `5173` con proxy a `/api`.
- Al primer arranque se crean `engineering.db` (se aplica `migrations/001_init.sql`), `config.json` y `logs/` en `%LOCALAPPDATA%\EliteTradePlanner\engineering\`; `ETP_ENGINEERING_HOME` permite usar otro directorio y `ETP_ENGINEERING_PORT` otro puerto. El seed del catálogo se carga en E2.
- Si la carpeta de journals no está en la ruta por defecto, fijar `journal_dir` en **Ajustes** de la UI (persistente en BD) o como valor inicial en `config.json`.
- Comprobación rápida: `Invoke-RestMethod http://127.0.0.1:8788/api/health` y `http://127.0.0.1:8788/api/diagnostics`.

### 3.1 Primer uso

1. Abrir `http://127.0.0.1:8788`.
2. Comprobar en **Catálogo/Ajustes** que el catálogo está cargado (blueprints, ingenieros, materiales) y la ruta de journals es legible.
3. Ir a **Comandante** y pulsar "Releer journals" (o importar `Materials`/`EngineerProgress`/`Loadout` en JSON).
4. Ir a **Importar** y pegar el enlace de EDSY de la build (o SLEF/JSON).
5. Abrir el **Plan** de la build: módulos, ingenieros/faltantes y materiales.

---

## 4. Actualización del catálogo (mantenimiento)

- El seed versionado se usa en runtime; **no** se desactualiza solo. Al arrancar, el servicio carga el catálogo automáticamente si la BD aún no lo tiene.
- Para actualizar EDEngineer (fase E2):

```powershell
cd engineering
.venv\Scripts\python -m app.scripts.refresh_catalog --download
# Revisar diff, ejecutar tests de integridad:
.venv\Scripts\python -m pytest tests -q
```

- El script guarda fecha, URL, commit/tag si se conoce, SHA-256 y conteos en `engineering/data/edengineer/VERSION.json`, y actualiza `LICENSE`/`NOTICE`.
- Revisar manualmente nuevas/eliminadas recetas, ingenieros o materiales; actualizar `engineers.json` con fuentes y `verified_at` si cambian requisitos.
- No ejecutar descargas en tests ni en el arranque de la app.

---

## 5. Tests y calidad

```powershell
# Backend del módulo (sin red); desde engineering\
cd engineering
.venv\Scripts\python -m pytest tests -q
.venv\Scripts\python -m ruff check .

# Frontend
cd frontend
npm run lint
npm run build
```

- Base E1–E5: 36 tests verdes (runtime/migración, health, diagnostics/settings, precedencia de ajustes, rechazo loopback/Host, error uniforme, raíz estática/fallback, integridad del seed, alias del journal, endpoints de catálogo/materiales/ingenieros, refresco/conflicto, script de mantenimiento, importación/CRUD de builds, motor de plan, lector de journals, refresh/import de comandante y ajustes).

- Pruebas E3 en `engineering/tests/test_builds.py`: helpers offline con enlace EDSY (gzip+base64url y `%3D`), SLEF, journal `Loadout`, JSON normalizado, build dorada `TA-27K` (9 módulos), errores tipificados, módulos/blueprints desconocidos, CRUD y persistencia.
- Pruebas E4 en `engineering/tests/test_plan.py`: snapshot dorado congelado insertado en `commander_snapshots`/`commander_materials`/`commander_engineers` (sin lector de journals todavía), plan dorado `TA-27K` completo (9 módulos, 41/33/8 tipos de material, `by_kind` 12/12-110/104, 24/17-250/175, 5/4-45/33, cadenas y `unlock_order`, `scandatabanks` 12→38, 6 mercancías), determinismo, `404 BUILD_NOT_FOUND`, `409 NO_COMMANDER_STATE`, Colonia por defecto vs `include_colonia=true`, actualización de rango/inventario y `unmatched`/experimental inválido. Los fixtures de journals para E5 irán en `engineering/tests/fixtures/` anonimizados.
- Pruebas E5 en `engineering/tests/test_commander.py`: lectura/acumulación de journals (último `Materials`/`Loadout`, estados y `Rank` sin `Progress`, materiales desconocidos), `POST /api/commander/refresh`, `GET /api/commander/materials`, `POST /api/commander/import` (objeto envoltorio, lista, `events`, errores), `GET/PUT /api/settings`, snapshot dorado desde journals reales (`TA-27K`) con plan y recálculo tras cambiar inventario/rangos.
- Flujo UI verificado en Chrome headless (DevTools Protocol) con `ETP_ENGINEERING_HOME` y `ETP_ENGINEERING_PORT` temporales: ajustes, refresh de journals, importación de build, plan, recálculo al refrescar e importar snapshot, sin errores de consola ni HTTP >=400. En esa revisión se corrigió el refresco del estado de la carpeta tras guardar ajustes y el puerto mostrado en el pie.
- **Retomar desarrollo:** E5 cerrado; el siguiente trabajo es E6 (endurecimiento del prototipo local) según el handoff de [ROADMAP](ROADMAP.md).
- No incluir journals personales sin anonimizar ni secretos.

---

## 6. Copias de seguridad y reinicio

- Backup: copiar `%LOCALAPPDATA%\EliteTradePlanner\engineering\engineering.db` con la app cerrada (o usar la API de export si se añade). Los datos del catálogo son regenerables desde el seed; las builds y snapshots viven en la BD.
- Reinicio limpio: cerrar la app, borrar `engineering.db` (y opcionalmente `logs/`), volver a arrancar; se recrea y recarga el seed. No toca los journals ni la BD del MVP.
- Snapshots: se conservan los últimos 20; al purgar antiguos, `plan_runs.snapshot_id` queda `NULL` (el plan guardado sigue disponible).

---

## 7. Diagnóstico y problemas frecuentes

| Síntoma | Comprobación / solución |
|---|---|
| El enlace EDSY no se decodifica | Probar a pegar el SLEF/JSON exportado; revisar que el enlace incluye `#/I=...` completo; formato no oficial sujeto a cambios (RF-GI-01) |
| Módulos sin reconocer (`unmatched`) | Falta el símbolo en `modules.json`; añadirlo en E2 con test; la build se guarda igualmente |
| No aparecen datos del comandante | Revisar ruta de journals en Ajustes; pulsar "Releer journals"; confirmar que hay archivos `Journal.*.log` recientes |
| Un ingeniero sale `unknown` | No está en `EngineerProgress`; verificar en el juego o importar un `EngineerProgress` completo |
| Requisito marcado `manual_check` | No es detectable desde journals (rangos, reputación, permisos, mercancías); verificar en el juego |
| Plan sin faltantes pero faltan materiales | Comprobar la fecha del snapshot en `assumptions`; el plan usa el último estado leído |
| Puerto 8788 ocupado | Cambiar `port` en `config.json`; el módulo no debe exponerse en LAN |
| El seed no carga | Ejecutar `POST /api/catalog/refresh`; revisar `GET /api/diagnostics` y logs |

Logs en `%LOCALAPPDATA%\EliteTradePlanner\engineering\logs\`; no deben contener secretos (no hay en el prototipo) ni volcados de journals completos.

---

## 8. Seguridad operativa local

- Escuchar solo en `127.0.0.1`; no abrir el puerto en el firewall ni publicar con túneles en el prototipo (no tiene auth).
- Journals en solo lectura; no mover ni renombrar archivos del juego.
- No copiar `INARA API.txt`, `bridge.json` ni tokens del MVP al módulo.
- Revisar `git status` antes de commits: `engineering.db`, logs, `node_modules`, `engineering/frontend/dist` fuera de git; `engineering/data/` (seed y licencias) **sí** debe versionarse.
- Los fixtures de tests con datos de journals deben anonimizarse (sin nombre de comandante ni IDs personales si se comparten).

---

## 9. Runbook futuro — Railway + Supabase (fase E7)

> Diseño; se detallará al implementar E7.

### 9.1 Supabase

1. Crear proyecto Supabase; guardar `Project URL`, `anon key`, `service_role key` y cadena Postgres (pooler).
2. Aplicar migraciones del esquema (versión Postgres con `user_id` y RLS) mediante SQL editor/CLI.
3. Activar Auth por enlace mágico; crear/configurar el único usuario permitido.
4. Verificar RLS: usuario autenticado solo ve sus builds/snapshots; catálogo en lectura.

### 9.2 Railway

1. Crear proyecto y servicio para `engineering` (Dockerfile/Nixpacks; Python 3.13; build del frontend en el paso de build o servir estático).
2. Variables de entorno (marcar secretas): `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` (solo backend), `DATABASE_URL`, `SYNC_TOKEN` (bearer del agente local), `ALLOWED_ORIGINS`, `APP_BASE_URL`.
3. Deploy; comprobar `/api/health` y login; TLS y dominio gestionados por Railway.
4. No exponer `SERVICE_ROLE_KEY` al frontend ni a logs.

### 9.3 Agente local de sincronización

- CLI local que lee journals y envía el snapshot a `POST https://<dominio>/api/sync/commander` con `Authorization: Bearer $SYNC_TOKEN`.
- Programar (tarea de Windows) tras jugar o ejecutar a mano antes de consultar la guía.
- El agente no necesita claves de Supabase; solo el token de sync y la URL del backend.

### 9.4 Operación y backups

- Backups gestionados de Supabase; export periódico del catálogo/seed.
- Monitorizar logs de Railway y errores 5xx; alertas básicas.
- El prototipo local sigue siendo el entorno de desarrollo y referencia; la nube no lee journals directamente.
- Costes esperados: Supabase free tier suficiente para un usuario; Railway plan mínimo (verificar precios actuales antes de desplegar).
