# Requisitos — Guía de Ingeniería (anexo)

- **Versión:** 0.8 (2026-12-30) — requisitos revisados; E1–E9 implementados
- **Estado:** especificación revisada; E8 completa (incluida ingeniería a pie E8.6) y E9 (rate-limiting, cabeceras de tiempo, gzip, índices y caché ETag) implementadas.
- **Relacionados:** [README del módulo](README.md), [Arquitectura](ARQUITECTURA.md), [Modelo de datos](MODELO_DATOS.md), [API](API.md), [Fuentes](FUENTES_DATOS.md), [Roadmap](ROADMAP.md)

---

## 1. Propósito

Dar al comandante una **guía viva** de ingeniería para una build de nave de Elite Dangerous:

- Importar una build desde EDSY (enlace compartido) o desde JSON/SLEF/journal.
- Cruzarla con el estado real del comandante (inventario de materiales, progreso de ingenieros y loadout) obtenido de los journals locales.
- Decir qué materiales necesita y cuáles le faltan, qué ingeniero debe usar para cada módulo, cuáles debe desbloquear o subir de rango y en qué orden, con sus requisitos y cadenas de referidos.
- Estimar los materiales para subir de rango a los ingenieros implicados (E8.2).

El prototipo es **100 % local y sin autenticación**. La nube (Railway + Supabase) es una fase posterior.

---

## 2. Alcance

### 2.1 Dentro del prototipo local

- Ingeniería de **módulos de nave** (armas, utilidades, núcleo, opcionales).
- Blueprints con grados G1–G5 y efectos experimentales.
- Catálogo de ingenieros de la burbuja y de Colonia (región etiquetada; Colonia excluida por defecto en el plan).
- Cálculo de materiales desde G1 hasta el grado objetivo con el modelo de tiradas a rango 5; opcionalmente (`use_loadout=true`, E8.1) descuenta grados y experimental ya aplicados en la nave activa si el `Loadout` coincide con la build.
- Requisitos de desbloqueo y cadenas de referidos; estado desbloqueado/rango desde `EngineerProgress`.
- Comparación con `Materials` del journal.
- Builds guardadas en SQLite local y planes recalculables bajo demanda.
- UI web local mínima (importar build, ver plan, estado del comandante y catálogo).

### 2.2 Fuera del prototipo

- Autenticación, multiusuario y despliegue cloud (fase E7; ver [Arquitectura](ARQUITECTURA.md)).
- Ingeniería a pie / trajes / armas de Odyssey y sus ingenieros (`domain=on_foot`).
- Modificar el juego, aplicar ingeniería, enviar datos a Frontier/Inara/EDDN ni escribir journals.
- Precios de mercado, rutas comerciales, ubicación exacta en tiempo real de materiales o rutas de farmeo dinámicas (E8.3 añade pistas de origen del catálogo y enlaces externos, no datos en vivo).
- Escritura/exportación a EDSY, Coriolis o Inara.
- Portaaviones, naves de flota o módulos pre-ingenierizados de tecnología humana/Guardián (se ignoran con aviso si no son blueprints de ingeniero estándar).

---

## 3. Actores y casos de uso

- **Actor único:** el comandante (uso personal).
- **UC-01 Importar build desde EDSY:** pegar enlace `https://edsy.org/#/L=...` (o el antiguo `#/I=...`) y obtener la build normalizada.
- **UC-02 Importar build desde JSON/SLEF o `Loadout`:** pegar el JSON exportado de EDSY (`{header, data}` o lista SLEF) o un `Loadout` de journal si el enlace no está disponible.
- **UC-03 Consultar plan de ingeniería:** por cada módulo de la build, ver blueprint, grado, experimental, ingeniero, alternativas y materiales.
- **UC-04 Ver faltantes:** lista agregada de materiales necesarios vs. inventario actual, agrupada por Raw/Manufacturado/Encoded y por grupo.
- **UC-05 Ver ingenieros a desbloquear/subir:** estado actual, rango requerido, cadena de referidos, requisitos de desbloqueo, qué ítems entregar y cuáles faltan.
- **UC-06 Actualizar estado del comandante:** releer journals locales (solo lectura) o importar snapshots JSON; el plan se recalcula.
- **UC-07 Gestionar builds:** listar, abrir, renombrar o borrar builds guardadas.

---

## 4. Requisitos funcionales

### RF-GI-01 — Importación de builds

