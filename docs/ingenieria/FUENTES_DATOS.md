# Fuentes de datos — Guía de Ingeniería (anexo)

- **Versión:** 0.7 (2026-12-30) — snapshot EDEngineer/curaduría E2, consumidores E3, orígenes E8.3, perfil CAPI/EDMC E8.4 e ingeniería a pie E8.6 implementados
- **Estado:** descarga reproducible, snapshot fijado y catálogo curado en E2 (`engineering/data/`); formatos de build importables en E3. E8.6: se aceptan `OdysseyIngredient` (200 claves únicas; `Group=Data` → `encoded`, resto → `manufactured`) y las 34 filas `Suit`/`Weapon` sin grado de ingenieros a pie como blueprints `domain='on_foot'` grado 1; se excluyen las filas `@Merchant`, `Unlock`, `Guardian` y `Human`.
- **Relacionados:** [Modelo de datos](MODELO_DATOS.md), [Arquitectura](ARQUITECTURA.md), [Requisitos](REQUISITOS.md)

---

## 1. Resumen de fuentes

| Dato | Fuente | Formato | Licencia/condición | Uso |
|---|---|---|---|---|
| Blueprints, grados, ingredientes y experimentales | EDEngineer (`msarilar/EDEngineer`) | JSON (`blueprints.json`) | MIT (atribución) | Seed del catálogo |
| Metadatos de materiales | EDEngineer | JSON (`entryData.json`) | MIT | Seed de materiales, grupos, rareza |
| Requisitos de desbloqueo y referidos | Curación manual a partir de guías comunitarias (edfieldmanual, wiki) | JSON curado (`engineers.json`) | Datos factuales del juego; citar fuente | Seed de ingenieros y cadenas |
| Mapeo artículo → tipo de módulo | Curación a partir de símbolos de journal/EDSY y datos de FDev/EDSY | JSON curado (`modules.json`) | Datos factuales; citar origen | Normalización de builds |
| Builds | Enlace EDSY, SLEF, journal `Loadout` | URL gzip+base64url / JSON | Entrada del usuario | Importación |
| Estado del comandante | Journals locales (`Materials`, `EngineerProgress`, `Loadout`) | JSONL | Datos locales del usuario | Inventario, ingenieros, nave |
| Perfil CAPI/EDMC (nave actual) | Perfil `/profile` de Frontier obtenido por EDMC o archivo JSON equivalente | JSON | Datos de la cuenta del usuario; sin tokens | `Loadout` opcional al sincronizar (E8.4) |
| Nombres en español | `Name_Localised` de los journals / localización del juego | Texto | Datos locales | Solo presentación |

---

## 2. EDEngineer

### 2.1 Archivos y ubicación

- Repositorio: `https://github.com/msarilar/EDEngineer` (licencia MIT; incluir LICENSE y aviso de atribución en `engineering/data/edengineer/`).
- Archivos usados (rama `master`):
  - `EDEngineer/Resources/Data/blueprints.json`
  - `EDEngineer/Resources/Data/entryData.json`
- URLs de descarga directa (usadas en la investigación; el script de E2 debe fijar commit/versión y hash):
  - `https://raw.githubusercontent.com/msarilar/EDEngineer/master/EDEngineer/Resources/Data/blueprints.json`
  - `https://raw.githubusercontent.com/msarilar/EDEngineer/master/EDEngineer/Resources/Data/entryData.json`
- `VERSION.json` del snapshot debe registrar: fecha de descarga, URL, commit/tag si se conoce, SHA-256 de cada archivo y número de filas. El seed no se actualiza automáticamente en runtime.
- **`entryData.json` incluye BOM UTF-8: abrirlo siempre con `encoding="utf-8-sig"`.**

### 2.1.1 Conteos observados del snapshot (2026-12-29)

