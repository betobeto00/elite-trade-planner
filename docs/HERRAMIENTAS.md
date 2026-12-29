# Herramientas y reutilización — Spansh, EDMC y aplicaciones existentes

- **Fecha:** 2026-12-24 (revisado 2026-12-25; añadido §7 del anexo de Ingeniería el 2026-12-29)
- **Estado:** investigación complementaria; app implementada en Fases 0–5 (backend, frontend y plugin EDMC); §7 cubre fuentes del anexo Guía de Ingeniería
- **Objetivo:** responder si `spansh.co.uk` tiene plugins/extensión que podamos usar y qué herramientas existentes conviene reutilizar para no construir todo desde cero.
- **Relacionados:** [Investigación](../INVESTIGACION.md), [Brechas](BRECHAS.md), [Arquitectura](ARQUITECTURA.md), [Requisitos](REQUISITOS.md), [Guía de Ingeniería](ingenieria/README.md)

---

## 1. Resumen

- **No se encontró un sistema de plugins ni una API de extensiones en spansh.co.uk.** Es una SPA Ember; lo que existe es soporte nativo de *live journal* en el navegador (el propio sitio lee journals locales para rellenar origen/estación), sin webhook, complemento ni API para que una app local externa lo reutilice.
- Los plugins de terceros para Spansh son **plugins de EDMC** y se centran en **navegación de rutas** (copiar el siguiente waypoint, overlay, importar/exportar rutas), no en comercio ni en filtrar por facción.
- **Ninguna herramienta revisada ofrece el núcleo que necesitamos:** planificador de comercio restringido a Union Cosmos, con frescura del mercado como ítem, peligro explicable y extremos estación/sistema.
- **Verificado 2026-12-24:** `stations/search` de Spansh ya incluye `market[]` por estación, además de `market_updated_at` y `prohibited_commodities`; el universo UC completo (521 sistemas, 1738 estaciones, 1399 con mercado) cabe en una pasada paginada. Esto reduce la dependencia de otras fuentes para empresas.
- Lo reutilizable es: la **API REST de Spansh** como fuente de datos, los **hooks públicos de EDMC** para estado/mercado en vivo y, opcionalmente, el overlay de EDMC ya instalado. El planificador UC debe ser propio (ver [D-015](DECISIONES.md)).

---

## 2. Spansh web (`spansh.co.uk`)

### 2.1 Qué ofrece el sitio

- SPA Ember con planificadores: `trade` (Trade Planner), `milk-run` (Milk Run), `trade-to-system`, `plotter`, `exact-plotter`, `systems`, `stations`, `fleet-carrier`, etc.
- Filtros observados en el controlador de comercio (bundles JS revisados):
  - `allow_planetary`, `allow_player_owned` (portaaviones de jugador), `allow_restricted_access`, `allow_prohibited`, `permit` (sistemas con permiso), `requires_large_pad`, `allow_mined`.
  - `max_hop_distance`, `max_system_distance`, `max_price_age`; `DEFAULT_MAX_HOP_DISTANCE=100`.
  - `FLEET_CARRIERS="allow_player_owned"`, `RESTRICTED_CARRIERS="allow_restricted_access"`.
- El Trade Planner rellena el origen con el sistema/estación actual mediante `sourceFrom(e) => dockedStation(e)`; es una comodidad del navegador, no un servicio para otras apps.

### 2.2 Live journal del navegador

- Funciones detectadas en los bundles: consentimiento en `/api/user/journal/consent` (`live_journal_consent`), puesta al día en `/api/user/import/journals`, borrado en `/api/user/journals`.
- Usa la API File System Access del navegador para leer la carpeta de journals (y `Status.json`) en Chrome/Edge; no expone datos a `127.0.0.1` ni a extensiones.
- **Implicación:** no sustituye al plugin EDMC para nuestra app. Nuestro planificador recibe estado y mercados visitados por `EliteTradeBridge`; si se quiere el flujo de Spansh web, el usuario puede usar el sitio aparte, pero no lo automatizamos.