- Aceptar como mínimo:
  1. **Enlace EDSY actual** `https://edsy.org/#/L=<hash>` con IDs internos de EDSY (nave, módulos, ingeniería y nombres) y **enlace antiguo** `https://edsy.org/#/I=<datos>` con `Loadout` gzip + base64url; tolerar `=`, `%3D`, espacios/saltos de línea y otros bloques del hash.
  2. **SLEF JSON** (`Ship Loadout Exchange Format`, incluido el export `[{header, data}]` de EDSY y `{header, data}` pegado), **JSON exportado de EDSY** (aceptado también como `edsy_url`) y **`Loadout` de journal** (`event: "Loadout"`).
  3. **JSON normalizado** del módulo (p. ej. el resumen de build con secciones `hardpoints`, `utilities`, etc.) solo como formato auxiliar documentado; no es la vía principal.
- El importador debe:
  - validar el formato y devolver errores claros (`400/422`) si no se puede decodificar o no contiene módulos;
  - normalizar cada módulo a símbolo de artículo (`item_symbol`), tipo de blueprint y código de módulo del catálogo (EDEngineer `Type`);
  - extraer por módulo: slot, artículo, tamaño/clase/rating si están, blueprint, grado objetivo y experimental (cuando existan);
  - guardar la build en SQLite y devolver la build normalizada con avisos por módulos no reconocidos;
  - registrar la procedencia (`source_format`, hash/url, fecha) sin guardar secretos.
- El parseo de EDSY es **tolerante a versión**: si el formato cambia, el fallback es pegar SLEF/JSON. La build no debe perderse por un módulo desconocido (se guarda y se marca `unmatched`).

### RF-GI-02 — Catálogo de ingeniería

- Cargar y versionar:
  - blueprints por tipo de módulo, grados 1–5 y sus ingredientes;
  - efectos experimentales por tipo de módulo y sus ingredientes;
  - ingenieros que ofrecen cada blueprint/grado y el grado máximo por ingeniero;
  - ingenieros: nombre, ID de juego (`EngineerID`), `journal_name` si difiere, sistema, base, región (burbuja/Colonia), dominio, `needs_review`, fuentes y fecha de verificación;
  - requisitos de desbloqueo y relaciones de referido (`referrer`).
- El catálogo se sirve **sin red** desde el seed del repo. La actualización es un script explícito (fase E2) que descarga EDEngineer, fija versión/hash y regenera el seed.
- El seed del prototipo es **solo de naves**: 139 materiales (28 Raw, 64 Manufactured, 47 Encoded), 160 blueprints, 786 grados, 154 experimentales y 25 ingenieros de nave (burbuja y Colonia) del snapshot 2026-12-29. La ingeniería a pie (Odyssey), la síntesis, la tecnología humana/Guardián y los tecnólogos `@...` se excluyen del catálogo de plan; si aparecen ingenieros a pie en `EngineerProgress`, se guardan sin ficha (`engineer_id=NULL`).
- Los ingenieros de Colonia se muestran como alternativas; por defecto no se seleccionan (`include_colonia=false`). Los ingenieros de nave sin ficha curada se cargan con `needs_review=1` y aviso.

### RF-GI-03 — Selección de ingeniero por módulo

- Para cada módulo ingenierizado de la build:
  - resolver el blueprint y el grado objetivo;
  - hallar los ingenieros elegibles: deben ofrecer el blueprint hasta el grado objetivo (`blueprint_engineers.max_grade >= target_grade`) y, si la build pide experimental, estar en `experimental_engineers` de ese experimental del mismo `module_type`;
  - elegir uno principal con preferencia determinista: (1) ya desbloqueado, (2) `rank_ok` (rango actual suficiente), (3) mayor rango actual, (4) burbuja antes que Colonia, (5) orden alfabético estable; con `include_colonia=false` los de Colonia no pueden ser principales;
  - listar como alternativas al resto de ingenieros elegibles con su estado, rango y región (incluidos los de Colonia, marcados como tales).
- Si el ingeniero declarado en la build es elegible (grado y experimental) se respeta; si no lo es, se elige el mejor elegible y se emite aviso. Si no hay ningún ingeniero elegible, el módulo queda con advertencia y sin una asignación válida.
- Si el ingeniero principal está bloqueado, el plan incluye su cadena de desbloqueo (RF-GI-05). El rango necesario por módulo es `rank_required = target_grade` (mínimo 1; estar desbloqueado ya da acceso a G1; G5 exige rango 5); por ingeniero es el máximo grado objetivo de sus módulos. Si el rango actual es menor, indicar `rank_required` y que hay que subirlo.
- Efecto experimental: se aplica con el ingeniero elegido para el blueprint y solo si cumple `experimental_engineers`; si el experimental no existe para ese `module_type`, o ningún ingeniero elegible lo ofrece, devolver aviso, no asignar experimental y no sumar sus ingredientes.
- Si el módulo tiene ingeniería en la build pero el artículo no se reconoce o el blueprint/experimental no está en catálogo, marcar `warnings`/`unmatched` y seguir con el resto.