| Archivo / conjunto | Conteo |
|---|---|
| `blueprints.json` filas totales | 1172 (265 con `Grade` nulo) |
| Filas de grados de nave válidas | **786** (160 pares `(Type, Name)` → `blueprints`) |
| Filas de experimentales de nave válidas | **154** pares `(Type, Name)` → `experimentals` |
| Pares `blueprint_engineers` / `experimental_engineers` | 550 / 510 |
| Ingenieros de nave en filas válidas | **25** |
| Nombres de ingeniero totales en el archivo | 38 = 25 naves + 9 a pie + 4 prefijados `@Bartender/@Merchant/@Synthesis/@Technology` |
| `entryData.json` entradas | 371 = **139 materiales** (28 Raw, 64 Manufactured, 47 Encoded) + 31 `Commodity` + 201 `OdysseyIngredient` |
| Materiales usados en recetas de nave | **104** (74 `Material` + 30 `Data`), todos presentes en `entryData` |

### 2.2 `blueprints.json` — estructura y extracción

Cada fila tiene: `Type`, `Name`, `Engineers`, `Ingredients[]` (`Name`, `Size`), `Effects[]` (`Effect`, `Property`, `IsGood`), `Grade` (numérico o ausente), `CoriolisGuid` opcional.

Clasificación para el seed del prototipo (**solo dominio `ship`**; los conteos están verificados sobre el snapshot 2026-12-29):

1. **Excluir toda fila con algún ingeniero con prefijo `@`** (`@Technology`, `@Merchant`, `@Bartender`, `@Synthesis`), sea cual sea su `Grade`, y toda fila sin ingenieros. Esto descarta las 121 filas de grados con `@` (síntesis como `FSD Injection`, `AFM Refill`, `SRV Ammo Restock`; municiones AX/Guardián; mejoras de mercader `Suit`/`Weapon`; efectos `@Technology`) y todas las filas de síntesis/tecnología sin grado (`Modified Heat Sink Launcher`, etc.).
2. **Excluir toda fila con `Type` en `{Suit, Weapon, Unlock, Guardian, Human}`** (a pie, desbloqueos, tecnología). No hay filas mixtas `@` + ingeniero real en el snapshot; si aparecieran en el futuro, la regla 1 las excluye igualmente.
3. **Grados de blueprint:** de las filas restantes con `Grade` numérico (1–5), agrupar por `(Type, Name)`: **786 filas → 160 blueprints**. Cada fila es un grado con sus ingredientes; `Engineers` de cada fila son los que ofrecen ese grado y `max_grade` por ingeniero = máximo grado en que aparece (`blueprint_engineers` = 550 pares). Los ingredientes se normalizan por `Name` → `entryData` → `FormattedName` → alias (§4).
4. **Experimentales:** de las filas restantes con `Grade` nulo, cada `(Type, Name)` es un experimental: **154 pares** (`Multi-cannon`/`Auto Loader`, `Beam Laser`/`Thermal Vent`, `Shield Booster`/`Super Capacitor`); `experimental_engineers` = 510 pares. No hay experimentales válidos sin ingeniero.
5. **Ingenieros:** los 25 nombres sin `@` de las filas válidas son los ingenieros de nave a curar; los otros 13 (9 a pie + 4 tecnólogos) no se cargan en `engineers`. Si un ingeniero de nave carece de ficha curada, se carga con `needs_review=1` y aviso `missing_curation`.
6. **IDs:** `slug(module_type + " " + name)`; test de unicidad (160 + 154 sin colisiones). Las columnas `domain` se crean con `'ship'` y quedan reservadas para E8.

### 2.3 `entryData.json` — estructura y extracción

- Abrir con `encoding="utf-8-sig"` (BOM).
- Claves: `Name`, `Rarity`, `FormattedName`, `Kind`, `OriginDetails`, `Group`.
- `Kind` ∈ `{Material, Data, Commodity, OdysseyIngredient}`.
- Carga en `materials` (139 filas):
  - `Data` → `encoded` (47);
  - `Material` con `Group` `Category1..Category7` → `raw` (28);
  - `Material` con `Group` de fabricado (p. ej. `Alloys`, `Capacitors`, `Chemical`, `Composite`, `Conductive`, `Crystals`, `Heat`, `MechanicalComponents`, `Shielding`, `Thermic`) → `manufactured` (64);
  - `Commodity` (31) y `OdysseyIngredient` (201) no se cargan en `materials`; las mercancías de desbloqueo viven en `engineers.json`.
