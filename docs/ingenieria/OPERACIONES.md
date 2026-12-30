# Operaciones — Guía de Ingeniería (anexo)

- **Versión:** 0.15 (2026-12-30) — runbook del prototipo local y de la nube E7; incluye E8 completa y E9
- **Estado:** E1–E9 implementados (incluye Railway + Supabase, Auth magic link, RLS, agente `engineering-sync`, ingeniería a pie E8.6 y endurecimiento E9). Rate-limiting configurable: `ETP_RATE_LIMIT_ENABLED` (`0` lo desactiva), `ETP_RATE_LIMIT_PER_MINUTE` (120 por defecto) y `ETP_RATE_LIMIT_HEAVY_PER_MINUTE` (20 por defecto). Estado exacto y siguientes pasos: [ROADMAP § Estado de traspaso](ROADMAP.md).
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

## 3. Puesta en marcha local (E1–E6)

> Comandos verificados en E6 desde cero con una BD temporal y el seed versionado; endpoints de catálogo/importación desde E2–E3, `GET /api/builds/{id}/plan` desde E4, lector de journals/ajustes/UI completa desde E5 y endurecimiento/diagnóstico desde E6.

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

### 3.1 Verificación desde cero en este equipo (E6)

```powershell
# Terminal 1 (desde engineering\); usa BD y logs temporales para no tocar los datos reales
$env:ETP_ENGINEERING_HOME = "$env:TEMP\etp-engineering-check"
$env:ETP_ENGINEERING_PORT = "8790"
Remove-Item -Recurse -Force $env:ETP_ENGINEERING_HOME -ErrorAction SilentlyContinue
.venv\Scripts\python -m app.main

# Terminal 2
$health = Invoke-RestMethod http://127.0.0.1:8790/api/health
$health.catalog
# Esperado: loaded=True, materials=139, blueprints=160, engineers=25
$diag = Invoke-RestMethod http://127.0.0.1:8790/api/diagnostics
$diag.journals.last_error   # null en un arranque limpio
$diag.counts.snapshots      # 0
```

- Abrir `http://127.0.0.1:8790`: la UI carga, el pie muestra el puerto real y **Catálogo/Ajustes** muestra los conteos del seed.
- Apuntar **Carpeta de journals** a una carpeta de prueba (o a los journals reales) y pulsar **Guardar ajustes**; el estado de la carpeta debe actualizarse sin recargar.
- En **Comandante**, pulsar **Releer journals**; en **Importar / Builds**, importar la build; abrir **Plan** y comprobar resumen y faltantes. Al cambiar el inventario y releer journals, el plan se recalcula.
- Limpiar al terminar: cerrar el proceso y `Remove-Item Env:ETP_ENGINEERING_HOME, Env:ETP_ENGINEERING_PORT`.
- En la verificación E6 también se probó un `POST /api/commander/import` con más de 2 MB (`413 PAYLOAD_TOO_LARGE`), un refresh fallido seguido de `/api/diagnostics` (`journals.last_error`) y un refresh correcto que lo limpia.
- **Verificación E8.1 (2026-12-30, `:8793` aislado con el journal fixture y la build dorada):** con el checkbox «Descontar grados ya aplicados en la nave activa» desmarcado, la UI muestra `Loadout no usado` y el plan dorado (4 directos/9 totales, 33 faltantes); al marcarlo, muestra `Loadout aplicado (2026-12-29 20:54:55 UTC)`, 0 ingenieros/materiales, los 9 módulos con «objetivo cumplido», grado actual (`G5`/`G1`) y experimental ya aplicado. Sin errores de consola.
- **Verificación E8.7–E8.8 (2026-12-30, `:8794` aislado con la build dorada):** «Exportar CSV» y «Exportar JSON» generan archivos con 48 filas/items; con el inventario completo aparece el aviso de materiales cubiertos y la nota de las 6 mercancías de desbloqueo manuales. `npm run lint` (0 errores/0 avisos) y `npm run build` OK.
- **Verificación E8.5 (2026-12-30, `:8795` aislado con la build dorada y una segunda build):** el selector «Comparar con» muestra la comparación de builds: 41 materiales combinados, 34 faltantes, 25 compartidos, 16 solo en la segunda, 9 ingenieros combinados, 4 compartidos y 2 desbloqueados; las cifras coinciden con la API. `npm run lint` (0 errores/0 avisos) y `npm run build` OK; sin errores de consola.
- **Verificación E8.3 (2026-12-30, `:8796` aislado con la build dorada):** la tabla de materiales muestra 41 filas con su origen en español y enlaces «Farmear»/«Traders»; la exportación CSV tiene la columna `origen` (48 filas) y el JSON incluye el campo `origen` (48 items). Suite completa **66 tests verdes**, `ruff` y frontend lint/build limpios; sin errores de consola.
- **Verificación E8.4 (2026-12-30):** `test_e8_capi.py` convierte el perfil CAPI de la build dorada, rechaza perfiles sin nave/módulos y combina el `Loadout` CAPI con materiales e ingenieros del fixture de journals; el payload resultante se importa con `201` en la API local. Suite completa **70 tests verdes**; `ruff check app tests` limpio.

