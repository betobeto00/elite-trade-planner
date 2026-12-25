import { useEffect, useState } from 'react'
import './App.css'

type Health = {
  status: string
  version: string
  db: string
  edmc_bridge: { last_event_at: string | null; connected: boolean }
}

const TABS = ['Panel', 'Estaciones UC', 'Planificador', 'Ajustes'] as const

function App() {
  const [tab, setTab] = useState<(typeof TABS)[number]>('Panel')
  const [health, setHealth] = useState<Health | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    fetch('/api/health')
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        return res.json() as Promise<Health>
      })
      .then((data) => {
        if (active) setHealth(data)
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : 'Error desconocido')
      })
    return () => {
      active = false
    }
  }, [])

  return (
    <div className="app">
      <header>
        <h1>Elite Trade Planner — Union Cosmos</h1>
        <p className="subtitle">Aplicación local · Fase 0</p>
      </header>

      <nav aria-label="Secciones">
        {TABS.map((name) => (
          <button
            key={name}
            type="button"
            className={tab === name ? 'tab active' : 'tab'}
            onClick={() => setTab(name)}
          >
            {name}
          </button>
        ))}
      </nav>

      <main>
        {tab === 'Panel' && (
          <section>
            <h2>Panel</h2>
            <p className="empty">Sin datos todavía. El estado del comandante llegará en la Fase 2.</p>
            <div className="status-card">
              <h3>Estado del backend</h3>
              {error && <p className="error">No se pudo consultar /api/health: {error}</p>}
              {!error && !health && <p>Cargando…</p>}
              {health && (
                <ul>
                  <li>Estado: {health.status}</li>
                  <li>Versión: {health.version}</li>
                  <li>Base de datos: {health.db}</li>
                  <li>Puente EDMC: {health.edmc_bridge.connected ? 'conectado' : 'sin conexión'}</li>
                </ul>
              )}
            </div>
          </section>
        )}
        {tab !== 'Panel' && (
          <section>
            <h2>{tab}</h2>
            <p className="empty">Sección pendiente de fases posteriores.</p>
          </section>
        )}
      </main>
    </div>
  )
}

export default App
