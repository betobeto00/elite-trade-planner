import { useState } from 'react'
import type { EndpointUnit } from './api'
import type { PlannerPreset, TabName } from './navigation'
import { Panel } from './pages/Panel'
import { Planner } from './pages/Planner'
import { Settings } from './pages/Settings'
import { Stations } from './pages/Stations'
import './App.css'

const TABS: TabName[] = ['Panel', 'Estaciones UC', 'Planificador', 'Ajustes']

function App() {
  const [tab, setTab] = useState<TabName>('Panel')
  const [preset, setPreset] = useState<PlannerPreset>({ key: 0 })

  const useStation = (endpoint: EndpointUnit, role: 'origin' | 'destination') => {
    setPreset((current) => ({
      key: current.key + 1,
      origin: role === 'origin' ? endpoint : current.origin,
      destination: role === 'destination' ? endpoint : current.destination,
    }))
    setTab('Planificador')
  }

  return (
    <div className="app">
      <header>
        <h1>Elite Trade Planner — Union Cosmos</h1>
        <p className="subtitle">
          Aplicación local · Estaciones UC, mercados y planificador de loops
        </p>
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
        {tab === 'Panel' && <Panel onNavigate={setTab} />}
        {tab === 'Estaciones UC' && <Stations onUseStation={useStation} />}
        {tab === 'Planificador' && <Planner preset={preset} />}
        {tab === 'Ajustes' && <Settings />}
      </main>
    </div>
  )
}

export default App
