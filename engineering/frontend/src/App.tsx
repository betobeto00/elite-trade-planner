import { useEffect, useState } from 'react'
import type { ChangeEvent, FormEvent } from 'react'

type ApiErrorBody = {
  error?: { code?: string; message?: string }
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
  experimental: { id: string; name: string } | null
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

type PlanResponse = {
  build_id: number
  build_name: string | null
  generated_at: string
  assumptions: {
    roll_model: string
    rolls_by_grade: Record<string, number>
    include_colonia: boolean
    from_grade: number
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
  const response = await fetch(path, options)
  if (!response.ok) {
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
                ? 'https://edsy.org/#/I=...'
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

function PlanMaterialsTables({ plan }: { plan: PlanResponse }) {
  const kinds = ['raw', 'manufactured', 'encoded']
  return (
    <>
      <div className="section-head">
        <h3>Materiales de ingeniería</h3>
        <span className="muted">
          {plan.summary.materials.types_needed} tipos · {plan.summary.materials.types_missing}{' '}
          faltan · {plan.summary.materials.covered} cubiertos
        </span>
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

      <div className="section-head">
        <h3>Materiales de desbloqueo</h3>
        <span className="muted">
          {plan.summary.unlock_materials_missing} material(es) por completar
        </span>
      </div>
      {plan.unlock_materials.totals.length === 0 ? (
        <p className="empty">Sin requisitos de materiales para desbloqueo.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Material</th>
                <th>Ingenieros</th>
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

  useEffect(() => {
    if (selectedBuildId === null) return
    let active = true
    const query = new URLSearchParams({
      include_colonia: includeColonia ? 'true' : 'false',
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
  }, [selectedBuildId, includeColonia, snapshotVersion, reloadToken])

  return (
    <section className="panel" aria-labelledby="plan-titulo">
      <div className="panel-head">
        <h2 id="plan-titulo">Plan de ingeniería</h2>
        <span className="badge wait">{loading ? 'calculando…' : 'actualizado'}</span>
      </div>
      <div className="toolbar">
        <label>
          <span>Build</span>
          <select
            value={selectedBuildId ?? ''}
            onChange={(event: ChangeEvent<HTMLSelectElement>) => {
              setPlan(null)
              setLoading(true)
              onSelectBuild(event.target.value ? Number(event.target.value) : null)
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
        <label className="inline-check">
          <input
            type="checkbox"
            checked={includeColonia}
            onChange={(event: ChangeEvent<HTMLInputElement>) =>
              setIncludeColonia(event.target.checked)
            }
          />
          <span>Incluir Colonia como ingeniero principal</span>
        </label>
        <button
          type="button"
          className="ghost"
          onClick={() => {
            setLoading(true)
            setReloadToken((value) => value + 1)
          }}
        >
          Recargar plan
        </button>
      </div>

      {builds.length === 0 && <p className="empty">Importa una build para calcular el plan.</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {!plan && !error && selectedBuildId !== null && loading && (
        <p className="empty">Calculando plan…</p>
      )}

      {plan && (
        <>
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
            Colonia {plan.assumptions.include_colonia ? 'sí' : 'no'} · generado {fmtDate(plan.generated_at)}
          </p>

          {plan.warnings.length > 0 && (
            <div className="warning-box">
              <h3>Avisos</h3>
              <ul>
                {plan.warnings.map((warning, index) => (
                  <li key={`${index}-${warning}`}>{warning}</li>
                ))}
              </ul>
            </div>
          )}
          {plan.unmatched.length > 0 && (
            <div className="warning-box">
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

          <div className="section-head">
            <h3>Módulos ({plan.modules.length})</h3>
          </div>
          <div className="cards">
            {plan.modules.map((module) => (
              <article className="card" key={module.index}>
                <div className="card-head">
                  <div>
                    <h4>
                      {module.display_name ?? module.module_type}{' '}
                      <span className="muted">· {module.slot}</span>
                    </h4>
                    <p className="meta">
                      {module.blueprint.name} G{module.target_grade}
                      {module.experimental ? ` · Experimental: ${module.experimental.name}` : ''}
                    </p>
                  </div>
                  {module.engineer && (
                    <span className={`badge ${statusClass(module.engineer.status)}`}>
                      {module.engineer.status}
                    </span>
                  )}
                </div>
                {module.engineer ? (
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
                    Tiradas y materiales ({module.materials.length} tipos)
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

          <div className="section-head">
            <h3>Ingenieros ({plan.engineers.length})</h3>
            <span className="muted">
              Orden de desbloqueo: {plan.unlock_order.join(' → ') || 'ninguno pendiente'}
            </span>
          </div>
          <div className="cards">
            {plan.engineers.map((engineer) => (
              <article className="card" key={engineer.id}>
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

          <PlanMaterialsTables plan={plan} />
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
  onStateChanged,
  onNotify,
}: {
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
        <button type="button" onClick={handleRefresh} disabled={busy}>
          {busy ? 'Leyendo journals…' : 'Releer journals'}
        </button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {!snapshot && !error && (
        <p className="empty">
          Sin datos del comandante. Pulsa «Releer journals» o importa un snapshot JSON.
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
          <p className="path" title={snapshot.journal_dir ?? ''}>
            {snapshot.journal_dir ?? 'Sin carpeta de journals (snapshot importado)'}
          </p>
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
  onSettingsChanged,
  onNotify,
}: {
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
      const result = await api<Settings>('/api/settings', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          journal_dir: journalDir.trim(),
          include_colonia_default: includeColonia,
        }),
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
        <h3>Ajustes locales</h3>
      </div>
      <form className="form" onSubmit={handleSave}>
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
        <p className="meta full">Puerto local (solo lectura): {settings?.port ?? '—'}</p>
        <div className="actions">
          <button type="submit" disabled={busy}>
            {busy ? 'Guardando…' : 'Guardar ajustes'}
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

export default function App() {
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
        <p className="eyebrow">Elite Trade Planner · módulo anexo</p>
        <h1>Guía de Ingeniería</h1>
        <p className="lede">
          Importa builds, cruza el estado de tus journals y obtén materiales, ingenieros y
          cadenas de desbloqueo. Todos los datos permanecen en este equipo.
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
          onStateChanged={() => setSnapshotVersion((value) => value + 1)}
          onNotify={notify}
        />
      )}
      {activeTab === 'catalog' && (
        <CatalogSettingsView
          onSettingsChanged={(settings) => {
            setIncludeColonia(settings.include_colonia_default)
            setPort(String(settings.port))
          }}
          onNotify={notify}
        />
      )}

      <footer className="footnote">
        Prototipo local · API en <code>127.0.0.1:{port}</code> · sin autenticación, solo loopback
      </footer>
    </main>
  )
}
