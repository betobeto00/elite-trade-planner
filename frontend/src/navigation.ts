import type { EndpointUnit } from './api'

export type TabName = 'Panel' | 'Estaciones UC' | 'Planificador' | 'Ajustes'

export type PlannerPreset = {
  key: number
  origin?: EndpointUnit
  destination?: EndpointUnit
}
