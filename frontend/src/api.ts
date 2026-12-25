export type FreshnessStatus = 'fresh' | 'recent' | 'old' | 'stale' | 'unknown'

export type Freshness = {
  market_updated_at: string | null
  age_days: number | null
  status: FreshnessStatus | string
  label: string
  source: string
}

export type DangerFactor = {
  code: string
  label: string
  points: number
}

export type Danger = {
  score: number | null
  label: string
  security: string | null
  government: string | null
  state: string | null
  unknown: boolean
  factors: DangerFactor[]
}

export type SystemRef = {
  id64: number
  name: string
  security: string | null
  government: string | null
  state: string | null
  needs_permit: boolean
}

export type StationSummary = {
  station_key: string
  market_id: number
  name: string
  type: string | null
  system: SystemRef
  requires_permit: boolean
  distance_from_origin_ly: number
  has_market: boolean
  has_market_data: boolean
  market_updated_at: string | null
  market_updated_source: string | null
  has_large_pad: boolean | null
  large_pads: number | null
  medium_pads: number | null
  small_pads: number | null
  distance_to_arrival_ls: number | null
  is_planetary: boolean | null
  is_player_owned: boolean
  is_dssa_carrier: boolean
  carrier_name: string | null
  carrier_docking_access: string | null
  prohibited_commodities: string[]
  services: string[]
  economies: string[]
  visits: Record<string, number | null> | null
  trending_24h: number | null
  freshness: Freshness
  danger: Danger
}

export type StationsResponse = {
  count: number
  origin: { id64: number; name: string; x: number; y: number; z: number } | null
  within_ly: number
  max_price_age_days: number | null
  warnings: string[]
  stations: StationSummary[]
}

export type CommodityQuote = {
  commodity: string
  buy_price: number
  sell_price: number
  supply: number
  demand: number
  category: string | null
  quote_updated_at: string | null
  source: string | null
}

export type MarketResponse = {
  station: StationSummary
  freshness: Freshness
  cached: boolean
  cache_stale: boolean
  commodities: CommodityQuote[]
  export_commodities: string[]
  import_commodities: string[]
  updated_at: string | null
  error?: string | null
}

export type Health = {
  status: string
  version: string
  db: string
  edmc_bridge: { last_event_at: string | null; connected: boolean }
  spansh: { last_sync_at: string | null; last_error: string | null }
}

export type CommanderState = {
  commander: string
  system: { id64: number; name: string; x: number; y: number; z: number } | null
  station: { name: string; market_id: number | null } | null
  docked: boolean
  on_foot: boolean
  ship: { type: string | null; id: number | null; name: string | null; ident: string | null } | null
  max_jump_range: number | null
  fuel: {
    main: number | null
    reserve: number | null
    capacity_main: number | null
    capacity_reserve: number | null
  } | null
  cargo: { capacity: number | null; count: number | null } | null
  credits: number | null
  event_timestamp: string | null
  source: string
  received_at: string | null
  is_stale: boolean
  age_minutes: number | null
  label: string
  simulation_overrides: Record<string, number> | null
}

export type SettingsDefaults = {
  search_radius_ly: number
  max_price_age_days: number | null
  loop_size: number
  top: number
  max_candidates: number
  allow_planetary: boolean
  allow_player_owned: boolean
  allow_restricted_access: boolean
  allow_permit_systems: boolean
  allow_prohibited: boolean
  requires_large_pad: boolean
  max_distance_to_arrival_ls: number | null
  min_supply: number
  min_demand: number
  max_danger: number | null
}

export type SettingsSpansh = {
  min_interval_seconds: number
  market_cache_ttl_hours: number
  job_poll_seconds: number
}

export type SettingsResponse = {
  defaults: SettingsDefaults
  spansh: SettingsSpansh
  server: { port: number }
  bridge: { connected: boolean; last_event_at: string | null; outbox_pending: number }
}

export type SyncRunCounts = Record<string, number | string | null>

export type SyncRun = {
  id: number
  kind: string
  status: string
  started_at: string
  finished_at: string | null
  counts: SyncRunCounts | null
  error: string | null
}

export type SyncStatus = {
  running: boolean
  last_run: SyncRun | null
}

export type EndpointUnit =
  | {
      type: 'station'
      market_id?: number
      system_id64?: number
      system_name?: string
      station_name?: string
    }
  | { type: 'system'; system_id64?: number; system_name?: string }

export type LoopsRequest = {
  origin: EndpointUnit
  destination?: EndpointUnit | null
  search_radius_ly?: number | null
  max_hop_distance_ly?: number | null
  cargo_capacity?: number | null
  credits?: number | null
  max_price_age_days?: number | null
  include_unknown_freshness?: boolean
  requires_large_pad?: boolean
  allow_planetary?: boolean
  allow_player_owned?: boolean
  allow_restricted_access?: boolean
  allow_permit_systems?: boolean
  allow_prohibited?: boolean
  max_distance_to_arrival_ls?: number | null
  min_supply?: number | null
  min_demand?: number | null
  max_danger?: number | null
  loop_size?: number | null
  top?: number | null
  max_candidates?: number | null
  simulation?: boolean
}

export type LoopStationRef = {
  market_id: number
  station_name: string
  system: string
}

export type LoopStopRef = LoopStationRef & {
  freshness?: Freshness
  danger?: Danger
  distance_origin_ly?: number
}

export type LoopHopEndpoint = LoopStationRef & {
  freshness: Freshness
  danger: Danger
}

export type LoopHop = {
  from: LoopHopEndpoint
  to: LoopHopEndpoint
  commodity: string
  display_name: string
  category?: string | null
  buy_price: number
  sell_price: number
  supply: number
  demand: number
  tons: number
  capital_needed: number
  profit_per_ton: number
  profit_total: number
  distance_ly: number
  jumps: number
  freshness: Freshness
  danger: Danger
}

