# API — Guía de Ingeniería (prototipo local)

- **Versión:** 0.13 (2026-12-30) — contrato E1–E9 implementado
- **Base local:** `http://127.0.0.1:8788/api` · **Base nube:** `https://engineering-api-production-fa725732.up.railway.app/api`
- **Autenticación:** ninguna en el prototipo local (bind loopback). En nube, Supabase Auth por enlace mágico (`Authorization: Bearer <access_token>`) en endpoints protegidos y bearer `SYNC_TOKEN` en `POST /api/sync/commander`.
- **Relacionados:** [Requisitos](REQUISITOS.md), [Modelo de datos](MODELO_DATOS.md), [Arquitectura](ARQUITECTURA.md)

> **E8.6/E9:** el catálogo incluye 339 materiales (Odyssey incluidos), 194 blueprints (34 a pie `domain='on_foot'`), 34 ingenieros (9 a pie). `GET /api/materials` y `GET /api/engineers` envían `ETag` y `Cache-Control: private, max-age=60` (aceptan `If-None-Match` → `304`). Todas las rutas `/api/*` aplican rate-limiting por cliente: 120 req/min general y 20 req/min pesado (importar builds, refrescar comandante/catálogo, auth); al excederlo responden `429` con `error.code="RATE_LIMITED"` y cabecera `Retry-After`. Las builds normalizadas a pie usan `item_symbol` `suit`/`weapon`, `ship: "on_foot"` y grado 1.

---

## 0. Convenciones

- JSON UTF-8; fechas ISO 8601 UTC (`2026-12-29T18:58:21Z`).
- Errores uniformes:

```json
{
  "error": {
    "code": "INVALID_IMPORT",
    "message": "No se pudo decodificar el enlace de EDSY.",
    "details": {}
  }
}
```

- Códigos HTTP: `200` OK, `201` creado, `202` aceptado (si hay proceso largo), `400` petición inválida, `404` no encontrado, `409` conflicto, `413` cuerpo demasiado grande, `422` validación, `500` error interno.
- `extra=forbid` en todos los cuerpos Pydantic.
- Orden estable en listas (por claves documentadas).
- Límite de cuerpo de import: 2 MB (`POST /api/commander/import` responde `413 PAYLOAD_TOO_LARGE`; `POST /api/builds/import` mantiene `422 PAYLOAD_TOO_LARGE` sobre el payload). El middleware rechaza cualquier cuerpo mayor de 8 MB con `413 PAYLOAD_TOO_LARGE`.
- Los ejemplos JSON completos usan datos del caso dorado `TA-27K`; donde se indica "extracto" los arrays van recortados por brevedad y el contrato de campos es el mostrado.

### Objetos comunes

```json
// MaterialNeed
{
  "key": "modifiedembeddedfirmware",
  "display_name": "Firmware embebido modificado",
  "display_name_en": "Modified Embedded Firmware",
  "kind": "encoded",
  "group": "EncodedFirmware",
  "rarity": "VeryRare",
  "needed": 15,
  "have": 0,
  "missing": 15,
  "covered": false
}
```

```json
// EngineerStatus
{
  "id": "tod-mcquinn",
  "name": "Tod \"The Blaster\" McQuinn",
  "region": "bubble",
  "domain": "ship",
  "status": "unlocked",        // unlocked | known | invited | acquainted | barred | unknown
  "rank": 3,
  "rank_progress": 2.0,        // 0..100; null si se desconoce
  "referral_ready": false      // unlocked y (rank > 3 o rank == 3 con progreso >= 33.34); null si no hay datos
}
```

---

## 1. Salud y diagnóstico

### `GET /api/health`

Respuesta `200`:

```json
{
  "status": "ok",
  "service": "engineering-guide",
  "version": "0.1.0",
  "db": "ok",
  "catalog": {"loaded": true, "blueprints": 160, "engineers": 25, "materials": 139},
  "journal_dir": {
    "path": "C:\\Users\\...\\Elite Dangerous",
    "configured": true,
    "readable": true
  }
}
```

> Cifras de catálogo esperadas con el seed 2026-12-29 (solo ingeniería de naves). `catalog.loaded=false` y contadores `0` si aún no se ha cargado el seed. En modo nube, `journal_dir` es siempre `{"path": null, "configured": false, "readable": false}` y no se exponen rutas locales.

### `GET /api/auth/config` (E7, público)

Respuesta `200` en local: `{"mode": "local"}`. En nube: `{"mode": "cloud", "supabase_url": "https://<ref>.supabase.co", "supabase_anon_key": "<anon>"}`. Solo expone la clave pública anónima; nunca `service_role`.

### `GET /api/me` (E7, protegido en nube)

Local: `{"mode": "local", "user": null}`. Nube: `{"mode": "cloud", "user": {"id": "<uuid>", "email": "<correo>"}}`; sin bearer o con token inválido responde `401 UNAUTHORIZED`.

### `GET /api/diagnostics`

En local devuelve contadores de BD (builds, snapshots, materiales), último error del lector de journals, versión/hash del seed y avisos de catálogo. En nube requiere sesión, oculta `journal_dir`/`last_error` locales y solo cuenta los datos del usuario autenticado (RLS). No incluye secretos ni rutas completas de usuario.

`journals.last_error` es `null` si no hay error pendiente o un objeto `{"code": "JOURNAL_DIR_NOT_FOUND", "message": "La carpeta de journals no existe", "at": "2026-12-29T23:10:00Z"}`. Se actualiza en cada `POST /api/commander/refresh` fallido y se limpia tras un refresh correcto; el mensaje no incluye la ruta ni datos del journal.

---

## 2. Catálogo

### `GET /api/catalog/status`

Respuesta `200`:

```json
{
  "sources": [
    {"source": "edengineer", "version": "2cadd66d19509221ea2e5c2c132b8f04dc8167c8", "sha256": "...", "imported_at": "2026-12-29T21:00:00Z"},
    {"source": "curated_engineers", "version": "2026-12-29", "sha256": "...", "imported_at": "2026-12-29T21:00:00Z"}
  ],
  "counts": {
    "materials": 139,
    "blueprints": 160,
    "blueprint_grades": 786,
    "experimentals": 154,
    "engineers": 25,
    "module_mappings": 935
  },
  "warnings": [],
  "catalog_version": "2026-12-29",
  "catalog_sha256": "...",
  "catalog_imported_at": "2026-12-29T21:00:00Z"
}
```

> `materials`=139 (28 Raw + 64 Manufactured + 47 Encoded), `blueprints`=160, `blueprint_grades`=786 filas, `experimentals`=154, `engineers`=25 de nave y `module_mappings`=935 símbolos curados (38 tipos de blueprint cubiertos). El seed del prototipo no carga ingenieros a pie ni tecnología/síntesis.

### `POST /api/catalog/refresh`

Relee el seed local y recarga las tablas de catálogo en una transacción. **No** descarga de Internet en el prototipo (la descarga es un script de mantenimiento, ver [FUENTES_DATOS](FUENTES_DATOS.md)).

Cuerpo: `{}` o `{"source":"bundled"}`. Respuesta `200`: mismo esquema que `GET /api/catalog/status` más `"reloaded": true`.

- La recarga hace upsert por IDs estables del catálogo; no regenera IDs de blueprints/experimentales/ingenieros.
- Si un ID referenciado por `build_modules` o `plan_runs` fuese a desaparecer del nuevo seed, la recarga se aborta con `409 CATALOG_REFRESH_CONFLICT` y `details.missing_ids`; no se rompen FKs.

### `GET /api/materials`

Lista de materiales y datos (`key`, `display_name`, `display_name_en`, `kind`, `group`, `rarity`, `origin_notes`). `origin_notes` contiene las pistas de origen de EDEngineer (`OriginDetails`) separadas por `; `, sin traducir (la UI las traduce). Útil para pruebas y UI; opcional en el MVP de UI.

### `GET /api/engineers`

Lista de ingenieros con estado del comandante (si hay snapshot), región, dominio y rango ofrecido por blueprint. El seed del prototipo solo contiene ingenieros `domain="ship"` (burbuja y Colonia); no hay parámetro para ingenieros a pie.

### `GET /api/engineers/{id}`

Detalle de un ingeniero:

```json
{
  "engineer": {
    "id": "ram-tah",
    "name": "Ram Tah",
    "system": "Meene",
    "station": "Phoenix Base",
    "region": "bubble",
    "domain": "ship",
    "source_url": "https://edfieldmanual.com/wiki/Unlocking_Ram_Tah",
    "verified_at": "2026-12-29"
  },
  "status": {"status": "unknown", "rank": null, "rank_progress": null},
  "referral": {"referrer_id": "lei-cheung", "rank_required": 3, "rank_progress_required": 33.34},
  "requirements": [
    {"kind": "activity_rank", "target": "exploration", "value": "Surveyor", "auto_detectable": false},
    {"kind": "material_item", "item_key": "scandatabanks", "item_name": "Classified Scan Databanks", "quantity": 50, "have": 12, "missing": 38, "auto_detectable": true}
  ],
  "blueprints": [
    {"blueprint_id": "heat-sink-launcher-ammo-capacity", "module_type": "Heat Sink Launcher", "name": "Ammo Capacity", "max_grade": 1},
    {"blueprint_id": "point-defence-lightweight", "module_type": "Point Defence", "name": "Lightweight", "max_grade": 5}
  ]
}
```

`404 ENGINEER_NOT_FOUND` si no existe.

---

## 3. Importación y builds

### `POST /api/builds/import`

Importa una build desde EDSY, SLEF, `Loadout` de journal o JSON normalizado, la normaliza y la persiste.

Cuerpo:

```json
{
  "name": "Krait mk ii ingenieriz",
  "source_format": "edsy_url",     // edsy_url | slef | journal_loadout | normalized
  "payload": "https://edsy.org/#/L=..." // string para url; objeto JSON para el resto
}
```