- `Name` (inglés) es la clave de los ingredientes en `blueprints.json` (`Ingredients[].Name`): resolver `Name` → `entryData` → `FormattedName` → alias → `materials.key`. Los 104 materiales usados resuelven.
- `FormattedName` (minúsculas) → alias; ver §4.
- `OriginDetails` se guarda en `materials.origin_notes` y se muestra como pista de origen en el Plan y la exportación (E8.3); las entradas "Needed for ..." se filtran en la UI y no se usan como fuente de requisitos. Los enlaces a farmeo/traders son externos (búsqueda web e Inara) y no se consultan desde el backend.

---

## 3. Entrada de builds

### 3.1 Enlace EDSY

- Formato actual (cliente EDSY `processURLHash` → `Build.fromHash`): `https://edsy.org/#/L=` seguido de un hash compacto separado por comas con versión (1 carácter, actual `K`=20), nave, grupos de slots (hardpoints, utilidades, núcleo, militar, internos), nombre e identificador. Cada módulo codifica su ID EDSY, flags, coste/descuento y, si está ingenierizado, blueprint/grado/experimental por índices de su `mtype`. Los IDs se traducen con `engineering/data/edsy_hash.json` (extraído de `eddb.js` de EDSY, CC BY-NC 4.0) y los símbolos FDev resultantes se normalizan a nombres visibles con ese mismo dato.
- Formato antiguo: `https://edsy.org/#/I=` seguido del `Loadout`/SLEF JSON comprimido con gzip y codificado en base64url (`=` puede aparecer como `%3D`). Se mantiene soportado.
- Decodificación: separar el fragmento tras `#`, url-decodificar, localizar el bloque `L=` o `I=`; para `I=`, base64url → gzip → JSON; para `L=`, decodificar el hash y devolver un `Loadout` estilo journal. Validar que el resultado tiene módulos.
- Export JSON de EDSY: `{"header": {"appName": "EDSY", ...}, "data": <Loadout>}` o lista `[{header, data}]` (SLEF); se acepta pegado en `edsy_url` o `slef` y se normalizan los símbolos FDev de blueprint/experimental a nombres visibles.
- No hay API oficial de EDSY; no se hace ninguna petición HTTP a `edsy.org` en el prototipo.
- Fixture real: enlace `#/L=` de la build `TA-27K` (27 módulos, 20 ingenierizados) en `tests/test_builds.py`; el único aviso restante es el blueprint del Module Reinforcement Package (no existe en el snapshot EDEngineer).

### 3.2 SLEF (Ship Loadout Exchange Format)

- Formato JSON comunitario basado en el `Loadout` del journal, soportado por EDSY/Inara; el importador acepta `Loadout` de journal y SLEF con estructura equivalente (`Ship`/`ShipType`, `ShipIdent`, `ShipName`, `Modules[]`).
- Normalizar `Ship` vs `ShipType` (los journals han usado ambos según versión) y módulos con `Slot`, `Item`, `Engineering` opcional.

### 3.3 Journal `Loadout`

Campos relevantes (verificados en journal 2026-12-29):

```json
{
  "event": "Loadout",
  "Ship": "krait_mkii",
  "ShipName": "Krait mk ii ingenieriz",
  "ShipIdent": "TA-27K",
  "Modules": [
    {
      "Slot": "LargeHardpoint1",
      "Item": "hpt_multicannon_fixed_large",
      "Engineering": {
        "Engineer": "Tod \"The Blaster\" McQuinn",
        "EngineerID": 300260,
        "BlueprintID": 123,
        "BlueprintName": "MultiCannon_Overcharged",
        "Level": 5,
        "Quality": 1.0,
        "ExperimentalEffect": "special_multicannon_autoloader",
        "ExperimentalEffect_Localised": "...",
        "Modifiers": [...]
      }
    }
  ]
}
```

