# Operaciones — instalación, ejecución y mantenimiento local

- **Fecha:** 2026-12-25 (actualizado tras Fases 0–5; revisado con verificación en vivo de Spansh y locales)
- **Nota:** backend, frontend, plugin EDMC y scripts están implementados (Fases 0–5). Las rutas de EDMC, journals, `INARA API.txt`, plugins instalados (`BGS-Tally`, `EDMCModernOverlay`) y datos del comandante están verificados en este equipo. `stations/search` ya devuelve mercados, así que la sincronización es una sola pasada larga (18 páginas, ~140–150 MB), no 1529 peticiones.
- **Relacionados:** [Arquitectura](ARQUITECTURA.md), [API](API.md), [Roadmap](ROADMAP.md), [knowledge.md](../knowledge.md), [Herramientas](HERRAMIENTAS.md), [Brechas](BRECHAS.md)

---

## 1. Requisitos

- Windows (equipo del usuario).
- Python 3.13+ (hay 3.13 y 3.14.4 instalados; usar venv). Si una dependencia falla en 3.14, fijar 3.13.
- Node.js 24+ y npm (hay 24.15.0 / 11.12.1).
- EDMC instalado en `C:\Program Files (x86)\EDMarketConnector` con el comandante configurado.
- Elite Dangerous con journals en `%USERPROFILE%\Saved Games\Frontier Developments\Elite Dangerous`.
- No requiere permisos de administrador (el plugin va en `%LOCALAPPDATA%`).
- No requiere abrir puertos ni reglas de firewall: todo escucha en `127.0.0.1`.

---

## 2. Directorios de ejecución y secretos

| Ruta | Contenido | ¿Se versiona? |
|---|---|---|
| `C:\Users\DeadW\dev\Elite` | Código y documentación | Sí (repo git ya inicializado; `.gitignore` presente) |
| `C:\Users\DeadW\dev\Elite\INARA API.txt` | Key de Inara (secreto) | **Nunca** |
| `%LOCALAPPDATA%\EliteTradePlanner\config.json` | Ajustes no secretos | No |
| `%LOCALAPPDATA%\EliteTradePlanner\bridge.json` | URL local + token del puente EDMC (**secreto**) | No |
| `%LOCALAPPDATA%\EliteTradePlanner\data\app.db` | SQLite (+ `-wal`, `-shm`) | No |
| `%LOCALAPPDATA%\EliteTradePlanner\logs\` | Logs redactados | No |
| `%LOCALAPPDATA%\EliteTradePlanner\plugin_outbox.jsonl` | Outbox persistente del plugin | No |
| `%LOCALAPPDATA%\EDMarketConnector\plugins\EliteTradeBridge\` | Plugin instalado | No |

`.gitignore` mínimo si se inicializa git:

```gitignore
INARA API.txt
.env
.venv/
__pycache__/
*.pyc
node_modules/
frontend/dist/
data/
*.db
*.db-wal
*.db-shm
bridge.json
plugin_outbox.jsonl
logs/
.DS_Store
```

---

## 3. Puesta en marcha (desarrollo y producción local)

```powershell
# 1) Backend
cd C:\Users\DeadW\dev\Elite
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .\backend[dev]

# 2) Frontend
cd frontend
npm install
npm run build          # producción local; en desarrollo: npm run dev (5173)

# 3) Arrancar backend (sirve API y, en producción, el frontend)
cd ..\backend
uvicorn app.main:app --host 127.0.0.1 --port 8787
```

- Abrir `http://127.0.0.1:8787/` (o `http://127.0.0.1:5173/` en desarrollo).
- Al primer arranque se crean `config.json`, `bridge.json` y la base de datos con migraciones.
- Scripts disponibles: `scripts\dev.ps1` (backend en 8787 + Vite en 5173), `scripts\run.ps1` (producción local en 8787 con el frontend compilado) y `scripts\install_plugin.ps1` (plugin EDMC).
- `frontend/dist` está ignorado por git: tras clonar o cambiar el frontend, ejecutar `cd frontend; npm install; npm run build`. Si `dist` no existe, el backend responde en `/` con un mensaje de estado en JSON en lugar de la interfaz.
- **Nunca** usar `--host 0.0.0.0` ni exponer el puerto en el router.

---

## 4. Instalación del plugin EDMC

1. Arrancar el backend al menos una vez para que exista `%LOCALAPPDATA%\EliteTradePlanner\bridge.json`.
2. Instalar el plugin (copia `load.py` y `bridge.py`; no toca `config.toml` de EDMC):