export type LoopTotals = {
  profit_total: number
  capital_needed: number
  hops: number
  jumps: number
  distance_ly: number
  worst_freshness: Freshness
  max_danger: Danger
}

export type LoopResultItem = {
  id: string
  mode: string
  origin: LoopStationRef
  destination: LoopStationRef
  stops: LoopStopRef[]
  hops: LoopHop[]
  totals: LoopTotals
  source: string
  warnings: string[]
}

export type LoopsResult = {
  count: number
  results: LoopResultItem[]
  warnings: string[]
  reasons: string[]
  suggestions: string[]
  stats: Record<string, number>
}

export type EffectiveOrigin = {
  type?: string
  market_id?: number
  station_name?: string
  system?: string
  system_name?: string
  system_id64?: number
  stations?: LoopStationRef[]
}

export type EffectiveLoops = {
  origin?: EffectiveOrigin | null
  destination?: EffectiveOrigin | null
  search_radius_ly?: number
  max_hop_distance_ly?: number
  cargo_capacity?: number
  credits?: number
  max_price_age_days?: number | null
  include_unknown_freshness?: boolean
  requires_large_pad?: boolean
  allow_planetary?: boolean
  allow_player_owned?: boolean
  allow_restricted_access?: boolean
  allow_permit_systems?: boolean
  allow_prohibited?: boolean
  max_distance_to_arrival_ls?: number | null
  min_supply?: number
  min_demand?: number
  max_danger?: number | null
  loop_size?: number
  top?: number
  simulation?: boolean
  source?: string
}

export type JobProgressInfo = {
  stage?: string
  candidates?: number
  markets_total?: number
  markets_done?: number
  markets_fetched?: number
  markets_failed?: number
  markets_cached?: number
  stations_done?: number
  stations_total?: number
  edges?: number
  anchors_total?: number
  anchors_done?: number
  evaluated?: number
  loops_found?: number
  poll_count?: number
}

export type JobError = {
  code: string
  message: string
}

export type Job = {
  job_id: string
  status: 'queued' | 'running' | 'done' | 'error' | 'cancelled'
  mode: string
  progress: JobProgressInfo | null
  request: Record<string, unknown>
  effective: EffectiveLoops
  result: LoopsResult | null
  error: JobError | null
  created_at: string
  finished_at: string | null
}

export type Diagnostics = {
  version: string
  db: { status: string; schema_version: number | null; size_bytes: number | null }
  counts: Record<string, number>
  last_sync_runs: SyncRun[]
  last_jobs: Array<{
    id: string
    kind: string
    status: string
    created_at: string
    finished_at: string | null
    error: string | null
  }>
  ingest: { total: number; last_event_at: string | null }
  logs: { available: boolean; lines: string[] }
}

export class ApiError extends Error {
  status: number
  code: string
  details: unknown

  constructor(message: string, status: number, code: string, details: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(path, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    })
  } catch {
    throw new ApiError('No se pudo conectar con el backend local', 0, 'NETWORK_ERROR', null)
  }
  let body: unknown = null
  const text = await res.text()
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      body = null
    }
  }
  if (!res.ok) {
    const err = (body as { error?: { code?: string; message?: string; details?: unknown } } | null)
      ?.error
    throw new ApiError(
      err?.message ?? `Error HTTP ${res.status}`,
      res.status,
      err?.code ?? 'HTTP_ERROR',
      err?.details ?? null,
    )
  }
  return body as T
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message
  if (err instanceof Error) return err.message
  return 'Error desconocido'
}

export const getHealth = () => request<Health>('/api/health')

export const getCommanderState = () => request<CommanderState>('/api/commander/state')

export const putSimulation = (overrides: Record<string, number>) =>
  request<CommanderState>('/api/commander/state/simulation', {
    method: 'PUT',
    body: JSON.stringify(overrides),
  })

export const deleteSimulation = () =>
  request<CommanderState>('/api/commander/state/simulation', { method: 'DELETE' })

export const getSettings = () => request<SettingsResponse>('/api/settings')

export const updateSettings = (patch: {
  defaults?: Partial<SettingsDefaults>
  spansh?: Partial<SettingsSpansh>
}) =>
  request<SettingsResponse>('/api/settings', {
    method: 'PUT',
    body: JSON.stringify(patch),
  })

export const startSync = (kind: 'all' | 'systems' | 'stations') =>
  request<{ sync_id: number; status: string }>('/api/sync/spansh', {
    method: 'POST',
    body: JSON.stringify({ kind }),
  })

export const getSyncStatus = () => request<SyncStatus>('/api/sync/status')

export const listStations = (params: Record<string, string>) => {
  const query = new URLSearchParams(params).toString()
  return request<StationsResponse>(`/api/stations${query ? `?${query}` : ''}`)
}

export const getStationMarket = (marketId: number) =>
  request<MarketResponse>(`/api/stations/${marketId}/market`)

export const refreshStationMarket = (marketId: number) =>
  request<MarketResponse>(`/api/stations/${marketId}/refresh`, { method: 'POST' })

export const createLoops = (payload: LoopsRequest) =>
  request<{ job_id: string; status: string; mode: string }>('/api/routes/loops', {
    method: 'POST',
    body: JSON.stringify(payload),
  })

export const getJob = (jobId: string) => request<Job>(`/api/routes/jobs/${jobId}`)

export const cancelJob = (jobId: string) =>
  request<Job>(`/api/routes/jobs/${jobId}/cancel`, { method: 'POST' })

export const getDiagnostics = () => request<Diagnostics>('/api/diagnostics')
