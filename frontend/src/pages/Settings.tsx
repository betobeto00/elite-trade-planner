import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import {
  ApiError,
  deleteSimulation,
  errorMessage,
  getCommanderState,
  getDiagnostics,
  getSettings,
  getSyncStatus,
  putSimulation,
  startSync,
  updateSettings,
} from '../api'
import type {
  CommanderState,
  Diagnostics,
  SettingsResponse,
  SettingsSpansh,
  SyncStatus,
} from '../api'
import { formatCredits, formatDateTime, formatNumber } from '../format'

type DefaultsForm = {
  searchRadius: string
  maxPriceAgeEnabled: boolean
  maxPriceAgeDays: string
  loopSize: string
  top: string
  maxCandidates: string
  allowPlanetary: boolean
  allowPlayerOwned: boolean
  allowRestricted: boolean
  allowPermit: boolean
  allowProhibited: boolean
  requiresLargePad: boolean
  maxArrivalEnabled: boolean
  maxArrival: string
  minSupply: string
  minDemand: string
  maxDangerEnabled: boolean
  maxDanger: string
}

type SpanshForm = {
  minInterval: string
  ttlHours: string
  pollSeconds: string
}

function parseNumber(text: string, label: string, integer = false): number {
  const normalized = text.trim().replace(',', '.')
  const value = Number(normalized)
  if (!normalized || !Number.isFinite(value)) throw new Error(`${label} no es un número válido`)
  if (integer && !Number.isInteger(value)) throw new Error(`${label} debe ser entero`)
  return value
}

function defaultsToForm(defaults: SettingsResponse['defaults']): DefaultsForm {
  return {
    searchRadius: String(defaults.search_radius_ly),
    maxPriceAgeEnabled: defaults.max_price_age_days !== null,
    maxPriceAgeDays: String(defaults.max_price_age_days ?? 30),
    loopSize: String(defaults.loop_size),
    top: String(defaults.top),
    maxCandidates: String(defaults.max_candidates),
    allowPlanetary: defaults.allow_planetary,
    allowPlayerOwned: defaults.allow_player_owned,
    allowRestricted: defaults.allow_restricted_access,
    allowPermit: defaults.allow_permit_systems,
    allowProhibited: defaults.allow_prohibited,
    requiresLargePad: defaults.requires_large_pad,
    maxArrivalEnabled: defaults.max_distance_to_arrival_ls !== null,
    maxArrival: String(defaults.max_distance_to_arrival_ls ?? 2000),
    minSupply: String(defaults.min_supply),
    minDemand: String(defaults.min_demand),
    maxDangerEnabled: defaults.max_danger !== null,
    maxDanger: String(defaults.max_danger ?? 30),
  }
}

function spanshToForm(spansh: SettingsSpansh): SpanshForm {
  return {
    minInterval: String(spansh.min_interval_seconds),
    ttlHours: String(spansh.market_cache_ttl_hours),
    pollSeconds: String(spansh.job_poll_seconds),
  }
}

