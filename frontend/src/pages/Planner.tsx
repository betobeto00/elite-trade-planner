import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import {
  cancelJob,
  createLoops,
  errorMessage,
  getCommanderState,
  getJob,
  getSettings,
} from '../api'
import type {
  CommanderState,
  EffectiveOrigin,
  EndpointUnit,
  Job,
  LoopHop,
  LoopResultItem,
  LoopsRequest,
  SettingsDefaults,
} from '../api'
import { DangerBadge } from '../components/DangerBadge'
import { FreshnessItem } from '../components/FreshnessItem'
import { JobProgress } from '../components/JobProgress'
import { downloadFile, formatCredits, formatNumber, toCsv } from '../format'
import type { PlannerPreset } from '../navigation'

type Props = {
  preset: PlannerPreset
}

type EndpointForm = {
  type: 'station' | 'system'
  marketId: string
  systemId64: string
  systemName: string
  stationName: string
}

type LimitMode = 'config' | 'none' | 'value'

const EMPTY_ENDPOINT: EndpointForm = {
  type: 'station',
  marketId: '',
  systemId64: '',
  systemName: '',
  stationName: '',
}

function endpointToForm(unit: EndpointUnit): EndpointForm {
  if (unit.type === 'station') {
    return {
      type: 'station',
      marketId: unit.market_id ? String(unit.market_id) : '',
      systemId64: unit.system_id64 ? String(unit.system_id64) : '',
      systemName: unit.system_name ?? '',
      stationName: unit.station_name ?? '',
    }
  }
  return {
    type: 'system',
    marketId: '',
    systemId64: unit.system_id64 ? String(unit.system_id64) : '',
    systemName: unit.system_name ?? '',
    stationName: '',
  }
}

function parseNumber(text: string, label: string, integer = false): number {
  const normalized = text.trim().replace(',', '.')
  const value = Number(normalized)
  if (!normalized || !Number.isFinite(value)) throw new Error(`${label} no es un número válido`)
  if (integer && !Number.isInteger(value)) throw new Error(`${label} debe ser entero`)
  return value
}

function optNumber(text: string, label: string, integer = false): number | undefined {
  if (!text.trim()) return undefined
  return parseNumber(text, label, integer)
}

function toEndpoint(form: EndpointForm, label: string): EndpointUnit {
  if (form.type === 'station') {
    if (form.marketId.trim()) {
      return {
        type: 'station',
        market_id: parseNumber(form.marketId, `${label}: market_id`, true),
      }
    }
    const systemName = form.systemName.trim()
    const stationName = form.stationName.trim()
    if (systemName && stationName) {
      return { type: 'station', system_name: systemName, station_name: stationName }
    }
    throw new Error(`${label}: indica market_id o sistema y nombre de estación`)
  }
  if (form.systemId64.trim()) {
    return {
      type: 'system',
      system_id64: parseNumber(form.systemId64, `${label}: system_id64`, true),
    }
  }
  if (form.systemName.trim()) return { type: 'system', system_name: form.systemName.trim() }
  throw new Error(`${label}: indica system_id64 o nombre de sistema`)
}

function describeOrigin(origin: EffectiveOrigin | null | undefined): string {
  if (!origin) return '—'
  if (origin.stations && origin.stations.length > 0) {
    const system = origin.system_name ?? origin.system ?? '—'
    return `${system}: ${origin.stations.map((s) => s.station_name).join(', ')}`
  }
  if (origin.station_name) {
    return `${origin.station_name} (${origin.system ?? origin.system_name ?? '—'})`
  }
  return origin.system_name ?? origin.system ?? '—'
}