### 3.2 Primer uso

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

- Base E1–E7: **53 tests verdes** (runtime/migración, health, diagnostics/settings, precedencia de ajustes, rechazo loopback/Host, error uniforme, raíz estática/fallback, integridad del seed, alias del journal, endpoints de catálogo/materiales/ingenieros, refresco/conflicto, script de mantenimiento, importación/CRUD de builds, motor de plan, lector de journals, refresh/import de comandante, ajustes, retención/cascada de snapshots, límites de tamaño, validación estricta, diagnóstico del último error, logs redactados, journals solo lectura, fixture anonimizada, rendimiento y nube/auth/sync/RLS).

- Pruebas E3 en `engineering/tests/test_builds.py`: helpers offline con enlace EDSY (gzip+base64url y `%3D`), SLEF, journal `Loadout`, JSON normalizado, build dorada `TA-27K` (9 módulos), errores tipificados, módulos/blueprints desconocidos, CRUD y persistencia.
- Pruebas E4 en `engineering/tests/test_plan.py`: snapshot dorado congelado insertado en `commander_snapshots`/`commander_materials`/`commander_engineers` (sin lector de journals todavía), plan dorado `TA-27K` completo (9 módulos, 41/33/8 tipos de material, `by_kind` 12/12-110/104, 24/17-250/175, 5/4-45/33, cadenas y `unlock_order`, `scandatabanks` 12→38, 6 mercancías), determinismo, `404 BUILD_NOT_FOUND`, `409 NO_COMMANDER_STATE`, Colonia por defecto vs `include_colonia=true`, actualización de rango/inventario y `unmatched`/experimental inválido. Los fixtures de journals están en `engineering/tests/fixtures/` y son anonimizados (sin CMDR/FID/rutas/tokens).
- Pruebas E5 en `engineering/tests/test_commander.py`: lectura/acumulación de journals (último `Materials`/`Loadout`, estados y `Rank` sin `Progress`, materiales desconocidos), `POST /api/commander/refresh`, `GET /api/commander/materials`, `POST /api/commander/import` (objeto envoltorio, lista, `events`, errores), `GET/PUT /api/settings`, snapshot dorado desde journals reales (`TA-27K`) con plan y recálculo tras cambiar inventario/rangos.
- Pruebas E6 en `engineering/tests/test_e6.py`: retención de 20 snapshots con cascada y `plan_runs.snapshot_id=NULL`; límites de 2 MB (payload) y 8 MB (cuerpo) con `413 PAYLOAD_TOO_LARGE`; `extra=forbid` en builds/refresh y error uniforme; `journals.last_error` en `/api/diagnostics` y limpieza tras refresh correcto; logs sin datos del journal ni rutas; fixture anonimizada sin escritura en journals; y rendimiento con el catálogo completo (import <2 s, plan <500 ms; en este equipo ~19 ms y ~5–13 ms).
- Pruebas E8.1 en `engineering/tests/test_e8.py` (5 tests): `use_loadout=false` conserva exactamente el plan dorado (41/33/8); descuento completo con el `Loadout` dorado (9 módulos `satisfied`, 0 ingenieros, 0 materiales); grado parcial/experimental ya aplicado, blueprint distinto, experimental distinto y módulo sin tocar; snapshot sin `Loadout` y `Loadout` de otra nave (aviso y plan base sin descuento).
- Flujo UI verificado en Chrome headless (DevTools Protocol) con `ETP_ENGINEERING_HOME` y `ETP_ENGINEERING_PORT` temporales: ajustes, refresh de journals, importación de build, plan, recálculo al refrescar e importar snapshot, sin errores de consola ni HTTP >=400. En esa revisión se corrigió el refresco del estado de la carpeta tras guardar ajustes y el puerto mostrado en el pie.
- **E8.1 (2026-12-30):** backend + UI del descuento opt-in por `Loadout`; suite completa **60 tests verdes**, `ruff check app tests` limpio, frontend `npm run lint` (0 errores/0 avisos) y `npm run build` OK. Verificación UI del checkbox y estados `satisfied`/`loadout_status` en la sección 3.1.
- **Hotfix de caché UI (2026-12-30):** `SecurityMiddleware` añade `Cache-Control: no-cache` a la entrada HTML, `public, max-age=31536000, immutable` a `/assets/*` y mantiene `no-store` en `/api/*`; prueba en `test_health.py`. Suite completa **61 tests verdes**; `ruff` y frontend lint/build limpios.
- **E8.2 (2026-12-30):** backend + UI de la estimación de materiales para subir rangos (`rank_upgrades`, modelo `low_grade`); 4 tests nuevos en `test_e8.py` (helpers, dorado, reducción tras subir rangos/inventario y expansión si baja el rango). Suite completa **65 tests verdes**, `ruff check app tests` limpio, frontend `npm run lint` (0 errores/0 avisos) y `npm run build` OK. La sección «Materiales para subir rangos» se añadió a la UI; no se verificó en navegador en esta sesión.
- **Retomar desarrollo:** E8.1, hotfix de caché, E8.2, E8.3, E8.4, E8.5, E8.7 y E8.8 cerrados; queda el punto 6 de E8 en [ROADMAP](ROADMAP.md).