- `edsy_url`: `payload` puede ser la URL completa (formato actual `#/L=...` o antiguo `#/I=...`), el fragmento, o el JSON exportado de EDSY (`{header, data}` / lista SLEF) como cadena; se aceptan `=`, `%3D`, base64url y base64 estándar; gzip → JSON `Loadout`/SLEF.
- `slef`: objeto `Loadout`/SLEF, envoltorio `{header, data}` o lista `[{header, data}]`; si `header.appName` es `EDSY` se normalizan los símbolos FDev.
- `journal_loadout`: evento `Loadout` completo del journal.
- `normalized`: JSON normalizado documentado en [FUENTES_DATOS §3.4](FUENTES_DATOS.md#34-json-normalizado-auxiliar) (el formato del resumen de build; solo auxiliar).

Respuesta `201`:

```json
{
  "build": {
    "id": 1,
    "name": "Krait mk ii ingenieriz",
    "ship_type": "krait_mkii",
    "ship_ident": "TA-27K",
    "ship_name": "Krait mk ii ingenieriz",
    "source_format": "edsy_url",
    "created_at": "2026-12-29T21:10:00Z",
    "modules": [
      {
        "slot": "LargeHardpoint1",
        "item_symbol": "hpt_multicannon_fixed_large",
        "module_type": "Multi-cannon",
        "display_name": "Multi-cannon 3C/F",
        "size": 3,
        "class": null,
        "rating": "C",
        "engineering": {
          "blueprint_id": "multi-cannon-overcharged-weapon",
          "blueprint_name": "Overcharged Weapon",
          "target_grade": 5,
          "experimental_id": "multi-cannon-auto-loader",
          "experimental_name": "Auto Loader",
          "declared_engineer_id": null
        },
        "unmatched_reason": null
      }
    ],
    "warnings": [],
    "unmatched": []
  }
}
```

Errores: `400 INVALID_URL`, `400 INVALID_PAYLOAD`, `422 UNSUPPORTED_FORMAT`, `422 EMPTY_BUILD`, `422 PAYLOAD_TOO_LARGE`.

### `GET /api/builds`

Respuesta `200`: `{"builds":[{"id","name","ship_type","ship_ident","source_format","modules_count","engineered_count","created_at","updated_at"}]}`. `modules_count` cuenta todos los módulos guardados y `engineered_count` los que tienen `engineered=1`.

### `GET /api/builds/{id}`

Respuesta `200`: misma forma que `build` del import. `404 BUILD_NOT_FOUND`.

### `PATCH /api/builds/{id}`

Renombra: `{"name": "nuevo nombre"}`. Respuesta `200` con la build.

### `DELETE /api/builds/{id}`

Respuesta `204` (sin cuerpo). `404 BUILD_NOT_FOUND`.

---

## 4. Estado del comandante

### `GET /api/commander/state`

Devuelve el último snapshot. Si no hay ninguno, `200` con `{"snapshot": null}`.

```json
{
  "snapshot": {
    "id": 3,
    "captured_at": "2026-12-29T21:05:00Z",
    "source": "journals",
    "journal_dir": "C:\\Users\\DeadW\\Saved Games\\Frontier Developments\\Elite Dangerous",
    "materials_at": "2026-12-29T18:58:21Z",
    "engineers_at": "2026-12-29T18:58:23Z",
    "loadout_at": "2026-12-29T20:54:55Z",
    "active_ship": {"ship_type": "krait_mkii", "ident": "TA-27K", "name": "Krait mk ii ingenieriz"},
    "materials_count": 45,
    "engineers_count": 10,
    "engineers": [
      {"engineer_id": "felicity-farseer", "ed_id": 300100, "name": "Felicity Farseer", "status": "unlocked", "rank": 3, "rank_progress": 12, "raw_progress": "Unlocked", "in_catalog": true},
      {"engineer_id": "elvira-martuuk", "ed_id": 300160, "name": "Elvira Martuuk", "status": "unlocked", "rank": 2, "rank_progress": 97, "raw_progress": "Unlocked", "in_catalog": true}
    ]
  }
}
```

Notas:
- `engineers` es un extracto aquí: en el snapshot dorado tiene 10 filas (4 ingenieros de nave desbloqueados + 6 a pie). Incluye todo lo que aparece en `EngineerProgress`; los ausentes se consideran `unknown` en el plan. Los ingenieros a pie o sin ficha llevan `in_catalog=false` y `engineer_id=null` conservando `ed_id`/`name`.
- `status` mapea `Progress`: `Unlocked`, `Known`, `Invited`, `Acquainted`, `Barred`; el plan solo considera `unlocked` como desbloqueado.
- `source`: `journals` | `upload` | `api`.

### `POST /api/commander/refresh`

Relee los journals locales (solo lectura) y crea un snapshot nuevo. Cuerpo opcional: `{"journal_dir": "D:\\...\\Elite Dangerous"}`: la ruta sobrescribe **solo esta llamada** (se valida que exista y sea legible); para cambiarla de forma persistente se usa `PUT /api/settings`. Respuesta `201` igual a `GET /api/commander/state` (con `snapshot.id` nuevo) más `"refreshed": true`.

Errores: `400 JOURNAL_DIR_NOT_FOUND`, `400 JOURNAL_DIR_NOT_READABLE`, `422 NO_JOURNAL_DATA`. Un refresh fallido guarda el error en `journals.last_error` de `/api/diagnostics`; uno correcto lo limpia.

### `POST /api/commander/import`

Importa snapshots manuales (para pruebas o portabilidad). Acepta un objeto con eventos de journal (cualquiera de los tres, al menos uno) o una lista de eventos de journal:

```json
{
  "materials": {
    "event": "Materials",
    "timestamp": "2026-12-29T18:58:21Z",
    "Raw": [{"Name": "nickel", "Name_Localised": "Níquel", "Count": 6}],
    "Manufactured": [{"Name": "focuscrystals", "Name_Localised": "Cristales de enfoque", "Count": 21}],
    "Encoded": [{"Name": "scandatabanks", "Name_Localised": "Datos de escáner clasificados", "Count": 12}]
  },
  "engineer_progress": {
    "event": "EngineerProgress",
    "timestamp": "2026-12-29T18:58:23Z",
    "Engineers": [
      {"Engineer": "Felicity Farseer", "EngineerID": 300100, "Progress": "Unlocked", "Rank": 3, "RankProgress": 12}
    ]
  },
  "loadout": {
    "event": "Loadout",
    "timestamp": "2026-12-29T20:54:55Z",
    "Ship": "krait_mkii", "ShipIdent": "TA-27K", "ShipName": "...",
    "Modules": [{"Slot": "LargeHardpoint1", "Item": "hpt_multicannon_fixed_large"}]
  }
}
```

- Alternativa: `{"events": [ ...eventos crudos... ]}` o directamente un array JSON de eventos (`Materials`, `EngineerProgress` lista/individual, `Loadout`). Se procesan en orden y gana el timestamp más reciente por tipo; los eventos desconocidos se ignoran.
- Si un evento no es un objeto con `event` válido → `422 INVALID_EVENT`; si no hay ningún evento aprovechable → `422 EMPTY_SNAPSHOT`.
- Si el payload supera 2 MB → `413 PAYLOAD_TOO_LARGE` con `details.max_bytes`; un cuerpo mayor de 8 MB se rechaza antes de parsear con `413 PAYLOAD_TOO_LARGE`.
- Respuesta `201` con el snapshot creado (misma forma que `GET /api/commander/state`); `source` queda `upload`.

### `GET /api/commander/materials`

Lista el inventario del último snapshot: `{"snapshot_id":3,"materials":[{"key","display_name","display_name_en","kind","group","count","in_catalog"}]}`. Incluye todas las claves del `Materials` (45 en el snapshot dorado), ordenadas por `kind` (raw, manufactured, encoded), `group`, `key`; las desconocidas usan `display_name=key`, `in_catalog=false` y conservan la categoría del journal. `404 NO_SNAPSHOT` si no hay snapshot.

Notas de implementación E5:
- `active_ship` es `null` si el snapshot no trae datos de nave; `engineers` se ordena por `ed_id` ascendente.
- `POST /api/commander/refresh` acepta body vacío o `{}` (usa `journal_dir` persistido en ajustes) y también `{"journal_dir": "..."}` como override solo para esa llamada. Errores: `400 JOURNAL_DIR_NOT_FOUND`, `400 JOURNAL_DIR_NOT_READABLE`, `422 NO_JOURNAL_DATA`.
- `POST /api/commander/import` acepta además un evento único con `event`; los eventos desconocidos con `event` válido se ignoran; `422 INVALID_EVENT` si algún elemento no es un objeto con `event`, `422 EMPTY_SNAPSHOT` si no queda ningún evento aprovechable.
- `PUT /api/settings` valida `journal_dir` (debe existir y ser legible) con `400 JOURNAL_DIR_NOT_FOUND`/`JOURNAL_DIR_NOT_READABLE`; `port` o campos desconocidos producen `422 VALIDATION_ERROR` por `extra=forbid`.
- Los snapshots conservan solo los últimos 20; los hijos se borran en cascada y `plan_runs.snapshot_id` queda `NULL`.

---

## 5. Plan de ingeniería

### `GET /api/builds/{id}/plan`

Query:
- `include_colonia` (bool, default `false`): permite elegir ingenieros de Colonia como principales.
- `use_loadout` (bool, default `false`): descuenta los grados ya aplicados en el módulo equivalente del `Loadout` de la nave activa (E8.1). Con `false` el plan calcula desde G1 y conserva el contrato base.
- `roll_model` (string, default `rank5`): en el MVP solo `rank5`.

Respuesta `200`:

```json
{
  "build_id": 1,
  "build_name": "Krait mk ii ingenieriz",
  "generated_at": "2026-12-29T21:15:00Z",
  "assumptions": {
    "roll_model": "rank5",
    "rolls_by_grade": {"1": 1, "2": 2, "3": 3, "4": 4, "5": 5},
    "include_colonia": false,
    "from_grade": 1,
    "use_loadout": false,
    "loadout_status": "disabled",
    "loadout_at": null,
    "snapshot_id": 3,
    "materials_at": "2026-12-29T18:58:21Z",
    "engineers_at": "2026-12-29T18:58:23Z"
  },
  "summary": {
    "engineered_modules": 9,
    "blueprint_groups": 5,
    "engineers_required": 4,
    "engineers_total": 9,
    "engineers_in_unlock_order": 7,
    "engineers_locked": 7,
    "engineers_rank_insufficient": 1,
    "materials": {"types_needed": 41, "types_missing": 33, "covered": 8},
    "unlock_materials_missing": 1
  },
  "modules": [
    {
      "index": 0,
      "slot": "LargeHardpoint1",
      "item_symbol": "hpt_multicannon_fixed_large",
      "module_type": "Multi-cannon",
      "display_name": "Multi-cannon 3C/F",
      "blueprint": {"id": "multi-cannon-overcharged-weapon", "name": "Overcharged Weapon", "max_grade": 5},
      "target_grade": 5,
      "current_grade": 0,
      "experimental": {"id": "multi-cannon-auto-loader", "name": "Auto Loader"},
      "experimental_already_applied": false,
      "satisfied": false,
      "engineer": {
        "id": "tod-mcquinn",
        "name": "Tod \"The Blaster\" McQuinn",
        "region": "bubble",
        "status": "unlocked",
        "rank_current": 3,
        "rank_required": 5,
        "rank_ok": false,
        "status_ok": true
      },
      "alternatives": [
        {"id": "marsha-hicks", "name": "Marsha Hicks", "region": "colonia", "status": "unknown", "rank_current": null}
      ],
      "rolls": [
        {"grade": 1, "rolls": 1, "ingredients": [{"key": "nickel", "quantity": 1}]},
        {"grade": 2, "rolls": 2, "ingredients": [{"key": "conductivecomponents", "quantity": 2}, {"key": "nickel", "quantity": 2}]},
        {"grade": 3, "rolls": 3, "ingredients": [{"key": "conductivecomponents", "quantity": 3}, {"key": "electrochemicalarrays", "quantity": 3}, {"key": "nickel", "quantity": 3}]},
        {"grade": 4, "rolls": 4, "ingredients": [{"key": "conductiveceramics", "quantity": 4}, {"key": "polymercapacitors", "quantity": 4}, {"key": "zinc", "quantity": 4}]},
        {"grade": 5, "rolls": 5, "ingredients": [{"key": "conductivepolymers", "quantity": 5}, {"key": "modifiedembeddedfirmware", "quantity": 5}, {"key": "zirconium", "quantity": 5}]}
      ],
      "materials": [
        {"key": "conductiveceramics", "quantity": 4},
        {"key": "conductivecomponents", "quantity": 5},
        {"key": "conductivepolymers", "quantity": 5},
        {"key": "electrochemicalarrays", "quantity": 3},
        {"key": "highdensitycomposites", "quantity": 3},
        {"key": "mechanicalcomponents", "quantity": 3},
        {"key": "mechanicalequipment", "quantity": 4},
        {"key": "modifiedembeddedfirmware", "quantity": 5},
        {"key": "nickel", "quantity": 6},
        {"key": "polymercapacitors", "quantity": 4},
        {"key": "zinc", "quantity": 4},
        {"key": "zirconium", "quantity": 5}
      ],
      "warnings": []
    }
  ],
  "engineers": [
    {
      "id": "broo-tarquin",
      "name": "Broo Tarquin",
      "region": "bubble",
      "status": "unknown",
      "rank_current": null,
      "rank_progress": null,
      "rank_required": 5,
      "rank_ok": false,
      "referral_ready": null,
      "required_for": ["beam-laser-efficient-weapon"],
      "unlock_reachable": true,
      "unlock_chain": ["liz-ryder", "hera-tani", "broo-tarquin"],
      "steps": [
        {"kind": "referral", "referrer_id": "hera-tani", "referrer_status": "unknown", "description": "Invitación de Hera Tani (rango 3 con progreso >= 33.34 % o superior)", "status": "pending"},
        {"kind": "activity_rank", "description": "Rango de combate Competent o superior", "status": "manual_check"},
        {"kind": "commodity", "description": "Entregar 50 Fujin Tea", "quantity": 50, "have": null, "missing": null, "status": "manual_check"},
        {"kind": "engineer_rank", "description": "Tras desbloquear, subir a rango 5 para aplicar G5", "rank_current": null, "rank_required": 5, "status": "pending"}
      ],
      "source_url": "https://edfieldmanual.com/wiki/Unlocking_Broo_Tarquin",
      "verified_at": "2026-12-29"
    }
  ],
  "unlock_order": ["liz-ryder", "hera-tani", "broo-tarquin", "selene-jean", "didi-vatermann", "lei-cheung", "ram-tah"],
  "materials": {
    "totals": [
      {"key": "nickel", "display_name": "Níquel", "display_name_en": "Nickel", "kind": "raw", "group": "Category5", "rarity": "VeryCommon", "needed": 18, "have": 6, "missing": 12, "covered": false},
      {"key": "modifiedembeddedfirmware", "display_name": "Firmware embebido modificado", "display_name_en": "Modified Embedded Firmware", "kind": "encoded", "group": "EncodedFirmware", "rarity": "VeryRare", "needed": 15, "have": 0, "missing": 15, "covered": false}
    ],
    "by_kind": {
      "raw": {"types_needed": 12, "types_missing": 12, "quantity_needed": 110, "quantity_missing": 104},
      "manufactured": {"types_needed": 24, "types_missing": 17, "quantity_needed": 250, "quantity_missing": 175},
      "encoded": {"types_needed": 5, "types_missing": 4, "quantity_needed": 45, "quantity_missing": 33}
    },
    "covered": [
      {"key": "focuscrystals", "display_name": "Cristales de enfoque", "display_name_en": "Focus Crystals", "kind": "manufactured", "group": "Crystals", "rarity": "Common", "needed": 6, "have": 21, "missing": 0, "covered": true}
    ]
  },
  "unlock_materials": {
    "totals": [
      {"key": "scandatabanks", "display_name": "Datos de escáner clasificados", "display_name_en": "Classified Scan Databanks", "kind": "encoded", "group": "DataArchives", "needed": 50, "have": 12, "missing": 38, "covered": false, "engineers": ["ram-tah"]}
    ],
    "commodities": [
      {"name": "Landmines", "quantity": 200, "engineers": ["liz-ryder"], "have": null, "missing": null, "status": "manual_check"},
      {"name": "Kamitra Cigars", "quantity": 50, "engineers": ["hera-tani"], "have": null, "missing": null, "status": "manual_check"},
      {"name": "Fujin Tea", "quantity": 50, "engineers": ["broo-tarquin"], "have": null, "missing": null, "status": "manual_check"},
      {"name": "Painite", "quantity": 10, "engineers": ["selene-jean"], "have": null, "missing": null, "note": "Debe ser minado (no comprado)", "status": "manual_check"},
      {"name": "Lavian Brandy", "quantity": 50, "engineers": ["didi-vatermann"], "have": null, "missing": null, "status": "manual_check"},
      {"name": "Gold", "quantity": 200, "engineers": ["lei-cheung"], "have": null, "missing": null, "status": "manual_check"}
    ]
  },
  "rank_upgrades": {
    "model": "low_grade",
    "assumption": {
      "grade": 1,
      "modifications_per_rank": 3,
      "rolls_by_rank": {"1": 5, "2": 4, "3": 3, "4": 2, "5": 1},
      "note": "Estimación: se completan 3 modificaciones G1 por salto de rango; las tiradas por modificación son orientativas porque la reputación exacta por tirada no está publicada."
    },
    "summary": {
      "engineers": 9,
      "assumed_start_ranks": 7,
      "modifications": 72,
      "rolls": 268,
      "types_needed": 6,
      "types_missing": 6,
      "covered": 0
    },
    "totals": [
      {"key": "sulphur", "display_name": "Sulphur", "display_name_en": "Sulphur", "kind": "raw", "group": "Category3", "rarity": "VeryCommon", "needed": 64, "have": 0, "missing": 64, "covered": false, "engineers": ["broo-tarquin", "the-dweller", "tod-mcquinn"]}
    ],
    "by_kind": {
      "raw": {"types_needed": 4, "types_missing": 4, "quantity_needed": 196, "quantity_missing": 190},
      "manufactured": {"types_needed": 1, "types_missing": 1, "quantity_needed": 42, "quantity_missing": 42},
      "encoded": {"types_needed": 1, "types_missing": 1, "quantity_needed": 30, "quantity_missing": 30}
    },
    "covered": [],
    "engineers": [
      {
        "engineer_id": "tod-mcquinn",
        "name": "Tod \"The Blaster\" McQuinn",
        "status": "unlocked",
        "rank_current": 3,
        "rank_progress": 2.0,
        "rank_start": 3,
        "progress_start": 2.0,
        "rank_target": 5,
        "progress_target": null,
        "assumed_start_rank": false,
        "reasons": ["direct", "referral"],
        "blueprint": {
          "id": "cannon-efficient-weapon",
          "module_type": "Cannon",
          "name": "Efficient Weapon",
          "max_grade": 5,
          "cost_units": 1,
          "grade1_ingredients": [{"key": "sulphur", "quantity": 1, "rarity": "VeryCommon"}]
        },
        "modifications": 6,
        "rolls": 15,
        "steps": [
          {"rank": 3, "progress_from": 2.0, "progress_to": 100.0, "modifications": 3, "rolls_per_modification": 3, "rolls": 9},
          {"rank": 4, "progress_from": 0.0, "progress_to": 100.0, "modifications": 3, "rolls_per_modification": 2, "rolls": 6}
        ],
        "materials": [{"key": "sulphur", "quantity": 15}]
      }
    ],
    "warnings": []
  },
  "warnings": [],
  "unmatched": []
}
```

> El ejemplo corresponde a `use_loadout=false` (plan dorado base) y recorta `modules` (1 de 9), `engineers` (1 de 9), `materials.totals` (2 de 33 faltantes), `materials.covered` (1 de 8) y `rank_upgrades` (1 de 9 ingenieros y 1 de 6 materiales en `totals`; `by_kind`, `covered` y `summary` están completos); `unlock_materials.totals` y `.commodities` están completos.

Reglas de respuesta:

- `modules` contiene solo módulos con ingeniería en la build, en el orden de la build; `modules[].index` es el índice 0-based entre los módulos ingenierizados. `modules[].engineer` incluye `status_ok` (`true` si `status == "unlocked"`). Los módulos sin ingeniería no se listan; los que no se pudieron interpretar van a `unmatched` con aviso.
- `modules[].rolls`: una entrada por grado `current_grade+1..target_grade` (con `use_loadout=false`, `1..target_grade`); `ingredients[].quantity` es el total para ese grado en ese módulo (cantidad de la receta × `rolls`). `modules[].materials` = suma de `rolls` más el experimental (una vez), ordenada por `key`.
- `assumptions.loadout_status`: `disabled` con `use_loadout=false`; con `true`, `matched` si el `Loadout` de la nave activa coincide con la nave de la build, `missing` si el snapshot no trae módulos de `Loadout` y `ship_mismatch` si es de otra nave. En `missing`/`ship_mismatch` se añade un aviso y no se descuenta nada; `loadout_at` es el timestamp del `Loadout` del snapshot (o `null`).
- Descuento E8.1 (`use_loadout=true`): se empareja cada módulo por `slot` normalizado; si el artículo activo coincide (`item_symbol`) y el blueprint activo resuelto coincide con el de la build, `current_grade` es el grado activo y `rolls` empieza en `current_grade+1`; si el blueprint o artículo no coinciden, `current_grade=0`. `experimental_already_applied` es `true` solo si el módulo activo ya tiene el mismo experimental objetivo; en ese caso no se vuelve a cobrar.
- `satisfied=true` cuando `current_grade >= target_grade` y el experimental objetivo no se pide o ya está aplicado. Un módulo satisfecho no asigna ingeniero (`engineer=null`), no tiene alternativas ni tiradas/materiales pendientes, y no cuenta para `engineers_required`, `engineers_total`, `unlock_order` ni `rank_required`. Si el grado ya es suficiente pero falta o difiere el experimental, `satisfied=false`, `rolls=[]`, solo se cobran los materiales del experimental y sigue requiriendo ingeniero.
- `assumptions.from_grade` se mantiene en `1` como base global del modelo; el grado de partida real por módulo se expone en `current_grade`.
- Un experimental solo es válido si el catálogo lo asocia al `module_type` y el ingeniero elegido lo ofrece (`experimental_engineers`); si no, se marca advertencia, no se suma el experimental y `modules[].experimental` queda `null`. Las alternativas también deben cumplir experimental.
- `engineers[]` usa `id` y `name`; cada entrada incluye `status`, `rank_current`, `rank_progress`, `rank_required` (máximo grado objetivo de los módulos que le corresponden; `null` si solo es referidor), `rank_ok`, `referral_ready` y `required_for` (lista de `blueprint_id` o de marcadores `"referral:<engineer_id>"` si el ingeniero es referidor).
- `engineers` contiene todos los ingenieros requeridos directa o indirectamente (incluye referidores). Los ingenieros sin ficha curada aparecen con `steps=[]` y un aviso en `warnings`.
- `unlock_chain` de un ingeniero es la lista ordenada de ids desde el primer referidor hasta el propio ingeniero (inclusive), aunque alguno ya esté desbloqueado; `unlock_order` es la unión ordenada de todas las cadenas, solo con ingenieros no desbloqueados, sin duplicados.
- `steps` enumera las acciones necesarias para ese ingeniero: primero la invitación (`kind="referral"`, estado `pending`/`ok` según el referidor), después los requisitos curados de desbloqueo y, por último, `kind="engineer_rank"` si hay que subir rango (para aplicar grados o para poder referir). `status` de cada paso ∈ `ok | missing | pending | manual_check`; `referral` y `engineer_rank` se calculan automáticamente. Los pasos `ok` pueden omitirse o mostrarse; para ingenieros ya desbloqueados y con rango suficiente, `steps` es `[]`.
- `engineers[].status` en el plan es `unlocked`, `known`, `invited`, `acquainted`, `barred` o `unknown`; `engineers_locked` cuenta los que no son `unlocked`. `rank_ok` es `true` si está desbloqueado y (`rank_required <= 1` o `rank >= rank_required`); si no, `false`.
- `materials.totals` incluye todos los materiales del plan (necesarios > 0), con `have` del snapshot (0 si ausente), `origin_notes` (pistas de origen del catálogo), ordenados por `kind` (raw, manufactured, encoded), `group`, `key`; `covered` es el subconjunto con `covered=true`. El ejemplo muestra un extracto.
- `by_kind` cuenta tipos y cantidades por categoría del caso dorado: raw 12/12 tipos y 110/104 cantidad necesaria/faltante; manufactured 24/17 y 250/175; encoded 5/4 y 45/33.
- `unlock_materials.totals` contiene solo requisitos `material_item` (comparados con inventario); `commodities` contiene los `commodity` con `have=null`/`missing=null` y `status="manual_check"`.
- `unmatched`: elementos no resueltos: `[{"slot","item_symbol","reason"}]` para módulos; incluye también los `reason` de experimentales no resueltos.
- `404 BUILD_NOT_FOUND` si la build no existe; `409 NO_COMMANDER_STATE` si no hay snapshot de comandante (el plan necesita inventario para calcular faltantes; mensaje: "Primero actualiza el estado del comandante").
- `summary`: `engineers_required` = ingenieros directos distintos elegidos; `engineers_total` = unión de directos + referidores; `engineers_locked` = los de esa unión con estado distinto de `unlocked`; `engineers_in_unlock_order` = tamaño de `unlock_order`; `engineers_rank_insufficient` = ingenieros directos desbloqueados con `rank_ok=false` (en el caso dorado: 1, Tod McQuinn); `blueprint_groups` = distintos `(module_type, blueprint_id)` usados; `unlock_materials_missing` = número de `material_item` con `missing > 0` (sin contar commodities).

Notas de implementación E4:

- `roll_model` acepta solo `rank5`; otro valor responde `422 VALIDATION_ERROR`.
- `include_colonia=false` excluye Colonia también como ingeniero principal aunque la build lo declare; en ese caso se elige el mejor candidato de la burbuja y se añade un aviso. Con `include_colonia=true` se respeta si es elegible.
- `unmatched[].reason` puede ser: `unknown_module`, `missing_blueprint`, `unknown_blueprint`, `invalid_grade`, `grade_exceeds_blueprint`, `unknown_experimental`, `experimental_module_mismatch` o `experimental_unavailable`. Los motivos de importación del módulo se trasladan al plan; un módulo con motivo no resoluble se omite de `modules`.
- En `engineers[].steps`, los pasos `material_item` incluyen `item_key`, `item_name`, `quantity`, `have`, `missing` y `status` (`ok`/`missing`); los `commodity` incluyen `note` si el requisito curado la trae; `engineer_rank` puede incluir `rank_progress_required` cuando el paso es para poder referir.
- `engineers[].rank_ok` es `false` si `rank_required` es `null` (solo referidor); `referral_ready` refleja el umbral de referido.
- E8.1: la nave activa se compara por tipo normalizado (`normalize_ship_type`) y/o identificador (`ShipIdent`, sin distinguir mayúsculas); si ambos existen deben coincidir. Los módulos se emparejan por `slot` en minúsculas y el artículo por `item_symbol` sin distinguir mayúsculas. `use_loadout=true` no modifica inventario, ingenieros ni desbloqueos; solo reduce grados/experimental ya aplicados en la nave activa.
- E8.2 (`rank_upgrades`, estimación de subida de rangos): es un objeto de primer nivel independiente de `assumptions` y `summary`, que mantienen su forma E8.1. Modelo `low_grade`: se aplican 3 modificaciones G1 por cada salto de rango (redondeo hacia arriba, tolerancia 0.01) y las tiradas por modificación de G1 son `5-(rank-1)` (rango 1→5, 2→4, 3→3, 4→2, 5→1). La estimación es orientativa porque la reputación exacta por tirada no está publicada; se declara en `rank_upgrades.assumption`.
- `rank_upgrades.engineers` incluye solo ingenieros de `engineers[]` con subida pendiente: por motivo `direct` (rango actual menor que el máximo grado objetivo de sus módulos, siempre que ese máximo sea ≥ 2) o `referral` (no está listo para referir o su rango es menor que el exigido por el referido). `assumed_start_rank=true` cuando el ingeniero no está desbloqueado o no tiene rango conocido: se estima desde rango 1 y progreso 0. Cada entrada trae `rank_current`, `rank_progress`, `rank_start`, `progress_start`, `rank_target`, `progress_target` (o `null`), `reasons`, `modifications`, `rolls`, `steps` por rango (`rank`, `progress_from`, `progress_to`, `modifications`, `rolls_per_modification`, `rolls`), `blueprint` y `materials`.
- `rank_upgrades.engineers[].blueprint` es el blueprint G1 más barato que ofrece el ingeniero (`blueprint_engineers.max_grade >= 1`): menor coste ponderado por rareza (`verycommon` 1, `common` 2, `standard` 3, `rare` 5, `veryrare` 8), luego menor cantidad total, menor número de ingredientes e ID estable. Los materiales de la subida son los ingredientes G1 de ese blueprint multiplicados por `rolls`. Si el ingeniero no tiene blueprint G1, `blueprint=null` y se añade aviso.
- `rank_upgrades.totals` agrega los materiales de todos los ingenieros con la misma forma que `materials.totals` (incluye `origin_notes` y `engineers` con los IDs que consumen cada material), ordenado por `kind`, `group`, `key`. Se compara contra el mismo inventario del snapshot (`have`, `missing`, `covered`) y `rank_upgrades.covered` lista los cubiertos; `by_kind` y `summary` resumen tipos/cantidades, ingenieros, rangos asumidos, modificaciones y tiradas. No se mezcla con `materials` ni `unlock_materials`, y no modifica el inventario.
- `rank_upgrades.warnings` se añade también a `warnings` del plan. `rank_upgrades` se recalcula en cada petición igual que el resto del plan y no cambia el contrato E8.1 cuando no hay subidas pendientes (por ejemplo, con `use_loadout=true` y todos los módulos satisfechos queda vacío).
- El plan se recalcula en cada petición y no escribe en `plan_runs`.

### `GET /api/builds/{id}/plan/export?format=csv|json` (opcional E5)

Exporta materiales y plan en CSV/JSON con los mismos datos.

---

## 6. Ajustes

### `GET /api/settings`

Devuelve los ajustes **efectivos**: valores persistidos en la tabla `settings` y, si faltan, los iniciales de `config.json`. `port` es de solo lectura (se cambia en `config.json` o variable de entorno).

```json
{
  "journal_dir": "C:\\Users\\DeadW\\Saved Games\\Frontier Developments\\Elite Dangerous",
  "include_colonia_default": false,
  "port": 8788
}
```

### `PUT /api/settings`

Cuerpo con campos a cambiar (`journal_dir`, `include_colonia_default`). Valida que `journal_dir` exista y sea legible si se envía. Persiste en la tabla `settings` (BD del módulo; no reescribe `config.json`) y afecta a los siguientes `refresh`/planes. Respuesta `200` con la configuración efectiva resultante. No guarda secretos.

- `include_colonia_default` es el valor por defecto de la UI; el query `include_colonia` de `GET plan` lo sobrescribe por llamada.

---

## 7. Nube: autenticación, modo cloud y sincronización (E7)

### Modo cloud y protección

- El modo se activa con `ETP_CLOUD_MODE=1` y requiere `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` (solo backend), `DATABASE_URL` y, para sync, `SYNC_TOKEN` y `SYNC_USER_ID`.
- Salvo `GET /api/health`, `GET /api/auth/config` y `POST /api/sync/commander`, los endpoints exigen `Authorization: Bearer <access_token>` de Supabase. El backend valida el token contra `GET {SUPABASE_URL}/auth/v1/user` con `apikey: <SUPABASE_ANON_KEY>` y aplica RLS con el `sub` del usuario.
- Sin token: `401 UNAUTHORIZED` (`Falta la sesión de Supabase`); token caducado/inválido: `401 UNAUTHORIZED` (`Sesión no válida o caducada`); Supabase no disponible: `503 AUTH_UNAVAILABLE`.
- En nube, `POST /api/commander/refresh` y `POST /api/catalog/refresh` responden `400 LOCAL_ONLY`; `PUT /api/settings` con `journal_dir` no nulo responde `400 LOCAL_SETTING_ONLY`. `GET/PUT /api/settings` permiten `include_colonia_default` por usuario.
- CORS: orígenes locales de desarrollo + `ALLOWED_ORIGINS` (lista separada por comas); cabeceras permitidas `Content-Type` y `Authorization`. CSP de nube añade `connect-src https://<ref>.supabase.co`.
- Caché: `/api/*` usa `Cache-Control: no-store`; la entrada HTML (`/`, `index.html`) usa `no-cache`; los assets con hash bajo `/assets/*` usan `public, max-age=31536000, immutable`.

### `POST /api/sync/commander`

- Autenticación: `Authorization: Bearer <SYNC_TOKEN>` (no usa JWT de Supabase). El snapshot se guarda para `SYNC_USER_ID` bajo RLS.
- Cuerpo: mismo formato de importación que `POST /api/commander/import` (objeto con `materials`/`engineer_progress`/`loadout`, `{"events":[...]}`, lista o evento único); máximo 2 MB (`413 PAYLOAD_TOO_LARGE`).
- Respuesta `201`: `{"snapshot": <CommanderSnapshot>, "synced": true}`. `source` es `"api"` y `journal_dir` es `null`.
- Errores: `400 LOCAL_ONLY` en local, `401 UNAUTHORIZED` con bearer incorrecto, `503 SYNC_NOT_CONFIGURED` si faltan `SYNC_TOKEN`/`SYNC_USER_ID`, `422 JOURNAL_*`/`INVALID_EVENT`/`EMPTY_SNAPSHOT` según el lector de journals.
- El agente local `engineering-sync` (entry point instalado con el paquete) lee los journals, construye el payload y hace la petición; con `--capi-profile` sustituye el `Loadout` por el de un perfil CAPI/EDMC JSON y conserva los materiales e ingenieros de los journals. Ver [OPERACIONES §9.3](OPERACIONES.md#93-agente-local-engineering-sync).

### Flujo de login del frontend

1. El frontend consulta `GET /api/auth/config`.
2. En nube sin sesión muestra el formulario de correo y llama a `POST {SUPABASE_URL}/auth/v1/otp` con `apikey` anónima y `redirect_to` a la URL de la app.
3. El enlace mágico redirige a la app con `access_token`/`refresh_token` en el hash; el frontend los guarda en `localStorage`, limpia el hash, llama a `GET /api/me` y envía `Authorization` en las peticiones siguientes. Si falla, borra la sesión y vuelve al login.
4. `POST {SUPABASE_URL}/auth/v1/logout` al cerrar sesión; el registro público de Supabase está deshabilitado y solo existe el usuario permitido.