### 2.3 ¿Tiene plugins o extensiones?

- En los bundles JS revisados no hay API de plugins, hooks de terceros, manifiesto de extensión ni integración de userscripts. Las cadenas de "plugin" halladas son de librerías genéricas de la build.
- No se encontró documentación de API de plugins de Spansh ni un repositorio oficial de plugins.
- La búsqueda de usuarios/extensiones de navegador para Spansh no arrojó resultados fiables (además, la búsqueda web y GreasyFork bloquearon peticiones automatizadas). Aunque existiera un userscript, retocar la UI de Spansh no resuelve nuestro requisito y sería frágil.
- **Conclusión:** no hay plugin de Spansh que instalar; se usa su API pública.

### 2.4 Lo que la UI de Spansh no cubre para nosotros

- El Trade Planner y Milk Run **no filtran por facción menor**. El planificador de rutas por estación (`stations/search`) sí permite `controlling_minor_faction`, pero las rutas comerciales no aceptan ese filtro.
- Prueba real: el job de `/api/trade/loops` anclado en una estación UC (`near_market_id=3224557824`, Reeves Orbital, Rajito) devolvió paradas como `Hyperborea`, `Coastakal`, `HIP 20277` y `Calennero`; no todas son sistemas UC.
- La salida de esos jobs tampoco incluye tipo de estación, portabilidad de pad, seguridad ni frescura por ítem; hay que cruzar cada parada con nuestra BD.

---

## 3. Plugins de EDMC existentes

Revisados los README y el enfoque de los repositorios encontrados (estrellas a la fecha de la consulta):

| Repositorio | Enfoque | ¿Sirve al objetivo UC? |
|---|---|---|
| `CMDR-Kiel42/EDMC_SpanshRouter` (48★, Python) | Copia al portapapeles el siguiente waypoint de una ruta de Spansh Plotter; importa CSV con `System Name,Jumps`. | Solo navegación; no comercio ni facción. |
| `wuuthradd/EDMC-SpanshTools` (4★, GPL-3.0, act. 2026-07) | Múltiples plotters de Spansh en EDMC, visor de rutas, import/export JSON/CSV, lista de naves (SLEF/JSON), overlays vía EDMCModernOverlay, updater. | Inspiración para overlay/portapapeles; no tiene planificador de comercio UC. |
| `seldonlabs/Spanshgin` | Pega una URL de ruta de Spansh y copia el siguiente sistema al portapapeles. | Solo navegación. |
| `jyannick/EDMC-Copilot` | Sigue una ruta de Galaxy Plotter, avisa por HUD/overlay y copia el siguiente destino. | Solo navegación. |

- Plugins ya instalados en este equipo: `BGS-Tally` (BGS) y `EDMCModernOverlay` (overlay). Conviven con nuestro puente; no cubren el planificador UC.
- Son plugins **para EDMC**, no para Spansh. Ninguno se instala dentro de `spansh.co.uk`.
- Posible reutilización futura: el patrón de overlay/portapapeles de `EDMCModernOverlay`/`EDMC-SpanshTools` para acompañar la ruta elegida en el juego. No hace falta como dependencia del MVP; la UI puede copiar sistema/estación al portapapeles y más adelante integrarse con el overlay.

---

## 4. Otras aplicaciones de la comunidad (referencia, no dependencia)

| Proyecto | Enfoque | Relación con nuestro MVP |
|---|---|---|
| `uruskan/EliteNexus` (56★, Rust, GPL-3.0) | Compañero nativo: comercio en vivo, rutas Spansh, exploración, ing. etc. | Alternativa amplia; no es plugin de Spansh ni está orientado a Union Cosmos. Sirve de referencia de producto. |
| `TannerMidd/frameshift` (MIT, Python) | App local con journals, base galáctica de mercados, loops/rutas por beneficio/hora, confianza/edad del mercado. | Referencia de arquitectura de caché de mercados y frescura; no sustituye nuestro filtro UC. |
| `EDDiscovery`, `EDDI`, `Ornis-bgs` y otros | Bitácoras, BGS, rutas, datos comunitarios. | No son plugins de Spansh ni resuelven el planificador UC; pueden coexistir. |