export function Settings() {
  const [settings, setSettings] = useState<SettingsResponse | null>(null)
  const [defaultsForm, setDefaultsForm] = useState<DefaultsForm | null>(null)
  const [spanshForm, setSpanshForm] = useState<SpanshForm | null>(null)
  const [settingsError, setSettingsError] = useState<string | null>(null)
  const [settingsMessage, setSettingsMessage] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  const [syncStatus, setSyncStatus] = useState<SyncStatus | null>(null)
  const [syncError, setSyncError] = useState<string | null>(null)
  const [syncMessage, setSyncMessage] = useState<string | null>(null)
  const [syncing, setSyncing] = useState(false)

  const [commander, setCommander] = useState<CommanderState | null>(null)
  const [commanderMissing, setCommanderMissing] = useState<string | null>(null)
  const [simCredits, setSimCredits] = useState('')
  const [simCargo, setSimCargo] = useState('')
  const [simCount, setSimCount] = useState('')
  const [simRange, setSimRange] = useState('')
  const [simError, setSimError] = useState<string | null>(null)
  const [simMessage, setSimMessage] = useState<string | null>(null)

  const [diagnostics, setDiagnostics] = useState<Diagnostics | null>(null)
  const [diagnosticsError, setDiagnosticsError] = useState<string | null>(null)
  const [diagnosticsLoading, setDiagnosticsLoading] = useState(false)

  const loadCommander = useCallback(async () => {
    try {
      const state = await getCommanderState()
      setCommander(state)
      setCommanderMissing(null)
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setCommander(null)
        setCommanderMissing(err.message)
      } else {
        setSimError(errorMessage(err))
      }
    }
  }, [])

  useEffect(() => {
    let active = true
    const load = async () => {
      try {
        const res = await getSettings()
        if (!active) return
        setSettings(res)
        setDefaultsForm(defaultsToForm(res.defaults))
        setSpanshForm(spanshToForm(res.spansh))
      } catch (err) {
        if (active) setSettingsError(errorMessage(err))
      }
    }
    void load()
    void loadCommander()
    const loadSync = () => {
      getSyncStatus()
        .then((res) => {
          if (active) {
            setSyncStatus(res)
            setSyncError(null)
          }
        })
        .catch((err: unknown) => {
          if (active) setSyncError(errorMessage(err))
        })
    }
    loadSync()
    const timer = window.setInterval(loadSync, 3000)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [loadCommander])

  const saveSettings = async (event: FormEvent) => {
    event.preventDefault()
    if (!defaultsForm || !spanshForm) return
    setSettingsError(null)
    setSettingsMessage(null)
    let patch: { defaults: SettingsResponse['defaults']; spansh: SettingsSpansh }
    try {
      patch = {
        defaults: {
          search_radius_ly: parseNumber(defaultsForm.searchRadius, 'Radio', true),
          max_price_age_days: defaultsForm.maxPriceAgeEnabled
            ? parseNumber(defaultsForm.maxPriceAgeDays, 'Antigüedad máxima', true)
            : null,
          loop_size: parseNumber(defaultsForm.loopSize, 'Paradas', true),
          top: parseNumber(defaultsForm.top, 'Top', true),
          max_candidates: parseNumber(defaultsForm.maxCandidates, 'Candidatos por sistema', true),
          allow_planetary: defaultsForm.allowPlanetary,
          allow_player_owned: defaultsForm.allowPlayerOwned,
          allow_restricted_access: defaultsForm.allowRestricted,
          allow_permit_systems: defaultsForm.allowPermit,
          allow_prohibited: defaultsForm.allowProhibited,
          requires_large_pad: defaultsForm.requiresLargePad,
          max_distance_to_arrival_ls: defaultsForm.maxArrivalEnabled
            ? parseNumber(defaultsForm.maxArrival, 'Distancia máxima a llegada')
            : null,
          min_supply: parseNumber(defaultsForm.minSupply, 'Supply mínimo', true),
          min_demand: parseNumber(defaultsForm.minDemand, 'Demand mínimo', true),
          max_danger: defaultsForm.maxDangerEnabled
            ? parseNumber(defaultsForm.maxDanger, 'Peligro máximo', true)
            : null,
        },
        spansh: {
          min_interval_seconds: parseNumber(spanshForm.minInterval, 'Intervalo Spansh'),
          market_cache_ttl_hours: parseNumber(spanshForm.ttlHours, 'TTL de mercado'),
          job_poll_seconds: parseNumber(spanshForm.pollSeconds, 'Polling de jobs'),
        },
      }
    } catch (err) {
      setSettingsError(errorMessage(err))
      return
    }
    setSaving(true)
    try {
      const res = await updateSettings(patch)
      setSettings(res)
      setDefaultsForm(defaultsToForm(res.defaults))
      setSpanshForm(spanshToForm(res.spansh))
      setSettingsMessage('Ajustes guardados.')
    } catch (err) {
      setSettingsError(errorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  const launchSync = async (kind: 'all' | 'systems' | 'stations') => {
    setSyncError(null)
    setSyncMessage(null)
    setSyncing(true)
    try {
      const res = await startSync(kind)
      setSyncMessage(`Sincronización #${res.sync_id} iniciada (${kind}).`)
      const status = await getSyncStatus()
      setSyncStatus(status)
    } catch (err) {
      setSyncError(errorMessage(err))
    } finally {
      setSyncing(false)
    }
  }

  const saveSimulation = async () => {
    setSimError(null)
    setSimMessage(null)
    const overrides: Record<string, number> = {}
    try {
      if (simCredits.trim()) overrides.credits = parseNumber(simCredits, 'Créditos', true)
      if (simCargo.trim()) overrides.cargo_capacity = parseNumber(simCargo, 'Bodega', true)
      if (simCount.trim()) overrides.cargo_count = parseNumber(simCount, 'Carga actual', true)
      if (simRange.trim()) overrides.max_jump_range = parseNumber(simRange, 'Rango de salto')
    } catch (err) {
      setSimError(errorMessage(err))
      return
    }
    if (Object.keys(overrides).length === 0) {
      setSimError('Introduce al menos un valor para simular.')
      return
    }
    try {
      const state = await putSimulation(overrides)
      setCommander(state)
      setSimCredits('')
      setSimCargo('')
      setSimCount('')
      setSimRange('')
      setSimMessage('Overrides de simulación guardados.')
    } catch (err) {
      setSimError(errorMessage(err))
    }
  }

  const clearSimulation = async () => {
    setSimError(null)
    setSimMessage(null)
    try {
      const state = await deleteSimulation()
      setCommander(state)
      setSimMessage('Overrides de simulación eliminados.')
    } catch (err) {
      setSimError(errorMessage(err))
    }
  }

  const loadDiagnostics = async () => {
    setDiagnosticsLoading(true)
    setDiagnosticsError(null)
    try {
      setDiagnostics(await getDiagnostics())
    } catch (err) {
      setDiagnosticsError(errorMessage(err))
    } finally {
      setDiagnosticsLoading(false)
    }
  }

  const setD = (patch: Partial<DefaultsForm>) =>
    setDefaultsForm((current) => (current ? { ...current, ...patch } : current))
  const setS = (patch: Partial<SpanshForm>) =>
    setSpanshForm((current) => (current ? { ...current, ...patch } : current))

  const lastRun = syncStatus?.last_run ?? null
  const counts = lastRun?.counts ?? null

  return (
    <section>
      <div className="section-head">
        <h2>Ajustes</h2>
      </div>

      {settings && defaultsForm && spanshForm && (
        <form className="card" onSubmit={(e) => void saveSettings(e)}>
          <h3>Valores por defecto</h3>
          <div className="form-grid">
            <label>
              Radio de búsqueda (ly)
              <input
                type="number"
                min="1"
                max="1000"
                step="1"
                value={defaultsForm.searchRadius}
                onChange={(e) => setD({ searchRadius: e.target.value })}
              />
            </label>
            <label>
              Paradas del loop (2–5)
              <input
                type="number"
                min="2"
                max="5"
                step="1"
                value={defaultsForm.loopSize}
                onChange={(e) => setD({ loopSize: e.target.value })}
              />
            </label>
            <label>
              Top resultados (1–50)
              <input
                type="number"
                min="1"
                max="50"
                step="1"
                value={defaultsForm.top}
                onChange={(e) => setD({ top: e.target.value })}
              />
            </label>
            <label>
              Candidatos por extremo (1–20)
              <input
                type="number"
                min="1"
                max="20"
                step="1"
                value={defaultsForm.maxCandidates}
                onChange={(e) => setD({ maxCandidates: e.target.value })}
              />
            </label>
            <label>
              Supply mínimo
              <input
                type="number"
                min="1"
                step="1"
                value={defaultsForm.minSupply}
                onChange={(e) => setD({ minSupply: e.target.value })}
              />
            </label>
            <label>
              Demand mínimo
              <input
                type="number"
                min="1"
                step="1"
                value={defaultsForm.minDemand}
                onChange={(e) => setD({ minDemand: e.target.value })}
              />
            </label>
            <div className="limit-group">
              <label className="check">
                <input
                  type="checkbox"
                  checked={defaultsForm.maxPriceAgeEnabled}
                  onChange={(e) => setD({ maxPriceAgeEnabled: e.target.checked })}
                />
                Límite de antigüedad (días)
              </label>
              {defaultsForm.maxPriceAgeEnabled && (
                <input
                  type="number"
                  min="0"
                  max="3650"
                  step="1"
                  value={defaultsForm.maxPriceAgeDays}
                  onChange={(e) => setD({ maxPriceAgeDays: e.target.value })}
                />
              )}
            </div>
            <div className="limit-group">
              <label className="check">
                <input
                  type="checkbox"
                  checked={defaultsForm.maxArrivalEnabled}
                  onChange={(e) => setD({ maxArrivalEnabled: e.target.checked })}
                />
                Distancia máx. a llegada (LS)
              </label>
              {defaultsForm.maxArrivalEnabled && (
                <input
                  type="number"
                  min="0"
                  step="1"
                  value={defaultsForm.maxArrival}
                  onChange={(e) => setD({ maxArrival: e.target.value })}
                />
              )}
            </div>
            <div className="limit-group">
              <label className="check">
                <input
                  type="checkbox"
                  checked={defaultsForm.maxDangerEnabled}
                  onChange={(e) => setD({ maxDangerEnabled: e.target.checked })}
                />
                Peligro máximo (0–100)
              </label>
              {defaultsForm.maxDangerEnabled && (
                <input
                  type="number"
                  min="0"
                  max="100"
                  step="1"
                  value={defaultsForm.maxDanger}
                  onChange={(e) => setD({ maxDanger: e.target.value })}
                />
              )}
            </div>
          </div>
          <div className="checks">
            <label className="check">
              <input
                type="checkbox"
                checked={defaultsForm.allowPlanetary}
                onChange={(e) => setD({ allowPlanetary: e.target.checked })}
              />
              Permitir planetarias
            </label>
            <label className="check">
              <input
                type="checkbox"
                checked={defaultsForm.allowPlayerOwned}
                onChange={(e) => setD({ allowPlayerOwned: e.target.checked })}
              />
              Portaaviones de jugador
            </label>
            <label className="check">
              <input
                type="checkbox"
                checked={defaultsForm.allowRestricted}
                onChange={(e) => setD({ allowRestricted: e.target.checked })}
              />
              Acceso restringido
            </label>
            <label className="check">
              <input
                type="checkbox"
                checked={defaultsForm.allowPermit}
                onChange={(e) => setD({ allowPermit: e.target.checked })}
              />
              Sistemas con permiso
            </label>
            <label className="check">
              <input
                type="checkbox"
                checked={defaultsForm.allowProhibited}
                onChange={(e) => setD({ allowProhibited: e.target.checked })}
              />
              Permitir commodities prohibidas
            </label>
            <label className="check">
              <input
                type="checkbox"
                checked={defaultsForm.requiresLargePad}
                onChange={(e) => setD({ requiresLargePad: e.target.checked })}
              />
              Requerir pad grande
            </label>
          </div>

          <h3>Spansh y jobs</h3>
          <div className="form-grid">
            <label>
              Intervalo mínimo Spansh (s, 0.5–60)
              <input
                type="number"
                min="0.5"
                max="60"
                step="0.1"
                value={spanshForm.minInterval}
                onChange={(e) => setS({ minInterval: e.target.value })}
              />
            </label>
            <label>
              TTL de caché de mercado (h, 1–168)
              <input
                type="number"
                min="1"
                max="168"
                step="0.5"
                value={spanshForm.ttlHours}
                onChange={(e) => setS({ ttlHours: e.target.value })}
              />
            </label>
            <label>
              Polling de jobs (s, 1–60)
              <input
                type="number"
                min="1"
                max="60"
                step="0.5"
                value={spanshForm.pollSeconds}
                onChange={(e) => setS({ pollSeconds: e.target.value })}
              />
            </label>
          </div>
          <div className="actions">
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Guardando…' : 'Guardar ajustes'}
            </button>
            {settingsMessage && <span className="ok-text">{settingsMessage}</span>}
          </div>
          {settingsError && <p className="error">{settingsError}</p>}
        </form>
      )}
      {!settings && !settingsError && <p className="card">Cargando ajustes…</p>}

      <div className="grid-2">
        <div className="card">
          <h3>Sincronización Spansh</h3>
          <p className="muted small">
            Sincroniza sistemas y estaciones UC con sus mercados. Respeta ≤1 req/s y tarda varios
            minutos; el progreso se actualiza automáticamente.
          </p>
          <div className="actions">
            <button type="button" className="btn btn-primary" disabled={syncing || syncStatus?.running} onClick={() => void launchSync('all')}>
              Sincronizar todo
            </button>
            <button type="button" className="btn" disabled={syncing || syncStatus?.running} onClick={() => void launchSync('systems')}>
              Solo sistemas
            </button>
            <button type="button" className="btn" disabled={syncing || syncStatus?.running} onClick={() => void launchSync('stations')}>
              Solo estaciones
            </button>
          </div>
          {syncMessage && <p className="ok-text">{syncMessage}</p>}
          {syncError && <p className="error">{syncError}</p>}
          {lastRun && (
            <>
              <p className="muted small">
                Última ejecución: #{lastRun.id} · {lastRun.kind} · {lastRun.status} ·{' '}
                {formatDateTime(lastRun.finished_at ?? lastRun.started_at)}
              </p>
              {syncStatus?.running && (
                <div className="progress-bar" role="progressbar" aria-label="Sincronización en curso">
                  <div className="progress-bar-fill" />
                </div>
              )}
              {counts && (
                <dl className="kv">
                  {Object.entries(counts).map(([key, value]) => (
                    <div key={key} className="kv-row">
                      <dt>{key}</dt>
                      <dd>{value === null ? '—' : String(value)}</dd>
                    </div>
                  ))}
                </dl>
              )}
              {lastRun.error && <p className="error">{lastRun.error}</p>}
            </>
          )}
          {settings && (
            <p className="muted small">
              Puente EDMC: {settings.bridge.connected ? 'conectado' : 'sin conexión'}
              {settings.bridge.last_event_at
                ? ` · último evento ${formatDateTime(settings.bridge.last_event_at)}`
                : ''}{' '}
              · pendientes en outbox: {settings.bridge.outbox_pending}
            </p>
          )}
        </div>

        <div className="card">
          <h3>Simulación del comandante</h3>
          <p className="muted small">
            Los overrides no cambian el estado real. El planificador los usa solo si marcas
            «Usar overrides de simulación».
          </p>
          {commanderMissing && <p className="empty">{commanderMissing}</p>}
          {commander && (
            <>
              <dl className="kv">
                <dt>Real</dt>
                <dd>
                  Bodega {commander.cargo?.capacity ?? '—'} t · Créditos{' '}
                  {formatCredits(commander.credits)} · Rango{' '}
                  {formatNumber(commander.max_jump_range, ' ly')}
                </dd>
                <dt>Overrides activos</dt>
                <dd>
                  {commander.simulation_overrides
                    ? JSON.stringify(commander.simulation_overrides)
                    : 'ninguno'}
                </dd>
              </dl>
              <div className="form-grid">
                <label>
                  Créditos
                  <input
                    type="number"
                    min="0"
                    step="1"
                    value={simCredits}
                    onChange={(e) => setSimCredits(e.target.value)}
                    placeholder="Sin cambio"
                  />
                </label>
                <label>
                  Bodega (t)
                  <input
                    type="number"
                    min="1"
                    step="1"
                    value={simCargo}
                    onChange={(e) => setSimCargo(e.target.value)}
                    placeholder="Sin cambio"
                  />
                </label>
                <label>
                  Carga actual (t)
                  <input
                    type="number"
                    min="0"
                    step="1"
                    value={simCount}
                    onChange={(e) => setSimCount(e.target.value)}
                    placeholder="Sin cambio"
                  />
                </label>
                <label>
                  Rango de salto (ly)
                  <input
                    type="number"
                    min="0.1"
                    step="0.01"
                    value={simRange}
                    onChange={(e) => setSimRange(e.target.value)}
                    placeholder="Sin cambio"
                  />
                </label>
              </div>
              <div className="actions">
                <button type="button" className="btn btn-primary" onClick={() => void saveSimulation()}>
                  Guardar simulación
                </button>
                <button type="button" className="btn" onClick={() => void clearSimulation()}>
                  Limpiar overrides
                </button>
                {simMessage && <span className="ok-text">{simMessage}</span>}
              </div>
              {simError && <p className="error">{simError}</p>}
            </>
          )}
          {!commanderMissing && !commander && <p>Cargando estado…</p>}
          {commanderMissing && simError && <p className="error">{simError}</p>}
        </div>
      </div>

      <div className="card">
        <div className="section-head">
          <h3>Diagnóstico</h3>
          <button type="button" className="btn" onClick={() => void loadDiagnostics()} disabled={diagnosticsLoading}>
            {diagnosticsLoading ? 'Cargando…' : 'Cargar diagnóstico'}
          </button>
        </div>
        {diagnosticsError && <p className="error">{diagnosticsError}</p>}
        {diagnostics && (
          <>
            <p className="muted small">
              Versión {diagnostics.version} · DB {diagnostics.db.status} · esquema{' '}
              {diagnostics.db.schema_version ?? '—'} · tamaño{' '}
              {diagnostics.db.size_bytes !== null
                ? `${(diagnostics.db.size_bytes / (1024 * 1024)).toFixed(2)} MB`
                : '—'}{' '}
              · eventos de ingesta {diagnostics.ingest.total}
            </p>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Tabla</th>
                    <th>Filas</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(diagnostics.counts).map(([table, count]) => (
                    <tr key={table}>
                      <td>{table}</td>
                      <td>{count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {diagnostics.last_jobs.length > 0 && (
              <>
                <h4>Últimos jobs</h4>
                <ul className="plain-list">
                  {diagnostics.last_jobs.map((item) => (
                    <li key={item.id}>
                      {item.kind} · {item.status} · {formatDateTime(item.created_at)} ·{' '}
                      <code>{item.id}</code>
                      {item.error ? ` · ${item.error}` : ''}
                    </li>
                  ))}
                </ul>
              </>
            )}
            {diagnostics.logs.lines.length > 0 && (
              <>
                <h4>Últimas líneas de log</h4>
                <pre className="log-lines">{diagnostics.logs.lines.join('\n')}</pre>
              </>
            )}
          </>
        )}
      </div>
    </section>
  )
}