### 5.1 Checklist de aceptación del prototipo local (Requisitos §7)

| # | Criterio | Estado | Evidencia |
|---|---|---|---|
| 1 | `GET /api/health` en `127.0.0.1:8788`, frontend carga sin errores y bind solo loopback | Cumple | `test_health.py`, `test_config.py`, `test_rejects_non_loopback_client_and_untrusted_host`; verificación E6 en `:8790` aislado |
| 2 | Catálogo del seed sin red: 139 materiales (28 Raw, 64 Manufactured, 47 Encoded), 160 blueprints, 786 grados, 154 experimentales, 25 ingenieros, 550/510 relaciones y 0 recetas con materiales desconocidos | Cumple | `test_catalog.py` y `GET /api/catalog/status` |
| 3 | Importar build real/EDSY/SLEF/JSON normaliza módulos, grados y experimentales; desconocidos generan aviso sin perder la build | Cumple | Pruebas E3 (`test_builds.py`) y fixture `TA-27K` |
| 4 | Plan dorado `TA-27K`: 9 módulos, 5 grupos, 4 directos/9 totales, 7 bloqueados, 1 rango insuficiente, 41/33/8 materiales, `scandatabanks` 12→38 y 6 mercancías `manual_check` | Cumple | `test_plan.py`, `test_commander.py`, `test_e6.py` |
| 5 | Tres cadenas completas, `unlock_order` exacto y pasos de subida para Tod y The Dweller | Cumple | `test_plan.py` y `test_e6.py` |
| 6 | Releer journals actualiza timestamps y recalcula el plan; estados `acquainted`/`barred`, ingenieros a pie y materiales desconocidos no rompen la ingesta (45 materiales) | Cumple | `test_commander.py`, `test_e6.py`, flujo UI E5 |
| 7 | Tests unitarios/integración sin red; lint limpio; sin secretos ni escritura en journals | Cumple | 65 tests verdes, `ruff` limpio, `npm run lint` 0 avisos, `test_e6.py` de solo lectura y logs redactados |
| 8 | README/operaciones permiten arrancar el prototipo desde cero en este equipo con el seed versionado | Cumple | Esta sección 3.1 verificada en E6; `npm run build`, arranque con `ETP_ENGINEERING_HOME` temporal y seed empaquetado |
| 9 | E8.1: plan base intacto por defecto; `use_loadout=true` descuenta grados/experimental ya aplicados y marca módulos satisfechos; `Loadout` ausente o de otra nave avisa sin descontar | Cumple | `test_plan.py`, `test_e8.py` y verificación UI E8.1 (sección 3.1) |
| 10 | E8.2: `rank_upgrades` estima materiales para subir rangos (`low_grade`) separado de `materials`/`unlock_materials`; caso dorado 9 ingenieros, 72 modificaciones, 268 tiradas y 6 tipos (64 `sulphur`); responde a cambios de rango e inventario | Cumple | `test_e8.py` (helpers, dorado, reducción y expansión) |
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
| No aparecen datos del comandante | Revisar ruta de journals en Ajustes; pulsar "Releer journals"; confirmar que hay archivos `Journal.*.log` recientes; revisar `journals.last_error` en `GET /api/diagnostics` |
| Un ingeniero sale `unknown` | No está en `EngineerProgress`; verificar en el juego o importar un `EngineerProgress` completo |
| Requisito marcado `manual_check` | No es detectable desde journals (rangos, reputación, permisos, mercancías); verificar en el juego |
| Plan sin faltantes pero faltan materiales | Comprobar la fecha del snapshot en `assumptions`; el plan usa el último estado leído |
| Puerto 8788 ocupado | Cambiar `port` en `config.json`; el módulo no debe exponerse en LAN |
| El seed no carga | Ejecutar `POST /api/catalog/refresh`; revisar `GET /api/diagnostics` y logs |

