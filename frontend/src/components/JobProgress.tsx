import type { Job } from '../api'

const STAGE_LABELS: Record<string, string> = {
  resolving: 'Resolviendo extremos',
  markets: 'Cargando mercados',
  building_edges: 'Construyendo tramos',
  searching: 'Buscando loops',
  completed: 'Completado',
}

type Props = {
  job: Job
}

export function JobProgress({ job }: Props) {
  const p = job.progress ?? {}
  const stage = p.stage ? (STAGE_LABELS[p.stage] ?? p.stage) : 'En cola'
  const active = job.status === 'queued' || job.status === 'running'
  const parts: string[] = []
  if (p.candidates !== undefined) parts.push(`${p.candidates} candidatas`)
  if (p.markets_total !== undefined) {
    parts.push(
      `mercados ${p.markets_done ?? 0}/${p.markets_total} (${p.markets_fetched ?? 0} descargados, ${p.markets_cached ?? 0} caché)`,
    )
  }
  if (p.edges !== undefined) parts.push(`${p.edges} tramos`)
  if (p.anchors_total !== undefined) {
    parts.push(`anclas ${p.anchors_done ?? 0}/${p.anchors_total}`)
  }
  if (p.evaluated !== undefined) parts.push(`${p.evaluated} combinaciones evaluadas`)
  if (p.loops_found !== undefined) parts.push(`${p.loops_found} loops encontrados`)
  if (p.poll_count !== undefined) parts.push(`consultas: ${p.poll_count}`)

  return (
    <div className={`job-progress job-${job.status}`}>
      <div className="job-progress-head">
        <strong>{active ? `${stage}…` : stage}</strong>
        <span className={`job-status job-status-${job.status}`}>{job.status}</span>
      </div>
      {active && (
        <div className="progress-bar" role="progressbar" aria-label="Progreso del job">
          <div className="progress-bar-fill" />
        </div>
      )}
      {parts.length > 0 && <p className="muted small">{parts.join(' · ')}</p>}
      <p className="muted small">Job: {job.job_id}</p>
    </div>
  )
}