```powershell
.\scripts\install_plugin.ps1
# Opcional: -PluginsDir <ruta> -DataDir <ruta> para instalaciones no estándar
```

3. Reiniciar EDMC (si estaba abierto, el plugin no se carga hasta reiniciar).
4. Comprobar en el log del plugin (`%LOCALAPPDATA%\EliteTradePlanner\logs\plugin.log`) y en el de EDMC (`%LOCALAPPDATA%\EDMarketConnector\logs\EDMarketConnector-debug.log`) que el plugin carga sin errores, y en la app que `GET /api/health` muestra `edmc_bridge.connected=true` y eventos recientes tras jugar o abrir EDMC con el juego.
5. Convive con los plugins existentes (`BGS-Tally`, `EDMCModernOverlay`, integrados de Inara/EDDN/EDSM); no se modifica `config.toml` de EDMC.

**Notas:**

- El plugin lee `bridge.json` en cada envío; si el backend aún no había creado el archivo, reintenta sin bloquear EDMC.
- Si el backend está apagado durante una sesión, los eventos quedan en `plugin_outbox.jsonl` y se envían al volver (con backoff). El outbox no debe crecer sin control: el worker compacta tras confirmación (`202`).
- Si se rota el token (borrando `bridge.json` y reiniciando backend), el plugin fallará con `401` hasta reiniciar EDMC o recargar `bridge.json`.

---

## 5. Primera ejecución (checklist)

1. `GET /api/health` → `status: ok`.
2. `GET /api/commander/state` → muestra Mandalay, Rajito, rango ~53.51 ly (o el estado actual si se jugó después).
3. Lanzar sincronización Spansh (`POST /api/sync/spansh` o botón en Ajustes/Estaciones); tarda ~1–2 min a ≤1 req/s y descarga ~140–150 MB. Al terminar, `GET /api/sync/status` debe mostrar cifras coherentes con el censo (referencia 2026-12-25: `systems_uc=522`, `stations_uc=1738`, `stations_with_market=1529` (flag), `stations_with_market_data=1399`, `market_quotes=266940`, `extra_systems=19` sistemas no UC con estaciones UC, `skipped_stations=0`). Comprobar `GET /api/stations/3224557824/market` (Reeves Orbital) y `GET /api/stations?origin=3382588642010`.
4. Abrir `http://127.0.0.1:8787/` en el navegador: **Panel** muestra estado del comandante, salud y resumen UC; **Estaciones UC** lista con filtros; **Planificador** crea jobs; **Ajustes** guarda configuración, sincroniza y muestra diagnóstico.
5. Planificador por API: `POST /api/routes/loops` con `{"origin":{"type":"system","system_id64":3382588642010},"loop_size":2}` devuelve `202` y `job_id`; `GET /api/routes/jobs/{job_id}` hasta `status=done`. Como los mercados UC pueden tener datos antiguos y el grafo acotado puede no tener un ciclo cerrado hacia el ancla según filtros, probar también con una estación con ciclo conocido (referencia 2026-12-25: `origin={"type":"station","market_id":4209187843}` (Wise Beacon) → 3 loops de 2 paradas, 57 024 CR, 27 320 CR de capital pico; con los ajustes por defecto y origen Rajito → 5 loops reales). Un job debe terminar en segundos si no hay que refrescar mercados; si refresca, respeta ≤1 req/s y el máximo de 10 descargas por job.
6. Abrir una estación conocida (p. ej. `market_id 3224557824`, Reeves Orbital en Rajito, ~85 commodities, `market_updated_at 2026-12-23T22:46:40Z`) y verificar mercado + **Frescura del mercado** (fecha, edad, estado, fuente).
7. Planificar un loop desde la pestaña Planificador:
   - Origen: Rajito (sistema) o una estación (botón «Origen» en Estaciones UC).
   - Destino: vacío o una estación/sistema UC; probar las 4 combinaciones.
   - Radio 100 ly, antigüedad máxima 30 días (solo 172 estaciones UC con datos cumplen ≤30 días; si no hay resultados, ampliar con advertencia).
   - Resultado con estación concreta, beneficio, capital pico, saltos, frescura y peligro por tramo; exportar CSV/JSON.
8. Apagar backend, jugar/abrir EDMC un momento, arrancar backend: confirmar reenvío desde outbox y estado actualizado.
9. Apagar EDMC y abrir backend: confirmar lectura de journals y etiqueta de estado/antigüedad.