Logs en `%LOCALAPPDATA%\EliteTradePlanner\engineering\logs\`; no deben contener secretos (no hay en el prototipo), rutas de journals, nombres de materiales/ingenieros ni volcados de journals completos. La API limita el cuerpo de las peticiones a 8 MB y cada importación a 2 MB.

---

## 8. Seguridad operativa local

- Escuchar solo en `127.0.0.1`; no abrir el puerto en el firewall ni publicar con túneles en el prototipo (no tiene auth).
- Journals en solo lectura; no mover ni renombrar archivos del juego.
- No copiar `INARA API.txt`, `bridge.json` ni tokens del MVP al módulo.
- Revisar `git status` antes de commits: `engineering.db`, logs, `node_modules`, `engineering/frontend/dist` fuera de git; `engineering/data/` (seed y licencias) **sí** debe versionarse.
- Los fixtures de tests con datos de journals deben anonimizarse (sin nombre de comandante ni IDs personales si se comparten).

---

## 9. Runbook nube — Railway + Supabase (E7)

**Estado actual (2026-12-29):** proyecto Railway `elite-engineering`, servicio `engineering-api`, dominio `https://engineering-api-production-fa725732.up.railway.app`; proyecto Supabase `elite-engineering` (`fdjdtdakuatbjbudqyjv`, región `us-west-1`). Secretos solo en Railway y en el almacén local fuera de git (nunca en docs, chat ni frontend).

### 9.1 Supabase

1. Crear proyecto Supabase y anotar `Project URL`, `anon key`, `service_role key` y cadena Postgres del pooler (`aws-1-us-west-1.pooler.supabase.com:5432`, usuario `postgres.<ref>`, añadir `?sslmode=require`).
2. Aplicar el esquema con `engineering/migrations_postgres/001_init.sql` mediante el arranque del backend (`ensure_db()`) o SQL editor/CLI. El arranque en nube ejecuta la migración pendiente y carga el seed si falta (catálogo 139/160/786/154/25).
3. Auth: habilitar enlace mágico por correo, deshabilitar registro público (`enable_signup=false`), crear el único usuario permitido (confirmado) y configurar `site_url` y `additional_redirect_urls` con el dominio de Railway. En este proyecto se hizo con `supabase config pull/push` sobre `supabase/config.jsonc` temporal.
4. RLS: todas las tablas de usuario tienen `user_id uuid NOT NULL DEFAULT auth.uid()` + políticas `USING/WITH CHECK (user_id = auth.uid())`; el catálogo tiene solo `SELECT` para `authenticated`. `service_role` solo se usa en el backend para administración/auth; el frontend recibe únicamente la `anon key` y `GET /api/auth/config`.

### 9.2 Railway

