# Arquitectura — Guía de Ingeniería (anexo)

- **Versión:** 0.13 (2026-12-30) — E1–E9 implementados; prototipo local y nube Railway + Supabase
- **Estado:** E1–E9 completados. E8 incluye ingeniería a pie Odyssey (E8.6); E9 añade rate-limiting por cliente/bucket, `X-Response-Time-Ms`, gzip, índices SQL 002 y ETag/caché en catálogo.
- **Relacionados:** [README](README.md), [Requisitos](REQUISITOS.md), [Modelo de datos](MODELO_DATOS.md), [API](API.md), [Decisiones](../DECISIONES.md)

---

## 1. Principios

1. **Anexo aislado:** mismo repositorio, proceso y base de datos propios; no importa el paquete `backend/app` del MVP ni escribe en su SQLite.
2. **Local-first primero:** el prototipo corre en el PC del comandante, sin auth y sin red; los journals se leen en solo lectura.
3. **Datos separados de lógica:** catálogo versionado (EDEngineer + curado) en archivos del repo; estado del comandante y builds en SQLite; el motor es una función pura sobre catálogo + snapshot + build.
4. **Portable a Supabase/Postgres:** SQL estándar, sin tipos específicos de SQLite en la lógica; capa de acceso repositorio; el esquema se migra a Postgres en E7.
5. **Trazabilidad:** cada plan incluye los timestamps de los datos usados y el modelo de tiradas; las estimaciones (p. ej. subida de rangos, E8.2) declaran su modelo y sus suposiciones y se devuelven separadas de los cálculos exactos.

---

## 2. Vista general del prototipo local

```mermaid
flowchart LR
    subgraph PC["PC del comandante (127.0.0.1:8788)"]
        UI["Frontend React/Vite"]
        API["FastAPI engineering"]
        MOT["Motor de planificación (servicios)"]
        CAT["Catálogo seed (JSON/JSONL en repo)"]
        DB[("SQLite engineering.db")]
        JOUR["Journals ED (solo lectura)"]
    end

    subgraph Inputs["Entradas"]
        EDSY["Enlace EDSY / SLEF / Loadout JSON"]
    end

    EDSY --> UI
    UI --> API
    API --> MOT
    API --> DB
    API --> CAT
    API --> JOUR
    MOT --> DB
    MOT --> CAT
    API --> UI
```

- **Un solo servicio FastAPI** (`engineering/app`) sirve API `/api/*` y el build estático del frontend (`engineering/frontend/dist`), igual que el MVP.
- **Sin llamadas a Internet en tiempo de ejecución** para el prototipo: EDSY se decodifica localmente; EDEngineer está fijado en el seed; los journals son locales.
- **Puerto:** `8788` (configurable), bind `127.0.0.1`.

---

## 3. Estructura del repositorio (propuesta)

```text
Elite/
├─ backend/                        # MVP local existente (no se modifica)
├─ frontend/                       # UI del MVP existente (no se modifica)
├─ edmc_plugin/                    # plugin EDMC del MVP existente
├─ docs/
│  ├─ INGENIERIA_KRATI.md          # informe de referencia / caso dorado
│  └─ ingenieria/                  # esta documentación
│     ├─ README.md
│     ├─ REQUISITOS.md
│     ├─ ARQUITECTURA.md
│     ├─ MODELO_DATOS.md
│     ├─ API.md
│     ├─ FUENTES_DATOS.md
│     ├─ ROADMAP.md
│     └─ OPERACIONES.md
└─ engineering/                    # módulo nuevo (fases E1+)
   ├─ pyproject.toml               # paquete app (layout plano), Python >=3.13
   ├─ migrations/
   │  └─ 001_init.sql              # esquema SQLite (compatible Postgres)
   ├─ data/                        # seed versionado
   │  ├─ edengineer/
   │  │  ├─ blueprints.json        # snapshot fijado (MIT)
   │  │  ├─ entryData.json         # snapshot fijado (MIT)
   │  │  └─ LICENSE + VERSION.json # commit, hash, atribución
   │  ├─ engineers.json            # ingenieros + requisitos curados
   │  ├─ modules.json              # símbolo de artículo -> tipo de blueprint
   │  ├─ blueprint_aliases.json    # alias (module_type, alias_key) -> blueprint_id
   │  ├─ experimental_aliases.json # alias (module_type, alias_key) -> experimental_id
   │  └─ material_aliases.json     # alias EDEngineer FormattedName -> clave journal
   ├─ app/
   │  ├─ main.py                   # FastAPI + estáticos
   │  ├─ config.py                 # rutas, puerto, journal_dir
   │  ├─ db.py                     # SQLite + migraciones
   │  ├─ schemas.py                # Pydantic v2
   │  ├─ api/
   │  │  ├─ health.py
   │  │  ├─ catalog.py
   │  │  ├─ builds.py
   │  │  ├─ commander.py
   │  │  ├─ engineers.py
   │  │  └─ settings.py
   │  ├─ services/
   │  │  ├─ importer.py            # normalización de builds
   │  │  ├─ planner.py             # orquestación del plan
   │  │  ├─ loadout_discount.py    # descuento por grados/experimental del Loadout (E8.1)
   │  │  ├─ rank_upgrade.py        # estimación de materiales para subir rangos (E8.2)
   │  │  ├─ recipes.py             # tiradas y agregación de materiales
   │  │  ├─ unlock.py              # cadenas y requisitos de ingenieros
   │  │  ├─ engineer_choice.py     # selección/alternativas
   │  │  └─ catalog_loader.py      # seed -> BD
   │  ├─ sources/
   │  │  ├─ edsy.py                # gzip+base64url / SLEF / Loadout
   │  │  └─ journals.py            # Materials/EngineerProgress/Loadout
   │  └─ scripts/
   │     └─ refresh_catalog.py     # descarga EDEngineer y regenera seed (manual)
   ├─ frontend/                    # React 19 + TS + Vite
   │  └─ src/...
   └─ tests/
      ├─ fixtures/                 # EDSY, SLEF, journals, snapshots, planes dorados
      └─ test_*.py
```