---

## 6. Uso diario y orden de arranque

1. Arrancar backend (y mantenerlo mientras se usa la app).
2. Opcional: abrir EDMC (si se juega, EDMC es la vía principal en vivo).
3. Abrir la app en el navegador.
4. Al terminar, cerrar el navegador; se puede cerrar backend y EDMC en cualquier orden.

Si se juega sin backend encendido y sin EDMC, los journals guardan los eventos; al arrancar la app se recorre el último estado válido.

---

## 7. Mantenimiento y copias de seguridad

- **Backup SQLite** con la app cerrada: copiar `%LOCALAPPDATA%\EliteTradePlanner\data\app.db*` (incluye `-wal`/`-shm`), o usar `VACUUM INTO 'backup.db'` con la CLI de SQLite si está disponible.
- **Datos reconstruibles:** sistemas/estaciones/mercados se pueden volver a sincronizar desde Spansh (respetando rate limit). El estado del comandante se reconstruye desde journals recientes; el outbox pendiente conviene no borrarlo.
- **Retención:** `ingest_events` ~30 días; `jobs` últimos 200/7 días; `sync_runs` últimos 100; logs rotados por tamaño/día.
- **Actualizar config:** editar Ajustes de la app (`PUT /api/settings`) o `config.json` con la app cerrada; no tocar `bridge.json` salvo rotación.
- **Rotación de secretos:** si se sospecha filtración de `INARA API.txt` o `bridge.json`, rotar/regenerar y revisar logs; la key de Inara no la usa el MVP.

---

## 8. Diagnóstico y solución de problemas

| Síntoma | Causa probable | Acción |
|---|---|---|
| El estado no cambia con EDMC abierto | Plugin no instalado/cargado, app apagada o token desincronizado | Revisar log EDMC; comprobar `bridge.json`; reiniciar EDMC y backend; `GET /api/health` |
| `outbox_pending` crece | Backend apagado o error de conexión | Arrancar backend; revisar puerto/firewall local; el plugin reintenta solo |
| Plugin no aparece en EDMC | Ruta/nombre incorrecto o falta `load.py` en la raíz de la carpeta | Debe ser `...\plugins\EliteTradeBridge\load.py`; reiniciar EDMC |
| `401` en ingesta | Token distinto o `bridge.json` regenerado | Reiniciar EDMC; si no, recopiar/verificar `bridge.json` (no pegarlo en chats/logs) |
| Estado marcado "última sesión conocida" | Juego/EDMC cerrados o `Status.json` viejo | Normal si no se juega; al jugar se actualiza por EDMC/journal |
| Sincronización Spansh incompleta | Timeout/rate limit, paginación mal hecha o corte durante ~140 MB | Reintentar; el backend pagina desde `page=0`, persiste cada página y tolera campos nulos; revisar logs; no bajar el intervalo de 1 s |
| Estación UC sin coords/radio | Está en un sistema no controlado por UC y falta el sistema en la BD (sincronización antigua o fallo de `GET /api/system/{id64}`) | Ejecutar sincronización `all` para traer los sistemas extra (19 el 2026-12-25); mientras falten coords, esas estaciones se excluyen del radio con advertencia |
| `409` al sincronizar | Ya hay una sincronización en curso | Esperar y consultar `GET /api/sync/status` |
| Mercados viejos o sin rutas | Filtro de frescura por defecto (30 días); 788 de 1399 estaciones UC con datos superan 180 días y solo 172 tienen ≤30 días (2026-12-24) | Ver el ítem de frescura; ampliar antigüedad/radio o activar "incluir antiguos/obsoletos" con advertencia |
| El planificador `loops` tarda mucho | Refresco de mercados ausentes/vencidos bajo demanda (≤1 req/s); con la sincronización hecha casi todo está cacheado | Ver progreso del job (etapa/mercados); esperar o reducir radio/candidatos; no es cálculo Spansh |
| Resultados con estaciones no UC | Se estaba usando `/api/trade/loops` de Spansh como motor | El MVP usa planificador **local**; validar paradas UC con mercado en SQLite; nunca mostrar `/trade/*` crudo |
| `max_price_age` raro o filtra mal | Spansh espera timestamp epoch de corte, no días | Interno `max_price_age_days` → `int(now - days*86400)`; el planificador local no llama a `/trade/*` |
| Booleanos Spansh no aplican | `"false"` en form se interpreta como 1 | Enviar `"0"`/`"1"` u omitir; nunca `"false"`/`"true"` |
| Campos ausentes en `stations/search` | Spansh omite nulos (`has_market`, `market_updated_at`, `type`, `carrier_*`) | Parsear con `.get()`; usar `has_market_data` (no solo `has_market`); 32 estaciones tienen mercado sin flag y 94 no tienen `type` |
| Fechas de mercado incomparables | Mezcla ISO UTC y epoch | Normalizar a ISO UTC en el adaptador (search/station ISO; `/trade/*` epoch) |
| Commodity duplicada | Title Case Spansh vs minúsculas EDMC/EDDN | Usar `commodity_key` canónica + `display_name`; no agrupar por texto visible |
| `cmdr_data` no trae mercado | Resumen CAPI sin mercado en ese evento | No bloquea el MVP; aceptar `Market`/journal si llegan y usar Spansh como fallback |
| `429`/errores de Spansh | Límite de tasa o saturación | El cliente reintenta con backoff; no lanzar sincronizaciones simultáneas |
| `KeyError 'Hot'` en log EDMC (inara.py:808) | Bug conocido del plugin de Inara de EDMC | No afecta a esta app; no es bloqueante |
| Puerto 8787 ocupado | Otro proceso | Cambiar puerto en `config.json` y en `bridge.json` (`url`); reiniciar |
| La raíz `/` devuelve JSON en vez de la interfaz | `frontend/dist` no existe (ignorado por git) | Ejecutar `cd frontend; npm install; npm run build` y recargar |
| Job del planificador con error `INVALID_REQUEST` | La estación ancla/extremo no tiene datos de mercado o falló el refresco sin caché | Revisar la estación en Estaciones UC; sincronizar o refrescar su mercado; probar otro origen |
| Dependencia falla en Python 3.14 | Incompatibilidad puntual | Crear venv con `py -3.13` |
| `websearch`/fetch de Inara o EDSM bloqueado | Bot protection/Cloudflare | Usar API directa o `r.jina.ai` solo para docs; no afecta a la app |

