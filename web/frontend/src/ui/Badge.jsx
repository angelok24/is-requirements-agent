/**
 * Badge-компоненты из дизайн-системы.
 *
 * ConfidencePill — уровень уверенности 1/2/3 → Точно/Вероятно/Возможно
 * CritBadge      — критичность системы (с красной точкой)
 * MonoBadge      — моно-пилюля для категорий, меток, источников
 * ReqCode        — идентификатор требования (моно, фон)
 */

const CONF_LABELS  = { 1: 'Точно', 2: 'Вероятно', 3: 'Возможно' }
const CONF_CLASSES = { 1: 'conf-1', 2: 'conf-2', 3: 'conf-3' }

export function ConfidencePill({ level }) {
  return (
    <span className={`conf-pill ${CONF_CLASSES[level] ?? 'conf-3'}`}>
      {CONF_LABELS[level] ?? '—'}
    </span>
  )
}

export function CritBadge({ children }) {
  return (
    <span className="crit-badge">
      <span className="crit-dot" />
      {children}
    </span>
  )
}

export function MonoBadge({ children }) {
  return <span className="mono-badge">{children}</span>
}

export function ReqCode({ children }) {
  return <span className="req-code">{children}</span>
}
