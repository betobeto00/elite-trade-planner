import type { Danger } from '../api'

type Props = {
  danger: Danger | null | undefined
}

export function DangerBadge({ danger }: Props) {
  if (!danger) return <span className="badge badge-unknown">Desconocido</span>
  const title = [
    danger.score !== null ? `Índice ${danger.score}/100` : 'Índice desconocido',
    danger.security ? `Seguridad: ${danger.security}` : 'Seguridad desconocida',
    danger.state ? `Estado: ${danger.state}` : null,
    ...danger.factors.map((f) => `${f.label} (${f.points >= 0 ? '+' : ''}${f.points})`),
  ]
    .filter(Boolean)
    .join(' · ')
  const tone =
    danger.unknown || danger.score === null
      ? 'unknown'
      : danger.score >= 50
        ? 'high'
        : danger.score >= 30
          ? 'medium'
          : danger.score > 0
            ? 'low'
            : 'safe'
  return (
    <span className={`danger danger-${tone}`} title={title}>
      {danger.label}
      {danger.score !== null ? ` (${danger.score})` : ''}
    </span>
  )
}