### RF-GI-04 — Cálculo de materiales del plan

- Modelo de tiradas por defecto: ingeniero en **rango 5**; para aplicar un grado `g` se necesitan `g` tiradas (G1=1, G2=2, G3=3, G4=4, G5=5). Por defecto se asume construcción **desde G1** hasta el grado objetivo: un módulo a G5 recorre G1–G5; uno a G1 solo G1. Con `use_loadout=true` (E8.1), si el `Loadout` de la nave activa coincide con la build, un módulo emparejado parte de su `current_grade` y solo recorre los grados superiores.
- Cada tirada consume los ingredientes de la fila `(blueprint, grado)`; un experimental consume sus ingredientes **una vez por módulo**, salvo que el módulo activo ya tenga aplicado ese mismo experimental (E8.1).
- Un módulo cuyo grado actual ya alcanza el objetivo y cuyo experimental objetivo ya está aplicado (o no se pide) queda `satisfied=true`: no requiere ingeniero, tiradas ni materiales. Si el grado ya alcanza pero falta o difiere el experimental, solo se cobran los materiales experimentales.
- Agregar por módulo y en total; distinguir Raw, Manufacturado y Encoded; conservar desglose por blueprint/módulo y por tipo de material.
- Comparar totales con el inventario actual (`Materials`):
  - `needed`, `have`, `missing = max(0, needed - have)`, `covered = have >= needed`;
  - no restar dos veces el mismo material entre módulos: el agregado se compara una sola vez contra el inventario (el inventario es un pool común);
  - mostrar también los materiales ya cubiertos.
- Los ingredientes de desbloqueo que sean **materiales/datos** (p. ej. 50 Classified Scan Databanks) se comparan también con el inventario y se listan aparte (`unlock_materials`), sin mezclarse con los del plan de ingeniería.
- Los ingredientes de desbloqueo que sean **mercancías** (Landmines, Fujin Tea, etc.) no existen en `Materials`; se muestran como compra/minado/entrega con cantidad y se marcan como no verificables automáticamente.
- Estimar aparte los materiales para **subir de rango** a los ingenieros con subida pendiente (E8.2): se devuelven en `rank_upgrades`, separados de `materials` y `unlock_materials`, con inventario/gap propios y sin modificar el inventario ni el contrato E8.1. La estimación es orientativa (modelo `low_grade`, ver RN-GI-07).
- Los cálculos deben ser reproducibles y deterministas; el redondeo de créditos (si se incluye) es informativo.

### RF-GI-05 — Ingenieros a desbloquear, requisitos y cadenas

- Estado actual del comandante desde `EngineerProgress`:
  - `unlocked` (Progress `Unlocked`), `known`/`invited`/`acquainted`/`barred` según datos, `unknown` si no aparece; solo `unlocked` cuenta como desbloqueado en el plan;
  - `rank` (0–5) y `rank_progress` (0–100 de `RankProgress`, entero; el umbral de referido se expresa en porcentaje: 3 + 1/3 = `33.34`);
  - un evento de subida con `Rank` sin `Progress` cuenta como `unlocked` si no había estado previo (o conserva `unlocked`); el estado se acumula por `EngineerID` con el timestamp más reciente.
- Para cada ingeniero requerido por la build y no desbloqueado (o con rango insuficiente / referido pendiente):
  - mostrar el rango necesario y el actual; `rank_required` por ingeniero = máximo grado objetivo de sus módulos (`null` si solo es referidor); `rank_ok` = desbloqueado y (`rank_required <= 1` o `rank >= rank_required`);
  - resolver restricciones de **referido** transitivamente: si el ingeniero A requiere que B esté en rango 3 + 1/3, incluir B y, si B a su vez requiere C, incluir C. Un referidor está listo si está desbloqueado y (`rank > 3` o (`rank == 3` y `rank_progress >= 33.34`)); si está desbloqueado pero no listo (p. ej. The Dweller rango 2, 77 %; Tod McQuinn rango 3, 2 %), mostrar el paso de subida de rango. En el caso dorado The Dweller necesita rango 3 y 33.34 % para invitar a Lei Cheung; Tod necesita rango 5 para sus propios G5 (al superar rango 3 también queda listo para invitar a Selene);
  - listar requisitos de desbloqueo: rango de exploración/combate/comercio, reputación con facción, permiso de sistema, mercancías/materiales a entregar, actividades (minar 500 t, visitar 50 mercados, bonos, distancia, etc.), con cantidad necesaria y estado `have/missing` cuando sea detectable desde journals y `manual_check` cuando no;
  - incluir enlaces/fuente y `verified_at` del dato.