function EndpointEditor({
  label,
  value,
  onChange,
}: {
  label: string
  value: EndpointForm
  onChange: (next: EndpointForm) => void
}) {
  const set = (patch: Partial<EndpointForm>) => onChange({ ...value, ...patch })
  return (
    <fieldset className="endpoint">
      <legend>{label}</legend>
      <label>
        Tipo
        <select
          value={value.type}
          onChange={(e) => set({ type: e.target.value as EndpointForm['type'] })}
        >
          <option value="station">Estación</option>
          <option value="system">Sistema</option>
        </select>
      </label>
      {value.type === 'station' && (
        <label>
          ID de mercado (market_id)
          <input
            type="number"
            min="1"
            value={value.marketId}
            onChange={(e) => set({ marketId: e.target.value })}
            placeholder="p. ej. 3224557824"
          />
        </label>
      )}
      <label>
        ID de sistema (id64)
        <input
          type="number"
          min="1"
          value={value.systemId64}
          onChange={(e) => set({ systemId64: e.target.value })}
          placeholder={value.type === 'station' ? 'Alternativa a market_id' : 'p. ej. 3382588642010'}
        />
      </label>
      <label>
        Nombre de sistema
        <input
          type="text"
          value={value.systemName}
          onChange={(e) => set({ systemName: e.target.value })}
          placeholder="p. ej. Rajito"
        />
      </label>
      {value.type === 'station' && (
        <label>
          Nombre de estación
          <input
            type="text"
            value={value.stationName}
            onChange={(e) => set({ stationName: e.target.value })}
            placeholder="Junto con nombre de sistema"
          />
        </label>
      )}
    </fieldset>
  )
}

function HopRow({ hop, index }: { hop: LoopHop; index: number }) {
  return (
    <tr>
      <td>{index + 1}</td>
      <td>
        {hop.from.station_name} ({hop.from.system}) → {hop.to.station_name} ({hop.to.system})
      </td>
      <td>
        {hop.display_name}
        <div className="muted small">{hop.commodity}</div>
      </td>
      <td>{formatNumber(hop.buy_price)}</td>
      <td>{formatNumber(hop.sell_price)}</td>
      <td>{formatNumber(hop.tons, ' t')}</td>
      <td>{formatCredits(hop.capital_needed)}</td>
      <td>{formatCredits(hop.profit_per_ton)}</td>
      <td>
        <strong>{formatCredits(hop.profit_total)}</strong>
      </td>
      <td>
        {formatNumber(hop.distance_ly, ' ly')}
        <div className="muted small">{hop.jumps} saltos</div>
      </td>
      <td>
        <FreshnessItem freshness={hop.freshness} compact />
      </td>
      <td>
        <DangerBadge danger={hop.danger} />
      </td>
    </tr>
  )
}