> El prototipo **no** depende del paquete `app` del backend principal. La lectura de journals se implementa como lector mínimo propio (solo los tres eventos necesarios). Si en el futuro se comparte código, se extraerá un paquete común deliberadamente.
>
> **Entorno Python propio:** ambos proyectos usan el paquete de nivel superior `app`; por eso `engineering/` usa su propio venv (`engineering/.venv`) y **no** se instala en el `.venv` de la raíz del MVP (evita que dos instalaciones editables del mismo paquete `app` se pisen).

---

## 4. Componentes

### 4.1 Configuración y datos de ejecución

- Directorio de runtime: `%LOCALAPPDATA%\EliteTradePlanner\engineering\` (override para tests/desarrollo con `ETP_ENGINEERING_HOME`).
  - `engineering.db` (SQLite).
  - `config.json` (no secreto): valores **iniciales** de `journal_dir`, `include_colonia_default` y `port` (el puerto también admite `ETP_ENGINEERING_PORT`).
  - `logs/` (`engineering.log`, rotado).
- Precedencia de ajustes: `settings` (tabla de la BD, editable vía `PUT /api/settings`, manda tras el primer arranque) > `config.json` (defaults de bootstrap) > valores por defecto del código. `port` solo se lee de `config.json`/entorno y no es editable por API. `POST /api/commander/refresh` puede recibir un `journal_dir` de override solo para esa llamada.
- Directorio de journals por defecto: `%USERPROFILE%\Saved Games\Frontier Developments\Elite Dangerous`; configurable en Ajustes (persistente) o por override en refresh.
- El seed de datos vive en `engineering/data/` y se copia/importa a la BD; nunca se escribe en `docs/`. El `.gitignore` ignora `/data/` solo en la raíz y `engineering/frontend/dist/`; **no** ignora `engineering/data/` (el seed se versiona).

### 4.2 Fuente EDSY/SLEF (`sources/edsy.py`)

- `decode_edsy_url(url)`: extrae el fragmento posterior a `#`; reconoce el bloque actual `L=<hash>` (decodificador propio con `data/edsy_hash.json`) y el antiguo `I=<payload>` (base64url → gzip → JSON, con `%3D`); devuelve un objeto `Loadout`.
- `normalize_edsy_export_build(build)`: traduce símbolos FDev de blueprint/experimental de EDSY (p. ej. `Weapon_Overcharged`, `special_auto_loader`) a nombres visibles para resolver los alias del catálogo.
- `parse_slef(obj)` / `parse_journal_loadout(obj)`: aceptan también el envoltorio `{header, data}` y la lista SLEF de EDSY; unifican a una estructura intermedia `ImportedBuild`:
  - `ship_type`, `ship_ident`, `ship_name`;
  - `modules[]`: `slot`, `item_symbol`, `size`, `class`, `rating`, `engineering{blueprint_symbol, grade, experimental_symbol, engineer_name?}`.