- Si el requisito es un material/dato, comparar con `Materials` (p. ej. Ram Tah 50 Classified Scan Databanks: have 12 → missing 38; es el único `material_item` del caso dorado). Si es mercancía, indicar que no es inventariable por `Materials`, con `have=null`/`missing=null` y `manual_check` (Landmines 200, Kamitra Cigars 50, Fujin Tea 50, Painite 10 minado, Lavian Brandy 50, Gold 200).
- Devolver una lista global `engineers` y un orden recomendado (`unlock_order`) que respete dependencias (primero los referidores, luego los referidos) y **excluya a los ya desbloqueados**; la cadena completa de cada ingeniero (`unlock_chain`) sí incluye a los referidores ya desbloqueados.
- No afirmar que un requisito no detectable está cumplido: mostrarlo como "verificar manualmente".
- La estimación de materiales para subir de rango se devuelve aparte en `rank_upgrades` (RF-GI-04 y RN-GI-07), no dentro de `engineers[]`.

### RF-GI-06 — Estado del comandante

- En local, leer en **solo lectura** los journals de Elite Dangerous (por defecto `%USERPROFILE%\Saved Games\Frontier Developments\Elite Dangerous`, configurable):
  - `Materials`: último evento completo (Raw/Manufactured/Encoded).
  - `EngineerProgress`: acumular el último estado por `EngineerID` (los eventos pueden venir en lista o individuales y repetirse; conservar el más reciente por timestamp).
  - `Loadout`: último loadout activo (última nave usada), con `Ship`/`ShipType`, `ShipIdent`, `ShipName`, modules y `Engineering`.
  - Timestamps de cada snapshot y del último evento relevante.
- Soportar además **importación manual de snapshots JSON** (p. ej. `Materials`, `EngineerProgress`, `Loadout` pegados o subidos) para pruebas y portabilidad; en prototipo local ambos caminos son válidos.
- En la nube, el agente `engineering-sync` puede recibir opcionalmente un perfil CAPI/EDMC JSON (`--capi-profile`) para usar su `Loadout` junto con los materiales e ingenieros de los journals locales; no se manejan tokens OAuth ni se llama a Frontier (E8.4).
- Exponer estado derivado: materiales (solo los presentes en journal; el resto se asume 0), ingenieros, nave activa. Si no hay datos, indicar "sin datos" y no inventar valores.
- La UI muestra la antigüedad de cada dato; recalcular el plan al refrescar.

### RF-GI-07 — Builds y planes

- Guardar builds con identificador, nombre, nave, procedencia y módulos normalizados.
- Permitir listar, abrir, renombrar y borrar builds.
- `GET plan` recalcula bajo demanda con el snapshot actual y parámetros (`include_colonia`, modelo de tiradas); devuelve `assumptions` con timestamps de los datos usados.
- Un plan debe incluir siempre: módulos con su ingeniería, ingenieros necesarios con estado y requisitos, materiales totales con faltantes, cubiertos, materiales de desbloqueo, estimación de subida de rangos (`rank_upgrades`) y avisos.
- Las builds guardadas no dependen del snapshot: si se actualiza el inventario, el mismo plan cambia.

### RF-GI-08 — Interfaz web local

- Servida por el propio backend del módulo en `http://127.0.0.1:8788` (build estático servido por FastAPI, igual que el MVP local).
- Vistas mínimas:
  1. **Importar / builds:** pegar enlace EDSY o JSON, nombre opcional, lista de builds guardadas.
  2. **Plan:** por módulo (blueprint, grado, experimental, ingeniero, estado/rango, alternativas); resumen de ingenieros y cadenas; tablas de materiales (necesario/tengo/falta) y cubiertos; materiales para subir rangos; avisos/unmatched; índice lateral y secciones plegables; barra de progreso del build; exportación de la lista de materiales a CSV/JSON (E8.7); aviso cuando el inventario cubre todos los materiales de la build (E8.8); y comparación con otra build (E8.5): materiales combinados con faltantes, compartidos/exclusivos e ingenieros únicos. Cada material muestra su origen (E8.3) y enlaces externos a farmeo y traders.
  3. **Estado del comandante:** fecha de `Materials`/`EngineerProgress`/`Loadout`, botón "releer journals", importar JSON, nave activa.
  4. **Catálogo/ajustes:** ruta de journals, incluir Colonia (off por defecto), número de blueprints/ingenieros cargados, versión del seed.
