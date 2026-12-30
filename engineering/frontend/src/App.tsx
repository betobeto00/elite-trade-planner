import { useEffect, useState } from 'react'
import type { ChangeEvent, FormEvent, ReactNode } from 'react'

type ApiErrorBody = {
  error?: { code?: string; message?: string }
}

type AuthConfig =
  | { mode: 'local' }
  | { mode: 'cloud'; supabase_url: string; supabase_anon_key: string }

type AuthUser = { id: string; email: string | null }

type StoredSession = {
  access_token: string
  refresh_token?: string
  expires_at?: number
}

const SESSION_KEY = 'etp-engineering-session'
let authToken: string | null = null

function storeSession(session: StoredSession) {
  authToken = session.access_token
  window.localStorage.setItem(SESSION_KEY, JSON.stringify(session))
}

function clearSession() {
  authToken = null
  window.localStorage.removeItem(SESSION_KEY)
}

function readStoredSession(): StoredSession | null {
  try {
    const raw = window.localStorage.getItem(SESSION_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<StoredSession>
    if (typeof parsed.access_token !== 'string' || !parsed.access_token) return null
    return {
      access_token: parsed.access_token,
      refresh_token:
        typeof parsed.refresh_token === 'string' ? parsed.refresh_token : undefined,
      expires_at: typeof parsed.expires_at === 'number' ? parsed.expires_at : undefined,
    }
  } catch {
    return null
  }
}

async function refreshStoredSession(
  config: Extract<AuthConfig, { mode: 'cloud' }>,
  session: StoredSession,
): Promise<StoredSession | null> {
  if (!session.refresh_token) return null
  try {
    const response = await fetch(
      `${config.supabase_url.replace(/\/$/, '')}/auth/v1/token?grant_type=refresh_token`,
      {
        method: 'POST',
        headers: {
          apikey: config.supabase_anon_key,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ refresh_token: session.refresh_token }),
      },
    )
    if (!response.ok) return null
    const data = (await response.json()) as {
      access_token?: string
      refresh_token?: string
      expires_in?: number
    }
    if (!data.access_token) return null
    const refreshed: StoredSession = {
      access_token: data.access_token,
      refresh_token: data.refresh_token ?? session.refresh_token,
      expires_at: Date.now() + (data.expires_in ?? 3600) * 1000,
    }
    storeSession(refreshed)
    return refreshed
  } catch {
    return null
  }
}

async function sendMagicLink(
  config: Extract<AuthConfig, { mode: 'cloud' }>,
  email: string,
): Promise<void> {
  const redirect = encodeURIComponent(window.location.origin + window.location.pathname)
  const response = await fetch(
    `${config.supabase_url.replace(/\/$/, '')}/auth/v1/otp?redirect_to=${redirect}`,
    {
      method: 'POST',
      headers: {
        apikey: config.supabase_anon_key,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ email, create_user: false }),
    },
  )
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as {
      msg?: string
      error_description?: string
      message?: string
    }
    throw new Error(
      body.msg ?? body.error_description ?? body.message ?? 'No se pudo enviar el enlace mágico',
    )
  }
}

type HealthResponse = {
  status: string
  service: string
  version: string
  db: string
  catalog: {
    loaded: boolean
    blueprints: number
    engineers: number
    materials: number
  }
  journal_dir: {
    path: string
    configured: boolean
    readable: boolean
  }
}

type CatalogStatus = {
  sources: { source: string; version: string; sha256: string | null; imported_at: string }[]
  counts: Record<string, number>
  warnings: string[]
  catalog_version: string | null
  catalog_sha256: string | null
  catalog_imported_at: string | null
}

type Settings = {
  journal_dir: string | null
  include_colonia_default: boolean
  port: number
}

type BuildSummary = {
  id: number
  name: string | null
  ship_type: string | null
  ship_ident: string | null
  source_format: string
  modules_count: number
  engineered_count: number
  created_at: string
  updated_at: string
}

type BuildDetail = {
  id: number
  name: string | null
  ship_type: string | null
  ship_ident: string | null
  ship_name: string | null
  source_format: string
  created_at: string
  warnings: string[]
  unmatched: { slot: string; item_symbol: string; reason: string }[]
}

type MaterialNeed = {
  key: string
  display_name: string
  display_name_en: string
  kind: string
  group: string | null
  rarity: string | null
  origin_notes?: string | null
  needed: number
  have: number
  missing: number
  covered: boolean
}

type UnlockMaterial = MaterialNeed & { engineers: string[] }

type CommodityItem = {
  name: string
  quantity: number
  engineers: string[]
  have: number | null
  missing: number | null
  note?: string
  status: string
}

type ModuleEngineer = {
  id: string
  name: string
  region: string
  status: string
  rank_current: number | null
  rank_required: number
  rank_ok: boolean
  status_ok: boolean
}

type AlternativeEngineer = {
  id: string
  name: string
  region: string
  status: string
  rank_current: number | null
}

type RollEntry = {
  grade: number
  rolls: number
  ingredients: { key: string; quantity: number }[]
}

type PlanModule = {
  index: number
  slot: string
  item_symbol: string
  module_type: string
  display_name: string | null
  blueprint: { id: string; name: string; max_grade: number }
  target_grade: number
  current_grade: number
  experimental: { id: string; name: string } | null
  experimental_already_applied: boolean
  satisfied: boolean
  engineer: ModuleEngineer | null
  alternatives: AlternativeEngineer[]
  rolls: RollEntry[]
  materials: { key: string; quantity: number }[]
  warnings: string[]
}

type PlanStep = {
  kind: string
  description: string
  status: string
  referrer_id?: string
  referrer_status?: string
  quantity?: number
  have?: number | null
  missing?: number | null
  rank_current?: number | null
  rank_required?: number
  rank_progress_required?: number
  note?: string
}

type PlanEngineer = {
  id: string
  name: string
  region: string
  status: string
  rank_current: number | null
  rank_progress: number | null
  rank_required: number | null
  rank_ok: boolean
  referral_ready: boolean | null
  required_for: string[]
  unlock_reachable: boolean
  unlock_chain: string[]
  steps: PlanStep[]
  source_url: string | null
  verified_at: string | null
}

type KindSummary = {
  types_needed: number
  types_missing: number
  quantity_needed: number
  quantity_missing: number
}

type RankUpgradeBlueprint = {
  id: string
  module_type: string
  name: string
  max_grade: number
  cost_units: number
  grade1_ingredients: { key: string; quantity: number; rarity: string | null }[]
}

type RankUpgradeStep = {
  rank: number
  progress_from: number
  progress_to: number
  modifications: number
  rolls_per_modification: number
  rolls: number
}

type RankUpgradeEngineer = {
  engineer_id: string
  name: string
  status: string
  rank_current: number | null
  rank_progress: number | null
  rank_start: number
  progress_start: number
  rank_target: number
  progress_target: number | null
  assumed_start_rank: boolean
  reasons: string[]
  blueprint: RankUpgradeBlueprint | null
  modifications: number
  rolls: number
  steps: RankUpgradeStep[]
  materials: { key: string; quantity: number }[]
}

type RankUpgradePlan = {
  model: string
  assumption: {
    grade: number
    modifications_per_rank: number
    rolls_by_rank: Record<string, number>
    note: string
  }
  summary: {
    engineers: number
    assumed_start_ranks: number
    modifications: number
    rolls: number
    types_needed: number
    types_missing: number
    covered: number
  }
  totals: UnlockMaterial[]
  by_kind: Record<string, KindSummary>
  covered: UnlockMaterial[]
  engineers: RankUpgradeEngineer[]
  warnings: string[]
}

type PlanResponse = {
  build_id: number
  build_name: string | null
  generated_at: string
  assumptions: {
    roll_model: string
    rolls_by_grade: Record<string, number>
    include_colonia: boolean
    from_grade: number
    use_loadout: boolean
    loadout_status: 'disabled' | 'missing' | 'ship_mismatch' | 'matched'
    loadout_at: string | null
    snapshot_id: number
    materials_at: string | null
    engineers_at: string | null
  }
  summary: {
    engineered_modules: number
    blueprint_groups: number
    engineers_required: number
    engineers_total: number
    engineers_in_unlock_order: number
    engineers_locked: number
    engineers_rank_insufficient: number
    materials: { types_needed: number; types_missing: number; covered: number }
    unlock_materials_missing: number
  }
  modules: PlanModule[]
  engineers: PlanEngineer[]
  unlock_order: string[]
  materials: {
    totals: MaterialNeed[]
    by_kind: Record<string, KindSummary>
    covered: MaterialNeed[]
  }
  unlock_materials: {
    totals: UnlockMaterial[]
    commodities: CommodityItem[]
  }
  rank_upgrades: RankUpgradePlan
  warnings: string[]
  unmatched: { slot: string; item_symbol: string; reason: string }[]
}

type CommanderEngineer = {
  engineer_id: string | null
  ed_id: number
  name: string
  status: string
  rank: number | null
  rank_progress: number | null
  raw_progress: string | null
  in_catalog: boolean
}

type CommanderSnapshot = {
  id: number
  captured_at: string
  source: string
  journal_dir: string | null
  materials_at: string | null
  engineers_at: string | null
  loadout_at: string | null
  active_ship: { ship_type: string | null; ident: string | null; name: string | null } | null
  materials_count: number
  engineers_count: number
  engineers: CommanderEngineer[]
}

type CommanderMaterials = {
  snapshot_id: number
  materials: {
    key: string
    display_name: string
    display_name_en: string
    kind: string
    group: string | null
    count: number
    in_catalog: boolean
  }[]
}

type TabKey = 'import' | 'plan' | 'commander' | 'catalog'

const TABS: { key: TabKey; label: string }[] = [
  { key: 'import', label: 'Importar / Builds' },
  { key: 'plan', label: 'Plan' },
  { key: 'commander', label: 'Comandante' },
  { key: 'catalog', label: 'Catálogo / Ajustes' },
]

