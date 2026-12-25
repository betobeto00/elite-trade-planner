import { useCallback, useEffect, useState } from 'react'
import {
  ApiError,
  errorMessage,
  getCommanderState,
  getHealth,
  getSyncStatus,
} from '../api'
import type { CommanderState, Health, SyncStatus } from '../api'
import type { TabName } from '../navigation'
import { formatCredits, formatDateTime, formatNumber } from '../format'

type Props = {
  onNavigate: (tab: TabName) => void
}

export function Panel({ onNavigate }: Props) {
  const [health, setHealth] = useState<Health | null>(null)
  const [commander, setCommander] = useState<CommanderState | null>(null)
  const [commanderMissing, setCommanderMissing] = useState<string | null>(null)
  const [sync, setSync] = useState<SyncStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [healthRes, syncRes] = await Promise.all([getHealth(), getSyncStatus()])
      setHealth(healthRes)
      setSync(syncRes)
      try {
        const stateRes = await getCommanderState()
        setCommander(stateRes)
        setCommanderMissing(null)
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          setCommander(null)
          setCommanderMissing(err.message)
        } else {
          throw err
        }
      }
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const counts = sync?.last_run?.counts ?? null

  return (
    <section>
      <div className="section-head">
        <h2>Panel</h2>
        <button type="button" className="btn" onClick={() => void load()} disabled={loading}>
          {loading ? 'Actualizando…' : 'Actualizar'}
        </button>
      </div>

      {error && <p className="error">No se pudo cargar el panel: {error}</p>}

      <div className="grid-2">
        <div className="card">
          <h3>Estado del comandante</h3>
          {commanderMissing && <p className="empty">{commanderMissing}</p>}
          {!commanderMissing && !commander && <p>Cargando…</p>}
          {commander && (
            <>
              <div className="row-badges">
                <span className={`badge ${commander.is_stale ? 'badge-warn' : 'badge-ok'}`}>
                  {commander.label}
                </span>
                <span className="badge badge-neutral">Fuente: {commander.source}</span>
              </div>
              <dl className="kv">
                <dt>Comandante</dt>
                <dd>{commander.commander}</dd>
                <dt>Sistema</dt>
                <dd>{commander.system ? commander.system.name : '—'}</dd>
                <dt>Estación</dt>
                <dd>
                  {commander.station ? commander.station.name : '—'}
                  {commander.docked ? ' (atracado)' : ''}
                </dd>
                <dt>Nave</dt>
                <dd>
                  {commander.ship
                    ? `${commander.ship.name || commander.ship.type || 'Nave'} ${commander.ship.ident ?? ''}`.trim()
                    : '—'}
                </dd>
                <dt>Bodega</dt>
                <dd>
                  {commander.cargo
                    ? `${commander.cargo.count ?? 0} / ${commander.cargo.capacity ?? '—'} t`
                    : '—'}
                </dd>
                <dt>Créditos</dt>
                <dd>{formatCredits(commander.credits)}</dd>
                <dt>Rango de salto</dt>
                <dd>{formatNumber(commander.max_jump_range, ' ly')}</dd>
                <dt>Combustible</dt>
                <dd>
                  {commander.fuel
                    ? `${formatNumber(commander.fuel.main)} / ${formatNumber(commander.fuel.capacity_main)} t`
                    : '—'}
                </dd>
                <dt>Último evento</dt>
                <dd>{formatDateTime(commander.event_timestamp)}</dd>
                <dt>Recibido</dt>
                <dd>{formatDateTime(commander.received_at)}</dd>
                <dt>Antigüedad</dt>
                <dd>
                  {commander.age_minutes !== null
                    ? `${formatNumber(commander.age_minutes, ' min')}`
                    : '—'}
                </dd>
              </dl>
              {commander.simulation_overrides && (
                <p className="notice">
                  Simulación activa: {JSON.stringify(commander.simulation_overrides)}
                </p>
              )}
            </>
          )}
        </div>

        <div className="stack">
          <div className="card">
            <h3>Estado del backend</h3>
            {!health && !error && <p>Cargando…</p>}
            {health && (
              <dl className="kv">
                <dt>Estado</dt>
                <dd>
                  <span className={`badge ${health.status === 'ok' ? 'badge-ok' : 'badge-warn'}`}>
                    {health.status}
                  </span>
                </dd>
                <dt>Versión</dt>
                <dd>{health.version}</dd>
                <dt>Base de datos</dt>
                <dd>{health.db}</dd>
                <dt>Puente EDMC</dt>
                <dd>
                  <span
                    className={`badge ${health.edmc_bridge.connected ? 'badge-ok' : 'badge-neutral'}`}
                  >
                    {health.edmc_bridge.connected ? 'conectado' : 'sin conexión'}
                  </span>
                  {health.edmc_bridge.last_event_at && (
                    <span className="muted small">
                      {' '}
                      · último: {formatDateTime(health.edmc_bridge.last_event_at)}
                    </span>
                  )}
                </dd>
                <dt>Última sincronización</dt>
                <dd>{formatDateTime(health.spansh.last_sync_at)}</dd>
                {health.spansh.last_error && (
                  <>
                    <dt>Error de sincronización</dt>
                    <dd className="error">{health.spansh.last_error}</dd>
                  </>
                )}
              </dl>
            )}
          </div>

          <div className="card">
            <h3>Universo Union Cosmos</h3>
            {!sync && <p>Cargando…</p>}
            {sync && !sync.last_run && <p className="empty">Aún no hay sincronizaciones.</p>}
            {sync && sync.last_run && (
              <>
                <p className="muted small">
                  Última ejecución: {sync.last_run.kind} · {sync.last_run.status} ·{' '}
                  {formatDateTime(sync.last_run.finished_at ?? sync.last_run.started_at)}
                </p>
                {sync.running && <p className="notice">Sincronización en curso…</p>}
                {counts && (
                  <dl className="kv">
                    <dt>Sistemas UC</dt>
                    <dd>{counts.systems_uc ?? '—'}</dd>
                    <dt>Estaciones UC</dt>
                    <dd>{counts.stations_uc ?? '—'}</dd>
                    <dt>Con datos de mercado</dt>
                    <dd>{counts.stations_with_market_data ?? '—'}</dd>
                    <dt>Cotas de mercado</dt>
                    <dd>{counts.market_quotes ?? '—'}</dd>
                    <dt>Sistemas extra (no UC)</dt>
                    <dd>{counts.extra_systems ?? '—'}</dd>
                  </dl>
                )}
                {sync.last_run.error && <p className="error">{sync.last_run.error}</p>}
              </>
            )}
            <div className="actions">
              <button type="button" className="btn" onClick={() => onNavigate('Estaciones UC')}>
                Ver estaciones UC
              </button>
              <button type="button" className="btn btn-primary" onClick={() => onNavigate('Planificador')}>
                Planificar loop
              </button>
              <button type="button" className="btn" onClick={() => onNavigate('Ajustes')}>
                Ajustes
              </button>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
