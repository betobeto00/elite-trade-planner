# Guía de Ingeniería — anexo de Elite Trade Planner

- **Versión:** 0.16 (2026-12-30) — E1–E9 implementados; prototipo local y despliegue nube Railway + Supabase
- **Estado:** E0 aprobada, E1–E9 completados: E8 incluye ingeniería a pie Odyssey (E8.6) y E9 añade seguridad/rate-limiting, eficiencia, eficacia y caché ([ROADMAP](ROADMAP.md)). **Para retomar:** ver «Estado de traspaso (handoff)» en [ROADMAP](ROADMAP.md). Nube: `https://engineering-api-production-fa725732.up.railway.app` (login por enlace mágico; datos por usuario con RLS).
- **Relacionados:** [Requisitos](REQUISITOS.md), [Arquitectura](ARQUITECTURA.md), [Modelo de datos](MODELO_DATOS.md), [API](API.md), [Fuentes de datos](FUENTES_DATOS.md), [Roadmap](ROADMAP.md), [Operaciones](OPERACIONES.md), [Decisiones](../DECISIONES.md), [Informe de referencia](../INGENIERIA_KRATI.md)

---

## Qué es

**Guía de Ingeniería** es un módulo anexo de Elite Trade Planner que, dada una build de nave importada desde EDSY (o JSON/SLEF) y el estado real del comandante (materiales, progreso de ingenieros y loadout leídos de los journals), calcula en vivo:

1. Qué módulos de la build requieren ingeniería: blueprint, grado objetivo, experimental e ingeniero.
2. Qué ingenieros hay que desbloquear o subir de rango, con su cadena completa de referidos y requisitos de desbloqueo.
3. Qué materiales y datos se necesitan (desglosados por blueprint, grado y experimental) y cuáles faltan respecto al inventario actual.

Es la versión calculable y reutilizable del informe [INGENIERIA_KRATI.md](../INGENIERIA_KRATI.md), que se conserva como caso de referencia y prueba dorada del motor.

**No es** un planificador de rutas ni de comercio: no sustituye al MVP local de [Elite Trade Planner](../../README.md), sino que lo acompaña.

---

## Decisiones de encuadre

- **Mismo repo, app separada (D-024):** vive en `engineering/` dentro de este repositorio, como servicio propio; no importa ni modifica el backend SQLite del MVP local.
- **Prototipo 100 % local y sin auth primero (D-024):** `127.0.0.1:8788`, SQLite propio, lectura de journals en solo lectura y frontend estático local. Sin nube, sin cuentas, sin secretos.
- **Nube como evolución (D-029):** Railway (FastAPI + frontend) + Supabase (Postgres + Auth + RLS) y un agente local de sincronización autenticado (`engineering-sync`). Auth solo en la nube; el prototipo local sigue sin auth y solo loopback.
- **EDSY/SLEF como entrada principal (D-026):** se acepta el enlace de EDSY (`#/I=...`, gzip + base64url de un `Loadout`), SLEF JSON y `Loadout` de journal. Sin API oficial de EDSY; validación con builds reales en fase E3.
- **Catálogo reproducible y atribuido (D-025):** recetas/experimentales de EDEngineer (MIT, snapshot fijado); requisitos de desbloqueo curados y verificados con fecha; alias de materiales normalizados.
- **Alcance del prototipo:** ingeniería de **naves**. Ingenieros e ingeniería **a pie (Odyssey)** quedan fuera (se muestran como fuera de alcance si aparecen).
- **Descuento por estado actual (E8.1):** por defecto el plan calcula desde G1; con `use_loadout=true` (checkbox en la UI) descuenta grados y experimental ya aplicados en la nave activa si el `Loadout` coincide con la build.
- **Estimación de subida de rangos (E8.2):** el plan incluye aparte `rank_upgrades` con los materiales estimados (modelo orientativo `low_grade`) para subir de rango a los ingenieros con subida pendiente; se muestra en la sección «Materiales para subir rangos» y no se mezcla con el plan de ingeniería ni con los materiales de desbloqueo.
- **Exportación y aviso de inventario (E8.7–E8.8):** el Plan permite descargar la lista de materiales en CSV o JSON y muestra un aviso cuando el inventario cubre todos los materiales de la build; si quedan mercancías de desbloqueo manuales, indica cuántas revisar.
- **Comparación de builds (E8.5):** el Plan permite elegir una segunda build y comparar ambas con el mismo inventario: materiales combinados con faltantes, materiales compartidos o exclusivos e ingenieros únicos, compartidos y desbloqueados.
- **Orígenes y enlaces de materiales (E8.3):** cada material del Plan muestra sus pistas de origen del catálogo EDEngineer (traducidas al español) y enlaces externos para buscar farmeo y traders; la exportación CSV/JSON incluye el origen. No se usan datos en vivo ni rutas de comercio del MVP.
- **Perfil CAPI/EDMC (E8.4):** `engineering-sync` acepta `--capi-profile <json>` (o `-` para stdin) para importar la nave actual y su ingeniería desde un perfil CAPI/EDMC y combinarla con los materiales e ingenieros de los journals locales; sin tokens OAuth ni cambios en la API.

---

## Documentación del módulo

| Documento | Contenido |
|---|---|
| [REQUISITOS.md](REQUISITOS.md) | Propósito, alcance, actores, requisitos funcionales y no funcionales, reglas de negocio (tiradas, selección de ingeniero, cadenas, agregación) y criterios de aceptación |
| [ARQUITECTURA.md](ARQUITECTURA.md) | Componentes, estructura de carpetas, flujos (import EDSY, lectura de journals, cálculo de plan), seguridad local y evolución a Railway + Supabase |
| [MODELO_DATOS.md](MODELO_DATOS.md) | Esquema de catálogo, estado del comandante, builds y planes; tablas, claves y equivalencia SQLite/Postgres |
| [API.md](API.md) | Contrato REST local del prototipo: import, builds, plan, estado, ingenieros, catálogo y ajustes |
| [FUENTES_DATOS.md](FUENTES_DATOS.md) | EDEngineer, EDSY/SLEF/journal, datos de desbloqueo, alias, licencias y procedimiento de actualización |
| [ROADMAP.md](ROADMAP.md) | Fases E0–E8: documentación, catálogo, import, motor, estado/UI local, endurecimiento, nube y mejoras |
| [OPERACIONES.md](OPERACIONES.md) | Ejecución local del prototipo, rutas de datos, backups, diagnóstico y runbook futuro de Railway/Supabase |

---

## Resumen del flujo (objetivo)

```mermaid
flowchart LR
    EDSY[Enlace EDSY / SLEF / Loadout] --> IMP[Importador]
    JOUR[Journals locales] --> EST[Lector de estado]
    CAT[Catálogo: EDEngineer + curado] --> MOT[Motor de plan]
    IMP --> BUILD[(Builds)]
    BUILD --> MOT
    EST --> MOT
    MOT --> PLAN[Plan: materiales, ingenieros, cadena de desbloqueo]
    PLAN --> UI[UI local :8788]
```

## Caso de referencia

`docs/INGENIERIA_KRATI.md` (Krait Mk II `TA-27K`, 2026-12-29) define las expectativas de salida para la build de ejemplo y el snapshot de materiales/ingenieros de esa fecha: 33 tipos de material faltantes, cadenas Liz Ryder → Hera Tani → Broo Tarquin, Tod McQuinn → Selene Jean → Didi Vatermann y The Dweller → Lei Cheung → Ram Tah. El prototipo debe reproducir esos resultados sin red.