- `BlueprintName` es genérico por tipo de módulo (`Weapon_Efficient`, `Weapon_Overcharged`, `FSD_LongRange`) y requiere alias por `(module_type, alias)`; ver §4.1. `ExperimentalEffect` es un símbolo (`special_multicannon_autoloader`, `special_fsd_heavy`, `special_shield_lightweight`) que requiere `experimental_aliases` por `(module_type, alias)`.
- Los `Modifiers` no se usan para el plan.
- El grado objetivo de la build importada es `Engineering.Level`; la calidad no afecta al cálculo de materiales. Por defecto el plan calcula desde G1. Con `use_loadout=true` (E8.1), el `Loadout` de la nave activa aporta el grado y experimental ya aplicados de cada módulo emparejado por slot/artículo/blueprint, siempre que la nave coincida con la build; si falta o es de otra nave, se avisa y se calcula desde G1.

### 3.4 JSON normalizado (auxiliar)

Para pegar el resumen de build del tipo usado en `INGENIERIA_KRATI.md` (no es un formato oficial de EDSY):

```json
{
  "ship": "Krait Mk II",
  "ident": "TA-27K",
  "name": "Krait mk ii ingenieriz",
  "hardpoints": ["3C/F Multi-cannon (Overcharged G5, Auto Loader)"],
  "utilities": ["0A Shield Booster (Resistance Augmented G5, Super Capacitors)"]
}
```

El importador normalizado es auxiliar y best-effort: mapea el texto a módulo/blueprint/grado/experimental mediante `modules.json` + alias; se usa como fallback cuando no hay enlace/SLEF. Cualquier texto no reconocido se marca `unmatched`.

---

## 4. Alias de materiales

EDEngineer usa `FormattedName`; el journal usa claves propias (`Name` en `Materials`), que son las claves canónicas. Los **10 alias no identidad** verificados el 2026-12-29 contra el snapshot real y el inventario del caso `TA-27K` son:

| EDEngineer `FormattedName` | Clave journal / canónica | Nota |
|---|---|---|
| `aberrantshieldpatternanalysis` | `shieldpatternanalysis` | Análisis de patrones de escudo aberrantes |
| `strangewakesolutions` | `wakesolutions` | Extrañas soluciones de estelas |
| `eccentrichyperspacetrajectories` | `hyperspacetrajectories` | Trayectorias de hiperespacio excéntricas |
| `dataminedwakeexceptions` | `dataminedwake` | Excepciones de estela dataminadas |
| `anomalousbulkscandata` | `bulkscandata` | Datos de escáner en bruto anómalos |
| `inconsistentshieldsoakanalysis` | `shieldsoakanalysis` | Análisis de absorción de escudos inconsistente |
| `anomalousfsdtelemetry` | `fsdtelemetry` | Telemetría de MDD anómala |
| `atypicaldisruptedwakeechoes` | `disruptedwakeechoes` | Ecos de estelas interrumpidas atípicos |
| `unidentifiedscanarchives` | `scanarchives` | Archivos de escáner no identificados |
| `peculiarshieldfrequencydata` | `shieldfrequencydata` | Datos de frecuencias de escudo peculiares |

- Identidad: el resto de materiales cuyo `FormattedName` ya coincide con la clave del journal (p. ej. `shielddensityreports` = Untypical Shield Scans → "Escáner de escudos atípico"; `uncutfocuscrystals` = Flawed Focus Crystals → "Cristales de convergencia imperfectos"; `decodedemissiondata`, `emissiondata`, `compactemissionsdata`, `scandatabanks`, ...). Se generan como alias identidad en `material_aliases` para todos los materiales.
- **Nota:** `FormattedName="aberrantshieldpatternanalysis"` es la clave EDEngineer; EDEngineer no tiene `FormattedName="shieldpatternanalysis"` (esa es la clave del journal). La fila antigua que mostraba esa identidad era errónea y quedó corregida con los 4 alias que faltaban.
- En E2 se valida que **todos** los `Ingredients[].Name` de blueprints/experimentales (104 materiales distintos) resuelvan a `materials.key`; cualquier `Name` ausente de `entryData` o `FormattedName` sin alias/identidad falla el test de integridad.
- Las claves de `Materials` que no existan en `materials` (materiales nuevos del juego) no rompen la ingesta: se almacenan en `commander_materials` sin resolver y se avisa.
- Nombre visible español: `Name_Localised` del `Materials` event (p. ej. `uncutfocuscrystals` → "Cristales de convergencia imperfectos", `fsdtelemetry` → "Telemetría de MDD anómala"); si no se conoce, se muestra el nombre en inglés de EDEngineer.