1. El directorio `engineering/` contiene `Dockerfile` multi-stage (Node 24 compila el frontend, Python 3.13 sirve FastAPI + estático con `uvicorn` en `0.0.0.0:$PORT`).
2. Variables del servicio (marcar secretas las de credenciales): `ETP_CLOUD_MODE=1`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL` (pooler 5432 con `sslmode=require`), `SYNC_TOKEN`, `SYNC_USER_ID`, `APP_BASE_URL`, `ALLOWED_ORIGINS`. `PORT` lo inyecta Railway.
3. Desplegar desde `engineering/` con `railway up --service engineering-api --environment production`; comprobar `GET /api/health`, `GET /api/auth/config`, login y cabeceras CSP. TLS y dominio los gestiona Railway.
4. No exponer `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL` ni `SYNC_TOKEN` al frontend, a logs o a git. No reutilizar proyectos/credenciales de `tog-platform`.

### 9.3 Agente local `engineering-sync`

- Instalado en el venv con `pip install -e .` (entry point `engineering-sync`; también `.venv/Scripts/python -m app.scripts.sync_agent`).
- Lee `Journal*.log` en solo lectura (`Materials`, `EngineerProgress`, `Loadout`), construye el payload y llama a `POST {api}/api/sync/commander` con `Authorization: Bearer <SYNC_TOKEN>`.
- Configuración por entorno o flags: `ETP_SYNC_URL` / `--api-url` (por defecto `http://127.0.0.1:8788`), `ETP_SYNC_TOKEN` / `--token`, `ETP_JOURNAL_DIR` / `--journal-dir` (si falta, usa `config.json`). No necesita claves de Supabase.
- Perfil CAPI/EDMC opcional: `--capi-profile <ruta>` (o `-` para leer JSON por stdin; env `ETP_CAPI_PROFILE`). El perfil (`/profile` de Frontier o un `cmdr_data` de EDMC guardado como JSON) sustituye el `Loadout` de los journals; los materiales e ingenieros siguen saliendo de los journals locales. No se leen tokens OAuth ni se llama a Frontier.
- Uso manual antes de consultar la guía: `ETP_SYNC_URL=https://engineering-api-production-fa725732.up.railway.app ETP_SYNC_TOKEN=<token> engineering-sync`. Con CAPI: añadir `--capi-profile perfil.json` (o `Get-Content perfil.json -Raw | engineering-sync --capi-profile -`). Programar con el Programador de tareas de Windows tras jugar o ejecutar a mano.
- El agente guarda el snapshot con `source=api` y `journal_dir=null`; la nube nunca lee journals locales. El usuario asociado es `SYNC_USER_ID`; un token incorrecto devuelve `401`.

### 9.4 Operación y backups

- Backups gestionados de Supabase; export periódico del catálogo/seed si se cambia el seed.
- Monitorizar logs de Railway y errores 5xx (sin volcar secretos); `GET /api/diagnostics` requiere sesión.
- El prototipo local sigue siendo el entorno de desarrollo y referencia; la nube es independiente (Postgres/RLS) y no lee journals directamente.
- Costes esperados: Supabase free tier suficiente para un usuario; Railway plan mínimo (verificar precios actuales).

### 9.5 Verificación E7 realizada

- Tests offline: `.venv/Scripts/python -m pytest tests -q` → **53 tests verdes** (12 nuevos en `test_e7.py`); `ruff check app tests` limpio; frontend `npm run lint` (0 errores/0 avisos) y `npm run build` OK.
- Nube local contra Supabase real: migración y seed OK; login con Supabase Auth; `/api/me`, builds, import, plan, sync con bearer, restricciones `LOCAL_ONLY`/`LOCAL_SETTING_ONLY`, rechazo sin token y token de sync incorrecto.
- RLS con segundo usuario temporal (creado y eliminado tras la prueba): `materials` 139 para ambos autenticados y 0 para anón; builds/snapshots/settings/materiales de comandante vacíos para el segundo usuario; `PATCH`/`POST` cruzados rechazados o sin efecto; backend con el segundo usuario devuelve estado vacío y ajustes por defecto.
- Externo: `https://engineering-api-production-fa725732.up.railway.app/api/health` OK; `/` sirve el frontend; CSP incluye Supabase; pantalla de login en Chrome headless; enlace mágico real de Supabase abre la app con sesión y correo del usuario; pestaña Comandante muestra el snapshot sincronizado y oculta «Releer journals»/carpeta local; pestaña Catálogo muestra «Preferencias» sin ajustes locales; agente `engineering-sync` real contra Railway devolvió `synced: true`.
- Al cerrar la verificación se limpiaron los datos de prueba del usuario principal (builds, snapshots, ajustes) y el usuario temporal; quedan catálogo y usuario permitido.
