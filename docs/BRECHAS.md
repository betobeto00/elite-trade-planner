# Brechas y elementos imprescindibles — qué más no puede faltar

- **Fecha:** 2026-12-25 (investigación 2026-12-24; estado actualizado tras Fases 0–5)
- **Estado:** análisis implementado en backend y frontend (Fases 0–5); ver estado por punto en §5
- **Relacionados:** [Investigación](../INVESTIGACION.md), [Herramientas](HERRAMIENTAS.md), [Requisitos](REQUISITOS.md), [API](API.md), [Modelo de datos](MODELO_DATOS.md), [Arquitectura](ARQUITECTURA.md), [Decisiones](DECISIONES.md)

---

## 1. Por qué este documento

La primera versión de la documentación cubría estado del comandante, Spansh, frescura, peligro y extremos. La segunda ronda de investigación encontró dos cosas que cambian el diseño:

1. **Spansh `/api/trade/loops` (y `/trade/route`/`/enroute`) no filtra por facción** y devuelve paradas fuera de Union Cosmos, aunque se ancle en una estación UC. No se puede usar como planificador fiable "tal cual".
2. Existen **filtros y atributos de estación/mercado** (planetarias, portaaviones, permisos, prohibidas, distancia de llegada, pads) y **reglas de economía** (bodega/créditos/supply/demand) que deben estar en el MVP para que los resultados sean accionables y no solo teóricos.

Este documento prioriza lo que falta o debe reforzarse. Las decisiones están registradas en [DECISIONES.md](DECISIONES.md) (D-015 a D-018).

---

## 2. Imprescindible en el MVP (prioridad alta)

### B-01 — Planificador UC local sobre mercados cacheados

- **Problema:** no hay endpoint de Spansh que filtre rutas comerciales por `controlling_minor_faction`. Filtrar los resultados de `/trade/loops` después pierde la mayoría de combinaciones y no garantiza cobertura.
- **Debe existir:** un planificador local que:
  - resuelva origen/destino estación o sistema (4 combinaciones);
  - use solo estaciones UC con mercado;
  - construya/valide tramos con los mercados cacheados o descargados bajo demanda;
  - calcule loops de 2 a 5 paradas (MVP por defecto 2; búsqueda acotada con límites y tiempo máximo);
  - devuelva resultados explicables (estación resuelta, saltos, distancia, frescura, peligro, warnings).