### 4.1 Alias de blueprints y experimentales

- El journal trae `Engineering.BlueprintName` genérico por tipo de módulo: p. ej. `Weapon_Efficient`, `Weapon_Overcharged`, `FSD_LongRange`, `ShieldBooster_Thermic`. El mismo `BlueprintName` corresponde a blueprints distintos según el `module_type` (derivado del `item_symbol`). Por eso `blueprint_aliases` tiene PK `(module_type, alias_key)` y apunta a `blueprints.id`.
- `ExperimentalEffect` del journal es un símbolo, p. ej. `special_multicannon_autoloader`, `special_fsd_heavy`, `special_shield_lightweight`; se resuelve en `experimental_aliases` con PK `(module_type, alias_key)` → `experimentals.id`. Los nombres de EDSY/SLEF se añaden como alias.
- `alias_key` se normaliza a minúsculas y se sustituyen tramos no alfanuméricos por `-`; la resolución usa primero el alias exacto y luego coincidencia normalizada con el `name` del catálogo dentro del mismo `module_type`. Si no hay coincidencia, el módulo queda `unmatched` con aviso.
- Los IDs del catálogo ya incluyen el tipo de módulo (`multi-cannon-overcharged-weapon`, `multi-cannon-auto-loader`), por lo que un nombre de experimental repetido entre módulos (p. ej. `Flow Control`) no colisiona.

### Claves de journal verificadas en el snapshot 2026-12-29

`Materials` (Raw): `nickel`. Manufacturados: `chemicaldistillery`, `conductiveceramics`, `shieldingsensors`, `focuscrystals`, `protolightalloys`, `highdensitycomposites`, `filamentcomposites`, `gridresistors`, `compoundshielding`, `shieldemitters`, `phasealloys`, `temperedalloys`, `wornshieldemitters`, `heatdispersionplate`, `heatconductionwiring`, `basicconductors`, `heatresistantceramics`, `galvanisingalloys`, `uncutfocuscrystals`, `salvagedalloys`, `heatexchangers`, `mechanicalcomponents`, `refinedfocuscrystals`, `precipitatedalloys`, `fedproprietarycomposites`, `conductivecomponents`, `conductivepolymers`, `chemicalmanipulators`, `thermicalloys`. Encoded: `shieldsoakanalysis`, `decodedemissiondata`, `bulkscandata`, `fsdtelemetry`, `disruptedwakeechoes`, `shielddensityreports`, `scanarchives`, `wakesolutions`, `hyperspacetrajectories`, `archivedemissiondata`, `shieldpatternanalysis`, `emissiondata`, `shieldfrequencydata`, `compactemissionsdata`, `scandatabanks`.

---

## 5. Datos de ingenieros y desbloqueos (curado)

### 5.1 Reglas de curación