async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const headers = new Headers(options?.headers)
  if (authToken && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${authToken}`)
  }
  const response = await fetch(path, { ...options, headers })
  if (!response.ok) {
    if (response.status === 401 && authToken) {
      window.dispatchEvent(new Event('etp-auth-expired'))
    }
    const body = (await response.json().catch(() => ({}))) as ApiErrorBody
    throw new Error(body.error?.message ?? `Error HTTP ${response.status}`)
  }
  if (response.status === 204) {
    return undefined as T
  }
  return (await response.json()) as T
}

function errorMessage(err: unknown): string {
  return err instanceof Error ? err.message : 'No se pudo conectar con la API'
}

function fmtDate(value: string | null | undefined): string {
  if (!value) return '—'
  return value.replace('T', ' ').replace('Z', ' UTC')
}

function statusClass(status: string): string {
  if (status === 'ok' || status === 'unlocked' || status === 'ready') return 'ok'
  if (status === 'missing' || status === 'barred') return 'bad'
  if (status === 'pending' || status === 'manual_check') return 'wait'
  return 'muted-badge'
}

function ImportView({
  builds,
  onReloadBuilds,
  onOpenPlan,
  onImported,
}: {
  builds: BuildSummary[]
  onReloadBuilds: () => Promise<void>
  onOpenPlan: (buildId: number) => void
  onImported: (message: string) => void
}) {
  const [name, setName] = useState('')
  const [sourceFormat, setSourceFormat] = useState('edsy_url')
  const [payload, setPayload] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function handleImport(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    let parsedPayload: unknown = payload.trim()
    if (sourceFormat !== 'edsy_url') {
      try {
        parsedPayload = JSON.parse(payload)
      } catch {
        setError('El payload no es JSON válido')
        return
      }
    }
    if (typeof parsedPayload === 'string' && parsedPayload.length === 0) {
      setError('El payload está vacío')
      return
    }
    setBusy(true)
    try {
      const result = await api<{ build: BuildDetail }>('/api/builds/import', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: name.trim() || null,
          source_format: sourceFormat,
          payload: parsedPayload,
        }),
      })
      setPayload('')
      setName('')
      await onReloadBuilds()
      onImported(`Build importada: ${result.build.name ?? `#${result.build.id}`}`)
    } catch (err: unknown) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  async function handleRename(build: BuildSummary) {
    const next = window.prompt('Nuevo nombre de la build', build.name ?? '')
    if (!next || !next.trim()) return
    setError(null)
    try {
      await api(`/api/builds/${build.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: next.trim() }),
      })
      await onReloadBuilds()
    } catch (err: unknown) {
      setError(errorMessage(err))
    }
  }

  async function handleDelete(build: BuildSummary) {
    if (!window.confirm(`¿Borrar la build "${build.name ?? build.id}"?`)) return
    setError(null)
    try {
      await api(`/api/builds/${build.id}`, { method: 'DELETE' })
      await onReloadBuilds()
      onImported('Build borrada')
    } catch (err: unknown) {
      setError(errorMessage(err))
    }
  }

  return (
    <section className="panel" aria-labelledby="importar-titulo">
      <div className="panel-head">
        <h2 id="importar-titulo">Importar build</h2>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <form className="form" onSubmit={handleImport}>
        <label>
          <span>Nombre (opcional)</span>
          <input
            type="text"
            value={name}
            onChange={(event: ChangeEvent<HTMLInputElement>) => setName(event.target.value)}
            placeholder="Krait mk ii ingenieriz"
          />
        </label>
        <label>
          <span>Formato</span>
          <select
            value={sourceFormat}
            onChange={(event: ChangeEvent<HTMLSelectElement>) =>
              setSourceFormat(event.target.value)
            }
          >
            <option value="edsy_url">Enlace EDSY</option>
            <option value="slef">SLEF JSON</option>
            <option value="journal_loadout">Loadout de journal</option>
            <option value="normalized">JSON normalizado</option>
          </select>
        </label>
        <label className="full">
          <span>{sourceFormat === 'edsy_url' ? 'Enlace o fragmento EDSY' : 'JSON'}</span>
          <textarea
            value={payload}
            onChange={(event: ChangeEvent<HTMLTextAreaElement>) =>
              setPayload(event.target.value)
            }
            rows={5}
            placeholder={
              sourceFormat === 'edsy_url'
                ? 'https://edsy.org/#/L=... (o pega el JSON exportado)'
                : '{"Ship": "krait_mkii", "Modules": [...]}'
            }
          />
        </label>
        <div className="actions">
          <button type="submit" disabled={busy}>
            {busy ? 'Importando…' : 'Importar build'}
          </button>
        </div>
      </form>

      <div className="section-head">
        <h3>Builds guardadas</h3>
        <span className="muted">{builds.length} build(s)</span>
      </div>
      {builds.length === 0 ? (
        <p className="empty">Todavía no hay builds guardadas.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Nombre</th>
                <th>Nave</th>
                <th>Módulos</th>
                <th>Creada</th>
                <th>Acciones</th>
              </tr>
            </thead>
            <tbody>
              {builds.map((build) => (
                <tr key={build.id}>
                  <td>
                    <strong>{build.name ?? `Build #${build.id}`}</strong>
                    <div className="muted small">#{build.id} · {build.source_format}</div>
                  </td>
                  <td>
                    {build.ship_type ?? '—'}
                    <div className="muted small">{build.ship_ident ?? ''}</div>
                  </td>
                  <td>
                    {build.engineered_count}/{build.modules_count}
                    <div className="muted small">ingenierizados</div>
                  </td>
                  <td>{fmtDate(build.created_at)}</td>
                  <td className="row-actions">
                    <button type="button" onClick={() => onOpenPlan(build.id)}>
                      Ver plan
                    </button>
                    <button type="button" className="ghost" onClick={() => handleRename(build)}>
                      Renombrar
                    </button>
                    <button
                      type="button"
                      className="ghost danger"
                      onClick={() => handleDelete(build)}
                    >
                      Borrar
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

type BuildProgress = {
  percent: number
  materialsPercent: number
  materialsCovered: number
  materialsTotal: number
  engineersPercent: number
  engineersReady: number
  engineersTotal: number
  modulesKnown: boolean
  modulesPercent: number
  modulesDone: number
  modulesTotal: number
}

function computeBuildProgress(plan: PlanResponse): BuildProgress {
  const materialsTotal = plan.summary.materials.types_needed
  const materialsCovered = plan.summary.materials.covered
  const materialsRatio = materialsTotal > 0 ? Math.min(1, materialsCovered / materialsTotal) : 1
  const engineersTotal = plan.engineers.length
  const engineersReady = plan.engineers.filter(
    (engineer) => engineer.status === 'unlocked' && engineer.rank_ok,
  ).length
  const engineersRatio = engineersTotal > 0 ? engineersReady / engineersTotal : 1
  const modulesKnown =
    plan.assumptions.use_loadout && plan.assumptions.loadout_status === 'matched'
  const modulesTotal = plan.modules.length
  const modulesDone = plan.modules.filter((module) => module.satisfied).length
  const modulesRatio = modulesTotal > 0 ? modulesDone / modulesTotal : 1
  const parts = [materialsRatio, engineersRatio]
  if (modulesKnown) parts.push(modulesRatio)
  const percent =
    modulesTotal > 0 && parts.length > 0
      ? Math.round((parts.reduce((sum, value) => sum + value, 0) / parts.length) * 100)
      : 0
  return {
    percent,
    materialsPercent: Math.round(materialsRatio * 100),
    materialsCovered,
    materialsTotal,
    engineersPercent: Math.round(engineersRatio * 100),
    engineersReady,
    engineersTotal,
    modulesKnown,
    modulesPercent: Math.round(modulesRatio * 100),
    modulesDone,
    modulesTotal,
  }
}

const ORIGIN_ES: Record<string, string> = {
  'Mission reward': 'Recompensa de misión',
  'Surface prospecting': 'Prospección en superficie',
  'Signal source': 'Fuente de señal',
  'Ship salvage (transport ships)': 'Salvamento de naves (transporte)',
  'Ancient/Guardian ruins': 'Ruinas antiguas/Guardián',
  'Ship salvage (combat ships)': 'Salvamento de naves (combate)',
  Mining: 'Minería',
  'Surface data point': 'Punto de datos en superficie',
  'Mining (ice rings)': 'Minería (anillos de hielo)',
  'Ship salvage (military & authority ships)': 'Salvamento de naves (militares y de autoridad)',
  'Surface POI': 'Punto de interés en superficie',
  'Signal source (high security)': 'Fuente de señal (alta seguridad)',
  'Ship scanning (combat ships)': 'Escaneo de naves (combate)',
  'Ship scanning (transport ships)': 'Escaneo de naves (transporte)',
  'High wake scanning': 'Escaneo de estelas de salto',
  'Ship scanning (Thargoid interceptors)': 'Escaneo de naves (interceptores Thargoid)',
  'Signal source (anarchy)': 'Fuente de señal (anarquía)',
  'Signal source (low security)': 'Fuente de señal (baja seguridad)',
  'Thargoid scavengers': 'Carroñeros Thargoid',
  'Ship salvage (Thargoid ships)': 'Salvamento de naves (Thargoid)',
  'Signal source (High grade emissions, Boom)': 'Fuente de señal (emisiones de alta calidad, auge)',
  'Base scanning (Thargoid uplink devices)': 'Escaneo de bases (dispositivos de enlace Thargoid)',
  'Signal source (High grade emissions, Federation systems)': 'Fuente de señal (emisiones de alta calidad, sistemas de la Federación)',
  'Ship scanning': 'Escaneo de naves',
  'Signal source (High grade emissions, War/Civil war)': 'Fuente de señal (emisiones de alta calidad, guerra/guerra civil)',
  'Deep space data beacon': 'Baliza de datos de espacio profundo',
  'Signal source (High grade emissions, Empire systems)': 'Fuente de señal (emisiones de alta calidad, sistemas del Imperio)',
  'Signal source (High grade emissions, Civil unrest)': 'Fuente de señal (emisiones de alta calidad, disturbios civiles)',
  'Signal source (High grade emissions, Outbreak)': 'Fuente de señal (emisiones de alta calidad, brote)',
  'Thargoid Scavengers, Destroyed Thargoid Sensor': 'Carroñeros Thargoid, sensor Thargoid destruido',
  'High wake scanning (Thargoid interceptors)': 'Escaneo de estelas de salto (interceptores Thargoid)',
}

function originLabels(notes: string | null | undefined): string[] {
  if (!notes) return []
  return notes
    .split(';')
    .map((part) => part.trim())
    .filter((part) => part && !part.startsWith('Needed for '))
    .map((part) => ORIGIN_ES[part] ?? part)
}

function farmUrl(item: MaterialNeed): string {
  const query = `Elite Dangerous ${item.display_name_en} farm location`
  return `https://duckduckgo.com/?q=${encodeURIComponent(query)}`
}

const TRADER_URL = 'https://inara.cz/elite/nearest-stations/'

type PlanMaterialExportRow = {
  section: string
  key: string
  display_name: string
  kind: string
  group: string | null
  origen: string
  needed: number
  have: number
  missing: number
  covered: boolean
  engineers: string[]
}

function buildMaterialExportRows(plan: PlanResponse): PlanMaterialExportRow[] {
  const engineerNames = new Map(
    plan.engineers.map((engineer) => [engineer.id, engineer.name]),
  )
  const mapRows = (
    section: string,
    items: (MaterialNeed | UnlockMaterial)[],
  ): PlanMaterialExportRow[] =>
    items.map((item) => ({
      section,
      key: item.key,
      display_name: item.display_name,
      kind: item.kind,
      group: item.group,
      origen: originLabels(item.origin_notes).join('; '),
      needed: item.needed,
      have: item.have,
      missing: item.missing,
      covered: item.covered,
      engineers:
        'engineers' in item
          ? item.engineers.map((id) => engineerNames.get(id) ?? id)
          : [],
    }))
  return [
    ...mapRows('ingenieria', plan.materials.totals),
    ...mapRows('desbloqueo', plan.unlock_materials.totals),
    ...mapRows('subir_rangos', plan.rank_upgrades.totals),
  ]
}

function csvCell(value: string | number | boolean | null): string {
  const text = value === null ? '' : String(value)
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

function exportPlanMaterials(plan: PlanResponse, format: 'csv' | 'json') {
  const rows = buildMaterialExportRows(plan)
  const baseName = `plan-materiales-build-${plan.build_id}`
  let content: string
  let mimeType: string
  let extension: string
  if (format === 'json') {
    content = JSON.stringify(
      {
        build_id: plan.build_id,
        build_name: plan.build_name,
        generated_at: plan.generated_at,
        snapshot_id: plan.assumptions.snapshot_id,
        items: rows,
      },
      null,
      2,
    )
    mimeType = 'application/json'
    extension = 'json'
  } else {
    const header = [
      'seccion',
      'clave',
      'nombre',
      'tipo',
      'grupo',
      'origen',
      'necesario',
      'tengo',
      'falta',
      'cubierto',
      'ingenieros',
    ]
    const lines = rows.map((row) =>
      [
        row.section,
        row.key,
        row.display_name,
        row.kind,
        row.group,
        row.origen,
        row.needed,
        row.have,
        row.missing,
        row.covered ? 'si' : 'no',
        row.engineers.join('; '),
      ]
        .map(csvCell)
        .join(','),
    )
    content = `\uFEFF${[header.join(','), ...lines].join('\r\n')}\r\n`
    mimeType = 'text/csv;charset=utf-8'
    extension = 'csv'
  }
  const blob = new Blob([content], { type: mimeType })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${baseName}.${extension}`
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 60000)
}

type CompareMaterialRow = {
  key: string
  display_name: string
  kind: string
  needed_a: number
  needed_b: number
  needed: number
  have: number
  missing: number
}

type CompareEngineerRow = {
  id: string
  name: string
  region: string
  status: string
  rank_current: number | null
  rank_required: number | null
  in_a: boolean
  in_b: boolean
}

type PlanComparison = {
  materials: CompareMaterialRow[]
  material_summary: {
    types_needed: number
    types_missing: number
    shared: number
    only_a: number
    only_b: number
    quantity_missing: number
  }
  engineers: CompareEngineerRow[]
  engineer_summary: {
    total: number
    shared: number
    only_a: number
    only_b: number
    unlocked: number
  }
}

const COMPARE_KIND_ORDER: Record<string, number> = { raw: 0, manufactured: 1, encoded: 2 }

function comparePlans(a: PlanResponse, b: PlanResponse): PlanComparison {
  const materialMap = new Map<
    string,
    { display_name: string; kind: string; needed_a: number; needed_b: number; have: number }
  >()
  for (const item of a.materials.totals) {
    materialMap.set(item.key, {
      display_name: item.display_name,
      kind: item.kind,
      needed_a: item.needed,
      needed_b: 0,
      have: item.have,
    })
  }
  for (const item of b.materials.totals) {
    const current = materialMap.get(item.key)
    if (current) {
      current.needed_b = item.needed
    } else {
      materialMap.set(item.key, {
        display_name: item.display_name,
        kind: item.kind,
        needed_a: 0,
        needed_b: item.needed,
        have: item.have,
      })
    }
  }
  const materials: CompareMaterialRow[] = Array.from(materialMap.entries())
    .map(([key, item]) => {
      const needed = item.needed_a + item.needed_b
      return {
        key,
        display_name: item.display_name,
        kind: item.kind,
        needed_a: item.needed_a,
        needed_b: item.needed_b,
        needed,
        have: item.have,
        missing: Math.max(0, needed - item.have),
      }
    })
    .sort((x, y) => {
      const kindDiff =
        (COMPARE_KIND_ORDER[x.kind] ?? 99) - (COMPARE_KIND_ORDER[y.kind] ?? 99)
      if (kindDiff !== 0) return kindDiff
      return x.display_name.localeCompare(y.display_name, 'es')
    })

  const engineerMap = new Map<string, CompareEngineerRow>()
  const addEngineers = (plan: PlanResponse, side: 'a' | 'b') => {
    for (const engineer of plan.engineers) {
      const current = engineerMap.get(engineer.id)
      if (current) {
        if (side === 'a') current.in_a = true
        else current.in_b = true
      } else {
        engineerMap.set(engineer.id, {
          id: engineer.id,
          name: engineer.name,
          region: engineer.region,
          status: engineer.status,
          rank_current: engineer.rank_current,
          rank_required: engineer.rank_required,
          in_a: side === 'a',
          in_b: side === 'b',
        })
      }
    }
  }
  addEngineers(a, 'a')
  addEngineers(b, 'b')
  const engineers = Array.from(engineerMap.values()).sort((x, y) =>
    x.name.localeCompare(y.name, 'es'),
  )

  return {
    materials,
    material_summary: {
      types_needed: materials.length,
      types_missing: materials.filter((item) => item.missing > 0).length,
      shared: materials.filter((item) => item.needed_a > 0 && item.needed_b > 0).length,
      only_a: materials.filter((item) => item.needed_a > 0 && item.needed_b === 0).length,
      only_b: materials.filter((item) => item.needed_a === 0 && item.needed_b > 0).length,
      quantity_missing: materials.reduce((sum, item) => sum + item.missing, 0),
    },
    engineers,
    engineer_summary: {
      total: engineers.length,
      shared: engineers.filter((item) => item.in_a && item.in_b).length,
      only_a: engineers.filter((item) => item.in_a && !item.in_b).length,
      only_b: engineers.filter((item) => !item.in_a && item.in_b).length,
      unlocked: engineers.filter((item) => item.status === 'unlocked').length,
    },
  }
}

function PlanComparisonView({
  basePlan,
  otherPlan,
}: {
  basePlan: PlanResponse
  otherPlan: PlanResponse
}) {
  const comparison = comparePlans(basePlan, otherPlan)
  const labelA = `#${basePlan.build_id} · ${basePlan.build_name ?? 'Sin nombre'}`
  const labelB = `#${otherPlan.build_id} · ${otherPlan.build_name ?? 'Sin nombre'}`
  if (basePlan.assumptions.snapshot_id !== otherPlan.assumptions.snapshot_id) {
    return (
      <div className="warning-box">
        Las dos builds usan snapshots distintos; vuelve a recargar el plan para comparar con el mismo inventario.
      </div>
    )
  }
  return (
    <section className="compare-box" id="plan-comparacion" aria-labelledby="comparacion-titulo">
      <div className="section-head">
        <h3 id="comparacion-titulo">Comparación de builds</h3>
        <span className="meta">Snapshot #{basePlan.assumptions.snapshot_id}</span>
      </div>
      <p className="meta">
        <strong>A:</strong> {labelA} · <strong>B:</strong> {labelB}
      </p>
      <div className="summary-grid">
        <div className="stat">
          <span>Materiales combinados</span>
          <strong>{comparison.material_summary.types_needed}</strong>
        </div>
        <div className="stat">
          <span>Tipos faltantes</span>
          <strong>{comparison.material_summary.types_missing}</strong>
        </div>
        <div className="stat">
          <span>Compartidos</span>
          <strong>{comparison.material_summary.shared}</strong>
        </div>
        <div className="stat">
          <span>Solo A</span>
          <strong>{comparison.material_summary.only_a}</strong>
        </div>
        <div className="stat">
          <span>Solo B</span>
          <strong>{comparison.material_summary.only_b}</strong>
        </div>
        <div className="stat">
          <span>Ingenieros combinados</span>
          <strong>{comparison.engineer_summary.total}</strong>
        </div>
        <div className="stat">
          <span>Ingenieros compartidos</span>
          <strong>{comparison.engineer_summary.shared}</strong>
        </div>
        <div className="stat">
          <span>Ingenieros desbloqueados</span>
          <strong>{comparison.engineer_summary.unlocked}</strong>
        </div>
      </div>
      <p className="meta">
        Materiales combinados: se suman las cantidades de A y B y se descuentan una sola vez del inventario actual.
      </p>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Material</th>
              <th>Tipo</th>
              <th>A</th>
              <th>B</th>
              <th>Total</th>
              <th>Tienes</th>
              <th>Falta</th>
            </tr>
          </thead>
          <tbody>
            {comparison.materials.map((item) => (
              <tr key={item.key} className={item.missing > 0 ? undefined : 'covered-row'}>
                <td>{item.display_name}</td>
                <td>{item.kind}</td>
                <td>{item.needed_a || '—'}</td>
                <td>{item.needed_b || '—'}</td>
                <td>{item.needed}</td>
                <td>{item.have}</td>
                <td>{item.missing > 0 ? item.missing : 'cubierto'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Ingeniero</th>
              <th>Región</th>
              <th>Builds</th>
              <th>Estado</th>
              <th>Rango actual / requerido</th>
            </tr>
          </thead>
          <tbody>
            {comparison.engineers.map((engineer) => (
              <tr key={engineer.id}>
                <td>{engineer.name}</td>
                <td>{engineer.region}</td>
                <td>{engineer.in_a && engineer.in_b ? 'A y B' : engineer.in_a ? 'Solo A' : 'Solo B'}</td>
                <td>
                  <span className={`badge ${statusClass(engineer.status)}`}>{engineer.status}</span>
                </td>
                <td>
                  {engineer.rank_current ?? '—'} / {engineer.rank_required ?? 'solo referidor'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function PlanInventoryAlert({ plan }: { plan: PlanResponse }) {
  const sections = [
    plan.materials.totals,
    plan.unlock_materials.totals,
    plan.rank_upgrades.totals,
  ]
  const totalTypes = sections.reduce((sum, items) => sum + items.length, 0)
  const missingTypes = sections.reduce(
    (sum, items) => sum + items.filter((item) => item.missing > 0).length,
    0,
  )
  if (totalTypes === 0) return null
  if (missingTypes === 0) {
    if (plan.unlock_materials.commodities.length > 0) {
      return (
        <p className="notice inventory-alert" id="plan-inventario" role="status">
          Materiales cubiertos. Revisa las {plan.unlock_materials.commodities.length}{' '}
          mercancía(s) de desbloqueo manualmente.
        </p>
      )
    }
    return (
      <p className="notice inventory-alert" id="plan-inventario" role="status">
        Inventario completo: tienes todos los materiales de esta build.
      </p>
    )
  }
  return null
}

function PlanProgressBar({ plan }: { plan: PlanResponse }) {
  const progress = computeBuildProgress(plan)
  return (
    <div className="progress-card" id="plan-progreso">
      <div className="progress-head">
        <h3>Progreso del build</h3>
        <strong className="progress-pct">{progress.percent}%</strong>
      </div>
      <div
        className="progress-track"
        role="progressbar"
        aria-label="Progreso del build"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={progress.percent}
      >
        <div className="progress-fill" style={{ width: `${progress.percent}%` }} />
      </div>
      <div className="progress-parts">
        <span className="chip">
          Materiales: {progress.materialsCovered}/{progress.materialsTotal} tipos (
          {progress.materialsPercent}%)
        </span>
        <span className="chip">
          Ingenieros listos: {progress.engineersReady}/{progress.engineersTotal} (
          {progress.engineersPercent}%)
        </span>
        {progress.modulesKnown ? (
          <span className="chip">
            Módulos objetivo: {progress.modulesDone}/{progress.modulesTotal} (
            {progress.modulesPercent}%)
          </span>
        ) : (
          <span className="chip">Módulos objetivo: activa el Loadout para medir</span>
        )}
      </div>
      <p className="meta">
        Promedio de materiales e ingenieros listos (desbloqueados y con rango suficiente).
        {progress.modulesKnown
          ? ' Incluye los módulos objetivo según el Loadout.'
          : ' Los módulos se miden cuando el Loadout coincide con la nave.'}
      </p>
    </div>
  )
}

function PlanSection({
  id,
  title,
  meta,
  open,
  onToggle,
  children,
}: {
  id: string
  title: string
  meta?: string
  open: boolean
  onToggle: () => void
  children: ReactNode
}) {
  return (
    <section className="plan-section" id={id}>
      <button
        type="button"
        className="plan-section-toggle"
        aria-expanded={open}
        aria-controls={`${id}-body`}
        onClick={onToggle}
      >
        <span className="plan-section-title">
          <span className="plan-section-chevron" aria-hidden="true">
            {open ? '▾' : '▸'}
          </span>
          {title}
        </span>
        {meta && <span className="section-meta">{meta}</span>}
      </button>
      {open && (
        <div className="plan-section-body" id={`${id}-body`}>
          {children}
        </div>
      )}
    </section>
  )
}

type PlanIndexGroup = {
  key: string
  title: string
  count?: number
  items: { id: string; label: string; section?: string }[]
}

function PlanIndex({
  plan,
  openGroups,
  onToggleGroup,
  onNavigate,
  onClose,
}: {
  plan: PlanResponse
  openGroups: Record<string, boolean>
  onToggleGroup: (key: string) => void
  onNavigate: (targetId: string, sectionId?: string) => void
  onClose: () => void
}) {
  const groups: PlanIndexGroup[] = [
    {
      key: 'resumen',
      title: 'Resumen',
      items: [
        { id: 'plan-progreso', label: 'Progreso del build' },
        ...(plan.warnings.length > 0
          ? [{ id: 'plan-avisos', label: `Avisos (${plan.warnings.length})` }]
          : []),
        ...(plan.unmatched.length > 0
          ? [{ id: 'plan-no-resueltos', label: `No resueltos (${plan.unmatched.length})` }]
          : []),
      ],
    },
    {
      key: 'modules',
      title: 'Módulos',
      count: plan.modules.length,
      items: plan.modules.map((module) => ({
        id: `module-${module.index}`,
        label: `${module.display_name ?? module.module_type} · ${module.slot}`,
        section: 'plan-modulos',
      })),
    },
    {
      key: 'engineers',
      title: 'Ingenieros',
      count: plan.engineers.length,
      items: plan.engineers.map((engineer) => ({
        id: `engineer-${engineer.id}`,
        label: engineer.name,
        section: 'plan-ingenieros',
      })),
    },
    {
      key: 'materials',
      title: 'Materiales',
      count: 3,
      items: [
        { id: 'plan-materiales-ingenieria', label: 'Ingeniería', section: 'plan-materiales-ingenieria' },
        { id: 'plan-materiales-desbloqueo', label: 'Desbloqueo', section: 'plan-materiales-desbloqueo' },
        { id: 'plan-subir-rangos', label: 'Subir rangos', section: 'plan-subir-rangos' },
      ],
    },
  ]

  return (
    <div className="index-overlay" role="presentation" onClick={onClose}>
      <aside
        className="plan-index"
        role="dialog"
        aria-modal="true"
        aria-label="Índice del plan"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="plan-index-head">
          <h3>Índice del plan</h3>
          <button
            type="button"
            className="ghost index-close"
            onClick={onClose}
            aria-label="Cerrar índice"
          >
            ✕
          </button>
        </div>
        <nav className="index-tree" aria-label="Índice de secciones">
          {groups.map((group) => {
            const isOpen = Boolean(openGroups[group.key])
            return (
              <div className="index-group" key={group.key}>
                <button
                  type="button"
                  className="index-group-toggle"
                  aria-expanded={isOpen}
                  onClick={() => onToggleGroup(group.key)}
                >
                  <span className="index-chevron" aria-hidden="true">
                    {isOpen ? '▾' : '▸'}
                  </span>
                  <span>{group.title}</span>
                  {group.count !== undefined && (
                    <span className="index-count">{group.count}</span>
                  )}
                </button>
                {isOpen && (
                  <div className="index-children">
                    {group.items.length === 0 ? (
                      <span className="muted small">Sin elementos.</span>
                    ) : (
                      group.items.map((item) => (
                        <button
                          key={item.id}
                          type="button"
                          className="index-item"
                          onClick={() => onNavigate(item.id, item.section)}
                        >
                          {item.label}
                        </button>
                      ))
                    )}
                  </div>
                )}
              </div>
            )
          })}
        </nav>
      </aside>
    </div>
  )
}

function MaterialOrigin({ item }: { item: MaterialNeed }) {
  const origins = originLabels(item.origin_notes)
  return (
    <div className="material-origin">
      <span className="muted small">{origins.length > 0 ? origins.join(' · ') : 'Origen no disponible'}</span>
      <span className="origin-links">
        <a href={farmUrl(item)} target="_blank" rel="noreferrer">
          Farmear
        </a>
        <a href={TRADER_URL} target="_blank" rel="noreferrer">
          Traders
        </a>
      </span>
    </div>
  )
}

function EngineeringMaterialsTables({ plan }: { plan: PlanResponse }) {
  const kinds = ['raw', 'manufactured', 'encoded']
  return (
    <>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Categoría</th>
              <th>Tipos necesarios</th>
              <th>Tipos faltantes</th>
              <th>Cantidad necesaria</th>
              <th>Cantidad faltante</th>
            </tr>
          </thead>
          <tbody>
            {kinds.map((kind) => {
              const summary = plan.materials.by_kind[kind]
              if (!summary) return null
              return (
                <tr key={kind}>
                  <td>{kind}</td>
                  <td>{summary.types_needed}</td>
                  <td>{summary.types_missing}</td>
                  <td>{summary.quantity_needed}</td>
                  <td>{summary.quantity_missing}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Material</th>
              <th>Tipo</th>
              <th>Grupo</th>
              <th>Origen y enlaces</th>
              <th>Necesario</th>
              <th>Tengo</th>
              <th>Falta</th>
            </tr>
          </thead>
          <tbody>
            {plan.materials.totals.map((item) => (
              <tr key={item.key} className={item.covered ? 'covered-row' : ''}>
                <td>
                  <strong>{item.display_name}</strong>
                  <div className="muted small">{item.key}</div>
                </td>
                <td>{item.kind}</td>
                <td>{item.group ?? '—'}</td>
                <td><MaterialOrigin item={item} /></td>
                <td>{item.needed}</td>
                <td>{item.have}</td>
                <td>
                  <span className={`badge ${item.covered ? 'ok' : 'bad'}`}>
                    {item.missing}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {plan.materials.covered.length > 0 && (
        <details className="details">
          <summary>Materiales ya cubiertos ({plan.materials.covered.length})</summary>
          <div className="chips">
            {plan.materials.covered.map((item) => (
              <span className="chip ok" key={item.key}>
                {item.display_name}: {item.have}/{item.needed}
              </span>
            ))}
          </div>
        </details>
      )}

    </>
  )
}

function UnlockMaterialsTables({ plan }: { plan: PlanResponse }) {
  return (
    <>
      {plan.unlock_materials.totals.length === 0 ? (
        <p className="empty">Sin requisitos de materiales para desbloqueo.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Material</th>
                <th>Ingenieros</th>
                <th>Origen y enlaces</th>
                <th>Necesario</th>
                <th>Tengo</th>
                <th>Falta</th>
              </tr>
            </thead>
            <tbody>
              {plan.unlock_materials.totals.map((item) => (
                <tr key={item.key}>
                  <td>
                    <strong>{item.display_name}</strong>
                    <div className="muted small">{item.key}</div>
                  </td>
                  <td>{item.engineers.join(', ')}</td>
                  <td><MaterialOrigin item={item} /></td>
                  <td>{item.needed}</td>
                  <td>{item.have}</td>
                  <td>{item.missing}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {plan.unlock_materials.commodities.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Mercancía</th>
                <th>Ingenieros</th>
                <th>Cantidad</th>
                <th>Estado</th>
              </tr>
            </thead>
            <tbody>
              {plan.unlock_materials.commodities.map((item) => (
                <tr key={`${item.name}-${item.quantity}`}>
                  <td>
                    <strong>{item.name}</strong>
                    {item.note && <div className="muted small">{item.note}</div>}
                  </td>
                  <td>{item.engineers.join(', ')}</td>
                  <td>{item.quantity}</td>
                  <td>
                    <span className={`badge ${statusClass(item.status)}`}>{item.status}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}

function RankUpgradesSection({ plan }: { plan: PlanResponse }) {
  const upgrades = plan.rank_upgrades
  const names = new Map(upgrades.engineers.map((item) => [item.engineer_id, item.name]))
  const kinds = ['raw', 'manufactured', 'encoded']

  return (
    <>
      <p className="meta">{upgrades.assumption.note}</p>
      {upgrades.engineers.length === 0 ? (
        <p className="empty">No hay subidas de rango pendientes para esta build.</p>
      ) : (
        <>
          <div className="cards">
            {upgrades.engineers.map((entry) => (
              <article className="card" key={entry.engineer_id}>
                <div className="card-head">
                  <div>
                    <strong>{entry.name}</strong>
                    <p className="meta">
                      Rango {entry.rank_start} → {entry.rank_target}
                      {entry.progress_target !== null
                        ? ` · progreso objetivo ${entry.progress_target}%`
                        : ''}
                    </p>
                  </div>
                  <span className={`badge ${statusClass(entry.status)}`}>{entry.status}</span>
                </div>
                {entry.assumed_start_rank && (
                  <p className="meta">Estimado desde rango 1: rango actual desconocido.</p>
                )}
                <p className="meta">
                  Motivo: {entry.reasons.join(', ') || '—'}
                  {entry.blueprint
                    ? ` · Blueprint G1: ${entry.blueprint.module_type} — ${entry.blueprint.name}`
                    : ' · Sin blueprint G1 disponible'}
                </p>
                <p className="meta">
                  {entry.modifications} modificaciones · {entry.rolls} tiradas G1
                  {entry.progress_start > 0 ? ` · progreso actual ${entry.progress_start}%` : ''}
                </p>
                {entry.steps.length > 0 && (
                  <details className="details">
                    <summary>Pasos por rango ({entry.steps.length})</summary>
                    <ul className="issues">
                      {entry.steps.map((step) => (
                        <li key={step.rank}>
                          Rango {step.rank}: {step.progress_from}% → {step.progress_to}% ·{' '}
                          {step.modifications} mod · {step.rolls} tiradas (
                          {step.rolls_per_modification}/mod)
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
                {entry.materials.length > 0 && (
                  <div className="chips">
                    {entry.materials.map((item) => (
                      <span className="chip" key={item.key}>
                        {item.key} × {item.quantity}
                      </span>
                    ))}
                  </div>
                )}
              </article>
            ))}
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Categoría</th>
                  <th>Tipos necesarios</th>
                  <th>Tipos faltantes</th>
                  <th>Cantidad necesaria</th>
                  <th>Cantidad faltante</th>
                </tr>
              </thead>
              <tbody>
                {kinds.map((kind) => {
                  const summary = upgrades.by_kind[kind]
                  if (!summary) return null
                  return (
                    <tr key={kind}>
                      <td>{kind}</td>
                      <td>{summary.types_needed}</td>
                      <td>{summary.types_missing}</td>
                      <td>{summary.quantity_needed}</td>
                      <td>{summary.quantity_missing}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          {upgrades.totals.length === 0 ? (
            <p className="empty">Sin materiales G1 estimados.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Material</th>
                    <th>Tipo</th>
                    <th>Ingenieros</th>
                    <th>Origen y enlaces</th>
                    <th>Necesario</th>
                    <th>Tengo</th>
                    <th>Falta</th>
                  </tr>
                </thead>
                <tbody>
                  {upgrades.totals.map((item) => (
                    <tr key={item.key} className={item.covered ? 'covered-row' : ''}>
                      <td>
                        <strong>{item.display_name}</strong>
                        <div className="muted small">{item.key}</div>
                      </td>
                      <td>{item.kind}</td>
                      <td>
                        {item.engineers.map((id) => names.get(id) ?? id).join(', ')}
                      </td>
                      <td><MaterialOrigin item={item} /></td>
                      <td>{item.needed}</td>
                      <td>{item.have}</td>
                      <td>
                        <span className={`badge ${item.covered ? 'ok' : 'bad'}`}>
                          {item.missing}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {upgrades.covered.length > 0 && (
            <details className="details">
              <summary>Materiales G1 ya cubiertos ({upgrades.covered.length})</summary>
              <div className="chips">
                {upgrades.covered.map((item) => (
                  <span className="chip ok" key={item.key}>
                    {item.display_name}: {item.have}/{item.needed}
                  </span>
                ))}
              </div>
            </details>
          )}
        </>
      )}
    </>
  )
}

function PlanView({
  builds,
  selectedBuildId,
  onSelectBuild,
  includeColonia,
  setIncludeColonia,
  snapshotVersion,
}: {
  builds: BuildSummary[]
  selectedBuildId: number | null
  onSelectBuild: (buildId: number | null) => void
  includeColonia: boolean
  setIncludeColonia: (value: boolean) => void
  snapshotVersion: number
}) {
  const [plan, setPlan] = useState<PlanResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [reloadToken, setReloadToken] = useState(0)
  const [useLoadout, setUseLoadout] = useState(false)
  const [compareBuildId, setCompareBuildId] = useState<number | null>(null)
  const [comparePlan, setComparePlan] = useState<PlanResponse | null>(null)
  const [compareError, setCompareError] = useState<string | null>(null)
  const [compareLoading, setCompareLoading] = useState(false)
  const [indexOpen, setIndexOpen] = useState(false)
  const [openSections, setOpenSections] = useState<Record<string, boolean>>({})
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({})

  useEffect(() => {
    if (selectedBuildId === null) return
    let active = true
    const query = new URLSearchParams({
      include_colonia: includeColonia ? 'true' : 'false',
      use_loadout: useLoadout ? 'true' : 'false',
    })
    api<PlanResponse>(`/api/builds/${selectedBuildId}/plan?${query.toString()}`)
      .then((data) => {
        if (active) {
          setPlan(data)
          setError(null)
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setPlan(null)
          setError(errorMessage(err))
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [selectedBuildId, includeColonia, useLoadout, snapshotVersion, reloadToken])

  useEffect(() => {
    if (
      compareBuildId === null ||
      selectedBuildId === null ||
      compareBuildId === selectedBuildId
    ) {
      return
    }
    let active = true
    const query = new URLSearchParams({
      include_colonia: includeColonia ? 'true' : 'false',
      use_loadout: useLoadout ? 'true' : 'false',
    })
    api<PlanResponse>(`/api/builds/${compareBuildId}/plan?${query.toString()}`)
      .then((data) => {
        if (active) {
          setComparePlan(data)
          setCompareError(null)
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setComparePlan(null)
          setCompareError(errorMessage(err))
        }
      })
      .finally(() => {
        if (active) setCompareLoading(false)
      })
    return () => {
      active = false
    }
  }, [compareBuildId, selectedBuildId, includeColonia, useLoadout, snapshotVersion, reloadToken])

  useEffect(() => {
    if (!indexOpen) return
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') setIndexOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [indexOpen])

  function toggleSection(id: string) {
    setOpenSections((current) => ({ ...current, [id]: !current[id] }))
  }

  function toggleGroup(key: string) {
    setOpenGroups((current) => ({ ...current, [key]: !current[key] }))
  }

  function navigateTo(targetId: string, sectionId?: string) {
    if (sectionId) {
      setOpenSections((current) => ({ ...current, [sectionId]: true }))
    }
    setIndexOpen(false)
    window.setTimeout(() => {
      document.getElementById(targetId)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 60)
  }

  return (
    <section className="panel" aria-labelledby="plan-titulo">
      <div className="panel-head">
        <h2 id="plan-titulo">Plan de ingeniería</h2>
        <div className="plan-head-actions">
          {plan && (
            <>
              <button
                type="button"
                className="ghost index-button"
                onClick={() => setIndexOpen(true)}
                aria-haspopup="dialog"
                aria-expanded={indexOpen}
              >
                ☰ Índice
              </button>
              <button
                type="button"
                className="ghost export-button"
                onClick={() => exportPlanMaterials(plan, 'csv')}
              >
                Exportar CSV
              </button>
              <button
                type="button"
                className="ghost export-button"
                onClick={() => exportPlanMaterials(plan, 'json')}
              >
                Exportar JSON
              </button>
            </>
          )}
          <span className="badge wait">{loading ? 'calculando…' : 'actualizado'}</span>
        </div>
      </div>
      {indexOpen && plan && (
        <PlanIndex
          plan={plan}
          openGroups={openGroups}
          onToggleGroup={toggleGroup}
          onNavigate={navigateTo}
          onClose={() => setIndexOpen(false)}
        />
      )}
      <div className="toolbar">
        <label>
          <span>Build</span>
          <select
            value={selectedBuildId ?? ''}
            onChange={(event: ChangeEvent<HTMLSelectElement>) => {
              const nextId = event.target.value ? Number(event.target.value) : null
              setPlan(null)
              setLoading(true)
              setOpenSections({})
              setIndexOpen(false)
              if (nextId !== null && nextId === compareBuildId) {
                setCompareBuildId(null)
                setComparePlan(null)
                setCompareError(null)
                setCompareLoading(false)
              } else if (compareBuildId !== null) {
                setComparePlan(null)
                setCompareError(null)
                setCompareLoading(true)
              }
              onSelectBuild(nextId)
            }}
          >
            <option value="">— Selecciona una build —</option>
            {builds.map((build) => (
              <option key={build.id} value={build.id}>
                #{build.id} · {build.name ?? 'Sin nombre'}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span>Comparar con</span>
          <select
            value={compareBuildId ?? ''}
            disabled={selectedBuildId === null || builds.length < 2}
            onChange={(event: ChangeEvent<HTMLSelectElement>) => {
              const nextId = event.target.value ? Number(event.target.value) : null
              setComparePlan(null)
              setCompareError(null)
              setCompareLoading(nextId !== null && nextId !== selectedBuildId)
              setCompareBuildId(nextId)
            }}
          >
            <option value="">— Sin comparación —</option>
            {builds
              .filter((build) => build.id !== selectedBuildId)
              .map((build) => (
                <option key={build.id} value={build.id}>
                  #{build.id} · {build.name ?? 'Sin nombre'}
                </option>
              ))}
          </select>
        </label>
        <label className="inline-check">
          <input
            type="checkbox"
            checked={includeColonia}
            onChange={(event: ChangeEvent<HTMLInputElement>) => {
              setCompareLoading(compareBuildId !== null)
              setIncludeColonia(event.target.checked)
            }}
          />
          <span>Incluir Colonia como ingeniero principal</span>
        </label>
        <label className="inline-check">
          <input
            type="checkbox"
            checked={useLoadout}
            onChange={(event: ChangeEvent<HTMLInputElement>) => {
              setCompareLoading(compareBuildId !== null)
              setUseLoadout(event.target.checked)
            }}
          />
          <span>Descontar grados ya aplicados en la nave activa</span>
        </label>
        <button
          type="button"
          className="ghost"
          onClick={() => {
            setLoading(true)
            setCompareLoading(compareBuildId !== null)
            setReloadToken((value) => value + 1)
          }}
        >
          Recargar plan
        </button>
      </div>

      {builds.length === 0 && <p className="empty">Importa una build para calcular el plan.</p>}
      {selectedBuildId !== null && builds.length === 1 && (
        <p className="meta">Importa otra build para comparar objetivos de ingeniería.</p>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      {!plan && !error && selectedBuildId !== null && loading && (
        <p className="empty">Calculando plan…</p>
      )}
      {compareBuildId !== null && compareLoading && (
        <p className="empty">Calculando comparación…</p>
      )}
      {compareError && <p className="error" role="alert">{compareError}</p>}
      {plan && comparePlan && !compareLoading && (
        <PlanComparisonView basePlan={plan} otherPlan={comparePlan} />
      )}

      {plan && (
        <>
          <PlanProgressBar plan={plan} />
          <PlanInventoryAlert plan={plan} />
          <div className="summary-grid">
            <div className="stat"><span>Módulos</span><strong>{plan.summary.engineered_modules}</strong></div>
            <div className="stat"><span>Grupos de blueprint</span><strong>{plan.summary.blueprint_groups}</strong></div>
            <div className="stat"><span>Ingenieros directos</span><strong>{plan.summary.engineers_required}</strong></div>
            <div className="stat"><span>Ingenieros totales</span><strong>{plan.summary.engineers_total}</strong></div>
            <div className="stat"><span>Bloqueados</span><strong>{plan.summary.engineers_locked}</strong></div>
            <div className="stat"><span>Rango insuficiente</span><strong>{plan.summary.engineers_rank_insufficient}</strong></div>
            <div className="stat"><span>Tipos faltantes</span><strong>{plan.summary.materials.types_missing}</strong></div>
            <div className="stat"><span>Cubiertos</span><strong>{plan.summary.materials.covered}</strong></div>
          </div>
          <p className="meta">
            Snapshot #{plan.assumptions.snapshot_id} · materiales {fmtDate(plan.assumptions.materials_at)} ·
            ingenieros {fmtDate(plan.assumptions.engineers_at)} · modelo {plan.assumptions.roll_model} ·
            Colonia {plan.assumptions.include_colonia ? 'sí' : 'no'} · Loadout{' '}
            {plan.assumptions.loadout_status === 'matched'
              ? `aplicado (${fmtDate(plan.assumptions.loadout_at)})`
              : plan.assumptions.loadout_status === 'missing'
                ? 'sin datos'
                : plan.assumptions.loadout_status === 'ship_mismatch'
                  ? 'de otra nave'
                  : 'no usado'}
            {' '}· generado {fmtDate(plan.generated_at)}
          </p>

          {plan.warnings.length > 0 && (
            <div className="warning-box" id="plan-avisos">
              <h3>Avisos</h3>
              <ul>
                {plan.warnings.map((warning, index) => (
                  <li key={`${index}-${warning}`}>{warning}</li>
                ))}
              </ul>
            </div>
          )}
          {plan.unmatched.length > 0 && (
            <div className="warning-box" id="plan-no-resueltos">
              <h3>Elementos no resueltos</h3>
              <ul>
                {plan.unmatched.map((item, index) => (
                  <li key={`${index}-${item.slot}-${item.reason}`}>
                    {item.slot} · {item.item_symbol} · {item.reason}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <PlanSection
            id="plan-modulos"
            title={`Módulos (${plan.modules.length})`}
            meta={`${plan.modules.filter((module) => module.satisfied).length} de ${plan.modules.length} cumplidos`}
            open={Boolean(openSections['plan-modulos'])}
            onToggle={() => toggleSection('plan-modulos')}
          >
            <div className="cards">
              {plan.modules.map((module) => (
                <article className="card" id={`module-${module.index}`} key={module.index}>
                <div className="card-head">
                  <div>
                    <h4>
                      {module.display_name ?? module.module_type}{' '}
                      <span className="muted">· {module.slot}</span>
                    </h4>
                    <p className="meta">
                      {module.blueprint.name} G{module.target_grade}
                      {module.current_grade > 0 ? ` · actual G${module.current_grade}` : ''}
                      {module.experimental
                        ? ` · Experimental: ${module.experimental.name}${
                            module.experimental_already_applied ? ' (ya aplicado)' : ''
                          }`
                        : ''}
                    </p>
                  </div>
                  {module.satisfied ? (
                    <span className="badge ok">objetivo cumplido</span>
                  ) : (
                    module.engineer && (
                      <span className={`badge ${statusClass(module.engineer.status)}`}>
                        {module.engineer.status}
                      </span>
                    )
                  )}
                </div>
                {module.satisfied ? (
                  <p className="meta">
                    Objetivo ya cumplido en la nave activa; no requiere ingeniero.
                  </p>
                ) : module.engineer ? (
                  <p className="meta">
                    <strong>{module.engineer.name}</strong> ({module.engineer.region}) · rango{' '}
                    {module.engineer.rank_current ?? '—'}/{module.engineer.rank_required} ·{' '}
                    {module.engineer.rank_ok ? 'rango suficiente' : 'subir rango'}
                  </p>
                ) : (
                  <p className="meta">Sin ingeniero elegible asignado.</p>
                )}
                {module.alternatives.length > 0 && (
                  <p className="meta">
                    Alternativas:{' '}
                    {module.alternatives
                      .map(
                        (alt) =>
                          `${alt.name} (${alt.region}, ${alt.status}${
                            alt.rank_current !== null ? `, rango ${alt.rank_current}` : ''
                          })`,
                      )
                      .join(' · ')}
                  </p>
                )}
                {module.warnings.length > 0 && (
                  <ul className="inline-errors">
                    {module.warnings.map((warning) => (
                      <li key={warning}>{warning}</li>
                    ))}
                  </ul>
                )}
                <details className="details">
                  <summary>
                    {module.satisfied
                      ? 'Sin tiradas ni materiales pendientes'
                      : `Tiradas y materiales (${module.materials.length} tipos)`}
                  </summary>
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Grado</th>
                          <th>Tiradas</th>
                          <th>Ingredientes por grado</th>
                        </tr>
                      </thead>
                      <tbody>
                        {module.rolls.map((roll) => (
                          <tr key={roll.grade}>
                            <td>G{roll.grade}</td>
                            <td>{roll.rolls}</td>
                            <td>
                              {roll.ingredients
                                .map((ing) => `${ing.key} ×${ing.quantity}`)
                                .join(', ')}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="chips">
                    {module.materials.map((material) => (
                      <span className="chip" key={material.key}>
                        {material.key}: {material.quantity}
                      </span>
                    ))}
                  </div>
                </details>
                </article>
              ))}
            </div>
          </PlanSection>

          <PlanSection
            id="plan-ingenieros"
            title={`Ingenieros (${plan.engineers.length})`}
            meta={`Orden de desbloqueo: ${plan.unlock_order.join(' → ') || 'ninguno pendiente'}`}
            open={Boolean(openSections['plan-ingenieros'])}
            onToggle={() => toggleSection('plan-ingenieros')}
          >
            <div className="cards">
              {plan.engineers.map((engineer) => (
                <article className="card" id={`engineer-${engineer.id}`} key={engineer.id}>
                <div className="card-head">
                  <div>
                    <h4>{engineer.name}</h4>
                    <p className="meta">
                      {engineer.id} · {engineer.region} · cadena: {engineer.unlock_chain.join(' → ')}
                    </p>
                  </div>
                  <span className={`badge ${statusClass(engineer.status)}`}>
                    {engineer.status}
                  </span>
                </div>
                <p className="meta">
                  Rango {engineer.rank_current ?? '—'}
                  {engineer.rank_progress !== null ? ` (${engineer.rank_progress} %)` : ''} ·
                  requerido {engineer.rank_required ?? 'solo referidor'} ·{' '}
                  {engineer.rank_ok ? 'ok' : 'pendiente'} · referido listo:{' '}
                  {engineer.referral_ready === null
                    ? 'desconocido'
                    : engineer.referral_ready
                      ? 'sí'
                      : 'no'}
                </p>
                <p className="meta">Requerido para: {engineer.required_for.join(', ') || '—'}</p>
                {engineer.steps.length > 0 ? (
                  <ul className="step-list">
                    {engineer.steps.map((step, index) => (
                      <li key={`${engineer.id}-${index}-${step.kind}`}>
                        <span className={`badge ${statusClass(step.status)}`}>{step.status}</span>{' '}
                        <strong>{step.kind}</strong>: {step.description}
                        {step.rank_required !== undefined && (
                          <span className="muted small">
                            {' '}
                            (rango {step.rank_current ?? '—'} → {step.rank_required})
                          </span>
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="meta">Sin pasos pendientes.</p>
                )}
                {engineer.source_url && (
                  <p className="muted small">
                    Fuente: {engineer.source_url}
                    {engineer.verified_at ? ` · verificado ${engineer.verified_at}` : ''}
                  </p>
                )}
                </article>
              ))}
            </div>
          </PlanSection>

          <PlanSection
            id="plan-materiales-ingenieria"
            title="Materiales de ingeniería"
            meta={`${plan.summary.materials.types_needed} tipos · ${plan.summary.materials.types_missing} faltan · ${plan.summary.materials.covered} cubiertos`}
            open={Boolean(openSections['plan-materiales-ingenieria'])}
            onToggle={() => toggleSection('plan-materiales-ingenieria')}
          >
            <EngineeringMaterialsTables plan={plan} />
          </PlanSection>
          <PlanSection
            id="plan-materiales-desbloqueo"
            title="Materiales de desbloqueo"
            meta={`${plan.summary.unlock_materials_missing} material(es) por completar`}
            open={Boolean(openSections['plan-materiales-desbloqueo'])}
            onToggle={() => toggleSection('plan-materiales-desbloqueo')}
          >
            <UnlockMaterialsTables plan={plan} />
          </PlanSection>
          <PlanSection
            id="plan-subir-rangos"
            title="Materiales para subir rangos"
            meta={`${plan.rank_upgrades.summary.engineers} ingenieros · ${plan.rank_upgrades.summary.modifications} modificaciones · ${plan.rank_upgrades.summary.rolls} tiradas G1`}
            open={Boolean(openSections['plan-subir-rangos'])}
            onToggle={() => toggleSection('plan-subir-rangos')}
          >
            <RankUpgradesSection plan={plan} />
          </PlanSection>
        </>
      )}
    </section>
  )
}

async function fetchCommanderData(): Promise<{
  snapshot: CommanderSnapshot | null
  materials: CommanderMaterials | null
}> {
  const state = await api<{ snapshot: CommanderSnapshot | null }>('/api/commander/state')
  if (!state.snapshot) {
    return { snapshot: null, materials: null }
  }
  const inventory = await api<CommanderMaterials>('/api/commander/materials')
  return { snapshot: state.snapshot, materials: inventory }
}

function CommanderView({
  cloud,
  onStateChanged,
  onNotify,
}: {
  cloud: boolean
  onStateChanged: () => void
  onNotify: (message: string) => void
}) {
  const [snapshot, setSnapshot] = useState<CommanderSnapshot | null>(null)
  const [materials, setMaterials] = useState<CommanderMaterials | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [importText, setImportText] = useState('')

  useEffect(() => {
    let active = true
    fetchCommanderData()
      .then((data) => {
        if (!active) return
        setSnapshot(data.snapshot)
        setMaterials(data.materials)
        setError(null)
      })
      .catch((err: unknown) => {
        if (active) setError(errorMessage(err))
      })
    return () => {
      active = false
    }
  }, [])

  async function handleRefresh() {
    setBusy(true)
    setError(null)
    try {
      const result = await api<{ snapshot: CommanderSnapshot; refreshed: boolean }>(
        '/api/commander/refresh',
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({}),
        },
      )
      setSnapshot(result.snapshot)
      const inventory = await api<CommanderMaterials>('/api/commander/materials')
      setMaterials(inventory)
      onNotify(`Journals releídos: snapshot #${result.snapshot.id}`)
      onStateChanged()
    } catch (err: unknown) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  async function handleImport(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    let parsed: unknown
    try {
      parsed = JSON.parse(importText)
    } catch {
      setError('El texto no es JSON válido')
      return
    }
    setBusy(true)
    try {
      const result = await api<{ snapshot: CommanderSnapshot }>('/api/commander/import', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(parsed),
      })
      setSnapshot(result.snapshot)
      setImportText('')
      const inventory = await api<CommanderMaterials>('/api/commander/materials')
      setMaterials(inventory)
      onNotify(`Snapshot importado: #${result.snapshot.id}`)
      onStateChanged()
    } catch (err: unknown) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel" aria-labelledby="comandante-titulo">
      <div className="panel-head">
        <h2 id="comandante-titulo">Estado del comandante</h2>
        {!cloud && (
          <button type="button" onClick={handleRefresh} disabled={busy}>
            {busy ? 'Leyendo journals…' : 'Releer journals'}
          </button>
        )}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {!snapshot && !error && (
        <p className="empty">
          {cloud
            ? 'Sin datos del comandante. Ejecuta engineering-sync en tu PC o importa un snapshot JSON.'
            : 'Sin datos del comandante. Pulsa «Releer journals» o importa un snapshot JSON.'}
        </p>
      )}
      {snapshot && (
        <>
          <dl className="facts">
            <div><dt>Snapshot</dt><dd>#{snapshot.id} · {snapshot.source}</dd></div>
            <div><dt>Capturado</dt><dd>{fmtDate(snapshot.captured_at)}</dd></div>
            <div><dt>Materiales</dt><dd>{fmtDate(snapshot.materials_at)}</dd></div>
            <div><dt>Ingenieros</dt><dd>{fmtDate(snapshot.engineers_at)}</dd></div>
            <div><dt>Loadout</dt><dd>{fmtDate(snapshot.loadout_at)}</dd></div>
            <div><dt>Nave activa</dt><dd>
              {snapshot.active_ship
                ? `${snapshot.active_ship.ship_type ?? ''} ${snapshot.active_ship.ident ?? ''} ${snapshot.active_ship.name ?? ''}`.trim() || '—'
                : '—'}
            </dd></div>
          </dl>
          {!cloud && (
            <p className="path" title={snapshot.journal_dir ?? ''}>
              {snapshot.journal_dir ?? 'Sin carpeta de journals (snapshot importado)'}
            </p>
          )}
          <div className="counts">
            <span><strong>{snapshot.materials_count}</strong> materiales en inventario</span>
            <span><strong>{snapshot.engineers_count}</strong> ingenieros registrados</span>
          </div>

          <div className="section-head">
            <h3>Ingenieros</h3>
          </div>
          {snapshot.engineers.length === 0 ? (
            <p className="empty">Sin ingenieros registrados en este snapshot.</p>
          ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Ingeniero</th>
                  <th>Estado</th>
                  <th>Rango</th>
                  <th>Progreso</th>
                  <th>Ficha</th>
                </tr>
              </thead>
              <tbody>
                {snapshot.engineers.map((engineer) => (
                  <tr key={engineer.ed_id}>
                    <td>
                      <strong>{engineer.name}</strong>
                      <div className="muted small">{engineer.engineer_id ?? `ED ${engineer.ed_id}`}</div>
                    </td>
                    <td>
                      <span className={`badge ${statusClass(engineer.status)}`}>
                        {engineer.status}
                      </span>
                    </td>
                    <td>{engineer.rank ?? '—'}</td>
                    <td>{engineer.rank_progress !== null ? `${engineer.rank_progress} %` : '—'}</td>
                    <td>{engineer.in_catalog ? 'catálogo' : 'sin ficha'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          )}

          {materials && (
            <details className="details">
              <summary>Inventario de materiales ({materials.materials.length})</summary>
              <div className="table-wrap scroll-box">
                <table>
                  <thead>
                    <tr>
                      <th>Material</th>
                      <th>Tipo</th>
                      <th>Grupo</th>
                      <th>Cantidad</th>
                    </tr>
                  </thead>
                  <tbody>
                    {materials.materials.map((item) => (
                      <tr key={item.key}>
                        <td>
                          {item.display_name}
                          {!item.in_catalog && <span className="muted small"> (desconocido)</span>}
                        </td>
                        <td>{item.kind}</td>
                        <td>{item.group ?? '—'}</td>
                        <td>{item.count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          )}
        </>
      )}

      <div className="section-head">
        <h3>Importar snapshot JSON</h3>
      </div>
      <form className="form" onSubmit={handleImport}>
        <label className="full">
          <span>Eventos de journal (objeto con materials/engineer_progress/loadout o lista)</span>
          <textarea
            value={importText}
            onChange={(event: ChangeEvent<HTMLTextAreaElement>) =>
              setImportText(event.target.value)
            }
            rows={5}
            placeholder='{"materials": {"event": "Materials", "Raw": [{"Name": "nickel", "Count": 6}]}}'
          />
        </label>
        <div className="actions">
          <button type="submit" disabled={busy || !importText.trim()}>
            Importar snapshot
          </button>
        </div>
      </form>
    </section>
  )
}

async function fetchCatalogData(): Promise<{
  status: CatalogStatus
  health: HealthResponse
  settings: Settings
}> {
  const [status, health, settings] = await Promise.all([
    api<CatalogStatus>('/api/catalog/status'),
    api<HealthResponse>('/api/health'),
    api<Settings>('/api/settings'),
  ])
  return { status, health, settings }
}

function CatalogSettingsView({
  cloud,
  onSettingsChanged,
  onNotify,
}: {
  cloud: boolean
  onSettingsChanged: (settings: Settings) => void
  onNotify: (message: string) => void
}) {
  const [status, setStatus] = useState<CatalogStatus | null>(null)
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [settings, setSettings] = useState<Settings | null>(null)
  const [journalDir, setJournalDir] = useState('')
  const [includeColonia, setIncludeColonia] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    fetchCatalogData()
      .then((data) => {
        if (!active) return
        setStatus(data.status)
        setHealth(data.health)
        setSettings(data.settings)
        setJournalDir(data.settings.journal_dir ?? '')
        setIncludeColonia(data.settings.include_colonia_default)
        setError(null)
      })
      .catch((err: unknown) => {
        if (active) setError(errorMessage(err))
      })
    return () => {
      active = false
    }
  }, [])

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const body = cloud
        ? { include_colonia_default: includeColonia }
        : { journal_dir: journalDir.trim(), include_colonia_default: includeColonia }
      const result = await api<Settings>('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      const healthData = await api<HealthResponse>('/api/health')
      setSettings(result)
      setHealth(healthData)
      setJournalDir(result.journal_dir ?? '')
      onSettingsChanged(result)
      onNotify('Ajustes guardados')
    } catch (err: unknown) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel" aria-labelledby="catalogo-titulo">
      <div className="panel-head">
        <h2 id="catalogo-titulo">Catálogo y ajustes</h2>
        <span className="badge ok">{status?.catalog_version ?? 'sin versión'}</span>
      </div>
      {error && <p className="error" role="alert">{error}</p>}

      {status && (
        <>
          <dl className="facts">
            <div><dt>Materiales</dt><dd>{status.counts.materials ?? 0}</dd></div>
            <div><dt>Blueprints</dt><dd>{status.counts.blueprints ?? 0}</dd></div>
            <div><dt>Grados</dt><dd>{status.counts.blueprint_grades ?? 0}</dd></div>
            <div><dt>Experimentales</dt><dd>{status.counts.experimentals ?? 0}</dd></div>
            <div><dt>Ingenieros</dt><dd>{status.counts.engineers ?? 0}</dd></div>
            <div><dt>Mapeos de módulo</dt><dd>{status.counts.module_mappings ?? 0}</dd></div>
          </dl>
          <p className="path">Seed {status.catalog_version ?? '—'} · {status.catalog_sha256 ?? 'sin hash'}</p>
          {status.warnings.length > 0 && (
            <div className="warning-box">
              <h3>Avisos del catálogo</h3>
              <ul>
                {status.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            </div>
          )}
          {status.sources.length > 0 && (
            <details className="details">
              <summary>Fuentes del seed ({status.sources.length})</summary>
              <ul>
                {status.sources.map((source) => (
                  <li key={source.source}>
                    <strong>{source.source}</strong> · {source.version} · importado{' '}
                    {fmtDate(source.imported_at)}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}

      <div className="section-head">
        <h3>{cloud ? 'Preferencias' : 'Ajustes locales'}</h3>
      </div>
      <form className="form" onSubmit={handleSave}>
        {!cloud && (
          <>
            <label className="full">
              <span>Carpeta de journals</span>
              <input
                type="text"
                value={journalDir}
                onChange={(event: ChangeEvent<HTMLInputElement>) =>
                  setJournalDir(event.target.value)
                }
                placeholder="C:\Users\...\Saved Games\Frontier Developments\Elite Dangerous"
              />
            </label>
            {health && (
              <p className="meta full">
                Estado actual: {health.journal_dir.readable ? 'legible' : 'no legible'} ·{' '}
                {health.journal_dir.path}
              </p>
            )}
          </>
        )}
        <label className="inline-check full">
          <input
            type="checkbox"
            checked={includeColonia}
            onChange={(event: ChangeEvent<HTMLInputElement>) =>
              setIncludeColonia(event.target.checked)
            }
          />
          <span>Incluir ingenieros de Colonia por defecto en el plan</span>
        </label>
        {!cloud && (
          <p className="meta full">Puerto local (solo lectura): {settings?.port ?? '—'}</p>
        )}
        <div className="actions">
          <button type="submit" disabled={busy}>
            {busy ? 'Guardando…' : cloud ? 'Guardar preferencias' : 'Guardar ajustes'}
          </button>
        </div>
      </form>
    </section>
  )
}

async function fetchBuilds(): Promise<BuildSummary[]> {
  const result = await api<{ builds: BuildSummary[] }>('/api/builds')
  return result.builds
}

async function fetchSettings(): Promise<Settings> {
  return api<Settings>('/api/settings')
}

function Workspace({
  cloud,
  user,
  onLogout,
}: {
  cloud: boolean
  user: AuthUser | null
  onLogout: () => void
}) {
  const [activeTab, setActiveTab] = useState<TabKey>('import')
  const [builds, setBuilds] = useState<BuildSummary[]>([])
  const [selectedBuildId, setSelectedBuildId] = useState<number | null>(null)
  const [includeColonia, setIncludeColonia] = useState(false)
  const [port, setPort] = useState(() => window.location.port || '8788')
  const [snapshotVersion, setSnapshotVersion] = useState(0)
  const [notice, setNotice] = useState<string | null>(null)

  async function reloadBuilds() {
    try {
      const list = await fetchBuilds()
      setBuilds(list)
      setSelectedBuildId((current) => {
        if (current !== null && list.some((build) => build.id === current)) {
          return current
        }
        return list[0]?.id ?? null
      })
    } catch {
      setBuilds([])
    }
  }

  useEffect(() => {
    let active = true
    void fetchBuilds()
      .then((list) => {
        if (!active) return
        setBuilds(list)
        setSelectedBuildId((current) => {
          if (current !== null && list.some((build) => build.id === current)) {
            return current
          }
          return list[0]?.id ?? null
        })
      })
      .catch(() => {
        if (active) setBuilds([])
      })
    void fetchSettings()
      .then((settings) => {
        if (active) {
          setIncludeColonia(settings.include_colonia_default)
          setPort(String(settings.port))
        }
      })
      .catch(() => {
        // La vista de ajustes mostrará el error si la API no responde.
      })
    return () => {
      active = false
    }
  }, [])

  function openPlan(buildId: number) {
    setSelectedBuildId(buildId)
    setActiveTab('plan')
  }

  function notify(message: string) {
    setNotice(message)
  }

  useEffect(() => {
    if (!notice) return
    const timer = window.setTimeout(() => setNotice(null), 5000)
    return () => window.clearTimeout(timer)
  }, [notice])

  async function handleBuildsChanged() {
    await reloadBuilds()
  }

  return (
    <main className="page">
      <header className="hero">
        <div className="hero-top">
          <p className="eyebrow">Elite Trade Planner · módulo anexo</p>
          {cloud && user && (
            <div className="session-bar">
              <span>{user.email ?? user.id}</span>
              <button type="button" className="link-button" onClick={onLogout}>
                Cerrar sesión
              </button>
            </div>
          )}
        </div>
        <h1>Guía de Ingeniería</h1>
        <p className="lede">
          {cloud
            ? 'Importa builds, consulta tu estado sincronizado y obtén materiales, ingenieros y cadenas de desbloqueo. Cada usuario ve solo sus datos.'
            : 'Importa builds, cruza el estado de tus journals y obtén materiales, ingenieros y cadenas de desbloqueo. Todos los datos permanecen en este equipo.'}
        </p>
      </header>

      <nav className="tabs" aria-label="Secciones">
        {TABS.map((tab) => (
          <button
            key={tab.key}
            type="button"
            className={activeTab === tab.key ? 'tab active' : 'tab'}
            onClick={() => setActiveTab(tab.key)}
          >
            {tab.label}
          </button>
        ))}
      </nav>

      {notice && <p className="notice" role="status">{notice}</p>}

      {activeTab === 'import' && (
        <ImportView
          builds={builds}
          onReloadBuilds={handleBuildsChanged}
          onOpenPlan={openPlan}
          onImported={notify}
        />
      )}
      {activeTab === 'plan' && (
        <PlanView
          builds={builds}
          selectedBuildId={selectedBuildId}
          onSelectBuild={setSelectedBuildId}
          includeColonia={includeColonia}
          setIncludeColonia={setIncludeColonia}
          snapshotVersion={snapshotVersion}
        />
      )}
      {activeTab === 'commander' && (
        <CommanderView
          cloud={cloud}
          onStateChanged={() => setSnapshotVersion((value) => value + 1)}
          onNotify={notify}
        />
      )}
      {activeTab === 'catalog' && (
        <CatalogSettingsView
          cloud={cloud}
          onSettingsChanged={(settings) => {
            setIncludeColonia(settings.include_colonia_default)
            setPort(String(settings.port))
          }}
          onNotify={notify}
        />
      )}

      <footer className="footnote">
        {cloud ? (
          <>Nube · sesión Supabase · los journals se sincronizan con engineering-sync</>
        ) : (
          <>Prototipo local · API en <code>127.0.0.1:{port}</code> · sin autenticación, solo loopback</>
        )}
      </footer>
    </main>
  )
}

export default function App() {
  const [config, setConfig] = useState<AuthConfig | null>(null)
  const [user, setUser] = useState<AuthUser | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [email, setEmail] = useState('')
  const [sending, setSending] = useState(false)
  const [sent, setSent] = useState<string | null>(null)

  useEffect(() => {
    let active = true

    function onExpired() {
      clearSession()
      setUser(null)
      setError('La sesión ha caducado. Vuelve a iniciar sesión.')
    }

    async function loadMe() {
      const me = await api<{ user: AuthUser | null }>('/api/me')
      if (!active) return
      if (me.user) {
        setUser(me.user)
        setError(null)
      } else {
        clearSession()
        setUser(null)
      }
    }

    async function bootstrap() {
      try {
        const cfg = await api<AuthConfig>('/api/auth/config')
        if (!active) return
        setConfig(cfg)
        if (cfg.mode === 'local') {
          authToken = null
          setLoading(false)
          return
        }
        const hash = new URLSearchParams(window.location.hash.replace(/^#/, ''))
        if (hash.has('access_token')) {
          const expiresIn = Number(hash.get('expires_in') ?? '3600')
          storeSession({
            access_token: hash.get('access_token') ?? '',
            refresh_token: hash.get('refresh_token') ?? undefined,
            expires_at: Date.now() + (Number.isFinite(expiresIn) ? expiresIn : 3600) * 1000,
          })
          window.history.replaceState(null, '', window.location.pathname + window.location.search)
        } else if (hash.has('error_description') || hash.has('error')) {
          setError(hash.get('error_description') ?? hash.get('error'))
          window.history.replaceState(null, '', window.location.pathname + window.location.search)
        }
        let session = readStoredSession()
        if (session) authToken = session.access_token
        if (
          session &&
          session.expires_at !== undefined &&
          session.expires_at < Date.now() + 30000
        ) {
          const refreshed = await refreshStoredSession(cfg, session)
          if (refreshed) {
            session = refreshed
          } else {
            clearSession()
            session = null
          }
        }
        if (!session) {
          setLoading(false)
          return
        }
        try {
          await loadMe()
        } catch {
          if (!active) return
          const refreshed = await refreshStoredSession(cfg, session)
          if (refreshed) {
            try {
              await loadMe()
            } catch {
              clearSession()
              setUser(null)
              setError('La sesión no es válida. Vuelve a iniciar sesión.')
            }
          } else {
            clearSession()
            setUser(null)
            setError('La sesión no es válida. Vuelve a iniciar sesión.')
          }
        }
      } catch (err: unknown) {
        if (active) setError(errorMessage(err))
      } finally {
        if (active) setLoading(false)
      }
    }

    window.addEventListener('etp-auth-expired', onExpired)
    void bootstrap()
    return () => {
      active = false
      window.removeEventListener('etp-auth-expired', onExpired)
    }
  }, [])

  async function handleLogout() {
    const session = readStoredSession()
    clearSession()
    setUser(null)
    setSent(null)
    setError(null)
    if (config?.mode === 'cloud' && session?.access_token) {
      try {
        await fetch(`${config.supabase_url.replace(/\/$/, '')}/auth/v1/logout`, {
          method: 'POST',
          headers: {
            apikey: config.supabase_anon_key,
            Authorization: `Bearer ${session.access_token}`,
          },
        })
      } catch {
        // El cierre de sesión local ya se aplicó.
      }
    }
  }

  async function handleSendMagicLink(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (config?.mode !== 'cloud') return
    const target = email.trim()
    if (!target) return
    setSending(true)
    setError(null)
    setSent(null)
    try {
      await sendMagicLink(config, target)
      setSent(`Te enviamos un enlace mágico a ${target}. Ábrelo en este dispositivo.`)
    } catch (err: unknown) {
      setError(errorMessage(err))
    } finally {
      setSending(false)
    }
  }

  if (config === null || (config.mode === 'cloud' && loading)) {
    return (
      <main className="page">
        <section className="panel">
          <p>Cargando sesión…</p>
          {error && <p className="error" role="alert">{error}</p>}
        </section>
      </main>
    )
  }

  if (config.mode === 'cloud' && !user) {
    return (
      <main className="page">
        <header className="hero">
          <p className="eyebrow">Elite Trade Planner · módulo anexo</p>
          <h1>Guía de Ingeniería</h1>
          <p className="lede">
            Inicia sesión con tu correo autorizado para consultar tus builds y tu estado
            sincronizado.
          </p>
        </header>
        <section className="panel" aria-labelledby="login-titulo">
          <div className="panel-head">
            <h2 id="login-titulo">Iniciar sesión</h2>
          </div>
          {error && <p className="error" role="alert">{error}</p>}
          {sent && <p className="notice" role="status">{sent}</p>}
          <form className="form" onSubmit={handleSendMagicLink}>
            <label className="full">
              <span>Correo electrónico</span>
              <input
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(event: ChangeEvent<HTMLInputElement>) => setEmail(event.target.value)}
                placeholder="tu@correo.com"
              />
            </label>
            <div className="actions">
              <button type="submit" disabled={sending || !email.trim()}>
                {sending ? 'Enviando…' : 'Enviar enlace mágico'}
              </button>
            </div>
          </form>
        </section>
      </main>
    )
  }

  return (
    <Workspace cloud={config.mode === 'cloud'} user={user} onLogout={handleLogout} />
  )
}
