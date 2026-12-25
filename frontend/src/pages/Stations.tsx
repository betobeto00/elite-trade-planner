import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import {
  errorMessage,
  getStationMarket,
  listStations,
  refreshStationMarket,
} from '../api'
import type { CommodityQuote, EndpointUnit, MarketResponse, StationSummary, StationsResponse } from '../api'
import { DangerBadge } from '../components/DangerBadge'
import { FreshnessItem } from '../components/FreshnessItem'
import { boolLabel, formatCommodity, formatDateTime, formatNumber } from '../format'

type Props = {
  onUseStation: (endpoint: EndpointUnit, role: 'origin' | 'destination') => void
}

const PAGE_SIZE = 50

function sortQuotes(quotes: CommodityQuote[]): CommodityQuote[] {
  return [...quotes].sort((a, b) => {
    const aValue = Math.max(a.buy_price, a.sell_price)
    const bValue = Math.max(b.buy_price, b.sell_price)
    return bValue - aValue
  })
}

export function Stations({ onUseStation }: Props) {
  const [origin, setOrigin] = useState('')
  const [withinLy, setWithinLy] = useState('')
  const [ageMode, setAgeMode] = useState<'config' | 'none' | 'days'>('config')
  const [ageDays, setAgeDays] = useState('90')
  const [includeUnknown, setIncludeUnknown] = useState(false)
  const [requiresLargePad, setRequiresLargePad] = useState(false)
  const [allowPlanetary, setAllowPlanetary] = useState(true)
  const [allowPlayerOwned, setAllowPlayerOwned] = useState(false)
  const [allowRestricted, setAllowRestricted] = useState(false)
  const [allowPermit, setAllowPermit] = useState(false)
  const [allowProhibited, setAllowProhibited] = useState(false)
  const [maxArrival, setMaxArrival] = useState('')
  const [maxDanger, setMaxDanger] = useState('')
  const [sort, setSort] = useState('distance_ly')
  const [offset, setOffset] = useState(0)

  const [data, setData] = useState<StationsResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [selected, setSelected] = useState<StationSummary | null>(null)
  const [market, setMarket] = useState<MarketResponse | null>(null)
  const [marketLoading, setMarketLoading] = useState(false)
  const [marketError, setMarketError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)

  const load = useCallback(
    async (nextOffset: number) => {
      setLoading(true)
      setError(null)
      const params: Record<string, string> = {
        limit: String(PAGE_SIZE),
        offset: String(nextOffset),
        sort,
        include_unknown_freshness: String(includeUnknown),
        requires_large_pad: String(requiresLargePad),
        allow_planetary: String(allowPlanetary),
        allow_player_owned: String(allowPlayerOwned),
        allow_restricted_access: String(allowRestricted),
        allow_permit_systems: String(allowPermit),
        allow_prohibited: String(allowProhibited),
      }
      if (origin.trim()) params.origin = origin.trim()
      if (withinLy.trim()) params.within_ly = withinLy.trim()
      if (ageMode === 'none') params.max_price_age_days = 'null'
      if (ageMode === 'days' && ageDays.trim()) params.max_price_age_days = ageDays.trim()
      if (maxArrival.trim()) params.max_distance_to_arrival_ls = maxArrival.trim()
      if (maxDanger.trim()) params.max_danger = maxDanger.trim()
      try {
        const res = await listStations(params)
        setData(res)
        setOffset(nextOffset)
      } catch (err) {
        setError(errorMessage(err))
      } finally {
        setLoading(false)
      }
    },
    [
      origin,
      withinLy,
      ageMode,
      ageDays,
      includeUnknown,
      requiresLargePad,
      allowPlanetary,
      allowPlayerOwned,
      allowRestricted,
      allowPermit,
      allowProhibited,
      maxArrival,
      maxDanger,
      sort,
    ],
  )

  useEffect(() => {
    void load(0)
    // Solo carga inicial; los filtros se aplican al pulsar Buscar.
  }, [])

  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    void load(0)
  }

  const openStation = async (station: StationSummary) => {
    setSelected(station)
    setMarket(null)
    setMarketError(null)
    setMarketLoading(true)
    try {
      const res = await getStationMarket(station.market_id)
      setMarket(res)
    } catch (err) {
      setMarketError(errorMessage(err))
    } finally {
      setMarketLoading(false)
    }
  }

  const refresh = async () => {
    if (!selected) return
    setRefreshing(true)
    setMarketError(null)
    try {
      const res = await refreshStationMarket(selected.market_id)
      setMarket(res)
    } catch (err) {
      setMarketError(errorMessage(err))
    } finally {
      setRefreshing(false)
    }
  }

  const applyStation = (station: StationSummary, role: 'origin' | 'destination') => {
    onUseStation({ type: 'station', market_id: station.market_id }, role)
  }

  const quotes = market ? sortQuotes(market.commodities) : []
  const canPrev = offset > 0
  const canNext = data ? offset + data.stations.length < data.count : false

  return (
    <section>
      <div className="section-head">
        <h2>Estaciones UC</h2>
      </div>

      <form className="card filters" onSubmit={onSubmit}>
        <div className="form-grid">
          <label>
            Origen (id64 o nombre de sistema)
            <input
              type="text"
              value={origin}
              onChange={(e) => setOrigin(e.target.value)}
              placeholder="Sistema actual del comandante"
            />
          </label>
          <label>
            Radio (ly)
            <input
              type="number"
              min="1"
              max="10000"
              step="1"
              value={withinLy}
              onChange={(e) => setWithinLy(e.target.value)}
              placeholder="Ajuste (100)"
            />
          </label>
          <label>
            Antigüedad del mercado
            <select value={ageMode} onChange={(e) => setAgeMode(e.target.value as typeof ageMode)}>
              <option value="config">Usar ajuste (30 días)</option>
              <option value="days">Días máximos</option>
              <option value="none">Sin límite (incluir obsoletos)</option>
            </select>
          </label>
          {ageMode === 'days' && (
            <label>
              Días máximos
              <input
                type="number"
                min="0"
                step="1"
                value={ageDays}
                onChange={(e) => setAgeDays(e.target.value)}
              />
            </label>
          )}
          <label>
            Distancia máx. a llegada (LS)
            <input
              type="number"
              min="0"
              step="1"
              value={maxArrival}
              onChange={(e) => setMaxArrival(e.target.value)}
              placeholder="Sin límite"
            />
          </label>
          <label>
            Peligro máximo (0–100)
            <input
              type="number"
              min="0"
              max="100"
              step="1"
              value={maxDanger}
              onChange={(e) => setMaxDanger(e.target.value)}
              placeholder="Sin límite"
            />
          </label>
          <label>
            Ordenar por
            <select value={sort} onChange={(e) => setSort(e.target.value)}>
              <option value="distance_ly">Distancia</option>
              <option value="name">Nombre</option>
              <option value="freshness">Frescura</option>
              <option value="danger">Peligro</option>
              <option value="distance_to_arrival_ls">Distancia de llegada</option>
            </select>
          </label>
        </div>
        <div className="checks">
          <label className="check">
            <input
              type="checkbox"
              checked={requiresLargePad}
              onChange={(e) => setRequiresLargePad(e.target.checked)}
            />
            Solo pad grande
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={allowPlanetary}
              onChange={(e) => setAllowPlanetary(e.target.checked)}
            />
            Planetarias
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={allowPlayerOwned}
              onChange={(e) => setAllowPlayerOwned(e.target.checked)}
            />
            Portaaviones de jugador
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={allowRestricted}
              onChange={(e) => setAllowRestricted(e.target.checked)}
            />
            Acceso restringido
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={allowPermit}
              onChange={(e) => setAllowPermit(e.target.checked)}
            />
            Sistemas con permiso
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={allowProhibited}
              onChange={(e) => setAllowProhibited(e.target.checked)}
            />
            Permitir prohibidas
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={includeUnknown}
              onChange={(e) => setIncludeUnknown(e.target.checked)}
            />
            Incluir frescura desconocida
          </label>
        </div>
        {ageMode === 'none' && (
          <p className="notice">
            Sin límite de antigüedad: se incluirán mercados antiguos y obsoletos. Comprueba la
            frescura de cada estación antes de viajar.
          </p>
        )}
        <div className="actions">
          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? 'Buscando…' : 'Buscar'}
          </button>
          {data && (
            <span className="muted small">
              {data.stations.length} mostradas de {data.count} · centro:{' '}
              {data.origin ? `${data.origin.name} (${data.within_ly} ly)` : '—'}
            </span>
          )}
        </div>
      </form>

      {error && <p className="error">{error}</p>}
      {data && data.warnings.length > 0 && (
        <ul className="warnings">
          {data.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      )}

      {data && (
        <div className="card table-wrap">
          <table>
            <thead>
              <tr>
                <th>Estación</th>
                <th>Sistema</th>
                <th>Dist.</th>
                <th>Pad grande</th>
                <th>Llegada</th>
                <th>Frescura</th>
                <th>Peligro</th>
                <th>Acciones</th>
              </tr>
            </thead>
            <tbody>
              {data.stations.map((station) => (
                <tr key={station.market_id} className={selected?.market_id === station.market_id ? 'row-selected' : undefined}>
                  <td>
                    <button type="button" className="link" onClick={() => void openStation(station)}>
                      {station.name}
                    </button>
                    <div className="muted small">
                      {station.type ?? 'Tipo desconocido'}
                      {station.is_planetary ? ' · Planetaria' : ''}
                      {station.is_player_owned ? ' · Portaaviones' : ''}
                      {station.carrier_docking_access ? ` (${station.carrier_docking_access})` : ''}
                      {station.requires_permit ? ' · Requiere permiso' : ''}
                    </div>
                  </td>
                  <td>
                    {station.system.name}
                    <div className="muted small">{station.system.security ?? 'Seg. desconocida'}</div>
                  </td>
                  <td>{formatNumber(station.distance_from_origin_ly, ' ly')}</td>
                  <td>{boolLabel(station.has_large_pad)}</td>
                  <td>{formatNumber(station.distance_to_arrival_ls, ' LS')}</td>
                  <td>
                    <FreshnessItem freshness={station.freshness} />
                    <div className="muted small">{formatDateTime(station.market_updated_at)}</div>
                  </td>
                  <td>
                    <DangerBadge danger={station.danger} />
                  </td>
                  <td className="row-actions">
                    <button type="button" className="btn btn-small" onClick={() => void openStation(station)}>
                      Detalle
                    </button>
                    <button type="button" className="btn btn-small" onClick={() => applyStation(station, 'origin')}>
                      Origen
                    </button>
                    <button type="button" className="btn btn-small" onClick={() => applyStation(station, 'destination')}>
                      Destino
                    </button>
                  </td>
                </tr>
              ))}
              {data.stations.length === 0 && (
                <tr>
                  <td colSpan={8} className="empty">
                    No hay estaciones con estos filtros. Prueba a ampliar el radio, permitir
                    planetarias o quitar el límite de antigüedad.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
          <div className="actions">
            <button type="button" className="btn" disabled={!canPrev || loading} onClick={() => void load(offset - PAGE_SIZE)}>
              Anterior
            </button>
            <button type="button" className="btn" disabled={!canNext || loading} onClick={() => void load(offset + PAGE_SIZE)}>
              Siguiente
            </button>
          </div>
        </div>
      )}

      {selected && (
        <div className="card detail-card">
          <div className="section-head">
            <div>
              <h3>
                {selected.name} <span className="muted">· {selected.system.name}</span>
              </h3>
              <p className="muted small">
                {selected.type ?? 'Tipo desconocido'} ·{' '}
                {selected.economies.length > 0 ? selected.economies.join(', ') : 'Economía desconocida'} ·
                Bodega: {selected.large_pads ?? '—'}L / {selected.medium_pads ?? '—'}M /{' '}
                {selected.small_pads ?? '—'}S · Llegada: {formatNumber(selected.distance_to_arrival_ls, ' LS')}
              </p>
              <div className="row-badges">
                <FreshnessItem freshness={market?.freshness ?? selected.freshness} />
                <DangerBadge danger={selected.danger} />
                {selected.prohibited_commodities.length > 0 && (
                  <span className="badge badge-warn">
                    Prohibidas: {selected.prohibited_commodities.join(', ')}
                  </span>
                )}
              </div>
            </div>
            <div className="row-actions">
              <button type="button" className="btn" disabled={refreshing} onClick={() => void refresh()}>
                {refreshing ? 'Actualizando mercado…' : 'Actualizar mercado'}
              </button>
              <button type="button" className="btn" onClick={() => applyStation(selected, 'origin')}>
                Usar como origen
              </button>
              <button type="button" className="btn" onClick={() => applyStation(selected, 'destination')}>
                Usar como destino
              </button>
              <button type="button" className="btn" onClick={() => setSelected(null)}>
                Cerrar
              </button>
            </div>
          </div>

          {marketLoading && <p>Cargando mercado…</p>}
          {marketError && <p className="error">{marketError}</p>}
          {market && (
            <>
              <p className="muted small">
                {market.cached ? 'Servido desde caché local' : 'Descargado ahora desde Spansh'} ·
                Actualizado: {formatDateTime(market.updated_at)} · {market.commodities.length}{' '}
                commodities
              </p>
              {market.cache_stale && (
                <p className="notice">
                  Caché vencida: se muestra el último dato guardado
                  {market.error ? ` (${market.error})` : ''}.
                </p>
              )}
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Commodity</th>
                      <th>Categoría</th>
                      <th>Compra</th>
                      <th>Venta</th>
                      <th>Supply</th>
                      <th>Demand</th>
                      <th>Fecha</th>
                    </tr>
                  </thead>
                  <tbody>
                    {quotes.map((quote) => (
                      <tr key={quote.commodity}>
                        <td>{formatCommodity(quote.commodity)}</td>
                        <td>{quote.category ?? '—'}</td>
                        <td>{quote.buy_price > 0 ? formatNumber(quote.buy_price) : '—'}</td>
                        <td>{quote.sell_price > 0 ? formatNumber(quote.sell_price) : '—'}</td>
                        <td>{quote.buy_price > 0 ? formatNumber(quote.supply) : '—'}</td>
                        <td>{quote.sell_price > 0 ? formatNumber(quote.demand) : '—'}</td>
                        <td>{formatDateTime(quote.quote_updated_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      )}
    </section>
  )
}