- Fuente de verdad: `engineering/data/engineers.json` (esquema en [MODELO_DATOS §4.2](MODELO_DATOS.md#42-ingenieros-y-desbloqueos-engineersjson-curado)).
- Cada ingeniero debe tener: `id`, `ed_id` (del journal cuando se conozca), nombre, sistema, base, región, dominio, requisitos, `source_url`, `verified_at`.
- Cada requisito debe ser de un `kind` del esquema; no mezclar requisitos de desbloqueo con recetas de ingeniería.
- Referidos: `engineer_referrals` con `rank_required=3` y `rank_progress_required=33.34` (porcentaje 0–100, umbral conservador de 1/3) salvo excepción documentada.
- Alcance del seed del prototipo: solo ingenieros de nave (25 nombres de `blueprints.json`, burbuja y Colonia). Los ingenieros a pie no se curan ni se cargan; si aparecen en `EngineerProgress`, se guardan en `commander_engineers` con `engineer_id=NULL`.
- Requisitos no detectables desde journals: `auto_detectable=false` y se muestran como `manual_check`.
- Los requisitos de materiales/datos (`material_item`) llevan `item_key` canónico y cantidad; se cruzan con `Materials`.
- Las mercancías (`commodity`) llevan nombre y cantidad; nunca se cruzan con `Materials`.

### 5.2 Cadenas verificadas el 2026-12-29 (muestra del caso `TA-27K`)

| Ingeniero (`EngineerID`) | Cadena / referidor | Requisitos de desbloqueo verificados |
|---|---|---|
| Liz Ryder (`300080`) | Inicial (pública) | Reputación Cordial+ con Eurybia Blue Mafia; entregar 200 Landmines |
| Hera Tani (`EngineerID` a verificar en E2) | Referida por Liz Ryder (rango 3 + 1/3) | Rango Imperial Outsider+; entregar 50 Kamitra Cigars |
| Broo Tarquin (`EngineerID` a verificar en E2) | Referido por Hera Tani (rango 3 + 1/3) | Rango de combate Competent+; entregar 50 Fujin Tea |
| Selene Jean (`EngineerID` a verificar en E2) | Referida por Tod McQuinn (rango 3 + 1/3) | Minar 500 t de mineral; entregar 10 Painite minado |
| Didi Vatermann (`EngineerID` a verificar en E2) | Referida por Selene Jean (rango 3 + 1/3) | Rango de comercio Merchant+; entregar 50 Lavian Brandy |
| Lei Cheung (`EngineerID` a verificar en E2) | Referido por The Dweller (rango 3 + 1/3) | Comerciar en 50+ mercados; entregar 200 t de Gold |
| Ram Tah (`EngineerID` a verificar en E2) | Referido por Lei Cheung (rango 3 + 1/3) | Rango de exploración Surveyor+; entregar 50 Classified Scan Databanks |
| Tod McQuinn (`300260`) | Inicial | (Ya desbloqueado en el caso de referencia; requisitos a verificar en E2 si se muestra ficha) |
| The Dweller (`300180`) | Inicial | (Ya desbloqueado; requisitos a verificar en E2 si se muestra ficha) |
| Felicity Farseer (`300100`) | Inicial | (Ya desbloqueada; requisitos a verificar en E2 si se muestra ficha) |
| Elvira Martuuk (`300160`) | Inicial | (Ya desbloqueada; requisitos a verificar en E2 si se muestra ficha) |

- Fuentes usadas en la investigación: `https://edfieldmanual.com/wiki/Unlocking_<Ingeniero>` y `https://raw.githubusercontent.com/uruskan/EliteNexus/main/docs/research/engineering.md`. Las fichas deben citar la URL concreta y fecha de verificación.
- **`EngineerID` verificados en el journal del 2026-12-29:** Liz Ryder `300080`, Felicity Farseer `300100`, Elvira Martuuk `300160`, The Dweller `300180`, Tod McQuinn `300260`; los demás se obtienen de FDevIDs/`engineers.csv` o de `EngineerProgress` real durante E2 (no inventarlos). Los seis ingenieros a pie del snapshot usan IDs `400001+` (p. ej. Jude Navarro `400001`, Domino Green `400002`, Hero Ferrari `400003`, Baltanos `400010`, Eleanor Bresa `400011`, Rosa Dayette `400012`).
- **Estado del snapshot (2026-12-29):** desbloqueados de nave: Tod McQuinn rango 3 con progreso 2 %, The Dweller rango 2 con 77 %, Felicity Farseer rango 3 con 12 %, Elvira Martuuk rango 2 con 97 %. `RankProgress` es entero 0–100. Los otros 6 registros son ingenieros a pie.
- **Pendiente E2:** completar fichas de todos los ingenieros de nave de `blueprints.json` (burbuja y Colonia) y de los referidores; contrastar con journals reales los `EngineerID`. No inventar requisitos no verificados: si falta un dato, dejar el requisito fuera y marcar el ingeniero con `needs_review=1`.

### 5.3 Filtrado de alcance

- El seed del prototipo solo carga `domain=ship` (25 ingenieros de nave). La ingeniería a pie queda fuera de alcance: sus filas `Suit`/`Weapon` y sus ingenieros no se cargan en el catálogo; si aparecen en `EngineerProgress` se guardan como filas sin ficha (`engineer_id=NULL`).
- `region=colonia`: elegible solo con `include_colonia=true`; se muestra como alternativa por defecto.
- Tecnólogos (`@Technology`, `@Merchant`, `@Bartender`, `@Synthesis`), tecnología humana/Guardián, síntesis y desbloqueos (`Type=Unlock`) no son ingenieros del plan.

---

## 6. Estado del comandante (journals locales)

- Ruta por defecto: `%USERPROFILE%\Saved Games\Frontier Developments\Elite Dangerous` (Windows); archivos `Journal.<timestamp>.log` (JSON Lines).
- Eventos usados:
  - `Materials`: snapshot completo por categorías (`Raw`, `Manufactured`, `Encoded`), cada ítem `{Name, Name_Localised?, Count}`. `Name` es la clave en minúsculas.
  - `EngineerProgress`: `Engineers[]` con `{Engineer, EngineerID, Progress?, Rank?, RankProgress?}` o evento individual; `Progress` puede ser `"Unlocked"`, `"Known"`, `"Invited"`, `"Acquainted"`, `"Barred"`; `Rank` 0–5; `RankProgress` entero 0–100. Un evento de subida con `Rank` y sin `Progress` cuenta como `unlocked` (si no había estado previo) o conserva `unlocked`. Acumular el último valor por `EngineerID` y timestamp; los estados `acquainted`/`barred` se guardan pero el motor solo considera desbloqueado `unlocked`.
  - `Loadout`: `Ship`/`ShipType`, `ShipIdent`, `ShipName`, `Modules[]` con `Engineering` (`Engineer`, `EngineerID`, `BlueprintName`, `Level`, `Quality`, `ExperimentalEffect`, `Modifiers`).
- Solo lectura; no se copian journals al repo ni a la nube en el prototipo; los tests usan fixtures anonimizadas (sin nombre real de comandante si se desea).

---

## 7. Licencias y atribución

- **EDEngineer:** MIT. Incluir `LICENSE` y una nota `NOTICE.md` en `engineering/data/edengineer/` indicando origen, versión y hash; no se copia código de EDEngineer, solo datos.
- **EDSY:** formato/URL de compartición documentado por la comunidad; no se copia código de EDSY ni se accede a su web en runtime; usar solo el formato de intercambio.
- **Elite Dangerous:** datos y nombres son propiedad de Frontier Developments; la app es una herramienta comunitaria no oficial; no redistribuye assets del juego.
- **Guías comunitarias de desbloqueo:** se enlazan y se cita la fecha de consulta; los datos factuales se almacenan como curaduría propia.

---

## 8. Procedimiento de actualización del catálogo (fase E2)

1. Desde `engineering/`, ejecutar `.venv\Scripts\python -m app.scripts.refresh_catalog --download` (script de mantenimiento, no incluido en el arranque; ver estructura de paquete en [ARQUITECTURA §3](ARQUITECTURA.md#3-estructura-del-repositorio-propuesta)).
2. Descargar `blueprints.json` y `entryData.json` a `engineering/data/edengineer/`; registrar fecha, URL, commit/tag si se conoce y SHA-256 en `VERSION.json`.
3. Regenerar el seed normalizado (o cargar directamente en una BD temporal) y ejecutar los tests de integridad:
   - toda receta referencia un material existente (con alias aplicado); 104 materiales usados, 0 desconocidos;
   - los conteos esperados del snapshot: 139 materiales, 160 blueprints, 786 grados, 154 experimentales, 25 ingenieros de nave, 550/510 pares de ingenieros;
   - IDs de blueprint/experimental únicos y generados por la regla de slug;
   - todo `blueprint_engineers`/`experimental_engineers` referencia un ingeniero con ficha curada o `needs_review=1`;
   - todo referido existe; todo `material_item` usa clave de `materials`; `commodity` no;
   - los datos de la build dorada (`TA-27K`) producen los totales esperados (41/33/8, etc.).
4. Escribir un resumen de cambios (nuevos/quitar blueprints, experimentales, ingenieros, materiales) y revisar manualmente antes de versionar el seed.
5. Actualizar las fichas curadas si cambian requisitos y anotar `verified_at`.

Sin red en tests: los tests cargan el seed versionado; el script de descarga nunca se ejecuta en CI.
