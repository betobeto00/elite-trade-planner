import { useEffect, useState } from 'react'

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

type ApiErrorBody = {
  error?: { code?: string; message?: string }
}

async function fetchHealth(): Promise<HealthResponse> {
  const response = await fetch('/api/health')
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as ApiErrorBody
    throw new Error(body.error?.message ?? `Error HTTP ${response.status}`)
  }
  return (await response.json()) as HealthResponse
}

export default function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    fetchHealth()
      .then((data) => {
        if (active) setHealth(data)
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : 'No se pudo conectar con la API')
      })
    return () => {
      active = false
    }
  }, [])

  return (
    <main className="page">
      <header className="hero">
        <p className="eyebrow">Elite Trade Planner · módulo anexo</p>
        <h1>Guía de Ingeniería</h1>
        <p className="lede">
          Prototipo local para importar builds, calcular materiales y ordenar desbloqueos de
          ingenieros. Todos los datos permanecen en este equipo.
        </p>
      </header>

      <section className="panel" aria-labelledby="estado-titulo">
        <div className="panel-head">
          <h2 id="estado-titulo">Estado del servicio</h2>
          <span className={`badge ${health ? 'ok' : error ? 'bad' : 'wait'}`}>
            {health ? health.status : error ? 'sin conexión' : 'consultando…'}
          </span>
        </div>

        {error && <p className="error">{error}</p>}

        {health && (
          <>
            <dl className="facts">
              <div>
                <dt>Versión</dt>
                <dd>{health.version}</dd>
              </div>
              <div>
                <dt>Base de datos</dt>
                <dd>{health.db}</dd>
              </div>
              <div>
                <dt>Catálogo</dt>
                <dd>{health.catalog.loaded ? 'cargado' : 'sin cargar (fase E2)'}</dd>
              </div>
              <div>
                <dt>Journals</dt>
                <dd>{health.journal_dir.readable ? 'legibles' : 'no disponibles'}</dd>
              </div>
            </dl>
            <p className="path" title={health.journal_dir.path}>
              {health.journal_dir.path}
            </p>
            <div className="counts" aria-label="Contadores del catálogo">
              <span>
                <strong>{health.catalog.blueprints}</strong> blueprints
              </span>
              <span>
                <strong>{health.catalog.engineers}</strong> ingenieros
              </span>
              <span>
                <strong>{health.catalog.materials}</strong> materiales
              </span>
            </div>
          </>
        )}
      </section>

      <footer className="footnote">
        Esqueleto E1 · API local en <code>127.0.0.1:8788</code> · sin autenticación, solo
        loopback
      </footer>
    </main>
  )
}
