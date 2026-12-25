import type { Freshness } from '../api'
import { formatDateTime } from '../format'

type Props = {
  freshness: Freshness | null | undefined
  compact?: boolean
}

export function FreshnessItem({ freshness, compact }: Props) {
  if (!freshness) return <span className="badge badge-unknown">Sin fecha</span>
  const title = [
    freshness.label,
    `Fecha: ${formatDateTime(freshness.market_updated_at)}`,
    freshness.age_days !== null ? `Edad: ${freshness.age_days.toFixed(1)} días` : null,
    `Fuente: ${freshness.source}`,
  ]
    .filter(Boolean)
    .join(' · ')
  return (
    <span
      className={`freshness freshness-${freshness.status}`}
      title={title}
    >
      <span className="freshness-dot" aria-hidden="true" />
      {compact ? freshness.label.replace(/^Actualizado hace /, 'hace ') : freshness.label}
    </span>
  )
}