function LoopCard({
  loop,
  copiedId,
  onCopy,
}: {
  loop: LoopResultItem
  copiedId: string | null
  onCopy: (loop: LoopResultItem) => void
}) {
  return (
    <article className="card loop-card">
      <header className="loop-head">
        <div>
          <h3>
            {loop.id} <span className="muted">· {loop.totals.hops} paradas</span>
          </h3>
          <p className="muted small">
            {loop.stops.map((stop) => `${stop.station_name} (${stop.system})`).join(' → ')} →
            vuelta a {loop.origin.station_name}
          </p>
        </div>
        <div className="loop-profit">{formatCredits(loop.totals.profit_total)}</div>
      </header>

      <div className="row-badges">
        <span className="badge badge-neutral">
          Capital inicial pico: {formatCredits(loop.totals.capital_needed)}
        </span>
        <span className="badge badge-neutral">
          {formatNumber(loop.totals.jumps, ' saltos')} · {formatNumber(loop.totals.distance_ly, ' ly')}
        </span>
        <FreshnessItem freshness={loop.totals.worst_freshness} compact />
        <DangerBadge danger={loop.totals.max_danger} />
        <button type="button" className="btn btn-small" onClick={() => onCopy(loop)}>
          {copiedId === loop.id ? 'Copiado' : 'Copiar ruta'}
        </button>
      </div>

      {loop.warnings.length > 0 && (
        <ul className="warnings">
          {loop.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      )}

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th>Tramo</th>
              <th>Commodity</th>
              <th>Compra</th>
              <th>Venta</th>
              <th>Toneladas</th>
              <th>Capital tramo</th>
              <th>Beneficio/t</th>
              <th>Beneficio total</th>
              <th>Distancia</th>
              <th>Frescura</th>
              <th>Peligro</th>
            </tr>
          </thead>
          <tbody>
            {loop.hops.map((hop, index) => (
              <HopRow key={`${loop.id}-${index}`} hop={hop} index={index} />
            ))}
          </tbody>
        </table>
      </div>
    </article>
  )
}

export function Planner({ preset }: Props) {
  const [defaults, setDefaults] = useState<SettingsDefaults | null>(null)
  const [commander, setCommander] = useState<CommanderState | null>(null)
  const [pollMs, setPollMs] = useState(2000)

  const [origin, setOrigin] = useState<EndpointForm>(EMPTY_ENDPOINT)
  const [destinationEnabled, setDestinationEnabled] = useState(false)
  const [destination, setDestination] = useState<EndpointForm>(EMPTY_ENDPOINT)

  const [searchRadius, setSearchRadius] = useState('')
  const [maxHop, setMaxHop] = useState('')
  const [cargoCapacity, setCargoCapacity] = useState('')
  const [credits, setCredits] = useState('')
  const [simulation, setSimulation] = useState(false)
  const [loopSize, setLoopSize] = useState('2')
  const [top, setTop] = useState('5')
  const [minSupply, setMinSupply] = useState('')
  const [minDemand, setMinDemand] = useState('')

  const [maxPriceAgeMode, setMaxPriceAgeMode] = useState<LimitMode>('config')
  const [maxPriceAgeDays, setMaxPriceAgeDays] = useState('90')
  const [maxDangerMode, setMaxDangerMode] = useState<LimitMode>('config')
  const [maxDangerValue, setMaxDangerValue] = useState('30')
  const [maxArrivalMode, setMaxArrivalMode] = useState<LimitMode>('config')
  const [maxArrivalValue, setMaxArrivalValue] = useState('2000')

  const [includeUnknown, setIncludeUnknown] = useState(false)
  const [requiresLargePad, setRequiresLargePad] = useState(false)
  const [allowPlanetary, setAllowPlanetary] = useState(true)
  const [allowPlayerOwned, setAllowPlayerOwned] = useState(false)
  const [allowRestricted, setAllowRestricted] = useState(false)
  const [allowPermit, setAllowPermit] = useState(false)
  const [allowProhibited, setAllowProhibited] = useState(false)

  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [jobId, setJobId] = useState<string | null>(null)
  const [job, setJob] = useState<Job | null>(null)
  const [pollError, setPollError] = useState<string | null>(null)
  const [copiedId, setCopiedId] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    const load = async () => {
      try {
        const settings = await getSettings()
        if (!active) return
        setDefaults(settings.defaults)
        setLoopSize(String(settings.defaults.loop_size))
        setTop(String(settings.defaults.top))
        setAllowPlanetary(settings.defaults.allow_planetary)
        setAllowPlayerOwned(settings.defaults.allow_player_owned)
        setAllowRestricted(settings.defaults.allow_restricted_access)
        setAllowPermit(settings.defaults.allow_permit_systems)
        setAllowProhibited(settings.defaults.allow_prohibited)
        setRequiresLargePad(settings.defaults.requires_large_pad)
        setPollMs(Math.max(1000, Math.round(settings.spansh.job_poll_seconds * 1000)))
      } catch {
        // Se usan los valores por defecto del formulario.
      }
      try {
        const state = await getCommanderState()
        if (!active) return
        setCommander(state)
        setOrigin((current) =>
          current.marketId || current.systemId64 || current.systemName || current.stationName
            ? current
            : {
                ...EMPTY_ENDPOINT,
                type: 'system',
                systemId64: state.system ? String(state.system.id64) : '',
              },
        )
      } catch {
        // Sin estado del comandante: el usuario introduce el origen a mano.
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (preset.origin) setOrigin(endpointToForm(preset.origin))
    if (preset.destination) {
      setDestination(endpointToForm(preset.destination))
      setDestinationEnabled(true)
    }
  }, [preset])

  useEffect(() => {
    if (!jobId) return
    let active = true
    let timer: number | undefined
    const tick = async () => {
      try {
        const next = await getJob(jobId)
        if (!active) return
        setJob(next)
        setPollError(null)
        if (next.status === 'queued' || next.status === 'running') {
          timer = window.setTimeout(() => {
            void tick()
          }, pollMs)
        }
      } catch (err) {
        if (active) setPollError(errorMessage(err))
      }
    }
    void tick()
    return () => {
      active = false
      if (timer !== undefined) window.clearTimeout(timer)
    }
  }, [jobId, pollMs])

  const buildPayload = (): LoopsRequest => {
    const payload: LoopsRequest = {
      origin: toEndpoint(origin, 'Origen'),
      include_unknown_freshness: includeUnknown,
      requires_large_pad: requiresLargePad,
      allow_planetary: allowPlanetary,
      allow_player_owned: allowPlayerOwned,
      allow_restricted_access: allowRestricted,
      allow_permit_systems: allowPermit,
      allow_prohibited: allowProhibited,
      simulation,
    }
    if (destinationEnabled) payload.destination = toEndpoint(destination, 'Destino')

    const radius = optNumber(searchRadius, 'Radio')
    if (radius !== undefined) payload.search_radius_ly = radius
    const hop = optNumber(maxHop, 'Rango de salto')
    if (hop !== undefined) payload.max_hop_distance_ly = hop
    const cargo = optNumber(cargoCapacity, 'Bodega', true)
    if (cargo !== undefined) payload.cargo_capacity = cargo
    const cash = optNumber(credits, 'Créditos', true)
    if (cash !== undefined) payload.credits = cash
    const size = optNumber(loopSize, 'Paradas', true)
    if (size !== undefined) payload.loop_size = size
    const topValue = optNumber(top, 'Top', true)
    if (topValue !== undefined) payload.top = topValue
    const supply = optNumber(minSupply, 'Supply mínimo', true)
    if (supply !== undefined) payload.min_supply = supply
    const demand = optNumber(minDemand, 'Demand mínimo', true)
    if (demand !== undefined) payload.min_demand = demand

    if (maxPriceAgeMode === 'none') payload.max_price_age_days = null
    if (maxPriceAgeMode === 'value') {
      payload.max_price_age_days = parseNumber(maxPriceAgeDays, 'Días máximos de antigüedad')
    }
    if (maxDangerMode === 'none') payload.max_danger = null
    if (maxDangerMode === 'value') {
      payload.max_danger = parseNumber(maxDangerValue, 'Peligro máximo', true)
    }
    if (maxArrivalMode === 'none') payload.max_distance_to_arrival_ls = null
    if (maxArrivalMode === 'value') {
      payload.max_distance_to_arrival_ls = parseNumber(
        maxArrivalValue,
        'Distancia máxima a llegada',
      )
    }
    return payload
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setSubmitError(null)
    setPollError(null)
    let payload: LoopsRequest
    try {
      payload = buildPayload()
    } catch (err) {
      setSubmitError(errorMessage(err))
      return
    }
    setSubmitting(true)
    setJob(null)
    setJobId(null)
    try {
      const res = await createLoops(payload)
      setJobId(res.job_id)
    } catch (err) {
      setSubmitError(errorMessage(err))
    } finally {
      setSubmitting(false)
    }
  }

  const cancel = async () => {
    if (!jobId) return
    try {
      const res = await cancelJob(jobId)
      setJob(res)
    } catch (err) {
      setSubmitError(errorMessage(err))
    }
  }

  const copyRoute = (loop: LoopResultItem) => {
    const text = loop.stops
      .map((stop) => `${stop.station_name} (${stop.system})`)
      .concat(`${loop.origin.station_name} (${loop.origin.system})`)
      .join(' -> ')
    void navigator.clipboard?.writeText(text).then(() => setCopiedId(loop.id))
  }

  const exportCsv = (result: NonNullable<Job['result']>) => {
    const rows: Array<Array<string | number | null | undefined>> = [
      [
        'loop',
        'orden',
        'desde_sistema',
        'desde_estacion',
        'hasta_sistema',
        'hasta_estacion',
        'commodity',
        'compra',
        'venta',
        'toneladas',
        'capital_tramo',
        'beneficio_tonelada',
        'beneficio_total',
        'distancia_ly',
        'saltos',
        'frescura',
        'peligro',
      ],
    ]
    for (const loop of result.results) {
      loop.hops.forEach((hop, index) => {
        rows.push([
          loop.id,
          index + 1,
          hop.from.system,
          hop.from.station_name,
          hop.to.system,
          hop.to.station_name,
          hop.display_name,
          hop.buy_price,
          hop.sell_price,
          hop.tons,
          hop.capital_needed,
          hop.profit_per_ton,
          hop.profit_total,
          hop.distance_ly,
          hop.jumps,
          hop.freshness.label,
          hop.danger.label,
        ])
      })
    }
    downloadFile(`loops-${jobId ?? 'resultado'}.csv`, toCsv(rows), 'text/csv;charset=utf-8')
  }

  const result = job?.result ?? null
  const effective = job?.effective ?? null
  const activeJob = job?.status === 'queued' || job?.status === 'running'

  return (
    <section>
      <div className="section-head">
        <h2>Planificador</h2>
        <div className="row-badges">
          <span className="badge badge-ok">Modo loops (MVP)</span>
          <span className="badge badge-neutral" title="Disponible después del MVP">
            route / enroute: próximamente
          </span>
        </div>
      </div>

      <form className="card" onSubmit={(e) => void submit(e)}>
        <div className="grid-2">
          <EndpointEditor label="Origen" value={origin} onChange={setOrigin} />
          <div className="stack">
            <label className="check">
              <input
                type="checkbox"
                checked={destinationEnabled}
                onChange={(e) => setDestinationEnabled(e.target.checked)}
              />
              Añadir destino (el loop debe pasar por él)
            </label>
            {destinationEnabled ? (
              <EndpointEditor label="Destino" value={destination} onChange={setDestination} />
            ) : (
              <p className="muted small">
                Sin destino: el ciclo empieza y termina en la estación de origen.
              </p>
            )}
          </div>
        </div>

        <h3>Nave y búsqueda</h3>
        {commander && (
          <p className="muted small">
            Estado actual: bodega {commander.cargo?.capacity ?? '—'} t · créditos{' '}
            {formatCredits(commander.credits)} · rango {formatNumber(commander.max_jump_range, ' ly')}.
            Deja un campo vacío para usar el estado real{simulation ? ' con overrides de simulación' : ''}.
          </p>
        )}
        <div className="form-grid">
          <label>
            Radio de búsqueda (ly)
            <input
              type="number"
              min="1"
              step="1"
              value={searchRadius}
              onChange={(e) => setSearchRadius(e.target.value)}
              placeholder={`Ajuste (${defaults?.search_radius_ly ?? 100})`}
            />
          </label>
          <label>
            Rango de salto (ly)
            <input
              type="number"
              min="0.1"
              step="0.01"
              value={maxHop}
              onChange={(e) => setMaxHop(e.target.value)}
              placeholder="Estado del comandante / simulación"
            />
          </label>
          <label>
            Bodega (t)
            <input
              type="number"
              min="1"
              step="1"
              value={cargoCapacity}
              onChange={(e) => setCargoCapacity(e.target.value)}
              placeholder="Estado del comandante / simulación"
            />
          </label>
          <label>
            Créditos
            <input
              type="number"
              min="0"
              step="1"
              value={credits}
              onChange={(e) => setCredits(e.target.value)}
              placeholder="Estado del comandante / simulación"
            />
          </label>
          <label>
            Paradas del loop (2–5)
            <input
              type="number"
              min="2"
              max="5"
              step="1"
              value={loopSize}
              onChange={(e) => setLoopSize(e.target.value)}
            />
          </label>
          <label>
            Top resultados (1–50)
            <input
              type="number"
              min="1"
              max="50"
              step="1"
              value={top}
              onChange={(e) => setTop(e.target.value)}
            />
          </label>
        </div>
        <label className="check">
          <input
            type="checkbox"
            checked={simulation}
            onChange={(e) => setSimulation(e.target.checked)}
          />
          Usar overrides de simulación (Ajustes) para los campos vacíos
        </label>

        <h3>Filtros</h3>
        <div className="form-grid">
          <label>
            Antigüedad del mercado
            <select
              value={maxPriceAgeMode}
              onChange={(e) => setMaxPriceAgeMode(e.target.value as LimitMode)}
            >
              <option value="config">Usar ajuste ({defaults?.max_price_age_days ?? 30} días)</option>
              <option value="value">Días máximos</option>
              <option value="none">Sin límite (incluir obsoletos)</option>
            </select>
          </label>
          {maxPriceAgeMode === 'value' && (
            <label>
              Días máximos
              <input
                type="number"
                min="0"
                step="1"
                value={maxPriceAgeDays}
                onChange={(e) => setMaxPriceAgeDays(e.target.value)}
              />
            </label>
          )}
          <label>
            Peligro máximo
            <select
              value={maxDangerMode}
              onChange={(e) => setMaxDangerMode(e.target.value as LimitMode)}
            >
              <option value="config">Usar ajuste ({defaults?.max_danger ?? 'sin límite'})</option>
              <option value="value">Valor máximo (0–100)</option>
              <option value="none">Sin límite</option>
            </select>
          </label>
          {maxDangerMode === 'value' && (
            <label>
              Valor máximo de peligro
              <input
                type="number"
                min="0"
                max="100"
                step="1"
                value={maxDangerValue}
                onChange={(e) => setMaxDangerValue(e.target.value)}
              />
            </label>
          )}
          <label>
            Distancia máx. a llegada (LS)
            <select
              value={maxArrivalMode}
              onChange={(e) => setMaxArrivalMode(e.target.value as LimitMode)}
            >
              <option value="config">Usar ajuste</option>
              <option value="value">Valor máximo</option>
              <option value="none">Sin límite</option>
            </select>
          </label>
          {maxArrivalMode === 'value' && (
            <label>
              Valor máximo (LS)
              <input
                type="number"
                min="0"
                step="1"
                value={maxArrivalValue}
                onChange={(e) => setMaxArrivalValue(e.target.value)}
              />
            </label>
          )}
          <label>
            Supply mínimo
            <input
              type="number"
              min="1"
              step="1"
              value={minSupply}
              onChange={(e) => setMinSupply(e.target.value)}
              placeholder="Ajuste (1)"
            />
          </label>
          <label>
            Demand mínimo
            <input
              type="number"
              min="1"
              step="1"
              value={minDemand}
              onChange={(e) => setMinDemand(e.target.value)}
              placeholder="Ajuste (1)"
            />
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
            Permitir planetarias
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
            Permitir commodities prohibidas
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
        {maxPriceAgeMode === 'none' && (
          <p className="notice">
            Sin límite de antigüedad: se incluirán mercados obsoletos. Revisa la frescura de cada
            tramo antes de viajar.
          </p>
        )}
        <div className="actions">
          <button type="submit" className="btn btn-primary" disabled={submitting}>
            {submitting ? 'Creando job…' : 'Buscar loops'}
          </button>
          {jobId && activeJob && (
            <button type="button" className="btn btn-danger" onClick={() => void cancel()}>
              Cancelar job
            </button>
          )}
          {job && job.status === 'done' && result && result.count > 0 && (
            <>
              <button type="button" className="btn" onClick={() => exportCsv(result)}>
                Exportar CSV
              </button>
              <button
                type="button"
                className="btn"
                onClick={() =>
                  downloadFile(
                    `loops-${jobId ?? 'resultado'}.json`,
                    JSON.stringify(result.results, null, 2),
                    'application/json',
                  )
                }
              >
                Exportar JSON
              </button>
            </>
          )}
        </div>
        {submitError && <p className="error">{submitError}</p>}
      </form>

      {pollError && <p className="error">Error al consultar el job: {pollError}</p>}

      {job && (
        <div className="card">
          <JobProgress job={job} />
          {job.status === 'error' && (
            <p className="error">
              {job.error ? `${job.error.code}: ${job.error.message}` : 'El job terminó con error'}
            </p>
          )}
          {job.status === 'cancelled' && <p className="notice">Job cancelado.</p>}
          {effective && (
            <p className="muted small">
              Origen resuelto: {describeOrigin(effective.origin)}
              {effective.destination ? ` · Destino: ${describeOrigin(effective.destination)}` : ''} ·
              Bodega {effective.cargo_capacity ?? '—'} t · Créditos{' '}
              {formatCredits(effective.credits)} · Rango {formatNumber(effective.max_hop_distance_ly, ' ly')}
              {effective.simulation ? ' · simulación' : ''}
            </p>
          )}
        </div>
      )}

      {job?.status === 'done' && result && (
        <>
          {result.warnings.length > 0 && (
            <ul className="warnings">
              {result.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          )}
          <div className="result-summary">
            <strong>{result.count} loops encontrados</strong>
            <span className="muted small">
              {Object.entries(result.stats)
                .filter(([, value]) => typeof value === 'number')
                .map(([key, value]) => `${key}: ${value}`)
                .join(' · ')}
            </span>
          </div>
          {result.count === 0 && (
            <div className="card">
              <h3>Sin resultados</h3>
              {result.reasons.length > 0 && (
                <ul>
                  {result.reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              )}
              {result.suggestions.length > 0 && (
                <>
                  <h4>Sugerencias para relajar filtros</h4>
                  <ul>
                    {result.suggestions.map((suggestion) => (
                      <li key={suggestion}>{suggestion}</li>
                    ))}
                  </ul>
                </>
              )}
            </div>
          )}
          {result.results.map((loop) => (
            <LoopCard key={loop.id} loop={loop} copiedId={copiedId} onCopy={copyRoute} />
          ))}
        </>
      )}
    </section>
  )
}