- No hay red: un enlace EDSY se procesa en el servidor local sin descargar la página.
- Errores tipificados: `INVALID_URL`, `INVALID_PAYLOAD`, `UNSUPPORTED_FORMAT`, `EMPTY_BUILD`.

### 4.3 Lector de journals (`sources/journals.py`)

- Escanea los archivos `Journal.*.log` en orden y extrae los últimos:
  - `Materials` (Raw/Manufactured/Encoded; conservar claves desconocidas sin romper);
  - `EngineerProgress` (acumulando por `EngineerID` con el timestamp más reciente; tolerar formato de lista y entradas individuales; mapear `Unlocked/Known/Invited/Acquainted/Barred`; evento con `Rank` y sin `Progress` = `unlocked`; ingenieros a pie/sin ficha con `engineer_id=null`);
  - `Loadout` (último; tolerar `Ship`/`ShipType`, `ShipIdent`, `ShipName`, módulos con `Engineering`).
- Solo lectura (`open(..., "r")`); nunca modifica ni mueve archivos; tolera líneas corruptas y archivos parciales.
- Estrategia de eficiencia: buscar primero por fecha de modificación descendente y detenerse cuando ya se tienen los últimos eventos; para `EngineerProgress` acumular desde los archivos suficientes hasta cubrir a todos los ingenieros (o escanear todos si son pocos MB).
- Salida: `CommanderSnapshot{materials_at, engineers_at, loadout_at, materials, engineers, loadout}`.
- El prototipo local **no** usa EDMC ni CAPI. En la nube, el agente `engineering-sync` puede importar opcionalmente un perfil CAPI/EDMC JSON (`app/sources/capi.py`, `--capi-profile`) para sustituir el `Loadout` manteniendo los materiales e ingenieros de los journals.

### 4.4 Catálogo (`services/catalog_loader.py`, `data/`)