- **Dependencia:** caché de mercados por estación (B-02). `spansh trade/loops` queda como comparación opcional post-MVP, nunca como fuente directa mostrada al usuario.
- **Referencia:** [D-015](DECISIONES.md), [Arquitectura §4.6](ARQUITECTURA.md#46-planificador-de-rutas-serviciosroutesp).

### B-02 — Caché de mercados por estación: sincronización completa y refresco bajo demanda

- **Problema original:** se creía que `stations/search` no daba precios y que había que descargar 1529 estaciones a ≤1 req/s (~25 min). **Verificado 2026-12-24:** `stations/search` **sí** devuelve `market[]`, `market_updated_at`, `prohibited_commodities`, `export_commodities` e `import_commodities`; los nulos se omiten. Además, 32 estaciones tienen datos de mercado sin flag `has_market`, 162 tienen flag sin datos y 27 están en 15 sistemas no UC.
- **Debe existir:**
  - una sincronización en segundo plano con `systems/search` (6 páginas) + `stations/search` (18 páginas, ya con mercados) + `GET /api/system/{id64}` para los 15 sistemas no UC; ~140–150 MB, minutos a ≤1 req/s, progreso visible y nunca en el arranque;
  - `has_market` (flag) y `has_market_data` (derivado de `market` no vacío) separados; el planificador usa `has_market_data`;
  - `GET /api/station/{market_id}` solo para detalle, refresco manual o mercado ausente/vencido, con cola única ≤1 req/s, dedupe y TTL 6 h;
  - fallback a dato viejo con `cache_stale=true` si Spansh falla; EDMC/EDDN pueden hacerlo más reciente.
- **Referencia:** [Modelo de datos §5](MODELO_DATOS.md#5-políticas-de-actualización-y-retención), [Operaciones §8](OPERACIONES.md#8-diagnóstico-y-solución-de-problemas), [K-037](../knowledge.md), [K-041](../knowledge.md).

### B-03 — Frescura del mercado correcta y ubicua (ítem obligatorio)

- **Debe incluir:**
  - fecha/hora UTC, edad legible, estado (`status`: `fresh`/fresco ≤7 d, `recent`/reciente 8–30 d, `old`/antiguo 31–90 d, `stale`/obsoleto >90 d, `unknown`/desconocido sin fecha) y fuente; distinto de `cache_stale`;
  - frescura por estación, por tramo y peor frescura de la ruta; nunca ocultar un tramo viejo;
  - filtro por defecto ≤30 días, con opción explícita de incluir antiguos/obsoletos/desconocidos y advertencia visible;
  - distinción entre frescura de estación y de cada commodity cuando haya mezcla de fuentes;
  - normalización de timestamps: `stations/search` y `/station/{id}` usan ISO UTC; los resultados de `/trade/*` usan epoch en segundos.
- **Ojo con Spansh:** el campo de API externo `max_price_age` es un **timestamp Unix de corte** (segundos), no días. Nuestro campo interno sigue siendo `max_price_age_days`; al llamar a Spansh se convierte a `int(now_ts - days*86400)`.
- **Referencia:** [D-004](DECISIONES.md), [RN-05](REQUISITOS.md#rn-05--frescura), [K-032](../knowledge.md).

### B-04 — Filtros de elegibilidad de estación y ruta

Deben existir en API, modelo y UI (con defaults conservadores revisables):

| Filtro | Default propuesto | Motivo |
|---|---|---|
| `allow_player_owned` (portaaviones de jugador) | `false` | Portaaviones efímeros, acceso restringido/mudanza; distorsionan frescura y rutas |
| `allow_restricted_access` (acceso restringido de carriers) | `false` | Solo aplica si se permiten carriers; evitar estaciones no atracables |
| `allow_planetary` | `true` | Muchas estaciones UC con mercado son planetarias; el usuario puede desactivarlo |
| `allow_permit_systems` (`needs_permit`) | `false` | No asumir permisos de sistemas UC |
| `allow_prohibited` (mercancías ilegales en destino) | `false` | Evitar multas/riesgo; mostrar `prohibited_commodities` |
| `requires_large_pad` | `false` (configurable/según nave) | Nave real o simulada; Mandalay no obliga a pad grande |
| `max_distance_to_arrival_ls` | `null` | Distancia de llegada afecta tiempo real; filtro opcional |
| `min_supply` / `min_demand` | `1` | Evitar toneladas irreales; deben ser >0 para poder operar |

- `allow_player_owned` no viene como campo booleano directo en `stations/search`: se deriva de `type`/`carrier_name`/`is_dssa_carrier` y `carrier_docking_access`. En el censo UC actual (2026-12-24) no hay carriers de jugador; probar la derivación con fixtures. Documentar la derivación en el adaptador.
- `needs_permit` está en `systems/search` (no en estación); se une por `system_id64`. Hay 0 sistemas UC con permiso actualmente.
- `prohibited_commodities` ya viene en `stations/search` (y en detalle); con `allow_prohibited=false` no se oferta en el destino una commodity de esa lista; la estación no se excluye por tener prohibidas.
- Filtros restrictivos con datos ausentes: `allow_planetary=false` excluye desconocidos; `requires_large_pad=true` excluye `has_large_pad` ausente/falso; `type` puede faltar (94 estaciones UC).
- **Referencia:** [RF-14](REQUISITOS.md#rf-14--filtros-de-elegibilidad-y-atributos-de-estación), [API §5](API.md#5-estaciones-y-mercados).

### B-05 — Economía con bodega, créditos, supply y demand reales

- **No puede faltar:**
  - `tons = min(cargo_capacity, supply_origen, demand_destino, floor(cash / buy_price_origen))` y exigir `supply > 0`, `demand > 0`, `buy_price > 0`, `sell_price > buy_price` para considerar operable el tramo (si faltan datos, no inventar toneladas).
  - Precio de compra en origen (`buy_price > 0`) y venta en destino (`sell_price > 0`); beneficio por tonelada y total del tramo.
  - **Caja secuencial y capital inicial mínimo del loop/ruta**: `cash=credits`; cada tramo gasta `tons*buy_price` y suma `tons*sell_price` antes del siguiente. `capital_needed` total = pico de caja `max_i(C_i − Σ_{j<i} profit_total_j)`, no suma ciega; si los créditos no alcanzan un tramo, reducir toneladas o advertir déficit.
  - En loops multi-tramo, encadenar compra/venta: no asumir carga infinita ni capital infinito.
  - Advertencias por demanda/supply limitados, precios de compra/venta ausentes, datos viejos o desconocidos.
  - Aclarar que repetir un loop modifica supply/demand y que el resultado es una estimación de una pasada.
- **Referencia:** [RF-15](REQUISITOS.md#rf-15--economía-y-lista-de-compraventa-por-tramo), [RN-02](REQUISITOS.md#rn-02--cálculo-de-beneficio-mvp), [Modelo de datos §6](MODELO_DATOS.md#6-cálculos-derivados-que-no-se-almacenan).

### B-06 — Normalización de commodities y nombres

- Spansh devuelve nombres con formato variable (`Gold`, `Advanced Medicines`, `Occupied Escape Pod` en detalle/loops; los datos EDMC/EDDN usan claves en minúscula). Hay que definir una **clave canónica** (p. ej. minúsculas, espacios colapsados; slug estable) y guardar `display_name` y `category` para mostrar y cruzar fuentes sin duplicados.
- Las listas de `prohibited_commodities` usan nombres de Spansh: normalizarlas con la misma función.
- **Referencia:** [RF-16](REQUISITOS.md#rf-16--normalización-de-datos), [Modelo de datos](MODELO_DATOS.md).

### B-07 — Integración EDMC/CAPI para mercado visitado

- Además del estado, el plugin debe reenviar `Market` (journal) y, si EDMC lo tiene en `cmdr_data`/CAPI, un **resumen sanitizado del mercado de la estación atracada** (sin tokens, solo commodities y timestamp). Así los mercados visitados se refrescan sin esperar a Spansh/EDDN.
- Si el CAPIData no expone el mercado de forma estable, no bloquear: el `Market` del journal y Spansh cubren el arranque; validar campos con fixture antes de implementarlo.
- Dedupe por `event_uid`; nunca reemplazar un precio más nuevo por uno más viejo; registrar fuente.
- **Referencia:** [RF-07](REQUISITOS.md#rf-07--integración-edmc-desde-el-mvp), [API §2](API.md#2-ingesta-edmc), [K-018](../knowledge.md).

---

## 3. Necesario para que sea usable y confiable (prioridad media-alta)

### B-08 — Atributos de estación visibles

- Mostrar tipo, `is_planetary`, portaaviones/`carrier_docking_access`/`is_dssa_carrier`, pads (S/M/L), `distance_to_arrival` (LS), servicios/economías, `prohibited_commodities`, visitas (`visits_6h/24h/7d/30d`) y `trending_24h`.
- **Visitas/trending no son peligro**: son señales de actividad (ayudan a estimar si el mercado está concurrido); mostrarlas como información, no como seguridad.
- **Referencia:** [RF-14](REQUISITOS.md#rf-14--filtros-de-elegibilidad-y-atributos-de-estación), [Modelo de datos](MODELO_DATOS.md).

### B-09 — Peligro y datos disponibles

- Mantener la fórmula acordada (seguridad + estado) y mostrar desglose. El estado disponible en Spansh es `controlling_minor_faction_state` (`War` 4, `Civil Unrest` 15, `Election` 9, `Boom` 5 en los 521 sistemas UC actuales); `state` viene nulo. Spansh expone además `thargoid_war_state` (nulo en UC), `power`, `power_state`; **no incluirlos en el score sin decisión expresa**, pero guardarlos como datos disponibles para una fase posterior y documentar que el score actual no cubre Thargoid/Powerplay.
- Si falta seguridad → `score=null`, `unknown=true`, etiqueta `Desconocido`; no inventar un valor ni un 20 base.
- **Referencia:** [RN-04](REQUISITOS.md#rn-04--peligrosidad-índice-0100), [D-008](DECISIONES.md).

### B-10 — Navegación práctica del resultado

- Cada tramo debe mostrar lista de compra/venta: cantidad de toneladas, commodity, precio compra/venta, profit; totales de la ruta.
- Copiar sistema/estación al portapapeles (para el mapa de galaxia); exportar CSV/JSON; más adelante overlay opcional con `EDMCModernOverlay`.
- Indicar `jumps` por tramo: 0 en el mismo sistema; en distinto sistema `ceil(distancia_ly / rango_efectivo)` (o ruta exacta `generic/route`/`NavRoute` como refinamiento posterior), validando contra `max_hop_distance_ly`.
- Mostrar combustible/necesidad de repostar si la estación no ofrece `Refuel`; no prometer autonomía infinita. El rango puede variar con carga/combustible; usar rango real del journal y permitir simulación.
- **Referencia:** [RF-15](REQUISITOS.md#rf-15--economía-y-lista-de-compraventa-por-tramo), [RF-17](REQUISITOS.md#rf-17--acciones-y-navegación-del-resultado), [Roadmap](ROADMAP.md).

### B-11 — Sincronización y estados degradados

- Mantener paginación desde `page=0`, `size=100`, cortes parciales persistentes y contadores reales (`counts`: 521 sistemas, 1738 estaciones, 1529 flag, 1399 con datos); no presentar muestras parciales como totales. La sincronización de estaciones ya trae mercados; los 15 sistemas no UC se completan con `GET /api/system/{id64}`.
- Mostrar última sincronización UC, última descarga de cada mercado, TTL y `stale`; permitir refresco manual sin bloquear la UI.
- Si no hay resultados, explicar cuáles filtros los descartaron (radio, frescura, pad, planetary, carrier, permit, prohibidas, peligro, supply/demand, capital) y ofrecer relajarlos.
- **Referencia:** [RF-02](REQUISITOS.md#rf-02--sincronización-de-sistemas-y-estaciones-uc), [RF-11](REQUISITOS.md#rf-11--interfaz-web), [Operaciones](OPERACIONES.md).

### B-12 — Reglas de parámetros Spansh verificadas y tests

- Form `application/x-www-form-urlencoded`; booleanos `0`/`1` (enviar `"false"` se interpretó como `1`); omitir = 0; `max_price_age` epoch de corte; `size=100`; `page` desde 0; resultados de loops con `market_updated_at` en segundos. `stations/search` devuelve `market[]` y omite campos nulos; `type` puede faltar; `has_market` no siempre coincide con datos reales.
- Verificar `parameters` devueltos por Spansh y tener fixtures de respuestas reales (sin red en tests).
- **Referencia:** [K-031 a K-034](../knowledge.md), [Anexo A](../INVESTIGACION.md#anexo-a--ejemplos-técnicos-probados-sin-credenciales).

---

## 4. Fuera del MVP (pero anotado)

- `route` y `enroute` completos (mismo modelo local; contrato reservado con `501` en MVP).
- EDDN selectivo `commodity-v3.0` en vivo; dumps galácticos de Spansh (~1.09 GB) no.
- Optimización avanzada de loops 3–5 con programación lineal/Pareto; en MVP búsqueda acotada y determinista.
- `allow_mined` (Spansh lo soporta en su job, pero el detalle de estación no marca claramente commodities minados; requiere clasificación propia).
- Peligro con Thargoid/Powerplay/BGS más allá de seguridad+estado.
- Cálculo exacto de combustible/saltos con `generic/route`, ingeniería/neutron.
- Overlay HUD, alertas, mapas/gráficos, sincronización pública.
- Inara (solo perfil/CG con app propia registrada).
- Migración híbrida opcional a Railway (backend + volumen single replica y plugin EDMC local por HTTPS; requiere auth/TLS/backups; ver D-019).
- **Anexo Guía de Ingeniería (módulo separado):** cubre la brecha de ingeniería/materiales/desbloqueo fuera del MVP. Documentación completa en [docs/ingenieria/README.md](ingenieria/README.md); fases E0–E8 en [docs/ingenieria/ROADMAP.md](ingenieria/ROADMAP.md) (prototipo local sin auth primero; Railway + Supabase en E7; D-024 a D-030).

---

## 5. Lista mínima antes de programar el MVP

**Estado (2026-12-25): puntos 1–10 implementados y verificados en backend y frontend (Fases 0–5).**

1. Planificador UC local + caché de mercados bajo demanda (no depender de `/trade/loops`). *(Fase 4)*
2. Filtros de elegibilidad (planetary, player-owned/restricted, permit, prohibited, pads, distance to arrival). *(Fase 4)*
3. Economía limitada por bodega/créditos/supply/demand y capital inicial pico. *(Fase 4)*
4. Commodities normalizadas (clave + display). *(Fase 3)*
5. Frescura como ítem en estación/tramo/ruta, con timestamps normalizados y fuente. *(Fases 3–4)*
6. Peligro actual con desglose; campos Thargoid/Powerplay guardados pero fuera del score. *(Fases 3–4)*
7. Atributos de estación visibles y advertencias de navegación (saltos, combustible, distancia LS). *(Fases 3–5)*
8. EDMC enviando estado y mercados visitados; journals como respaldo. *(Fases 2–5)*
9. Mensajes de “sin resultados” con motivos y opción de relajar filtros. *(Fases 4–5)*
10. Tests con fixtures Spansh/EDMC y verificación de que ningún secreto entra en repo/logs/respuestas. *(117 tests sin red)*