Logs:

- Backend: `%LOCALAPPDATA%\EliteTradePlanner\logs\backend.log` (rotado 1 MB × 3, redactado; sin tokens/claves).
- Plugin EDMC: `%LOCALAPPDATA%\EliteTradePlanner\logs\plugin.log` (rotado 500 KB × 2, redactado; sin tokens).
- EDMC: `%LOCALAPPDATA%\EDMarketConnector\logs\EDMarketConnector-debug.log` (incluye líneas de plugins).
- Outbox: `%LOCALAPPDATA%\EliteTradePlanner\plugin_outbox.jsonl` (no contiene secretos; evidencia eventos pendientes).

---

## 9. Seguridad operativa

- Bind exclusivo `127.0.0.1`; nunca publicar el puerto.
- **Despliegue del MVP (D-019):** local-first; no desplegar en Railway ni abrir `0.0.0.0`. Una migración híbrida futura (backend + volumen en Railway y plugin EDMC local por HTTPS) requeriría autenticación de UI/API, TLS, backups y una única réplica; queda fuera del MVP.
- `bridge.json` y `INARA API.txt` son secretos: no incluirlos en capturas, logs, issues ni repositorios.
- No reutilizar la API key de Inara para otros fines; la app no la necesita en el MVP.
- No extraer tokens de `config.toml` de EDMC; el flujo CAPI pasa por EDMC.
- Mantener `.gitignore` antes del primer commit; comprobar `git status --ignored` y buscar cadenas sensibles antes de subir.
- Si se comparte el equipo, usar permisos de usuario para `%LOCALAPPDATA%\EliteTradePlanner\`.

---

## 10. Referencias locales

- Key Inara: `C:\Users\DeadW\dev\Elite\INARA API.txt` (no abrir en herramientas que vuelquen contenido a logs compartidos).
- Config EDMC: `%LOCALAPPDATA%\EDMarketConnector\config.toml` (contiene credenciales; no versionar).
- Journals: `%USERPROFILE%\Saved Games\Frontier Developments\Elite Dangerous`.
- Investigación: [INVESTIGACION.md](../INVESTIGACION.md) · Problemas/soluciones: [knowledge.md](../knowledge.md) · [Herramientas](HERRAMIENTAS.md) · [Brechas](BRECHAS.md).
