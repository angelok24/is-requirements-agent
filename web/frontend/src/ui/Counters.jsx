/**
 * Counter  — одна ячейка счётчика (принято / отклонено).
 * Counters — pill-контейнер для Counter-ов.
 *
 * variant: 'accepted' | 'rejected'
 */
export function Counter({ variant, count, label }) {
  return (
    <div className={`counter ${variant}`}>
      <span className="swatch" />
      <strong>{count}</strong>
      <span>{label}</span>
    </div>
  )
}

export function Counters({ children }) {
  return (
    <div className="counters" aria-live="polite">
      {children}
    </div>
  )
}