No se encontró una app/plugin listo que cumpla: solo estaciones UC con mercado, frescura como ítem obligatorio, peligro explicable y extremos estación/sistema. **El planificador y la integración EDMC propios siguen justificados.**

---

## 5. Qué reutilizamos y qué construimos

**Se reutiliza:**

1. **Spansh API** (`stations/search`, `systems/search`, `station/{market_id}`) para el universo UC, atributos de estación y mercados.
2. **Hooks públicos de EDMC** (`plugin_start3`, `journal_entry`, `dashboard_entry`, `cmdr_data`, `cmdr_data`/CAPI) para estado y mercados en vivo mediante un plugin puente propio (`EliteTradeBridge`).
3. **EDMCModernOverlay** (ya instalado) solo si más adelante se quiere overlay; no es requisito del MVP.
4. **Journals locales** como respaldo/reconciliación.
5. Conceptos de frescura y confianza de mercado observados en herramientas como Frameshift.

**Se construye (no hay atajo existente):**

- Planificador local de loops sobre mercados UC cacheados (Spansh `/trade/loops` no aplica el filtro de facción; ver [D-015](DECISIONES.md) y [BRECHAS](BRECHAS.md)).
- Ítem de frescura y cálculo de peligro con reglas propias.
- Extensión de la API/BD para filtros de elegibilidad (planetary, carriers, permit, prohibited, pads).
- UI local en español con estado del comandante, estaciones UC y planificador.

**No se hace:**

- No se instala ni depende de plugins Spansh de terceros.
- No se extraen tokens de EDMC/CAPI ni se usa la key de Inara para la app.
- No se copia código de terceros sin revisar su licencia; de momento solo se toman ideas de integración.

---

## 6. Riesgos de la reutilización

- **Spansh no es oficial:** puede cambiar campos, tiempos o límites. Mitigación: cliente aislado, fixtures, caché SQLite, errores claros y política ≤1 req/s.
- **Dependencia de plugins ajenos:** evitar acoplamiento; nuestro plugin es independiente y no modifica `config.toml`.
- **Live journal de Spansh:** no es una integración local reutilizable; no prometer que alimente nuestra app.
- **Licencias:** si en el futuro se reutiliza código de `EDMC-SpanshTools` (GPL-3.0) habría que evaluar obligaciones; de momento no se copia.
- **Seguridad:** no incluir tokens/keys en documentación, logs ni repositorio; mantener `INARA API.txt` fuera de git.

---

## 7. Anexo — fuentes de herramientas para la Guía de Ingeniería

Investigación complementaria (2026-12-29) para el módulo anexo de ingeniería:

- **EDEngineer (`msarilar/EDEngineer`, MIT):** `blueprints.json` (grados, ingredientes, experimentales y ingenieros por grado) y `entryData.json` (materiales, grupos, rareza, alias). Se reutilizan datos con snapshot fijado y atribución; no se copia código. Ver [docs/ingenieria/FUENTES_DATOS.md](ingenieria/FUENTES_DATOS.md).
- **EDSY:** soporta intercambio de builds por enlace (`#/I=` = JSON `Loadout`/SLEF gzip + base64url) y SLEF JSON; no hay API oficial. La Guía de Ingeniería decodifica el enlace en local y acepta SLEF/`Loadout` como fallback, sin hacer scraping ni peticiones a EDSY.
- **Guías comunitarias de desbloqueo:** `edfieldmanual.com` y `EliteNexus` se usan como verificación de requisitos de ingenieros; los datos se curan en `engineers.json` con URL y fecha de verificación.
- **No reutilizable:** overlays/plugins de EDMC para ingeniería o materiales no cubren el caso de uso de cruzar build + inventario + cadenas de desbloqueo; el motor de la Guía de Ingeniería es propio.