- En el primer arranque (o al refrescar catálogo) carga el seed a las tablas de catálogo en una transacción.
- Transformaciones (solo dominio `ship`; detalle en [FUENTES_DATOS §2.2](FUENTES_DATOS.md#22-blueprintsjson--estructura-y-extracción) y [MODELO_DATOS §4.1](MODELO_DATOS.md#41-blueprints-y-grados-edengineer-blueprintsjson)):
  - leer `blueprints.json` y `entryData.json` con `utf-8-sig` (BOM);
  - descartar filas con ingenieros `@...` y `Type` en `{Suit, Weapon, Unlock, Guardian, Human}`, y filas sin ingenieros; del resto, `Grade` numérico → blueprints/grados (786 filas → 160 blueprints) y `Grade=null` → experimentales (154);
  - normalizar materiales con `entryData.json` (139: 28 Raw, 64 Manufactured, 47 Encoded) + alias de materiales; resolver ingredientes por `Name` inglés → `FormattedName` → alias; test: 104 materiales usados, 0 desconocidos;
  - generar IDs por `slug(module_type + " " + name)` y validar unicidad;
  - derivar `(blueprint, engineer) -> max_grade` y pares de experimentales (550/510);
  - cargar datos curados de `engineers.json` (25 ingenieros de nave, `needs_review` si falta ficha), `modules.json`, `blueprint_aliases.json`, `experimental_aliases.json` y `material_aliases.json`.
- Reporta contadores y avisos (materiales usados en recetas no presentes, ingenieros de blueprints sin ficha curada, tipos sin mapeo, alias sin destino).
- Al refrescar, hace upsert por IDs estables y **aborta con conflicto** si un ID referenciado por `build_modules`/`plan_runs` fuese a desaparecer; nunca regenera IDs existentes.

### 4.5 Importador de builds (`services/importer.py`)

1. Recibe `source_format` + payload del endpoint de import.
2. Decodifica y valida (EDSY/SLEF/Loadout/JSON normalizado).
3. Traduce `item_symbol` → `module_type` vía `modules.json`; traduce ingeniería al catálogo (blueprint por `Type`/`Name`, alias, experimental).
4. Resuelve el ingeniero si la build lo trae; si no, queda `null` y lo elige el plan.
5. Persiste `builds` + `build_modules` con `warnings` por módulo no reconocido.
6. Devuelve la build normalizada.

### 4.6 Motor de planificación (`services/`)

Flujo `generar_plan(build, snapshot, catálogo, opciones)`:

1. **Resolver módulos:** por cada `build_module` con ingeniería (`engineered=1`) → blueprint/grado/experimental; validar coherencia.
2. **Descuento opcional por `Loadout` (E8.1):** con `use_loadout=false` no hace nada (`loadout_status=disabled`). Con `true`, `services/loadout_discount.py` comprueba que el `Loadout` del snapshot exista y que la nave activa coincida con la build; empareja módulos por slot normalizado, artículo y blueprint, y expone `current_grade`, `experimental_already_applied` y `satisfied`. Si falta el `Loadout` o es de otra nave, emite aviso y no descuenta.
3. **Elegir ingeniero:** un módulo `satisfied` no elige ingeniero ni cuenta para desbloqueos/rangos. Para el resto, filtrar elegibles con `max_grade >= target_grade` y, si hay experimental, presentes en `experimental_engineers`; aplicar preferencias (desbloqueado, rango suficiente, mayor rango, burbuja antes que Colonia, nombre); armar alternativas.
4. **Recetas:** para cada módulo, generar `rolls[]` según modelo (`rank5`: 1..g) desde `current_grade+1` (por defecto 1..g); multiplicar ingredientes; sumar experimental una vez salvo que ya esté aplicado en el módulo activo. Salida: `needed_by_module` y `totals`.
5. **Inventario:** cruzar `totals` con `snapshot.materials` → `have/missing/covered`; no mutar el snapshot.
6. **Ingenieros:** para todos los ingenieros requeridos (incluidos referidores):
   - estado/rank actual desde `snapshot.engineers`;
   - `rank_required` = máximo grado objetivo de sus módulos (mínimo 1; `null` si solo es referidor) y `rank_ok`; `referral_ready` = `unlocked` y (`rank > 3` o (`rank == 3` y `rank_progress >= 33.34`));
   - cadena de desbloqueo recursiva: `unlock_chain` con IDs desde el primer referidor hasta el ingeniero (incluye eslabones ya desbloqueados); `steps` con invitación (`pending`/`ok`), requisitos curados (`manual_check`, o `have/missing` en `material_item`) y paso `engineer_rank` si falta rango (para aplicar grados o para referir);
   - calcular `unlock_order` topológico solo con ingenieros no desbloqueados.
7. **Materiales de desbloqueo:** agregar `material_item` con `have/missing/covered` aparte del plan; listar `commodity` con `have=null`/`missing=null` y `manual_check`; `unlock_materials_missing` cuenta solo `material_item` con faltante.
8. **Subida de rangos (E8.2):** `services/rank_upgrade.py` calcula, para los ingenieros de `engineers[]` con subida pendiente (`direct`/`referral`), el modelo `low_grade` (3 modificaciones G1 por salto de rango; tiradas G1 = `5 - (rank - 1)`), el blueprint G1 más barato por ingeniero, los materiales totales y su cruce con inventario. Devuelve `rank_upgrades` separado de `materials` y `unlock_materials`, con `assumption`, `summary`, `totals`, `by_kind`, `covered`, `engineers` y `warnings`.
9. **Resultado:** `PlanResult` con `assumptions`, `modules`, `engineers`, `materials`, `unlock_materials`, `rank_upgrades`, `summary`, `warnings`, `unmatched`.

El motor es determinista: todas las listas se ordenan por claves estables y no usa relojes salvo `generated_at`.

### 4.7 Frontend (`engineering/frontend/`)

- React 19 + TypeScript + Vite, sin router externo obligatorio (estado de vista simple) y sin librerías de estado.
- Vistas: Importar/Builds, Plan, Comandante, Catálogo/Ajustes (ver RF-GI-08). El Plan incluye un checkbox opt-in `use_loadout` («Descontar grados ya aplicados en la nave activa»), muestra el estado del `Loadout` en las assumptions y marca módulos con `satisfied`, grado actual y experimental ya aplicado. También muestra la sección «Materiales para subir rangos» (E8.2): tarjetas por ingeniero con rango/progreso, motivo, blueprint G1, pasos y materiales, y totales por categoría con el aviso de estimación. Incluye un índice lateral plegable, secciones plegables y barra de progreso del build; permite exportar la lista de materiales en CSV/JSON (E8.7), muestra un aviso cuando el inventario cubre todos los materiales (E8.8) y compara dos builds con el mismo inventario (E8.5): materiales combinados, faltantes por build, compartidos/exclusivos e ingenieros únicos. La comparación es solo frontend: reutiliza `GET /api/builds/{id}/plan` para cada build. Las tablas de materiales incluyen la columna «Origen y enlaces» (E8.3) con los orígenes de `materials.origin_notes` traducidos y enlaces externos «Farmear» (búsqueda web) y «Traders» (Inara).
- Cliente `fetch` tipado; errores uniformes `{error:{code,message}}`; estilos propios.
- El build se sirve desde `frontend/dist` por FastAPI; en desarrollo Vite en `5173` con proxy a `8788`. El HTML de entrada se sirve con `Cache-Control: no-cache` y los assets con hash de `/assets/*` como `immutable`, para que un despliegue nuevo no quede oculto por la caché del navegador.
- Reutiliza ideas y utilidades del frontend del MVP solo si son agnósticas (formato español, descarga de archivos); no se acopla al cliente API del MVP.

### 4.8 Scripts y migraciones

- `migrations/001_init.sql` (y siguientes) con `schema_version` en tabla `meta`.
- `app/scripts/refresh_catalog.py`: descarga EDEngineer (blueprints/entryData) a `data/edengineer/`, guarda versión/hash/commit y regenera el seed; no se ejecuta en arranque ni en tests. Se ejecuta desde `engineering/` como `.venv\Scripts\python -m app.scripts.refresh_catalog --download` (el paquete instalable es `app`; no hay paquete `engineering.app`).
- Seed de ingenieros: archivo curado a mano (`engineers.json`) validado por tests de integridad (todo referidor existe; todo requisito tiene tipo válido; `material_item` usa clave existente; fuentes y `verified_at` presentes; ingenieros de nave sin ficha marcados `needs_review=1`).

---

## 5. Seguridad local

- Bind exclusivo `127.0.0.1`; el servidor rechaza `Host` que no sea loopback/localhost (mitiga DNS rebinding).
- Sin autenticación por decisión del prototipo, pero **sin exponer** el puerto fuera del PC (no abrir firewall, no port-forward, no túnel).
- CORS solo para el origen de desarrollo Vite (`http://127.0.0.1:5173`) y el mismo origen.
- Límite de tamaño en imports (p. ej. 2 MB) y validación de esquemas Pydantic (`extra=forbid` en requests).
- Journals en solo lectura; nunca se copian fuera del PC en el prototipo.
- Logs redactados: no imprimir payloads completos ni rutas de usuario innecesarias.
- No usar `INARA API.txt` ni ninguna credencial del MVP.

---

## 6. Nube — Railway + Supabase (E7 implementado)

La misma app corre en la nube para consultarla desde cualquier navegador, alimentada por un agente local autenticado. Dominio actual: `https://engineering-api-production-fa725732.up.railway.app` (Railway) y Supabase `fdjdtdakuatbjbudqyjv` (`us-west-1`).

```mermaid
flowchart LR
    subgraph Local["PC del comandante"]
        JOUR[Journals] --> SYNC[Agente de sync local]
        EDSYWeb[Navegador: enlace EDSY] --> HOY
    end

    subgraph Cloud["Railway + Supabase"]
        FE["Frontend (Railway, servido por FastAPI o estático)"]
        BE["FastAPI engineering (Railway)"]
        AUTH["Supabase Auth (magic link)"]
        PG[("Supabase Postgres + RLS")]
    end

    SYNC -- HTTPS + bearer sync token --> BE
    HOY[Navegador] -- HTTPS --> FE
    FE --> BE
    BE --> PG
    BE --> AUTH
```

- **Base de datos:** Supabase Postgres con `migrations_postgres/001_init.sql`; `user_id uuid NOT NULL DEFAULT auth.uid()` en tablas de usuario; catálogo compartido con RLS de solo lectura para `authenticated`; RLS de usuario con `USING (user_id = auth.uid()) WITH CHECK (user_id = auth.uid())`.
- **Acceso a datos:** `app/db.py` mantiene SQLite en local y usa `psycopg` en nube. Cada conexión de usuario hace `SET ROLE authenticated` y fija `request.jwt.claims` con el `sub`, de modo que RLS filtra automáticamente. Las migraciones y el seed usan la conexión de propietario. El seed se carga en bloque con `executemany`.
- **Auth:** Supabase Auth por enlace mágico con registro público deshabilitado y un solo usuario permitido. El frontend no usa `supabase-js`: llama a `/auth/v1/otp` y `/auth/v1/token` por REST, guarda la sesión en `localStorage` y envía `Authorization`. El backend valida cada JWT contra `GET /auth/v1/user` con la `SUPABASE_ANON_KEY` en una dependencia asíncrona (`require_user`) que propaga el contexto RLS al endpoint.
- **Hosting:** Railway sirve FastAPI + frontend estático desde un `Dockerfile` multi-stage (Node 24 + Python 3.13, `uvicorn` en `0.0.0.0:$PORT`). Variables: `ETP_CLOUD_MODE`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`, `SYNC_TOKEN`, `SYNC_USER_ID`, `APP_BASE_URL`, `ALLOWED_ORIGINS`. TLS y dominio gestionados por Railway.
- **Sync local:** agente `engineering-sync` (`app/scripts/sync_agent.py`) que lee `Materials`, `EngineerProgress` y `Loadout` de los journals y los envía a `POST /api/sync/commander` con `Authorization: Bearer <SYNC_TOKEN>` y usuario `SYNC_USER_ID` (sin claves Supabase). La nube no lee journals locales. Con `--capi-profile`, `app/sources/capi.py` convierte un perfil CAPI/EDMC en un evento `Loadout` y el agente lo combina con los datos de los journals antes de enviar el payload (E8.4).
- **Seguridad nube:** CORS restringido con `ALLOWED_ORIGINS` y cabecera `Authorization`; CSP `connect-src` con la URL de Supabase; el middleware omite loopback/Host en nube; `/api/commander/refresh`, `PUT /api/settings` con `journal_dir` y `/api/catalog/refresh` son solo locales; health/diagnostics ocultan rutas locales; `service_role` nunca llega al frontend ni a logs.
- **Lo que no cambia:** motor, reglas de negocio, contrato de planes y seed; el prototipo local sigue siendo la referencia y la suite de tests offline (70 tests).

---

## 7. Riesgos técnicos y mitigaciones

| Riesgo | Mitigación |
|---|---|
| El formato del hash EDSY cambia o varía | Decodificador tolerante, fixtures con enlaces reales, fallback SLEF/Loadout, mensajes claros |
| Cobertura incompleta del mapeo módulo → blueprint | `modules.json` versionado con tests de cobertura sobre builds reales; módulos desconocidos se avisan sin romper |
| Datos de desbloqueo incorrectos o desactualizados | Ficha curada con `source_url` y `verified_at`, tests de integridad, avisos de verificación manual |
| Aliases de materiales entre EDEngineer y journal | Tabla de alias explícita + test que falla si una receta usa material sin alias/entrada |
| Nombres localizados del journal | Clave canónica siempre en inglés; `Name_Localised` solo para mostrar |
| Acoplamiento con el MVP | Servicio, BD y frontend separados; sin imports de `backend/app` |
| Deriva de EDEngineer | Snapshot fijado con hash/versión; actualización manual revisada con diff |
| Exposición accidental en red | Bind loopback + validación de `Host`; sin auth solo en local; E7 añade auth antes de exponer |

---

## 8. Testing y calidad

- **Unitarios:** decoder EDSY (gzip+base64url, `%3D`, payload inválido), parser SLEF/Loadout, normalización de alias, `recipes` (tiradas 1..g y experimentales), `unlock` (cadenas, rango 3+1/3, requisitos materiales vs mercancías), `engineer_choice` (preferencias y alternativas), `rank_upgrade` (tiradas por rango, modificaciones por progreso y por salto), agregación de inventario.
- **Integración ASGI:** import → build guardada → plan; refresh de estado → plan actualizado; errores 400/404/422.
- **Fixture dorada:** build `TA-27K` + snapshot del 2026-12-29 + expectativas del informe `INGENIERIA_KRATI.md` y de [REQUISITOS §7](REQUISITOS.md#7-criterios-de-aceptación-del-prototipo-local) (41/33/8 tipos; 9 módulos, 5 grupos; 9 ingenieros totales, 4 directos, 7 bloqueados, 1 directo con rango insuficiente; 6 mercancías + 1 `material_item`).
- **Integridad del seed:** 139 materiales, 160 blueprints, 786 grados, 154 experimentales, 25 ingenieros de nave, 104 materiales usados, 0 alias sin resolver, IDs únicos de blueprint/experimental.
- **Estado del comandante:** estados `Acquainted`/`Barred`, evento de subida con `Rank` sin `Progress`, ingenieros a pie con `engineer_id=null` y materiales desconocidos no rompen la ingesta.
- **Sin red:** todas las pruebas usan archivos locales; el script de descarga de catálogo no se ejecuta en CI.
- **Calidad:** `ruff` para Python, `oxlint` y `tsc -b` para frontend; tests con `pytest` desde `engineering/`.