- Sin librerías de UI externas obligatorias: React + TypeScript + Vite, cliente `fetch` tipado y estilos propios (misma línea del MVP).
- Errores del backend visibles con su mensaje; estados vacíos claros.

### RF-GI-09 — Catálogo y datos de desbloqueo (administración local)

- El seed se genera desde archivos versionados (`engineering/data/...`) y se carga en SQLite en el primer arranque si la BD está vacía, o al ejecutar `POST /api/catalog/refresh` (relee seed local; no red).
- Un script de mantenimiento (fase E2) descarga EDEngineer, calcula hash, regenera tablas de blueprints/materiales y reporta diferencias; los datos curados de ingenieros se revisan a mano con `verified_at`.
- La UI de diagnóstico muestra versión/hash del seed y avisos si faltan materiales referenciados por recetas.

---

## 5. Requisitos no funcionales

| ID | Requisito |
|---|---|
| RNF-GI-01 | **Local-first y offline:** el prototipo funciona sin Internet una vez cargado el seed; tests sin red. |
| RNF-GI-02 | **Aislamiento:** servicio y SQLite propios (`127.0.0.1:8788`, `%LOCALAPPDATA%\EliteTradePlanner\engineering\`); no toca la BD ni los endpoints del MVP local. |
| RNF-GI-03 | **Seguridad local:** bind solo loopback, sin CORS abierto, límites de tamaño de import, journals en solo lectura, sin secretos ni tokens en el prototipo. |
| RNF-GI-04 | **Rendimiento:** import de build < 2 s; cálculo de plan < 500 ms con catálogo cargado; UI responde < 1 s en local. |
| RNF-GI-05 | **Determinismo:** mismos datos de entrada y snapshot producen exactamente el mismo plan (orden de listas estable). |
| RNF-GI-06 | **Trazabilidad:** cada plan incluye `assumptions` (snapshot, modelo de tiradas, región) y cada dato curado su fuente/fecha. |
| RNF-GI-07 | **Pruebas:** unitarias de decodificación EDSY, normalización, tiradas, cadenas de desbloqueo y agregación; test dorado con la build `TA-27K`; fixtures sin red. |
| RNF-GI-08 | **Mantenibilidad:** Python 3.13+, FastAPI, Pydantic v2, SQLite con migraciones SQL; TypeScript estricto en frontend; lint con Ruff/oxlint. |
| RNF-GI-09 | **Portabilidad a la nube:** el esquema y la lógica se diseñan compatibles con Postgres/Supabase y auth posterior sin reescribir el motor. |
| RNF-GI-10 | **Legalidad:** atribución de EDEngineer (MIT) y aviso de datos de Elite Dangerous; sin redistribuir assets del juego. |

---

## 6. Reglas de negocio

### RN-GI-01 — Tiradas y grados

- Con ingeniero en rango 5: aplicar grado `g` requiere `g` tiradas; completar G1→G5 requiere 15 tiradas.
- Cada tirada de grado `g` consume los ingredientes de la fila `g` del blueprint.
- Si en el futuro se modelan rangos menores, las tiradas por grado aumentan (hasta 5 por grado a rango 1); no es necesario para el MVP si se asume rango 5.
- Por defecto se calcula desde G1. Con `use_loadout=true` (E8.1), un módulo que ya tiene grado `g0` en la nave activa y se quiere dejar en `g` (g > g0) calcula solo `g0+1..g`; si el blueprint/artículo no coincide no hay descuento. El grado de partida real por módulo se expone como `current_grade`.
- Los experimentales se consumen una vez por módulo, no por tirada, y no se vuelven a cobrar si el módulo activo ya tiene el mismo experimental.

### RN-GI-02 — Disponibilidad por ingeniero

- Un ingeniero puede ofrecer un blueprint solo hasta cierto grado (`max_grade`); para el grado objetivo solo son elegibles los que lo alcanzan. Si hay experimental, también debe estar en `experimental_engineers`.
- El rango máximo de un ingeniero es 5; desbloquearlo da acceso a G1. Para aplicar grado `g` se requiere rango ≥ `g` (rango 5 para G5); para G1 basta con estar desbloqueado.
- Referido: un ingeniero invita a otro cuando está desbloqueado y en rango 3 con al menos 1/3 de progreso hacia el rango 4 (`rank == 3 y rank_progress >= 33.34`; en porcentaje 0–100; si `rank > 3` también está listo). Mostrar rango y porcentaje actuales. El umbral usa `33.34` de forma conservadora para absorber el redondeo del journal.
- Región: los ingenieros de Colonia no se eligen por defecto; aparecen como alternativa con aviso.

### RN-GI-03 — Agregación de materiales

- `need[clave] = Σ_módulos Σ_grados (tiradas[grado] × cantidad[grado, clave]) + Σ_experimentales (cantidad[experimental, clave])`.
- `missing = max(0, need − have)`; `have` es el contador de `Materials` del último snapshot (0 si no aparece).
- No se descuentan materiales entre planes ni se muta el inventario.
- Los materiales de desbloqueo de ingenieros (`material_item`) se calculan aparte y no se suman al total de ingeniería; las mercancías (`commodity`) van en otra lista y no se comparan con `Materials`. `unlock_materials_missing` cuenta solo `material_item` con faltante (en el caso dorado: 1, `scandatabanks` 50 con 12 → 38).

### RN-GI-04 — Normalización de nombres

- Clave canónica de material: símbolo del journal/EDEngineer en minúsculas sin espacios ni símbolos (`nickel`, `shieldpatternanalysis`, `modifiedembeddedfirmware`).
- Alias conocidos EDEngineer `FormattedName` → clave del journal (10 alias no identidad; ver [FUENTES_DATOS §4](FUENTES_DATOS.md#4-alias-de-materiales)). Las recetas referencian `Ingredients[].Name` (inglés) y se resuelven por `entryData` → `FormattedName` → alias.
- Blueprints y experimentales usan alias contextuales por `(module_type, alias_key)` porque el `BlueprintName` del journal es genérico por tipo de módulo; los IDs del catálogo incluyen el tipo de módulo (`multi-cannon-auto-loader`).
- Nombre visible: español del journal (`Name_Localised`) si existe; si no, nombre en inglés del catálogo. Nunca usar el nombre localizado como clave.

### RN-GI-05 — Estado y faltantes de desbloqueo

- Si `EngineerProgress` no contiene al ingeniero, el estado es `unknown` y el plan asume que hay que verificar/desbloquear (no asume desbloqueado).
- Requisitos detectables desde journals: estado/rank/rank_progress de ingenieros (incluida la readiness de referido) y contadores de materiales. El resto (rangos de actividad, reputación, permisos, mercados visitados, distancia, minería, bonos) se muestra como requisito a verificar manualmente.
- Las mercancías de desbloqueo nunca se comparan con `Materials`; se muestran como cantidad a entregar con `have=null`/`missing=null` y `status="manual_check"`.
- Los estados `acquainted` y `barred` se muestran tal cual y no se consideran desbloqueados.

### RN-GI-06 — Importación de build

- El grado objetivo de un módulo es el grado indicado en la build; si no hay ingeniería, el módulo no entra en el plan (solo informativo).
- Un efecto experimental sin blueprint de ingeniería (o en un módulo sin ingeniería) se marca como inconsistencia de la build y no se suman sus ingredientes.
- Si la build no declara ingeniero, el plan lo elige (RF-GI-03); si lo declara, se respeta solo si es elegible (grado y experimental) y se ofrecen alternativas.
- Por defecto el grado objetivo se calcula desde G1. Con `use_loadout=true` (E8.1), el `Loadout` del journal reduce grados y experimental ya aplicados solo si la nave activa coincide con la build y cada módulo coincide por slot/artículo/blueprint; si falta el `Loadout` o es de otra nave, se avisa y se calcula desde G1.

### RN-GI-07 — Estimación de subida de rangos (E8.2)

- Modelo `low_grade`: cada salto de rango se cubre con 3 modificaciones G1; las tiradas de una modificación G1 son `5 - (rank - 1)` (rango 1 → 5 tiradas, rango 2 → 4, rango 3 → 3, rango 4 → 2, rango 5 → 1). El progreso porcentual necesario se convierte en modificaciones con redondeo hacia arriba (`max(1, ceil(fracción × 3 - 0.01))`). La estimación es orientativa: la reputación exacta por tirada no está publicada y se declara en `rank_upgrades.assumption`.
- Solo entran ingenieros de `engineers[]` con subida pendiente: motivo `direct` si su rango actual es menor que el máximo grado objetivo de sus módulos (si ese máximo es ≥ 2) y `referral` si no está listo para referir (referido) o su rango es menor que el exigido. Si el ingeniero no está desbloqueado o no tiene rango conocido, se asume rango inicial 1 y progreso 0 (`assumed_start_rank=true`).
- Para cada ingeniero se elige como blueprint de subida el **G1 más barato** que ofrece (`max_grade ≥ 1`): menor coste ponderado por rareza (`VeryCommon` 1, `Common` 2, `Standard` 3, `Rare` 5, `VeryRare` 8), luego menor cantidad total, menor número de ingredientes y ID estable. Los materiales son los ingredientes G1 de ese blueprint × tiradas totales; si no hay blueprint G1, se emite aviso y no se estiman materiales.
- La agregación `rank_upgrades.totals` se compara una sola vez contra el inventario actual (`have`, `missing = max(0, needed - have)`, `covered`) y lista los `engineers` que consumen cada material; `rank_upgrades.covered`, `by_kind` y `summary` resumen el total. No se mezcla con `materials` ni `unlock_materials` ni muta el inventario.
- `rank_upgrades` es un objeto de primer nivel independiente de `assumptions` y `summary`; si no hay subidas pendientes, devuelve `engineers=[]`, `totals=[]` y resumen a cero (por ejemplo, con `use_loadout=true` y todos los módulos satisfechos).

---

## 7. Criterios de aceptación del prototipo local

1. `GET /api/health` responde en `127.0.0.1:8788` y el frontend local carga sin errores; el servicio no escucha en interfaces no loopback.
2. El catálogo se carga desde el seed sin red con los conteos del snapshot 2026-12-29: **139 materiales** (28 Raw, 64 Manufactured, 47 Encoded), **160 blueprints**, **786 grados**, **154 experimentales**, **25 ingenieros de nave** (burbuja y Colonia), 550 pares `blueprint_engineers` y 510 `experimental_engineers`, con conteos visibles y 0 recetas con materiales desconocidos.
3. Importar el enlace EDSY de una build real (fixture validado) o su SLEF/JSON crea una build con módulos, grados y experimentales normalizados (IDs `multi-cannon-overcharged-weapon`, `multi-cannon-auto-loader`, ...); un módulo desconocido produce aviso, no pérdida de la build.
4. Para la build de referencia `TA-27K` con el snapshot del 2026-12-29 (materiales e ingenieros congelados como fixture), el plan reporta:
   - `engineered_modules`: 9; `blueprint_groups`: 5 (3× multi-cañón Overcharged G5 + 2 Auto Loader + 1 Corrosive Shell; 2× beam Efficient G5 + 2 Thermal Vent; 2× shield booster Resistance Augmented G5 + 2 Super Capacitor; heat sink Ammo Capacity G1; point defence Lightweight G5);
   - ingenieros directos (`engineers_required`): 4 → Tod McQuinn (desbloqueado, rango 3 con 2 % → necesita rango 5), Broo Tarquin, Didi Vatermann y Ram Tah (bloqueados/unknown); `engineers_total`: 9 (incluye referidores Liz Ryder, Hera Tani, Selene Jean, Lei Cheung y el ya desbloqueado The Dweller); `engineers_locked`: 7; `engineers_rank_insufficient`: 1 (solo Tod entre los directos desbloqueados);
   - **41 tipos necesarios, 33 faltantes, 8 cubiertos**; por categoría: Raw 12/12 tipos (110/104 cantidad necesaria/faltante), Manufactured 24/17 (250/175), Encoded 5/4 (45/33); cifras exactas del informe (p. ej. 15 Modified Embedded Firmware, 10 Imperial Shielding, 15 Zirconium, 32 Conductive Ceramics);
   - `unlock_materials_missing`: 1 (Ram Tah `scandatabanks` 50, have 12, missing 38); las 6 mercancías de desbloqueo (Landmines 200, Kamitra Cigars 50, Fujin Tea 50, Painite 10 minado, Lavian Brandy 50, Gold 200) aparecen aparte como `manual_check`.
5. El plan de desbloqueo muestra las tres cadenas completas (`Liz Ryder → Hera Tani → Broo Tarquin`, `Tod McQuinn → Selene Jean → Didi Vatermann`, `The Dweller → Lei Cheung → Ram Tah`), con requisitos, ítems a entregar y faltantes; `unlock_order` (solo no desbloqueados) es exactamente `["liz-ryder","hera-tani","broo-tarquin","selene-jean","didi-vatermann","lei-cheung","ram-tah"]`; Tod (rango 3, 2 %) y The Dweller (rango 2, 77 %) aparecen con paso de subida para poder referir.
6. Releer journals locales actualiza timestamps y, si cambia el inventario, el plan cambia sin reimportar la build; los estados `acquainted`/`barred`, ingenieros a pie y materiales desconocidos no rompen la ingesta (`45` materiales en el snapshot dorado).
7. Tests unitarios e integración pasan sin red; lint limpio; no hay secretos ni escritura en journals.
8. Un README/operaciones permite arrancar el prototipo desde cero en este equipo con el seed versionado.
9. E8.1: por defecto (`use_loadout=false`) el plan dorado no cambia; con `use_loadout=true` y el `Loadout` de la nave activa coincidente, los módulos ya en objetivo quedan `satisfied` sin ingeniero/materiales, los grados parciales descuentan desde `current_grade`, el experimental ya aplicado no se vuelve a cobrar y un `Loadout` ausente o de otra nave solo añade aviso sin descontar.
10. E8.2: con el snapshot dorado y `use_loadout=false`, `rank_upgrades.summary` da `engineers=9`, `assumed_start_ranks=7`, `modifications=72`, `rolls=268`, `types_needed=6`, `types_missing=6`, `covered=0`; por categoría: raw 4/4 tipos y 196/190 cantidad necesaria/faltante, manufactured 1/1 y 42/42, encoded 1/1 y 30/30. Tod McQuinn parte de rango 3 (2 %) hasta rango 5 (`direct`+`referral`): 6 modificaciones, 15 tiradas, 15 `sulphur` y pasos `(rango 3: 3 mod, 9 tiradas; rango 4: 3 mod, 6 tiradas)` usando `cannon-efficient-weapon`; The Dweller (rango 2, 77 %, `referral`) necesita rango 3 con 33.34 %: 2 modificaciones, 7 tiradas y 7 `sulphur`; Broo Tarquin y Hera Tani (sin rango conocido) se estiman desde rango 1. Totales: `sulphur` 64 (have 0, missing 64) y `nickel` 60 (have 6, missing 54). Al subir Tod a rango 5 y The Dweller a rango 3 con 40 %, y añadir 50 `sulphur` al inventario, quedan 7 ingenieros, 64 modificaciones y 246 tiradas, con `sulphur` cubierto; si Tod baja a rango 1, se estiman 12 modificaciones y 42 tiradas con pasos 1–4.
11. E8.7–E8.8: la exportación CSV/JSON incluye los materiales de ingeniería, desbloqueo y subida de rangos (48 items en el caso dorado); con inventario que cubre todos los materiales del plan se muestra el aviso de inventario completo (y la nota de mercancías manuales si las hay).
12. E8.5: con dos builds y el mismo snapshot, la comparación suma las cantidades de ambas y las descuenta una sola vez del inventario; en el caso de prueba con la build dorada y una segunda build muestra 41 materiales combinados, 34 faltantes, 25 compartidos, 16 exclusivos de la segunda y 9 ingenieros combinados (4 compartidos).
13. E8.3: todos los materiales del catálogo tienen `origin_notes`; el Plan y la exportación CSV/JSON muestran el origen traducido del material (p. ej. Arsenic: «Prospección en superficie · Minería · Recompensa de misión») y enlaces externos de farmeo y traders, sin hacer peticiones de red desde el backend.
14. E8.4: un perfil CAPI/EDMC válido se convierte en un `Loadout` (nave, módulos y su ingeniería); el agente lo combina con materiales e ingenieros de los journals y el payload importado conserva ambos datos. Perfiles sin nave o sin módulos se rechazan con un error claro.

---

## 8. Riesgos y supuestos

- **Formato EDSY no oficial:** el hash `#/I=` es el observado en el cliente de EDSY; puede cambiar. Mitigación: fallback SLEF/JSON, fixtures con enlaces reales y decodificación tolerante.
- **Datos de desbloqueo:** cambian poco, pero la fuente es comunitaria; cada registro lleva `verified_at` y fuente. Requisitos no detectables se marcan como verificación manual.
- **Cobertura de módulos:** el mapeo símbolo de artículo → tipo de blueprint debe cubrir los módulos comunes; los desconocidos se avisan.
- **EDEngineer:** snapshot fijado; la actualización es manual y revisada; se atribuye licencia MIT.
- **Supuesto de rango 5 y estimación de subida:** el cálculo de tiradas del plan asume ingeniero en rango 5 y lo indica en `assumptions`. Los materiales para subir rangos se estiman aparte en `rank_upgrades` con el modelo orientativo `low_grade` (RN-GI-07); no son cifras exactas de juego y no se suman a `materials` ni a `unlock_materials`.
