# Modelo de datos — Guía de Ingeniería (anexo)

- **Versión:** 0.6 (2026-12-30) — esquema SQLite/Postgres, RLS y migración de índices E9
- **Estado:** esquema SQLite `migrations/001_init.sql` (E1–E6), `migrations/002_e9_indexes.sql` (E9) y esquema Postgres `migrations_postgres/001_init.sql` (E7) + `002_e9_indexes.sql` (E9). E8.6 no cambia el esquema: usa `materials.kind` existente y `blueprints.domain='on_foot'`.
- **Relacionados:** [Requisitos](REQUISITOS.md), [Arquitectura](ARQUITECTURA.md), [Fuentes de datos](FUENTES_DATOS.md), [API](API.md)

---

## 1. Convenciones

- BD local: `%LOCALAPPDATA%\EliteTradePlanner\engineering\engineering.db` (SQLite, `PRAGMA foreign_keys = ON`).
- Nube: mismo modelo en Supabase Postgres añadiendo `user_id uuid` (FK a `auth.users`) en las tablas de usuario y políticas RLS.
- Fechas: ISO 8601 UTC (`TEXT` en SQLite, `timestamptz` en Postgres).
- Clave canónica de material: `Name` del journal en minúsculas (`shieldpatternanalysis`, `fsdtelemetry`, `scandatabanks`); EDEngineer `FormattedName` se traduce con alias, ver [FUENTES_DATOS §4](FUENTES_DATOS.md#4-alias-de-materiales).
- IDs de catálogo: slugs kebab-case estables generados como `slug(module_type + " " + name)` (p. ej. `multi-cannon-overcharged-weapon`, `beam-laser-efficient-weapon`, `multi-cannon-auto-loader`). Verificados únicos sobre el snapshot: 160 blueprints y 154 experimentales de nave.
- Enums como `TEXT` con `CHECK` (SQLite) / `CHECK` o tipo enum (Postgres).
- Sin SQL específico de SQLite en la lógica de negocio; el esquema usa tipos portables.
- Todo dato curado del catálogo lleva `source_url` y `verified_at`; el seed se importa con `catalog_version`.

---

## 2. Resumen de tablas

### Catálogo (compartido, solo lectura en runtime)

| Tabla | Propósito |
|---|---|
| `meta` | Versión de esquema y versión/hash del seed del catálogo |
| `catalog_sources` | Origen, versión y hash de cada fuente del catálogo |
| `materials` | Materiales/datos (Raw, Manufactured, Encoded): clave canónica, nombres, grupo, rareza, alias |
| `engineers` | Ingenieros: id, nombre, `EngineerID`, `journal_name`, sistema, base, región, dominio, `needs_review` |
| `engineer_requirements` | Requisitos de desbloqueo (rangos, reputación, permisos, mercancías, materiales, actividades); los referidos van en `engineer_referrals` |
| `engineer_referrals` | Aristas de referido (`engineer` requiere a `referrer` en rango 3 + 1/3) |
| `blueprints` | Blueprints de ingeniero por tipo de módulo (p. ej. `Multi-cannon` / `Overcharged Weapon`) |
| `blueprint_grades` | Grado 1–5 de cada blueprint y coste en créditos si existe |
| `blueprint_ingredients` | Ingredientes por blueprint y grado |
| `blueprint_engineers` | Ingenieros que ofrecen cada blueprint y su `max_grade` |
| `experimentals` | Efectos experimentales por tipo de módulo |
| `experimental_ingredients` | Ingredientes de cada experimental |
| `experimental_engineers` | Restricciones de ingeniero por experimental (si el catálogo las trae) |
| `module_mappings` | Símbolo de artículo (journal/EDSY) → tipo de blueprint (EDEngineer `Type`) |
| `blueprint_aliases` | Alias por `(module_type, alias)` de nombres de blueprint de EDSY/SLEF/journal a `blueprints.id` |
| `experimental_aliases` | Alias por `(module_type, alias)` de nombres/símbolos de experimental a `experimentals.id` |
| `material_aliases` | Alias EDEngineer (`FormattedName`) → `materials.key` (algunos son identidad) |

### Estado del comandante (local; en nube lleva `user_id`)

| Tabla | Propósito |
|---|---|
| `commander_snapshots` | Cabecera de cada captura de estado (fuente, timestamps por evento, nave activa) |
| `commander_materials` | Inventario por snapshot: material, categoría, cantidad |
| `commander_engineers` | Estado por snapshot: ingeniero, `status`, `rank`, `rank_progress` |
| `commander_loadout_modules` | Módulos de la nave activa del snapshot (opcional, informativo) |

### Builds y planes

| Tabla | Propósito |
|---|---|
| `builds` | Build importada: nombre, nave, procedencia, JSON normalizado |
| `build_modules` | Módulos normalizados de la build con ingeniería objetivo |
| `plan_runs` | Último plan calculado por build/opciones (caché opcional, con `result_json`) |
| `settings` | Ajustes locales editables (ruta de journals, incluir Colonia por defecto); `config.json` solo aporta valores iniciales y el puerto |

---

## 3. DDL propuesto (SQLite)

> Migración de referencia; los nombres y tipos son el contrato para `001_init.sql`. En Postgres se sustituyen `TEXT` por `text`, `INTEGER` por `integer`/`bigint`, se añade `user_id` y RLS.

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE catalog_sources (
  source TEXT PRIMARY KEY,            -- 'edengineer' | 'curated_engineers' | 'curated_modules' | ...
  version TEXT NOT NULL,              -- commit/tag/fecha
  sha256 TEXT,
  imported_at TEXT NOT NULL
);

CREATE TABLE materials (
  key TEXT PRIMARY KEY,               -- 'nickel', 'modifiedembeddedfirmware'
  edengineer_name TEXT,               -- 'Nickel' (Name en entryData/blueprints)
  display_en TEXT NOT NULL,
  display_es TEXT,                    -- de Name_Localised cuando se conozca
  kind TEXT NOT NULL CHECK (kind IN ('raw','manufactured','encoded')),
  group_name TEXT,                    -- 'Category5', 'Conductive', 'EmissionData', ...
  rarity TEXT,
  origin_notes TEXT
);

CREATE TABLE material_aliases (
  alias_key TEXT PRIMARY KEY,         -- FormattedName de EDEngineer (minúsculas)
  material_key TEXT NOT NULL REFERENCES materials(key),
  note TEXT
);

CREATE TABLE engineers (
  id TEXT PRIMARY KEY,                -- slug: 'felicity-farseer'
  ed_id INTEGER UNIQUE,               -- EngineerID del journal (300100, ...)
  edengineer_name TEXT UNIQUE,        -- 'Felicity Farseer'
  journal_name TEXT,                  -- 'Tod "The Blaster" McQuinn' si difiere; fallback de cruce por nombre
  display_name TEXT NOT NULL,
  needs_review INTEGER NOT NULL DEFAULT 0, -- 1 si la ficha está incompleta (aviso de catálogo)
  system TEXT,
  station TEXT,
  region TEXT NOT NULL DEFAULT 'bubble' CHECK (region IN ('bubble','colonia','other')),
  domain TEXT NOT NULL DEFAULT 'ship' CHECK (domain IN ('ship','on_foot')),
  discovered TEXT,                    -- p. ej. 'Pública' / 'Referido por ...'
  notes TEXT,
  source_url TEXT,
  verified_at TEXT
);

CREATE TABLE engineer_requirements (
  id INTEGER PRIMARY KEY,
  engineer_id TEXT NOT NULL REFERENCES engineers(id),
  kind TEXT NOT NULL CHECK (kind IN (
    'activity_rank', 'superpower_rank', 'faction_reputation',
    'permit', 'commodity', 'material_item', 'mining_tonnes',
    'markets_visited', 'bounty_bonds', 'distance_ly', 'credits', 'other'
  )),
  target TEXT,                        -- 'exploration' | 'combat' | 'trade' | 'imperial' | 'federation' | ...
  value TEXT,                         -- rango/valor objetivo (p. ej. 'Competent', 'Cordial', '500')
  quantity INTEGER,
  unit TEXT,                          -- 't', 'cr', 'items', 'stations', ...
  item_key TEXT,                      -- material key si kind IN ('material_item')
  item_name TEXT,                     -- nombre de mercancía si kind='commodity' (p. ej. 'Lavian Brandy')
  auto_detectable INTEGER NOT NULL DEFAULT 0, -- 1 si el motor puede comprobar have/missing con journals
  mandatory INTEGER NOT NULL DEFAULT 1,
  notes TEXT,
  sort_order INTEGER NOT NULL DEFAULT 0,
  source_url TEXT,
  verified_at TEXT
);

CREATE TABLE engineer_referrals (
  engineer_id TEXT PRIMARY KEY REFERENCES engineers(id),  -- el referido
  referrer_id TEXT NOT NULL REFERENCES engineers(id),     -- quien debe invitar
  rank_required INTEGER NOT NULL DEFAULT 3,
  rank_progress_required REAL NOT NULL DEFAULT 33.34,     -- porcentaje 0..100 (1/3 del rango, umbral conservador)
  notes TEXT
);

CREATE TABLE blueprints (
  id TEXT PRIMARY KEY,                -- slug estable: 'multi-cannon-overcharged-weapon'
  module_type TEXT NOT NULL,          -- EDEngineer Type: 'Multi-cannon'
  name TEXT NOT NULL,                 -- EDEngineer Name: 'Overcharged Weapon'
  name_es TEXT,
  domain TEXT NOT NULL DEFAULT 'ship' CHECK (domain IN ('ship','on_foot')),
  max_grade INTEGER NOT NULL CHECK (max_grade BETWEEN 1 AND 5)
);

CREATE TABLE blueprint_grades (
  blueprint_id TEXT NOT NULL REFERENCES blueprints(id),
  grade INTEGER NOT NULL CHECK (grade BETWEEN 1 AND 5),
  credit_cost INTEGER,
  PRIMARY KEY (blueprint_id, grade)
);

CREATE TABLE blueprint_ingredients (
  blueprint_id TEXT NOT NULL REFERENCES blueprints(id),
  grade INTEGER NOT NULL,
  material_key TEXT NOT NULL REFERENCES materials(key),
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  PRIMARY KEY (blueprint_id, grade, material_key),
  FOREIGN KEY (blueprint_id, grade) REFERENCES blueprint_grades(blueprint_id, grade)
);

CREATE TABLE blueprint_engineers (
  blueprint_id TEXT NOT NULL REFERENCES blueprints(id),
  engineer_id TEXT NOT NULL REFERENCES engineers(id),
  max_grade INTEGER NOT NULL CHECK (max_grade BETWEEN 1 AND 5),
  PRIMARY KEY (blueprint_id, engineer_id)
);

CREATE TABLE experimentals (
  id TEXT PRIMARY KEY,                -- slug: 'multi-cannon-auto-loader' (único por módulo)
  module_type TEXT NOT NULL,          -- 'Multi-cannon'
  name TEXT NOT NULL,                 -- 'Auto Loader'
  name_es TEXT,
  domain TEXT NOT NULL DEFAULT 'ship' CHECK (domain IN ('ship','on_foot'))
);

CREATE TABLE experimental_ingredients (
  experimental_id TEXT NOT NULL REFERENCES experimentals(id),
  material_key TEXT NOT NULL REFERENCES materials(key),
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  PRIMARY KEY (experimental_id, material_key)
);

CREATE TABLE experimental_engineers (
  experimental_id TEXT NOT NULL REFERENCES experimentals(id),
  engineer_id TEXT NOT NULL REFERENCES engineers(id),
  PRIMARY KEY (experimental_id, engineer_id)
);

CREATE TABLE module_mappings (
  item_symbol TEXT PRIMARY KEY,       -- 'hpt_multicannon_fixed_large'
  module_type TEXT NOT NULL,          -- 'Multi-cannon'
  display_en TEXT,
  display_es TEXT,
  default_size INTEGER,
  default_class INTEGER,
  notes TEXT
);

CREATE TABLE blueprint_aliases (
  module_type TEXT NOT NULL,          -- el alias solo tiene sentido dentro del tipo de módulo
  alias_key TEXT NOT NULL,            -- nombre/símbolo externo normalizado (minúsculas, no alfanumérico -> '-')
  blueprint_id TEXT NOT NULL REFERENCES blueprints(id),
  source TEXT,                        -- 'edsy' | 'journal' | 'manual'
  notes TEXT,
  PRIMARY KEY (module_type, alias_key)
);

CREATE TABLE experimental_aliases (
  module_type TEXT NOT NULL,
  alias_key TEXT NOT NULL,
  experimental_id TEXT NOT NULL REFERENCES experimentals(id),
  source TEXT,
  notes TEXT,
  PRIMARY KEY (module_type, alias_key)
);

CREATE TABLE commander_snapshots (
  id INTEGER PRIMARY KEY,
  captured_at TEXT NOT NULL,
  source TEXT NOT NULL CHECK (source IN ('journals','upload','api')),
  journal_dir TEXT,
  materials_at TEXT,
  engineers_at TEXT,
  loadout_at TEXT,
  active_ship_type TEXT,
  active_ship_ident TEXT,
  active_ship_name TEXT
);

CREATE TABLE commander_materials (
  snapshot_id INTEGER NOT NULL REFERENCES commander_snapshots(id) ON DELETE CASCADE,
  material_key TEXT NOT NULL,         -- sin FK: el journal puede traer claves fuera del catálogo
  category TEXT NOT NULL CHECK (category IN ('raw','manufactured','encoded')),
  count INTEGER NOT NULL CHECK (count >= 0),
  PRIMARY KEY (snapshot_id, material_key)
);

CREATE TABLE commander_engineers (
  snapshot_id INTEGER NOT NULL REFERENCES commander_snapshots(id) ON DELETE CASCADE,
  ed_id INTEGER NOT NULL,             -- EngineerID del journal
  engineer_id TEXT,                   -- slug curado o NULL si es a pie/sin ficha (sin FK)
  engineer_name TEXT NOT NULL,        -- nombre tal cual del journal
  status TEXT NOT NULL CHECK (status IN ('unlocked','known','invited','acquainted','barred','unknown')),
  rank INTEGER CHECK (rank BETWEEN 0 AND 5),
  rank_progress REAL CHECK (rank_progress BETWEEN 0 AND 100), -- RankProgress del journal
  raw_progress TEXT,                  -- valor original de Progress ('Unlocked', 'Known', ...)
  PRIMARY KEY (snapshot_id, ed_id)
);

CREATE TABLE commander_loadout_modules (
  snapshot_id INTEGER NOT NULL REFERENCES commander_snapshots(id) ON DELETE CASCADE,
  slot TEXT NOT NULL,
  item_symbol TEXT NOT NULL,
  module_type TEXT,
  engineering_json TEXT,              -- Engineering tal cual del journal
  PRIMARY KEY (snapshot_id, slot)
);

CREATE TABLE builds (
  id INTEGER PRIMARY KEY,
  name TEXT,
  ship_type TEXT,
  ship_ident TEXT,
  ship_name TEXT,
  source_format TEXT NOT NULL CHECK (source_format IN ('edsy_url','slef','journal_loadout','normalized')),
  source_ref TEXT,                    -- url/hash o etiqueta; nunca secretos
  raw_import_json TEXT,
  normalized_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE build_modules (
  id INTEGER PRIMARY KEY,
  build_id INTEGER NOT NULL REFERENCES builds(id) ON DELETE CASCADE,
  slot TEXT,
  item_symbol TEXT NOT NULL,
  module_type TEXT,
  display_name TEXT,
  size INTEGER,
  class INTEGER,
  rating TEXT,
  engineered INTEGER NOT NULL DEFAULT 0, -- 1 si la build pide ingeniería en este módulo
  blueprint_id TEXT REFERENCES blueprints(id),
  blueprint_raw TEXT,
  target_grade INTEGER CHECK (target_grade BETWEEN 1 AND 5),
  experimental_id TEXT REFERENCES experimentals(id),
  experimental_raw TEXT,
  declared_engineer_id TEXT REFERENCES engineers(id),
  raw_engineering_json TEXT,
  unmatched_reason TEXT
);

CREATE TABLE plan_runs (
  id INTEGER PRIMARY KEY,
  build_id INTEGER NOT NULL REFERENCES builds(id) ON DELETE CASCADE,
  snapshot_id INTEGER REFERENCES commander_snapshots(id) ON DELETE SET NULL,
  options_json TEXT NOT NULL,
  assumptions_json TEXT NOT NULL,
  result_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE settings (
  key TEXT PRIMARY KEY,
  value_json TEXT NOT NULL
);

CREATE INDEX idx_bp_grades_blueprint ON blueprint_grades(blueprint_id);
CREATE INDEX idx_bp_ing_blueprint ON blueprint_ingredients(blueprint_id, grade);
CREATE INDEX idx_bp_eng_engineer ON blueprint_engineers(engineer_id);
CREATE INDEX idx_exp_eng_engineer ON experimental_engineers(engineer_id);
CREATE INDEX idx_build_modules_build ON build_modules(build_id);
CREATE INDEX idx_snapshot_materials ON commander_materials(snapshot_id);
```

---

## 4. Catálogo: reglas de derivación del seed

### 4.1 Blueprints y grados (EDEngineer `blueprints.json`)

Datos observados del snapshot 2026-12-29: 1172 filas, 265 con `Grade` nulo; tras filtrado de naves quedan **786 filas de grados**, **160 blueprints**, **154 experimentales**, **25 ingenieros de nave** y **104 materiales** usados en recetas (de 139 en `materials`). `blueprint_engineers`/`experimental_engineers` contienen 550/510 pares.

Reglas de filtrado y carga (seed del prototipo solo con dominio `ship`):

1. **Descartar toda fila con algún ingeniero con prefijo `@`** (`@Technology`, `@Merchant`, `@Bartender`, `@Synthesis`), sea cual sea su `Grade`. Esto excluye síntesis (`FSD Injection`, `AFM Refill`, ...), tecnología humana/Guardián (`Modified Heat Sink Launcher`, municiones AX/Guardián) y compras de mercaderes. También se descartan filas sin ingenieros.
2. **Descartar toda fila con `Type` en `{Suit, Weapon, Unlock, Guardian, Human}`** (a pie, desbloqueos, tecnología); quedan fuera del catálogo de naves.
3. **Grados de blueprint:** de las filas restantes con `Grade` numérico (1–5), agrupar por `(Type, Name)`: `blueprints.module_type = Type`, `name = Name`, `domain='ship'`, `max_grade = max(Grade)`. `blueprint_grades` contiene una fila por grado presente (no se inventan grados ausentes); `blueprint_ingredients` normaliza `Ingredients[]` (`Name`, `Size`) → `material_key` + `quantity` (máximo `quantity` si aparece repetido en la misma fila/grado; test de duplicados). `blueprint_engineers` guarda `max_grade` por ingeniero como máximo grado en que aparece.
4. **Experimentales:** de las filas restantes con `Grade` nulo (1–5 no aplica), cada `(Type, Name)` es un experimental (`experimentals.domain='ship'`), con `experimental_ingredients` y `experimental_engineers` (todos los ingenieros de la fila; no vacío). Ejemplos: `Multi-cannon`/`Auto Loader`, `Beam Laser`/`Thermal Vent`, `Shield Booster`/`Super Capacitor`.
5. **IDs:** `slug(module_type + " " + name)` en kebab-case (minúsculas, tramos no alfanuméricos → `-`), p. ej. `multi-cannon-overcharged-weapon`, `beam-laser-efficient-weapon`, `multi-cannon-auto-loader`. Test de unicidad sobre todo el catálogo.
6. Filas con `Grade` numérico y `Type=Suit/Weapon` o con `@Merchant` (mejoras de mercader) quedan excluidas por las reglas 1–2; no son blueprints de ingeniero de nave. La columna `domain` queda reservada para una futura ampliación a pie (E8).

### 4.2 Ingenieros y desbloqueos (`engineers.json` curado)

Estructura del seed (JSON versionado, validado con Pydantic en carga). Ejemplo abreviado; `ed_id` y otros campos opcionales se omiten aquí y se completan desde el journal cuando se conocen:

```json
{
  "verified_at": "2026-12-29",
  "engineers": [
    {
      "id": "liz-ryder",
      "ed_id": 300080,
      "edengineer_name": "Liz Ryder",
      "display_name": "Liz Ryder",
      "system": "Eurybia",
      "station": "Demolition Unlimited",
      "region": "bubble",
      "domain": "ship",
      "requirements": [
        {"kind": "faction_reputation", "target": "Eurybia Blue Mafia", "value": "Cordial", "auto_detectable": false},
        {"kind": "commodity", "item_name": "Landmines", "quantity": 200, "unit": "t", "auto_detectable": false}
      ],
      "source_url": "https://edfieldmanual.com/wiki/Unlocking_Liz_Ryder",
      "verified_at": "2026-12-29"
    }
  ],
  "referrals": [
    {"engineer_id": "hera-tani", "referrer_id": "liz-ryder", "rank_required": 3, "rank_progress_required": 33.34}
  ]
}
```

- `ed_id` es el `EngineerID` del journal (`EngineerProgress`), necesario para cruzar el estado; ejemplo observado: Liz Ryder `300080`, Felicity Farseer `300100`, Elvira Martuuk `300160`, The Dweller `300180`, Tod McQuinn `300260`; ingenieros a pie en el rango `400001+`. Si falta, el cruce usa `journal_name` normalizado (sin comillas ni sufijos) y, si no hay coincidencia, `needs_review=1` y no se marca desbloqueado automáticamente.
- `journal_name` guarda el nombre tal como aparece en `EngineerProgress` si difiere de `edengineer_name` (p. ej. `Tod "The Blaster" McQuinn`).
- Todo `engineer_id` de `referrals` debe existir en `engineers` (test de integridad). `rank_progress_required` se expresa en porcentaje 0–100 (umbral conservador 33.34 para 1/3).
- Los requisitos `material_item` usan `item_key` (clave canónica) y se cruzan con `commander_materials`; `commodity` no se cruza (es mercancía). En el caso dorado, el único `material_item` es Ram Tah → `scandatabanks` 50 (hay 12, faltan 38).
- Todos los ingenieros del seed del prototipo son `domain="ship"` (`bubble` o `colonia`); los de a pie no se cargan en catálogo. Los que aparezcan en `EngineerProgress` se guardan igualmente en `commander_engineers` con `engineer_id=NULL`.
- Los ingenieros de nave que aparecen en `blueprints.json` pero no tienen ficha curada se cargan con `needs_review=1` (aviso de catálogo `missing_curation`); su `steps` queda vacío y no se puede calcular su desbloqueo con precisión.

### 4.3 Materiales (EDEngineer `entryData.json`)

- Abrir con **`utf-8-sig`**: el archivo trae BOM.
- Snapshot 2026-12-29: 371 entradas = **139 materiales** (28 Raw, 64 Manufactured, 47 Encoded) + 31 `Commodity` + 201 `OdysseyIngredient`. Los ingredientes de las 940 filas de nave válidas usan 104 materiales (74 `Material` + 30 `Data`); todos existen en `entryData` y son de tipo `Material`/`Data`.
- `Name` → `edengineer_name` y `display_en`; `FormattedName` (minúsculas) → alias natural; clave canónica = clave del journal (ver §4.4).
- `Kind` (`Material`, `Data`, `Commodity`, `OdysseyIngredient`) → `kind` (`raw`/`manufactured`/`encoded`):
  - `Data` → `encoded`;
  - `Material` → `raw` si su `Group` es `Category1..Category7`, `manufactured` en el resto;
  - `Commodity` y `OdysseyIngredient` no son materiales de ingeniería de nave: no se cargan en `materials`.
- Para resolver los ingredientes de `blueprints.json` (`Ingredients[].Name`, que es el `Name` inglés de `entryData`): `Name` → entrada de `entryData` → `FormattedName` → alias → `materials.key`. Test: los 104 materiales usados resuelven.
- `Rarity`, `Group`, `OriginDetails` → columnas/`origin_notes`.
- `display_es`: se rellena con `Name_Localised` observado en journals cuando exista (mapa generado); si no, `display_en`.

### 4.4 Alias y mapeos

- `material_aliases`: se cargan los 10 alias no identidad verificados ([FUENTES_DATOS §4](FUENTES_DATOS.md#4-alias-de-materiales)) más la identidad `FormattedName → key` para todos los materiales donde `FormattedName` ya es la clave del journal. Si una clave del journal no existe en `materials` (p. ej. material nuevo), se conserva en `commander_materials` sin resolver y se avisa; no rompe la ingesta.
- `module_mappings`: mapa curado de símbolos de artículo (journal/EDSY: `hpt_multicannon_fixed_large`, `int_hyperdrive_overcharge_size5_class5`, ...) a `module_type`. Se genera/verifica a partir de exports de EDSY/FDevIDs; los símbolos ausentes quedan `unmatched`.
- `blueprint_aliases` / `experimental_aliases`: nombre/símbolo externo normalizado por `(module_type, alias_key)` → id del catálogo. Clave de alias: minúsculas, recortar y sustituir cualquier tramo no alfanumérico por `-` (p. ej. `Weapon_Efficient` → `weapon-efficient`). Se resuelve con el `module_type` ya derivado del `item_symbol`. En EDSY/journal el `BlueprintName` es genérico por tipo de módulo (`Weapon_Efficient`, `Weapon_Overcharged`, `FSD_LongRange`): el mismo alias no puede apuntar a un único blueprint global. Los símbolos de `ExperimentalEffect` del journal (`special_multicannon_autoloader`, `special_fsd_heavy`, `special_shield_lightweight`) se mapean en `experimental_aliases`; los nombres de EDSY/SLEF se añaden como alias adicionales. Si no hay alias ni coincidencia normalizada con `name` dentro del mismo `module_type`, queda `unmatched` con aviso.

---

## 5. Estado del comandante

- Cada refresco crea una **fila nueva** en `commander_snapshots` con sus tablas hijas (historial acotado; conservar p. ej. los últimos 20 snapshots y borrar los antiguos).
- `commander_materials`: solo materiales presentes en el `Materials` event (45 en el snapshot dorado: 1 Raw, 29 Manufactured, 15 Encoded, todos con cantidad >0). El motor asume 0 para claves ausentes. Se guardan también claves desconocidas del catálogo (sin FK).
- `commander_engineers`: acumulación por `EngineerID` (PK `(snapshot_id, ed_id)`; 10 filas en el snapshot dorado: 4 de nave desbloqueados + 6 a pie). Si el journal no trae un ingeniero, no hay fila (`unknown` implícito).
  - `status`: `Progress` `"Unlocked"` → `unlocked`; `"Known"` → `known`; `"Invited"` → `invited`; `"Acquainted"` → `acquainted`; `"Barred"` → `barred`; ausente/otro → `unknown`. Los estados `acquainted`/`barred` se conservan y se muestran, pero el plan solo considera `unlocked` como desbloqueado.
  - Evento de subida de rango con `Rank` y sin `Progress` se interpreta como `unlocked` (conservando el `status` previo si ya era `unlocked`; si no había estado previo, `unlocked`).
  - `rank` (0–5) y `rank_progress` (0–100; el journal lo da como entero 0–100) tal cual; ausentes → `NULL`. `raw_progress` guarda el `Progress` original.
  - `engineer_id` se resuelve por `ed_id` (o nombre normalizado si falta `ed_id` en la ficha); si no hay ficha (ingenieros a pie o nuevos), queda `NULL` y `engineer_name` conserva el nombre del journal.
- `commander_loadout_modules`: última nave con `Loadout` (slot, `item_symbol`, `module_type`, `engineering_json`). E5 lo muestra en el estado; E8.1 lo consume con `use_loadout=true` para descontar grados/experimental ya aplicados si la nave coincide con la build; con el valor por defecto no resta materiales. Si no hay filas, el plan informa `loadout_status=missing`.
- `commander_snapshots`: historial acotado (conservar últimos 20); al purgar, `plan_runs.snapshot_id` pasa a `NULL`.
- `settings`: valores efectivos editables en BD; en el primer arranque se inicializan desde `config.json` (si faltan). `PUT /api/settings` escribe en BD; el puerto solo se lee de `config.json`/entorno.
- En E7 (nube), todas estas tablas llevan `user_id`; el agente local sube un snapshot y el backend lo inserta para ese usuario.

---

## 6. Cálculos derivados (no se almacenan como verdad)

| Cálculo | Fórmula/regla |
|---|---|
| Tiradas por grado (rango 5) | `rolls(g) = g` para `g ∈ 1..objetivo` |
| Necesidad de un material en un módulo | `Σ_{g=1..objetivo} rolls(g) × quantity(blueprint, g, material)` |
| Aporte de un experimental | `quantity(experimental, material)` una vez por módulo |
| Total necesario | Suma por módulos + experimentales (sin restar inventario) |
| Faltante | `max(0, total_necesario − inventario[clave])` |
| Cubierto | `inventario[clave] >= total_necesario` |
| Materiales de desbloqueo | Requisitos `material_item` de ingenieros de la cadena; comparados con inventario por separado |
| Rango requerido por módulo | `target_grade` (mínimo 1): para aplicar grado `g` se requiere rango ≥ `g`; estar desbloqueado ya da acceso a G1, y para G5 hace falta rango 5 |
| Rango requerido por ingeniero | `max(target_grade de los módulos que le corresponden)`; `null` si solo actúa como referidor |
| `rank_ok` | `false` si no está `unlocked`; si `rank_required <= 1`, `true` al estar desbloqueado; si no, `rank != null y rank >= rank_required` |
| Referido cumplido | `engineer.status == 'unlocked'` y (`rank > 3` o (`rank == 3` y `rank_progress >= 33.34`)); `rank < 3` → no cumplido; `rank_progress` en porcentaje 0–100 |
| Cadena de desbloqueo | Grafo `engineer_referrals` desde el ingeniero requerido hacia atrás hasta un ingeniero sin referido o ya desbloqueado (el eslabón ya desbloqueado sigue en la cadena si su referido no está listo) |
| Orden de desbloqueo | Orden topológico de las cadenas (primero referidores); excluye ingenieros ya desbloqueados; empates por primera aparición de sus módulos en la build |

- `plan_runs.result_json` guarda el plan completo ya calculado (caché opcional); nunca es la única fuente, siempre se puede recalcular.
- No se almacena `have` descontado ni inventarios "restantes": el inventario es inmutable para el cálculo.
- Agregación de `unlock_materials`: los requisitos `material_item` se comparan con inventario y forman `totals` (con `have`/`missing`/`covered`); las `commodity` van aparte en `commodities` con `status="manual_check"` y `have`/`missing=null`; `unlock_materials_missing` cuenta solo los `material_item` con `missing > 0`.
- El caso dorado exige `rank_current` 3 y 2 % para Tod McQuinn (necesita rango 5 para G5; al llegar a rango >3 también queda listo como referidor de Selene) y rango 2 con 77 % para The Dweller (necesita rango 3 y 33.34 % para referir a Lei Cheung).

---

## 7. Supabase Postgres con RLS (E7 implementado)

- Esquema en `engineering/migrations_postgres/001_init.sql`, aplicado en Supabase (`fdjdtdakuatbjbudqyjv`).
- `user_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE` en `commander_snapshots`, `commander_materials`, `commander_engineers`, `commander_loadout_modules`, `builds`, `build_modules`, `plan_runs` y `settings` (desnormalizado en hijas para RLS directa).
- RLS:
  - catálogo (`meta`, `catalog_sources`, `materials`, ..., `experimental_aliases`): `ENABLE ROW LEVEL SECURITY` + política `SELECT TO authenticated USING (true)`; sin grants de escritura para `authenticated`; el seed/administración usa el propietario/servicio.
  - tablas de usuario: política `FOR ALL TO authenticated USING (user_id = auth.uid()) WITH CHECK (user_id = auth.uid())`.
  - `anon` no tiene acceso al catálogo ni a datos de usuario.
- Identidades con `GENERATED BY DEFAULT AS IDENTITY`; secuencias con `GRANT USAGE, SELECT` a `authenticated`; `service_role` con permisos completos.
- El backend usa `psycopg` con `DATABASE_URL` (pooler Supabase 5432, `sslmode=require`): conexiones de usuario con `SET ROLE authenticated` y `request.jwt.claims = {"sub": <uuid>, "role": "authenticated"}`, y conexión de propietario para migraciones/seed/health. Los textos/JSON siguen en `text` para mantener paridad con SQLite; los IDs numéricos usan identidades Postgres.
- `catalog_sources`, seed y pruebas de integridad son los mismos; el seed se carga en bloque con `executemany`. Verificado con dos usuarios: aislamiento de builds, snapshots, settings y hijos, y rechazo de escritura cruzada.
